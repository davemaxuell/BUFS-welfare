'use strict';

/**
 * The home screen's 곧 마감 strip: what closes or begins within two weeks, from the student's saved notices and the
 * academic calendar. A missed deadline costs a student more than a longer strip does, so nothing is left out quietly:
 * whatever is due within three days is always in sight, and a button names how many more there are. Dismissing the
 * strip hides it for the rest of the day in Korea, and brings it back as soon as a new or moved deadline appears.
 *
 * @typedef {{id: string, day: string, time?: string | null, says: 'closes' | 'until' | 'starts' | 'on', title: {ko: string, en: string}, url?: string, unconfirmed?: boolean}} Reminder
 *   One line. `day` is 'YYYY-MM-DD' and `time` the 'HH:MM' in Korea it closes at, when a notice names one. A saved notice has a `url`; a calendar date opens in the calendar. A notice is
 *   `unconfirmed` when the server no longer rechecks it, so its deadline is as old as the student's copy.
 */
const ClosingSoon = (() => {
  const AHEAD = 14; // days
  const IN_SIGHT = 3; // days
  const ROWS = 3;
  const UNDATED = 45; // days: how long a notice without a deadline counts as open, as in app/features/notices/_state.py
  const DISMISSED = 'playground.closingDismissed';
  const TEXT = {
    ko: {
      title: '곧 마감',
      left: (days) => ['오늘', '내일'][days] ?? `D-${days}`,
      closes: (day) => `${day} 마감`,
      until: (day) => `${day}까지`,
      starts: (day) => `${day} 시작`,
      on: (day) => day,
      more: (n) => `${n}개 더 보기`,
      less: '접기',
      dismiss: '곧 마감 닫기',
      check: '정확한 시간과 바뀐 일정은 공지에서 꼭 확인해 주세요.',
      undated: (n) => `저장한 공지 ${n}개는 마감일을 찾지 못했어요.`,
      unconfirmed: '확인 필요',
      failed: '학사일정을 불러오지 못했어요.',
    },
    en: {
      title: 'Closing soon',
      left: (days) => ['Today', 'Tomorrow'][days] ?? `${days} days`,
      closes: (day) => `Closes ${day}`,
      until: (day) => `Until ${day}`,
      starts: (day) => `Starts ${day}`,
      on: (day) => day,
      more: (n) => `Show ${n} more`,
      less: 'Show less',
      dismiss: 'Dismiss closing soon',
      check: 'Check the notice for the exact time and any changes.',
      undated: (n) => (n === 1 ? 'No deadline was found for 1 saved notice.' : `No deadline was found for ${n} saved notices.`),
      unconfirmed: 'Check date',
      failed: 'Couldn’t load the academic calendar.',
    },
  };
  let opened = false;
  let painted = '';
  /** @type {{day: string, seen: string[]} | null} */
  let dismissed = readDismissed();
  /** @type {string[]} */
  let marks = [];

  function readDismissed() {
    try {
      const value = JSON.parse(localStorage.getItem(DISMISSED));
      if (typeof value?.day === 'string' && Array.isArray(value.seen) && value.seen.every((item) => typeof item === 'string')) {
        return value;
      }
    } catch {}
    return null;
  }

  function writeDismissed(value) {
    try {
      if (value) localStorage.setItem(DISMISSED, JSON.stringify(value));
      else localStorage.removeItem(DISMISSED);
    } catch {}
  }

  /** Every line there is to show, the nearest day first. On the same day a saved notice comes before a calendar date. */
  function reminders(saved, followed) {
    /** @type {Reminder[]} */
    const all = saved.flatMap((notice) => {
      const { key, url } = notice;
      return AcademicCalendar.noticeDates(notice)
        .filter(({ day, time }) => !AcademicCalendar.passed(day, time))
        .map(({ day, time, title, step }) => ({
          // The day and hour are part of the id, so a moved date is a new line to a dismissed strip.
          id: step ? `step:${key ?? url}:${day}:${time ?? ''}` : `notice:${key ?? url}:${day}${time ? `:${time}` : ''}`,
          day,
          time,
          says: 'closes',
          title,
          url,
          unconfirmed: followed !== null && !followed.has(key),
        }));
    });
    for (const { first, last, title, day_off: dayOff } of AcademicCalendar.events()) {
      if (dayOff) continue; // nothing closes on a holiday
      const wait = AcademicCalendar.daysUntil(first);
      if (first === last) all.push({ id: `calendar:on:${first}:${title.ko}`, day: first, says: 'on', title });
      else {
        if (wait >= 0) all.push({ id: `calendar:starts:${first}:${title.ko}`, day: first, says: 'starts', title });
        if (wait <= 0) all.push({ id: `calendar:until:${last}:${title.ko}`, day: last, says: 'until', title });
      }
    }
    const near = (days) => days >= 0 && days <= AHEAD;
    const order = (a, b) => a.day.localeCompare(b.day) || Number(!a.url) - Number(!b.url) || (a.time ?? '24:00').localeCompare(b.time ?? '24:00');
    return all.filter(({ day }) => near(AcademicCalendar.daysUntil(day))).sort(order);
  }

  function line({ day, time, says, title, url, unconfirmed }, lang) {
    const days = AcademicCalendar.daysUntil(day);
    const date = AcademicCalendar.dayName(day, lang) + (time ? `${lang === 'en' ? ',' : ''} ${time}` : '');
    const row = url
      ? h('a', { className: 'closing-row list-row', href: url, target: '_blank', rel: 'noopener noreferrer' })
      : h('button', { className: 'closing-row list-row', type: 'button' });
    if (!url) row.dataset.calendarShow = day;
    row.append(
      h('span', { className: `closing-left badge${url && days <= AcademicCalendar.NEAR ? ' tone-critical' : ''}`, textContent: TEXT[lang].left(days) }),
      h('span', { className: 'closing-what', textContent: title[lang] }),
      h('span', { className: 'closing-when', textContent: TEXT[lang][says](date) + (unconfirmed ? ` · ${TEXT[lang].unconfirmed}` : '') }),
    );
    return h('li', {}, row);
  }

  /** @param {Set<string> | null} followed the notices whose deadlines the server still rechecks; null while that is not known */
  function paint(lang, saved, followed) {
    const today = AcademicCalendar.today();
    const all = reminders(saved, followed);
    const failed = AcademicCalendar.failed();
    const undated = saved.filter((notice) => !notice.deadline && AcademicCalendar.daysUntil(notice.posted) >= -UNDATED);
    marks = [
      ...all.map(({ id }) => id),
      ...undated.map(({ key, url }) => `undated:${key ?? url}`),
      ...(failed ? ['calendar:failed'] : []),
    ];
    if (dismissed) {
      const seen = new Set(dismissed.seen);
      if (dismissed.day !== today || marks.some((mark) => !seen.has(mark))) {
        dismissed = null;
        writeDismissed(null);
      }
    }
    const hidden = Boolean(dismissed);
    const look = JSON.stringify([lang, today, opened, hidden, all, undated.length, failed]);
    if (look === painted) return; // the page redraws often; lines that have not changed keep their nodes and focus
    painted = look;
    const t = TEXT[lang];
    const sight = Math.max(ROWS, all.filter(({ day }) => AcademicCalendar.daysUntil(day) <= IN_SIGHT).length);
    const rest = Math.max(0, all.length - sight);
    const strip = $('#closing-soon');
    strip.toggleAttribute('data-empty', !all.length && !undated.length && !failed);
    strip.toggleAttribute('data-dismissed', hidden);
    $('#closing-title').textContent = t.title;
    const dismissButton = $('#closing-dismiss');
    dismissButton.title = t.dismiss;
    dismissButton.setAttribute('aria-label', t.dismiss);
    $('#closing-list').replaceChildren(...(opened ? all : all.slice(0, sight)).map((item) => line(item, lang)));
    $('#closing-more').hidden = !rest;
    $('#closing-more').setAttribute('aria-expanded', String(opened));
    $('#closing-more').textContent = opened ? t.less : t.more(rest);
    const note = [all.some(({ url }) => url) && t.check, undated.length && t.undated(undated.length), failed && t.failed].filter(Boolean).join(' ');
    $('#closing-note').textContent = note;
    $('#closing-note').hidden = !note;
    $('#closing-retry').hidden = !failed;
  }

  const toggle = () => { opened = !opened; };

  function dismiss() {
    if (!marks.length) return;
    opened = false;
    dismissed = { day: AcademicCalendar.today(), seen: [...marks] };
    writeDismissed(dismissed);
  }

  function sync() {
    dismissed = readDismissed();
  }

  return { paint, toggle, dismiss, sync };
})();
