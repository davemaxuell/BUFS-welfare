'use strict';

// ───────────────────────────────────────────── the run

/** Reads newline-delimited JSON from a fetch body, one parsed object per line. */
async function* ndjson(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const lines = buffer.split('\n');
    buffer = done ? '' : lines.pop();
    for (const line of lines) if (line.trim()) yield JSON.parse(line);
    if (done) return;
  }
}

function resultOf(line) {
  if (!line) return null;
  if (line.type !== 'done') return { kind: line.type, message: line.message, seconds: line.seconds, raw: line };
  return {
    raw: line,
    kind: 'done',
    // Older conversations may contain just the answer. Leave its outcome neutral.
    ok: line.status == null ? line.success : line.status === 'completed' && line.success !== false,
    status: line.status ?? 'completed',
    completion: line.completion,
    answer: line.answer,
    seconds: line.seconds,
  };
}

const post = (path, data) => fetch(path, {
  method: 'POST',
  headers: { 'content-type': 'application/json', 'accept-language': state.lang },
  body: JSON.stringify(data),
});
const questionAt = () => location.pathname.split('/t/')[1];
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// This controller only detaches an observer. The Stop button makes a separate, authenticated request.
let observer;
async function follow(turn) {
  observer?.abort();
  const { signal } = (observer = new AbortController());
  let delay = 500;
  while (!signal.aborted && !turn.result) {
    try {
      const response = await fetch(`/api/runs/${turn.runId}/events?after=${turn.steps.length}`, { signal });
      if (response.status === 401 || response.status === 404) {
        state.issue = 'unavailable';
        state.opening = true;
        render();
        return;
      }
      if (!response.ok) throw new Error();
      for await (const line of ndjson(response.body)) {
        if (signal.aborted) return;
        if (state.issue === 'reconnecting') state.issue = '';
        delay = 500;
        if (line.type === 'goal') {
          turn.goal ??= line.goal;
        } else if (line.type === 'usage') {
          turn.usage = line;
        } else if (line.type === 'step') {
          if (line.seq === turn.steps.length + 1) turn.steps.push(line.text);
        } else if (line.type === 'running' || line.type === 'queued') {
          turn.status = line.type;
          turn.queuePosition = line.queue_position;
          if (line.started_at) turn.startedAt = line.started_at * 1000;
        } else {
          // A second tab may have replaced this search while this page was open.
          if (line.type === 'superseded' && !state.sending) return openQuestion();
          turn.result = resultOf(line);
          state.blockedUntil = line.until ?? state.blockedUntil;
          DailyLimit.load();
          if ($('#recent-disclosure').open) loadRecent();
        }
        render();
      }
      if (!turn.result) throw new Error();
    } catch {
      if (signal.aborted) return;
      state.issue = 'reconnecting';
      render();
      await wait(delay);
      delay = Math.min(delay * 2, 5000);
    }
  }
}

/** `sent` says that this page has just sent the last question. It stands in the chat already, see `showSent`. */
function showThread(thread, sent) {
  // A thread opened from a link or a reload is history, so its turns paint quietly instead of arriving.
  if (!sent && !turnNodes.length) paintedWords = null;
  state.conversationId = thread.conversation_id;
  state.blockedUntil = thread.blocked_until ?? 0;
  state.opening = state.sending = false;
  state.turns = thread.turns.map((item, i) => {
    // Preserve the object held by an expanded step log or trace.
    const turn = state.turns[i] ?? { stepsOpen: false, traceOpen: false };
    return Object.assign(turn, {
      // A saved link or restored thread never starts a connection.
      fresh: Boolean(sent && i === thread.turns.length - 1),
      messageId: item.message_id,
      runId: item.run_id,
      task: item.task,
      goal: item.goal ?? null,
      steps: item.steps,
      status: item.status,
      usage: item.usage ?? null,
      queuePosition: item.queue_position,
      startedAt: (item.started_at ?? item.created_at) * 1000,
      createdAt: item.created_at == null ? null : item.created_at * 1000,
      result: resultOf(item.result),
      notices: item.notices ?? [],
      retry: Boolean(item.retry),
    });
  });
  render();
  if (!sent) {
    const index = state.turns.findIndex(turn => turn.messageId === thread.message_id);
    turnNodes[index]?.root.scrollIntoView({ block: 'start' });
  }
  if (isRunning()) follow(lastTurn());
  else if (sent) DailyLimit.load(); // it ended before this page could follow it
}

