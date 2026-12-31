'use strict';

// A filter by board carries the board's Korean label, which is the same in either language.
const BOARD = 'board:';
const MAX_NOTICE_CHANGES = 5;

// Keep only the public fields that can change a student's decision. Never nest earlier revisions.
function noticeVersion({ title, deadline, closes_at, next_steps }) {
  return {
    title: { ko: title.ko, en: title.en },
    deadline: deadline ?? null,
    closes_at: deadline ? closes_at ?? null : null,
    next_steps: (next_steps ?? []).map(({ day, closes_at, what }) => ({
      day, closes_at: closes_at ?? null, what: { ko: what.ko, en: what.en },
    })),
  };
}

// What the university changes. The other words come from the AI, which can phrase the same thing anew whenever it reads the page.
const noticeFacts = ({ title, deadline, closes_at, next_steps }) => JSON.stringify([
  title.ko, deadline, closes_at, next_steps.map((step) => [step.day, step.closes_at]),
]);

function updatedNotice(kept, live) {
  // The hour and the later dates came after the first saved notices. What this browser never knew has not changed.
  const unknown = { closes_at: kept.deadline === live.deadline ? live.closes_at : null, next_steps: live.next_steps };
  const before = noticeVersion({ ...unknown, ...kept });
  const current = noticeVersion(live);
  const fresh = { ...kept, url: live.url, board: live.board, posted: live.posted, ...current };
  if (noticeFacts(current) !== noticeFacts(before)) {
    fresh.changes = [{ on: AcademicCalendar.today(), before }, ...(kept.changes ?? [])].slice(0, MAX_NOTICE_CHANGES);
    fresh.unreadChange = true;
  }
  return fresh;
}

/** What is stored is not trusted: an entry that is not a whole notice is dropped, so one bad value cannot break the panel. */
function readSaved() {
  const list = store.readJson('saved');
  const both = (value) => typeof value?.ko === 'string' && typeof value?.en === 'string';
  const day = (value) => /^\d{4}-\d{2}-\d{2}$/.test(value);
  const whole = (n) => typeof n?.key === 'string' && /^https?:\/\//.test(n.url) && both(n.title) && both(n.board) && day(n.posted)
    && (n.deadline === null || day(n.deadline)) && Number.isFinite(n.saved_at);
  const hour = (value) => value === null || /^(([01]\d|2[0-3]):[0-5]\d|24:00)$/.test(value);
  // The hour and the later dates came after the first saved notices. A wrong one costs only itself, never the entry.
  const sound = ({ closes_at, next_steps, changes, unreadChange, ...notice }) => {
    if (hour(closes_at)) notice.closes_at = closes_at;
    if (Array.isArray(next_steps)) {
      notice.next_steps = next_steps
        .filter((step) => day(step?.day) && both(step.what))
        .slice(0, 3)
        .map((step) => ({ ...step, closes_at: hour(step.closes_at) ? step.closes_at : null }));
    }
    if (Array.isArray(changes)) {
      const valid = (v) => both(v?.title) && (v.deadline === null || day(v.deadline)) && hour(v.closes_at)
        && Array.isArray(v.next_steps) && v.next_steps.length <= 3
        && v.next_steps.every((step) => day(step?.day) && both(step.what) && hour(step.closes_at));
      notice.changes = changes.slice(0, MAX_NOTICE_CHANGES)
        .filter((entry) => day(entry?.on) && valid(entry.before))
        .map(({ on, before }) => ({ on, before: noticeVersion(before) }));
      if (unreadChange === true && notice.changes.length) notice.unreadChange = true;
    }
    return notice;
  };
  return Array.isArray(list) ? list.filter(whole).map(sound).sort((a, b) => b.saved_at - a.saved_at) : [];
}

const writeSaved = () => store.write('saved', JSON.stringify(state.saved));

function readNoticeTab() {
  try {
    return sessionStorage.getItem('playground.noticeTab') === 'saved' ? 'saved' : 'top';
  } catch {
    return 'top';
  }
}

function readNoticeFilter() {
  let id = null;
  try {
    id = sessionStorage.getItem('playground.noticeFilter');
  } catch {}
  return id === 'mine' || id === 'soon' || id?.startsWith(BOARD) ? id : 'all';
}

/**
 * What is new: the keys of the notices the student has seen, each with the time. There are none on a first visit, when
 * nothing counts as new. A notice that is not among them gets a dot, and the dot stays for the whole visit.
 */
function readSeen() {
  const seen = store.readJson('seen');
  return seen && typeof seen === 'object' && !Array.isArray(seen) ? seen : null;
}
