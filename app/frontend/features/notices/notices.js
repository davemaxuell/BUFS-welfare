'use strict';

/**
 * @typedef {{ko: string, en: string}} Both
 * @typedef {{day: string, closes_at: string | null, what: Both}} NextStep what someone who applied must still do, by that day and hour
 * @typedef {{key: string, url: string, board: Both, title: Both, posted: string, deadline: string | null, closes_at?: string | null, next_steps?: NextStep[]}} NoticeItem
 *   `closes_at` is the 'HH:MM' in Korea on the deadline day. Notices saved earlier, and an older server's, have neither it nor `next_steps`.
 * @typedef {NoticeItem & {saved_at: number}} SavedNotice
 */

const SOON = 7; // days: a date this near is in the warning colour and in the closing-soon filter
/** The line at a notice's foot: closing soon in the warning colour, a later deadline, that it has closed, or that it is new. */
function noticeWhen(item, t) {
  if (item.deadline) {
    if (AcademicCalendar.passed(item.deadline, item.closes_at)) return { text: t.noticeClosed, soon: false, closed: true };
    const days = AcademicCalendar.daysUntil(item.deadline);
    const say = (name) => (item.closes_at ? t[`${name}At`].replace('{time}', item.closes_at) : t[name]);
    if (days === 0) return { text: say('closesToday'), soon: true, near: true };
    if (days === 1) return { text: say('closesTomorrow'), soon: true, near: true };
    if (days <= SOON) return { text: say('closesSoon').replace('{n}', days), soon: true, near: days <= AcademicCalendar.NEAR };
    return { text: say('closesOn').replace('{date}', monthDay(item.deadline)), soon: false };
  }
  if (AcademicCalendar.daysUntil(item.posted) >= -2) return { text: t.newPost, soon: false };
  return null;
}

/** Which of these notices' dates are over. It changes when an hour passes, so it is part of what decides a repaint. */
const datesOver = (items) => items.map((item) => AcademicCalendar.noticeDates(item).map(({ day, time }) => AcademicCalendar.passed(day, time)));

function stepLine({ day, closes_at: time, what }, t) {
  const when = time ? `${monthDay(day)}${state.lang === 'en' ? ',' : ''} ${time}` : monthDay(day);
  const text = t.nextStep.replace('{when}', when).replace('{what}', () => what[state.lang]);
  return h('p', { className: 'notice-step', textContent: text });
}

/** What the list says while it is on its way, when it is empty and when it could not be read. Older notices stay below such a message. */
function paintListState(t) {
  const { status, checking, items } = state.notices;
  const place = $('#notice-status');
  const failed = status === 'error';
  const waiting = !items.length && (status === 'loading' || (checking && !failed));
  const top = state.noticeTab === 'top';
  $('#notice-disclosure').toggleAttribute('data-loading', waiting && top);
  place.hidden = !top || Boolean(items.length && !failed);
  if (place.hidden) return;
  // The server needs a minute for its first notices. Then the words stand over the shapes, or nobody would know what takes so long.
  place.className = waiting ? (checking ? 'list-note' : 'visually-hidden') : items.length ? 'callout tone-warning' : 'empty';
  if (waiting) setText(place, checking ? t.noticesChecking : t.noticesLoading);
  else if (items.length) fill(place, h('span', {}, t.noticesError.split('\n')[0]), retryButton(retryNotices, 'small'));
  else fill(place, ...instead(failed ? 'warning' : 'megaphone', failed ? t.noticesError : t.noticesEmpty, failed ? retryButton(retryNotices) : null));
}

function retryNotices() {
  state.notices.status = 'loading';
  render();
  loadNotices();
}

