'use strict';

/** Only invented examples go into the tour. Never open a real card, submit a form, or copy a live student's fields. */
const WelcomeExamples = (() => {
  const t = (en, ko) => state.lang === 'ko' ? ko : en;
  const div = (className, ...children) => h('div', { className }, ...children);
  const span = (className, ...children) => h('span', { className }, ...children);
  const button = (name, text) => h('button', { type: 'button', className: name }, text);
  const pressed = (node, on) => {
    node.ariaPressed = String(on);
    return node;
  };
  const tabs = (name, labels, second) => {
    const bar = div('segments ' + name, ...labels.map((label, i) => pressed(button('', label), i === Number(second))));
    return bar;
  };
  // Save the empty toolbar before start.js wires the composer. No form, draft or conversation is cloned.
  const toolbar = $('.composer-row').cloneNode(true);
  const emptyLimit = $('#daily-limit').cloneNode(true);

  function frame(content, target) {
    const bar = h('header', { className: 'bar' },
      h('img', { src: $('.welcome-brand img').src, width: 24, height: 24, alt: '' }),
      button('icon-button', icon('sidebar')), div('bar-actions', button('icon-button', icon('settings'))));
    const node = div('demo-scene', bar, div('demo-content', content));
    // A view such as an answer can come with listeners. Keep only its presentation.
    for (const link of node.querySelectorAll('a')) link.removeAttribute('href');
    return { node: node.cloneNode(true), target };
  }

  function compose(text, choice) {
    const row = toolbar.cloneNode(true);
    for (const part of row.querySelectorAll('[data-t]')) setText(part, words()[part.dataset.t]);
    row.querySelector('[type=submit]').disabled = !text;
    const field = h('textarea', { readOnly: true, rows: 2, value: text, placeholder: words().askPlaceholder });
    const box = div('composer field', field, row);
    const home = h('main', { className: 'demo-home' }, box);
    home.dataset.task = '';
    if (choice) {
      const list = Skills.examples(text);
      const active = 'skill-' + choice;
      list.forEach(item => item.setAttribute('aria-selected', String(item.id === active)));
      row.before(div('skill-fold', div('skill-menu', ...list)));
      home.classList.add('choosing');
      return frame(home, '#' + active);
    }
    field.toggleAttribute('data-typing', Boolean(text));
    home.prepend(h('h2', { className: 'hero-title' }, words().heroTitles[0]));
    return frame(home, '[type=submit]');
  }

  function choose(sign, name) {
    const start = compose('');
    start.target = sign === '/' ? '#skill-button' : '#mention-button';
    return [start, compose(sign, name)];
  }

  function exchange() {
    return t('Exchange application', '교환학생 신청');
  }

  function question(checklist) {
    const title = t('Exchange student applications', '교환학생 모집 안내');
    const text = checklist ? t('/checklist ', '/준비 ') + exchange() : t('What do I need for an exchange?', '교환학생 신청에 어떤 서류가 필요해?');
    const answer = checklist ? t('Here are the first steps.', '준비할 일을 순서대로 정리했어요.') :
      t('Start with your transcript and a study plan. Check the notice for any extra documents your host university requires.',
        '성적증명서와 수학계획서를 먼저 준비해 보세요. 지원할 학교에 따라 추가 서류가 있을 수 있으니 모집 공지도 함께 확인해 주세요.');
    const application = checklist ? { title: exchange(), steps: [
      t('Check eligibility', '지원 자격 확인하기'), t('Get a transcript', '성적증명서 발급받기'), t('Write a study plan', '수학계획서 작성하기'),
    ].map(action => ({ action, source: 0 })) } : null;
    const sources = [{ title, url: 'https://www.bufs.ac.kr/', excerpt: t('Transcript, study plan', '제출 서류에 성적증명서와 수학계획서 포함') }];
    const result = { kind: 'done', status: 'completed', ok: true, completion: 'complete', answer, raw: { application, sources } };
    const card = buildCard(words(), { runId: 'example', result }, true);
    const thread = h('article', { className: 'turn' }, h('p', { className: 'student' }, text), div('feed', card));
    if (checklist) {
      const plan = card.querySelector('.application-plan');
      return [...choose('/', 'checklist'), compose(text), frame(plan)];
    }
    const closed = frame(thread, '.answer-sources summary');
    card.querySelector('.answer-sources').open = true;
    return [compose(text), closed, frame(thread)];
  }

  function thorough() {
    const start = compose(t('Can you compare these scholarships?', '이 장학금들의 신청 조건을 비교해 줄래?'));
    start.target = '#thorough-switch';
    const node = start.node.cloneNode(true);
    node.querySelector('textarea').removeAttribute('data-typing');
    node.querySelector('#thorough-switch').ariaChecked = 'true';
    const hint = $('#thorough-hint').cloneNode(true);
    hint.hidden = false;
    node.querySelector('.composer').append(hint);
    return [start, { node }];
  }

  function limit() {
    const text = t('Any scholarships outside BUFS?', '교외 장학금도 찾아줄래?');
    const answer = t('Let’s look through the Korea Student Aid Foundation’s list together.',
      '한국장학재단의 교외 장학금 목록에서 함께 찾아봐요.');
    const start = compose(text);
    const after = compose('');
    const thread = h('article', { className: 'turn' }, h('p', { className: 'student' }, text),
      div('answer-body', h('p', {}, answer)));
    after.node.querySelector('.hero-title').replaceWith(thread);
    for (const [scene, questions] of [[start, 3], [after, 2]]) {
      const bar = emptyLimit.cloneNode(true);
      bar.hidden = false;
      DailyLimit.showAmount(bar, { whose: 'student', questions, share: questions / 5 });
      scene.node.querySelector('.demo-home').append(bar);
    }
    return [start, after];
  }

  function roadmap() {
    const item = (part, lane, title) => ({
      year: 2027, part, items: [{ title, lane, needs: [], sources: [], why: '' }],
    });
    const goal = t('Become a translator', '번역가가 되고 싶어');
    const road = Roadmap.render({ sources: [], roadmap: {
      goal, fit: 'enough', reason: '', other_ways: [], have: [], assumed: [], needs: [], more: [],
      periods: [
        item('spring', 'courses', t('Take a translation course', '번역 실습 수업 듣기')),
        item('summer', 'experience', t('Build a portfolio', '번역 포트폴리오 만들기')),
        item('fall', 'applying', t('Apply for an internship', '번역 인턴십 지원하기')),
      ],
    } });
    road.replaceChildren(road.querySelector('.road-board'));
    return [...choose('@', 'roadmap'), compose(Skills.ROADMAP[state.lang] + ' ' + goal), frame(road)];
  }

  function side(key, symbol, heading, ...body) {
    const header = h('summary', { className: 'notice-heading' }, span('notice-symbol', icon(symbol)), h('h2', {}, heading));
    return h('details', { id: key + '-disclosure', className: 'demo-side', open: true }, header, div('notice-body', ...body));
  }

  function notices() {
    const w = words();
    const card = buildNotice({
      key: 'example', board: { ko: '국제교류처', en: 'International Office' },
      title: { ko: '가을학기 교환학생 모집 안내', en: 'Apply for the fall exchange programme' },
      posted: AcademicCalendar.today(), url: 'https://www.bufs.ac.kr/',
    }, w);
    setText(card.querySelector('.notice-ask-label'), w.askNotice);
    const keep = card.querySelector('.notice-save');
    paintBookmark(keep, false, w);
    const count = t('Saved (1)', '저장한 공지 1');
    const menu = tabs('notice-seg', [w.tabTop, w.tabSaved], false);
    const panel = side('notice', 'megaphone', w.noticesTitle,
      div('notice-tabs', menu, button('notice-filter icon-button', icon('filter'))), h('ol', { className: 'notice-list' }, card));
    const initial = frame(panel, '.notice-save');
    paintBookmark(keep, true, w);
    setText(menu.lastChild, count);
    const saved = frame(panel, '.notice-ask');
    const attached = buildAttachment('example');
    setText(attached.querySelector('.ask-notice-board'), card.querySelector('.notice-category').textContent);
    setText(attached.querySelector('.ask-notice-title'), card.querySelector('.notice-link span').textContent);
    const question = compose(t('Can I apply?', '나도 지원할 수 있어?'));
    question.node.querySelector('.composer').prepend(div('ask-notices', attached));
    return [initial, saved, question];
  }

  const tasks = (...body) => side('tasks', 'tasks', t('My tasks', '내 할 일'), ...body);

  function watches() {
    const topic = t('Summer internships abroad', '여름 해외 인턴십');
    const input = h('input', { id: 'watch-topic', value: topic });
    input.toggleAttribute('data-typing', true);
    const form = h('div', { id: 'watch-form' }, h('label', {}, t('Which notices are you looking for?', '어떤 공지를 찾고 있나요?')),
      input, h('p', { id: 'watch-info' }, t('Leave out personal details. Alerts appear here only.', '개인정보는 쓰지 마세요. 여기에서만 알려 드려요.')),
      div('', span('select', h('select', { id: 'watch-days' }, h('option', {}, t('30 days', '30일')))),
        h('button', { id: 'watch-start', className: 'solid' }, t('Start watch', '알림 시작'))));
    const panel = h('section', { id: 'watch-panel', className: 'card' }, h('h3', {}, t('Topic watches', '관심 공지 알림')), form);
    const start = frame(tasks(panel), '#watch-start');
    form.replaceWith(h('article', { className: 'watch-row' },
      h('strong', {}, topic), h('p', {}, t('Until May 31', '5월 31일까지')),
      div('watch-hit', h('a', {}, span('watch-new badge', t('New', '새 공지')),
        ...outward(t('Summer internship in Japan', '하계 일본 인턴십 참가자 모집'))), button('watch-save icon-button small', icon('bookmark'))),
      div('', button('watch-stop small ghost', t('Stop watch', '알림 중지')))));
    return [start, frame(tasks(panel))];
  }

  function dashboard() {
    const open = h('button', { id: 'open-dashboard', className: 'list-row' }, icon('calendar'), span('', t('Open dashboard', '내 일정 한눈에 보기')), icon('next'));
    const plan = h('a', { className: 'plan-link list-row' }, h('strong', {}, exchange()), span('', t('1 of 3 done', '3개 중 1개 완료')));
    const start = frame(tasks(open, h('section', { id: 'plan-list', className: 'card' }, plan)), '#open-dashboard');
    const date = (day, title) => h('label', { className: 'dashboard-date list-row' }, h('input', { type: 'checkbox' }),
      span('', h('time', {}, day), span('', title)));
    const dates = h('section', { className: 'dashboard-dates' },
      h('h3', {}, t('Upcoming deadlines', '다가오는 마감일'), span('', '2')),
      date(t('Fri, Mar 12 at 5:00 PM', '3월 12일 (금) 오후 5:00'), exchange()), date(t('Fri, Mar 19', '3월 19일 (금)'), t('Language scholarship', '어학 장학금 신청')));
    const download = h('button', { id: 'download-deadlines', className: 'primary large', disabled: true }, t('Download calendar file (0)', '캘린더 파일 받기 (0)'));
    const view = h('div', { id: 'task-dashboard' },
      h('header', { className: 'window-head' }, h('h2', {}, t('My tasks', '내 할 일')), icon('close')),
      h('div', { id: 'dashboard-body', className: 'window-body' }, dates), h('footer', {}, download));
    const before = frame(view, 'input');
    dates.querySelector('input').checked = true;
    download.disabled = false;
    setText(download, t('Download calendar file (1)', '캘린더 파일 받기 (1)'));
    return [start, before, frame(view)];
  }

  function calendar() {
    const title = { ko: '중간고사', en: 'Midterms' };
    const events = [
      { first: '2027-04-05', last: '2027-04-08', kind: 'registration', title: { ko: '수강 철회', en: 'Course withdrawal' } },
      { first: '2027-04-19', last: '2027-04-23', kind: 'exam', title },
    ];
    const days = t('Sun Mon Tue Wed Thu Fri Sat', '일 월 화 수 목 금 토').split(' ');
    const month = h('table', { className: 'calendar-grid' },
      h('thead', {}, h('tr', {}, ...days.map(day => h('th', {}, day)))),
      h('tbody', {}, ...AcademicCalendar.weeks(events, '2027-04-12', '2027-04', [])));
    const date = month.querySelector('[data-calendar-day="2027-04-19"]');
    const list = h('ul', { className: 'calendar-events' });
    const view = div('calendar-panel card',
      div('calendar-head', h('h3', {}, t('April 2027', '2027년 4월')), button('icon-button small', icon('prev')), button('icon-button small', icon('next'))),
      div('calendar-days', month), list);
    const before = frame(view, '[data-calendar-day="2027-04-19"]');
    pressed(date, true);
    const exam = h('li', {}, span('calendar-dot'), span('calendar-when', t('Apr 19 – 23', '4.19 – 4.23')), span('calendar-what', title[state.lang]));
    exam.dataset.kind = 'exam';
    list.append(exam);
    return [before, frame(view)];
  }

  function profile() {
    const w = words();
    const group = selector => {
      // Only read the public button definitions. The selected values are independent of the profile.
      const bar = $(selector);
      return div(bar.className, ...[...bar.querySelectorAll('button')].map(chip => {
        const option = button('chip', w[chip.dataset.t]);
        option.value = chip.value;
        return pressed(option, false);
      }));
    };
    const years = group('.profile-years');
    const focus = group('.profile-focus');
    const status = h('p', { id: 'profile-status' });
    const panel = div('profile',
      div('window-head', h('h2', {}, w.profile), icon('close')),
      div('profile-body window-body', div('profile-wide', span('', w.profileYear), years), div('profile-wide', span('', w.profileFocus), focus), status));
    const start = frame(panel, '.profile-years [value="2"]');
    pressed(years.querySelector('[value="2"]'), true);
    const selected = frame(panel, '.profile-focus [value="exchange"]');
    pressed(focus.querySelector('[value="exchange"]'), true);
    setText(status, w.profileSaved);
    return [start, selected, frame(panel)];
  }

  function account() {
    const w = words();
    const sections = [['history', w.recent], ['megaphone', w.noticesTitle], ['calendar', w.calendarTitle]];
    const profile = button('menu-profile list-row', span('menu-face', icon('person')));
    profile.append(span('menu-name', w.signIn));
    const start = frame(div('demo-sidebar',
      ...sections.map(([symbol, title]) => h('summary', { className: 'notice-heading' }, span('notice-symbol', icon(symbol)), h('h2', {}, title))),
      profile), '.menu-face');
    const google = h('a', { className: 'google-button' },
      $('#to-google img').cloneNode(), w.signInWithGoogle);
    return [start, frame(div('profile sign-in',
      div('window-head', h('h2', {}, w.signIn), icon('close')),
      div('window-body', google, h('p', { className: 'sign-in-small' }, w.signInAge, ' ', h('a', {}, w.signInPrivacy)))))];
  }

  function recent() {
    const w = words();
    const today = recentSection('today');
    setText(today.querySelector('h3'), w.recentToday);
    const rows = [exchange(), t('Shuttle timetable', '셔틀버스 시간표'), t('Study groups', '스터디 모임')].map(title => {
      const row = recentRow();
      setText(row.querySelector('.recent-text'), title);
      return row;
    });
    today.querySelector('ul').append(...rows);
    const search = div('recent-search field', icon('search'), h('input', { type: 'search', placeholder: w.searchChats }));
    const list = h('nav', { id: 'recent-list' }, today);
    const view = side('recent', 'history', w.recent, div('recent-search-bar', search), list);
    const start = frame(view, '.recent-more');
    const pin = button('list-row demo-pin', icon('pushpin'));
    pin.append(w.pinChat);
    const rename = button('list-row', icon('pencil'));
    rename.append(w.renameChat);
    const remove = button('list-row danger', icon('trash'));
    remove.append(w.deleteItem);
    const menu = div('recent-menu floating', rename, pin, remove);
    view.append(menu);
    const action = frame(view, '.demo-pin');
    menu.remove();
    const pinned = recentSection('pinned');
    setText(pinned.querySelector('h3'), w.recentPinned);
    pinned.querySelector('ul').append(rows[0]);
    list.prepend(pinned);
    return [start, action, frame(view)];
  }

  function privateCard(title, ...parts) {
    return h('section', { id: 'portal-session', className: 'card' },
      div('my-head', h('h2', {}, title), span('', t('Fictional example', '가상 예시')),
        h('button', { id: 'my-close', className: 'small ghost' }, t('Disconnect', '연결 해제'))),
      div('private-card', ...parts));
  }

  function portal() {
    const answer = div('answer-body', h('p', { id: 'record-answer' },
      t('You’ve earned 68 credits so far.', '지금까지 이수한 학점은 총 68학점이에요.')));
    const evidence = h('details', { className: 'record-sources', open: true },
      h('summary', {}, t('Sources · 1', '확인한 기록 · 1')),
      div('record-fact', h('p', {}, t('Student portal · Grade report', '학생포털 · 성적 조회')), h('strong', {}, t('Credits earned · 68', '취득 학점 · 68'))));
    return [...choose('@', 'portal'), compose(t('@portal How many credits do I have?', '@학생포털 지금까지 몇 학점 들었어?')),
      frame(privateCard(words().sitePortalShort, answer, evidence))];
  }

  function timetable() {
    const title = t('My timetable', '내 시간표');
    const controls = div('my-controls', ...[t('Next class', '다음 수업'), t('Today', '오늘'), t('Tomorrow', '내일'), t('This week', '이번 주')]
      .map(label => button('chip', label)));
    const upcoming = div('my-class', div('', h('time', {}, '10:30'), h('p', { className: 'my-day' }, t('Tuesday', '화요일'))),
      div('', h('strong', {}, 'D301'), h('p', { className: 'my-room' }, t('English conversation', '영어 회화'))));
    const card = h('article', { className: 'my-card' }, h('h3', {}, t('Next class', '다음 수업')), upcoming);
    const panel = privateCard(title, card, controls);
    const next = frame(panel, '.my-controls button:nth-child(2)');
    setText(card.firstChild, t('Today', '오늘'));
    card.append(div('my-class', div('', h('time', {}, '14:00'), h('p', { className: 'my-day' }, t('Tuesday', '화요일'))),
      div('', h('strong', {}, 'F201'), h('p', { className: 'my-room' }, t('World literature', '세계 문학')))));
    return [next, frame(panel)];
  }

  function eclass() {
    const row = (day, title, course, when) => h('li', {}, h('a', { className: 'eclass-row list-row' },
      span('eclass-left badge tone-critical', day), span('eclass-what', h('strong', {}, ...outward(title)), h('small', {}, course)), span('eclass-when', when)));
    const items = h('ul', { className: 'eclass-list' },
      row(t('Today', '오늘'), t('Essay outline', '에세이 개요'), t('English · Assignment', '영어 작문 · 과제'), t('Due Mon, Apr 12 at 11:59 PM', '4월 12일 (월) 오후 11:59까지')),
      row(t('Tomorrow', '내일'), t('Week 6 lecture', '6주 차 강의'), t('Linguistics · Video', '언어학 · 강의 영상'), t('Due Tue, Apr 13 at 6:00 PM', '4월 13일 (화) 오후 6:00까지')));
    const board = div('eclass-board', div('private-head', h('h3', {}, t('Your e-Class at a glance', 'e-Class 한눈에 보기'))),
      h('section', { className: 'eclass-part' }, h('h4', {}, t('To do now', '지금 할 일'), ' ', span('private-count badge eclass-count', '2')), items));
    return [...choose('@', 'e-Class'), compose(t('@e-Class What’s due this week?', '@e-Class 이번 주에 마감하는 과제 있어?')),
      frame(privateCard('e-Class', board))];
  }

  function library(rooms) {
    const loans = t('Loans', '대출'), study = t('Study rooms', '스터디룸');
    const bar = tabs('lib-tabs', [loans, study], rooms);
    const loan = (title, date, label) => h('li', {}, h('strong', {}, title),
      h('p', { className: 'lib-due' }, span('lib-left badge tone-critical', icon('calendar'), label), span('', date)));
    const books = h('ul', { className: 'lib-list' },
      loan(t('The Little Prince', '어린 왕자'), t('Due Mon, Apr 12', '반납일 4월 12일 (월)'), t('Due today', '오늘까지')),
      loan(t('A Room of One’s Own', '자기만의 방'), t('Due Wed, Apr 14', '반납일 4월 14일 (수)'), t('2 days left', '2일 남음')));
    const dates = div('lib-days', ...t('Mon Tue Wed Thu', '월 화 수 목').split(' ').map((day, i) => {
      const choice = pressed(button('chip', span('', day)), !i);
      choice.append(h('strong', {}, String(12 + i)));
      return choice;
    }));
    const room = h('ul', { className: 'lib-list lib-room-list' },
      h('li', {}, h('strong', {}, t('Study room 2', '스터디룸 2')),
        h('p', { className: 'lib-facts' }, t('3F · 3–6 people', '3층 · 3–6명')),
        h('p', { className: 'lib-free' }, span('badge', '10:00–12:00'), span('badge', '14:00–16:00')),
        h('a', { className: 'lib-extend button small' }, t('Book this room', '예약하러 가기'), icon('external'))));
    const board = div('lib-board', bar, rooms ? dates : null, rooms ? room : books);
    return [...choose('@', rooms ? 'study-rooms' : 'library'),
      compose(rooms ? t('@study-rooms', '@스터디룸') : t('@library', '@도서관')),
      frame(privateCard(words().siteLibrary, board))];
  }

  const views = {
    ask: () => question(false), skills: () => question(true), thorough, limit, notices, watches, tasks: dashboard, calendar, profile, roadmap,
    portal, timetable, eclass, library: () => library(false), rooms: () => library(true), account, recent,
  };

  return { frames: key => views[key]() };
})();
