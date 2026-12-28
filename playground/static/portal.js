'use strict';

// Only one turn owns the temporary portal view. It never enters the saved turn object.
(() => {
  const panel = document.getElementById('portal-session');
  let activeTurn = null;
  const h = (tag, props, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter(child => child != null));
    return node;
  };
  const portal = 'https://m.bufs.ac.kr/Default.aspx';
  const t = (en, ko) => document.documentElement.lang === 'ko' ? ko : en;
  const line = (className, ...children) => h('p', { className }, ...children);
  const button = (id, text, onclick) => h('button', { id, type: 'button', onclick }, text);
  const link = (href, text) => h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, text, ' ↗');
  const field = (label, element) => h('label', {}, h('span', {}, label), element);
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
  const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('portal-reset');
  let current = null;
  /** The cards of other sites than the student portal, by the offer that opens them. */
  const CARDS = {
    eclass: { name: () => 'e-Class', open: (ui, question) => window.openEclass(ui, question) },
    library: { name: () => t('Library', '도서관'), open: ui => window.openLibrary(ui, 'loans') },
    study_rooms: { name: () => t('Library', '도서관'), open: ui => window.openLibrary(ui, 'rooms') },
  };
  /** Which card is open. The student portal hands some questions on to another one. */
  let offer = '';
  const otherCard = () => CARDS[offer];
  const site = () => otherCard()?.name() ?? t('Student portal', '학생포털');
  const composerChanged = () => window.dispatchEvent(new Event('portal-composer'));

  async function request(op, proof, data = {}, signal) {
    const res = await fetch('/api/portal', {
      method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
      keepalive: op === 'disconnect', signal,
      headers: { 'Content-Type': 'application/json', 'X-Bufs-Session': proof },
      body: JSON.stringify({ op, ...data }),
    });
    if (!res.ok) {
      const error = new Error(String(res.status));
      if ([401, 409, 503].includes(res.status)) {
        const code = (await res.json().catch(() => null))?.error;
        if (['unconfirmed', 'signed_out', 'browser_error', 'restricted'].includes(code)) error.reason = code;
      }
      throw error;
    }
    return res.json();
  }

  function disconnect(proof) {
    if (proof) request('disconnect', proof).catch(() => {});
  }

  function clear() {
    const session = current;
    current = null;
    if (session) {
      clearTimeout(session.timer);
      clearInterval(session.check);
      session.controller.abort();
      disconnect(session.proof);
      session.proof = '';
      session.entries = null;
    }
    panel.replaceChildren();
  }

  /** Closing throws an unfinished form away, so the student confirms that first. */
  function leave() {
    if (!current?.unsaved) return close();
    const stay = button('my-stay', t('Keep going', '계속 작성하기'), () => {
      ask.remove();
      panel.querySelector('#my-close').focus();
    });
    const ask = h('div', { id: 'my-leave', className: 'record-leaving' },
      line('my-note', current.theirs
        ? t('Your page is still open. If you disconnect now, whatever you haven’t sent or saved on it is lost.', '아직 열어 둔 화면이 있어요. 지금 연결을 끊으면 저장하거나 신청하지 않은 내용은 사라져요.')
        : t('This form is not finished. If you disconnect now, what was filled in is lost.', '작성 중인 양식이 있어요. 지금 연결을 끊으면 채운 내용이 사라져요.')),
      h('div', { className: 'record-actions' }, stay, button('my-leave-now', t('Disconnect', '연결 해제'), close)));
    panel.querySelector('#my-leave')?.remove();
    panel.querySelector('.my-head').after(ask);
    stay.focus();
  }

  function close() {
    clear();
    activeTurn = null;
    panel.hidden = true;
    document.body.append(panel);
    window.dispatchEvent(new Event('portal-closed'));
  }

  function expired(session, error) {
    if (session !== current) return;
    clear();
    composerChanged();
    const reason = error?.reason || ({ 409: 'conflict', 503: 'unavailable' })[error?.message];
    const messages = {
      unconfirmed: [t('Couldn’t verify the connection', '연결 상태를 확인하지 못했어요'),
        t('The lookup stopped because I couldn’t verify the original session. Reconnect to try again.',
          '기존 로그인 상태를 확인할 수 없어 조회를 중단했어요. 다시 연결해 주세요.')],
      signed_out: [t('Sign in again', site() + '에 다시 로그인해 주세요'),
        t('Your sign-in ended during the lookup.', '조회 중에 ' + site() + ' 로그인이 종료됐어요.')],
      restricted: [t('Portal navigation stopped', '학생포털 탐색을 중단했어요'),
        t('I couldn’t verify the next step for this read-only lookup.', '조회 전용으로 접근할 수 있는 경로인지 확인하지 못했어요.')],
      browser_error: [t('Browser connection interrupted', '브라우저 연결에 문제가 발생했어요'),
        t('Reconnect to restart the private browser.', '다시 연결하면 비공개 브라우저를 다시 시작해요.')],
      unavailable: [t('Lookup unavailable', '조회 중 문제가 발생했어요'),
        t('Please try again in a moment.', '잠시 후 다시 시도해 주세요.')],
      conflict: [t('This step is out of date', '이미 지난 단계예요'),
        t('The lookup has moved on. Start again to make a new request.', '조회 단계가 변경됐어요. 처음부터 다시 시작해 주세요.')],
    };
    const message = session.records && messages[reason];
    // What the student said is still in this tab, so they do not have to say it again.
    const { question = '', earlier = [], said = [], draft = '' } = session.talk ?? {};
    panel.append(
      h('h2', { id: 'my-title' }, message?.[0] || t('Session ended', '세션이 종료됐어요')),
      h('p', { id: 'my-privacy' }, message?.[1] || (session.records ? t('The private session was cleared. Reconnect to check again.', '임시 기록을 지웠어요. 다시 연결해 주세요.')
        : t('Your temporary timetable has been cleared.', '임시 시간표와 대화를 지웠어요.'))),
      ...(session.theirs ? [line('my-note', t('If you had already pressed the final button, check in the student portal that your form arrived. If not, nothing was sent.',
        '신청을 이미 누르셨다면 접수됐는지 학생포털에서 확인해 주세요. 누르지 않았다면 제출된 건 없어요.'))] : []),
      ...(question ? [line('my-note', t('I still have what you told me, so you can go on from there after signing in again.',
        '말씀해 주신 내용은 이 창에 남아 있어요. 다시 로그인하면 이어서 도와드릴게요.'))] : []),
      ...(draft ? [line('my-note', t('What you were still writing goes back into the message field, and only you send it.',
        '쓰고 계시던 글은 메시지 입력창에 다시 넣어 둘게요. 직접 보내기 전에는 전송되지 않아요.'))] : []),
      button('my-restart', question ? t('Go on', '이어서 하기') : t('Start again', '다시 시작'),
        () => open(null, session.records ? question : undefined, [...earlier, ...said], draft)),
      button('my-close', t('Close', '닫기'), close),
    );
    panel.querySelector('#my-restart').focus();
  }

  /** Using a page of the student's own moves the end, and only the server knows of that. So it is asked once the time seems up. */
  function expiry(session, seconds) {
    clearTimeout(session.timer);
    session.timer = setTimeout(async () => {
      try {
        const status = await request('status', session.proof);
        if (current === session) expiry(session, status.expires_in);
      } catch (error) {
        expired(session, error);
      }
    }, (seconds + 1) * 1000);
  }

  async function validate(session, retried = false) {
    if (current !== session || !session?.proof || session.busy || !session.ready || document.hidden) return;
    try {
      const status = await request('status', session.proof);
      if (current !== session || session.busy) return;
      expiry(session, status.expires_in);
      session.remaining?.(status.expires_in, status.last);
    } catch (error) {
      if (current !== session || session.busy) return;
      // Without a network nobody knows whether the session is over, and a form can hang on it. Its own time still ends it.
      if (session.records && error instanceof TypeError) {
        if (!retried) setTimeout(() => validate(session, true), 600);
        return;
      }
      expired(session, error);
    }
  }

  function select(name, values, initial) {
    const el = h('select', { name }, ...Object.entries(values).map(([value, label]) => h('option', { value }, label)));
    el.value = String(initial);
    return el;
  }

  function manualForm(entries) {
    const now = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' });
    const year = h('input', { name: 'year', type: 'number', min: '2000', max: '2100', required: true, value: entries?.year ?? now.slice(0, 4) });
    const season = select('season', terms(), '');
    season.prepend(h('option', { value: '' }, t('Choose term', '학기 선택')));
    season.value = entries?.season ?? '';
    season.required = true;
    const rows = h('div', { className: 'my-rows' });
    const add = button('my-add', t('+ Add a meeting', '+ 수업 추가'), () => addRow(true));
    function addRow(focus, entry = {}) {
      const title = h('input', { name: 'title', maxLength: 90, required: true, autocomplete: 'off', spellcheck: false, value: entry.title ?? '' });
      const weekday = select('weekday', days(), entry.weekday ?? 0);
      const start = h('input', { name: 'start', type: 'time', required: true, value: entry.start ?? '' });
      const room = h('input', { name: 'room', maxLength: 90, autocomplete: 'off', spellcheck: false, value: entry.room ?? '', disabled: !!entry.online });
      const online = h('input', { name: 'online', type: 'checkbox', checked: !!entry.online, onchange: () => { room.disabled = online.checked; } });
      const remove = h('button', { type: 'button', className: 'my-remove', onclick: () => {
        row.remove();
        add.disabled = false;
        if (rows.children.length === 1) rows.querySelector('.my-remove').disabled = true;
        add.focus();
      } }, t('Remove', '삭제'));
      const row = h('div', { className: 'my-row' },
        field(t('Course', '과목명'), title), field(t('Day', '요일'), weekday), field(t('Start (KST)', '시작 (KST)'), start),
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
      h('div', { className: 'my-term' }, field(t('Academic year', '학년도'), year), field(t('Term', '학기'), season)),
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

  /** The web already answered this turn as far as it could. */
  const afterSearch = turn => turn?.result.raw.offer === 'portal_guide';
  /** The answer said how to apply, and the student chose to do the form together. */
  const forForm = turn => turn?.result.raw.offer === 'portal_form';

  /**
   * Whether another tab of this browser has an unfinished form. Only one tab can be connected, so starting here ends it there.
   * No answer within a moment means no.
   */
  async function formElsewhere() {
    if (!channel) return false;
    return new Promise(resolve => {
      const answer = found => {
        clearTimeout(timer);
        channel.removeEventListener('message', hear);
        resolve(found);
      };
      const hear = event => { if (event.data === 'form-open') answer(true); };
      const timer = setTimeout(answer, 90, false);
      channel.addEventListener('message', hear);
      channel.postMessage('form?');
    });
  }

  /** @param {string[]} said What the student had said before a connection was lost. */
  function open(entries = null, recordsQuestion, said = [], draft = '') {
    clear();
    panel.hidden = false;
    const session = current = { proof: '', busy: false, ready: false, controller: new AbortController() };
    const header = h('div', { className: 'my-head' },
      h('h2', { id: 'my-title' }, site()), h('span', {}, t('Private', '비공개')),
      button('my-close', t('Close', '닫기'), leave));
    session.frame = h('section', { className: 'my-frame' });
    session.status = line('my-message');
    session.status.setAttribute('role', 'status');
    panel.append(header, session.frame, session.status);
    if (recordsQuestion !== undefined) {
      session.records = true;
      const start = () => (otherCard()?.open ?? window.openStudentRecords)({
        panel, session, h, line, button, link, field, t, request, disconnect, channel,
        isCurrent: () => current === session, expired, expiry, validate, composerChanged, publicSearch, publicAnswer,
        restart: () => open(null, ''),
        timetable: () => open({}),
        openCard: (name, question) => { offer = name; open(null, question); },
        initialQuestion: activeTurn?.task,
        messageId: activeTurn?.messageId,
        said,
        draft,
        searched: afterSearch(activeTurn),
        helping: forForm(activeTurn),
      }, recordsQuestion);
      formElsewhere().then(found => {
        if (current !== session) return;
        if (!found) return start();
        const go = button('my-take-over', t('Go on here', '여기서 계속하기'), () => { session.frame.replaceChildren(); start(); });
        session.frame.append(line('my-note', t('You have an unfinished form open in another tab. If you go on here, that form closes.',
          '다른 탭에 작성 중인 양식이 있어요. 여기서 계속하면 그 양식은 닫혀요.')), h('div', { className: 'record-actions' }, go));
        go.focus();
      });
      return;
    }
    composerChanged();
    const sample = button('my-sample', t('Sample', '예시'), () => switchMode(false));
    const mine = button('my-manual', t('Enter my timetable', '내 시간표 입력'), () => switchMode(true));
    const content = h('div', { className: 'my-source' });
    const submit = h('button', { id: 'my-confirm', type: 'submit' }, t('Show next class', '다음 수업 보기'));
    const text = questionInput();
    text.placeholder = t('Where is my next class?', '다음 수업은 어디서 하나요?');
    const form = h('form', { autocomplete: 'off' },
      h('h3', {}, t('My class schedule', '내 수업 일정')),
      h('div', { className: 'my-tabs' }, sample, mine), content,
      line('my-note', t('Gemini receives typed questions. Timetable entries stay in your temporary server session.',
        '직접 쓴 질문은 Gemini로 보내요. 입력한 시간표는 서버의 임시 세션에서만 처리해요.')),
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
        field(t('Sample timetable', '예시 시간표'), select('source', {
          pine: t('Media Studies · Section 01', 'Media Studies · 01분반'),
          sea: t('Media Studies · Section 02', 'Media Studies · 02분반'),
        }, 'pine'))));
      entries = null;
    }
    switchMode(!!entries);
    expiry(session, 15 * 60);
    form.addEventListener('input', () => expiry(session, 15 * 60));
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (session.busy || session !== current) return;
      session.busy = true;
      session.source = manual ? 'manual' : form.elements.source.value;
      const query = text.value.trim() ? { text: text.value.trim() } : { action: 'next' };
      const data = manual ? { manual: readManual(form) } : {};
      form.inert = true;
      session.status.textContent = t('Preparing timetable…', '시간표를 준비하고 있어요…');
      try {
        const pending = await request('start', '', { source: session.source });
        if (current !== session) return disconnect(pending.proof);
        channel?.postMessage('changed');
        session.proof = pending.proof;
        const ready = await request('confirm', pending.proof, data);
        if (current !== session) return disconnect(ready.proof);
        session.proof = ready.proof;
        session.entries = data.manual;
        session.busy = false;
        session.ready = true;
        expiry(session, ready.expires_in);
        session.check = setInterval(() => validate(session), 30000);
        showChat(session);
        ask(session, query);
      } catch (error) {
        if (session !== current) return;
        disconnect(session.proof);
        session.busy = false;
        form.inert = false;
        const errors = {
          400: t('Check the course names, days and start times.', '과목명, 요일, 시작 시간을 확인해 주세요.'),
          404: t('Student records are unavailable. Refresh this page or try again later.', '지금은 학사 기록을 확인할 수 없어요. 페이지를 새로고침하거나 잠시 후 다시 시도해 주세요.'),
        };
        session.status.textContent = errors[error.message] || t('Could not start this session. Please retry.', '세션을 시작하지 못했어요. 다시 시도해 주세요.');
      }
    });
    panel.scrollTop = 0;
    (manual ? mine : sample).focus({ preventScroll: true });
  }

  function showChat(session) {
    const log = session.log = h('div', { className: 'my-log', role: 'log' });
    const controls = session.controls = h('div', { className: 'my-controls' });
    const text = session.input = questionInput();
    text.setAttribute('aria-label', t('Ask about this timetable', '이 시간표에 대해 질문하기'));
    const send = h('button', { type: 'submit', disabled: true }, t('Ask', '질문'));
    const form = h('form', { className: 'my-follow', autocomplete: 'off' }, text, send);
    text.addEventListener('input', () => { send.disabled = session.busy || !text.value.trim(); });
    sendOnEnter(text, form);
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (session.busy || !text.value.trim()) return;
      const question = text.value.trim();
      text.value = '';
      send.disabled = true;
      ask(session, { text: question });
    });
    const source = session.source === 'manual' ? t('My entries', '직접 입력') : t('Sample', '예시') +
      (session.source === 'pine' ? ' · 01' : ' · 02');
    panel.querySelector('#my-close').textContent = t('Disconnect', '연결 해제');
    const change = session.entries ? t('Edit timetable', '시간표 수정') : t('Change timetable', '시간표 변경');
    session.frame.replaceChildren(
      h('div', { className: 'my-context' }, h('strong', {}, source), button('my-switch', change, () => open(session.entries))),
      log, controls, form);
    for (const [action, label] of Object.entries(actions())) {
      controls.append(button('my-' + action, label, () => ask(session, { action })));
    }
    const chooseDay = t('Weekday', '요일 선택');
    const day = select('day', { '': chooseDay, ...Object.fromEntries(weekdays.map(d => [d, weekdayName(d)])) }, '');
    day.setAttribute('aria-label', chooseDay);
    day.onchange = () => {
      if (day.value) ask(session, { action: day.value });
      day.value = '';
    };
    controls.append(day);
    panel.scrollTop = 0;
    controls.firstChild.focus({ preventScroll: true });
  }

  async function ask(session, query) {
    if (session !== current) return;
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
      ? t('Gemini is reading your question. Choose a button to skip the wait.', 'Gemini가 질문을 읽고 있어요. 버튼으로 바로 확인할 수 있어요.')
      : t('Checking…', '확인 중…');
    session.input.readOnly = true;
    session.input.form.querySelector('button').disabled = true;
    session.controls.inert = !data.text;
    try {
      const receipt = await request('ask', session.proof, data, session.controller.signal);
      if (current !== session || session.pending !== data) return;
      expiry(session, receipt.expires_in);
      session.status.textContent = '';
      const answer = card(receipt.result, session);
      if (receipt.result.status === 'unavailable' && data.text) {
        answer.append(button('my-retry-local', t('Retry this question', '같은 질문 다시 시도'), () => {
          if (current !== session || session.busy) return;
          answer.previousElementSibling?.remove();
          answer.remove();
          ask(session, { text: data.text });
        }));
      }
      session.log.append(answer);
    } catch (error) {
      if (current !== session || session.pending !== data) return;
      if (error.message === '401') return expired(session);
      session.status.replaceChildren(t('Could not finish. ', '답변을 확인하지 못했어요. '),
        button('my-retry', t('Retry', '다시 시도'), () => ask(session, data)));
    } finally {
      if (session === current && session.pending === data) {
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

  /**
   * Asks the public assistant. The question becomes a chat of its own, and nothing of the private card goes with it.
   * Resolves to null once the card has gone on to something else.
   */
  async function searchPublic(session, question, id, begun) {
    const response = await post('/api/messages', { message_id: id, task: question });
    if (!response.ok) throw new Error();
    const receipt = await response.json();
    if (session !== current) return null;
    begun?.(receipt);
    const events = await fetch('/api/runs/' + receipt.run_id + '/events', { signal: session.controller.signal });
    if (!events.ok) throw new Error();
    for await (const event of ndjson(events.body)) {
      if (session !== current) return null;
      if (event.type === 'done') return { receipt, event };
    }
    throw new Error();
  }

  /** The answer to a public question that came up in the card, drawn where the student asked it. The server worded the question. */
  function publicAnswer(session, question) {
    const box = h('div', { className: 'record-public' });
    box.setAttribute('role', 'status');
    async function look() {
      box.replaceChildren(line('record-busy', t('Looking through the public BUFS pages…', '학교 공개 자료에서 찾아보고 있어요…')));
      try {
        const found = await searchPublic(session, question, crypto.randomUUID());
        if (!found) return;
        const { receipt, event } = found;
        const answer = event.answer && !event.portal_only
          ? AnswerView.render(event.answer, { labels: words().answerView, icon, runId: receipt.run_id, images: event.images })
          : line('my-note', t('I couldn’t confirm this from the public pages.', '공개 자료로는 확인하지 못했어요.'));
        box.replaceChildren(answer, line('my-meta', link('/t/' + receipt.message_id, t('See it in your chats, with sources', '일반 대화에서 출처와 함께 보기'))));
      } catch {
        if (session !== current) return;
        box.replaceChildren(line('my-note', t('The public search didn’t work this time.', '이번에는 공개 자료를 찾아보지 못했어요.')),
          button('', t('Try again', '다시 찾아보기'), look));
      }
    }
    look();
    return box;
  }

  // A separate public question, made solely from the term or a public report label on the server.
  // No private turn ID, source selection, course fields, history or credentials belong here.
  function publicSearch(session, question, attach) {
    const disclosure = h('details', { className: 'my-calendar' },
      h('summary', {}, attach ? t('Check current BUFS guidance', '최신 공개 안내 확인') : t('Check the public calendar', '공개 학사일정 확인')),
      line('my-note', t('This separate public search sends only the question below to Gemini and saves it in chat.', '별도 공개 검색에는 아래 질문만 Gemini에 보내고 일반 대화에 저장해요.')),
      h('blockquote', {}, question));
    const id = crypto.randomUUID();
    const result = h('div', { role: 'status' });
    const search = button('', t('Search with Gemini', 'Gemini로 검색'), async () => {
      if (session !== current || search.disabled) return;
      search.disabled = true;
      result.textContent = attach ? t('Checking official guidance…', '공개 안내를 찾아보고 있어요…') : t('Checking public dates…', '공개 일정을 확인하고 있어요…');
      try {
        const found = await searchPublic(session, question, id, receipt =>
          result.append(' ', link('/t/' + receipt.message_id, t('Open public chat', '일반 대화 보기'))));
        if (!found) return;
        const { receipt, event } = found;
        result.replaceChildren(line('my-note', event.answer || t('No public answer confirmed.', '공개 자료로 확인하지 못했어요.')),
          link('/t/' + receipt.message_id, t('View public answer and sources', '일반 대화와 출처 보기')));
        if (attach && event.success) result.append(button('record-attach',
          t('Use this public guidance', '이 안내를 참고하기'), () => attach(receipt.message_id)));
      } catch {
        if (session !== current) return;
        result.textContent = t('Public search unavailable.', '공개 검색을 사용할 수 없어요.');
        search.disabled = false;
      }
    });
    disclosure.append(search, result);
    return disclosure;
  }

  function card(result, session) {
    const source = session.source;
    if (!result.action) {
      const message = {
        guide: t('Sign in to the student portal, then choose Classes → Personal Timetable.', '학생포털 로그인 후 수업 → 개인시간표 조회를 선택하세요.'),
        exam: t('Exam rooms can differ from classrooms. Check Classes → Exam Room in the portal.', '시험 장소는 수업 장소와 달라질 수 있어요. 학생포털의 수업 → 시험강의실 조회에서 확인하세요.'),
        clarify: t('Which day do you mean? Choose a day or ask for the full timetable.', '어느 요일을 확인할까요? 요일을 알려 주시거나 주간 시간표를 눌러 주세요.'),
        unsupported: t('I can check this timetable. Close it to ask about campus life.', '여기서는 이 시간표만 조회할 수 있어요. 학교 정보는 일반 대화에서 물어보세요.'),
        unavailable: t('Gemini is unavailable. Use the timetable buttons below.', 'Gemini를 사용할 수 없어요. 아래 시간표 버튼을 이용하세요.'),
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
      const day = (result.date ? result.date + ' · ' : '') + days()[item.weekday] + t('', '요일');
      const where = item.online ? t('Online', '온라인') : item.room || t('Room unconfirmed', '강의실 미확인');
      const section = item.section ? t(' · Section ', ' · ') + item.section + t('', '분반') : '';
      view.append(h('div', { className: 'my-class' },
        h('div', {}, h('time', {}, item.start), line('my-day', day)),
        h('div', {}, h('strong', {}, where), line('my-room', item.title + section))));
    }
    if (result.date && !result.classes.length) view.append(line('my-note', result.date));
    if (result.classes.some(row => !row.room && !row.online)) {
      view.append(line('my-note', t('Verify the room in Classes → Personal Timetable.', '수업 → 개인시간표 조회에서 강의실을 확인하세요.')));
    }
    if (result.unscheduled) view.append(line('my-note',
      result.unscheduled + t(' course(s) without a start time', '개 과목 시간 미정')));
    const meta = h('footer', { className: 'my-meta' },
      line('', result.year + ' ' + terms()[result.season] + ' · ' +
        (source === 'manual' ? t('My entries', '직접 입력') : t('Sample clock', '예시 기준')) +
        ' · ' + result.checked_at.slice(0, 16).replace('T', ' ') + ' KST'));
    if (result.calendar) meta.append(line('', link(result.calendar.url, t('BUFS calendar', '학사일정')),
      t(' checked ', ' 확인일 ') + result.calendar.checked));
    view.append(meta);
    if (result.public_questions) view.append(publicSearch(session, t(result.public_questions.en, result.public_questions.ko)));
    return view;
  }

  window.Portal = {
    active: () => activeTurn !== null,
    composer: () => current?.composer,
    mount(slot, turn, label) {
      function begin() {
        activeTurn = turn;
        offer = turn.result.raw.offer;
        slot.append(panel);
        open(null, turn.task);
      }
      const retry = button('', label, begin);
      retry.className = 'portal-reopen';
      slot.append(retry);
      // Repainting (language / developer mode) keeps the same grant and browser.
      if (activeTurn === turn) slot.append(panel);
      // An answer from the web stays in view. The student opens the portal from there.
      else if (turn.fresh && !afterSearch(turn) && !forForm(turn)) begin();
    },
  };
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && activeTurn && !current?.unsaved && !current?.theirs && !event.defaultPrevented && !document.querySelector(':popover-open')) close();
  });
  document.addEventListener('visibilitychange', () => validate(current));
  channel?.addEventListener('message', event => {
    // A different tab replaced this browser's connection, including if this tab is hidden or busy.
    if (event.data === 'changed' && current?.ready) expired(current);
    else if (event.data === 'form?' && current?.unsaved) channel.postMessage('form-open');
  });
  // Leaving the page ends the connection. The browser asks first when that would throw a form away.
  window.addEventListener('beforeunload', event => { if (current?.unsaved) event.preventDefault(); });
  window.addEventListener('pagehide', () => { if (activeTurn) close(); });
})();
