'use strict';

/**
 * The e-Class card: agree, sign in on the real page, see what the dates say, then ask. It uses the student portal's panel and
 * private channel, and private-card.js for the steps. Nothing here is saved, and every item links to its own page on e-Class,
 * where the student does the work.
 *
 * @typedef {{state: 'now' | 'late' | 'lost' | 'missed' | 'later', course: string, kind: string, place: string, titles: string[],
 *   finished: number, minutes: number, attendance: boolean, until: string | null, days: number | null, due: string | null, link: string}} Item
 * @typedef {{id: number, course: string, title: string, text: string, cut: boolean, posted: string, files: string[], pictures: number,
 *   link: string}} Notice
 * @typedef {{course: string, day: string, begins: string | null, ends: string | null, planned: string | null, slots: number[][],
 *   beside: {slot: number[], name: string}[], link: string}} Meeting A class that meets on one day, with the lessons of its week that have none.
 * @typedef {{course: string, lessons: {slot: number[], name: string}[], link: string}} Waiting The lessons of this week that have no day,
 *   were not recorded yet and stand beside no coming class.
 * @typedef {{matters: 'Act' | 'Know' | 'Skip', gist: string, dates: {day: string, time: string, what: string}[], unchecked: boolean}} Verdict
 *   What Gemini says about a notice, with the days that it names, and whether one of them could not be confirmed.
 * @typedef {{title: string, people: string[], course: string, text: string, sent: string, link: string}} Letter An unread message.
 * @typedef {{weeks: {course: string, first: string, said: string[][], event: string, link: string}[], lost: string[],
 *   days: {course: string, link: string, day: string, time: string, what: string}[], unchecked: string[]}} Plans What the school's course
 *   plans say for this week and the next one, the days they name, and the classes whose plan or whose days could not be read.
 */