/** Goes up whenever the page leaves a chat. An answer of the server that comes after that belongs to no chat on the screen. */
let chatNo = 0;

/** Ends what belongs to the chat that was open. It stays in view until the next `render`, which draws the next chat without motion. */
function leaveChat() {
  chatNo++;
  observer?.abort();
  clearThoroughHint();
  pending = null; // the tab still keeps it under the address of its chat
  paintedWords = null;
  Object.assign(state, {
    conversationId: null, opening: Boolean(questionAt()), turns: [], draft: '', attached: [], goneNotices: [], issue: '', hintOpen: false,
  });
}

async function openQuestion(sent = false, issue = '') {
  const here = chatNo;
  observer?.abort();
  state.issue = '';
  try {
    const response = await fetch(`/api/messages/${questionAt()}`, { cache: 'no-store' });
    const thread = response.ok && await response.json();
    const signIn = await wantsSignIn(response);
    if (here !== chatNo) return;
    if (thread) {
      state.issue = issue;
      return showThread(thread, sent);
    }
    state.issue = signIn ? 'signInToRead' : [401, 404].includes(response.status) ? 'unavailable' : 'disconnected';
    if (signIn) askToSignIn(state.issue);
  } catch {
    if (here !== chatNo) return;
    state.issue = 'disconnected';
  }
  state.opening = true;
  state.sending = false;
  render();
}

async function stop() {
  if (!isRunning()) return;
  const turn = lastTurn();
  turn.stopping = true;
  paintWait();
  if (!turn.runId) return; // the server does not have the question yet. `send` stops it as soon as it does.
  try {
    const response = await post(`/api/runs/${turn.runId}/stop`, {});
    if (!response.ok) throw new Error();
    if (turn === lastTurn() && !turn.result) follow(turn);
  } catch {
    if (turn === lastTurn()) state.issue = 'stopFailed';
  }
  turn.stopping = false;
  render();
}

const MAX_STEPS = 30;

// A lost acknowledgement must not turn a retry into a second agent execution.
// Retain the envelope only in this tab, only until the receipt arrives.
const pendingKey = () => 'playground.send.' + location.pathname;
let pending = null;
// The server keeps no more per question (MAX_NOTICES in app/features/chat/routes.py): each one is read into every step of the research.
const MAX_ATTACHED = 5;
function rememberPending(value) {
  pending = value;
  try {
    // The cards ride beside the envelope, not in it: the envelope is what the server is sent.
    if (value) {
      sessionStorage.setItem(pendingKey(), JSON.stringify(value));
      sessionStorage.setItem(pendingKey() + '.cards', JSON.stringify(state.attached));
    } else {
      sessionStorage.removeItem(pendingKey());
      sessionStorage.removeItem(pendingKey() + '.cards');
    }
  } catch {}
}

/** Sets the notices riding with the next question, and drops a message that was about a notice no longer among them. */
function attach(notices) {
  state.attached = notices;
  state.goneNotices = state.goneNotices.filter((key) => notices.some((notice) => notice.key === key));
  if (state.issue === 'noticeGone' && state.goneNotices.length === 0) state.issue = '';
  if (state.issue === 'tooManyNotices' && notices.length < MAX_ATTACHED) state.issue = '';
}

/** Puts a notice of the panel or a saved one on the next question, or takes it off again. */
function toggleNotice(key) {
  const item = state.notices.items.find((notice) => notice.key === key) ?? state.saved.find((notice) => notice.key === key);
  if (state.attached.some((notice) => notice.key === key)) attach(state.attached.filter((notice) => notice.key !== key));
  else if (state.attached.length >= MAX_ATTACHED) state.issue = 'tooManyNotices';
  else if (item) attach([...state.attached, structuredClone(item)]);
}

