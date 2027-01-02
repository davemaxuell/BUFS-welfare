/**
 * The calendar at the bottom of the menu. A classic script, loaded before features/home/dates.js, which calls `paint(lang, saved, followed)`
 * when the page is drawn. `GET /api/calendar` has the university's dates, which an agent refreshes on the 1st of every month,
 * and Korea's public holidays and observances, which the server reads daily. The student's saved notices add their deadlines.
 *
 * Their text comes from other sites, partly through a model, so it only ever reaches the page as textContent.
 *
 * @typedef {{title: {ko: string, en: string}, first: string, last: string, day_off: boolean, kind?: string | null}} CalendarEvent
 *   Days are 'YYYY-MM-DD', so they compare as text. academic-calendar.css gives each `kind` its colour. It is empty when the server does not say.
 * @typedef {{day: string, title: {ko: string, en: string}, off: boolean}} Holiday `off` is false for an observance, on which classes go on.
 * @typedef {CalendarEvent & {url: string, unconfirmed: boolean, time: string | null, over: boolean}} Deadline of a saved notice, or a later
 *   date it names. It is a dot beside its day's number and not a bar, because a day has room for three bars and a deadline must never be
 *   the one left out. `time` is its hour in Korea, `over` that it has passed, and `unconfirmed` is as in closing-soon.js.
 */