let paintedNotices = '';
function paintNotices(t) {
  const notices = state.notices;
  const tab = state.noticeTab;
  paintListState(t);
  // Whole items, today's date in Korea and what is over, so an edit, a new day or a passed hour repaints a page left open.
  const painted = JSON.stringify([state.lang, AcademicCalendar.today(), notices.items, datesOver(notices.items)]);
  if (painted !== paintedNotices) {
    paintedNotices = painted;
    rebuildNotices(t);
  }
  paintSaved(t);
  const section = $('#notice-disclosure');
  section.dataset.tab = tab;
  for (const button of section.querySelectorAll('[data-notice-tab]')) button.setAttribute('aria-pressed', String(button.dataset.noticeTab === tab));
  const count = state.saved.length;
  setText($('#saved-tab'), count ? t.tabSavedCount.replace('{n}', count) : t.tabSaved);
  paintChangedBadge();
  fill($('#saved-status'), ...instead('bookmark', t.savedEmpty));
  $('#saved-status').hidden = tab !== 'saved' || count > 0;
  // Attaching, bookmarking and the new dots only update the cards in place, so the cards never replay their arrival.
  const saved = new Set(state.saved.map((notice) => notice.key));
  const { keeps } = noticeFilter();
  const kept = new Set([...state.notices.items, ...state.saved].filter((item) => keeps(item, t)).map((item) => item.key));
  paintFilter(t, kept);
  for (const card of section.querySelectorAll('.notice-list > li:not([data-leaving])')) {
    const key = card.dataset.noticeCard;
    card.hidden = !kept.has(key);
    card.toggleAttribute('data-unseen', state.unseen.has(key));
    const mine = card.querySelector('.notice-mine');
    const suits = state.labels.get(key);
    mine.hidden = !suits;
    if (suits) {
      mine.dataset.label = suits;
      mine.classList.toggle('tone-brand', suits === 'group');
      mine.classList.toggle('tone-informative', suits !== 'group');
      setText(mine, suits === 'group' ? t.noticeForMe : t.noticeSuits);
    }
    const attached = state.attached.some((notice) => notice.key === key);
    const ask = card.querySelector('.notice-ask');
    ask.setAttribute('aria-pressed', String(attached));
    ask.setAttribute('aria-disabled', String(!attached && state.attached.length >= MAX_ATTACHED));
    setIcon(ask, attached ? 'i-check' : 'i-plus');
    setText(ask.querySelector('.notice-ask-label'), attached ? t.noticeAttached : t.askNotice);
    paintBookmark(card.querySelector('.notice-save'), saved.has(key), t);
  }
  for (const keep of document.querySelectorAll('#watch-list .watch-save')) paintBookmark(keep, saved.has(keep.dataset.saveKey), t);
}

function paintBookmark(keep, marked, t) {
  const label = marked ? t.unsaveNotice : t.saveNotice;
  keep.setAttribute('aria-pressed', String(marked));
  setIcon(keep, marked ? 'i-bookmark-fill' : 'i-bookmark');
  if (keep.title === label) return;
  keep.title = label;
  keep.setAttribute('aria-label', label);
}

function paintChangedBadge() {
  const tab = $('#saved-tab');
  const changed = state.saved.some((notice) => notice.unreadChange);
  tab.toggleAttribute('data-changed', changed);
  if (changed) tab.parentElement.setAttribute('aria-label', tab.textContent + (state.lang === 'ko' ? ' · 변경된 공지' : ' · Updated notices'));
  else tab.parentElement.removeAttribute('aria-label');
}

