'use strict';

// ───────────────────────────────────────────── signing in with Google

/*
 * A server with accounts says in the first tag of the page who is signed in. `data-account` is 'out' for nobody, and another
 * word for each account. A server without accounts leaves it out. There every browser is a student of its own, and nothing of
 * this shows.
 */
const signedOut = () => root.dataset.account === 'out';

/** Whether the server wants a sign-in before it answers. If so, the page shows from now on that nobody is signed in. */
async function wantsSignIn(response) {
  if (response.status !== 401) return false;
  const { reason } = await response.json().catch(() => ({}));
  if (reason !== 'sign_in') return false;
  root.dataset.account = 'out';
  return true;
}

// What the student was writing when the page had to start again. It stays in this tab, and only until the page is back.
const WRITING = 'playground.signIn';
let sendAfterSignIn = false;

/** `send` says that the words go out by themselves afterwards. */
function keepWriting(send = false) {
  try {
    sessionStorage.setItem(WRITING, JSON.stringify({ send, draft: state.draft, attached: state.attached, publicOnly: publicSubmission() }));
  } catch {}
}

/** Opens the sign-in window. `why`, if given, names the words shown above the button. `send` is true if the student had pressed Send. */
function askToSignIn(why = '', send = false) {
  sendAfterSignIn = send;
  const note = $('#sign-in-why');
  const text = why ? words()[why] : '';
  setText(note, text);
  note.hidden = !text;
  if (text) $('#sign-in').setAttribute('aria-describedby', 'sign-in-why');
  else $('#sign-in').removeAttribute('aria-describedby');
  $('#to-google').href = `/account/google?back=${encodeURIComponent(location.pathname)}`;
  if (!$('#sign-in').open) $('#sign-in').showModal();
}

/** Takes up what the student was writing. A question goes out by itself only if they had pressed Send before the sign-in. */
async function backFromGoogle() {
  let writing = null;
  try {
    writing = JSON.parse(sessionStorage.getItem(WRITING));
    sessionStorage.removeItem(WRITING);
  } catch {}
  if (writing) {
    state.draft = writing.draft;
    attach(writing.attached);
    render();
    publicOptIn.checked = writing.publicOnly; // the student chose to ask without their profile
  }
  if (location.hash === '#sign-in-failed') {
    history.replaceState(null, '', location.pathname);
    if (signedOut()) askToSignIn('signInFailed', Boolean(writing?.send));
  } else if (writing?.send && !signedOut()) {
    await send();
  }
}

/** The buttons of the profile lead to the sign-in while nobody is signed in. This comes before the words are painted. */
function paintAccount() {
  $('#profile-toggle').dataset.tLabel = signedOut() ? 'signIn' : 'profile';
  $('#sign-out').hidden = !root.dataset.account || signedOut();
  $('#delete-all').hidden = signedOut();
}

async function signOut() {
  const response = await fetch('/api/me/sign-in', { method: 'DELETE', headers: { 'content-type': 'application/json' } }).catch(() => null);
  if (!response?.ok) return setText($('#sign-out span'), words().signOutFailed);
  // Every open tab hears it, this one too, and starts again (start.js).
  new BroadcastChannel('forget').postMessage('signed out');
}

function wireSignIn() {
  // Google refuses its sign-in in the browser inside another app, such as KakaoTalk. Android marks such a browser with "wv".
  // On an iPhone or iPad it does not call itself Safari.
  const { userAgent } = navigator;
  $('#sign-in-inside-app').hidden = !/; wv\)/.test(userAgent) && !(/iPhone|iPad/.test(userAgent) && !userAgent.includes('Safari/'));
  $('#sign-in-close').addEventListener('click', () => $('#sign-in').close());
  $('#to-google').addEventListener('click', () => keepWriting(sendAfterSignIn));
  $('#sign-out').addEventListener('click', signOut);
}