async function restore() {
  const here = chatNo;
  try { pending = JSON.parse(sessionStorage.getItem(pendingKey())); } catch {}
  if (pending) {
    state.opening = true;
    render();
    try {
      const response = await fetch(`/api/messages/${pending.message_id}`);
      const thread = response.ok && await response.json();
      if (here !== chatNo) return;
      if (thread) {
        rememberPending(null);
        history.replaceState(null, '', `/t/${thread.message_id}`);
        showThread(thread, false);
        return;
      }
    } catch {}
    if (here !== chatNo) return;
    // A reload never submits a new prompt on its own. A Research-again envelope holds no words, so the draft stays as it is.
    state.draft = pending.task ?? state.draft;
    if (pending.notice_keys) {
      let cards = [];
      try { cards = JSON.parse(sessionStorage.getItem(pendingKey() + '.cards')) ?? []; } catch {}
      attach(pending.notice_keys.map((key) => cards.find((card) => card.key === key)).filter(Boolean));
    }
    state.issue = 'sendFailed';
    state.opening = Boolean(questionAt());
  }
  if (questionAt()) await openQuestion(false, state.issue);
  else render();
}

/**
 * Sends the composer's words as the next question. With `again` it asks the latest question once more for a fresh search:
 * the envelope then holds only `retry_of`, and the server takes the words and the notices from that turn.
 * The question stands in the chat at once. If the server does not take it, it leaves again and its words are back in the box.
 */
async function send(again = false) {
  const task = again ? '' : state.draft.trim();
  if ((!task && !again) || state.sending || state.opening || window.Portal.active() || isBlocked()) return;
  if (again && !lastTurn()?.result) return;
  const parent_id = lastTurn()?.messageId ?? null;
  const noticeKeys = state.attached.map((notice) => notice.key);
  const content = {
    ...(again ? { retry_of: parent_id } : { task, ...(noticeKeys.length > 0 && { notice_keys: noticeKeys }) }),
    ...(state.thorough && { thorough: true }),
  };
  // The same question keeps its number, because the server may have it although its answer was lost. The switch for a thorough
  // search can have changed since. That makes no second question of it.
  const asked = ({ parent_id, task, retry_of, notice_keys }) => JSON.stringify([parent_id, task, retry_of, notice_keys]);
  const same = pending && asked(pending) === asked({ parent_id, ...content });
  rememberPending({ message_id: same ? pending.message_id : crypto.randomUUID(), parent_id, max_steps: MAX_STEPS, ...content });
  state.sending = true;
  state.issue = '';
  clearThoroughHint();
  const answer = post('/api/messages', pending);
  answer.catch(() => {}); // what went wrong is read below, once the question stands in the chat
  if (!again) pressSend();
  const takeBack = await showSent(pending, again);
  try {
    const response = await answer;
    if (response.ok) {
      const receipt = await response.json();
      rememberPending(null);
      history.pushState(null, '', receipt.url);
      lastTurn().runId = receipt.run_id;
      if (lastTurn().stopping) await stop(); // pressed before the server had the question
      if ($('#recent-disclosure').open) loadRecent();
      return openQuestion(true, state.issue);
    }
    takeBack();
    if (response.status === 409 && questionAt()) {
      rememberPending(null);
      return openQuestion(false, 'changed');
    }
    if (await wantsSignIn(response)) {
      // Nothing has started, so nothing is on its way any more. The sign-in keeps the words.
      rememberPending(null);
      askToSignIn(again ? '' : 'signInToAsk', !again);
    } else if (response.status === 429) {
      const { limit, until = state.blockedUntil } = await response.json().catch(() => ({}));
      state.blockedUntil = until;
      // A closed box says by itself why it is closed. A device whose clock is ahead leaves it open, so there the words stand here.
      state.issue = isBlocked() ? '' : LIMIT_WORDS[limit] ?? 'queueFull';
      DailyLimit.load();
    } else if (response.status === 400 || response.status === 503) {
      const { reason, notice_keys } = await response.json().catch(() => ({}));
      if (reason === 'gone') state.goneNotices = notice_keys;
      state.issue = reason === 'gone' ? 'noticeGone' : reason === 'unreachable' ? 'noticeUnreachable' : 'sendFailed';
    } else {
      state.issue = [401, 404].includes(response.status) ? 'unavailable' : 'sendFailed';
    }
  } catch {
    takeBack();
    state.issue = 'sendFailed';
  }
  state.sending = false;
  render();
}