function noticeHistory(item) {
  if (!item.changes?.length) return null;
  const lang = state.lang;
  const ko = lang === 'ko';
  const date = (day, hour) => day ? [day, hour].filter(Boolean).join(' ') : ko ? '마감일 미정' : 'No deadline listed';
  const deadline = (v) => date(v.deadline, v.closes_at);
  const days = (v) => v.next_steps.map((s) => date(s.day, s.closes_at)).join('\n');
  const later = (v) => v.next_steps.map((s) => s.what[lang] + ' · ' + date(s.day, s.closes_at)).join('\n');
  const details = h('details', { className: 'notice-evidence notice-history' },
    h('summary', {}, ko ? '변경 내역' : 'What changed'));
  let after = noticeVersion(item);
  for (const { on, before } of item.changes) {
    const row = h('div', { className: 'notice-revision' });
    // The university writes the Korean title. Its translation can stay the same when that one changes.
    const language = before.title[lang] === after.title[lang] ? 'ko' : lang;
    for (const [name, fact, shown] of [
      [ko ? '제목' : 'Title', (v) => v.title.ko, (v) => v.title[language]],
      [ko ? '마감' : 'Deadline', deadline, deadline],
      [ko ? '신청 후 일정' : 'After applying', days, later],
    ]) {
      if (fact(before) === fact(after)) continue;
      row.append(h('span', {}, name), h('del', {}, shown(before) || '—'), h('strong', {}, shown(after) || '—'));
    }
    if (row.childElementCount) {
      row.prepend(h('small', {}, (ko ? '확인일 ' : 'Seen ') + on + ' · KST'));
      details.append(row);
    }
    after = before;
  }
  if (details.childElementCount === 1) return null;
  details.addEventListener('toggle', () => {
    if (!details.open || !item.unreadChange) return;
    const saved = readSaved();
    const current = saved.find((entry) => entry.key === item.key);
    if (!current || JSON.stringify(current.changes) !== JSON.stringify(item.changes)) return;
    delete current.unreadChange;
    state.saved = saved;
    writeSaved();
    details.removeAttribute('data-new');
    paintChangedBadge();
  });
  details.toggleAttribute('data-new', Boolean(item.unreadChange));
  return details;
}

function buildNotice(item, t) {
  const lang = state.lang;
  const when = noticeWhen(item, t);
  const link = h('a', { className: 'notice-link', href: item.url, target: '_blank', rel: 'noopener noreferrer' }, ...outward(item.title[lang]));
  const ask = h('button', { type: 'button', className: 'notice-ask small' }, icon('plus'), h('span', { className: 'notice-ask-label' }));
  ask.dataset.noticeKey = item.key;
  const keep = h('button', { type: 'button', className: 'notice-save icon-button small' }, icon('bookmark'));
  keep.dataset.saveKey = item.key;
  const dot = h('span', { className: 'notice-new' });
  dot.setAttribute('role', 'img');
  dot.setAttribute('aria-label', t.unseenNotice);
  const card = h(
    'li',
    { className: 'card' },
    h('p', { className: 'notice-meta' }, dot, h('span', { className: 'notice-category badge', textContent: item.board[lang] }), h('span', { className: 'notice-mine badge', hidden: true }), keep),
    h('h3', {}, link),
    ...(item.next_steps ?? []).filter((step) => !AcademicCalendar.passed(step.day, step.closes_at)).map((step) => stepLine(step, t)),
    noticeHistory(item),
    h(
      'div',
      { className: 'notice-foot' },
      ask,
      when && h('span', { className: `notice-change badge${when.soon ? ' soon' : ''}${when.near ? ' tone-critical' : ''}${when.closed ? ' closed' : ''}` }, icon('calendar'), h('span', { textContent: when.text })),
    ),
  );
  card.dataset.noticeCard = item.key;
  return card;
}

function rebuildNotices(t) {
  $('#notice-list').replaceChildren(...state.notices.items.map((item) => buildNotice(item, t)));
}

/** The Saved list follows `state.saved` card by card: a new bookmark is added at the top, an unsaved one folds away, and the rest stay as they are. */
function paintSaved(t) {
  const list = $('#saved-list');
  const day = AcademicCalendar.today();
  const standing = new Map([...list.children].filter((card) => !card.hasAttribute('data-leaving')).map((card) => [card.dataset.noticeCard, card]));
  state.saved.forEach((item, i) => {
    const look = JSON.stringify([state.lang, day, { ...item, unreadChange: undefined }, datesOver([item])]);
    let card = standing.get(item.key);
    standing.delete(item.key);
    if (card?.dataset.look !== look) {
      const fresh = buildNotice(item, t);
      fresh.dataset.look = look;
      card?.replaceWith(fresh);
      card = fresh;
    }
    card.querySelector('.notice-history')?.toggleAttribute('data-new', Boolean(item.unreadChange));
    const here = [...list.children].filter((other) => !other.hasAttribute('data-leaving'))[i];
    if (here !== card) list.insertBefore(card, here ?? null);
  });
  for (const card of standing.values()) foldNotice(card);
}

