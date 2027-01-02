'use strict';

/*
 * Recent chats. `recentChats` is the one list the menu is drawn from, in the server's order: pinned first, then newest.
 * A reload, a rename, a pin and a deletion each edit it and call `paintRecent`, which reconciles the rows in place by
 * conversation id. A row that stays is the same node, and a row that moves glides to its new place (FLIP), so a small
 * action never looks like a refresh.
 */

/** @typedef {{conversation_id: string, message_id: string, status: string, title: string, renamed: boolean, pinned: boolean, updated_at: number}} Chat */

/** @type {Chat[]} */
let recentChats = [];
let recentLoaded = false;
let recentSeq = 0;
// Chats whose DELETE is in flight, so a reload of the list does not bring a folding row back.
const deletingChats = new Set();
let deleteNoteTimer = 0;

const GROUP_WORDS = {
  pinned: 'recentPinned', today: 'recentToday', yesterday: 'recentYesterday', week: 'recentWeek', month: 'recentMonth', older: 'recentOlder', results: 'recentResults',
};
const chatById = (id) => recentChats.find((chat) => chat.conversation_id === id);
const recentQuery = () => $('#recent-search').value.trim();

/** The heading a chat sits under: Pinned, else the calendar day (local time) it was last active. */
function groupOf(chat, now = new Date()) {
  if (chat.pinned) return 'pinned';
  const day = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const days = Math.round((day(now) - day(new Date(chat.updated_at * 1000))) / DAY_MS);
  return days <= 0 ? 'today' : days === 1 ? 'yesterday' : days <= 7 ? 'week' : days <= 30 ? 'month' : 'older';
}

/** The groups of chats, made on the first paint. Below them is the place for what stands there when there are none. */
function recentGroups() {
  const list = $('#recent-list');
  if (!list.firstElementChild) list.replaceChildren(h('div', { className: 'recent-groups' }), h('div', { className: 'empty', hidden: true }));
  return list.firstElementChild;
}

/** Says in the place of the chats why there are none, with the parts of `instead`. Without them it says nothing. */
function recentInstead(...parts) {
  const place = recentGroups().nextElementSibling;
  $('#recent-disclosure').removeAttribute('data-loading');
  place.className = 'empty';
  place.hidden = !parts.length;
  fill(place, ...parts);
}

function recentOnTheWay(text) {
  const place = recentGroups().nextElementSibling;
  $('#recent-disclosure').setAttribute('data-loading', '');
  place.className = 'visually-hidden';
  place.hidden = false;
  setText(place, text);
}

/** Puts `nodes` in order under `parent`, moving only what is out of place, so a node that stays keeps its focus. */
function arrange(parent, nodes) {
  let next = parent.firstElementChild;
  for (const node of nodes) {
    if (node === next) next = next.nextElementSibling;
    else parent.insertBefore(node, next);
  }
}

function recentRow() {
  const more = h('button', { type: 'button', className: 'recent-more icon-button' }, icon('more'));
  more.setAttribute('aria-haspopup', 'menu');
  more.setAttribute('aria-expanded', 'false');
  return h('li', {}, h('div', { className: 'recent-row' }, h('a', {}, h('span', { className: 'recent-text' })), more));
}

function recentSection(key) {
  const section = h('section', { className: 'recent-group' }, h('h3'), h('ul'));
  section.dataset.group = key;
  return section;
}

/** Marks the row of the open chat. Right after a send the page has its new address before it knows the chat's id. */
function markRow(li) {
  const link = li.querySelector('a');
  if (li.dataset.id === state.conversationId || link.getAttribute('href') === location.pathname) link.setAttribute('aria-current', 'page');
  else link.removeAttribute('aria-current');
}

