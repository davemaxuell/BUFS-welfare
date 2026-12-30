'use strict';

/** Fades out a retiring wait bar smoothly on the compositor while `#wait` hides immediately for layout and tests. */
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
      { opacity: 0, transform: 'translate3d(0, 8px, 0)' },
    ],
    { duration: 200, easing: 'cubic-bezier(0.4, 0, 1, 1)', fill: 'forwards' },
  );
  anim.finished.catch(() => {}).finally(() => ghost.remove());
}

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
  const live = state.mode === 'student' && turn.status !== 'queued' ? waitProgress?.view(turn, state.lang) : null;
  const waiting = turn.queuePosition ? t.queuePlace(turn.queuePosition) : t.queued;
  const detail = state.mode === 'developer' ? liveStats(t, turn.usage) : live?.detail;
  setText($('#work-label'), turn.status === 'queued' ? waiting : live ? live.line : browsing ? t.working : t.understanding);
  setText($('#work-detail'), detail ?? '');
  $('#work-detail').hidden = !detail;
  if (live?.fresh) {
    WaitProgress.fade($('#work-label'));
    if (!$('#work-detail').hidden) WaitProgress.fade($('#work-detail'));
  }
  $('#wait .wait-hint').hidden = !browsing;
  const elapsed = clock(Math.max(0, Date.now() - turn.startedAt));
  const limit = state.mode === 'developer' && turn.usage?.limits.max_seconds;
  setText($('#clock'), limit ? `${elapsed} / ${clock(limit * 1000)}` : elapsed);
}

const input = $('#ask-text');
const chatLimit = input.maxLength;
const form = $('#ask');
const submit = form.querySelector('button[type="submit"]');
const publicOptIn = h('input', { type: 'checkbox', autocomplete: 'off' });
const publicText = h('span');
const publicChoice = h('label', { className: 'public-choice', hidden: true }, publicOptIn, publicText);
if (document.documentElement.hasAttribute('data-deepseek')) {
  form.querySelector('.composer-row').prepend(publicChoice);
  $('#hint-text [data-t="askHint"]').dataset.t = 'publicAskHint';
}
let publicExample = '';

function choosePublicExample() {
  publicExample = state.draft;
  publicOptIn.checked = true;
}

function publicSubmission() {
  return publicChoice.isConnected && !publicChoice.hidden && publicOptIn.checked
    && (!publicExample || state.draft === publicExample);
}

function buildAttachment(key) {
  const card = h(
    'div',
    { className: 'ask-notice' },
    h('span', { className: 'ask-notice-tile' }, icon('notices')),
    h('span', { className: 'ask-notice-text' }, h('span', { className: 'ask-notice-board' }), h('span', { className: 'ask-notice-title' })),
    h('button', { type: 'button', className: 'ask-notice-remove' }, icon('close')),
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
  const standing = new Map([...row.querySelectorAll('.ask-notice:not([data-leaving])')].map((card) => [card.dataset.cardKey, card]));
  let newest = null;
  let firstGone = null;
  for (const { key, board, title } of state.attached) {
    let card = standing.get(key);
    if (card) {
      standing.delete(key);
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
    settled(card).then(() => card.remove());
  }
  row.toggleAttribute('data-empty', state.attached.length === 0);
  // The new card is still narrow when it is appended, so the row scrolls to it once it has its full width.
  if (newest) settled(newest).then(() => row.scrollWidth > row.clientWidth && row.scrollTo({ left: row.scrollWidth, behavior: 'smooth' }));
  // The row scrolls sideways, so the first card the student must take off is brought into sight, by its start: the row
  // snaps to card starts and would pull any other position away.
  const box = row.getBoundingClientRect(), card = firstGone?.getBoundingClientRect();
  if (card && (card.left < box.left || card.right > box.right)) firstGone.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'start' });
}

function paintComposer(t, view) {
  const records = window.Portal.composer();
  publicChoice.hidden = view !== 'home' || !!records || window.Portal.active();
  // A card that is open can be finished. It asks the server itself before anything new.
  const closed = !records && isBlocked();
  publicOptIn.disabled = state.sending || closed;
  if (publicChoice.hidden || !state.draft || (publicExample && publicExample !== state.draft)) {
    publicExample = '';
    publicOptIn.checked = false;
  }
  setText(publicText, state.lang === 'ko' ? '공개 질문 · 프로필 없이 DeepSeek 사용' : 'Public question · Use DeepSeek without my profile');
  publicChoice.title = state.lang === 'ko'
    ? '개인정보는 입력하지 마세요. Google Gemini가 답변을 확인할 수 있어요.'
    : 'Leave out personal details. Google Gemini may review the answer.';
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
  const draft = (records ?? state).draft;
  if (input.value !== draft) input.value = draft;
  input.readOnly = state.sending || closed;
  submit.disabled = state.sending || closed || !draft.trim() || (window.Portal.active() && !records?.ready);
  form.setAttribute('aria-busy', String(state.sending));
  // A chat that is not there yet says so first. It can be opened during a block.
  const note = closed && !state.opening ? 'limitMisuse'
    : state.issue || (state.opening ? 'opening' : state.sending && state.sendingSlow ? 'sending' : '');
  $('#message-status').hidden = !note;
  const words = note === 'limitMisuse' ? limitNote({ until: state.blockedUntil })
    : note === 'noticeGone' && state.goneNotices.length > 1 ? t.noticesGone : t[note];
  setText($('#message-status span'), note ? words.replace('{n}', MAX_ATTACHED).replace('{count}', state.goneNotices.length) : '');
  $('#retry').hidden = note !== 'disconnected';
  $('#hint-toggle').setAttribute('aria-expanded', String(state.hintOpen));
  $('#hint-unread').hidden = state.hintSeen;
  $('#hint-text').hidden = !state.hintOpen;
}

// ───────────────────────────────────────────── input


function wireComposer() {
  publicOptIn.addEventListener('change', () => { publicExample = ''; });
  input.addEventListener('input', () => {
    if (publicExample) {
      publicExample = '';
      publicOptIn.checked = false;
    }
    const records = window.Portal.composer();
    if (records) {
      records.draft = input.value;
      submit.disabled = !records.ready || !records.draft.trim();
      return;
    }
    state.draft = input.value;
    if (['sendFailed', 'queueFull', 'changed', 'noticeUnreachable'].includes(state.issue)) state.issue = '';
    render();
  });

  input.addEventListener('keydown', (event) => {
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

}
