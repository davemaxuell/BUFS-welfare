'use strict';

/** Fade a temporary copy so the answer can take the wait bar’s place immediately. */
function fadeOutWait(waitEl) {
  const rect = waitEl.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const ghost = waitEl.cloneNode(true);
  ghost.removeAttribute('id');
  ghost.className = 'wait-ghost';
  ghost.setAttribute('aria-hidden', 'true');
  ghost.inert = true;
  for (const node of ghost.querySelectorAll('[id]')) node.removeAttribute('id');
  ghost.style.left = `${rect.left}px`;
  ghost.style.top = `${rect.top}px`;
  ghost.style.width = `${rect.width}px`;
  document.body.append(ghost);
  const anim = ghost.animate(
    [
      { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      { opacity: 0, transform: 'translate3d(0, 4px, 0)' },
    ],
    { duration: uiMotion.state, easing: uiMotion.ease, fill: 'forwards' },
  );
  anim.finished.catch(() => {}).finally(() => ghost.remove());
}

/** After this time without an answer of the server the wait card says that the question is still being sent, in ms. */
const SLOW_SEND_MS = 3000;

/** Follows the running turn's research for the student's wait card, and paints again when a held message is due. */
const waitProgress = typeof WaitProgress === 'undefined' ? null : WaitProgress.watch({ onChange: () => paintWait() });

function liveStats(t, usage) {
  if (!usage) return '';
  const { limits, tokens } = usage;
  const range = (value, limit) => limit == null ? value : `${value}/${limit}`;
  const count = range((tokens.input + tokens.output).toLocaleString(), limits.max_tokens?.toLocaleString());
  const cap = limits.max_usd;
  const cost = range(`$${usage.cost_usd.toFixed(4)}`, cap == null ? null : `$${Number.isInteger(cap * 100) ? cap.toFixed(2) : cap}`);
  const label = t.liveStats(range(usage.steps, usage.max_steps), count, cost);
  const status = usage.usage_incomplete ? t.incomplete : usage.in_flight ? t.inFlight : '';
  return [label, status].filter(Boolean).join(' · ');
}

function paintWait() {
  const turn = lastTurn();
  if (!isRunning()) return waitProgress?.stop();
  const t = words();
  const browsing = turn.goal || turn.steps.length;
  const elapsedMs = Math.max(0, Date.now() - turn.startedAt);
  // A question stands here before the server has it, see `send`. The card says so only if that takes unusually long.
  const slow = !turn.runId && elapsedMs > SLOW_SEND_MS;
  const live = state.mode !== 'student' || turn.status === 'queued' ? null : waitProgress?.view(turn, state.lang);
  const waiting = turn.queuePosition ? t.queuePlace(turn.queuePosition) : t.queued;
  const detail = state.mode === 'developer' ? liveStats(t, turn.usage) : live?.detail;
  const label = $('#work-label'), more = $('#work-detail');
  setText(label, slow ? t.sending : turn.status === 'queued' ? waiting : live ? live.line : browsing ? t.working : t.understanding);
  setText(more, detail ?? '');
  more.hidden = !detail;
  if (live?.fresh) {
    WaitProgress.fade(label);
    if (detail) WaitProgress.fade(more);
  }
  $('#wait .wait-hint').hidden = !browsing;
  const limit = state.mode === 'developer' && turn.usage?.limits.max_seconds;
  setText($('#clock'), limit ? `${clock(elapsedMs)} / ${clock(limit * 1000)}` : clock(elapsedMs));
  $('#stop').disabled = Boolean(turn.stopping);
}

const input = $('#ask-text');
const chatLimit = input.maxLength;
const form = $('#ask');
const submit = form.querySelector('button[type="submit"]');

/** How long the thorough-search note stays popped up after switching it on, in ms. */
const THOROUGH_HINT_MS = 3000;
let thoroughHintTimer = 0;

function clearThoroughHint() {
  if (thoroughHintTimer) {
    clearTimeout(thoroughHintTimer);
    thoroughHintTimer = 0;
  }
  state.thoroughHint = false;
}

function showThoroughHint() {
  clearThoroughHint();
  state.thoroughHint = true;
  thoroughHintTimer = setTimeout(() => {
    thoroughHintTimer = 0;
    state.thoroughHint = false;
    render();
  }, THOROUGH_HINT_MS);
}

function buildAttachment(key) {
  const card = h(
    'div',
    { className: 'ask-notice' },
    h('span', { className: 'ask-notice-tile' }, icon('notices')),
    h('span', { className: 'ask-notice-text' }, h('span', { className: 'ask-notice-board' }), h('span', { className: 'ask-notice-title' })),
    h('button', { type: 'button', className: 'ask-notice-remove icon-button small' }, icon('close')),
  );
  card.dataset.cardKey = key;
  card.querySelector('button').dataset.removeNotice = key;
  return card;
}

/**
 * Brings the attachment row in line with `state.attached` without redrawing it. A new notice's card is appended and springs in,
 * a cleared one folds away and is dropped when its transitions end, and the cards that stay are only relabelled.
 */
function paintAttached(t) {
  const row = $('#ask-notices');
  const standing = new Map([...row.querySelectorAll('.ask-notice')].map((card) => [card.dataset.cardKey, card]));
  let newest = null;
  let firstGone = null;
  for (const { key, board, title } of state.attached) {
    let card = standing.get(key);
    if (card) {
      standing.delete(key);
      delete card.dataset.leaving; // on its way out it turns around, as when the server refuses the question right away
    } else {
      card = newest = buildAttachment(key);
      row.append(card);
    }
    const gone = state.goneNotices.includes(key);
    if (gone && !card.hasAttribute('data-gone')) firstGone ??= card;
    card.toggleAttribute('data-gone', gone);
    setText(card.querySelector('.ask-notice-board'), gone ? t.noticeGoneTag : board[state.lang]);
    setText(card.querySelector('.ask-notice-title'), title[state.lang]);
    const remove = card.querySelector('.ask-notice-remove');
    const label = `${t.removeNotice}: ${title[state.lang]}`;
    if (remove.title !== label) {
      remove.title = label;
      remove.setAttribute('aria-label', label);
    }
  }
  for (const card of standing.values()) {
    card.dataset.leaving = '';
    settled(card).then(() => 'leaving' in card.dataset && card.remove());
  }
  row.toggleAttribute('data-empty', state.attached.length === 0);
  // The row scrolls sideways to the newest card. The first card that the student must take off comes before it, and by its start: the
  // row snaps to card starts and would pull any other position away.
  const bring = () => {
    if (!firstGone) return row.scrollWidth > row.clientWidth && row.scrollTo({ left: row.scrollWidth, behavior: uiMotion.scroll });
    const box = row.getBoundingClientRect(), card = firstGone.getBoundingClientRect();
    if (card.left < box.left || card.right > box.right) firstGone.scrollIntoView({ behavior: uiMotion.scroll, block: 'nearest', inline: 'start' });
  };
  // A new card is still narrow when it is appended. Without one or a marked one nothing is measured, because this runs on every redraw.
  if (newest) settled(newest).then(bring);
  else if (firstGone) bring();
}

function paintComposer(t, view) {
  const records = window.Portal.composer();
  // A card that is open can be finished. It asks the server itself before anything new.
  const closed = !records && isBlocked();
  const label = records ? (records.ready ? records.question ?? t.recordQuestion : t.recordDraft)
    : view === 'home' ? t.askLabel : view === 'working' ? t.updating : t.followUp;
  setText($('#ask-label'), label);
  const info = records ? (records.ready ? t.recordReady : t.recordWaiting)
    : window.Portal.active() ? t.recordEnded : '';
  setText($('#ask-info'), info);
  $('#ask-info').parentElement.hidden = !info;
  form.toggleAttribute('data-private', !!records);
  // The dock is already in use when a portal takes over. Skip its entrance animation.
  if (records) $('#dock').dataset.quiet = '';
  input.maxLength = records ? records.limit ?? 500 : chatLimit;
  if (records) input.spellcheck = false;
  else input.removeAttribute('spellcheck');
  const count = state.attached.length;
  input.placeholder = records ? label : count > 1 ? t.askAboutNotices : count ? t.askAboutNotice : view === 'home' ? t.askPlaceholder : label;
  if (!records) paintAttached(t);
  // A card answers from the student's own records, so there is nothing to search more thoroughly.
  const thorough = $('#thorough-switch');
  thorough.hidden = !!records;
  thorough.disabled = closed;
  thorough.setAttribute('aria-checked', String(state.thorough));
  if (records || closed || !state.thorough) clearThoroughHint();
  $('#thorough-hint').hidden = !state.thoroughHint;
  const draft = (records ?? state).draft;
  if (input.value !== draft) input.value = draft;
  input.readOnly = state.sending || closed || window.Portal.opening();
  submit.disabled = state.sending || closed || !draft.trim() || (window.Portal.active() && !records?.ready);
  form.setAttribute('aria-busy', String(state.sending));
  // A chat that is not there yet says so first. It can be opened during a block.
  const note = closed && !state.opening ? 'limitMisuse'
    : state.issue || (state.opening ? 'opening' : '');
  $('#message-status').hidden = !note;
  const words = note === 'limitMisuse' ? limitNote({ until: state.blockedUntil })
    : note === 'noticeGone' && state.goneNotices.length > 1 ? t.noticesGone : t[note];
  const [what, then] = (note && words.replace('{n}', MAX_ATTACHED).replace('{count}', state.goneNotices.length)).split('\n');
  // Nothing of the chat is here yet: shapes stand in its place, or why it did not open and the button that leads on.
  const bare = view === 'opening' && !state.turns.length;
  $('#message-status').className = !bare ? '' : note === 'opening' ? 'visually-hidden' : 'empty';
  fill($('#message-status span'), bare ? h('strong', {}, what) : what, then ? ` ${then}` : null);
  $('#retry').classList.toggle('small', !bare);
  $('#retry').hidden = note !== 'disconnected';
  $('#sign-in-to-read').hidden = note !== 'signInToRead';
  $('#leave-chat').hidden = note !== 'unavailable';
  $('#hint-toggle').setAttribute('aria-expanded', String(state.hintOpen));
  $('#hint-text').hidden = !state.hintOpen;
  Skills.paint();
}

// ───────────────────────────────────────────── input


function wireComposer() {
  input.addEventListener('input', () => {
    const records = window.Portal.composer();
    if (records) {
      records.draft = input.value;
      submit.disabled = !records.ready || !records.draft.trim();
      return;
    }
    state.draft = input.value;
    if (['sendFailed', 'queueFull', 'changed', 'noticeUnreachable', 'limitRoadmap', 'limitRoadmapEveryone'].includes(state.issue)) state.issue = '';
    // Only what follows the words in the box. With the whole page drawn for every key, a slow phone lags behind the typing.
    paintComposer(words(), viewOf());
    paintRoads();
  });

  input.addEventListener('keydown', (event) => {
    if (Skills.key(event)) return;
    // Enter that commits an IME composition (Korean, Japanese, Chinese) is not a send.
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    if (!submit.disabled) form.requestSubmit();
  });

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (window.Portal.active()) return window.Portal.composer()?.submit();
    send();
  });

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !state.thoroughHint) return;
    clearThoroughHint();
    render();
  });

}