function updateRow(li, chat, t) {
  li.dataset.id = chat.conversation_id;
  const link = li.querySelector('a');
  const href = `/t/${chat.message_id}`;
  if (link.getAttribute('href') !== href) link.setAttribute('href', href);
  setText(link.querySelector('.recent-text'), chat.title);
  markRow(li);
  const pin = link.querySelector('.recent-pin');
  if (chat.pinned && !pin) link.prepend(h('span', { className: 'recent-pin' }, icon('pushpin')));
  else if (!chat.pinned) pin?.remove();
  let dot = link.querySelector('.recent-running');
  if (['queued', 'running'].includes(chat.status)) {
    dot ??= link.appendChild(h('span', { className: 'recent-running' }));
    dot.title = chat.status === 'queued' ? t.queued : t.working;
  } else {
    dot?.remove();
  }
  const more = li.querySelector('.recent-more');
  more.setAttribute('aria-label', `${t.chatActions} · ${chat.title}`);
  more.title = t.chatActions;
}

/**
 * Draws `recentChats`. Rows and headings are measured first and last, and the ones that moved start where they were and
 * spring to where they are. A row that is new pops in; the first fill of the list plays nothing.
 */
function paintRecent() {
  const t = words();
  const groups = recentGroups();
  const searching = recentQuery() !== '';
  const buckets = new Map();
  for (const chat of recentChats) {
    const key = searching ? 'results' : groupOf(chat);
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(chat);
  }
  const keys = Object.keys(GROUP_WORDS).filter((key) => buckets.has(key));

  const active = document.activeElement;
  const before = new Map([...groups.querySelectorAll('li:not([data-leaving]), h3')].map((node) => [node, node.getBoundingClientRect().top]));
  for (const node of before.keys()) node.getAnimations().forEach((animation) => animation.id === 'flip' && animation.cancel());

  const rows = new Map([...groups.querySelectorAll('li')].map((li) => [li.dataset.id, li]));
  const wanted = new Set(recentChats.map((chat) => chat.conversation_id));
  for (const [id, li] of rows) if (!wanted.has(id)) li.remove();
  const sections = new Map([...groups.children].map((section) => [section.dataset.group, section]));
  const placed = new Set();
  const ordered = keys.map((key) => {
    const section = sections.get(key) ?? recentSection(key);
    setText(section.firstElementChild, t[GROUP_WORDS[key]]);
    arrange(section.lastElementChild, buckets.get(key).map((chat) => {
      const li = rows.get(chat.conversation_id) ?? recentRow();
      updateRow(li, chat, t);
      placed.add(li);
      return li;
    }));
    return section;
  });
  for (const [key, section] of sections) if (!keys.includes(key)) section.remove();
  arrange(groups, ordered);
  if (active && active !== document.activeElement && groups.contains(active)) active.focus({ preventScroll: true });
  if (openRow && !openRow.isConnected) openRow = null;
  recentInstead(...(recentChats.length ? [] : searching ? instead('search', t.noResults) : instead('history', t.noHistory)));

  if (!uiMotion.allowed || !before.size) return;
  for (const [node, top] of before) {
    if (!node.isConnected) continue;
    const dy = top - node.getBoundingClientRect().top;
    if (Math.abs(dy) > 1) node.animate({ translate: [`0 ${dy}px`, '0 0'] }, { duration: uiMotion.regular, easing: uiMotion.glide, id: 'flip' });
  }
  for (const li of placed) if (!before.has(li)) li.animate({ opacity: [0, 1], scale: [0.98, 1] }, { duration: uiMotion.regular, easing: uiMotion.glide });
}

/** Replaces `recentChats` with the server's list, keeping a row that is folding away, where it was, until its request settles. */
function adoptRecent(fetched) {
  const next = [...fetched];
  recentChats.forEach((chat, at) => {
    if (deletingChats.has(chat.conversation_id) && !next.some((other) => other.conversation_id === chat.conversation_id)) next.splice(Math.min(at, next.length), 0, chat);
  });
  recentChats = next;
  recentLoaded = true;
}