/** An unsaved card folds to nothing and is dropped when its transitions end; the cards below slide up as it goes. */
function foldNotice(card) {
  if (card.contains(document.activeElement)) {
    const next = [card.nextElementSibling, card.previousElementSibling].find((other) => other && !other.hasAttribute('data-leaving'));
    (next?.querySelector('.notice-save') ?? $('[data-notice-tab="saved"]')).focus({ preventScroll: true });
  }
  card.dataset.leaving = '';
  card.inert = true;
  settled(card).then(() => card.remove());
}

/** Bookmarks, or removes the bookmark of, a notice. The list is read again first, so a second tab's change is not overwritten. */
function toggleSaved(button, match) {
  const key = button.dataset.saveKey;
  state.saved = readSaved();
  const item = match ?? state.notices.items.find((notice) => notice.key === key);
  const kept = state.saved.some((notice) => notice.key === key);
  if (kept) state.saved = state.saved.filter((notice) => notice.key !== key);
  else if (item) state.saved = [{ ...structuredClone(item), deadline: item.deadline ?? null, saved_at: Date.now() }, ...state.saved].slice(0, 100);
  writeSaved();
  paintNotices(words());
  paintDates();
  button.toggleAttribute('data-pop', !kept && item !== undefined);
}

/** A notice that the server still follows, on the panel or standing by, shows today's wording and deadline in the Saved list too. */
function refreshSaved(followed) {
  let changed = false;
  state.saved = readSaved(); // another tab may have saved or removed one since
  state.saved = state.saved.map((kept) => {
    const live = followed.find((notice) => notice.key === kept.key);
    if (!live) return kept;
    const fresh = updatedNotice(kept, live);
    changed ||= JSON.stringify(fresh) !== JSON.stringify(kept);
    return fresh;
  });
  if (changed) writeSaved();
}

/** Another tab or filter starts at its top. A narrow screen scrolls the section, a wide one the whole menu. */
function showNoticesTop() {
  $('#notice-disclosure .notice-body').scrollTop = 0;
  backToHeading($('#notice-disclosure'));
}

function setNoticeTab(tab) {
  if (tab === state.noticeTab) return;
  state.noticeTab = tab;
  try {
    sessionStorage.setItem('playground.noticeTab', tab);
  } catch {}
  paintNotices(words());
  showNoticesTop();
  watchSeen();
}

/** The filter narrows both lists. */
const NOTICE_FILTERS = {
  all: { name: (t) => t.filterAll, keeps: () => true },
  mine: { name: (t) => t.filterMine, keeps: (item) => state.labels.has(item.key) },
  soon: { name: (t) => t.filterSoon, keeps: (item) => AcademicCalendar.noticeDates(item).some(({ day, time }) => AcademicCalendar.daysUntil(day) <= SOON && !AcademicCalendar.passed(day, time)) },
};

function noticeFilter(id = state.noticeFilter) {
  if (Object.hasOwn(NOTICE_FILTERS, id)) return NOTICE_FILTERS[id];
  const board = id.slice(BOARD.length);
  const from = (item) => item.board.ko === board;
  return { name: () => [...state.notices.items, ...state.saved].find(from)?.board[state.lang] ?? board, keeps: from };
}

function setNoticeFilter(id) {
  if (id === state.noticeFilter) return;
  state.noticeFilter = id;
  try {
    sessionStorage.setItem('playground.noticeFilter', id);
  } catch {}
  // Cards that come back from here on fade in. Without this they would replay the arrival of a freshly loaded page.
  $('#notice-disclosure').dataset.filtered = '';
  paintNotices(words());
  showNoticesTop();
  watchSeen();
}

