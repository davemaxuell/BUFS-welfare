'use strict';

const SURE_FOR = 4000; // as long as the other delete buttons of the app wait for the second press

// The chat page lets a student choose the dark theme.
try {
  if (localStorage.getItem('playground.theme') === 'dark') document.documentElement.dataset.theme = 'dark';
} catch {}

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

for (const box of document.querySelectorAll('.forget')) {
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