window.openEclass = function (ui, initial) {
  const { session, h, t, line, button, isCurrent } = ui;
  const { frame, controller } = session;
  const HOME = 'https://eclass.bufs.ac.kr/';
  const note = text => line('my-note', text);
  let canAsk = false;
  /** @type {any} */
  let board = null;
  /** By notice ID. A notice without a verdict was not judged, which is not the same as a calm one. @type {Record<string, Verdict | null>} */
  let verdicts = {};
  /** The unread messages, a moment after the board. @type {{gap: boolean, unread: Letter[]} | null} */
  let mail = null;
  /** What the course plans say, a moment after the board. @type {Plans | null} */
  let plans = null;
  let judging = false, lastReply = null;

  const history = h('div', { className: 'portal-history' });
  const reply = h('div', { className: 'eclass-reply' });
  const overview = h('div', { className: 'eclass-board' });
  const cards = window.privateCard(ui, {
    name: 'eclass', site: 'e-Class', host: 'eclass.bufs.ac.kr', keeps: ['ask'],
    frameTitle: t('Official e-Class sign-in in a private browser', '비공개 브라우저의 e-Class 로그인 화면'),
    notConfirmed: t('e-Class hasn’t confirmed the sign-in yet. Check its page for a message. The 일반로그인 button at the bottom doesn’t work here.',
      '아직 로그인이 확인되지 않았어요. e-Class 화면에 안내 메시지가 있는지 봐 주세요. 맨 아래 ‘일반로그인’ 버튼은 여기서 쓸 수 없어요.'),
    waiting, place: placeBusy, progress, consent, ready,
    reset: () => { canAsk = false; },
    failed(action, data) {
      if (action !== 'ask') return;
      if (!composer.draft) composer.draft = data.text;
      return () => { composer.draft = ''; };
    },
  });
  const { send, icon, open, day } = cards;
  frame.before(history);

  const composer = session.composer = {
    draft: '',
    question: t('Ask about your classes…', '수업에 대해 물어보세요…'),
    get ready() { return canAsk && !session.busy && isCurrent(); },
    submit() {
      const text = composer.draft.trim();
      if (!text || !composer.ready) return;
      composer.draft = '';
      send('ask', { text });
    },
  };

  // ───────────────────────────────────────────────────────────── dates

  // Every time from the server is already written in Korean time.
  const moment = iso => day(iso) + ' ' + iso.slice(11, 16);

  // ───────────────────────────────────────────────────────────── to do

  /** @param {Item} item */
  function left({ state, days, until }) {
    if (state === 'lost' || state === 'missed') return t('Over', '지남');
    if (!until) return state === 'late' ? t('Late', '늦음') : t('Open', '열림');
    return [t('Today', '오늘'), t('Tomorrow', '내일')][days] ?? 'D-' + days;
  }

  /** @param {Item} item */
  function when({ state, kind, attendance, until, due }) {
    const work = ['assignment', 'quiz', 'discussion'].includes(kind);
    switch (state) {
      case 'now': return until ? t('Due ', '') + moment(until) + t('', '까지') : t('No deadline', '마감일 없음');
      case 'later': return t('Opens ', '') + moment(until) + t('', ' 열림') + (due ? ' · ' + t('Due ', '') + moment(due) + t('', ' 마감') : '');
      case 'lost': return t('Was due ', '') + day(due) + t('. Watching no longer counts', ' 마감 · 지금 봐도 출석은 안 돼요');
      case 'missed': return t('Was due ', '') + day(due) + t('', ' 마감');
      default:
        if (!until) return t('Was due ', '') + day(due) + (work ? t('. Still accepted', ' 마감 · 아직 낼 수 있어요') : t('. Still open', ' 마감 · 아직 볼 수 있어요'));
        if (work) return t('Accepted until ', '') + moment(until) + t('', '까지 낼 수 있어요');
        return attendance ? t('Counts as late until ', '') + moment(until) + t('', '까지 보면 지각')
          : t('Open until ', '') + moment(until) + t('', '까지 볼 수 있어요');
    }
  }

  /** @param {Item} item */
  function details({ course, kind, place, minutes, titles, finished }) {
    const kinds = {
      video: t('Lecture video', '강의 영상'), live: t('Live class', '화상강의'), lesson: t('Lesson', '학습 항목'), file: t('Handout', '강의 자료'),
      assignment: t('Assignment', '과제'), quiz: t('Quiz', '퀴즈'), discussion: t('Discussion', '토론'),
    };
    const all = titles.length + finished;
    return [
      course,
      kinds[kind] + (minutes ? ' ' + minutes + t(' min', '분') : ''),
      place,
      finished ? t(`${finished} of ${all} done`, `${all}개 중 ${finished}개 완료`) : '',
    ].filter(Boolean).join(' · ');
  }

  /** @param {Item} item */
  function row(item) {
    const more = item.titles.length - 1;
    const soon = item.state === 'late' || (item.state === 'now' && item.days !== null && item.days <= 1);
    return h('li', {}, h('a', { className: 'eclass-row', href: item.link, target: '_blank', rel: 'noopener noreferrer' },
      h('span', { className: 'eclass-left' + (soon ? ' soon' : '') }, left(item)),
      h('span', { className: 'eclass-what' },
        h('strong', {}, item.titles[0] + (more ? t(` and ${more} more`, ` 외 ${more}개`) : '')), h('small', {}, details(item))),
      h('span', { className: 'eclass-when' }, when(item))));
  }

  const count = number => h('span', { className: 'private-count eclass-count' }, String(number));
  const list = items => h('ul', { className: 'eclass-list' }, ...items.map(row));

  function folded(id, label, items, content = list(items), open = false) {
    if (!items.length) return null;
    return h('details', { id: 'eclass-' + id, className: 'eclass-part', open }, h('summary', {}, label, ' ', count(items.length)), content);
  }

  function todo() {
    const { now, late, classes, gaps } = board;
    const all = [...late, ...now];
    if (all.length) {
      return [
        late.length ? h('section', { className: 'eclass-part' }, h('h4', {}, t('Late, but still possible', '늦었지만 아직 할 수 있어요'), ' ', count(late.length)), list(late)) : null,
        now.length ? h('section', { className: 'eclass-part' }, h('h4', {}, t('To do now', '지금 할 일'), ' ', count(now.length)), list(now)) : null,
      ];
    }
    if (!classes) return [note(t('I found no open classes on your e-Class.', 'e-Class에서 열려 있는 수업을 찾지 못했어요.'))];
    // This says no more than the dates do. Undated, late or later work can still wait below, so it is never "all done".
    const nothing = t('nothing that is open now has a deadline ahead.', '지금 열려 있는 과제나 강의 중에 마감이 남은 것은 없어요.');
    if (gaps.length) return [note(t('In the parts I could read, ', '읽은 부분만 보면, ') + nothing)];
    return [note(nothing[0].toUpperCase() + nothing.slice(1) + ' ' + (classes === 1 ? t('I checked your one class.', '수업 1개를 확인했어요.')
      : t(`I checked all ${classes} of your classes.`, `수업 ${classes}개를 모두 확인했어요.`)))];
  }

  function closed() {
    const { closed } = board;
    if (!closed) return null;
    return note(closed === 1 ? t('One class is closed to students by date, so I couldn’t read it.', '학교가 기간에 따라 닫아 둔 수업 1개는 볼 수 없었어요.')
      : t(`${closed} classes are closed to students by date, so I couldn’t read them.`, `학교가 기간에 따라 닫아 둔 수업 ${closed}개는 볼 수 없었어요.`));
  }

  function gaps() {
    if (!board.gaps.length) return null;
    const parts = {
      lessons: t('lessons', '강의'), work: t('assignments', '과제'), notices: t('notices', '공지'), attendance: t('attendance', '출석'),
      timetable: t('class days', '수업 일정'),
    };
    return line('record-warning', t('I couldn’t read some parts, so something may be missing here. Check again, or look on e-Class: ',
      '읽지 못한 부분이 있어 빠진 항목이 있을 수 있어요. 다시 확인하거나 e-Class에서 직접 봐 주세요: '),
      board.gaps.map(gap => gap.course + ' ' + parts[gap.part]).join(', '));
  }

  // ───────────────────────────────────────────────────────────── coming up

  const slot = (week, lesson) => t(`week ${week} lesson ${lesson}`, `${week}주차 ${lesson}차시`);

  /** @param {Meeting} meeting */
  function meetingRow({ course, begins, ends, planned, slots, beside, link }) {
    return h('li', {}, h('a', { className: 'eclass-row', href: link, target: '_blank', rel: 'noopener noreferrer' },
      h('span', { className: 'eclass-left' }, begins ?? t('Class', '수업')),
      h('span', { className: 'eclass-what' }, h('strong', {}, course),
        h('small', {}, [t('Class', '수업'), slots.map(one => slot(...one)).join(', '), begins && ends ? begins + '–' + ends : ''].filter(Boolean).join(' · ')),
        planned ? h('small', { className: 'eclass-lost' }, t('Make-up class, planned for ', '보강 · 원래 ') + day(planned)) : null,
        beside.length ? h('small', {}, t('In the same week, without a set day: ', '같은 주에 날짜 없이 들을 차시: ') + beside.map(one => one.name || slot(...one.slot)).join(', ')) : null)));
  }

  /** The classes of the next days and the days that notices and course plans name, in one list. The student has to be somewhere on all. */
  function agenda() {
    /** @type {Record<string, {at: string, row: Element}[]>} */
    const days = {};
    const add = (date, at, row) => (days[date] ??= []).push({ at, row });
    for (const meeting of board.ahead) add(meeting.day, meeting.begins ?? '', meetingRow(meeting));
    const named = ({ day: date, time, what }, from, short, course, link) => add(date, time,
      h('li', {}, h('a', { className: 'eclass-row', href: link, target: '_blank', rel: 'noopener noreferrer' },
        h('span', { className: 'eclass-left' }, time || short),
        h('span', { className: 'eclass-what' }, h('strong', {}, what), h('small', {}, from + ' · ' + course)))));
    for (const { id, course, link } of board.notices) {
      for (const one of verdicts[id]?.dates ?? []) named(one, t('Notice', '공지'), t('Notice', '공지'), course, link);
    }
    for (const one of plans?.days ?? []) named(one, t('Course plan', '수업계획서'), t('Plan', '계획서'), one.course, one.link);
    const from = Date.parse(board.today), sorted = Object.keys(days).sort();
    const total = dates => dates.reduce((sum, date) => sum + days[date].length, 0);
    const block = date => {
      const ahead = Math.round((Date.parse(date) - from) / 86400000);
      return h('div', { className: 'eclass-day' },
        h('p', { className: 'eclass-date' }, ([t('Today', '오늘'), t('Tomorrow', '내일')][ahead] ?? 'D-' + ahead) + ' · ' + day(date)),
        h('ul', { className: 'eclass-list' }, ...days[date].sort((a, b) => a.at.localeCompare(b.at)).map(({ row }) => row)));
    };
    const anytime = board.anytime.map(({ course, lessons, link }) => h('li', {}, h('a', { className: 'eclass-row', href: link, target: '_blank', rel: 'noopener noreferrer' },
      h('span', { className: 'eclass-left' }, t('Lesson', '차시')),
      h('span', { className: 'eclass-what' }, h('strong', {}, course),
        h('small', {}, lessons.map(one => [slot(...one.slot), one.name].filter(Boolean).join(' ')).join(', '))))));
    const [near, far] = [sorted.slice(0, 2), sorted.slice(2)];
    const part = h('section', { id: 'eclass-agenda', className: 'eclass-part', hidden: !sorted.length && !anytime.length && !board.unforeseen.length },
      h('h4', {}, t('Coming up', '다가오는 일정'), ' ', count(total(sorted) + anytime.length)), ...near.map(block),
      anytime.length ? h('div', { id: 'eclass-anytime', className: 'eclass-day' },
        h('p', { className: 'eclass-date' }, t('This week · no set day, not recorded yet', '이번 주 · 정해진 날짜 없음, 아직 출석 기록 없음')),
        h('ul', { className: 'eclass-list' }, ...anytime)) : null,
      ...(far.length ? [h('details', { id: 'eclass-far', className: 'eclass-part' }, h('summary', {}, t('After that', '그다음 일정'), ' ', count(total(far))), ...far.map(block))] : []),
      ...(board.unforeseen.length ? [note(t('e-Class names no class days for these classes, so they never appear here: ',
        'e-Class에 수업 날짜가 없어서 여기에 나오지 않는 과목이에요: ') + board.unforeseen.join(', '))] : []),
      ...(board.ahead.length ? [note(t('Class days come from the timetable on e-Class. A cancelled class may stand only in a notice.',
        '수업 날짜는 e-Class에 등록된 시간표예요. 휴강은 공지에만 있을 수 있으니 함께 봐 주세요.'))] : []));
    return part;
  }

  // ───────────────────────────────────────────────────────────── course plans

  /** This week and the next one in the course plans. An exam period of the school calendar stays in sight, the rest unfolds. */
  function weekly() {
    const part = (...content) => h('section', { id: 'eclass-weekly', className: 'eclass-part', hidden: !content.length }, ...content);
    if (!plans) return part();
    const row = ({ course, said, link }) => h('li', {}, h('details', { className: 'eclass-notice' },
      h('summary', {}, h('span', { className: 'eclass-what' }, h('strong', {}, course), h('small', { className: 'eclass-begins' }, said[0][1]))),
      h('div', { className: 'eclass-body' }, line('eclass-text', said.map(([label, text]) => label + ': ' + text).join('\n')),
        open(link, t('Open the course plan', '수업계획서 보기')))));
    const half = (id, label, weeks) => folded(id, label, weeks.filter(week => week.said.length),
      h('ul', { className: 'eclass-list' }, ...weeks.filter(week => week.said.length).map(row)));
    const events = [...new Set(plans.weeks.map(week => week.event).filter(Boolean))];
    const weeks = [
      half('this-week', t('Planned for this week', '이번 주 수업 계획'), plans.weeks.filter(({ first }) => first <= board.today)),
      half('next-week', t('Planned for next week', '다음 주 수업 계획'), plans.weeks.filter(({ first }) => first > board.today)),
    ].filter(Boolean);
    return part(...[
      ...events.map(event => line('eclass-event', t('School calendar: ', '학사일정 · ') + event)),
      ...weeks,
      weeks.length ? note(t('A course plan is written before the semester. Changes can stand in a notice.', '수업계획서는 학기 전에 쓴 계획이에요. 바뀐 내용은 공지에 있을 수 있어요.')) : null,
      plans.unchecked.length ? line('record-warning', t('These course plans name dates that I couldn’t check. Please look at them yourself: ',
        '수업계획서에 날짜가 적혀 있는데 확인하지 못했어요. 직접 봐 주세요: ') + plans.unchecked.join(', ')) : null,
      plans.lost.length ? line('record-warning', t('I couldn’t read the course plan of: ', '수업계획서를 읽지 못한 수업이 있어요: ') + plans.lost.join(', ')) : null,
    ].filter(Boolean));
  }

  // ───────────────────────────────────────────────────────────── notices

  const opened = new Set();

  /** @param {Notice} notice */
  function noticeRow(notice) {
    const said = verdicts[notice.id];
    const name = said ? { Act: t('Act', '할 일'), Know: t('Know', '알아두기') }[said.matters] : judging ? '' : t('Not checked', '미확인');
    const label = name ? h('span', { className: 'eclass-left' + (said?.matters === 'Act' ? ' soon' : '') }, name) : null;
    const extra = [
      notice.files.length ? t('Attached: ', '첨부: ') + notice.files.join(', ') : '',
      notice.pictures ? t('This notice has pictures or embedded content. Open it to see them.', '사진이나 삽입된 화면이 있는 공지예요. 원문에서 확인해 주세요.') : '',
      notice.cut ? t('This is a long notice. The rest of it is on e-Class.', '긴 공지라서 뒷부분은 e-Class에 있어요.') : '',
    ].filter(Boolean);
    const body = h('details', { className: 'eclass-notice', open: opened.has(notice.id) },
      h('summary', {}, label, h('span', { className: 'eclass-what' },
        h('strong', {}, notice.title),
        h('small', {}, [notice.course, day(notice.posted), notice.pictures ? t('has more than text', '글 외 내용 있음') : ''].filter(Boolean).join(' · ')),
        said?.gist ? h('span', { className: 'eclass-gist' }, said.gist) : null,
        said?.unchecked ? h('small', { className: 'eclass-lost' }, t('I couldn’t confirm a date in it. Please read the notice.', '확인하지 못한 날짜가 있어요. 공지를 직접 읽어 주세요.')) : null)),
      h('div', { className: 'eclass-body' },
        notice.text ? line('eclass-text', notice.text) : null, ...extra.map(note), open(notice.link, t('Open on e-Class', 'e-Class에서 보기'))));
    body.ontoggle = () => body.open ? opened.add(notice.id) : opened.delete(notice.id);
    return h('li', {}, body);
  }

  function notices() {
    const all = board.notices;
    if (!all.length) return null;
    const judged = word => all.filter(({ id }) => verdicts[id]?.matters === word);
    // Without a verdict a notice could still matter, so the newest of them stay in sight.
    const open = all.filter(({ id }) => !verdicts[id]);
    const first = [...judged('Act'), ...judged('Know'), ...open.slice(0, 3)];
    const rest = all.filter(notice => !first.includes(notice));
    const said = judging ? t('Gemini is picking out the important ones…', 'Gemini가 중요한 공지를 고르고 있어요…')
      : open.length ? t(`Gemini hasn’t checked ${open.length} of these. Please look at the ones marked “Not checked” yourself.`,
        `Gemini가 확인하지 않은 공지가 ${open.length}개 있어요. ‘미확인’ 공지는 직접 봐 주세요.`)
        : first.length ? '' : t('No notice needs anything from you right now.', '지금 챙겨야 할 공지는 없어요.');
    const status = said ? note(said) : null;
    status?.setAttribute('role', 'status');
    return h('section', { id: 'eclass-notices', className: 'eclass-part' },
      h('h4', {}, t('Notices', '공지'), ' ', count(all.length)), status,
      first.length ? h('ul', { className: 'eclass-list' }, ...first.map(noticeRow)) : null,
      folded('more-notices', t('Other notices', '다른 공지'), rest, h('ul', { className: 'eclass-list' }, ...rest.map(noticeRow))));
  }

  // ───────────────────────────────────────────────────────────── messages

  /** Listing a message does not mark it as read on e-Class. Opening it there does. */
  function messages() {
    const part = (...content) => h('section', { id: 'eclass-messages', className: 'eclass-part', hidden: !content.length }, ...content);
    if (!mail || (!mail.gap && !mail.unread.length)) return part();
    const rows = mail.unread.map(({ title, people, course, text, sent, link }) => h('li', {},
      h('a', { className: 'eclass-row', href: link, target: '_blank', rel: 'noopener noreferrer' }, h('span', { className: 'eclass-what' },
        h('strong', {}, title || t('Message', '메시지')),
        h('small', {}, [people.slice(0, 3).join(', ') + (people.length > 3 ? t(` and ${people.length - 3} more`, ` 외 ${people.length - 3}명`) : ''), course, day(sent)].filter(Boolean).join(' · ')),
        text ? h('span', { className: 'eclass-gist eclass-begins' }, text) : null))));
    return part(...[
      h('h4', {}, t('Unread messages', '읽지 않은 메시지'), ' ', rows.length ? count(rows.length) : null),
      mail.gap ? line('record-warning', t('I couldn’t read all of your messages. Please look at the inbox on e-Class yourself.',
        '받은 메시지를 다 읽지 못했어요. e-Class 메시지함에서 직접 확인해 주세요.')) : null,
      rows.length ? h('ul', { className: 'eclass-list' }, ...rows) : null,
    ].filter(Boolean));
  }

  /** What takes a moment longer than the board: the verdicts about the notices, the messages and the course plans. */
  async function judge() {
    const mine = board;
    let found;
    try {
      ({ notes: found, messages: mail, plans } = await ui.request('eclass_notes', session.proof, {}, controller.signal));
    } catch (error) {
      // 409 means that a newer reading is on its way. A session that ended says so itself.
      if (error.message === '409') return;
      found = Object.fromEntries(mine.notices.map(({ id }) => [id, verdicts[id] ?? null]));
      mail = { gap: true, unread: [] };
      plans = { weeks: [], days: [], unchecked: [], lost: [t('all classes', '모든 수업')] };
    }
    if (!isCurrent() || board !== mine) return;
    verdicts = found;
    judging = false;
    const unfolded = ['#eclass-more-notices', '#eclass-far'].filter(id => overview.querySelector(id)?.open);
    overview.querySelector('#eclass-notices')?.replaceWith(notices());
    overview.querySelector('#eclass-agenda')?.replaceWith(agenda());
    overview.querySelector('#eclass-weekly')?.replaceWith(weekly());
    overview.querySelector('#eclass-messages')?.replaceWith(messages());
    for (const id of unfolded) overview.querySelector(id)?.setAttribute('open', '');
  }

  // ───────────────────────────────────────────────────────────── attendance

  function attendance() {
    const marks = { attended: t('Present', '출석'), late: t('Late', '지각'), absent: t('Absent', '결석'), excused: t('Excused', '공결') };
    // Each class counts on its own. A total over all classes would mean nothing.
    const lessons = (lost, mark) => lost.filter(lesson => lesson.mark === mark)
      .map(({ week, lesson, day: date }) => slot(week, lesson) + (date ? ' (' + day(date) + ')' : '')).join(', ');
    const rows = board.attendance.map(({ course, counts, lost, link }) => h('li', {},
      h('a', { className: 'eclass-row', href: link, target: '_blank', rel: 'noopener noreferrer' }, h('span', { className: 'eclass-what' },
        h('strong', {}, course),
        h('small', {}, Object.keys(marks).filter(mark => counts[mark]).map(mark => marks[mark] + ' ' + counts[mark]).join(' · ')
          || t('Nothing recorded yet', '아직 출석 기록이 없어요')),
        ...['absent', 'late'].filter(mark => counts[mark]).map(mark => h('small', { className: 'eclass-lost' }, marks[mark] + ': ' + lessons(lost, mark)))))));
    return folded('attendance', t('Attendance by class', '수업별 출석 기록'), board.attendance, h('ul', { className: 'eclass-list' }, ...rows));
  }

  // ───────────────────────────────────────────────────────────── the board

  function paintBoard(live) {
    overview.replaceChildren(...[
      cards.head(t('Your e-Class at a glance', 'e-Class 한눈에 보기'), board.taken.slice(11, 16)),
      live ? null : line('record-sample', t('Demo · Fictional student', '체험용 · 가상 학생')),
      gaps(),
      ...todo(),
      agenda(),
      weekly(),
      closed(),
      notices(),
      messages(),
      // A few are worth seeing at once: a professor or an office can sometimes still help, and a short window is easy to miss.
      folded('missed', t('Missed in the last 30 days', '최근 30일 동안 놓친 일'), board.missed, undefined, board.missed.length <= 3),
      folded('later', t('Opening soon', '곧 열려요'), board.later, undefined, board.later.length <= 3),
      folded('undated', t('Open without a deadline', '마감일 없이 열려 있어요'), board.undated),
      attendance(),
      folded('old', t('More than 30 days ago', '30일이 지난 항목'), board.old),
    ].filter(Boolean));
  }

  // ───────────────────────────────────────────────────────────── questions

  /** A source can lie outside e-Class, such as the school’s course plan, and then the link must not say e-Class. */
  const onClass = link => new URL(link).hostname === 'canvas.bufs.ac.kr';
  const to = (link, label) => open(link, onClass(link) ? label : t('Open the original', '원문 보기'));
  const place = ({ label, link }) => to(link, label);

  function paintReply({ question, reply: said }) {
    const own = question === ui.initialQuestion ? null : line('my-question', question);
    const words = {
      coursework: t('I can’t write, solve or check coursework, or watch a video for you. I can find what it asks for, when it’s due and how to hand it in.',
        '과제나 퀴즈를 대신 풀거나 영상을 대신 볼 수는 없어요. 대신 무엇을, 언제까지, 어떻게 내야 하는지는 찾아 드릴게요.'),
      change: t('I only read e-Class, so you’ll need to submit or change things there yourself. Ask me where to find the page.',
        '저는 e-Class를 읽기만 해서 제출이나 변경은 직접 하셔야 해요. 어디에서 하면 되는지 물어보시면 찾아 드릴게요.'),
      other_person: t('I can only look at your own classes and records.', '본인의 수업과 기록만 확인할 수 있어요.'),
      elsewhere: t('This doesn’t look like something on e-Class. Close this panel and ask again, and I’ll search the university’s public pages.',
        'e-Class에 있는 내용은 아닌 것 같아요. 이 창을 닫고 다시 물어보시면 학교 공개 자료에서 찾아 드릴게요.'),
      missing: said.sources.length ? t('I couldn’t confirm an answer. These lines may help.', '확실한 답을 확인하지 못했어요. 관련 있어 보이는 내용을 보여 드릴게요.')
        : t('I couldn’t find this in the places I looked.', '찾아본 곳에서는 답을 확인하지 못했어요.'),
      offline: t('I couldn’t work out an answer just now. The list below comes straight from e-Class, so you can still rely on it.',
        '지금은 답을 확인하지 못했어요. 아래 목록은 e-Class에서 바로 가져온 내용이라 그대로 보셔도 돼요.'),
    };
    const text = said.text || words[said.kind];
    const unread = said.unread.length ? line('record-warning', t('I couldn’t read everything here, so this may be incomplete: ',
      '다 읽지 못한 부분이 있어 빠진 내용이 있을 수 있어요: '), said.unread.join(', ')) : null;
    const body = said.kind === 'answer' ? AnswerView.render(said.text, { labels: {} }) : h('div', { className: 'answer-body' }, h('p', {}, text));
    body.id = 'record-answer';
    body.tabIndex = -1;
    const sources = said.sources.length ? h('details', { className: 'record-sources', open: said.kind === 'missing' },
      h('summary', {}, said.sources.every(source => onClass(source.link)) ? t('From e-Class', 'e-Class에서 확인한 내용')
        : t('What I read', '확인한 내용'), ' · ', String(said.sources.length)),
      ...said.sources.map(source => h('div', { className: 'record-fact' }, line('', source.text),
        to(source.link, t('Open on e-Class', 'e-Class에서 보기'))))) : null;
    const looked = said.kind === 'missing' && said.looked.length
      ? h('p', { className: 'my-note eclass-looked' }, t('Looked in: ', '찾아본 곳: '), ...said.looked.flatMap((item, i) => i ? [', ', place(item)] : [place(item)])) : null;
    const again = said.kind === 'offline' ? button('eclass-again', t('Try again', '다시 시도'), () => send('ask', { text: question })) : null;
    reply.replaceChildren(...[own, body, unread, sources, looked, again].filter(Boolean));
    lastReply = { question, body };
  }

  /** A new question moves the last answer up, so the current one always stands right above the list. */
  function keepLast() {
    if (!lastReply) return;
    const { question, body } = lastReply;
    body.removeAttribute('id');
    history.append(h('div', {}, question === ui.initialQuestion ? null : line('my-question', question), body));
    lastReply = null;
  }

  // ───────────────────────────────────────────────────────────── sign-in

  function consent(issue) {
    const warning = {
      browser: t('The private browser couldn’t open e-Class. Please try again in a moment.', '비공개 브라우저에서 e-Class를 열지 못했어요. 잠시 후 다시 시도해 주세요.'),
      browser_error: t('The private browser stopped responding. Please sign in again.', '비공개 브라우저가 응답하지 않아요. 다시 로그인해 주세요.'),
      unconfirmed: t('The sign-in page changed unexpectedly, so I stopped. Please try again.', '로그인 화면이 예상과 달라 멈췄어요. 다시 시도해 주세요.'),
      login: t('Sign-in was not finished in time. Nothing was read.', '로그인이 시간 안에 끝나지 않았어요. 아무것도 읽지 않았어요.'),
    }[issue];
    const signIn = button('record-connect', t('Sign in to e-Class', 'e-Class 로그인'), () => send('connect'));
    frame.replaceChildren(...[
      h('h3', { tabIndex: -1 }, t('I’ll check your e-Class', 'e-Class에서 확인해 드릴게요')),
      warning ? line('record-warning', warning) : null,
      line('', t('After you sign in, you’ll see due dates, lectures to watch, coming classes and dates, notices, attendance and unread messages for all your classes in one place. '
        + 'You can also ask about course plans, class files, boards and scores.',
        '로그인하면 모든 수업의 과제 마감, 봐야 할 강의, 다가오는 일정, 공지, 출석, 안 읽은 메시지를 한곳에 모아 보여 드려요. 수업계획서, 강의자료, 게시판, 점수도 물어보세요.')),
      h('ul', { className: 'private-terms eclass-terms' },
        h('li', {}, t('I only read. I never hand in work or play a video.', '읽기만 해요. 과제를 제출하거나 영상을 재생하지 않아요.')),
        h('li', {}, t('Google Gemini reads your recent notices and course plans right after you sign in, to pick out what matters and when, and later whatever your question needs, including files, pictures and messages. Your name, student number and contact details are hidden first, but not inside a picture or where your name is written differently, for example without the family name.',
          '로그인하면 Google Gemini가 최근 공지와 수업계획서를 읽고 중요한 내용과 날짜를 골라요. 질문하면 파일, 사진, 메시지까지 답에 필요한 것을 읽어요. 내 이름과 학번, 연락처는 먼저 가리지만, 사진 속 글자나 이름을 다르게 쓴 곳(예: 성을 뺀 이름)은 가릴 수 없어요.')),
        h('li', {}, cards.signInTerm(t('You sign in on the real e-Class page.', '로그인은 실제 e-Class 화면에서 해요.')), ' ',
          t('Nothing is saved, and this closes after 15 minutes without use.', '아무것도 저장하지 않고, 15분 동안 쓰지 않으면 닫혀요.'))),
      h('div', { className: 'record-actions' }, signIn),
    ].filter(Boolean));
  }

  // ───────────────────────────────────────────────────────────── steps

  function waiting(action) {
    return {
      connect: t('Opening the e-Class sign-in page…', 'e-Class 로그인 화면을 열고 있어요…'),
      resume: t('I’ll continue as soon as e-Class confirms your sign-in.', '로그인이 확인되면 자동으로 계속해요.'),
      refresh: t('Checking all your classes again…', '모든 수업을 다시 확인하고 있어요…'),
      ask: t('Deciding where to look…', '어디를 볼지 고르고 있어요…'),
    }[action];
  }

  function placeBusy(action, busy, data) {
    if (action !== 'ask') return void overview.querySelector('.eclass-head').after(busy);
    keepLast();
    reply.replaceChildren(...[data.text === ui.initialQuestion ? null : line('my-question', data.text), busy].filter(Boolean));
    reply.scrollIntoView({ block: 'nearest' });
  }

  function progress(progress, action, signedIn) {
    if (progress === 'reading') {
      return action === 'ask' ? t('Reading what your question needs…', '질문에 필요한 내용을 읽고 있어요…')
        : t('Signed in. Looking through all your classes…', '로그인했어요. 모든 수업을 살펴보고 있어요…');
    }
    if (progress === 'reviewing') {
      return signedIn ? t('Checking the answer…', '답을 확인하고 있어요…') : t('Deciding where to look…', '어디를 볼지 고르고 있어요…');
    }
  }

  function ready(result) {
    if (!overview.isConnected) frame.replaceChildren(reply, overview);
    if (result.reply) paintReply(result);
    if (result.board) {
      const first = !board;
      board = result.board;
      judging = true;
      paintBoard(result.live);
      judge();
      if (first && initial) {
        if (initial.length <= 500) queueMicrotask(() => send('ask', { text: initial }));
        else composer.draft = initial;
      }
    } else if (result.issue) {
      cards.unread(overview, {
        has: board, home: HOME, homeLabel: t('Open e-Class', 'e-Class 열기'),
        stale: t('e-Class didn’t answer, so this is still the earlier list.', 'e-Class가 응답하지 않아 아까 확인한 내용을 그대로 보여 드려요.'),
        title: t('e-Class didn’t answer', 'e-Class가 응답하지 않아요'),
        text: t('You are signed in, but I couldn’t read your classes. Try again in a moment, or open e-Class yourself.',
          '로그인은 됐지만 수업을 읽지 못했어요. 잠시 후 다시 확인하거나 e-Class에서 직접 봐 주세요.'),
      });
    }
    canAsk = !!board;
    return result.reply ? { focus: reply.querySelector('#record-answer'), scroll: reply } : {};
  }

  consent();
  ui.composerChanged();
};