const listedNotices = () => (state.noticeTab === 'saved' ? state.saved : state.notices.items);

function paintFilter(t, kept) {
  const id = state.noticeFilter;
  const name = noticeFilter().name(t);
  const listed = listedNotices();
  const count = listed.filter((item) => kept.has(item.key)).length;
  const open = $('#notice-filter');
  const label = id === 'all' ? t.filterNotices : `${t.filterNotices}: ${name}`;
  open.title = t.filterNotices;
  open.setAttribute('aria-label', label);
  open.toggleAttribute('data-on', id !== 'all');
  const on = $('#notice-filter-on');
  on.hidden = id === 'all';
  setText(on.firstElementChild, t.filterOn(name, count));
  on.setAttribute('aria-label', `${t.filterOn(name, count)}. ${t.filterOff(name)}`);
  const none = $('#notice-none');
  none.hidden = !listed.length || count > 0;
  const { saved } = state.profile;
  const noProfile = id === 'mine' && saved !== null && factsKey(saved) === factsKey(BLANK_PROFILE);
  setText(none.querySelector('p'), none.hidden ? '' : noProfile ? t.filterNoProfile : id === 'mine' ? t.filterNoneMine : t.filterNone);
  setText($('#notice-none-act'), noProfile ? t.openProfile : t.filterShowAll);
  $('#notice-none-act').dataset.act = noProfile ? 'profile' : 'all';
}

/** The menu lists the filters with how many notices of the open list each one keeps, then the boards that list has. */
function fillFilterMenu() {
  const t = words();
  const listed = listedNotices();
  const boards = new Set(listed.map((item) => BOARD + item.board.ko));
  if (state.noticeFilter.startsWith(BOARD)) boards.add(state.noticeFilter);
  const choice = (id) => {
    const { name, keeps } = noticeFilter(id);
    const button = h('button', { type: 'button', className: 'list-row' }, icon('check'), h('span', { className: 'filter-name' }, name(t)), h('span', { className: 'filter-count' }, String(listed.filter((item) => keeps(item, t)).length)));
    button.dataset.filter = id;
    button.setAttribute('role', 'menuitemradio');
    button.setAttribute('aria-checked', String(id === state.noticeFilter));
    return button;
  };
  const line = h('div', { className: 'filter-line' });
  line.setAttribute('role', 'separator');
  $('#notice-filter-menu').replaceChildren(...Object.keys(NOTICE_FILTERS).map(choice), ...(boards.size ? [line] : []), ...[...boards].map(choice));
}

function wireNoticeFilter() {
  const open = $('#notice-filter');
  const menu = $('#notice-filter-menu');
  const clear = () => {
    setNoticeFilter('all');
    open.focus({ preventScroll: true });
  };
  // This runs before the browser opens the menu, on whichever side of the button has more room.
  open.addEventListener('click', () => {
    if (menu.matches(':popover-open')) return;
    fillFilterMenu();
    const at = open.getBoundingClientRect();
    const below = at.top + at.bottom < innerHeight;
    menu.style.right = `${Math.max(8, document.documentElement.clientWidth - at.right)}px`;
    menu.style.top = below ? `${at.bottom + 4}px` : 'auto';
    menu.style.bottom = below ? 'auto' : `${innerHeight - at.top + 4}px`;
    menu.style.maxHeight = `${(below ? innerHeight - at.bottom : at.top) - 12}px`;
    menu.style.transformOrigin = `100% ${below ? '0' : '100%'}`;
  });
  menu.addEventListener('toggle', (event) => event.newState === 'open' && menu.querySelector('[aria-checked="true"]')?.focus());
  menu.addEventListener('click', (event) => {
    const id = event.target.closest('button')?.dataset.filter;
    if (!id) return;
    menu.hidePopover();
    setNoticeFilter(id);
  });
  walkMenu(menu);
  $('#notice-filter-on').addEventListener('click', clear);
  $('#notice-none-act').addEventListener('click', (event) => (event.currentTarget.dataset.act === 'profile' ? openProfile() : clear()));
}