/** Fills the recent chats in the menu while that section is open: when it opens, when a question is sent or answered, on a language switch and as the search box changes. */
async function loadRecent() {
  const t = words();
  const seq = ++recentSeq;
  const groups = recentGroups();
  $('#recent-search').placeholder = t.searchChats;
  if (signedOut()) return recentInstead(...instead('person', t.signInForChats, h('button', { type: 'button', onclick: () => askToSignIn() }, t.signIn)));
  if (!recentLoaded && !groups.firstElementChild) recentOnTheWay(t.loadingChats);
  const query = recentQuery();
  try {
    const response = await fetch(`/api/conversations${query ? `?q=${encodeURIComponent(query)}` : ''}`, { cache: 'no-store' });
    if (!response.ok) throw new Error();
    const fetched = await response.json();
    if (seq !== recentSeq) return;
    adoptRecent(fetched);
    paintRecent();
  } catch {
    if (seq !== recentSeq || groups.firstElementChild) return;
    recentInstead(...instead('warning', t.chatsFailed, retryButton(loadRecent)));
  }
}

function noteRecent(text) {
  const note = $('#recent-status');
  clearTimeout(deleteNoteTimer);
  note.textContent = text;
  if (text) deleteNoteTimer = setTimeout(() => { note.textContent = ''; }, 6000);
}

/**
 * Folds `item` (a whole chat from the server, or just the fields that changed) into the list and repaints it. A chat keeps
 * its place unless it is pinned or unpinned: the newest pin leads, and an unpinned chat goes back among the rest by its day.
 */
function mergeChat(item) {
  const at = recentChats.findIndex((chat) => chat.conversation_id === item.conversation_id);
  if (at < 0) return;
  const was = recentChats[at];
  const chat = { ...was, ...item };
  recentChats.splice(at, 1);
  if (chat.pinned === was.pinned) {
    recentChats.splice(at, 0, chat);
  } else if (chat.pinned) {
    recentChats.unshift(chat);
  } else {
    const to = recentChats.findIndex((other) => !other.pinned && other.updated_at <= chat.updated_at);
    recentChats.splice(to < 0 ? recentChats.length : to, 0, chat);
  }
  paintRecent();
}

/** The chat as the server now has it, or null when the request failed. */
const patchChat = (id, body) => fetch(`/api/conversations/${encodeURIComponent(id)}`, {
  method: 'PATCH',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
}).then((response) => (response.ok ? response.json() : null), () => null);

/** Pinning moves the row to its new group before the server answers, and moves it back if the server says no. */
async function togglePin(li) {
  const id = li.dataset.id;
  const chat = chatById(id);
  if (!chat) return;
  const pinned = !chat.pinned;
  mergeChat({ conversation_id: id, pinned });
  const item = await patchChat(id, { pinned });
  if (item) {
    mergeChat(item);
  } else {
    mergeChat({ conversation_id: id, pinned: !pinned });
    noteRecent(words().pinFailed);
  }
}

/** The row's title becomes a field of the same size. Enter or leaving it saves, Escape keeps the old name. */
function startRename(li) {
  const chat = chatById(li.dataset.id);
  const link = li.querySelector('a');
  if (!chat || li.querySelector('.recent-rename')) return;
  const field = h('input', { type: 'text', className: 'recent-rename', value: chat.title, maxLength: 80 });
  field.setAttribute('aria-label', words().renameLabel);
  field.enterKeyHint = 'done';
  field.autocomplete = 'off';
  link.hidden = true;
  link.after(field);
  field.focus();
  field.select();
  let finished = false;
  const finish = (save, refocus) => {
    if (finished) return;
    finished = true;
    const value = field.value;
    field.remove();
    link.hidden = false;
    if (refocus) link.focus({ preventScroll: true });
    if (save) renameChat(li, value);
  };
  field.addEventListener('keydown', (event) => {
    // Enter that commits an IME composition (Korean, Japanese, Chinese) is not a save.
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Enter') {
      event.preventDefault();
      finish(true, true);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      finish(false, true);
    }
  });
  field.addEventListener('blur', () => finish(true, false));
}

