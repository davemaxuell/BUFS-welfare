'use strict';

const turnsEl = $('#turns');

/**
 * Formats a turn's timestamp as a quiet centered header (e.g. "Today at 10:36 AM" / "오늘 오전 10:36"). Without `t` it always names
 * the date, for words that stay in a chat and are read on a later day.
 */
function formatTurnTime(ms, lang, t) {
  if (!Number.isFinite(ms)) return '';
  const date = new Date(ms);
  const now = new Date();
  const dayOf = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const diffDays = Math.round((dayOf(now) - dayOf(date)) / DAY_MS);
  const h12 = date.getHours() % 12 || 12;
  const mm = String(date.getMinutes()).padStart(2, '0');
  const am = date.getHours() < 12;
  let day;
  if (t && diffDays === 0) day = t.recentToday;
  else if (t && diffDays === 1) day = t.recentYesterday;
  else if (lang === 'ko') day = date.getFullYear() === now.getFullYear()
    ? `${date.getMonth() + 1}월 ${date.getDate()}일`
    : `${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일`;
  else day = dayText(lang, date, date.getFullYear() === now.getFullYear()
    ? { month: 'short', day: 'numeric' }
    : { year: 'numeric', month: 'short', day: 'numeric' });
  return lang === 'ko' ? `${day} ${am ? '오전' : '오후'} ${h12}:${mm}` : `${day} at ${h12}:${mm} ${am ? 'AM' : 'PM'}`;
}

/** The nodes of one turn. They are made once and updated in place, so a log left open stays open and an arrival animates once. */
function buildTurn(turn, quiet) {
  const log = {
    label: h('span', { className: 'steps-label' }),
    count: h('span', { className: 'count' }),
    list: h('div'),
    shown: 0,
  };
  log.root = h('details', { className: 'steps' }, h('summary', {}, log.label, log.count), log.list);
  log.root.addEventListener('toggle', () => {
    turn.stepsOpen = log.root.open;
  });
  const live = { text: h('span', { className: 'live-text shimmer' }) };
  live.root = h('p', { className: 'progress live' }, live.text);
  const feed = h('div', { className: 'feed' }, log.root, live.root);
  const time = h('time', { className: 'turn-time' });
  const student = h('p', { className: 'student' });
  if (quiet) for (const child of [time, student, ...feed.children]) child.dataset.quiet = '';
  return { root: h('article', { className: 'turn' }, time, student, feed), time, student, feed, log, live, goal: null, trace: null, card: null, notices: null, retry: null, actions: null, tell: null };
}

function buildGoal(t, goal, quiet) {
  const summary = h('summary', {}, h('span', { className: 'steps-label' }, t.goal), h('span', {}, goal.objective));
  const body = h('div');
  for (const field of ['checks', 'constraints', 'unknowns', 'plan', 'optional_context']) {
    if (!goal[field]?.length) continue;
    const list = h(field === 'plan' ? 'ol' : 'ul', {}, ...goal[field].map(text => h('li', {}, text)));
    body.append(h('p', {}, t[field]), list);
  }
  const details = h('details', { className: 'steps goal-brief' }, summary, body);
  if (quiet) details.dataset.quiet = '';
  return details;
}

const TONES = { complete: 'confirmed', partial: 'conflicts', clarify: 'asks' };
const ICONS = { conflicts: 'warning', asks: 'info' };

function buildClarification(turn) {
  const choices = h('div', { className: 'clarify-choices' });
  let draft = '';
  for (const choice of turn.result.raw.clarification.choices) {
    const button = h('button', { type: 'button', className: 'chip' }, choice);
    button.addEventListener('click', () => {
      if (choices.hidden || turn !== lastTurn() || window.Portal.active()) return;
      // A suggestion can replace another suggestion, never the student's own draft.
      if (!input.value.trim() || input.value === draft) {
        draft = input.value = choice;
        input.dispatchEvent(new Event('input', { bubbles: true }));
      }
      input.focus();
    });
    choices.append(button);
  }
  if (choices.childElementCount) choices.append(h('small', {}, state.lang === 'ko'
    ? '답변을 골라 수정하거나 아래에 직접 입력하세요.' : 'Choose a reply to edit, or write your own below.'));
  return h('div', {}, h('p', { className: 'statement answer-text' }, turn.result.answer), choices);
}

