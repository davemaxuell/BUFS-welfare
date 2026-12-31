'use strict';

/**
 * Reads e-Class and the library for the BUFS Student Assistant, with the sign-in of this Chrome. The student portal is in lend.js.
 *
 * Only the sites under `externally_connectable` in manifest.json can ask. They get the reply to a GET of an address in addresses.js,
 * and nothing else. The student's cookie and token never leave this file.
 */
importScripts('addresses.js', 'lend.js');

const SITES = {
  eclass: {
    home: 'https://canvas.bufs.ac.kr',
    signIn: 'https://canvas.bufs.ac.kr/', // Leads a visitor to the form of e-Class.
    // Somebody whose token is over, but not their session, sees no form there. This is where Canvas sends its visitors itself.
    signInAgain: 'https://eclass.bufs.ac.kr/xn-sso/gw.php?from=web_redirect&login_type=standalone&cvs_lgn=true&auto_login=true&sso_only=true&callback_url=https%3A%2F%2Fcanvas.bufs.ac.kr%2Flearningx%2Flogin',
    profile: '/api/v1/users/self/profile',
    cookie: 'xn_api_token',
    headers: (token, path) => path.startsWith('/learningx/') ? { Authorization: `Bearer ${token}` } : {},
  },
  library: {
    home: 'https://library.bufs.ac.kr',
    signIn: 'https://library.bufs.ac.kr/login',
    cookie: 'PUFS_PYXIS3',
    headers: token => ({ 'Pyxis-Auth-Token': JSON.parse(decodeURIComponent(token)).accessToken }),
  },
};

const OPS = {
  async read({ home, cookie, headers }, site, path) {
    const known = ADDRESSES[site].some(address => new RegExp(`^(?:${address})$`).test(path));
    // An address with a step back in it would lead somewhere else than it says.
    if (!known || new URL(home + path).href !== home + path) return { status: 0 };
    // The sites set a cookie for the session and one for the token. Only with both is the sign-in complete.
    const token = (await chrome.cookies.get({ url: home, name: cookie }))?.value;
    if (!token || isOver(token)) return { status: 401 };
    const answer = await get(home + path, headers(token, path));
    // Chrome does not say where a redirect leads, so nothing follows it.
    return { status: answer.status || 302, link: answer.headers.get('link') ?? '', body: await base64(answer) };
  },

  /** Shows the sign-in page of the site in a small window, or the window that is already there. */
  async open({ home, signIn, signInAgain, profile }, site) {
    const { [site]: shown } = await chrome.storage.session.get(site);
    try {
      await chrome.windows.update(shown, { focused: true });
    } catch {
      const url = signInAgain && (await get(home + profile)).ok ? signInAgain : signIn;
      const { id } = await chrome.windows.create({ url, type: 'popup', width: 520, height: 760 });
      await chrome.storage.session.set({ [site]: id });
    }
    return { status: 200 };
  },

  /** Closes the window that `open` has opened, and no other. */
  async close(_, site) {
    const { [site]: shown } = await chrome.storage.session.get(site);
    await chrome.storage.session.remove(site);
    if (shown) await chrome.windows.remove(shown).catch(() => {}); // The student has closed it already.
    return { status: 200 };
  },
};

const get = (url, headers = {}) =>
  fetch(url, { headers, credentials: 'include', redirect: 'manual', cache: 'no-store', signal: AbortSignal.timeout(30000) });

/** Whether a token says itself that its time is over. */
function isOver(token) {
  try {
    return JSON.parse(atob(token.split('.')[1].replaceAll('-', '+').replaceAll('_', '/'))).exp * 1000 < Date.now();
  } catch {
    return false; // It says nothing about its time, as the one of the library.
  }
}

/** A message carries only text. */
async function base64(answer) {
  const reader = new FileReader();
  const done = new Promise((resolve, reject) => { reader.onload = resolve; reader.onerror = reject; });
  reader.readAsDataURL(await answer.blob());
  await done;
  return reader.result.split(',')[1] ?? '';
}

/** One after the other, so that a `close` finds the window of an `open` that has just begun. */
let windows = Promise.resolve();

async function carryOut({ op, site, path }) {
  if (op === 'hello') return { status: 200, lends: true };
  if (!Object.hasOwn(OPS, op) || !Object.hasOwn(SITES, site)) return { status: 0 };
  const run = () => OPS[op](SITES[site], site, path);
  return op === 'read' ? run() : (windows = windows.then(run, run));
}

chrome.runtime.onMessageExternal.addListener((message, sender, reply) => {
  carryOut(message).catch(() => ({ status: 0 })).then(reply);
  return true; // The reply comes later.
});