/** Puts a question into the chat before the server has it. Returns what takes it out again and brings its words and notices back. */
async function showSent({ message_id, task }, again) {
  const { draft, attached, turns } = state;
  const now = Date.now();
  const turn = {
    ...(again ? { task: lastTurn().task, notices: lastTurn().notices } : { task, notices: attached }),
    messageId: message_id, runId: null, status: 'sending', retry: again, fresh: true, startedAt: now, createdAt: now,
    goal: null, steps: [], usage: null, result: null, stepsOpen: false, traceOpen: false,
  };
  const display = () => {
    if (!wide.matches) foldMenu(); // a notice can be attached from a section that covers the chat on a phone
    state.turns = [...turns, turn];
    if (!again) {
      state.draft = '';
      attach([]);
    }
    render();
  };
  if (uiMotion.allowed) {
    if (app.dataset.task === '') {
      paintComposer(words(), 'home'); // the box takes no more letters from here on
      await dissolveHome();
    }
    flySent(display, again);
  } else {
    display();
  }
  return () => {
    if (lastTurn() !== turn) return;
    // Only this question goes. The cards before it stay as they are, with whatever is open in them.
    if (turnNodes.length > turns.length) turnNodes.pop().root.remove();
    // The box may still glide to the foot of the chat. Its place is the home screen again, and there it must not move under a finger.
    for (const part of [form, $('#daily-limit')]) for (const glide of part.getAnimations()) glide.cancel();
    state.turns = turns;
    if (!again) {
      state.draft = draft;
      attach(attached);
    }
  };
}

let suppressArrivalScroll = false;

/** Dissolves the home welcome & examples upward, keeping the sidebar and composer steady. */
async function dissolveHome() {
  const nodes = [...document.querySelectorAll('.hero, #closing-soon, .examples, #ask-hint')].filter(
    (node) => !node.hidden && !node.hasAttribute('data-empty') && !node.hasAttribute('data-dismissed'),
  );
  const exits = nodes.map((node) =>
    node.animate(
      [
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
        { opacity: 0, transform: 'translate3d(0, -4px, 0)' },
      ],
      { duration: uiMotion.quick, easing: uiMotion.ease, fill: 'forwards' },
    ),
  );
  // An animation never ends while the browser draws nothing, as in a tab that nobody sees. The question does not wait for that.
  await Promise.race([Promise.allSettled(exits.map((exit) => exit.finished)), wait(2 * uiMotion.quick)]);
  for (const exit of exits) exit.cancel();
}

function pressSend() {
  submit.removeAttribute('data-pop');
  void submit.offsetWidth;
  submit.setAttribute('data-pop', '');
  submit.addEventListener('animationend', () => submit.removeAttribute('data-pop'), { once: true });
}

/**
 * Orchestrates the prompt-sent motion purely on the GPU compositor (transform + opacity) without full-viewport snapshots:
 * on Home -> Chat the composer glides smoothly into the bottom dock while the sent bubble rises cleanly into place; on
 * follow-ups the composer stays steady, prior turns glide up by the exact scroll delta, and the new bubble lifts in smoothly.
 */