function buildCard(t, turn, quiet) {
  const { result } = turn;
  if (result.kind === 'superseded') return h('p', { className: 'progress update-note' }, t.superseded);
  const ok = result.kind === 'done' && result.ok;
  const completion = result.kind === 'done' && result.status === 'completed' ? result.completion : null;
  const title = completion === 'clarify' ? t.clarify : completion === 'partial' ? t.partial : t.result;
  const tone = TONES[completion] ?? (ok === undefined ? '' : ok ? 'confirmed' : 'conflicts');
  const card = h('section', { className: 'answer' });
  if (quiet) card.dataset.quiet = '';
  if (result.kind === 'done') {
    if (result.raw.clarification) card.append(buildClarification(turn));
    else if (!result.answer) card.append(h('p', { className: 'none' }, t.noAnswer));
    else if (typeof AnswerView === 'undefined') card.append(h('p', { className: 'statement answer-text' }, result.answer));
    else if (result.raw.roadmap) card.append(Roadmap.render(result.raw));
    else card.append(AnswerView.render(result.answer, {
      labels: t.answerView, icon, runId: turn.runId, images: result.raw.images,
    }));
    if (ok === false && !completion) card.append(h('p', { className: 'run-note' }, t.notDone[result.status] ?? t.notDone.completed));
    const refused = limitNote(result.raw) ?? t.refused[result.raw.refusals];
    if (refused) card.append(h('p', { className: 'run-note' }, refused));
    if (result.raw.portal_only) {
      card.classList.add('portal-only');
      card.replaceChildren();
      return card;
    }
    if (result.raw.ask) card.append(AskOffice.render(result.raw.ask));
    if (result.raw.sources?.length) ApplicationPlans.append(card, turn);
  } else {
    const note = limitNote(result.raw) ?? (result.kind === 'error' ? t.failed(result.message)
      : result.kind === 'interrupted' ? t.interrupted : t.stopped(turn.steps.length));
    card.append(h('p', { className: 'run-note' }, note));
  }
  const { steps, seconds, tokens, cost_usd: cost, usage_incomplete: incomplete } = result.raw;
  const { input, cache_read: cache, output } = tokens ?? {};
  if ([steps, seconds, input, cache, output, cost].every(Number.isFinite)) {
    card.append(
      h(
        'p',
        { className: 'run-stats' },
        t.stats({
          steps,
          time: duration(state.lang, seconds),
          input: input.toLocaleString(),
          cache: cache.toLocaleString(),
          output: output.toLocaleString(),
          cost: `$${cost.toFixed(4)}${incomplete ? ' · ' + t.incomplete : ''}`,
        }),
      ),
    );
  }
  const status = h('p', { className: tone ? `answer-status ${tone}` : 'answer-status' }, ICONS[tone] ? icon(ICONS[tone]) : null, title);
  if (tone) status.dataset.tone = tone;
  card.append(h('div', { className: 'answer-foot' }, status));
  return card;
}

