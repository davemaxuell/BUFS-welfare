'use strict';

/**
 * The window around every private card, and the session behind it. The card itself draws what is inside: student-records.js,
 * eclass.js, my-library.js or timetable.js. Only one turn owns the window, and nothing of it enters the saved turn.
 */
(() => {
  const panel = document.getElementById('portal-session');
  let activeTurn = null;
  let used = false;
  const h = (tag, props, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter(child => child != null));
    return node;
  };
  const t = (en, ko) => document.documentElement.lang === 'ko' ? ko : en;
  const line = (className, ...children) => h('p', { className }, ...children);
  const button = (id, text, onclick, className = '') => h('button', { id, type: 'button', className, onclick }, text);
  const link = (href, text) => h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, ...outward(text));
  /** What went wrong, or what may be missing, in a box that says so. */
  const warning = (...children) => line('record-warning callout tone-warning', ...children);
  /** Says that what stands below belongs to a made-up student. */
  const sample = text => line('record-sample badge tone-informative', text);
  const field = (label, element) => h('label', {}, h('span', {}, label), element);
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

  // Keep React off public pages. Reopening a card reuses loaded files and retries only failed ones.
  const loaded = new Map();
  function permissionFiles() {
    const assets = document.getElementById('permission-assets').content;
    return Promise.all([...assets.children].map(source => {
      if (!loaded.has(source)) {
        const file = document.importNode(source, true);
        loaded.set(source, new Promise((resolve, reject) => {
          function failed() {
            file.remove();
            loaded.delete(source);
            reject(new Error('Permission card unavailable'));
          }
          file.onerror = failed;
          file.onload = () => {
            if (file.tagName === 'SCRIPT' && !customElements.get('bufs-permission')) return failed();
            resolve();
          };
          document.head.append(file);
        }));
      }
      return loaded.get(source);
    }));
  }

  /** Puts the limit that the server named on the error, for `limitNote`. A block also closes the chat box, which waits behind the card. */
  function limited(error, { limit, until }) {
    if (until) state.blockedUntil = until;
    return Object.assign(error, { limit, until });
  }

  async function request(op, proof, data = {}, signal) {
    const res = await fetch('/api/portal', {
      method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
      keepalive: op === 'disconnect', signal,
      headers: { 'Content-Type': 'application/json', 'X-Bufs-Session': proof },
      body: JSON.stringify({ op, ...data }),
    });
    if (!res.ok) {
      const error = new Error(String(res.status));
      const answer = await res.json().catch(() => null) ?? {};
      if (['unconfirmed', 'signed_out', 'browser_error', 'restricted'].includes(answer.error)) error.reason = answer.error;
      throw limited(error, answer);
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
    }, 'solid');
    const ask = h('div', { id: 'my-leave', className: 'record-leaving callout tone-warning' },
      line('my-note', current.theirs
        ? t('Your page is still open. If you disconnect now, whatever you haven’t sent or saved on it is lost.', '아직 열어 둔 화면이 있어요. 지금 연결을 끊으면 저장하거나 신청하지 않은 내용은 사라져요.')
        : t('This form is not finished. If you disconnect now, what was filled in is lost.', '작성 중인 양식이 있어요. 지금 연결을 끊으면 채운 내용이 사라져요.')),
      h('div', { className: 'record-actions' }, stay, button('my-leave-now', t('Disconnect', '연결 해제'), close, 'danger')));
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
      unconfirmed: OwnChrome.offered ? [t('The connection to the portal window ended', '학생포털 창과 연결이 끊겼어요'),
        t('The window may have been closed, or “Cancel” pressed in the bar at the top of Chrome. Please connect again.',
          '창이 닫혔거나, Chrome 위쪽 줄에서 ‘취소’를 눌렀을 수 있어요. 다시 연결해 주세요.')]
        : [t('Couldn’t verify the connection', '연결 상태를 확인하지 못했어요'),
          t('The lookup stopped because I couldn’t verify the original session. Reconnect to try again.',
            '기존 로그인 상태를 확인할 수 없어 조회를 중단했어요. 다시 연결해 주세요.')],
      signed_out: [t('Sign in again', site() + '에 다시 로그인해 주세요'),
        t('Your sign-in ended during the lookup.', '조회 중에 ' + site() + ' 로그인이 종료됐어요.')],
      restricted: [t('Portal navigation stopped', '학생포털 탐색을 중단했어요'),
        t('I couldn’t verify the next step for this read-only lookup.', '조회 전용으로 접근할 수 있는 경로인지 확인하지 못했어요.')],
      browser_error: [t('Browser connection interrupted', '브라우저 연결에 문제가 발생했어요'),
        OwnChrome.offered ? t('Please connect again.', '다시 연결해 주세요.')
          : t('Reconnect to restart the private browser.', '다시 연결하면 비공개 브라우저를 다시 시작해요.')],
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
      h('div', { className: 'record-actions' },
        button('my-restart', question ? t('Go on', '이어서 하기') : t('Start again', '다시 시작'),
          () => open(null, session.records ? question : undefined, [...earlier, ...said], draft), 'primary'),
        button('my-close', t('Close', '닫기'), close)),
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
    used = true;
    panel.hidden = false;
    const session = current = { proof: '', busy: false, ready: false, controller: new AbortController() };
    const header = h('div', { className: 'my-head' },
      h('h2', { id: 'my-title' }, site()), h('span', {}, t('Private', '비공개')),
      button('my-close', t('Close', '닫기'), leave, 'small ghost'));
    session.frame = h('section', { className: 'my-frame' });
    session.status = line('my-message');
    session.status.setAttribute('role', 'status');
    panel.append(header, session.frame, session.status);
    const ui = {
      panel, session, h, line, button, link, field, warning, sample, t, request, disconnect, channel,
      isCurrent: () => current === session, expired, expiry, validate, composerChanged, publicSearch, publicAnswer,
    };
    if (recordsQuestion !== undefined) {
      session.records = true;
      // Until the card is there, nobody knows whether the message field is private.
      session.opening = true;
      composerChanged();
      const start = () => {
        session.opening = false;
        (otherCard()?.open ?? window.openStudentRecords)({
          ...ui,
          restart: () => open(null, ''),
          timetable: () => open({}),
          openCard: (name, question) => { offer = name; open(null, question); },
          initialQuestion: activeTurn && Skills.question(activeTurn.task),
          messageId: activeTurn?.messageId,
          said,
          draft,
          searched: afterSearch(activeTurn),
          helping: forForm(activeTurn),
        }, recordsQuestion);
      };
      const loading = setTimeout(() => {
        session.status.textContent = t('Loading permission details…', '접근 권한 안내를 불러오고 있어요…');
      }, 350);
      // Another tab can open a form while these files download. Check just before taking over.
      const checkForm = () => current === session && formElsewhere();
      permissionFiles().finally(() => {
        clearTimeout(loading);
        session.status.textContent = '';
      }).then(checkForm).then(found => {
        if (current !== session) return;
        if (!found) return start();
        const go = button('my-take-over', t('Go on here', '여기서 계속하기'), () => { session.frame.replaceChildren(); start(); }, 'primary');
        session.frame.append(h('div', { className: 'my-records' },
          line('my-note', t('You have an unfinished form open in another tab. If you go on here, that form closes.',
            '다른 탭에 작성 중인 양식이 있어요. 여기서 계속하면 그 양식은 닫혀요.')), h('div', { className: 'record-actions' }, go)));
        go.focus();
      }, () => {
        if (current !== session) return;
        const retry = button('my-retry', t('Try again', '다시 시도'), () => open(entries, recordsQuestion, said, draft), 'small');
        session.status.replaceChildren(t('Couldn’t load the permission card. ', '접근 권한 안내를 불러오지 못했어요. '), retry);
        retry.focus();
      });
      return;
    }
    composerChanged();
    window.openTimetable({ ...ui, restart: open }, entries);
  }

  /**
   * Asks the public assistant. The question becomes a chat of its own, and nothing of the private card goes with it.
   * Resolves to null once the card has gone on to something else.
   */
  async function searchPublic(session, question, id, begun) {
    const response = await post('/api/messages', { message_id: id, task: question, from_card: true });
    if (!response.ok) throw limited(new Error(), await response.json().catch(() => null) ?? {});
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
      } catch (error) {
        if (session !== current) return;
        if (error.limit) return void box.replaceChildren(line('my-note', limitNote(error)));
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
      line('my-note', t('This separate public search sends only the question below and saves it in your chats.', '별도 공개 검색에는 아래 질문만 보내고 일반 대화에 저장해요.')),
      h('blockquote', {}, question));
    const id = crypto.randomUUID();
    const result = h('div', { role: 'status' });
    const search = button('', t('Search public info', '공개 자료 검색'), async () => {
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
      } catch (error) {
        if (session !== current) return;
        result.textContent = limitNote(error) ?? t('Public search unavailable.', '공개 검색을 사용할 수 없어요.');
        search.disabled = false;
      }
    });
    disclosure.append(search, result);
    return disclosure;
  }

  window.Portal = {
    active: () => activeTurn !== null,
    /** A card has been open since the page was loaded, so the page may still hold something of it. */
    used: () => used,
    composer: () => current?.composer,
    /** The card is still loading, or waits for the student to take over from another tab. */
    opening: () => !!current?.opening,
    mount(slot, turn, label) {
      function begin() {
        activeTurn = turn;
        offer = turn.result.raw.offer;
        slot.append(panel);
        open(null, Skills.question(turn.task));
      }
      slot.append(button('', label, begin, 'portal-reopen solid'));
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