function flySent(display, again = false) {
  const wasHome = app.dataset.task === '';
  const fromInput = input.getBoundingClientRect();
  const fromForm = form.getBoundingClientRect();
  const beforeScrollY = window.scrollY;

  // Suppress app.css's delayed dock/wait CSS rise animations so every piece moves once in lockstep.
  $('#dock').dataset.quiet = '';
  $('#wait').dataset.quiet = '';

  suppressArrivalScroll = true;
  try {
    display();
  } finally {
    suppressArrivalScroll = false;
  }

  const turnRoot = turnsEl.querySelector('.turn:last-child');
  const bubble = turnRoot?.querySelector('.student');
  const timeEl = turnRoot?.querySelector('.turn-time');
  const retryEl = turnRoot?.querySelector('.turn-again');
  const noticesEl = turnRoot?.querySelector('.turn-notices');

  if (turnRoot) turnRoot.scrollIntoView({ block: 'nearest', behavior: 'instant' });
  const deltaScroll = window.scrollY - beforeScrollY;
  const duration = again ? uiMotion.regular : uiMotion.enter;

  // Measure final layout coordinates BEFORE applying any transforms so bubble + turns stay strictly monotonic.
  const toBubble = bubble?.getBoundingClientRect();
  const dockTop = $('#dock').getBoundingClientRect().top;

  if (deltaScroll !== 0) {
    turnsEl.animate(
      [{ transform: `translate3d(0, ${deltaScroll}px, 0)` }, { transform: 'translate3d(0, 0, 0)' }],
      { duration, easing: uiMotion.glide },
    );
  }

  if (bubble && toBubble) {
    bubble.dataset.landing = '';
    const launchAnchorY = wasHome ? fromInput.top : Math.min(fromInput.top, dockTop + 8);
    const rise = again ? 22 : Math.max(24, Math.min(180, launchAnchorY - toBubble.top));
    const startScreenY = toBubble.top + rise;
    const dy = startScreenY - (toBubble.top + deltaScroll);
    const rawDx = fromInput.left - toBubble.left;
    const dx = again ? 0 : Math.max(-36, Math.min(0, rawDx * 0.1));

    bubble.style.transformOrigin = '100% 100%';
    const move = bubble.animate(
      [
        { transform: `translate3d(${dx}px, ${dy}px, 0) scale(${again ? 0.99 : 0.98})` },
        { transform: 'translate3d(0, 0, 0) scale(1)' },
      ],
      { duration, easing: uiMotion.glide },
    );
    bubble.animate([{ opacity: 0 }, { opacity: 1 }], { duration: uiMotion.state, easing: uiMotion.glide });
    move.finished.catch(() => {}).finally(() => {
      bubble.style.transformOrigin = '';
      bubble.dataset.quiet = '';
    });
  }

  for (const meta of [timeEl, retryEl, noticesEl]) {
    if (!meta || meta.hidden) continue;
    meta.dataset.quiet = '';
    meta.animate(
      [
        { opacity: 0, transform: 'translate3d(0, 8px, 0)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      ],
      { duration: uiMotion.regular, delay: 40, easing: uiMotion.glide, fill: 'backwards' },
    );
  }

  if (wasHome) {
    const toForm = form.getBoundingClientRect();
    const formDy = Math.max(-260, Math.min(260, fromForm.bottom - toForm.bottom));
    if (Math.abs(formDy) > 4) {
      for (const part of [form, $('#daily-limit')]) {
        part.animate(
          [{ transform: `translate3d(0, ${formDy}px, 0)` }, { transform: 'translate3d(0, 0, 0)' }],
          { duration, easing: uiMotion.glide },
        );
        part.animate([{ opacity: 0.72 }, { opacity: 1 }], { duration: uiMotion.state, easing: uiMotion.glide });
      }
    }
    for (const action of [$('#new-question'), $('#new-chat')]) {
      if (!action || action.hidden) continue;
      action.animate([{ opacity: 0 }, { opacity: 1 }], { duration: uiMotion.regular, delay: 50, easing: uiMotion.glide, fill: 'backwards' });
    }
  }

  const waitEl = $('#wait');
  if (waitEl && !waitEl.hidden) {
    waitEl.animate(
      [
        { opacity: 0, transform: 'translate3d(0, 10px, 0)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      ],
      { duration: uiMotion.regular, delay: wasHome ? 80 : 40, easing: uiMotion.glide, fill: 'backwards' },
    );
  }
}