function paintTurn(nodes, turn, t, quiet) {
  const running = turn.result === null;
  const at = turn.createdAt ?? turn.startedAt;
  const stamp = formatTurnTime(at, state.lang, t);
  nodes.time.hidden = !stamp;
  if (stamp) {
    nodes.time.dateTime = new Date(at).toISOString();
    setText(nodes.time, stamp);
  }
  setText(nodes.student, turn.task);
  if (turn.retry && !nodes.retry) {
    nodes.retry = h('p', { className: 'turn-again' }, icon('refresh'), t.answerActions.askedAgain);
    if (quiet) nodes.retry.dataset.quiet = '';
    nodes.time.after(nodes.retry);
  }
  if (turn.notices.length && !nodes.notices) {
    nodes.notices = h(
      'div',
      { className: 'turn-notices' },
      ...turn.notices.map(({ url, board, title }) => {
        const link = h(
          'a',
          { className: 'turn-notice', href: url, target: '_blank', rel: 'noopener noreferrer' },
          icon('notices'),
          h('span', { textContent: `${board[state.lang]} · ${title[state.lang]}` }),
        );
        link.setAttribute('aria-label', `${t.turnNotice}: ${title[state.lang]}`);
        return link;
      }),
    );
    nodes.student.before(nodes.notices);
  }
  nodes.feed.toggleAttribute('data-done', !running);
  if (turn.goal && !nodes.goal) {
    nodes.goal = buildGoal(t, turn.goal, quiet);
    nodes.feed.prepend(nodes.goal);
  }

  if (!nodes.trace && turn.runId && typeof TraceView !== 'undefined') {
    nodes.trace = TraceView.mount({
      runId: turn.runId,
      running: () => turn.result === null,
      startedAt: () => turn.startedAt,
      createdAt: () => turn.createdAt,
      result: () => turn.result?.raw ?? null,
      labels: t.trace,
      open: turn.traceOpen,
      onToggle: (open) => { turn.traceOpen = open; },
    });
    if (quiet) nodes.trace.dataset.quiet = '';
    nodes.log.root.after(nodes.trace);
  }

  const { log, live } = nodes;
  log.root.hidden = turn.steps.length === 0;
  for (; log.shown < turn.steps.length; log.shown++) log.list.append(h('p', { className: 'progress' }, turn.steps[log.shown]));
  if (log.root.open !== turn.stepsOpen) log.root.open = turn.stepsOpen;
  log.root.toggleAttribute('data-worked', !running);
  setText(log.label, running || !Number.isFinite(turn.result.seconds) ? t.stepsLabel : t.worked(duration(state.lang, turn.result.seconds)));
  setText(log.count, String(turn.steps.length));

  live.root.hidden = !running || (!turn.goal && !turn.steps.length);
  setText(live.text, turn.steps.at(-1) ?? t.starting);

  if (nodes.actions) paintActions(nodes.actions, turn, t);
  if (nodes.tell) paintTell(nodes.tell, turn, t);
  if (!running && nodes.card === null) {
    nodes.card = buildCard(t, turn, quiet);
    nodes.actions = buildActions(nodes.card, turn, t);
    if (nodes.actions && turn.result.kind === 'done' && turn.result.answer) {
      const foot = nodes.card.querySelector('.answer-foot');
      nodes.tell = buildTell(turn, t);
      foot.before(...[buildBasis(turn, t), nodes.tell?.root].filter(Boolean));
      if (nodes.tell) paintTell(nodes.tell, turn, t);
    }
    if (!quiet && typeof AnswerView !== 'undefined') AnswerView.stream(nodes.card);
    nodes.feed.append(nodes.card);
    const { offer } = turn.result.raw;
    if (['student_records', 'my_bufs', 'portal_guide', 'portal_form', 'eclass', 'library', 'study_rooms'].includes(offer)) {
      const slot = h('div', { className: 'portal-slot' });
      nodes.feed.append(slot);
      window.Portal.mount(slot, turn, { portal_guide: t.portalGuide, portal_form: t.portalForm, eclass: t.eclass, library: t.library, study_rooms: t.library }[offer] ?? t.records);
    }
    turn.fresh = false;
    return true;
  }
  return false;
}

/** The words the turns on screen were drawn in. A different voice, by language or by audience, makes them all stale. */
let paintedWords = null;
/** @type {ReturnType<typeof buildTurn>[]} */
let turnNodes = [];

function paintTurns(t) {
  const reset = paintedWords !== t || turnNodes.length > state.turns.length;
  if (reset) {
    turnsEl.replaceChildren();
    turnNodes = [];
    paintedWords = t;
  }
  let arrival = null;
  state.turns.forEach((turn, i) => {
    if (!turnNodes[i]) {
      turnNodes[i] = buildTurn(turn, reset);
      turnsEl.append(turnNodes[i].root);
      if (!reset) arrival = turnNodes[i].root;
    }
    if (paintTurn(turnNodes[i], turn, t, reset) && !reset) arrival = turnNodes[i].card;
  });
  paintRoads();
  if (arrival && !suppressArrivalScroll) arrival.scrollIntoView({ block: 'nearest', behavior: uiMotion.scroll });
}

// ───────────────────────────────────────────── answer actions

/** How long a Copy tap's outcome stays on its button, in ms. */
const COPY_NOTE_MS = { copied: 1500, failed: 2500 };

/**
 * The buttons under a finished answer. `copied` is the last Copy tap's outcome while it still shows.
 * @typedef {{row: HTMLElement, copy: HTMLButtonElement, again: HTMLButtonElement, status: HTMLElement,
 *   copied: '' | 'copied' | 'failed', timer: number}} Actions
 */

