'use strict';

/**
 * The library card: agree, sign in on the real page, then see two tabs, the loans and the study rooms. It only shows.
 * Extending and booking happen on the library's own pages. private-card.js runs the steps, and nothing here is saved or
 * sent to an AI.
 *
 * @typedef {{title: string, due: string | null, days: number | null, charged: string | null, extend: boolean | null,
 *   extended: number | null, waiting: number | null}} Loan
 * @typedef {{title: string, state: string | null, until: string | null, order: number | null}} Hold
 * @typedef {{reason: string | null, first: string | null, last: string | null}} Block
 * @template Row
 * @typedef {{whole: boolean, rows: Row[]} | null} List A list that is null could not be read, which is not the same as empty.
 * @typedef {{taken: string, loans: List<Loan>, holds: List<Hold>, blocks: List<Block>}} Shelf
 * @typedef {{first: string, last: string}} Stretch Times of one booking day. Hours after midnight go on as 24:00, 25:00.
 * @typedef {{id: number, name: string, floor: string | null, least: number | null, most: number | null, open: boolean,
 *   why: string | null, free: Stretch[]}} Room
 * @typedef {{room: string, day: string | null, first: string | null, last: string | null, state: string | null}} Booking
 * @typedef {{taken: string, day: string, days: string[], whole: boolean, rows: Room[], mine: List<Booking>,
 *   missed: {count: number, limit: number | null} | null}} Rooms
 * @param {'loans' | 'rooms'} [first] the tab that the chat's offer asked for
 */
