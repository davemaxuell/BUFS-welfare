'use strict';

/**
 * The timetable card: a sample or the timetable that the student types, then questions about it. Nobody signs in for it.
 * portal.js runs the window around it and the session. What was typed stays in this tab and in the memory of the server.
 *
 * @param {{year?: number, season?: string, rows?: object[]} | null} entries What to edit. An empty one is a blank form, null the sample.
 */
window.openTimetable = function (ui, entries) {
  const { panel, session, h, t, line, button, link, field, request, disconnect, channel, isCurrent, expiry } = ui;
  const portal = 'https://m.bufs.ac.kr/Default.aspx';
  const days = () => t(['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], ['월', '화', '수', '목', '금', '토', '일']);
  const weekdays = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];
  const weekdayName = day => t(day[0].toUpperCase() + day.slice(1), days()[weekdays.indexOf(day)] + '요일');
  const terms = () => ({
    spring: t('Spring', '1학기'), summer: t('Summer', '하계'), fall: t('Fall', '2학기'), winter: t('Winter', '동계'),
  });
  const actions = () => ({
    next: t('Next class', '다음 수업'), today: t('Today', '오늘'),
    tomorrow: t('Tomorrow', '내일'), week: t('Weekly timetable', '주간 시간표'),
  });

  const sample = button('my-sample', t('Sample', '예시'), () => switchMode(false));
  const mine = button('my-manual', t('Enter my timetable', '내 시간표 입력'), () => switchMode(true));
  const content = h('div', { className: 'my-source' });
  const submit = h('button', { id: 'my-confirm', type: 'submit' }, t('Show next class', '다음 수업 보기'));
  const text = questionInput();
  text.placeholder = t('Where is my next class?', '다음 수업은 어디서 하나요?');
  const form = h('form', { autocomplete: 'off' },
    h('h3', {}, t('My class schedule', '내 수업 일정')),
    h('div', { className: 'my-tabs segments' }, sample, mine), content,
    line('my-note', t('Gemini receives typed questions. Timetable entries are kept only while this panel is open.',
      '직접 쓴 질문은 Gemini로 보내요. 입력한 시간표는 이 창이 열려 있는 동안에만 임시로 보관해요.')),
    field(t('Question · optional', '시간표 질문 (선택)'), text), submit);
  text.addEventListener('input', () => {
    submit.textContent = text.value.trim() ? t('Ask', '질문') : t('Show next class', '다음 수업 보기');
  });
  sendOnEnter(text, form);
  session.frame.append(form);

  let manual;
  function switchMode(own) {
    if (own === manual) return;
    manual = own;
    mine.setAttribute('aria-pressed', String(own));
    sample.setAttribute('aria-pressed', String(!own));
    session.status.textContent = '';
    content.replaceChildren(own ? manualForm(entries) : h('div', { className: 'my-sample' },
      line('my-note', t('Try a fictional timetable at 09:15 KST on Tuesday, 15 September 2026. No account is connected.',
        '2026년 9월 15일 화요일 오전 9시 15분 기준의 가상 시간표예요. 실제 계정은 연결되지 않아요.')),
      field(t('Sample timetable', '예시 시간표'), framed(select('source', {
        pine: t('Media Studies · Section 01', '미디어학부 · 01분반'),
        sea: t('Media Studies · Section 02', '미디어학부 · 02분반'),
      }, 'pine')))));
    entries = null;
  }
  switchMode(!!entries);
  expiry(session, 15 * 60);
  form.addEventListener('input', () => expiry(session, 15 * 60));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (session.busy || !isCurrent()) return;
    session.busy = true;
    session.source = manual ? 'manual' : form.elements.source.value;
    const query = text.value.trim() ? { text: text.value.trim() } : { action: 'next' };
    const data = manual ? { manual: readManual(form) } : {};
    form.inert = true;
    session.status.textContent = t('Preparing timetable…', '시간표를 준비하고 있어요…');
    try {
      const pending = await request('start', '', { source: session.source });
      if (!isCurrent()) return disconnect(pending.proof);
      channel?.postMessage('changed');
      session.proof = pending.proof;
      const ready = await request('confirm', pending.proof, data);
      if (!isCurrent()) return disconnect(ready.proof);
      session.proof = ready.proof;
      session.entries = data.manual;
      session.busy = false;
      session.ready = true;
      expiry(session, ready.expires_in);
      session.check = setInterval(() => ui.validate(session), 30000);
      showChat();
      ask(query);
    } catch (error) {
      if (!isCurrent()) return;
      disconnect(session.proof);
      session.busy = false;
      form.inert = false;
      const errors = {
        400: t('Check the course names, days and start times.', '과목명, 요일, 시작 시간을 확인해 주세요.'),
        404: t('Student records are unavailable. Refresh this page or try again later.', '지금은 학사 기록을 확인할 수 없어요. 페이지를 새로고침하거나 잠시 후 다시 시도해 주세요.'),
      };
      session.status.textContent = errors[error.message] || t('Could not open the timetable. Please try again.', '시간표를 열지 못했어요. 다시 시도해 주세요.');
    }
  });
  panel.scrollTop = 0;
  (manual ? mine : sample).focus({ preventScroll: true });

  function select(name, values, initial) {
    const el = h('select', { name }, ...Object.entries(values).map(([value, label]) => h('option', { value }, label)));
    el.value = String(initial);
    return el;
  }

  /** A list to choose from, in the box that draws its arrow. */
  function framed(list) { return h('span', { className: 'select' }, list); }

  function manualForm(entries) {
    const now = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' });
    const year = h('input', { name: 'year', type: 'number', min: '2000', max: '2100', required: true, value: entries?.year ?? now.slice(0, 4) });
    const season = select('season', terms(), '');
    season.prepend(h('option', { value: '' }, t('Choose term', '학기 선택')));
    season.value = entries?.season ?? '';
    season.required = true;
    const rows = h('div', { className: 'my-rows' });
    const add = button('my-add', t('Add a meeting', '수업 추가'), () => addRow(true));
    add.prepend(icon('plus'));
    function addRow(focus, entry = {}) {
      const title = h('input', { name: 'title', maxLength: 90, required: true, autocomplete: 'off', spellcheck: false, value: entry.title ?? '' });
      const weekday = select('weekday', days(), entry.weekday ?? 0);
      const start = h('input', { name: 'start', type: 'time', required: true, value: entry.start ?? '' });
      const room = h('input', { name: 'room', maxLength: 90, autocomplete: 'off', spellcheck: false, value: entry.room ?? '', disabled: !!entry.online });
      const online = h('input', { name: 'online', type: 'checkbox', checked: !!entry.online, onchange: () => { room.disabled = online.checked; } });
      const remove = h('button', { type: 'button', className: 'my-remove small ghost', onclick: () => {
        row.remove();
        add.disabled = false;
        if (rows.children.length === 1) rows.querySelector('.my-remove').disabled = true;
        add.focus();
      } }, t('Remove', '삭제'));
      const row = h('div', { className: 'my-row' },
        field(t('Course', '과목명'), title), field(t('Day', '요일'), framed(weekday)), field(t('Start (KST)', '시작 (KST)'), start),
        field(t('Room, if known', '강의실 (선택)'), room), h('label', { className: 'my-online' }, online, t('Online', '온라인')), remove);
      rows.append(row);
      rows.querySelector('.my-remove').disabled = rows.children.length === 1;
      add.disabled = rows.children.length >= 48;
      if (focus) title.focus();
    }
    for (const entry of entries?.rows ?? [{}]) addRow(false, entry);
    return h('div', { className: 'my-manual' },
      line('my-note', link(portal, t('Open BUFS portal', '학생포털 열기')),
        t('  Classes → Personal Timetable. Enter weekly meetings here. Sign in only at BUFS.', '  수업 → 개인시간표 조회에서 매주 듣는 수업을 확인하세요. 로그인은 학교 사이트에서만 해 주세요.')),
      h('div', { className: 'my-term' }, field(t('Academic year', '학년도'), year), field(t('Term', '학기'), framed(season))),
      rows, add);
  }

  function readManual(form) {
    const value = (el, name) => el.querySelector('[name=' + name + ']').value.trim();
    return {
      year: Number(value(form, 'year')), season: value(form, 'season'),
      rows: [...form.querySelectorAll('.my-row')].map(row => ({
        title: value(row, 'title'), weekday: Number(value(row, 'weekday')), start: value(row, 'start'),
        room: row.querySelector('[name=room]').disabled ? null : value(row, 'room') || null,
        online: row.querySelector('[name=online]').checked,
      })),
    };
  }

  function questionInput() {
    return h('textarea', {
      id: 'my-text', rows: 1, maxLength: 500, autocomplete: 'off', spellcheck: false,
      placeholder: t('Ask about this timetable…', '이 시간표에 대해 물어보세요…'),
    });
  }

  function sendOnEnter(text, form) {
    text.addEventListener('keydown', event => {
      if (event.key !== 'Enter' || event.shiftKey || event.isComposing || event.keyCode === 229) return;
      event.preventDefault();
      form.requestSubmit();
    });
  }

  function showChat() {
    const log = session.log = h('div', { className: 'my-log', role: 'log' });
    const controls = session.controls = h('div', { className: 'my-controls' });
    const text = session.input = questionInput();
    text.setAttribute('aria-label', t('Ask about this timetable', '이 시간표에 대해 질문하기'));
    const send = h('button', { type: 'submit', disabled: true }, t('Ask', '질문'));
    const form = h('form', { className: 'my-follow field', autocomplete: 'off' }, text, send);
    text.addEventListener('input', () => { send.disabled = session.busy || !text.value.trim(); });
    sendOnEnter(text, form);
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (session.busy || !text.value.trim()) return;
      const question = text.value.trim();
      text.value = '';
      send.disabled = true;
      ask({ text: question });
    });
    const source = session.source === 'manual' ? t('My entries', '직접 입력') : t('Sample', '예시') +
      (session.source === 'pine' ? ' · 01' : ' · 02');
    panel.querySelector('#my-close').textContent = t('Disconnect', '연결 해제');
    const change = session.entries ? t('Edit timetable', '시간표 수정') : t('Change timetable', '시간표 변경');
    session.frame.replaceChildren(
      h('div', { className: 'my-context' }, h('strong', {}, source), button('my-switch', change, () => ui.restart(session.entries), 'small')),
      log, controls, form);
    for (const [action, label] of Object.entries(actions())) {
      controls.append(button('my-' + action, label, () => ask({ action }), 'chip'));
    }
    const chooseDay = t('Weekday', '요일 선택');
    const day = select('day', { '': chooseDay, ...Object.fromEntries(weekdays.map(d => [d, weekdayName(d)])) }, '');
    day.setAttribute('aria-label', chooseDay);
    day.onchange = () => {
      if (day.value) ask({ action: day.value });
      day.value = '';
    };
    controls.append(framed(day));
    panel.scrollTop = 0;
    controls.firstChild.focus({ preventScroll: true });
  }

  async function ask(query) {
    if (!isCurrent()) return;
    const replacing = session.busy && session.pending?.text && query.action;
    if (session.busy && !replacing) return;
    session.busy = true;
    const retry = Boolean(query.message_id);
    const data = retry ? query : { message_id: crypto.randomUUID(), ...query };
    session.log.querySelector('#my-retry-local')?.remove();
    if (replacing) {
      data.replaces = session.pending.message_id;
      session.log.lastElementChild?.remove();
    }
    session.pending = data;
    if (!retry) session.log.append(line('my-question', data.text || actions()[data.action] || weekdayName(data.action)));
    session.log.scrollTop = session.log.scrollHeight;
    session.status.textContent = data.text
      ? t('Reading your question. Choose a button to skip the wait.', '질문을 확인하고 있어요. 버튼으로 바로 확인할 수 있어요.')
      : t('Checking…', '확인 중…');
    session.input.readOnly = true;
    session.input.form.querySelector('button').disabled = true;
    session.controls.inert = !data.text;
    try {
      const receipt = await request('ask', session.proof, data, session.controller.signal);
      if (!isCurrent() || session.pending !== data) return;
      expiry(session, receipt.expires_in);
      session.status.textContent = '';
      const answer = card(receipt.result);
      if (receipt.result.status === 'unavailable' && data.text) {
        answer.append(button('my-retry-local', t('Retry this question', '같은 질문 다시 시도'), () => {
          if (!isCurrent() || session.busy) return;
          answer.previousElementSibling?.remove();
          answer.remove();
          ask({ text: data.text });
        }));
      }
      session.log.append(answer);
    } catch (error) {
      if (!isCurrent() || session.pending !== data) return;
      if (error.message === '401') return ui.expired(session);
      if (error.limit) return void (session.status.textContent = limitNote(error));
      session.status.replaceChildren(t('Could not finish. ', '답변을 확인하지 못했어요. '),
        button('my-retry', t('Try again', '다시 시도'), () => ask(data), 'small'));
    } finally {
      if (isCurrent() && session.pending === data) {
        session.pending = null;
        session.busy = false;
        session.input.readOnly = false;
        session.input.form.querySelector('button').disabled = !session.input.value.trim();
        session.controls.inert = false;
        // Keep the heading and the earliest meeting visible for long weekly timetables.
        const log = session.log;
        log.scrollTop += log.lastElementChild.getBoundingClientRect().top - log.getBoundingClientRect().top - 8;
      }
    }
  }

  function card(result) {
    const source = session.source;
    if (!result.action) {
      const message = {
        guide: t('Sign in to the student portal, then choose Classes → Personal Timetable.', '학생포털 로그인 후 수업 → 개인시간표 조회를 선택하세요.'),
        exam: t('Exam rooms can differ from classrooms. Check Classes → Exam Room in the portal.', '시험 장소는 수업 장소와 달라질 수 있어요. 학생포털의 수업 → 시험강의실 조회에서 확인하세요.'),
        clarify: t('Which day do you mean? Choose a day or ask for the full timetable.', '어느 요일을 확인할까요? 요일을 알려 주시거나 주간 시간표를 눌러 주세요.'),
        unsupported: t('I can check this timetable. Close it to ask about campus life.', '여기서는 이 시간표만 조회할 수 있어요. 학교 정보는 일반 대화에서 물어보세요.'),
        unavailable: t('Questions are temporarily unavailable. Use the timetable buttons below.', '지금은 질문에 답하기 어려워요. 아래 시간표 버튼을 이용해 주세요.'),
      }[result.status];
      return h('article', { className: 'my-card' }, line('', message),
        ['guide', 'exam'].includes(result.status) ? link(portal, t('Open BUFS portal', '학생포털 열기')) : null);
    }
    const heading = {
      scheduled: result.action === 'next' ? t('Next scheduled class', '다음 예정 수업') : t('Scheduled classes', '수업 일정'),
      weekly: t('Weekly timetable', '주간 시간표'), empty: t('No courses for this term', '이 학기에는 등록한 수업이 없어요'),
      unscheduled: t('No start times listed', '등록된 수업 시간이 없어요'),
      ended: t('No further classes in this term', '이 학기의 남은 수업이 없어요'),
      outside: t('Outside this term', '해당 학기 수업 기간이 아니에요'),
      no_slot: t('No classes listed for this day', '이 요일에 등록된 수업이 없어요'),
      closed: t('No regular classes on this day', '휴업일이라 정규 수업이 없어요'),
      exam: t('Exam period. Check your exam schedule separately.', '시험 기간이에요. 시험 시간과 강의실을 따로 확인하세요.'),
      unverified: t('Weekly slots only. Teaching dates are unconfirmed.', '수업일을 확인할 수 없어 주간 시간표만 표시해요.'),
    }[result.status];
    const prefix = weekdays.includes(result.action) ? weekdayName(result.action) + ' · ' : '';
    const view = h('article', { className: 'my-card' }, h('h3', {}, prefix + heading));
    for (const item of result.classes) {
      const day = result.date ? dateWords.day(result.date, t('en', 'ko')) : days()[item.weekday] + t('', '요일');
      const where = item.online ? t('Online', '온라인') : item.room || t('Room unconfirmed', '강의실 미확인');
      const section = item.section ? t(' · Section ', ' · ') + item.section + t('', '분반') : '';
      view.append(h('div', { className: 'my-class' },
        h('div', {}, h('time', {}, item.start), line('my-day', day)),
        h('div', {}, h('strong', {}, where), line('my-room', item.title + section))));
    }
    if (result.date && !result.classes.length) view.append(line('my-note', dateWords.day(result.date, t('en', 'ko'))));
    if (result.classes.some(row => !row.room && !row.online)) {
      view.append(line('my-note', t('Verify the room in Classes → Personal Timetable.', '수업 → 개인시간표 조회에서 강의실을 확인하세요.')));
    }
    if (result.unscheduled) view.append(line('my-note',
      result.unscheduled + t(' course(s) without a start time', '개 과목 시간 미정')));
    const meta = h('footer', { className: 'my-meta' },
      line('', result.year + ' ' + terms()[result.season] + ' · ' +
        (source === 'manual' ? t('My entries', '직접 입력') : t('Sample clock', '예시 기준')) +
        ' · ' + dateWords.moment(result.checked_at.slice(0, 10), result.checked_at.slice(11, 16), t('en', 'ko'))));
    if (result.calendar) meta.append(line('', link(result.calendar.url, t('BUFS calendar', '학사일정')),
      t(' checked ', ' 확인일 ') + dateWords.plain(result.calendar.checked, t('en', 'ko'))));
    view.append(meta);
    if (result.public_questions) view.append(ui.publicSearch(session, t(result.public_questions.en, result.public_questions.ko)));
    return view;
  }
};