/** Writes `text` to the clipboard. A page that is not secure has no clipboard API, so a selected hidden field stands in. */
async function writeClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return;
  } catch {}
  const holder = document.activeElement;
  const field = h('textarea', { value: text, readOnly: true, className: 'visually-hidden' });
  document.body.append(field);
  field.focus({ preventScroll: true });
  field.select();
  const done = document.execCommand('copy');
  field.remove();
  holder?.focus?.({ preventScroll: true });
  if (!done) throw new Error('copy refused');
}

/** What a Copy tap puts on the clipboard: the answer without Markdown, then its pictures' sources. */
function answerText(turn, t) {
  const { answer, raw } = turn.result;
  if (typeof AnswerView === 'undefined') return answer;
  return AnswerView.plainText(answer, { images: raw.images, linksHeading: t.answerActions.links, imagesHeading: t.answerActions.imageSources });
}

/** Copies the answer and shows how it went on the button for a moment. */
async function copyAnswer(turn, actions) {
  try {
    await writeClipboard(answerText(turn, words()));
    actions.copied = 'copied';
  } catch {
    actions.copied = 'failed';
  }
  clearTimeout(actions.timer);
  paintActions(actions, turn, words());
  actions.timer = setTimeout(() => {
    actions.copied = '';
    paintActions(actions, turn, words());
  }, COPY_NOTE_MS[actions.copied]);
}

/** Whether a message can go out now, so what an answer puts into the chat box is of use. */
const canAnswer = () => !(state.sending || state.opening || isBlocked() || isRunning() || window.Portal.active());

/** Brings the marks on the roadmaps in line with the chat box. A change works on the newest one of the chat, also after other questions. */
function paintRoads() {
  const newest = state.turns.findLast(({ result }) => result?.raw.roadmap);
  if (!newest) return;
  state.turns.forEach((turn, i) => {
    const road = turnNodes[i]?.card?.querySelector('.roadmap');
    if (road) Roadmap.paint(road, turn === newest && canAnswer());
  });
}

/**
 * Copy sits on every finished answer that has words. Research again only on the newest turn, and waits while a send is in
 * flight. Both live in the card, so a card with neither shows no row. Painted again on every render, in place.
 * @param {Actions} actions
 */
function paintActions({ row, copy, again, status, copied }, turn, t) {
  const words = t.answerActions;
  const note = copied === 'copied' ? words.copied : copied === 'failed' ? words.copyFailed : '';
  copy.hidden = !(turn.result.kind === 'done' && turn.result.answer);
  copy.dataset.state = copied || 'idle';
  copy.dataset.tip = note || words.copy;
  copy.setAttribute('aria-label', note || words.copyLabel);
  setIcon(copy, copied === 'copied' ? 'i-check' : 'i-copy');
  setText(status, note);
  again.hidden = turn !== lastTurn();
  again.disabled = state.sending || state.opening || isBlocked();
  const card = row.closest('.answer');
  const choices = card?.querySelector('.clarify-choices');
  if (choices) choices.hidden = !canAnswer() || turn !== lastTurn();
  setText(again.lastElementChild, turn.result.raw.clarification
    ? (state.lang === 'ko' ? '추가 정보 없이 검색' : 'Search without this detail') : words.again);
  row.hidden = copy.hidden && again.hidden;
}

/** The action row for a card that holds an answer, or null for a card that is only a note. */
function buildActions(card, turn, t) {
  if (!card.matches('.answer:not(.portal-only)')) return null;
  const copy = h('button', { type: 'button', className: 'answer-action answer-copy small ghost tip' }, icon('copy'));
  const again = h('button', { type: 'button', className: 'answer-action answer-again small ghost' }, icon('refresh'), h('span'));
  const status = h('span', { className: 'visually-hidden' });
  status.setAttribute('role', 'status');
  /** @type {Actions} */
  const actions = { row: h('div', { className: 'answer-actions' }, copy, again, status), copy, again, status, copied: '', timer: 0 };
  copy.addEventListener('click', () => copyAnswer(turn, actions));
  again.addEventListener('click', () => send(true));
  card.querySelector('.answer-foot').prepend(actions.row);
  paintActions(actions, turn, t);
  return actions;
}