function noteUnseen() {
  const seen = readSeen();
  if (!seen) return;
  for (const { key } of state.notices.items) if (!Object.hasOwn(seen, key)) state.unseen.add(key);
}

function markSeen() {
  const before = readSeen();
  const seen = before ?? {};
  // A notice the filter hides has not been seen. On a first visit nothing counts as new, hidden or not.
  const { keeps } = noticeFilter();
  const shown = before ? state.notices.items.filter((notice) => keeps(notice, words())) : state.notices.items;
  const fresh = shown.map((notice) => notice.key).filter((key) => !Object.hasOwn(seen, key));
  if (!fresh.length) return;
  const now = Date.now();
  for (const key of fresh) seen[key] = now;
  const newest = Object.entries(seen).sort((a, b) => b[1] - a[1]).slice(0, 300);
  store.write('seen', JSON.stringify(Object.fromEntries(newest)));
}

let seenTimer = 0;
let looked = false;
const lookingAtNotices = () => $('#notice-disclosure').open && state.noticeTab === 'top' && document.visibilityState === 'visible';

/** Today's notices count as seen once the panel has been in front of the student for a few seconds, or when they leave having looked. */
function watchSeen() {
  if (!state.notices.items.length || !lookingAtNotices()) return;
  looked = true;
  seenTimer ||= setTimeout(() => {
    seenTimer = 0;
    if (lookingAtNotices()) markSeen();
  }, 5000);
}


let noticesTimer = 0;
async function loadNotices() {
  clearTimeout(noticesTimer);
  let checking = false;
  try {
    const response = await fetch('/api/notices', { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    state.notices = { status: 'ready', checking: data.checking, items: data.items };
    checking = data.checking;
    noteUnseen();
    const followed = [...data.items, ...(data.standby ?? [])];
    state.followed = new Set(followed.map((notice) => notice.key));
    NoticeWatches.lineup(followed);
    refreshSaved(followed);
    if (ApplicationPlans.current().length) ApplicationPlans.load();
  } catch {
    state.notices = { ...state.notices, status: 'error' };
    state.followed ??= new Set();
  }
  render();
  watchSeen();
  loadLabels();
  // While the server is picking, look again shortly; otherwise every 10 minutes, so a page left open sees edits and closings.
  noticesTimer = setTimeout(loadNotices, checking ? 20_000 : 600_000);
}

let labelsAsked = 0;

/**
 * Asks which notices are for a group the student is in or close to their interests, once both the notices and the profile are here. The list and its
 * order stay the same for everyone; this only marks cards. The server remembers its answers, so asking again is free.
 */
async function loadLabels() {
  const { saved } = state.profile;
  if (!saved || state.notices.status !== 'ready' || state.notices.checking) return;
  const asked = ++labelsAsked;
  let labels = {};
  if (factsKey(saved) !== factsKey(BLANK_PROFILE)) {
    try {
      const response = await fetch('/api/notices/mine', { cache: 'no-store' });
      if (!response.ok) return;
      labels = (await response.json()).labels ?? {};
    } catch {
      return;
    }
  }
  if (asked !== labelsAsked) return;
  state.labels = new Map(Object.entries(labels));
  render();
}


function wireNotices() {
  $('#notice-disclosure').addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (button?.dataset.noticeTab) setNoticeTab(button.dataset.noticeTab);
    else if (button?.dataset.saveKey !== undefined) toggleSaved(button);
  });
  $('#notice-disclosure').addEventListener('toggle', watchSeen);
  addEventListener('pagehide', () => looked && markSeen());
  document.addEventListener('visibilitychange', () => document.visibilityState === 'hidden' && looked && markSeen());
}
