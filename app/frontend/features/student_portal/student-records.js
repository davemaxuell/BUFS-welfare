'use strict';

// One instance per private turn. No saved draft, cookies with records, or public transcript.
window.openStudentRecords = function (ui, initial) {
  const { panel, session, h, t, line, button, field, link, warning, sample, isCurrent } = ui;
  const { frame, status, controller } = session;
  const closeButton = panel.querySelector('#my-close');
  const { places, laidOut, openPlaces, answered, overview, named } = window.recordParts(ui);
  const title = text => h('h3', { tabIndex: -1 }, text);
  const note = text => line('my-note', text);
  const action = (id, label, className) => button('record-' + id, label, () => send(id), className);
  const actions = (...items) => h('div', { className: 'record-actions' }, ...items);
  const origins = {
    sample: t('Fictional example', '가상 예시'), portal: t('Demo portal', '체험용 포털'), shared: t('Your excerpt', '직접 입력'),
    searched: t('What I looked through', '살펴본 범위'),
  };
  // The server takes no more than this of what was said before: so many entries of up to 2,000 letters, and so many bytes in all.
  const MAX_SAID = 14, MAX_BYTES = 60000;
  // How many seconds before its end the student hears that the connection has one.
  const SOON = 300;
  let step, publicId, live = false;
  // What the server showed last.
  let shown = null;
  function privateView() {
    const view = h('iframe', {
      id: 'record-display', src: '/portal/sign-in', referrerPolicy: 'no-referrer',
      title: t('Official BUFS sign-in in a private browser', '비공개 브라우저에서 부산외대 로그인'),
    });
    return h('div', { className: 'record-display' },
      line('record-host', 'login.bufs.ac.kr', h('span', {}, t('Private browser', '비공개 브라우저'))), view);
  }
  /** Brings the portal in the student's own Chrome to the front, while there is a line to it. */
  let toFront = () => {};
  /** It takes the keys along. What the student is still writing here would go on in the form, so it waits until they ask for it. */
  const front = wanted => { if (wanted || !composer.draft.trim()) toFront(); };
  // The window on the page that the student has to themselves, or null.
  let pageView = null;
  function openWindow(options) {
    const page = {
      title: named(shown.report).name,
      // Their own files travel on a line of their own, for as long as they have the page.
      files: () => window.openPortalFiles(ui, () => ({ proof: session.proof, step })),
      done: { label: doneLabel(), run: () => send('done') },
      back: {
        label: t('Back to the chat', '대화로 돌아가기'),
        run: () => {
          const input = document.getElementById('ask-text');
          // Chrome gives the focus back to the message field while the window still blocks it, and then no key writes anything there.
          input.blur();
          input.focus({ preventScroll: true });
        },
      },
      ...options,
    };
    pageView = OwnChrome.offered ? window.ownFormWindow({ h, t }, page, front) : window.formWindow({ h, t }, page);
    frame.append(...[pageView.card, pageView.root].filter(Boolean));
    pageView.show();
  }
  // Nobody sees what the student presses on the page, so these words have to be true before and after they sent the form.
  const openForm = data => openWindow({
    told: data.filled.length ? t('I only filled in the form and sent nothing. Press 신청 or 저장 on the page yourself.', '저는 양식만 채웠고 제출하지 않았어요. 신청이나 저장 버튼은 화면에서 직접 눌러 주세요.')
      : t('I haven’t filled in or sent anything. Here you press the buttons yourself.', '저는 아무것도 입력하거나 제출하지 않았어요. 버튼은 화면에서 직접 눌러 주세요.'),
    ask: data.ask, filled: data.filled.length ? places(data.filled) : null, count: data.filled.length,
    row: { open: t('Open the form', '양식 창 열기'), words: t(`I never send it for you. Once you have pressed 신청 or 저장, press “${doneLabel()}”.`,
      `제가 대신 제출하지는 않아요. 신청이나 저장을 누르셨다면 ‘${doneLabel()}’를 눌러 주세요.`), done: true },
  });
  const openPage = () => openWindow({
    told: t('From here on the assistant doesn’t look at this page.', '지금부터 이 화면은 AI가 보지 않아요.'),
    ask: t('Use it as you would in the student portal. If you press save or apply here, it really happens.',
      '학생포털에서처럼 직접 쓰시면 돼요. 여기서 저장이나 신청을 누르면 실제로 처리돼요.'),
    row: { open: t('Open the page', '화면 열기'), words: t('It is open for you alone. The assistant doesn’t look at it.', '혼자 보실 수 있게 열어 두었어요. AI는 보지 않아요.'), done: true },
  });
  // Only the current frame may receive the in-memory capability. No token in its URL.
  window.addEventListener('message', event => {
    if (!live || !isCurrent() || event.origin !== location.origin || event.data !== 'bufs-display-ready') return;
    const view = frame.querySelector('#record-display');
    if (!view || view.contentWindow !== event.source) return;
    const form = frame.dataset.stage !== 'waiting';
    event.source.postMessage({ type: 'attach', step, form, proof: session.proof, language: document.documentElement.lang }, location.origin);
  }, { signal: controller.signal });
  const history = h('div', { className: 'portal-history' });
  // What has already been said about the current question, while the assistant asks which one is meant.
  const thread = h('div', { className: 'record-thread' });
  frame.before(history, thread);
  let lastReply, asking;
  const bubble = text => line('my-question', text);
  // What the student said here. It stays in this tab, so that a lost connection does not make them say it again.
  const talk = session.talk = { question: '', earlier: [...ui.said], said: [] };
  /** The latest of what was said before, as much as one request takes. A long answer goes in several pieces. */
  function before() {
    let room = MAX_BYTES;
    return talk.earlier.flatMap(text => text.match(/[^]{1,2000}/gu) ?? []).map(piece => piece.trim()).filter(Boolean)
      .slice(-MAX_SAID).reverse().filter(piece => (room -= new Blob([JSON.stringify(piece)]).size + 1) > 0).reverse();
  }
  const asked = text => ({
    text,
    about: ui.messageId,
    ...(talk.earlier.length ? { said: before() } : {}),
    ...(ui.searched && text === ui.initialQuestion ? { searched: true } : {}),
    ...(ui.helping && text === ui.initialQuestion ? { helping: true } : {}),
  });
  /** Adds to the talk about the current question. The question itself comes first. */
  function intoThread(...nodes) {
    const first = !thread.childElementCount && frame.querySelector(':scope > .my-question');
    thread.append(...(first ? [first] : []), ...nodes);
  }
  /** The talk about the question before moves up, out of the way of a new one. */
  function toHistory(question, ...answer) {
    const first = !thread.childElementCount && question !== ui.initialQuestion ? bubble(question) : null;
    history.append(h('div', {}, first, ...thread.children, ...answer));
    lastReply = null;
  }
  const tooLong = () => t('Use a short question or short report lines. Remove IDs, contacts and links.', '짧은 질문이나 기록만 입력하세요. 학번, 연락처, 링크는 빼 주세요.');
  const noneLabel = () => t('None of these', '이 중에 없어요');
  const doneLabel = () => shown?.stage === 'page' ? t('I’m done here', '다 봤어요')
    : shown?.filled?.length ? t('Check the result', '결과 확인하기') : t('I’m done', '다 했어요');
  const replying = name => ['pick', 'reply', 'answer', 'done', 'stop'].includes(name);
  const stopLabel = () => t('Stop here', '그만하기');
  // The dock stays outside the changing report and the sign-in iframe. Only this
  // session owns the draft. Never queue it for a later step or a saved chat.
  let canAsk = false;
  const composer = session.composer = {
    draft: ui.draft || '',
    get ready() { return canAsk && !session.busy && isCurrent(); },
    // An answer for a form can be a whole paragraph.
    get limit() { return asking ? 2000 : 500; },
    get question() { return asking?.filling ? t('Tell me what to fill in or change…', '채울 내용이나 고칠 점을 알려 주세요…') : undefined; },
    submit() {
      const text = composer.draft.trim();
      if (!text || !composer.ready) return;
      if (text.length > composer.limit) return void (status.textContent = tooLong());
      composer.draft = '';
      if (asking || shown?.stage === 'page') send('reply', { text });
      else send('plan', asked(text));
    },
  };
  const typing = () => document.activeElement?.id === 'ask-text';
  frame.classList.add('my-records');
  ui.expiry(session, 900);
  // The end of the connection is told in the window of the page. Without one it is told here, when something is being written.
  const soon = line('my-note');
  soon.setAttribute('role', 'status');
  soon.hidden = true;
  frame.after(soon);
  const remaining = session.remaining = (seconds, last) => {
    const minutes = seconds <= SOON ? Math.max(1, Math.round(seconds / 60)) : 0;
    pageView?.ending(minutes, last);
    const words = minutes && !pageView && shown?.connected && (asking || composer.draft.trim())
      ? t(`This connection ends in about ${minutes} min. Please send what you are writing before that.`,
        `이 연결은 약 ${minutes}분 뒤에 끝나요. 쓰고 계신 내용은 그 전에 보내 주세요.`) : '';
    if (soon.textContent === words) return;
    soon.textContent = words;
    soon.hidden = !words;
  };

  // The line that brings a document of the portal into this browser, or null.
  let paper = null;
  controller.signal.addEventListener('abort', () => {
    panel.classList.remove('portal-finding');
    pageView?.drop();
    paper?.leave();
    // They never sent this, so it only goes back into the message field.
    talk.draft = [frame.querySelector('.record-places')?.written(), composer.draft.trim()].filter(Boolean).join('\n');
  }, { once: true });

  const checking = t('Checking sign-in…', '로그인 상태를 확인하고 있어요…');
  const awaitingSignIn = () => live
    ? t('BUFS hasn’t confirmed sign-in yet. Check the BUFS window for a message or verification step.',
      '아직 로그인이 확인되지 않았어요. 학교 로그인 화면에 안내 메시지나 추가 인증 요청이 있는지 확인해 주세요.')
    : t('The demo portal hasn’t confirmed sign-in yet. Try again.',
      '아직 로그인이 확인되지 않았어요. 인증을 마친 뒤 다시 눌러 주세요.');
  async function checkLogin(event) {
    const control = event.currentTarget;
    const busy = panel.querySelector('.record-busy');
    if (!isCurrent() || !busy || control.disabled || !session.proof) return;
    control.disabled = true;
    busy.textContent = checking;
    try {
      // Wake the pending lookup. Only the portal can confirm a session.
      await ui.request('check_login', session.proof, { step }, controller.signal);
    } catch (error) {
      if (!isCurrent() || !control.isConnected || !busy.classList.contains('record-busy')) return;
      if (error.message === '401') return ui.expired(session, error);
      if (error.message === '409') return; // Automatic continuation already won.
      control.disabled = false;
      busy.textContent = t('Couldn’t check sign-in. Try again.', '로그인 상태를 확인하지 못했어요. 다시 시도해 주세요.');
    }
  }

  const PHASES = {
    revalidating: () => t('Rechecking the connection…', '학생포털 연결 상태를 다시 확인하고 있어요…'),
    retrying: () => t('Trying the report again…', '기록 조회를 다시 시도하고 있어요…'),
    reading: () => t('Checking your academic record', '학사 기록 확인 중'),
    exploring: () => t('Looking for the report in the portal menus', '학생포털 메뉴에서 해당 기록을 찾는 중'),
    recovering: () => t('Checking another route to the answer', '다른 경로로 필요한 정보를 찾는 중'),
    filtering: () => t('Checking the academic period', '조회할 학년도와 학기를 확인하는 중'),
    selecting: () => t('Finding the relevant table in your report', '질문에 필요한 표를 찾는 중'),
    filling: () => t('Filling in the form with your answers', '답해 주신 내용을 양식에 채우는 중'),
    reviewing: () => t('Reviewing the report', '조회 결과를 검토 중이에요'),
    opening: () => t('Opening the page…', '화면을 여는 중'),
    looking: (at, all) => t(`Looking at the application pages · ${at} of ${all}`, `신청 화면을 살펴보는 중 · ${all}곳 중 ${at}번째`),
  };
  /** A phase in words. Some name how far they are, such as "looking 7/26". */
  function inWords(progress) {
    const [name, count = ''] = (progress || '').split(' ');
    return Object.hasOwn(PHASES, name) ? PHASES[name](...count.split('/')) : '';
  }

  function watchProgress(busy) {
    let stopped = false, timer, previous;
    const poll = async () => {
      try {
        const { progress } = await ui.request('progress', session.proof, {}, controller.signal);
        if (stopped || !isCurrent()) return;
        const control = frame.querySelector('#record-continue');
        if (control && ['checking_login', 'login_pending'].includes(progress)) {
          const pending = progress === 'login_pending';
          const message = pending ? awaitingSignIn() : checking;
          control.disabled = !pending;
          if (busy.textContent !== message) busy.textContent = message;
        }
        const words = inWords(progress);
        const current = busy.querySelector('.record-current');
        if (words && current && progress !== 'reviewing') {
          if (current.textContent !== words) current.textContent = words;
        } else if (words && progress !== previous) {
          previous = progress;
          const reviewing = progress === 'reviewing';
          const phase = (done, text) => h('span', { className: done ? 'record-done' : 'record-current' }, done ? icon('check') : null, text);
          // The assistant has the page now, so its picture goes away. Closing the card would throw its work on a form away.
          pageView?.drop();
          session.unsaved ||= !!shown?.filling;
          control?.remove();
          frame.querySelector('.record-display')?.remove();
          if (busy.closest('.record-signin')) status.append(busy);
          frame.classList.add('record-checking');
          closeButton.textContent = t('Disconnect', '연결 해제');
          busy.className = 'record-progress';
          busy.replaceChildren(
            ...(live || progress === 'revalidating' ? [] : [phase(true, t('Signed in to the demo portal', '체험용 포털 로그인 완료'))]),
            ...(!live && reviewing ? [phase(true, t('Academic record checked', '학사 기록 확인 완료'))] : []),
            phase(false, words));
          if (!typing()) busy.scrollIntoView({ block: 'nearest' });
        }
      } catch { /* The original job handles disconnect, expiry and retry. */ }
      if (!stopped && isCurrent()) timer = setTimeout(poll, 800);
    };
    timer = setTimeout(poll, 500);
    return () => { stopped = true; clearTimeout(timer); frame.classList.remove('record-checking'); };
  }

  /** A message about something else. What is open here stays as it is, and the form with it. */
  function meanwhile(result, said) {
    if (result.aside) {
      intoThread(bubble(said), ui.publicAnswer(session, result.aside));
      return thread.lastElementChild;
    }
    const form = result.stage === 'submit';
    const box = h('div', { className: 'record-leaving callout tone-warning' }, bubble(said),
      note(form ? t('To look into that, I have to close the form. What you typed on the page yourself would be lost. What you told me here is kept.',
        '이 질문에 답하려면 양식 화면을 닫아야 해요. 화면에 직접 입력하신 내용은 사라지고, 여기서 말씀해 주신 내용은 남아 있어요.')
        : t('To look into that, I have to close the page. What you typed on it and didn’t save would be lost.',
          '이 질문에 답하려면 열어 둔 화면을 닫아야 해요. 화면에 입력하고 저장하지 않은 내용은 사라져요.')),
      actions(button('record-stay', form ? t('Back to the form', '양식으로 돌아가기') : t('Back to the page', '화면으로 돌아가기'), () => { box.remove(); pageView?.show(true); }, 'solid'),
        button('record-leave', form ? t('Close the form and go on', '양식을 닫고 계속하기') : t('Close it and go on', '닫고 계속하기'), () => send('leave', { text: result.leaving }), 'danger')));
    const end = frame.querySelector('#record-reset');
    if (end) end.before(box);
    else frame.append(box);
    return box;
  }

  /** Remembers what the student said, and moves the talk about the question before out of the way when a new one began. */
  function follow(name, data, result, answering, said) {
    const moved = !shown || result.topic !== shown.topic;
    const waiting = moved ? asking : answering;
    if (waiting) intoThread(h('div', { className: 'answer-body' }, line('', waiting.ask)));
    if (!moved) {
      if (answering) thread.append(bubble(said));
      if (['pick', 'reply', 'answer'].includes(name)) talk.said.push(said);
      return;
    }
    if (name === 'fresh') {
      history.replaceChildren();
      thread.replaceChildren();
      lastReply = null;
      Object.assign(talk, { question: '', earlier: [], said: [] });
      return;
    }
    if (lastReply) toHistory(talk.question, ...lastReply);
    else if (thread.childElementCount) toHistory(talk.question);
    const question = data.text || result.question || '';
    if (talk.question && talk.question !== question) talk.earlier.push(talk.question);
    talk.question = question;
    talk.said = [];
    if (result.stage === 'consent') publicId = null;
  }

  // The step whose reply got lost. The server may have taken it all the same.
  let lost = null;
  async function send(name, data = {}, messageId = lost?.what === name + JSON.stringify(data) ? lost.payload.message_id : crypto.randomUUID()) {
    if (session.busy || !isCurrent()) return;
    session.busy = true;
    remaining(Infinity);
    ui.composerChanged();
    frame.inert = name !== 'resume';
    const finding = name === 'plan' && !frame.childElementCount;
    if (finding) panel.classList.add('portal-finding');
    status.replaceChildren();
    frame.querySelector('.record-leaving')?.remove();
    const planning = t('Finding the right report…', '알맞은 기록을 찾고 있어요…');
    const opening = t('Opening the form…', '양식을 열고 있어요…');
    const busy = line('record-busy', ({
      plan: planning,
      leave: planning,
      connect: live ? t('Opening BUFS sign-in…', '부산외대 로그인 화면을 열고 있어요…') : t('Opening the demonstration…', '체험용 포털을 열고 있어요…'),
      research: t('Preparing the report lookup…', '기록 조회를 준비하고 있어요…'),
      resume: live ? t('I’ll continue once BUFS confirms sign-in.', '로그인이 확인되면 자동으로 계속해요.')
        : t('Waiting for the demo portal to confirm sign-in…', '체험용 포털에서 로그인 상태를 확인하고 있어요…'),
      approve: t('Checking the selected rows…', '선택한 항목을 확인하고 있어요…'),
      pick: shown?.stage === 'overview' ? opening : t('Looking into that one…', '선택한 항목을 확인하고 있어요…'),
      reply: asking?.stage === 'submit' || asking?.filling ? t('Working on the form…', '양식을 살펴보고 있어요…')
        : asking ? t('Looking into that one…', '선택한 항목을 확인하고 있어요…') : planning,
      answer: t('Filling in your answers…', '답해 주신 내용을 양식에 채우고 있어요…'),
      done: asking ? t('Checking what the portal says now…', '포털에 어떻게 나오는지 확인하고 있어요…') : t('Closing the page…', '화면을 닫고 있어요…'),
      continue: opening,
      stop: t('Closing the form…', '양식을 닫고 있어요…'),
      fresh: t('Starting over…', '처음부터 준비하고 있어요…'),
      retry: t('Looking once more…', '다시 찾아보고 있어요…'),
      show: shown?.connected ? t('Opening the page…', '화면을 열고 있어요…') : t('Opening BUFS sign-in…', '부산외대 로그인 화면을 열고 있어요…'),
    })[name] || t('Checking…', '확인하고 있어요…'));
    busy.setAttribute('role', 'status');
    const controls = name === 'resume' && frame.querySelector('.record-pane .record-signin');
    const answering = replying(name) ? asking : null;
    const said = answering ? {
      pick: () => answering.choices[data.selected[0]], done: doneLabel, stop: stopLabel, answer: () => answered(answering.fields, data.answers),
    }[name]?.() ?? data.text : data.text;
    // These end the student's turn on the page. A message can be about something else, and a form can turn out not to be sent yet,
    // so the page stays until that is known.
    if (name !== 'reply' && !(name === 'done' && asking)) pageView?.drop();
    const pending = answering && bubble(said);
    if (controls) controls.prepend(busy);
    else if (name === 'resume') status.append(busy);
    else if (answering) {
      frame.classList.add('record-answering');
      frame.querySelector('#record-reset').before(pending, busy);
    } else frame.prepend(busy);
    const stopProgress = ['resume', 'connect', 'research', 'pick', 'reply', 'answer', 'done', 'continue', 'retry'].includes(name) ? watchProgress(busy) : null;
    panel.scrollTop = 0;
    let added, left = Infinity;
    try {
      const missing = OwnChrome.offered && !shown?.connected && ['connect', 'research', 'show'].includes(name) && await OwnChrome.missing(t, true);
      if (missing) {
        if (isCurrent()) status.textContent = missing;
        added = status;
        return;
      }
      if (!session.proof) {
        const start = await ui.request('start_records', '', { language: t('en', 'ko') });
        if (!isCurrent()) return ui.disconnect(start.proof);
        ui.channel?.postMessage('changed');
        session.proof = start.proof;
        step = start.step;
        session.ready = true;
        session.check = setInterval(() => ui.validate(session), 30000);
      }
      if (lost && lost.payload.message_id !== messageId) {
        // Its result tells where things stand now. Without that, the next step would count as an old one.
        step = (await ui.request('records', session.proof, lost.payload, controller.signal)).result.step;
        lost = null;
      }
      const payload = { action: name, step, message_id: messageId, ...data };
      const requestStep = () => ui.request('records', session.proof, payload, controller.signal);
      let receipt;
      try {
        receipt = await requestStep();
      } catch (error) {
        // A lost reply can be retrieved exactly once by its original ID. Never
        // replay a step with a new ID or retry a rejected permission.
        if (!(error instanceof TypeError) || !isCurrent()) throw error;
        busy.textContent = t('Reconnecting…', '연결을 다시 시도하고 있어요…');
        await new Promise(resolve => setTimeout(resolve, 600));
        if (!isCurrent()) return;
        receipt = await requestStep();
      }
      if (!isCurrent()) return;
      if (finding) panel.classList.remove('portal-finding');
      const { result } = receipt;
      step = result.step;
      lost = null;
      left = receipt.expires_in;
      ui.expiry(session, left);
      if (composer.draft === data.text) composer.draft = '';
      if (result.unheard) {
        // Nobody understood the message, so nothing was done with it, and it goes back to where it was written.
        if (data.text !== noneLabel() && !composer.draft) composer.draft = data.text;
        status.textContent = t('Gemini didn’t answer, so nothing has changed. Please send it again.', 'Gemini가 답하지 않아서 바뀐 건 없어요. 다시 보내 주세요.');
        added = status;
        return;
      }
      if (result.aside || result.leaving) return void (added = meanwhile(result, said));
      if (result.unsent && pageView) {
        added = pageView.card;
        // The window opens once the card takes the focus again, right after this.
        queueMicrotask(() => pageView?.remind(t(`Nothing has been sent yet. Press 신청 or 저장 on the page yourself, or “${doneLabel()}” once more to go on without it.`,
          `아직 제출된 게 없어요. 신청이나 저장 버튼을 화면에서 직접 눌러 주세요. 그대로 넘어가려면 ‘${doneLabel()}’를 한 번 더 눌러 주세요.`)));
        return;
      }
      if (name === 'guide' && result.researched) publicId = data.public_message_id;
      follow(name, data, result, answering, said);
      render(result);
      if (result.stage === 'waiting') queueMicrotask(() => send('resume'));
    } catch (error) {
      if (!isCurrent()) return;
      if (['401', '409', '503'].includes(error.message)) return ui.expired(session, error);
      const typed = ['plan', 'leave'].includes(name) || (name === 'reply' && data.text !== noneLabel());
      if (typed && !composer.draft) composer.draft = data.text;
      if (error.limit) {
        status.textContent = limitNote(error);
      } else if (error.message === '404') {
        status.textContent = t('Student records are unavailable. Refresh this page or try again later.', '지금은 학사 기록을 확인할 수 없어요. 페이지를 새로고침하거나 잠시 후 다시 시도해 주세요.');
      } else if (error.message === '400' || error.message === '413') {
        status.textContent = tooLong();
      } else {
        if (session.proof) lost ??= { what: name + JSON.stringify(data), payload: { action: name, step, message_id: messageId, ...data } };
        status.append(t('No response yet. ', '응답을 받지 못했어요. '),
          button('record-retry', t('Try again', '다시 시도'), () => send(name, data, messageId), 'small'));
      }
      if (!typing()) status.scrollIntoView({ block: 'nearest' });
    } finally {
      if (finding && isCurrent()) panel.classList.remove('portal-finding');
      stopProgress?.();
      busy.remove();
      pending?.remove();
      frame.classList.remove('record-answering');
      session.busy = false;
      frame.inert = false;
      if (isCurrent()) {
        ui.composerChanged();
        // A step that has just been taken moves the end, except for the end of the hour.
        remaining(left, true);
        if (!typing() && !added) frame.querySelector('#record-answer, #record-ask, h3')?.focus({ preventScroll: true });
        panel.scrollIntoView({ block: frame.classList.contains('record-pane') ? 'start' : 'nearest' });
        if (answering && asking !== answering) frame.querySelector('#record-answer, #record-ask')?.scrollIntoView({ block: 'nearest' });
        added?.scrollIntoView({ block: 'nearest' });
      }
    }
  }

  /** What the student should know before the sign-in, when it happens in their own Chrome. */
  const ownTerms = data => OwnChrome.offered && !data.connected ? [line('record-permission', OwnChrome.terms(t) + ' '
    + t('A bar at the top of Chrome shows that our extension is at work. “Cancel” there ends the connection.',
      '연결된 동안 Chrome 위쪽에 확장 프로그램이 디버깅 중이라는 줄이 보여요. 거기서 ‘취소’를 누르면 연결이 끝나요.'))] : [];

  /** The page opens for the student alone. Nothing of it goes to Gemini, so there is nothing to agree to. */
  const showButton = (label, className) => button('record-show', label, () => send('show'), className);
  const viewCard = data => h('div', { className: 'record-connect-card' },
    line('record-permission', data.report.automatic
      ? t('I’ll open this page in a window for you. The assistant doesn’t read it.', '이 화면을 창으로 열어 드릴게요. AI는 읽지 않아요.')
      : t('This page holds details such as your address and phone number, so the assistant never reads it. I’ll open it in a window, where you can look at it and change it yourself.',
        '이 화면에는 주소나 연락처 같은 개인정보가 있어서 AI는 읽지 않아요. 창으로 열어 드리면 직접 보고 고칠 수 있어요.')),
    ...ownTerms(data), actions(showButton(data.connected ? t('Open the page', '화면 열기') : t('Sign in and open the page', '로그인하고 화면 열기'), 'primary')));

  /** The lookup ended on a printed document. It goes from the portal straight to this browser when the student asks. */
  function takeHome() {
    return button('record-paper', t('Get this document as a PDF', '이 문서 PDF로 받기'), event => {
      paper?.leave();
      paper?.remove();
      paper = window.openPortalFiles(ui, () => ({ proof: session.proof, step }), { want: true });
      event.currentTarget.parentElement.after(paper);
    });
  }

  /** What the student can still do with the page that an answer came from. */
  function withPage(data) {
    const see = data.can_show && data.connected
      && showButton(data.stage === 'answered' ? t('See it on the portal page', '학생포털 화면으로 보기') : t('Open the page myself', '직접 화면 열어 보기'));
    return data.paper || see ? [actions(...[data.paper && takeHome(), see].filter(Boolean))] : [];
  }

  function excerpt() {
    const text = h('textarea', {
      id: 'record-excerpt', rows: 3, required: true, maxLength: 2600, autocomplete: 'off', spellcheck: false,
      placeholder: t('One label and value per line', '한 줄에 항목명과 값 하나씩 입력하세요'),
    });
    const form = h('form', { autocomplete: 'off' }, field(t('Report lines only', '필요한 항목만 입력'), text),
      h('button', { id: 'record-share', type: 'submit', className: 'solid' }, t('Review lines', '입력 항목 검토')));
    form.onsubmit = event => {
      event.preventDefault();
      if (text.value.trim()) send('share', { text: text.value.trim() });
    };
    return h('details', { className: 'record-extra' },
      h('summary', {}, t('Enter a few report lines myself', '기록 일부를 직접 입력하기')),
      note(t('The server previews these lines before you choose what to send to Gemini. Keep the labels. Omit names, IDs, passwords and contact details.', '서버에서 미리보기를 만든 뒤 Gemini에 보낼 항목을 선택해요. 항목명은 남기고 이름, 학번, 비밀번호, 연락처는 빼 주세요.')), form);
  }

  function review(data) {
    const checks = data.rows.map((text, i) => h('label', {},
      h('input', { type: 'checkbox', value: String(i), checked: data.origin === 'sample' }), h('span', {}, text)));
    const list = h('div', { className: 'record-rows' }, ...checks);
    const selected = () => [...list.querySelectorAll('input:checked')].map(el => Number(el.value));
    const use = button('record-approve', t('Use selected rows', '선택 항목으로 답변받기'), () => send('approve', { selected: selected() }), 'primary');
    list.onchange = () => { use.disabled = !selected().length; };
    list.onchange();
    frame.append(note(t('Only selected rows go to Google Gemini. Exclude names, IDs and contact details.',
      '선택한 항목만 Google Gemini로 보내요. 이름, 학번, 연락처는 제외하세요.')), list,
      actions(use, data.can_scan ? action('scan', t('Read again', '다시 읽기')) : null));
    if (data.mode !== 'sample') frame.append(excerpt());
  }

  function guidance(data, target = frame) {
    if (!data.guides?.length && !publicId) return;
    const sources = h('div', { className: 'my-meta record-guides' });
    for (const source of data.guides || []) sources.append(line('', source.text, ' ', link(source.url, source.title)));
    if (publicId) sources.append(link('/t/' + publicId, t('Public answer and sources', '공개 안내 및 출처')));
    target.append(sources);
  }

  function permissionDescription(data, pause, preview) {
    const filling = t('I’ll fill in this form with your answers. You check it and press the final button yourself. Google Gemini reads the form and your answers. Your name, student number and contact details are hidden first.',
      '답해 주신 내용으로 양식을 함께 채워요. 확인하고 마지막 버튼을 누르는 건 직접 하시면 돼요. Google Gemini가 양식과 답변을 읽고, 이름·학번·연락처는 먼저 가려요.');
    const looking = t('I only open the application pages and read them. I don’t type or send anything. Google Gemini reads the text of the pages. Your name, student number and contact details are hidden first. This can take a few minutes.',
      '신청 화면을 열어서 읽기만 해요. 아무것도 입력하거나 제출하지 않아요. Google Gemini가 화면의 내용을 읽고, 이름·학번·연락처는 먼저 가려요. 몇 분 걸릴 수 있어요.');
    if (pause) {
      return t('I’ll wait for your permission before reading any reports.', '로그인 후에도 허용하기 전에는 기록을 읽지 않아요.');
    } else if (preview) {
      return t('Google Gemini sees only menu and button names. You choose which lines to send after previewing them.',
        'Google Gemini에는 메뉴와 버튼 이름만 보여요. 기록은 미리 본 뒤 보낼 항목을 직접 선택하세요.');
    } else if (data.filling || data.tour) {
      return data.tour ? looking : filling;
    } else {
      return data.connected
        ? t('Checking sends data from the listed reports to Google Gemini for this question.',
          '확인하면 위 기록에서 조회한 내용을 Google Gemini로 보내 답을 찾아요.')
        : OwnChrome.offered ? t('One read-only lookup in a window of your own Chrome. Google Gemini reads the text of the pages it opens. Your name, student number and contact details are hidden first.',
          '내 Chrome의 창에서 한 번만 조회해요. Google Gemini가 열어 본 화면의 내용을 읽고, 이름·학번·연락처는 먼저 가려요.')
        : live ? t('One read-only lookup in a temporary browser. Google Gemini reads the text of the pages it opens. Your name, student number and contact details are hidden first.',
          '임시 브라우저에서 한 번만 조회해요. Google Gemini가 열어 본 화면의 내용을 읽고, 이름·학번·연락처는 먼저 가려요.')
        : t('Signing in sends fictional data from the listed reports to Google Gemini for this question.',
          '로그인하면 위 가상 기록에서 조회한 내용을 Google Gemini로 보내 답을 찾아요.');
    }
  }

  /** What the student may want to do next, once this question is done. */
  function nextSteps(data) {
    const kept = data.kept || [];
    const forms = sent => kept.flatMap((report, i) => !!report.sent !== sent ? [] : button('record-continue-' + i,
      t(`Go on with “${named(report).name}”`, `‘${named(report).name}’ 이어서 작성하기`), () => send('continue', { selected: [i] })));
    const open = forms(false), sent = forms(true);
    const later = data.later && button('record-later', data.later, () => send('plan', asked(data.later)));
    if (!kept.length && !later) return null;
    return h('div', { className: 'record-next' },
      later && line('', t('You also asked about this. Shall I go on with it?', '이것도 함께 말씀하셨죠? 이어서 도와드릴게요.')), later,
      open.length ? line('', t('This form is not finished yet.', '작성하다가 멈춘 양식이 있어요.')) : null, ...open,
      sent.length ? line('', t('Something was sent from this form. If you already applied, there is no need to fill it in again.',
        '이 양식에서는 전송된 내용이 있어요. 이미 신청하셨다면 다시 작성하지 않으셔도 돼요.')) : null, ...sent);
  }

  function portalLink() {
    const portal = link('https://m.bufs.ac.kr/Default.aspx', t('Open the BUFS student portal', '부산외대 학생포털 열기'));
    portal.id = 'record-portal-link';
    portal.rel = 'noopener noreferrer';
    return portal;
  }

  /** Other BUFS sites have a card and a sign-in of their own. */
  function elsewhere(data) {
    const eclass = data.site === 'eclass';
    const ending = data.kept?.some(form => !form.sent) ? t('Your connection to the student portal ends then, and the unfinished form is gone.', '그러면 학생포털 연결이 끊기고, 작성하던 양식도 사라져요.')
      : data.connected ? t('Your connection to the student portal ends then.', '그러면 학생포털 연결은 끊겨요.') : '';
    return [note((eclass ? t('Your e-Class has this.', '이건 e-Class에서 확인할 수 있어요.') : t('The library site has this.', '이건 도서관 사이트에서 확인할 수 있어요.')) + (ending && ' ' + ending)),
      actions(button('record-elsewhere', eclass ? t('Open e-Class', 'e-Class에서 확인하기') : t('Open the library', '도서관에서 확인하기'),
        () => ui.openCard(data.site, talk.question), 'primary'))];
  }

  function consentCard(data) {
    const { tour, filling, connected } = data;
    const request = h('bufs-permission', {});
    const only = connected ? null : h('input', { type: 'checkbox', id: 'record-signin-only', autocomplete: 'off' });
    const review = filling || tour ? null : h('input', { type: 'checkbox', id: 'record-review-first', autocomplete: 'off' });
    const settings = h('details', { className: 'record-settings', open: !live },
      h('summary', {}, t('Lookup options', '조회 옵션')),
      only && h('label', { className: 'record-opt' }, only, t('Sign in only', '로그인만 하기')),
      review && h('label', { className: 'record-opt' }, review, t('Review rows first', '항목 먼저 확인하기')));
    const extra = h('div', {}, ...ownTerms(data), only || review ? settings : null);
    const label = tour
      ? (connected ? t('Look through them', '찾아보기') : t('Sign in and look', '로그인하고 찾아보기'))
      : filling
      ? (connected ? t('Fill in the form together', '양식 함께 작성하기') : t('Sign in and fill it in together', '로그인하고 함께 작성하기'))
      : live
      ? (connected ? t('Check my records', '내 기록 확인하기') : t('Sign in and check my records', '로그인하고 내 기록 확인하기'))
      : (connected ? t('Check the demo report', '가상 기록 확인') : t('Continue as demo student', '가상 학생으로 계속하기'));

    // The same choice determines the explanation and the existing command sent on approval.
    function update() {
      const pause = !!only?.checked;
      if (review) review.disabled = pause;
      const preview = !pause && !!review?.checked;
      const scope = pause ? t('Open the sign-in page.', '로그인 화면을 열어요.')
        : preview ? t('Show the rows here for you to review.', '검토할 수 있도록 기록을 여기에 보여 드려요.')
        : tour ? t('Read the listed application pages.', '위 신청 화면을 읽어요.')
        : filling ? t('Enter your answers in this form.', '이 양식에 답변을 입력해요.')
        : t('Read the listed reports for this question.', '이 질문에 필요한 위 기록을 조회해요.');
      const restriction = pause ? t('I won’t send your records to Gemini.', '기록을 Gemini로 보내지 않아요.')
        : preview ? t('I won’t send unselected rows to Gemini.', '선택하지 않은 항목은 Gemini로 보내지 않아요.')
        : filling ? t('I won’t press the final submit button for you.', '마지막 제출 버튼은 대신 누르지 않아요.')
        : t('I won’t change your records or submit a form.', '기록을 수정하거나 양식을 제출하지 않아요.');
      request.show({
        ko: t(false, true),
        heading: pause ? t('Sign in only?', '로그인만 할까요?')
          : filling ? t('Fill in this form together?', '양식을 함께 작성할까요?')
          : tour ? t('Look through the application pages?', '신청 화면을 살펴볼까요?')
          : t('Allow access to your student records?', '학생 기록에 접근할까요?'),
        description: permissionDescription(data, pause, preview),
        scope: [scope],
        restrictions: [restriction],
        duration: t('For this request. The connection ends after 15 minutes without use.',
          '이번 요청에만 사용해요. 15분 동안 쓰지 않으면 연결이 종료돼요.'),
        grant: pause ? t('Sign in only', '로그인만 하기')
          : preview ? (connected ? t('Review rows', '항목 검토하기') : t('Sign in and review rows', '로그인하고 항목 검토하기'))
          : label,
        deny: connected ? t('Deny and disconnect', '거절하고 연결 해제') : undefined,
        options: extra.childElementCount ? extra : undefined,
        onDeny: () => panel.querySelector('#my-close').click(),
        onGrant: () => pause ? send('connect', { pause_after_signin: true }) : send(preview ? 'connect' : 'research'),
      });
    }
    settings.addEventListener('change', update);
    update();
    return h('div', { className: 'record-consent' }, data.demo && !connected
      ? sample(t('Demo · Fictional student · No credentials needed', '체험용 · 가상 학생 계정 · 로그인 정보 불필요')) : null, request);
  }

  function render(data) {
    const { stage, report, mode, tour } = data;
    shown = data;
    canAsk = false;
    // The student has a page to themselves. The session does not end on a key press then, and its end says what became of it.
    session.theirs = ['submit', 'page'].includes(stage);
    // A page in their own Chrome stays open when the connection ends, so nothing on it can get lost.
    session.unsaved = !(OwnChrome.offered && session.theirs) && (!!data.typing || !!data.filling && ['choose', 'submit'].includes(stage));
    live = data.live === true;
    frame.dataset.stage = stage;
    frame.classList.toggle('record-live', live);
    origins.portal = live ? t('BUFS student portal', '부산외대 학생포털') : t('Demo portal', '체험용 포털');
    frame.classList.toggle('record-pane', stage === 'waiting');
    closeButton.textContent = data.connected ? t('Disconnect', '연결 해제') : stage === 'waiting' ? t('Cancel sign-in', '로그인 취소') : t('Close', '닫기');
    paper?.leave();
    paper = null;
    pageView?.drop();
    pageView = null;
    frame.replaceChildren();
    asking = ['choose', 'submit'].includes(stage) ? data : null;
    // The question that opened the card already stands above it, unless other talk came in between.
    if (!thread.childElementCount && talk.question && stage !== 'offline'
      && (talk.question !== ui.initialQuestion || history.childElementCount)) frame.append(bubble(talk.question));
    // Whether the assistant can look at what is offered here. A few pages it never opens.
    const automatic = !!(tour || report?.automatic);
    // The page itself is all the student gets here, because they want it so or because the assistant never reads it.
    const viewing = !!data.can_show && (data.showing || !automatic);
    const signIn = mode === 'sample' ? t('Example student records', '가상 학생 기록')
      : live && (automatic || viewing) ? t('Sign in to BUFS', '부산외대 로그인') : data.demo ? t('Try a fictional student account', '가상 학생 계정으로 체험하기')
      : t('Check your student record', '내 학사 기록 확인하기');
    const heading = {
      question: data.connected ? t('What can I help you with?', '무엇을 도와드릴까요?') : t('Student records', '내 학사 기록'),
      consent: data.signed_in ? (live ? t('Signed in to BUFS', '부산외대 로그인 완료') : t('Signed in to the demo portal', '체험용 포털 로그인 완료'))
        : data.connected ? (viewing ? t('Open this page?', '이 화면을 열까요?') : tour ? t('Shall I look at what is open now?', '지금 신청할 수 있는 걸 찾아볼까요?')
          : data.filling ? t('Fill in this form together?', '이 양식을 함께 작성할까요?') : t('Check another report?', '다른 기록을 조회할까요?')) : signIn,
      waiting: signIn,
      manual: t('I couldn’t read this report', '이 기록을 읽지 못했어요'),
      blocked: t('I couldn’t verify the answer', '답을 확인하지 못했어요'),
      review: t('Choose what to share', '사용할 항목 선택'), answered: t('What the record shows', '기록 확인 결과'),
      missing: t('More evidence needed', '확인이 더 필요해요'), general: t('No sign-in needed', '로그인 없이 확인 가능해요'),
      unsupported: t('I can’t do this one for you', '이건 제가 대신 해 드릴 수 없어요'), clarify: t('Which record do you need?', '어떤 기록이 필요한가요?'),
      elsewhere: data.site === 'eclass' ? 'e-Class' : t('Library', '도서관'),
      overview: t('What you can apply for now', '지금 신청할 수 있는 것'),
      ended: data.seen ? t('The page is closed', '화면을 닫았어요') : t('Stopped here', '여기서 멈췄어요'),
      page: t('Your page is open', '화면을 열었어요'),
      offline: t('Temporarily unavailable', '잠시 연결할 수 없어요'), offline_answer: t('Temporarily unavailable', '잠시 연결할 수 없어요'),
    };
    const past = text => [line('portal-previous', text)];
    // A question that was asked about stays in the history even when it ends without an answer.
    lastReply = thread.childElementCount && !asking ? past(heading[stage]) : null;
    if (stage !== 'answered' && !asking && !(live && (automatic || viewing) && (stage === 'waiting' || (stage === 'consent' && !data.connected)))) {
      frame.append(title(heading[stage]));
    }
    if (data.demo && mode === 'portal') frame.append(sample(t('Demo · Fictional records only', '체험용 · 가상 학생 기록')));
    if (mode === 'sample') frame.append(sample(t('Fictional example · No account connected', '가상 예시 · 계정 연결 없음')));
    if (stage === 'question' || ['clarify', 'general', 'unsupported', 'offline'].includes(stage)) {
      canAsk = true;
      if (!composer.draft && data.draft) composer.draft = data.draft;
      if (data.public) {
        const answer = ui.publicAnswer(session, data.public);
        lastReply = [answer];
        frame.append(answer);
      } else frame.append(note({
        question: data.connected ? t('You are still signed in. Ask about your records, or tell me what you want to apply for.',
          '로그인은 그대로예요. 궁금한 기록이나 신청하고 싶은 걸 말씀해 주세요.')
          : t('Google Gemini uses your question to suggest a report. Keep login details out of chat.',
            'Google Gemini가 질문에 맞는 기록을 제안해요. 로그인 정보는 입력하지 마세요.'),
        general: t('This looks like a general question. If you meant your own record, confirm below.',
          '일반 안내에 관한 질문 같아요. 본인 기록이 궁금하다면 아래에서 확인하세요.'),
        unsupported: t('I can look up your own records and fill in your application forms with you. You press the final button yourself. I can’t open other people’s accounts or change grades and other official records.',
          '본인의 기록을 찾아 드리고, 신청 양식을 함께 채워 드릴 수 있어요. 마지막 버튼은 직접 누르시면 돼요. 다른 사람의 계정이나 성적 같은 공식 기록을 바꾸는 일은 할 수 없어요.'),
        clarify: t('Tell me a little more about what you want to check or apply for.', '확인하거나 신청하려는 내용을 조금 더 자세히 알려 주세요.'),
        offline: t('I couldn’t match a report right now. Please try again.', '지금은 조회할 기록을 확인하지 못했어요. 다시 시도해 주세요.'),
      }[stage]));
      if (data.can_clarify) frame.append(
        action('personal', t('I mean my own existing result', '제 기록을 조회하려는 거예요')));
    } else if (stage === 'elsewhere') {
      canAsk = true;
      frame.append(...elsewhere(data));
    } else if (stage === 'ended') {
      canAsk = true;
      frame.append(note(data.seen ? t('Is there anything else you need? If you saved or applied for something, check in the student portal that it arrived.',
        '더 필요한 게 있으면 말씀해 주세요. 저장이나 신청을 하셨다면 학생포털에 잘 반영됐는지 확인해 주세요.')
        : data.handed ? t('I sent nothing. If you pressed 신청 or 저장 yourself, please check in the student portal that it arrived.',
        '저는 아무것도 제출하지 않았어요. 신청이나 저장 버튼을 직접 누르셨다면 학생포털에서 접수됐는지 확인해 주세요.')
        : t('Nothing was sent.', '제출된 건 없어요.')));
    } else if (stage === 'overview') {
      canAsk = true;
      lastReply = past(data.pages.filter(page => page.state === 'open').map(page => named(page.report).name).join(', ') || heading.overview);
      frame.append(overview(data.pages, i => send('pick', { selected: [i] })));
    } else if (stage === 'answered') {
      canAsk = true;
      lastReply = [...past(data.answer), data.listed ? h('div', { className: 'answer-body' }, laidOut(data.listed)) : null];
      const answer = h('p', { id: 'record-answer', tabIndex: -1 }, data.answer);
      const evidence = h('details', { className: 'record-sources' },
        h('summary', {}, t('Sources', '확인한 기록') + ' · ' + data.evidence.length),
        ...data.evidence.map(row => h('div', { className: 'record-fact' },
          line('', origins[row.origin] + ' · ' + row.report), h('strong', {}, row.text))));
      frame.append(h('div', { className: 'answer-body' }, answer,
        ...(data.worked_out || []).map(sum => line('record-sum', sum)),
        data.listed ? laidOut(data.listed) : null), evidence, ...withPage(data));
      guidance(data, evidence);
    } else if (stage === 'choose') {
      canAsk = true;
      frame.append(h('div', { className: 'answer-body' }, h('p', { id: 'record-ask', tabIndex: -1 }, data.ask)));
      if (data.fields) frame.append(openPlaces(data.fields, answers => send('answer', { answers })));
      if (data.choices.length) {
        frame.append(h('div', { className: 'record-choices' },
          ...data.choices.map((label, i) => button('record-choice-' + i, label, () => send('pick', { selected: [i] }), 'chip')),
          button('record-choice-none', noneLabel(), () => send('reply', { text: noneLabel() }), 'ghost')));
      }
    } else if (stage === 'submit') {
      canAsk = true;
      frame.append(h('div', { className: 'answer-body' }, h('p', { id: 'record-ask', tabIndex: -1 }, data.ask)));
      if (data.filled.length) frame.append(h('details', { className: 'record-sources' },
        h('summary', {}, t('What I filled in', '제가 채운 내용') + ' · ' + data.filled.length), places(data.filled)));
      frame.append(note(t('If something should change, tell me in the chat.', '고칠 부분이 있으면 대화로 알려 주세요.')));
      if (live) openForm(data);
      else frame.append(h('div', { className: 'record-signin' }, action('done', doneLabel())));
    } else if (stage === 'page') {
      canAsk = true;
      openPage();
    } else if (stage === 'blocked') {
      canAsk = true;
      const reason = {
        page: t('I couldn’t open this page. Please open it in the student portal yourself.', '이 화면을 열지 못했어요. 학생포털에서 직접 열어 주세요.'),
        temporary: t('The portal still couldn’t load this report after a retry. Please try again later.',
          '다시 시도했지만 기록을 불러오지 못했어요. 잠시 후 다시 조회해 주세요.'),
        navigation: t('I couldn’t open a readable report through the available read-only links.',
          '조회 전용 링크에서 필요한 기록을 열거나 읽을 수 없었어요.'),
        absent: t('I looked in the student portal but couldn’t find what you asked about. Try another name or a few more details.',
          '학생포털에서 찾아봤지만 질문하신 내용은 없었어요. 다른 이름이나 조금 더 자세한 내용으로 다시 물어봐 주세요.'),
        incomplete: t('I couldn’t verify every page of the report.', '기록의 모든 페이지를 확인하지 못했어요.'),
        evidence: t('The available records didn’t confirm everything you asked for.',
          '조회한 기록만으로 질문하신 내용을 모두 확인할 수 없었어요.'),
        offline: t('The assistant was unavailable while checking your answer.',
          '일시적인 오류로 답을 확인하지 못했어요.'),
        time: t('The search ran out of time before I could verify the answer.', '조회 시간 안에 답을 확인하지 못했어요.'),
        form: t('I couldn’t open or fill in this form. You can still do it yourself in the student portal.',
          '이 양식을 열거나 채우지 못했어요. 학생포털에서 직접 작성하실 수 있어요.'),
        unsent: t('The page doesn’t say whether your form was saved. Please check it once more in the student portal.',
          '화면만으로는 저장됐는지 확인할 수 없었어요. 학생포털에서 한 번 더 확인해 주세요.'),
        limit: t('I reached the search limit without enough evidence.', '조회 한도 안에 충분한 근거를 찾지 못했어요.'),
      }[data.issue];
      frame.append(...[note(reason), line('record-related', t('Searched for · ', '찾아본 기록 · '),
        data.checked.map(item => t(item.en, item.path)).join(' · ')),
        data.looked && h('ul', { className: 'record-looked' }, ...data.looked.map(text => h('li', {}, text))),
        data.found && note(t('These lines came closest. Please check whether they fit your question.', '가장 가까운 내용이에요. 질문하신 것과 맞는지 직접 확인해 주세요.')),
        data.found && h('div', { className: 'answer-body' }, laidOut(data.found)),
        data.can_retry && actions(action('retry', t('Look once more', '다시 찾아보기'))),
        ...(data.issue === 'page' ? [] : withPage(data)),
        data.issue === 'page' ? actions(portalLink()) : !data.filling && excerpt()].filter(Boolean));
    } else if (stage === 'missing') {
      canAsk = true;
      frame.append(note(t('I couldn’t confirm the answer from the selected rows. Check the labels below or narrow the selection.',
        '선택한 항목만으로는 답을 확인하지 못했어요. 아래 내용을 확인하거나 필요한 항목만 다시 선택해 주세요.')),
        h('div', { className: 'record-rows record-selected' }, ...data.selected_rows.map(row =>
          line('', row.text, h('small', {}, origins[row.origin] + ' · ' + row.report)))));
      guidance(data);
      if (data.alternate) frame.append(button('record-more', t('Review another report · ', '다른 기록 확인 · ') + data.alternate.path, () => send('next'), 'primary'));
      frame.append(action('again', t('Select rows again', '항목 다시 선택')));
    } else if (stage === 'offline_answer') {
      frame.append(note(t('Couldn’t verify the selected rows right now.', '지금은 선택한 항목을 확인하지 못했어요.')),
        action('retry', t('Try again', '다시 시도'), 'solid'));
    } else {
      // Until the assistant opens something, the student can still say that they meant something else.
      canAsk = stage === 'consent';
      const label = data.origin ? origins[data.origin] : t('Report', '조회할 기록');
      if (tour) {
        const names = tour.map(page => named(page).name);
        frame.append(h('div', { className: 'answer-body record-summary' }, line('', names.length > 4
          ? t(`${names.length} application pages`, `학생포털의 신청 화면 ${names.length}곳`) : names.join(' · '))));
        if (names.length > 4) frame.append(h('details', { className: 'record-extra' },
          h('summary', {}, t('Which pages?', '어떤 화면인가요?')), line('record-related', names.join(' · '))));
      } else if (live && (automatic || viewing) && ['consent', 'waiting'].includes(stage)) {
        frame.append(h('div', { className: 'answer-body record-summary' }, line('', report.path)));
      } else frame.append(h('div', { className: 'record-path' },
        line('', label + t(' · ' + report.en, '')), h('strong', {}, report.path)));
      if (data.related?.length) frame.append(line('record-related',
        t('Only if needed · ', '필요한 경우에만 · '),
        data.related.map(item => t(item.en, item.path)).join(' · ')));
      if (stage === 'consent') {
        if (mode === 'sample') {
          frame.append(data.sample_available
            ? actions(action('sample', t('Review example rows', '가상 기록 확인하기'), 'primary'))
            : note(t('No example for this report. Try asking about graduation credits.', '이 기록의 가상 예시가 없어요. 졸업 학점에 대해 물어보세요.')));
        } else if (viewing) frame.append(viewCard(data));
        else if ((live || data.demo) && automatic) frame.append(consentCard(data));
        else if (!mode || mode === 'shared') {
          frame.append(note(automatic ? t('Sign in directly at BUFS and open the report above. You can share selected lines here for Gemini to explain.',
            '부산외대 학생포털에서 직접 로그인한 뒤 위 기록을 확인하세요. 필요한 항목만 선택해 보내면 Gemini가 설명해 드려요.')
            : t('This page holds personal details such as your address and phone number, so I never open or read it. Please look at it yourself in the student portal.',
              '이 화면에는 주소나 연락처 같은 개인정보가 있어서 저는 열어 보지 않아요. 학생포털에서 직접 확인해 주세요.')),
            actions(portalLink()));
        }
        if (!mode && report?.id === 'timetable') frame.append(button('schedule-options',
          t('Enter my timetable', '내 시간표 직접 입력'), ui.timetable, 'small ghost'));
        const other = live && automatic
          ? h('details', { className: 'record-alternatives' }, h('summary', {}, t('Other ways to check', '다른 방법으로 확인하기')))
          : frame;
        if (data.can_show && !viewing) other.append(h('div', { className: 'record-look' },
          note(data.filling ? t('You can also do it all yourself. The assistant doesn’t read the page then.', '처음부터 직접 작성하실 수도 있어요. 그때는 AI가 화면을 읽지 않아요.')
            : t('You can also just look at the page yourself. The assistant doesn’t read it then.', '화면만 직접 보실 수도 있어요. 그때는 AI가 화면을 읽지 않아요.')),
          actions(showButton(t('Just open the page', '화면만 열기')))));
        if (mode !== 'sample' && !data.filling && report?.automatic && !viewing) {
          const own = excerpt();
          own.open = mode === 'shared';
          other.append(own);
        }
        if (data.public_question && !viewing) other.append(ui.publicSearch(session, data.public_question, id =>
          send('guide', { public_message_id: id })));
        if (publicId || !data.demo) guidance(data, other);
        if (other !== frame && other.childElementCount > 1) frame.append(other);
      } else if (stage === 'waiting' && OwnChrome.offered) {
        // The card can be drawn again while the student signs in, and that must not end the visit.
        toFront = session.lent ??= OwnChrome.lend(session);
        frame.append(title(t('Sign in using the new window', '새로 열린 창에서 로그인해 주세요')),
          h('div', { className: 'record-signin' }, button('record-continue', t('Show the window again', '로그인 창 다시 보기'), checkLogin, 'small')));
      } else if (stage === 'waiting') {
        frame.append(h('div', { className: 'record-signin' },
          button('record-continue', live ? t('Check sign-in', '로그인 확인') : t('Check sign-in again', '로그인 상태 다시 확인'), checkLogin, 'small')));
        if (live) frame.append(privateView());
      } else if (stage === 'manual') {
        frame.append(note(t('No readable rows were found. You can share selected lines if needed.', '읽을 수 있는 항목을 찾지 못했어요. 필요하면 기록을 직접 입력할 수 있어요.')),
          excerpt());
      } else if (stage === 'review') review(data);
    }
    const notReached = t('I couldn’t reach the window of your Chrome. Please try again.', '내 Chrome의 창에 연결하지 못했어요. 다시 시도해 주세요.');
    const problem = {
      browser_error: OwnChrome.offered ? notReached
        : t('The private browser stopped responding. Reconnect to try again.', '브라우저가 응답하지 않아요. 다시 연결해 주세요.'),
      restricted: t('The sign-in page changed unexpectedly. Reconnect to try again.', '로그인 페이지가 변경됐어요. 다시 연결해 주세요.'),
      unconfirmed: t('I couldn’t verify this connection. Please reconnect.', '연결 상태를 확인하지 못했어요. 다시 연결해 주세요.'),
      signed_out: t('Sign in again to continue.', '계속하려면 다시 로그인해 주세요.'),
      size: t('Choose fewer or shorter rows to review together.', '함께 검토할 항목을 줄여 주세요.'),
      browser: OwnChrome.offered ? notReached
        : live ? t('The private browser couldn’t reach BUFS. Try again or use the optional report entry below.',
        '비공개 브라우저에서 부산외대 로그인 화면을 열지 못했어요. 다시 시도하거나 아래에 기록을 입력할 수 있어요.')
        : t('The demo is unavailable. You can still enter report lines below.', '체험용 포털을 열지 못했어요. 필요한 기록을 직접 입력할 수 있어요.'),
      guide: t('No verified public guidance was attached.', '출처가 확인된 공개 안내를 가져오지 못했어요.'),
      empty: t('I couldn’t find a visible table for this report. You can enter the relevant rows below.', '해당 기록의 표를 찾지 못했어요. 필요한 항목만 아래에 직접 입력해 주세요.'),
      login: t('Sign-in closed or timed out. No report was read. Try again when ready.', '로그인 창이 닫혔거나 시간이 초과됐어요. 기록을 읽지 않았어요. 다시 시도해 주세요.'),
    }[data.issue];
    if (problem) {
      const note = warning(problem);
      // The permission card has a heading of its own, and what React drew stays as it is.
      const title = frame.querySelector(':scope > h3');
      if (title) title.after(note);
      else frame.prepend(note);
    }
    if (canAsk && !asking && !['consent', 'page'].includes(stage)) {
      const next = nextSteps(data);
      if (next) frame.append(next);
    } else if (data.later && ['consent', 'waiting'].includes(stage)) {
      frame.append(note(t('Afterwards I’ll come back to this: ', '이어서 이것도 도와드릴게요: ') + data.later));
    }
    if (stage === 'offline') frame.append(button('schedule-options', t('Enter a timetable', '시간표 직접 입력'), ui.timetable, 'small ghost'));
    if (data.filling && asking) frame.append(button('record-reset', stopLabel(), () => send('stop'), 'small ghost'));
    else if (!['question', 'waiting', 'consent', 'answered', 'page'].includes(stage)) frame.append(button('record-reset', t('Start over', '처음부터'), () => send('fresh'), 'small ghost'));
    panel.scrollTop = 0;
  }

  if (initial && initial.length <= 500) send('plan', asked(initial));
  else {
    render({ stage: 'question', draft: initial });
    shown = null;
    ui.composerChanged();
    document.getElementById('ask-text').focus({ preventScroll: true });
  }
};