/** An empty name goes back to the chat's first question (the server answers with it). */
async function renameChat(li, value) {
  const id = li.dataset.id;
  const chat = chatById(id);
  const typed = value.trim();
  if (!chat || typed === chat.title || (!typed && !chat.renamed)) return;
  const title = typed.slice(0, 80);
  const before = { conversation_id: id, title: chat.title, renamed: chat.renamed };
  if (title) mergeChat({ conversation_id: id, title, renamed: true });
  const item = await patchChat(id, { title: title || null });
  if (item) {
    mergeChat(item);
  } else {
    mergeChat(before);
    noteRecent(words().renameFailed);
  }
}

/*
 * A chat's menu is one popover that opens beside the row's ⋯ button. Delete takes two taps: the first turns the item
 * into a red question, and the second deletes. The question goes back to the plain word on Escape, a tap elsewhere,
 * leaving the item, closing the menu, or after four seconds. Only one button is armed at a time, and the same goes for
 * "delete all chats" in the settings and "clear profile" in the profile.
 */
let armedDelete = null;
let menuRow = null;
let menuToggledOff = false;

function armDelete(button) {
  disarmDelete();
  armedDelete = { button, timer: setTimeout(disarmDelete, 4000) };
  button.toggleAttribute('data-armed', true);
}

function disarmDelete() {
  if (!armedDelete) return;
  const { button, timer } = armedDelete;
  armedDelete = null;
  clearTimeout(timer);
  button.removeAttribute('data-armed');
}

function openMenu(li) {
  const menu = $('#recent-menu');
  const more = li.querySelector('.recent-more');
  const chat = chatById(li.dataset.id);
  if (!chat) return;
  const t = words();
  menuRow = li;
  disarmDelete();
  for (const other of document.querySelectorAll('.recent-more[aria-expanded="true"]')) other.setAttribute('aria-expanded', 'false');
  setText($('#recent-pin-text'), chat.pinned ? t.unpinChat : t.pinChat);
  menu.showPopover();
  const anchor = more.getBoundingClientRect();
  const left = Math.max(8, Math.min(anchor.right - menu.offsetWidth, innerWidth - menu.offsetWidth - 8));
  const below = anchor.bottom + 4 + menu.offsetHeight <= innerHeight - 8;
  menu.style.left = `${left}px`;
  menu.style.top = `${below ? anchor.bottom + 4 : Math.max(8, anchor.top - 4 - menu.offsetHeight)}px`;
  menu.style.transformOrigin = `${anchor.right - left}px ${below ? '0' : '100%'}`;
  more.setAttribute('aria-expanded', 'true');
  menu.querySelector('[role="menuitem"]').focus();
}

function menuAct(act, button) {
  const li = menuRow;
  if (!li) return;
  if (act === 'delete' && button !== armedDelete?.button) {
    armDelete(button);
    return;
  }
  $('#recent-menu').hidePopover();
  li.querySelector('.recent-more').focus({ preventScroll: true });
  if (act === 'rename') startRename(li);
  else if (act === 'pin') togglePin(li);
  else deleteChat(li);
}