window.openLibrary = function (ui, first = 'loans') {
  const { session, h, t, line, button } = ui;
  const { frame } = session;
  const CHARGES = 'https://library.bufs.ac.kr/mylibrary/charge/charges';
  const HOLDS = 'https://library.bufs.ac.kr/mylibrary/charge/holds';
  const SIGN_IN = 'https://library.bufs.ac.kr/login';
  const ROOMS = 'https://library.bufs.ac.kr/library-services/room/reservation/rooms';
  const BOOKINGS = 'https://library.bufs.ac.kr/mylibrary/room/reservations';
  /** @type {Shelf | null} */
  let shelf = null;
  /** @type {Rooms | null} */
  let rooms = null;
  let tab = first, live = false, pressed = '';
  /** The day the student chose. Null follows today. @type {string | null} */
  let want = null;
  // What the list is narrowed to. Every kind of BUFS study room can take four.
  let people = 4, hours = 1;

  const panes = { loans: h('div', { className: 'lib-pane lib-loans' }), rooms: h('div', { className: 'lib-pane lib-rooms' }) };
  const tabButtons = [['loans', t('Loans', '대출')], ['rooms', t('Study rooms', '스터디룸')]].map(([name, label]) => {
    const tabButton = button('', label, () => show(/** @type {'loans' | 'rooms'} */ (name)));
    tabButton.removeAttribute('id');
    tabButton.className = 'private-switch';
    tabButton.dataset.tab = name;
    return tabButton;
  });
  const tabs = h('div', { className: 'lib-tabs' }, ...tabButtons);
  tabs.setAttribute('role', 'group');
  tabs.setAttribute('aria-label', t('What to see', '볼 내용'));
  const stage = h('div', { className: 'lib-stage' });
  const board = h('div', { className: 'lib-board' }, tabs, stage);

  const looking = which => which === 'rooms' ? t('Looking for free rooms…', '빈 방을 찾고 있어요…')
    : t('Checking your loans…', '대출 현황을 확인하고 있어요…');

  const cards = window.privateCard(ui, {
    name: 'library', site: t('Library', '도서관'), host: 'library.bufs.ac.kr', keeps: ['refresh', 'loans', 'rooms'],
    start: { first },
    frameTitle: t('Official library sign-in in a private browser', '비공개 브라우저의 도서관 로그인 화면'),
    notConfirmed: t('The library hasn’t confirmed the sign-in yet. Check its page for a message.',
      '아직 로그인이 확인되지 않았어요. 도서관 화면에 안내 메시지가 있는지 봐 주세요.'),
    waiting: action => ({
      connect: t('Opening the library sign-in page…', '도서관 로그인 화면을 열고 있어요…'),
      resume: t('I’ll continue as soon as the library confirms your sign-in.', '로그인이 확인되면 자동으로 계속해요.'),
      refresh: t('Checking again…', '다시 확인하고 있어요…'),
      loans: looking('loans'),
      rooms: looking('rooms'),
    })[action],
    place: (action, busy) => {
      pressed = action;
      panes[tab].querySelector('.private-head').append(busy);
    },
    progress: (progress, action) => progress !== 'reading' ? undefined
      : action === 'refresh' ? t('Checking again…', '다시 확인하고 있어요…')
        : action === 'resume' ? t('Signed in. ', '로그인했어요. ') + looking(tab) : looking(action),
    consent, ready,
  });
  const { send, icon, open, day, againButton } = cards;

  // ───────────────────────────────────────────────────────────── the one sentence

  /** What a student wants to know first, said only as far as the data goes. @param {List<Loan>} loans */
  function headline(loans) {
    if (!loans) return t('I couldn’t check your borrowed books.', '빌린 책은 지금 확인하지 못했어요.');
    const { rows, whole } = loans;
    if (!rows.length) {
      return whole ? t('You have no borrowed books.', '지금 빌린 책이 없어요.')
        : t('I couldn’t read all of your borrowed books.', '빌린 책을 다 읽지 못했어요.');
    }
    const some = whole ? '' : t('From what I could read: ', '읽은 것만 보면, ');
    const count = rows.length;
    const late = rows.filter(loan => loan.days !== null && loan.days < 0);
    if (late.length) {
      const most = Math.max(...late.map(loan => -loan.days));
      const of = count > 1 ? t(`${late.length} of your ${count} books`, `빌린 책 ${count}권 중 ${late.length}권이`) : t('Your book', '빌린 책 1권이');
      if (late.length === 1) return some + of + t(` is ${daysWord(most)} late.`, ` ${most}일 늦었어요.`);
      return some + of + t(` are late, the oldest by ${daysWord(most)}.`, ` 늦었어요. 가장 늦은 책은 ${most}일째예요.`);
    }
    const dated = rows.filter(loan => loan.due);
    if (!dated.length) return some + t(`You have ${count} borrowed ${count > 1 ? 'books' : 'book'}.`, `빌린 책이 ${count}권 있어요.`);
    const next = dated.reduce((a, b) => b.due < a.due ? b : a);
    const date = day(next.due);
    const soonest = next.days === 0 ? t(`A book is due today, ${date}.`, `오늘 ${date}까지 반납할 책이 있어요.`)
      : next.days === null ? t(`Your earliest due date is ${date}.`, `가장 빠른 반납일은 ${date}이에요.`)
        : next.days === 1 ? t(`Your earliest due date is ${date}, tomorrow.`, `가장 빠른 반납일은 ${date}, 내일이에요.`)
          : t(`Your earliest due date is ${date}, ${next.days} days left.`, `가장 빠른 반납일은 ${date}, ${next.days}일 남았어요.`);
    return some + soonest;
  }

  const daysWord = days => days === 1 ? '1 day' : `${days} days`;

  // ───────────────────────────────────────────────────────────── rows

  /** @param {Loan} loan */
  function left({ days }) {
    if (days === null) return null;
    const words = days < 0 ? t(`${daysWord(-days)} late`, `${-days}일 늦음`) : days === 0 ? t('Due today', '오늘까지')
      : t(`${daysWord(days)} left`, `${days}일 남음`);
    return h('span', { className: 'lib-left' + (days < 0 ? ' late' : days <= 2 ? ' soon' : '') },
      icon(days <= 0 ? 'i-warning' : 'i-calendar'), words);
  }

  /** The reason is named only where the data shows one. @param {Loan} loan @param {string} titleId */
  function extension({ extend, days, extended, waiting }, titleId) {
    if (extend === null) return null;
    if (extend) {
      const link = open(CHARGES, t('Extend at the library', '도서관에서 연장하기'), 'lib-extend');
      link.setAttribute('aria-describedby', titleId);
      return link;
    }
    const why = [
      days !== null && days < 0 ? t('it’s late', '늦은 책') : '',
      extended > 0 ? t('already extended', '이미 연장함') : '',
      waiting > 0 ? t('someone is waiting', '예약 있음') : '',
    ].filter(Boolean).join(', ');
    return line('lib-fixed', t('Can’t be extended', '연장할 수 없어요') + (why ? ` (${why})` : ''));
  }

  /** @param {Loan} loan @param {number} index */
  function loanRow(loan, index) {
    const id = 'lib-loan-' + index;
    const due = [left(loan), loan.due ? h('span', {}, t('Due ', '반납일 ') + day(loan.due)) : null].filter(Boolean);
    const facts = [
      loan.extended > 0 ? t(`Extended ${loan.extended === 1 ? 'once' : loan.extended + ' times'}`, `연장 ${loan.extended}회 함`) : '',
      loan.waiting > 0 ? t(`${loan.waiting} ${loan.waiting === 1 ? 'person has' : 'people have'} reserved it`, `예약한 사람 ${loan.waiting}명`) : '',
    ].filter(Boolean).join(' · ');
    return h('li', {}, h('strong', { id }, loan.title),
      due.length ? h('p', { className: 'lib-due' }, ...due) : null,
      facts ? line('lib-facts', facts) : null,
      extension(loan, id));
  }

  /** @param {Hold} hold */
  function holdRow({ title, state, until, order }) {
    const facts = [state, order === null ? '' : t(`Number ${order} in line`, `대기 순번 ${order}번`), until ? t('Until ', '') + day(until) + t('', '까지') : '']
      .filter(Boolean).join(' · ');
    return h('li', {}, h('strong', {}, title), facts ? line('lib-facts', facts) : null);
  }

  /** @param {Block} block */
  function blockRow({ reason, first, last }) {
    const period = first && last ? `${day(first)} – ${day(last)}` : last ? t('Until ', '') + day(last) + t('', '까지')
      : first ? t('From ', '') + day(first) + t('', '부터') : '';
    return h('li', {}, h('strong', { className: 'lib-blocked' }, icon('i-warning'), reason || t('Borrowing is restricted', '대출이 제한돼 있어요')),
      period ? line('lib-facts', period) : null);
  }

  const incomplete = (href) => line('record-warning', t('This list may be incomplete. ', '목록이 다 안 보일 수 있어요. '),
    open(href, t('Check at the library', '도서관에서 확인하기')));

  const unread = text => h('div', { className: 'lib-unread' }, line('record-warning', text), againButton(''));

  /** A list with something to say. An empty, complete list gets no section. */
  function part(id, label, list, row, href, failed, ...after) {
    if (list && list.whole && !list.rows.length) return null;
    const rows = list?.rows ?? [];
    return h('section', { id: 'lib-' + id, className: 'lib-part' },
      h('h4', {}, label, rows.length ? ' ' : null, rows.length ? h('span', { className: 'private-count' }, String(rows.length)) : null),
      list ? null : unread(failed),
      list && !list.whole ? incomplete(href) : null,
      rows.length ? h('ul', { className: 'lib-list' }, ...rows.map(row)) : null,
      ...after);
  }

  // ───────────────────────────────────────────────────────────── the ready view

  function paintLoans() {
    const { loans, holds, blocks } = shelf;
    const taken = new Date(shelf.taken).toLocaleTimeString('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    // In their own Chrome the student is signed in at the library already.
    const again = OwnChrome.offered ? '' : t(' You’ll sign in again there.', ' 거기서는 다시 로그인해야 해요.');
    const extendNote = loans?.rows.some(loan => loan.extend) ? line('my-note lib-how', t(
      `On the library’s page a book can be extended once. The new period counts from the day you press the button, so pressing early wastes days.${again} Afterwards, press “Check again” here to see the new date.`,
      `도서관 페이지에서 책마다 한 번만 연장할 수 있어요. 새 기간은 버튼을 누른 날부터 세기 때문에 일찍 누르면 그만큼 손해예요.${again} 연장한 뒤 여기서 ‘다시 확인’을 누르면 새 반납일이 보여요.`)) : null;
    const nothing = list => list && list.whole && !list.rows.length;
    const quiet = nothing(holds) && nothing(blocks) ? t('No reservations or borrowing restrictions.', '예약한 책과 대출 제한은 없어요.')
      : nothing(holds) ? t('No reservations.', '예약한 책은 없어요.')
        : nothing(blocks) ? t('No borrowing restrictions.', '대출 제한은 없어요.') : '';
    panes.loans.replaceChildren(...[
      cards.head(headline(loans), taken),
      live ? null : line('record-sample', t('Demo · Fictional student', '체험용 · 가상 학생')),
      part('loans', t('Borrowed books', '빌린 책'), loans, loanRow, CHARGES,
        t('I couldn’t read the list of borrowed books.', '빌린 책 목록을 읽지 못했어요.'), extendNote),
      part('holds', t('Reservations', '예약한 책'), holds, holdRow, HOLDS,
        t('I couldn’t read your reservations.', '예약한 책 목록을 읽지 못했어요.'),
        holds?.rows.length ? open(HOLDS, t('See reservations at the library', '도서관에서 예약 보기')) : null),
      part('blocks', t('Borrowing restrictions', '대출 제한'), blocks, blockRow, CHARGES,
        t('I couldn’t check for borrowing restrictions.', '대출 제한은 확인하지 못했어요.')),
      quiet ? line('my-note lib-quiet', quiet) : null,
    ].filter(Boolean));
  }

  function ready(view) {
    const arrive = !board.isConnected;
    if (arrive) {
      frame.replaceChildren(board);
      mount();
    }
    board.toggleAttribute('data-arrive', arrive);
    live = view.live;
    if (view.shelf) {
      shelf = view.shelf;
      paintLoans();
    }
    if (view.rooms) {
      rooms = view.rooms;
      if (want !== null) want = rooms.day;
      paintRooms();
    }
    if (view.issue) tab === 'rooms' ? roomsUnread() : loansUnread();
    board.style.minHeight = '';
    if (arrive) return { focus: panes[tab].querySelector('h3') };
    // Checking again leaves the student where they were reading, and a tab or a day leaves the focus on its button.
    return pressed === 'refresh' ? { scroll: null } : { focus: null, scroll: null };
  }

  const stale = () => t('The library didn’t answer, so this is still the earlier list.', '도서관이 응답하지 않아 아까 확인한 내용을 그대로 보여 드려요.');
  const silent = () => t('The library didn’t answer', '도서관이 응답하지 않아요');

  function loansUnread() {
    cards.unread(panes.loans, {
      has: shelf, home: CHARGES, homeLabel: t('Open the library', '도서관 열기'), stale: stale(), title: silent(),
      text: t('You are signed in, but I couldn’t read your loans. Try again in a moment, or open the library yourself.',
        '로그인은 됐지만 대출 현황을 읽지 못했어요. 잠시 후 다시 확인하거나 도서관에서 직접 봐 주세요.'),
    });
  }

  // ───────────────────────────────────────────────────────────── tabs

  function mount() {
    for (const each of tabButtons) each.setAttribute('aria-pressed', String(each.dataset.tab === tab));
    tabs.dataset.on = tab;
    stage.replaceChildren(panes[tab]);
  }

  /** The other tab. What it showed last stays in view while it is read again. @param {'loans' | 'rooms'} name */
  function show(name) {
    if (name === tab || session.busy) return;
    board.style.minHeight = board.offsetHeight + 'px';
    board.removeAttribute('data-arrive');
    tab = name;
    mount();
    if (name === 'loans' && !shelf) waitingPane(panes.loans, t('Your loans', '내 대출 현황'));
    if (name === 'rooms' && !rooms) waitingPane(panes.rooms, t('Study rooms', '스터디룸'));
    send(name, name === 'rooms' ? { day: want } : {});
  }

  const waitingPane = (pane, title) => pane.replaceChildren(
    h('header', { className: 'private-head library-head' }, h('h3', { tabIndex: -1 }, title)));

  // ───────────────────────────────────────────────────────────── study rooms

  const top = h('div', { className: 'lib-group' });
  const bottom = h('div', { className: 'lib-group' });
  const chips = h('div', { className: 'lib-days' });
  chips.setAttribute('role', 'group');
  chips.setAttribute('aria-label', t('Day', '날짜'));

  // The smallest and the largest group that any BUFS study room takes.
  const LEAST = 2, MOST = 8;
  const count = h('output', {});
  const steps = [[-1, '−', t('One person fewer', '한 명 줄이기')], [1, '+', t('One person more', '한 명 늘리기')]].map(([by, sign, label]) => {
    const step = button('', sign, () => {
      people = Math.min(MOST, Math.max(LEAST, people + by));
      narrow();
    });
    step.removeAttribute('id');
    step.dataset.by = String(by);
    step.setAttribute('aria-label', label);
    return step;
  });
  const lengths = [1, 2, 3].map(n => {
    const choice = button('', t(hoursWord(n), `${n}시간`), () => {
      hours = n;
      narrow();
    });
    choice.removeAttribute('id');
    choice.dataset.hours = String(n);
    return choice;
  });
  const length = h('div', { className: 'lib-hours' }, ...lengths);
  length.setAttribute('role', 'group');
  length.setAttribute('aria-label', t('How long', '이용 시간'));
  const filters = h('div', { className: 'lib-filters' },
    h('div', { id: 'lib-people', className: 'lib-people' }, steps[0], count, steps[1]), length);
  filters.firstChild.setAttribute('role', 'group');
  filters.firstChild.setAttribute('aria-label', t('People', '인원'));
  const controls = h('div', { className: 'lib-group lib-narrow' }, chips, filters);

  function hoursWord(n) { return n === 1 ? '1 hour' : `${n} hours`; }
  const minutes = clock => Number(clock.slice(0, 2)) * 60 + Number(clock.slice(3));
  const wrapped = clock => String(Number(clock.slice(0, 2)) % 24).padStart(2, '0') + clock.slice(2);

  /** @param {string} from @param {string} to */
  function span(from, to) {
    const nextStart = minutes(from) >= 1440, nextEnd = minutes(to) > 1440;
    if (!nextEnd) return `${from}–${to}`;
    const start = nextStart ? wrapped(from) : from;
    return t(`${start}–${wrapped(to)} next day`,
      nextStart ? `다음 날 ${start}–${wrapped(to)}` : `${start}–다음 날 ${wrapped(to)}`);
  }

  /** @param {Room} room @param {number} n */
  const seats = (room, n) => (room.least === null || room.least <= n) && (room.most === null || n <= room.most);
  /** @param {Room} room @param {number} long */
  const stretches = (room, long) => room.free.filter(free => minutes(free.last) - minutes(free.first) >= long * 60);
  const fitting = () => rooms.rows.filter(room => room.open && seats(room, people));
  /** The rooms to list, the one that is free earliest first. */
  const offered = () => fitting().map(room => ({ room, free: stretches(room, hours) })).filter(each => each.free.length)
    .sort((a, b) => minutes(a.free[0].first) - minutes(b.free[0].first) || a.room.name.localeCompare(b.room.name, 'ko', { numeric: true }));
  /** Whether what was read is for the day the student is looking at. */
  const current = () => rooms !== null && (want === null || rooms.day === want);
  const some = () => rooms.whole ? '' : t('From what I could read: ', '읽은 것만 보면, ');

  function roomsHeadline() {
    const found = offered().length;
    const when = rooms.day === AcademicCalendar.today() ? t('today', '오늘') : day(rooms.day);
    const who = t(`for ${people} people for ${hoursWord(hours)} ${rooms.day === AcademicCalendar.today() ? '' : 'on '}${when}`,
      `${when}, ${people}명이 ${hours}시간 쓸 수 있는 방`);
    if (!found) return some() + t(`No room is free ${who}.`, `${who}이 없어요.`);
    return some() + t(`${found} ${found === 1 ? 'room is' : 'rooms are'} free ${who}.`, `${who}이 ${found}곳 있어요.`);
  }

  function bookingRow({ room, day: date, first: from, last, state }) {
    const when = date && from && last ? `${day(date)} ${span(from, last)}` : t('See the time at the library', '시간은 도서관에서 확인해 주세요');
    return h('li', {}, h('strong', {}, room), line('lib-facts', [when, state].filter(Boolean).join(' · ')));
  }

  function myBookings() {
    const { mine } = rooms;
    if (!mine) {
      return h('section', { id: 'lib-mine', className: 'lib-part' }, line('record-warning', t('I couldn’t read your room bookings. ', '내 예약은 읽지 못했어요. '),
        open(BOOKINGS, t('Check at the library', '도서관에서 확인하기'))));
    }
    return part('mine', t('My bookings', '내 예약'), mine, bookingRow, BOOKINGS, '',
      mine.rows.length ? open(BOOKINGS, t('See bookings at the library', '도서관에서 예약 보기')) : null);
  }

  /** @param {{room: Room, free: Stretch[]}} each */
  function roomRow({ room, free }) {
    const id = 'lib-room-' + room.id;
    const size = room.least !== null && room.most !== null ? t(`${room.least}–${room.most} people`, `${room.least}–${room.most}명`) : '';
    const link = open(`${ROOMS}/${room.id}/${rooms.day}`, t('Book this room', '예약하러 가기'), 'lib-extend');
    link.setAttribute('aria-describedby', id);
    return h('li', {}, h('strong', { id }, room.name),
      line('lib-facts', [room.floor, size].filter(Boolean).join(' · ')),
      h('p', { className: 'lib-free' }, ...free.map(each => h('span', {}, span(each.first, each.last)))),
      link);
  }

  /** What the library's form will ask and what not turning up costs, said once, before the first link to it. */
  function beforeBooking() {
    const { missed } = rooms;
    const tally = missed ? t(` Bookings you didn’t turn up for so far: ${missed.count}${missed.limit === null ? '' : `, limit ${missed.limit}`}.`,
      ` 지금까지 예약하고 안 간 횟수는 ${missed.count}회예요${missed.limit === null ? '' : ` (한도 ${missed.limit}회)`}.`) : '';
    return line('my-note lib-how', t(
      `${OwnChrome.offered ? 'The form on the library’s page' : 'On the library’s page you sign in again first. The form then'} asks for the start and end time, the purpose, and each companion’s exact name and student number. You need at least one companion. The room is booked as soon as you press 신청 there.`,
      `도서관 페이지에서 ${OwnChrome.offered ? '' : '먼저 다시 로그인해요. 그다음 '}시작·끝 시간과 용도, 함께 쓰는 사람의 정확한 이름과 학번을 적어요. 함께 쓰는 사람이 1명 이상 있어야 해요. 거기서 ‘신청’을 누르면 바로 예약돼요.`) + tally);
  }

  /** The nearest thing that would fit, computed from what is known. */
  function instead() {
    const offer = (text, act) => {
      const choice = button('', text, act);
      choice.removeAttribute('id');
      choice.className = 'lib-instead private-switch';
      return choice;
    };
    const holding = rooms.rows.filter(room => seats(room, people));
    if (!holding.length) {
      const most = Math.max(0, ...rooms.rows.filter(room => room.open && room.most !== null && room.most < people).map(room => room.most));
      return h('div', { className: 'lib-none' }, line('my-note', some() + t(`No study room takes ${people} people.`, `${people}명이 쓸 수 있는 스터디룸은 없어요.`)),
        most ? offer(t(`Look for ${most} people`, `${most}명으로 보기`), () => {
          people = most;
          narrow();
        }) : null);
    }
    const shorter = [2, 1].find(long => long < hours && fitting().some(room => stretches(room, long).length));
    if (shorter) {
      return h('div', { className: 'lib-none' }, offer(t(`See ${hoursWord(shorter)} instead`, `${shorter}시간으로 보기`), () => {
        hours = shorter;
        narrow();
      }));
    }
    const next = rooms.days[rooms.days.indexOf(rooms.day) + 1];
    return next ? h('div', { className: 'lib-none' }, offer(t(`Look on ${day(next)}`, `${day(next)} 확인해 보기`), () => choose(next))) : null;
  }

  /** The rooms that are not in the list for a reason other than their times, in one line. */
  function others() {
    const small = rooms.rows.filter(room => room.open && !seats(room, people)).map(room => room.name);
    const closed = rooms.rows.filter(room => !room.open).map(room => room.name + (room.why ? ` (${room.why})` : ''));
    const words = [
      small.length ? t(`Not for ${people} people: `, `${people}명은 안 되는 방: `) + small.join(', ') : '',
      closed.length ? t('Not open for booking: ', '예약을 안 받는 방: ') + closed.join(', ') : '',
    ].filter(Boolean).join(' · ');
    return words ? line('my-note lib-quiet', words) : null;
  }

  /** Draws what depends on the number of people and the length. Nothing is asked of the server. */
  function paintList() {
    const found = offered();
    bottom.replaceChildren(...[
      rooms.whole ? null : line('record-warning', t('Some rooms couldn’t be read. ', '읽지 못한 방이 있어요. '),
        open(ROOMS, t('Check at the library', '도서관에서 확인하기'))),
      found.length ? beforeBooking() : null,
      found.length ? h('ul', { className: 'lib-list lib-room-list' }, ...found.map(roomRow)) : instead(),
      others(),
    ].filter(Boolean));
  }

  function showChoice() {
    count.textContent = t(`${people} people`, `${people}명`);
    // Only marked, so that the last step keeps the focus.
    steps[0].setAttribute('aria-disabled', String(people === LEAST));
    steps[1].setAttribute('aria-disabled', String(people === MOST));
    for (const choice of lengths) choice.setAttribute('aria-pressed', String(Number(choice.dataset.hours) === hours));
  }

  function narrow() {
    showChoice();
    if (!current()) return;
    top.querySelector('h3').textContent = roomsHeadline();
    paintList();
    // The button that offered something else is gone with the old list.
    if (document.activeElement === document.body) top.querySelector('h3').focus({ preventScroll: true });
  }

  function paintChips() {
    const chosen = want ?? rooms.day;
    if (chips.dataset.days !== rooms.days.join()) {
      chips.dataset.days = rooms.days.join();
      chips.replaceChildren(...rooms.days.map(date => {
        const chip = button('', '', () => choose(date));
        const weekday = new Date(date + 'T00:00:00Z').toLocaleDateString(t('en', 'ko'), { weekday: 'short', timeZone: 'UTC' });
        chip.removeAttribute('id');
        chip.className = 'private-switch';
        chip.dataset.day = date;
        chip.setAttribute('aria-label', day(date));
        chip.replaceChildren(h('span', {}, weekday), h('strong', {}, `${Number(date.slice(5, 7))}.${Number(date.slice(8, 10))}`));
        return chip;
      }));
    }
    for (const chip of chips.children) chip.setAttribute('aria-pressed', String(chip.dataset.day === chosen));
  }

  function place() {
    if (top.parentNode !== panes.rooms) panes.rooms.replaceChildren(top, controls, bottom);
  }

  function paintRooms() {
    const taken = new Date(rooms.taken).toLocaleTimeString('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    const header = cards.head(roomsHeadline(), taken);
    header.querySelector('h3').setAttribute('aria-live', 'polite');
    top.replaceChildren(...[
      header,
      live ? null : line('record-sample', t('Demo · Fictional student', '체험용 · 가상 학생')),
      myBookings(),
    ].filter(Boolean));
    paintChips();
    showChoice();
    place();
    paintList();
  }

  /** Another day is another reading. The earlier day's rooms never stand under the new one. @param {string} date */
  function choose(date) {
    if (session.busy || date === (want ?? rooms.day)) return;
    board.style.minHeight = board.offsetHeight + 'px';
    board.removeAttribute('data-arrive');
    want = date;
    paintChips();
    top.replaceChildren(h('header', { className: 'private-head library-head' }, h('h3', { tabIndex: -1 }, day(date))));
    bottom.replaceChildren();
    if (document.activeElement === document.body) chips.querySelector('[aria-pressed="true"]').focus({ preventScroll: true });
    send('rooms', { day: date });
  }

  function roomsUnread() {
    if (!rooms) {
      cards.unread(panes.rooms, {
        has: false, home: ROOMS, homeLabel: t('Open the library', '도서관 열기'), title: silent(),
        text: t('You are signed in, but I couldn’t read the study rooms. Try again in a moment, or open the library yourself.',
          '로그인은 됐지만 스터디룸을 읽지 못했어요. 잠시 후 다시 확인하거나 도서관에서 직접 봐 주세요.'),
      });
    } else if (current()) {
      cards.unread(panes.rooms, { has: true, stale: stale() });
    } else {
      top.replaceChildren(h('header', { className: 'private-head library-head' }, h('h3', { tabIndex: -1 }, day(want))));
      bottom.replaceChildren(line('record-warning', t('I couldn’t read this day. ', '이 날은 읽지 못했어요. ')),
        h('div', { className: 'record-actions' }, againButton(), open(ROOMS, t('Open the library', '도서관 열기'))));
    }
  }

  // ───────────────────────────────────────────────────────────── consent

  function consent(issue) {
    const warning = issue ? {
      browser: t('The private browser couldn’t open the library. Please try again in a moment.', '비공개 브라우저에서 도서관을 열지 못했어요. 잠시 후 다시 시도해 주세요.'),
      browser_error: t('The private browser stopped responding. Please sign in again.', '비공개 브라우저가 응답하지 않아요. 다시 로그인해 주세요.'),
      unconfirmed: t('The sign-in page changed unexpectedly, so I stopped. Please try again.', '로그인 화면이 예상과 달라 멈췄어요. 다시 시도해 주세요.'),
      login: t('Sign-in was not finished in time. Nothing was read.', '로그인이 시간 안에 끝나지 않았어요. 아무것도 읽지 않았어요.'),
      signed_out: t('Your library sign-in ended. Please sign in again.', '도서관 로그인이 끝나 버렸어요. 다시 로그인해 주세요.'),
      unfinished: t('The library asks you to finish another step first, such as a privacy agreement or a new password. Finish it once on the library’s own site, then sign in here again.',
        '도서관에서 먼저 해야 할 일이 있대요. 개인정보 동의나 비밀번호 변경 같은 거예요. 도서관 사이트에서 한 번 마친 뒤 여기서 다시 로그인해 주세요.'),
    }[issue] ?? t('Something went wrong, so I stopped. Please try again.', '문제가 생겨 멈췄어요. 다시 시도해 주세요.') : null;
    const signIn = button('record-connect', t('Sign in to the library', '도서관 로그인'), () => send('connect'));
    frame.replaceChildren(...[
      h('h3', { tabIndex: -1 }, first === 'rooms' ? t('I’ll look for free study rooms', '빈 스터디룸을 확인해 드릴게요')
        : t('I’ll check your library loans', '도서관 대출 현황을 확인해 드릴게요')),
      warning ? line('record-warning', warning, ...(issue === 'unfinished' ? [' ', open(SIGN_IN, t('Open the library sign-in', '도서관 로그인 페이지 열기'))] : [])) : null,
      line('', first === 'rooms'
        ? t('After you sign in, you’ll see which study rooms are free and when, your room bookings, and your library loans.',
          '로그인하면 스터디룸이 언제 비는지와 내 예약, 빌린 책까지 보여 드려요.')
        : t('After you sign in, you’ll see your borrowed books, due dates, reservations, borrowing restrictions and free study rooms.',
          '로그인하면 빌린 책과 반납일, 예약한 책, 대출 제한, 빈 스터디룸을 한눈에 보여 드려요.')),
      h('ul', { className: 'private-terms' },
        h('li', {}, cards.signInTerm(t('You sign in on the real library page, in a private browser on our server. Your password is never saved or sent to the AI.',
          '서버의 비공개 브라우저에 열린 실제 도서관 화면에서 로그인해요. 비밀번호는 저장하지 않고 AI에게도 보내지 않아요.'))),
        h('li', {}, t('I only read your loans, reservations and restrictions, and the study rooms with your bookings and no-show count. I don’t extend or reserve anything.',
          '대출, 책 예약, 대출 제한과 스터디룸 빈 시간, 내 스터디룸 예약, 예약하고 안 간 횟수만 읽어요. 연장이나 예약은 대신 하지 않아요.')),
        h('li', {}, t('Nothing read here is sent to the AI.', '여기서 읽은 내용은 AI에게 보내지 않아요.')),
        h('li', {}, t('Everything is forgotten when you close this card, or after 15 minutes without use.',
          '이 창을 닫으면 모두 잊어요. 15분 동안 쓰지 않아도 닫혀요.'))),
      h('div', { className: 'record-actions' }, signIn),
    ].filter(Boolean));
  }

  consent();
  ui.composerChanged();
};
