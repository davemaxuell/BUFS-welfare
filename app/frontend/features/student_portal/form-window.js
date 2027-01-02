'use strict';

/**
 * The browser window in which the student uses a page of the portal themselves, above all to check a filled-in form and press its
 * final button, and the row in the chat card that opens the window again.
 *
 * The window is drawn inside the chat card and shown from there in the top layer, so the live page in it never moves in the
 * document: moving an iframe loads it again. Hiding the window keeps the page connected. `drop` takes the page away before anything
 * else happens in the chat, because the student's turn on it is over then. Opening the window after that connects anew.
 *
 * @param {{h: Function, t: Function}} ui
 * @param {object} page What the window is about.
 * @param {string} page.title
 * @param {string} page.told What stays true for as long as the window is open. The window cannot see what the student presses in it.
 * @param {string} [page.ask] What the assistant says is left to do.
 * @param {Node} [page.filled] The places it filled in, and in `count` how many they are.
 * @param {number} [page.count]
 * @param {() => Node} page.files Makes the place where the student puts their own files when the page asks for one. It works for as
 *   long as the live page is connected, and its `leave` ends it.
 * @param {{label: string, run: () => void}} page.done Ends the student's turn.
 * @param {{label: string, run: () => void}} page.back Hides the window and leads to the chat.
 * @param {{open: string, words: string, done?: boolean}} page.row The row in the chat card, which can end the turn as well.
 */
