'use strict';

/**
 * What the e-Class card and the library card share: consent, sign-in on the real page, then a ready view; the login check, the
 * progress line and the sending of steps. A card brings its words and draws its own consent and ready views.
 *
 * @typedef {{stage: 'consent' | 'waiting' | 'ready', step: string, connected: boolean, live: boolean, issue: string | null}} View
 * @typedef {{
 *   name: 'eclass' | 'library',   the server's operation; `start_<name>` opens the session
 *   site: string, host: string, frameTitle: string, notConfirmed: string,
 *   start?: object,              what else `start_<name>` is told
 *   keeps: string[],              actions during which the server reads while the card stays on screen
 *   waiting: (action: string) => string,
 *   place: (action: string, busy: HTMLElement, data: any) => void,   for every action but connect and resume
 *   progress: (progress: string, action: string, signedIn: boolean) => string | undefined,
 *   consent: (issue: string | null) => void,
 *   ready: (view: any) => {focus?: Element | null, scroll?: Element | null},   null leaves focus or scroll where it is
 *   reset?: () => void,           before each new view is drawn
 *   failed?: (action: string, data: any) => (() => void),   returns what to run before the retry
 * }} Card
 */
window.privateCard = function (ui, /** @type {Card} */ card) {
  const { panel, session, h, t, line, button, isCurrent } = ui;
  const { frame, status, controller } = session;
  const closeButton = panel.querySelector('#my-close');
  let step, live = false;

  frame.classList.add('my-records', 'private-card', card.name);
  ui.expiry(session, 900);

  const icon = name => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    svg.setAttribute('class', 'icon');
    svg.setAttribute('aria-hidden', 'true');
    use.setAttribute('href', '#' + name);
    svg.append(use);
    return svg;
  };
  const open = (href, text, className = '') =>
    h('a', { className: ['private-open', className].filter(Boolean).join(' '), href, target: '_blank', rel: 'noopener noreferrer' }, text, ' ↗');

  /** A day as '12.25 (금)' or 'Dec 25, Fri', with the year when it is not this one ('Jan 1, 2027, Fri'). */
  function day(iso) {
    const lang = t('en', 'ko');
    const name = AcademicCalendar.dayName(iso.slice(0, 10), lang), year = iso.slice(0, 4);
    if (year === AcademicCalendar.today().slice(0, 4)) return name;
    return lang === 'ko' ? year + '.' + name : name.replace(', ', `, ${year}, `);
  }

  /** Checks again. The card's main one has the card's ID. Every one of them waits while a step runs. */
  function againButton(id = `${card.name}-refresh`) {
    const again = button(id, t('Check again', '다시 확인'), () => send('refresh'));
    if (!id) again.removeAttribute('id');
    again.className = 'private-again';
    return again;
  }

  /** The title line of a ready view: the heading, when it was read, and the button that reads again. */
  function head(heading, taken) {
    const again = againButton();
    again.prepend(icon('i-refresh'));
    return h('header', { className: `private-head ${card.name}-head` }, h('h3', { tabIndex: -1 }, heading),
      line(`private-taken ${card.name}-taken`, t('Checked at ', '') + taken + t('', ' 확인')), again);
  }

  // ───────────────────────────────────────────────────────────── sign-in

  function signInView() {
    const view = h('iframe', { id: 'record-display', src: '/portal/sign-in', referrerPolicy: 'no-referrer', title: card.frameTitle });
    return h('div', { className: 'record-display' }, line('record-host', card.host, h('span', {}, t('Private browser', '비공개 브라우저'))), view);
  }

  // Only the current frame may receive the in-memory capability. No token in its URL.
  window.addEventListener('message', event => {
    if (!live || !isCurrent() || event.origin !== location.origin || event.data !== 'bufs-display-ready') return;
    const view = frame.querySelector('#record-display');
    if (!view || view.contentWindow !== event.source) return;
    event.source.postMessage({ type: 'attach', step, proof: session.proof, language: document.documentElement.lang }, location.origin);
  }, { signal: controller.signal });

  // With the student's own Chrome, the button does not only check. It also shows the window of the site again.
  const checking = OwnChrome.offered ? t('Opening the window…', '로그인 창을 열고 있어요…') : t('Checking sign-in…', '로그인 상태를 확인하고 있어요…');
  const notConfirmed = OwnChrome.offered
    ? t('The sign-in isn’t confirmed yet. Please finish it in the window.', '아직 로그인이 확인되지 않았어요. 열린 창에서 마저 로그인해 주세요.')
    : card.notConfirmed;

  /** The title of the wait for a window of the site itself. It shows once there is one, because this Chrome may be signed in already. */
  function ownWindowTitle() {
    const title = h('h3', { tabIndex: -1, hidden: true }, t('Sign in using the new window', '새로 열린 창에서 로그인해 주세요'));
    OwnChrome.carry(card.name, session, ({ op }) => { if (op === 'open') title.hidden = false; });
    return title;
  }

  /** What a card says about the sign-in before it begins. */
  const signInTerm = usual => OwnChrome.offered ? OwnChrome.terms(t) : usual;

  // Keep consent local to this card. Only an explicit grant starts its sign-in flow.
  function permission({ heading, description, scope, restrictions, duration, grant }, warning) {
    const request = h('bufs-permission', { className: 'private-terms' });
    request.show({
      heading, description: signInTerm(description), scope, restrictions, duration, grant,
      ko: t(false, true),
      onDeny: () => closeButton.click(),
      onGrant: () => send('connect'),
    });
    frame.replaceChildren(...(warning ? [warning, request] : [request]));
  }

  async function checkLogin(event) {
    const control = event.currentTarget, busy = panel.querySelector('.record-busy');
    if (!isCurrent() || !busy || control.disabled) return;
    control.disabled = true;
    busy.textContent = checking;
    try {
      // This only wakes the waiting step. The school's site alone confirms a sign-in.
      await ui.request('check_login', session.proof, { step }, controller.signal);
    } catch (error) {
      if (!isCurrent() || !control.isConnected) return;
      if (error.message === '401') return ui.expired(session, error);
      if (error.message === '409') return; // The sign-in was confirmed in the meantime.
      control.disabled = false;
      busy.textContent = t('Couldn’t check sign-in. Try again.', '로그인 상태를 확인하지 못했어요. 다시 시도해 주세요.');
    }
  }

  // ───────────────────────────────────────────────────────────── steps

  function watchProgress(busy, action) {
    let stopped = false, timer, signedIn = false;
    const poll = async () => {
      try {
        const { progress } = await ui.request('progress', session.proof, {}, controller.signal);
        if (stopped || !isCurrent()) return;
        const control = frame.querySelector('#record-continue');
        if (control && ['checking_login', 'login_pending'].includes(progress)) {
          const pending = progress === 'login_pending';
          control.disabled = !pending;
          busy.textContent = pending ? notConfirmed : checking;
        }
        if (progress === 'reading') {
          if (!card.keeps.includes(action) && !signedIn) {
            // The sign-in is over, so its window goes at once.
            frame.classList.remove('record-pane');
            frame.replaceChildren(busy);
            closeButton.textContent = t('Disconnect', '연결 해제');
          }
          signedIn = true;
        }
        const words = card.progress(progress, action, signedIn);
        if (words) busy.textContent = words;
      } catch { /* The step itself handles a disconnect, an expiry and a retry. */ }
      if (!stopped && isCurrent()) timer = setTimeout(poll, 700);
    };
    timer = setTimeout(poll, 300);
    return () => { stopped = true; clearTimeout(timer); };
  }

  async function send(action, data = {}, messageId = crypto.randomUUID()) {
    if (session.busy || !isCurrent()) return;
    session.busy = true;
    ui.composerChanged();
    status.replaceChildren();
    const busy = line('record-busy', card.waiting(action));
    busy.setAttribute('role', 'status');
    if (action === 'resume') frame.querySelector('.record-signin').prepend(busy);
    else if (action === 'connect') frame.append(busy);
    else card.place(action, busy, data);
    const controls = '#record-connect, .private-again';
    for (const control of panel.querySelectorAll(controls)) control.disabled = true;
    // A card's own switches are only marked, so that the one the student pressed keeps the focus.
    for (const control of panel.querySelectorAll('.private-switch')) control.setAttribute('aria-disabled', 'true');
    const stop = watchProgress(busy, action);
    try {
      const missing = action === 'connect' && OwnChrome.offered && await OwnChrome.missing(t);
      if (missing) {
        if (isCurrent()) status.append(missing);
        return;
      }
      if (!session.proof) {
        const start = await ui.request('start_' + card.name, '', { language: t('en', 'ko'), ...card.start });
        if (!isCurrent()) return ui.disconnect(start.proof);
        ui.channel?.postMessage('changed');
        session.proof = start.proof;
        step = start.step;
        session.ready = true;
        session.check = setInterval(() => ui.validate(session), 30000);
      }
      const attempt = () => ui.request(card.name, session.proof, { action, step, message_id: messageId, ...data }, controller.signal);
      let receipt;
      try {
        receipt = await attempt();
      } catch (error) {
        // A lost reply can be fetched once more by its own ID. The step itself never runs twice.
        if (!(error instanceof TypeError) || !isCurrent()) throw error;
        await new Promise(resolve => setTimeout(resolve, 600));
        if (!isCurrent()) return;
        receipt = await attempt();
      }
      if (!isCurrent()) return;
      stop();
      step = receipt.result.step;
      ui.expiry(session, receipt.expires_in);
      session.busy = false;
      render(receipt.result);
    } catch (error) {
      if (!isCurrent()) return;
      if (['401', '409', '503'].includes(error.message)) return ui.expired(session, error);
      const retrying = card.failed?.(action, data);
      // The words are back in the field. Trying again does not help before the time that the note names, so no button offers it.
      if (error.limit) return void status.append(limitNote(error));
      status.append(t('No response yet. ', '응답을 받지 못했어요. '), button('record-retry', t('Try again', '다시 시도'), () => {
        retrying?.();
        send(action, data, messageId);
      }));
    } finally {
      stop();
      busy.remove();
      session.busy = false;
      if (isCurrent()) {
        for (const control of panel.querySelectorAll(controls)) control.disabled = false;
        for (const control of panel.querySelectorAll('.private-switch')) control.removeAttribute('aria-disabled');
        ui.composerChanged();
      }
    }
  }

  function render(/** @type {View} */ view) {
    const { stage, issue } = view;
    live = view.live;
    card.reset?.();
    frame.classList.toggle('record-pane', stage === 'waiting');
    frame.classList.toggle('record-live', live);
    closeButton.textContent = view.connected ? t('Disconnect', '연결 해제') : stage === 'waiting' ? t('Cancel sign-in', '로그인 취소') : t('Close', '닫기');
    let shown = {};
    if (stage === 'consent') card.consent(issue);
    else if (stage === 'waiting') {
      frame.replaceChildren(...[
        OwnChrome.offered ? ownWindowTitle() : null,
        h('div', { className: 'record-signin' },
          button('record-continue', OwnChrome.offered ? t('Show the window again', '로그인 창 다시 보기') : t('Check sign-in', '로그인 확인'), checkLogin)),
        live && !OwnChrome.offered ? signInView() : null,
      ].filter(Boolean));
      queueMicrotask(() => send('resume'));
    } else shown = card.ready(view);
    const { focus = frame.querySelector('h3'), scroll = panel } = shown;
    if (document.activeElement?.id !== 'ask-text') focus?.focus({ preventScroll: true });
    scroll?.scrollIntoView({ block: stage === 'consent' || scroll !== panel ? 'nearest' : 'start' });
  }

  /** The site did not answer. An earlier reading stays, with its time, because it is still the best there is. */
  function unread(board, { has, stale, title, text, home, homeLabel }) {
    if (has) {
      board.querySelector('.private-stale')?.remove();
      board.querySelector('.private-head').after(line(`record-warning private-stale ${card.name}-stale`, stale));
      return;
    }
    board.replaceChildren(h('header', { className: `private-head ${card.name}-head` }, h('h3', { tabIndex: -1 }, title)),
      line('my-note', text), h('div', { className: 'record-actions' }, againButton(), open(home, homeLabel)));
  }

  return { send, icon, open, day, againButton, head, unread, permission };
};