/** The row folds away while the request runs and leaves the list only once the server agrees, so a failure can spring it back. */
async function deleteChat(li) {
  const id = li.dataset.id;
  const here = chatNo;
  const open = state.conversationId === id || li.querySelector('a[aria-current]') !== null;
  const hadFocus = li.contains(document.activeElement);
  const links = [...$('#recent-list').querySelectorAll('li:not([data-leaving]) a')];
  const at = links.indexOf(li.querySelector('a'));
  const neighbour = links[at + 1] ?? links[at - 1];
  disarmDelete();
  noteRecent('');
  deletingChats.add(id);
  const request = fetch(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE', headers: { 'content-type': 'application/json' } })
    .then((response) => response.status === 204, () => false);
  li.dataset.leaving = '';
  li.inert = true;
  const folded = Promise.allSettled(li.getAnimations().map((animation) => animation.finished));
  const [, deleted] = await Promise.all([folded, request]);
  deletingChats.delete(id);
  if (!deleted) {
    if (li.isConnected) {
      li.inert = false;
      delete li.dataset.leaving;
      settleRow(li, 0);
      if (hadFocus) li.querySelector('.recent-more').focus({ preventScroll: true });
    } else {
      loadRecent();
    }
    noteRecent(words().deleteFailed);
    return;
  }
  recentChats = recentChats.filter((chat) => chat.conversation_id !== id);
  ApplicationPlans.load();
  paintRecent();
  if (here !== chatNo) return; // The server can take seconds while it still works on an answer. The student has gone on to another chat.
  if (open) {
    rememberPending(null);
    return visit('/');
  }
  if (hadFocus) (neighbour?.isConnected ? neighbour : $('#recent-disclosure > summary')).focus();
}

/** Every chat goes, including those the list does not show. The rows fold away together, and an open chat takes the page home. */
async function deleteAllChats() {
  disarmDelete();
  noteRecent('');
  const settings = $('#settings');
  if (settings.matches(':popover-open')) settings.hidePopover();
  const doomed = recentChats.map((chat) => chat.conversation_id);
  const rows = [...document.querySelectorAll('#recent-list li')];
  const sections = [...document.querySelectorAll('#recent-list .recent-group')];
  const here = chatNo;
  const open = location.pathname.startsWith('/t/');
  for (const id of doomed) deletingChats.add(id);
  const request = fetch('/api/conversations', { method: 'DELETE', headers: { 'content-type': 'application/json' } })
    .then((response) => response.status === 204, () => false);
  for (const node of [...rows, ...sections]) node.dataset.leaving = '';
  for (const li of rows) li.inert = true;
  const folded = Promise.allSettled(rows.flatMap((li) => li.getAnimations().map((animation) => animation.finished)));
  const [, deleted] = await Promise.all([folded, request]);
  for (const id of doomed) deletingChats.delete(id);
  if (!deleted) {
    for (const node of [...rows, ...sections]) delete node.dataset.leaving;
    for (const li of rows) li.inert = false;
    noteRecent(words().deleteAllFailed);
    return;
  }
  // Meanwhile the student may have gone on. A new chat stays. Another one from the list is gone too.
  recentChats = recentChats.filter((chat) => !doomed.includes(chat.conversation_id));
  for (const section of sections) delete section.dataset.leaving; // the new chat can stand in one of them
  ApplicationPlans.load();
  paintRecent();
  if (here === chatNo ? open : doomed.includes(state.conversationId)) {
    rememberPending(null);
    visit('/');
  }
}

/*
 * Swipe a row left with a finger or a pen and it follows, uncovering Pin and Delete behind it. Let go past 40% of the
 * buttons' width and they stay; swipe past 60% of the row and the chat is deleted; anything less snaps back. Every
 * release is a fast spring that starts at full speed. A mouse uses the ⋯ menu.
 */
const SWIPE_SLOP = 8;
const SWIPE_OPEN = 0.4;
const SWIPE_DELETE = 0.6;
let swipe = null;
let openRow = null;
let swipedAt = -Infinity; // the time starts at 0 with the page, and a tap right after that is no swipe
const rowOf = (li) => li.querySelector('.recent-row');
const rowShift = (row) => parseFloat(getComputedStyle(row).translate) || 0;

function swipeActions(li) {
  const t = words();
  let actions = li.querySelector('.recent-actions');
  if (!actions) {
    actions = h('div', { className: 'recent-actions' },
      h('button', { type: 'button', className: 'recent-act recent-act-pin' }),
      h('button', { type: 'button', className: 'recent-act recent-act-delete' }));
    actions.inert = true;
    li.prepend(actions);
  }
  const [pin, remove] = actions.children;
  setText(pin, chatById(li.dataset.id)?.pinned ? t.unpinChat : t.pinChat);
  setText(remove, t.deleteItem);
  remove.setAttribute('aria-label', t.deleteChat);
  return actions;
}

/** Moves the row to `target` px (0 closed, negative open) from wherever it is, on a quick spring that starts fast. */
function settleRow(li, target) {
  const row = rowOf(li);
  const from = rowShift(row);
  row.getAnimations().forEach((animation) => animation.cancel());
  row.style.translate = target ? `${target}px` : '';
  li.removeAttribute('data-full');
  li.toggleAttribute('data-open', target !== 0);
  delete li.dataset.swiping;
  const actions = li.querySelector('.recent-actions');
  if (actions) actions.inert = !target;
  if (target) openRow = li;
  else if (openRow === li) openRow = null;
  if (from !== target && uiMotion.allowed) {
    row.animate({ translate: [`${from}px 0`, `${target}px 0`] }, { duration: uiMotion.state, easing: uiMotion.glide });
  }
}

/** A full swipe: the row leaves the way it was heading, and the chat goes through the usual fold-away. */
function swipeDelete(li) {
  settleRow(li, -rowOf(li).offsetWidth);
  openRow = null;
  deleteChat(li);
}

function endSwipe(event, cancelled) {
  if (!swipe || event.pointerId !== swipe.id) return;
  const { li, active, width, reach, base, x, samples } = swipe;
  swipe = null;
  if (!active) return;
  swipedAt = performance.now();
  const [startedAt, startedX] = samples[0];
  const [endedAt, endedX] = samples.at(-1);
  const speed = endedAt > startedAt ? (endedX - startedX) / (endedAt - startedAt) : 0;
  if (cancelled) settleRow(li, base);
  else if (x <= -SWIPE_DELETE * width) swipeDelete(li);
  else if (x <= -SWIPE_OPEN * reach || (speed < -0.5 && x < -0.25 * reach)) settleRow(li, -reach);
  else settleRow(li, 0);
}

function wireRecent() {
  const list = $('#recent-list');
  const menu = $('#recent-menu');
  const search = $('#recent-search');
  const clear = $('#recent-search-clear');
  let searchTimer = 0;
  const clearSearch = () => {
    search.value = '';
    clear.hidden = true;
    clearTimeout(searchTimer);
    loadRecent();
    search.focus();
  };

  let swallowTap = false;
  document.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.matches('.recent-more')) {
      if (menuToggledOff) menuToggledOff = false;
      else openMenu(button.closest('li'));
    } else if (button.dataset.recentAct) {
      menuAct(button.dataset.recentAct, button);
    } else if (button.matches('.recent-act-pin')) {
      const li = button.closest('li');
      settleRow(li, 0);
      togglePin(li);
    } else if (button.matches('.recent-act-delete')) {
      swipeDelete(button.closest('li'));
    } else if (button === clear) {
      clearSearch();
    } else if (button.id === 'delete-all') {
      if (button === armedDelete?.button) deleteAllChats();
      else armDelete(button);
    } else if (button.id === 'clear-profile') {
      if (button === armedDelete?.button) clearProfile();
      else armDelete(button);
    }
  });
  // A tap on the ⋯ of the row whose menu is open closes the menu; the light dismiss has already done it by the click.
  document.addEventListener('pointerdown', (event) => {
    menuToggledOff = menu.matches(':popover-open') && event.target.closest('.recent-more')?.closest('li') === menuRow;
    if (armedDelete && !armedDelete.button.contains(event.target)) disarmDelete();
    // As on iOS, a tap elsewhere in the list only closes a row swiped open: it does not also open the chat it lands on.
    swallowTap = Boolean(openRow && !openRow.contains(event.target) && event.target.closest('#recent-list'));
    if (openRow && !openRow.contains(event.target)) settleRow(openRow, 0);
  }, true);
  document.addEventListener('click', (event) => {
    if (!swallowTap) return;
    swallowTap = false;
    event.preventDefault();
    event.stopPropagation();
  }, true);
  document.addEventListener('keydown', (event) => event.key === 'Escape' && disarmDelete());
  document.addEventListener('focusout', (event) => event.target === armedDelete?.button && disarmDelete());
  $('#settings').addEventListener('toggle', (event) => event.newState === 'closed' && disarmDelete());

  menu.addEventListener('toggle', (event) => {
    if (event.newState !== 'closed') return;
    disarmDelete();
    menuRow?.querySelector('.recent-more')?.setAttribute('aria-expanded', 'false');
    menuRow = null;
  });
  walkMenu(menu);
  // The menu stands where its row was, so it closes once the row moves.
  $('#notice-panel').addEventListener('scroll', () => menu.matches(':popover-open') && menu.hidePopover(), { capture: true, passive: true });

  search.addEventListener('input', () => {
    clear.hidden = !search.value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadRecent, 200);
  });
  search.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !search.value) return;
    event.preventDefault();
    clearSearch();
  });

  list.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'mouse' || !event.isPrimary || event.target.closest('input, .recent-actions')) return;
    const row = event.target.closest('.recent-row');
    if (!row || row.parentElement.hasAttribute('data-leaving')) return;
    const base = rowShift(row);
    row.getAnimations().forEach((animation) => animation.cancel());
    row.style.translate = base ? `${base}px` : '';
    swipe = { li: row.parentElement, row, id: event.pointerId, x0: event.clientX, y0: event.clientY, base, x: base, active: false, samples: [[event.timeStamp, base]] };
  });
  list.addEventListener('pointermove', (event) => {
    if (!swipe || event.pointerId !== swipe.id) return;
    const dx = event.clientX - swipe.x0;
    const dy = event.clientY - swipe.y0;
    if (!swipe.active) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < SWIPE_SLOP) return;
      if (Math.abs(dy) > Math.abs(dx)) {
        swipe = null;
        return;
      }
      const actions = swipeActions(swipe.li);
      swipe.active = true;
      swipe.width = swipe.row.offsetWidth;
      swipe.reach = [...actions.children].reduce((sum, button) => sum + button.offsetWidth, 0);
      swipe.x0 += Math.sign(dx) * SWIPE_SLOP;
      if (openRow && openRow !== swipe.li) settleRow(openRow, 0);
      swipe.li.dataset.swiping = '';
      swipe.row.setPointerCapture(event.pointerId);
    }
    const moved = swipe.base + event.clientX - swipe.x0;
    swipe.x = moved > 0 ? moved * 0.25 : Math.max(moved, -swipe.width);
    swipe.row.style.translate = `${swipe.x}px 0`;
    swipe.li.toggleAttribute('data-full', swipe.x <= -SWIPE_DELETE * swipe.width);
    swipe.samples.push([event.timeStamp, swipe.x]);
    if (swipe.samples.length > 5) swipe.samples.shift();
  });
  list.addEventListener('pointerup', (event) => endSwipe(event, false));
  list.addEventListener('pointercancel', (event) => endSwipe(event, true));
  // A swipe's last touch is not a tap on the chat under it, and a tap on an open row closes it instead of opening the chat.
  list.addEventListener('click', (event) => {
    const row = event.target.closest('.recent-row');
    if (!row) return;
    const closing = openRow !== null && row === rowOf(openRow);
    if (!closing && performance.now() - swipedAt > 400) return;
    event.preventDefault();
    event.stopPropagation();
    if (closing) settleRow(openRow, 0);
  }, true);
}
