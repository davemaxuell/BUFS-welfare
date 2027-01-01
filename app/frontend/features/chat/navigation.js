'use strict';

/*
 * Opens a chat or a new one inside the page. A load would fetch the notices, the calendar and the profile again and draw everything
 * from nothing. Here only the chat comes from the server.
 */

/** A page that stays open for days would never get a new version of its scripts. After this time the next chat loads it, in ms. */
const RELOAD_AFTER_MS = 3_600_000;
/** The chat before stays in view for this long while the next one is on its way, in ms. Most come sooner, and a line about it would only flash. */
const HOLD_CHAT_MS = 400;
const openedAt = Date.now();
let visiting = false;
let openingTimer = 0;

/**
 * Whether the page can go on with another chat. What a private card showed is in the memory of the page, and only a load is sure to
 * remove it. A question on its way still needs this chat. Without a sign-in the server decides what there is to see. A browser that
 * the server does not know gets its cookie only with a load.
 */
const canStay = () => !state.sending && !signedOut() && state.issue !== 'unavailable' && !window.Portal.used() &&
  Date.now() - openedAt < RELOAD_AFTER_MS;

/** Opens the chat at `path`, or a new one at '/'. `back` says that the browser has changed the address already. */
async function visit(path, back = false) {
  if (!canStay()) return back ? location.reload() : location.assign(path);
  for (const open of document.querySelectorAll('dialog[open]')) open.close();
  if (!back && path !== location.pathname) history.pushState(null, '', path);
  const from = document.activeElement;
  leaveChat();
  const here = chatNo;
  const home = !questionAt();
  const rows = () => document.querySelectorAll('#recent-list li').forEach(markRow);
  rows(); // the answer to the tap. The chat itself can take a moment.
  if (!wide.matches) foldMenu();
  if (home) changeHome();
  visiting = app.inert = true; // the chat before is still in view. A tap or a key there would be about the next one.
  clearTimeout(openingTimer); // of a chat that the student did not wait for
  openingTimer = setTimeout(() => { app.inert = false; render(); }, HOLD_CHAT_MS);
  DailyLimit.load(); // a load of the page would bring along what is left today
  await restore();
  if (here !== chatNo) return; // the student has gone on
  clearTimeout(openingTimer);
  visiting = app.inert = false;
  if (signedOut()) return location.reload(); // the sign-in has just run out, and the menu still shows what belongs to the student
  rows(); // an older question of a chat has another address than its row
  if (home && !back) scrollTo({ top: 0, behavior: 'instant' });
  if ($('#recent-disclosure').open) loadRecent();
  // On a touch screen the keyboard would cover what the student came for. There a screen reader goes on at the question.
  const touch = matchMedia('(pointer: coarse)').matches;
  const asked = state.turns.findIndex(({ messageId }) => messageId === questionAt());
  const start = !touch ? input : home ? $('.hero-title') : turnNodes[asked]?.student;
  if (touch && start) start.tabIndex = -1;
  // Whoever has gone to another field in the meantime, such as the search of the menu, stays there.
  if ([from, document.body].includes(document.activeElement)) start?.focus({ preventScroll: true });
  WelcomeTour.offer(); // a student who came with the address of a chat sees the home screen for the first time now
}

function wireNavigation() {
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[href]');
    if (!link || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (link.target || link.origin !== location.origin || !/^\/(t\/[^/]+)?$/.test(link.pathname)) return;
    event.preventDefault();
    visit(link.pathname);
  });
  window.addEventListener('popstate', () => visit(location.pathname, true));
}
