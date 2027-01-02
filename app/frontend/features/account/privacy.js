'use strict';

const SURE_FOR = 4000; // as long as the other delete buttons of the app wait for the second press

// Use the saved theme before first paint, including changes from a chat in another tab.
function readTheme() {
  let dark = false;
  try { dark = localStorage.getItem('playground.theme') === 'dark'; } catch {}
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  document.querySelector('meta[name="theme-color"]').content = dark ? '#16171b' : '#ffffff';
}
readTheme();
window.addEventListener('storage', (event) => {
  if (event.key === 'playground.theme' || event.key === null) readTheme();
});
document.addEventListener('touchstart', () => {}, { passive: true }); // an iPhone shows a press only on a page that listens for touches

/** Only the app's own names, because on a developer's computer another program can have had the same address. */
function forgetHere() {
  try {
    for (const kept of [localStorage, sessionStorage]) {
      for (const name of Object.keys(kept)) if (name.startsWith('playground.')) kept.removeItem(name);
    }
  } catch {}
}

async function forgetEverything() {
  const response = await fetch('/api/me', { method: 'DELETE', headers: { 'content-type': 'application/json' } });
  if (response.status === 401) {
    // The sign-in has ended in the meantime, so nothing was deleted. The page comes again with the button for a new sign-in.
    location.reload();
    return new Promise(() => {});
  }
  if (!response.ok) throw new Error();
  forgetHere();
  // A chat page in another tab still shows what is gone now.
  new BroadcastChannel('forget').postMessage('everything');
}

// A chat page in another tab can still show somebody who was signed in before (start.js).
const { account } = document.documentElement.dataset;
if (account && account !== 'out') new BroadcastChannel('forget').postMessage({ account });

// A link to a section, such as the delete instructions, chooses the same language as its article.
function markLanguage() {
  // On a direct visit the browser may apply :target after DOMContentLoaded.
  const lang = document.getElementById(location.hash.slice(1))?.closest('article')?.lang ?? 'ko';
  document.documentElement.lang = lang;
  for (const link of document.querySelectorAll('.paper-languages a')) {
    if (link.lang === lang) link.setAttribute('aria-current', 'true');
    else link.removeAttribute('aria-current');
  }
}
window.addEventListener('hashchange', markLanguage);
document.addEventListener('DOMContentLoaded', () => {
  markLanguage();
  document.querySelectorAll('.forget').forEach(wireForget);
});

function wireForget(box) {
  const button = box.querySelector('button');
  let now = 'rest';
  let timer = 0;
  const show = (next) => {
    clearTimeout(timer);
    now = next;
    button.toggleAttribute('data-sure', now === 'sure');
    button.disabled = now === 'working' || now === 'done';
    for (const part of box.querySelectorAll('[data-when]')) part.hidden = !part.dataset.when.split(' ').includes(now);
  };
  button.addEventListener('click', async () => {
    if (now !== 'sure') {
      show('sure');
      timer = setTimeout(show, SURE_FOR, 'rest');
      return;
    }
    show('working');
    show(await forgetEverything().then(() => 'done', () => 'failed'));
  });
}
