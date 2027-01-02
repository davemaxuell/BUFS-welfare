'use strict';

/**
 * The bar under the chat box. It shows how much a student can still ask today, and the words beside it say the same.
 *
 * A server with an amount for the day sends what is left with the page. The bar asks again after every answer, after a question that
 * the server did not take, with every other chat, and when the day starts again. Without an amount there is no bar, and in developer
 * mode there is no amount.
 * @typedef {{whose: 'student' | 'everyone', share: number, questions: number, ends_in: number}} Left The amount that ends first: what is
 *   left of a whole day, from 1 down to 0, about how many questions that is, and the seconds until midnight in Korea.
 */
const DailyLimit = (() => {
  const row = $('#daily-limit');
  /** @type {Left | null} */
  let left = JSON.parse(root.dataset.dailyLimit ?? 'null');
  let asked = 0;
  let midnight = 0;

  async function load() {
    if (!left || signedOut()) return;
    const mine = ++asked;
    try {
      const response = await fetch('/api/daily-limit', { cache: 'no-store' });
      if (!response.ok) return;
      const answer = await response.json();
      if (mine === asked) show(answer.left); // otherwise a later request knows more
    } catch {} // the bar keeps what it knew
  }

  /** @param {Left | null} now */
  function show(now) {
    asked++; // a request that is still on its way knows less
    left = now;
    waitForMidnight();
    paint();
  }

  function waitForMidnight() {
    clearTimeout(midnight);
    if (left) midnight = setTimeout(load, left.ends_in * 1000);
  }

  function paint() {
    // During a block nobody can ask anything, however much is left. The chat box says so itself.
    row.hidden = !left || signedOut() || isBlocked() || form.hidden;
    if (row.hidden) return setText($('#daily-left'), '');
    showAmount(row, left);
  }

  // The tour draws an independent bar with example counts, without reading the student's balance.
  function showAmount(bar, { whose, share, questions }) {
    setText(bar.querySelector('#daily-left'), words()[whose === 'everyone' ? 'leftTogether' : 'leftToday'](questions));
    bar.dataset.left = questions > 2 ? 'enough' : questions ? 'little' : 'nothing';
    // As long as one more question can start, a little of the bar can be seen.
    bar.style.setProperty('--left', questions ? Math.max(share, 0.05) : 0);
  }

  function start() {
    waitForMidnight();
    // Other tabs and other students ask too, and a computer that slept has missed its midnight.
    document.addEventListener('visibilitychange', () => document.hidden || load());
    // What a private card asks counts as well.
    window.addEventListener('portal-composer', load);
  }

  return { start, load, show, paint, showAmount };
})();