const AcademicCalendar = (() => {
  const LANES = 3; // bars drawn under one day; the list below names every event
  const NEAR = 3; // days: from here on a date is marked as ending soon, wherever it stands on the page
  const TEXT = {
    ko: {
      loading: '학사일정을 불러오는 중…',
      error: '학사일정을 불러오지 못했어요.\n인터넷 연결을 확인하고 다시 시도해 주세요.',
      none: '이 달에는 일정이 없어요.',
      noneOnDay: '이 날에는 일정이 없어요.',
      unannounced: (year) => `${year}년 공휴일은 아직 발표 전이에요.`,
      today: '오늘',
      previous: '이전 달',
      next: '다음 달',
      now: '진행 중',
      until: (days) => `D-${days}`,
      closes: (days) => (days < 0 ? '마감됨' : days === 0 ? '오늘 마감' : `마감 D-${days}`),
      deadline: (title) => `${title} 마감`,
      unconfirmed: '확인 필요',
      source: '원문 보기',
    },
    en: {
      loading: 'Loading the academic calendar…',
      error: 'Couldn’t load the academic calendar.\nCheck your connection and try again.',
      none: 'Nothing this month.',
      noneOnDay: 'Nothing on this day.',
      unannounced: (year) => `Public holidays for ${year} haven’t been announced yet.`,
      today: 'Today',
      previous: 'Previous month',
      next: 'Next month',
      now: 'Now',
      until: (days) => (days === 1 ? 'Tomorrow' : `In ${days} days`),
      closes: (days) => (days < 0 ? 'Closed' : days === 0 ? 'Closes today' : days === 1 ? 'Closes tomorrow' : `Closes in ${days} days`),
      deadline: (title) => `Deadline: ${title}`,
      unconfirmed: 'Check date',
      source: 'View source',
    },
  };
  const $ = (selector) => document.querySelector(selector);
  const dayOf = (iso) => new Date(`${iso}T00:00:00`);
  const isoOf = (date) => [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((part) => String(part).padStart(2, '0')).join('-');
  function after(day) {
    const date = dayOf(day);
    date.setDate(date.getDate() + 1);
    return isoOf(date);
  }
  // Each redraw asks for the day and the hour many times, so these formats are made once (see dayText in page.js).
  const KOREAN_DAY = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' });
  const KOREAN_TIME = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  const inKorea = (time) => KOREAN_DAY.format(time);
  const today = () => inKorea(new Date());
  /** Whole days from today in Korea to a day, wherever the student is: 0 is today, 1 tomorrow, and a past day is negative. */
  const daysUntil = (day) => Math.round((dayOf(day) - dayOf(today())) / 86_400_000);
  const timeInKorea = () => KOREAN_TIME.format(new Date());
  /** Whether a day, or its 'HH:MM' hour in Korea when it has one, is over. Without an hour a day lasts to its end. */
  function passed(day, time) {
    const days = daysUntil(day);
    return days < 0 || (days === 0 && Boolean(time) && timeInKorea() >= time);
  }
  /** The dates a notice asks the student to keep: its deadline, then what they must still do if they applied. */
  function noticeDates({ title, deadline, closes_at: closesAt, next_steps: steps = [] }) {
    return [
      ...(deadline ? [{ day: deadline, time: closesAt ?? null, title, step: false }] : []),
      ...steps.map(({ day, closes_at: time, what }) => ({
        day,
        time,
        title: { ko: `신청했다면: ${what.ko} · ${title.ko}`, en: `If you applied: ${what.en} · ${title.en}` },
        step: true,
      })),
    ];
  }
  let lang = 'ko';
  let status = 'loading';
  /** @type {{year: number, source: string, events: CalendarEvent[]}[]} */
  let years = [];
  /** @type {Holiday[]} */
  let holidays = [];
  /** @type {CalendarEvent[]} */
  let dates = []; // both of the above
  /** @type {Deadline[]} */
  let deadlines = [];
  let month = today().slice(0, 7);
  let chosen = ''; // the day whose events the list shows; '' shows the whole month
  let answered = ''; // the server's last answer, as text
  let paintedDay = today();
  let paintedAnswer = '';
  let paintedDeadlines = '';
  let paintedMonth = '';
  let paintedChoice = null;
  let tallest = 0; // px
  let changed = () => {};
  let timer = 0;

  // The last answer is drawn at once on the next visit, so the menu below does not jump when the server answers.
  const KEPT = 'playground.calendar';
  try {
    const kept = localStorage.getItem(KEPT);
    if (kept) {
      take(kept);
      status = 'ready';
    }
  } catch {}

  function take(answer) {
    if (answer === answered) return;
    const told = JSON.parse(answer);
    const national = told.holidays ?? []; // a server from before they were added sends none
    const off = new Set(national.filter((holiday) => holiday.off).map(({ day }) => day));
    const nationwide = ({ first, last }) => {
      for (let day = first; day <= last; day = after(day)) if (!off.has(day)) return false;
      return true;
    };
    const both = [
      // The university lists public holidays too. The country's own entry names them, so they appear once.
      ...told.years.flatMap((year) => year.events).filter((event) => event.kind !== 'holiday' || !nationwide(event)),
      ...national.map(({ day, title, off }) => ({ title, first: day, last: day, day_off: off, kind: off ? 'holiday' : 'observance' })),
    ];
    if (!both.every(({ first, last, title }) => first && last && title?.ko && title.en)) throw new TypeError('not a calendar');
    both.sort((a, b) => a.first.localeCompare(b.first) || b.last.localeCompare(a.last));
    [years, holidays, dates, answered] = [told.years, national, both, answer];
  }

  /** The university's dates alone. */
  const events = () => years.flatMap((year) => year.events);
  const failed = () => status === 'error' && !years.length;
  const shift = (by) => {
    const [y, m] = month.split('-').map(Number);
    return isoOf(new Date(y, m - 1 + by, 1)).slice(0, 7);
  };

  function el(tag, props = {}, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter(Boolean));
    return node;
  }

  /** Gives each event the first row of bars that is free for its whole length, so a range stays on one line. */
  function lanes(list) {
    const ends = [];
    return list.map((event) => {
      let lane = ends.findIndex((end) => end < event.first);
      if (lane < 0) lane = ends.length;
      ends[lane] = event.last;
      return { event, lane };
    });
  }

  const kindOf = (event) => event.kind || (event.day_off ? 'holiday' : '');

  function dayCell(day, placed, today, due) {
    const here = placed.filter(({ event }) => event.first <= day && day <= event.last);
    const date = dayOf(day);
    const closing = due.filter((event) => event.first === day);
    const names = [...closing.map((event) => TEXT[lang].deadline(event.title[lang])), ...here.map(({ event }) => event.title[lang])];
    const button = el('button', { type: 'button', textContent: date.getDate() });
    button.dataset.calendarDay = day;
    button.setAttribute('aria-label', [dayText(lang, date, { month: 'long', day: 'numeric', weekday: 'long' }), ...names].join(', '));
    const cell = el('td', {}, button);
    if (day === today) button.setAttribute('aria-current', 'date');
    cell.toggleAttribute('data-off', date.getDay() === 0 || here.some(({ event }) => event.day_off));
    for (const { event, lane } of here) {
      if (lane >= LANES) continue;
      const bar = el('span', { className: 'calendar-bar' });
      bar.dataset.lane = lane;
      bar.dataset.kind = kindOf(event);
      bar.toggleAttribute('data-first', event.first === day);
      bar.toggleAttribute('data-last', event.last === day);
      cell.append(bar);
    }
    if (closing.length) {
      const dot = el('span', { className: 'calendar-due' });
      dot.dataset.kind = 'deadline';
      cell.append(dot);
    }
    return cell;
  }

  function weeks(list, today, shown = month, due = deadlines) {
    const placed = lanes(list);
    const [y, m] = shown.split('-').map(Number);
    const count = new Date(y, m, 0).getDate();
    const cells = Array.from({ length: dayOf(`${shown}-01`).getDay() }, () => el('td'));
    for (let d = 1; d <= count; d++) cells.push(dayCell(`${shown}-${String(d).padStart(2, '0')}`, placed, today, due));
    while (cells.length % 7) cells.push(el('td'));
    return Array.from({ length: cells.length / 7 }, (_, i) => el('tr', {}, ...cells.slice(i * 7, i * 7 + 7)));
  }

  const short = (lang, date) => (lang === 'ko' ? `${date.getMonth() + 1}.${date.getDate()}` : dayText(lang, date, { month: 'short', day: 'numeric' }));

  /** '12.23 (수)' or 'Dec 23, Wed'. */
  function dayName(day, lang) {
    const date = dayOf(day), weekday = dayText(lang, date, { weekday: 'short' });
    return lang === 'ko' ? `${short(lang, date)} (${weekday})` : `${short(lang, date)}, ${weekday}`;
  }

  function when({ first, last }) {
    if (first === last) return dayName(first, lang);
    const a = dayOf(first), b = dayOf(last);
    return `${short(lang, a)} – ${lang === 'en' && first.slice(0, 7) === last.slice(0, 7) ? b.getDate() : short(lang, b)}`;
  }

  function row(event, today) {
    const t = TEXT[lang];
    const days = daysUntil(event.first);
    const { url, unconfirmed, time } = event;
    const over = event.over || event.last < today;
    const tag = url ? t.closes(over ? -1 : days) : event.last < today ? '' : days > 0 ? t.until(days) : event.first === event.last ? t.today : t.now;
    const item = el(
      'li',
      {},
      url ? icon('bookmark-fill') : el('span', { className: 'calendar-dot' }),
      el('span', { className: 'calendar-when', textContent: time ? `${when(event)} ${time}` : when(event) }),
      el(
        'span',
        { className: 'calendar-what' },
        url ? el('a', { href: url, target: '_blank', rel: 'noopener noreferrer', textContent: event.title[lang] }) : event.title[lang],
        unconfirmed && !over && el('small', { textContent: t.unconfirmed }),
      ),
      tag && el('span', { className: `calendar-tag badge${over ? '' : url && days <= NEAR ? ' tone-critical' : days <= 0 ? ' tone-positive' : ''}`, textContent: tag }),
    );
    item.toggleAttribute('data-past', over);
    item.toggleAttribute('data-now', days <= 0 && !over);
    item.dataset.kind = kindOf(event);
    return item;
  }

  /**
   * Draws what changed since the last call. The page redraws often, and days that stay the same keep their nodes and focus.
   * `saved` and `followed` are as in ClosingSoon.paint.
   */
  function paint(language = lang, saved = null, followed = null) {
    lang = language;
    if (saved) {
      deadlines = saved.flatMap((notice) =>
        noticeDates(notice).map(({ day, time, title }) => ({
          title,
          first: day,
          last: day,
          day_off: false,
          kind: 'deadline',
          time,
          over: passed(day, time),
          url: notice.url,
          unconfirmed: followed !== null && !followed.has(notice.key),
        })),
      );
    }
    const closing = JSON.stringify(deadlines);
    const today = inKorea(new Date());
    // A page left open over the end of a month follows it, unless the student is looking at something else.
    if (!chosen && month === paintedDay.slice(0, 7)) month = today.slice(0, 7);
    paintedDay = today;
    const look = [lang, today, month, status].join();
    if (closing !== paintedDeadlines) tallest = 0; // rows of notices no longer saved need no room
    if (look !== paintedMonth || answered !== paintedAnswer || closing !== paintedDeadlines) {
      [paintedMonth, paintedAnswer, paintedDeadlines] = [look, answered, closing];
      paintMonth(today);
      paintedChoice = null;
    }
    if (paintedChoice !== chosen) {
      paintedChoice = chosen;
      paintChoice();
      paintList(today);
    }
  }

  const inMonth = (events) => events.filter((event) => event.first <= `${month}-31` && event.last >= `${month}-01`);

  function paintMonth(today) {
    const t = TEXT[lang];
    const academic = events();
    const place = $('#calendar-status');
    const lacking = academic.length || status === 'ready' ? '' : status;
    $('#calendar').toggleAttribute('data-loading', lacking === 'loading');
    place.className = lacking === 'loading' ? 'visually-hidden' : 'empty';
    place.hidden = !lacking;
    if (lacking === 'error') fill(place, ...instead('warning', t.error, retryButton(retry)));
    else setText(place, lacking && t.loading);
    const first = dayOf(`${month}-01`);
    const name = dayText(lang, first, { year: 'numeric', month: 'long' });
    if ($('#calendar-month').textContent !== name) $('#calendar-month').textContent = name; // a live region: writing it is saying it
    $('#calendar-today').textContent = t.today;
    $('#calendar-today').hidden = month === today.slice(0, 7);
    // The arrows go as far as the university's dates and the deadlines do. The country's alone would add empty years.
    const months = [today, ...[...(academic.length ? academic : dates), ...deadlines].flatMap((event) => [event.first, event.last])].map((day) => day.slice(0, 7));
    for (const [id, by, label, end] of [
      ['#calendar-previous', -1, t.previous, months.reduce((a, b) => (a < b ? a : b))],
      ['#calendar-next', 1, t.next, months.reduce((a, b) => (a > b ? a : b))],
    ]) {
      const button = $(id);
      button.title = label;
      button.setAttribute('aria-label', label);
      button.disabled = by < 0 ? shift(by) < end : shift(by) > end;
    }
    $('#calendar-weekdays').replaceChildren(
      ...Array.from({ length: 7 }, (_, i) => {
        const day = new Date(2026, 1, 1 + i); // 1 February 2026 is a Sunday
        const head = el('th', { scope: 'col', textContent: dayText(lang, day, { weekday: lang === 'ko' ? 'short' : 'narrow' }) });
        head.setAttribute('aria-label', dayText(lang, day, { weekday: 'long' }));
        return head;
      }),
    );
    const focused = document.activeElement?.dataset?.calendarDay;
    const rows = weeks(inMonth(dates), today);
    $('#calendar-weeks').replaceChildren(...rows);
    $('.calendar-days').style.setProperty('--weeks', rows.length);
    if (focused) $(`[data-calendar-day="${focused}"]`)?.focus({ preventScroll: true });

    const announced = !holidays.length || holidays.some(({ day, off }) => off && day.slice(0, 4) >= month.slice(0, 4));
    $('#calendar-note').textContent = announced ? '' : t.unannounced(first.getFullYear());
    const year = first.getMonth() < 2 ? first.getFullYear() - 1 : first.getFullYear();
    const source = years.find((item) => item.year === year)?.source;
    const link = $('#calendar-source');
    link.textContent = t.source;
    link.hidden = !source;
    if (source) link.href = source;
  }

  /** Marks the chosen day. One disc serves every day, so it glides from the last choice to the next. */
  function paintChoice() {
    const buttons = [...document.querySelectorAll('[data-calendar-day]')];
    for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.calendarDay === chosen));
    const pick = $('#calendar-pick');
    const cell = buttons.find((button) => button.dataset.calendarDay === chosen)?.closest('td');
    if (cell) {
      pick.style.setProperty('--column', cell.cellIndex);
      pick.style.setProperty('--week', cell.parentElement.sectionRowIndex);
      pick.getBoundingClientRect(); // a disc that was away starts from here, not from where it last was
    }
    pick.toggleAttribute('data-on', !!cell);
  }

  function paintList(today) {
    const t = TEXT[lang];
    const list = $('#calendar-events');
    const all = inMonth([...deadlines, ...dates]); // so a deadline comes before whatever else is on its day
    const shown = chosen ? all.filter((event) => event.first <= chosen && chosen <= event.last) : all.sort((a, b) => a.first.localeCompare(b.first));
    const focused = list.contains(document.activeElement) ? document.activeElement.href : '';
    const known = $('#calendar-status').hidden; // else nobody can say that there is nothing on these days
    list.replaceChildren(
      ...(shown.length || !known ? shown.map((event) => row(event, today))
        : [el('li', { className: 'calendar-none', textContent: chosen ? t.noneOnDay : t.none })]),
    );
    if (focused) [...list.querySelectorAll('a')].find((link) => link.href === focused)?.focus({ preventScroll: true });
    if (!tallest) $('#calendar').style.removeProperty('--tallest');
    laidOut.observe($('#calendar'));
  }

  // In the side menu the calendar never gets shorter, or at the end of the scroll the days would slip away under the pointer. Its height is
  // read once after each list, when the browser has laid the page out anyway. Read in paintList, it would cost a layout of its own.
  const laidOut = new ResizeObserver(([{ target }]) => {
    laidOut.disconnect();
    tallest = Math.max(tallest, target.offsetHeight);
    target.style.setProperty('--tallest', `${tallest}px`);
  });

  function glide(selector, x, y) {
    if (!uiMotion.allowed) return;
    $(selector).animate({ opacity: [0, 1], translate: [`${x}px ${y}px`, '0 0'] }, { duration: uiMotion.regular, easing: uiMotion.glide });
  }

  function turn(to) {
    const way = Math.sign(to.localeCompare(month));
    month = to;
    chosen = '';
    paint();
    glide('#calendar-weeks', way * 14, 0);
    glide('#calendar-events', way * 14, 0);
  }

  function choose(day) {
    chosen = chosen === day ? '' : day;
    paint();
    glide('#calendar-events', 0, 6);
  }

  /** Turns the calendar to a day and lists what is on it. */
  function show(day) {
    month = day.slice(0, 7);
    chosen = day;
    paint();
  }

  function retry() {
    status = 'loading';
    paint();
    changed();
    load();
  }

  async function load() {
    clearTimeout(timer);
    try {
      const response = await fetch('/api/calendar', { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const answer = await response.text();
      take(answer);
      status = 'ready';
      try {
        localStorage.setItem(KEPT, answer);
      } catch {}
    } catch {
      status = 'error';
    }
    paint();
    changed();
    // A new server needs a minute for its first dates. After that they seldom change.
    timer = setTimeout(load, years.length && holidays.length ? 3_600_000 : 60_000);
  }

  /** @param {() => void} onChange called whenever the server has answered, for whatever else shows these dates */
  function start(onChange) {
    changed = onChange;
    $('#calendar').addEventListener('click', (event) => {
      const button = event.target.closest('button');
      if (!button) return;
      if (button.id === 'calendar-previous') turn(shift(-1));
      else if (button.id === 'calendar-next') turn(shift(1));
      else if (button.id === 'calendar-today') turn(today().slice(0, 7));
      else if (button.dataset.calendarDay) choose(button.dataset.calendarDay);
      // At the last month its arrow is off, and Today hides itself. Keyboard focus moves on instead of getting lost.
      if (button.disabled || button.hidden) document.querySelector('.calendar-head button:not(:disabled, [hidden])')?.focus({ preventScroll: true });
    });
    load();
  }

  return { NEAR, paint, start, retry, show, events, failed, today, daysUntil, dayName, passed, noticeDates, weeks };
})();