window.formWindow = function ({ h, t }, { title, told: words, ask, filled, count, files, done, back: aside, row }) {
  const line = (className, ...children) => h('p', { className }, ...children);
  const button = (id, text, onclick, className = '') => h('button', { id, type: 'button', className, onclick }, text);
  let toChat = false, idle = false;
  const page = h('div', { className: 'form-window-page' });
  const own = h('div', { className: 'form-window-files' });
  const close = button('record-hide', '', () => hide(), 'icon-button');
  close.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-close"/></svg>';
  close.setAttribute('aria-label', t('Hide this window', '창 숨기기'));
  const back = button('record-change', aside.label, () => {
    toChat = true;
    hide();
    aside.run();
  });
  const told = line('form-window-told', words);
  told.id = 'form-window-told';
  // How long the connection still lasts, once that is not long any more.
  const end = h('p', { className: 'form-window-end', hidden: true });
  end.setAttribute('role', 'status');
  const name = h('h2', { id: 'form-window-title' }, title);
  const side = h('div', { className: 'form-window-side' }, end, told, own, ask && line('form-window-ask', ask),
    filled && h('section', {}, line('form-window-count', t('What I filled in', '제가 채운 내용') + ' · ' + count), filled),
    line('form-window-keys', t('Keyboard: F6 moves between the page and these buttons.', '키보드에서는 F6 키로 화면과 버튼 사이를 오갈 수 있어요.')));
  const root = h('dialog', { className: 'form-window', tabIndex: -1 },
    h('header', { className: 'form-window-bar' }, h('div', {}, name, h('span', {}, 'm.bufs.ac.kr')), close),
    page, side,
    h('footer', { className: 'form-window-foot' }, back,
      // The window is gone before the assistant looks at the page, so nobody sees the page being taken away.
      button('record-done', done.label, async () => { await hide(); done.run(); })));
  root.setAttribute('aria-labelledby', name.id);
  root.setAttribute('aria-describedby', told.id);

  const opener = button('record-window', row.open, () => show(true), 'primary');
  opener.setAttribute('aria-haspopup', 'dialog');
  const beside = h('span', {}, row.words);
  const card = h('div', { className: 'form-card' },
    line('', h('strong', {}, title), beside),
    row.done && button('record-sent', done.label, done.run, 'ghost'), opener);

  // The page shows where the keyboard is only after a key moved the focus, and it knows only Tab for that.
  const byKeyboard = () => document.documentElement.removeAttribute('data-pointer');

  /** The live page takes the keys through an unseen field. A phone would open its keyboard for that, so there it waits for a tap.
   *  Without a connection the button to connect again takes them. */
  function focusPage() {
    const view = page.firstChild, inside = view?.contentDocument;
    const again = inside?.querySelector('#status:not([hidden]) button:not([hidden])');
    const field = matchMedia('(pointer: coarse)').matches ? null : inside?.querySelector('#typing');
    (again || field || view)?.focus({ preventScroll: true });
  }

  function connect() {
    if (page.firstChild) return;
    const view = h('iframe', {
      id: 'record-display', src: '/portal/sign-in', referrerPolicy: 'no-referrer',
      title: t('Your page on the BUFS student portal. F6 leads out of it.', '부산외대 학생포털의 내 화면. F6 키로 나올 수 있어요.'),
    });
    view.addEventListener('load', () => {
      for (const use of ['pointerdown', 'keydown']) view.contentWindow.addEventListener(use, () => {
        tell(words);
        if (idle) ending(0);
      }, true);
      // Its field for typing has the focus while the keyboard of a phone is open. From outside only the frame has it.
      for (const use of ['focusin', 'focusout']) view.contentWindow.addEventListener(use, event => {
        root.classList.toggle('form-window-typing', use === 'focusin' && event.target.id === 'typing');
      });
      // Every key goes to the live page, Tab and Escape too. Only F6 stays here, as the way out.
      view.contentWindow.addEventListener('keydown', event => {
        if (event.key !== 'F6') return;
        event.preventDefault();
        event.stopImmediatePropagation();
        byKeyboard();
        back.focus();
      }, true);
    });
    page.append(view);
    own.append(files());
  }

  /** The window grows out of the button that opens it and goes back into it. */
  function aim() {
    const from = opener.getBoundingClientRect(), box = root.getBoundingClientRect();
    if (!box.width || !from.width) return;
    root.style.transformOrigin = `${from.x + from.width / 2 - box.x}px ${from.y + from.height / 2 - box.y}px`;
  }

  /** Only a student who opens it themselves has the page under their keys at once. When it opens by itself they may still be
   *  writing in the chat, and the rest of that would go into the page, where an Enter can send the form. */
  function show(wanted = false) {
    if (root.open || !root.isConnected) return;
    connect();
    root.showModal();
    if (wanted) focusPage();
    else root.focus({ preventScroll: true });
  }

  /** Resolves when the window has left the screen. */
  async function hide() {
    if (!root.open) return;
    card.scrollIntoView({ block: 'nearest' });
    aim();
    root.close();
    await Promise.allSettled(root.getAnimations().map(animation => animation.finished));
  }

  root.addEventListener('keydown', event => {
    if (event.key === 'F6') {
      byKeyboard();
      focusPage();
    } else if (event.key === 'Escape') hide();
    else return;
    event.preventDefault();
  });
  // The back gesture of a phone closes the window too, without a key.
  root.addEventListener('close', () => {
    if (!toChat) opener.focus({ preventScroll: true });
    toChat = false;
  });

  // The buttons of the file question go away with it, and the keys go on to the page.
  for (const use of ['click', 'change']) own.addEventListener(use, () => setTimeout(() => {
    if (root.open && !root.contains(document.activeElement)) focusPage();
  }));

  function tell(text, urgent = false) {
    told.textContent = text;
    told.classList.toggle('form-window-unsent', urgent);
  }

  /** Opens the window again with something the student should know now. Once they use the page it may no longer be true, so the
   *  first words come back then. */
  function remind(text) {
    tell(text, true);
    show();
    side.scrollTop = 0;
  }

  /** What the student typed goes with the connection, so they hear of its end in time, in the window and in the chat. Using the page
   *  moves that end, except for the last one. */
  function ending(minutes, last = false) {
    idle = !!minutes && !last;
    const text = !minutes ? '' : last
      ? t(`This connection ends in about ${minutes} min. Please finish before that.`, `이 연결은 약 ${minutes}분 뒤에 끝나요. 그 전에 마쳐 주세요.`)
      : t(`Nobody has used the page for a while. The connection ends in about ${minutes} min unless you go on.`, `한동안 화면을 쓰지 않으셨어요. 이대로 두면 약 ${minutes}분 뒤에 연결이 끝나요.`);
    if (end.textContent === text) return;
    end.textContent = text;
    end.hidden = !text;
    beside.textContent = text || row.words;
  }

  function drop() {
    own.firstChild?.leave();
    own.replaceChildren();
    page.replaceChildren();
    root.classList.remove('form-window-typing');
  }

  return { root, card, show, remind, ending, drop };
};
