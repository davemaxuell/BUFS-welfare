'use strict';

/**
 * The list at the chat box. "/" in front of a message offers skills, which say what to do. "@" anywhere in it offers the roadmap and
 * what to use: a university site, whose private card then opens at once, or a notice, which is attached to the question. Skills, sites
 * and the roadmap have the same names in app/research/skills.py. A name is part of the message, so a question with one is written, sent,
 * saved and asked again like any other. This script only helps to find it. The list opens with the sign in the box, or with the button
 * that puts it there.
 */
const Skills = (() => {
  /** `ko` and `en` are the names. Both work in either language of the page. `does` is what the list says about it. */
  const SKILLS = [
    { ko: '/요약', en: '/summary', icon: 'notices', does: { ko: '공지 하나를 짧게 정리해요', en: 'Sum up one notice' } },
    { ko: '/자격', en: '/eligible', icon: 'id-card', does: { ko: '신청 조건에 내가 맞는지 확인해요', en: 'Check whether you meet the conditions' } },
    { ko: '/준비', en: '/checklist', icon: 'tasks', does: { ko: '신청 순서를 체크리스트로 만들어요', en: 'Make a checklist for an application' } },
    // The server does not know this one. It opens what the page keeps anyway, so there is nothing to ask.
    { ko: '/마감', en: '/deadlines', icon: 'calendar', does: { ko: '내 할 일에 모아 둔 마감을 봐요', en: 'See the deadlines you keep in My tasks' }, open: openTasks },
  ];
  /** `once` are names from the time when a site was a skill. The list leaves them out, and saved chats hold them. */
  const SITES = [
    { ko: '@학생포털', en: '@portal', icon: 'site-portal', does: { ko: '로그인해 내 기록을 찾거나 신청서를 함께 써요', en: 'Sign in to check your records or fill in a form' } },
    { ko: '@e-Class', en: '@e-Class', icon: 'site-eclass', does: { ko: '로그인해 과제와 마감을 봐요', en: 'Sign in to see your assignments' }, once: ['/과제', '/eclass'] },
    { ko: '@도서관', en: '@library', icon: 'site-library', does: { ko: '로그인해 빌린 책과 반납일을 봐요', en: 'Sign in to see your loans' }, once: ['/도서관', '/library'] },
    { ko: '@스터디룸', en: '@study-rooms', icon: 'people', does: { ko: '도서관에 로그인해 빈 방을 봐요', en: 'Sign in to the library to see free rooms' } },
  ];
  /** A skill with agents of its own. It needs the search of the wider web, so the server says whether there is one. */
  const ROADMAP = { ko: '@로드맵', en: '@roadmap', icon: 'route', does: { ko: '꿈꾸는 직업이나 진학까지 학기별 계획을 그려요', en: 'Plan the way to a job or further study, by semester' } };
  const TOOLS = root.dataset.roadmap === undefined ? SITES : [ROADMAP, ...SITES];
  /** The last row behind "/". A chat on a phone has no room for the button of "@". */
  const MORE = { ko: '@', en: '@', icon: 'mention', does: { ko: '사이트나 공지를 골라요', en: 'Choose a site or a notice' }, open: () => show('@') };
  const buttons = { '/': $('#skill-button'), '@': $('#mention-button') };
  const menu = $('#skill-menu');
  /** The panel around the list. Only the panel folds, the list in it keeps its size. */
  const fold = menu.parentElement;
  /** @type {Animation | undefined} */
  let folding;
  let place = '';
  /** @type {{ko: string, en: string, key?: string, icon: string, does: Both, open?: () => void}[]} */
  let shown = [];
  let active = 0;
  let painted = '';
  /** The signs that the list may show for. Writing allows both and a button its own. A text that could not be sent and comes back allows none. */
  let open = '';

  function openTasks() {
    if (signedOut()) askToSignIn();
    else $('#open-dashboard').click();
  }

  function find(text) {
    const word = text.trim().split(/\s/, 1)[0].toLowerCase();
    return [...SKILLS, ...TOOLS].find(({ ko, en, once = [] }) => [ko, en, ...once].some((name) => name.toLowerCase() === word));
  }

  /** The student's own words, without the name in front. A private card gets only these. */
  const question = (text) => (find(text) ? text.replace(/^\s*\S+\s*/, '') : text);

  /**
   * The word that the list is for, and the text on both sides of it: an "@" in the word at the cursor, or a "/" in front of
   * everything. Nothing may stand directly before the "@", so an email address opens no list.
   */
  function typed(signs = open) {
    const text = state.draft;
    const cursor = input.selectionEnd;
    const at = signs.includes('@') && /(?:^|\s)(@\S*)$/.exec(text.slice(0, cursor));
    if (at) return { word: at[1], before: text.slice(0, cursor - at[1].length), after: text.slice(cursor).replace(/^ /, '') };
    const slash = signs.includes('/') && /^\s*(\/(?:\S*$|(?=\s)))\s*/.exec(text);
    return slash ? { word: slash[1], before: '', after: text.slice(slash[0].length) } : { word: '', before: text, after: '' };
  }

  /** What a sign offers. A notice that the question carries already is left out. */
  function choices(sign) {
    if (sign === '/') return [...SKILLS, MORE];
    const notices = new Map([...state.saved, ...state.notices.items].map((notice) => [notice.key, notice]));
    for (const { key } of state.attached) notices.delete(key);
    return [...TOOLS, ...[...notices.values()].map(({ key, title, board }) => (
      { ...title, key, icon: 'notices', does: board, group: [board.ko, board.en], open: () => ask(key) }
    ))];
  }

  function ask(key) {
    toggleNotice(key);
    render();
    input.focus({ preventScroll: true });
  }

  function mark(index) {
    active = index;
    [...menu.children].forEach((row, i) => row.setAttribute('aria-selected', String(i === index)));
    input.setAttribute('aria-activedescendant', menu.children[index].id);
  }

  function label(choice) {
    const row = h('div', { id: `skill-${choice.key ?? choice.en.slice(1)}`, className: choice.key ? 'skill-option skill-notice list-row' : 'skill-option list-row' },
      icon(choice.icon), h('span', { className: 'skill-name' }, choice[state.lang]), ' ', h('span', { className: 'skill-does' }, choice.does[state.lang]));
    row.setAttribute('role', 'option');
    return row;
  }

  // The tour can draw the same menu without attaching actions or including the student's notices.
  function examples(sign) {
    return (sign === '/' ? [...SKILLS, MORE] : TOOLS).map(label);
  }

  function option(choice, index) {
    const row = label(choice);
    row.addEventListener('pointermove', (event) => event.pointerType === 'mouse' && active !== index && mark(index));
    row.addEventListener('click', () => pick(choice));
    return row;
  }

  /** Brings the buttons and the list in line with the box. The chat box calls it whenever it is painted itself. */
  function paint() {
    // In a chat the panel stands on the other side of the box, so what is still folding at home ends there.
    if (place !== app.dataset.task) fold.getAnimations({ subtree: true }).forEach((motion) => motion.finish());
    place = app.dataset.task;
    const off = input.readOnly || window.Portal.active();
    const { word } = typed();
    const found = word && !off ? Picker.search(choices(word[0]), word, state.lang) : [];
    for (const [sign, button] of Object.entries(buttons)) {
      button.disabled = off;
      button.setAttribute('aria-expanded', String(found.length > 0 && sign === word[0]));
    }
    const look = found.length ? JSON.stringify([state.lang, found]) : ''; // shut looks the same in both languages
    if (look === painted) return;
    painted = look;
    shown = found;
    const height = fold.offsetHeight;
    menu.hidden = !found.length;
    if (menu.hidden) {
      input.removeAttribute('aria-activedescendant'); // the names stay in the panel until it is shut
      return glide(height);
    }
    const { id } = buttons[word[0]];
    const turned = height > 0 && menu.getAttribute('aria-labelledby') !== id;
    menu.replaceChildren(...found.map(option));
    menu.setAttribute('aria-labelledby', id);
    // How far the page goes on below the box at home, see skills.css.
    fold.style.setProperty('--room', `${document.body.getBoundingClientRect().bottom - fold.getBoundingClientRect().top}px`);
    menu.scrollTop = 0;
    mark(0);
    glide(height);
    // The names of the other sign come in softly while the panel takes their height.
    if (turned && uiMotion.allowed) menu.animate({ opacity: [0, 1] }, { duration: uiMotion.state, easing: uiMotion.ease });
    menu.scrollIntoView({ block: 'nearest', behavior: uiMotion.scroll });
  }

  /** Folds the panel open or shut, or to the height of a longer or shorter list. It goes on from the height that is on the screen. */
  function glide(from) {
    folding?.cancel();
    const to = fold.offsetHeight;
    if (!uiMotion.allowed || from === to) return;
    folding = fold.animate(
      { height: [`${from}px`, `${to}px`] },
      { duration: !to ? uiMotion.state : from ? uiMotion.regular : uiMotion.enter, easing: uiMotion.fold },
    );
  }

  /** Changes what stands in the box. Only the box is painted, so a press on something else on the page is not disturbed. */
  function write(text, cursor = text.length) {
    state.draft = text;
    paintComposer(words(), viewOf());
    // In a box without the focus this would open the keyboard of an iPhone. The cursor is at the end of a new text anyway.
    if (document.activeElement === input) input.setSelectionRange(cursor, cursor);
  }

  /** Closes the list. A sign without a name goes with it, because it was there only to open it. */
  function dismiss() {
    const { word, before, after } = typed();
    open = '';
    if (word.length === 1) write(before + after, before.length);
    else paint();
  }

  /** What a button does: it puts its sign where a student would type it. The second press takes the sign away again. */
  function show(sign) {
    const again = buttons[sign].getAttribute('aria-expanded') === 'true';
    dismiss();
    if (again) return;
    // A name that is only begun found nothing, or not the right thing. The list starts anew without it.
    const { word, before, after } = typed(sign);
    const text = find(word) ? state.draft : before + after;
    clearThoroughHint(); // the list folds out where that note stands, and the note would show behind it on the way back
    open = sign;
    // On a phone the keyboard would cover what the list is for.
    if (!matchMedia('(pointer: coarse)').matches) input.focus({ preventScroll: true });
    write(sign === '/' ? `/ ${text}`.trimEnd() : `${text}${/\S$/.test(text) ? ' ' : ''}@`);
  }

  /** Puts the name in front of what the student wrote, in the place of one that stands there. They can go on writing or send it as it is. */
  function pick(choice) {
    const writing = document.activeElement === input;
    input.blur(); // finishes a Korean syllable, which would come back into the box otherwise
    const { before, after } = typed();
    open = '';
    if (writing || !choice.open) input.focus({ preventScroll: true });
    if (choice.open) write(before + after, before.length);
    else write(`${choice[state.lang]} ${question(before + after)}`);
    choice.open?.();
  }

  /** Takes a key of the box while the list is open. True if the list had a use for it. */
  function key(event) {
    if (menu.hidden || event.isComposing || event.keyCode === 229) return false;
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step) {
      mark((active + step + shown.length) % shown.length);
      menu.children[active].scrollIntoView({ block: 'nearest' });
    } else if (event.key === 'Escape') {
      dismiss();
    } else if (event.shiftKey || !['Enter', 'Tab'].includes(event.key)) {
      if (event.key === 'Tab') dismiss();
      return false;
    } else if (event.key === 'Enter' && find(state.draft) === shown[active]) {
      return false; // the whole name stands there, so this Enter sends it
    } else {
      pick(shown[active]);
    }
    event.preventDefault();
    return true;
  }

  for (const [sign, button] of Object.entries(buttons)) button.addEventListener('click', () => show(sign));
  fold.addEventListener('mousedown', (event) => event.preventDefault()); // the box keeps the focus
  document.addEventListener('pointerdown', (event) => {
    if (!menu.hidden && !form.contains(event.target)) dismiss();
  });
  // The list for an "@" goes when the cursor leaves the word, and comes back with it.
  document.addEventListener('selectionchange', () => open && paint());
  input.addEventListener('input', () => { open = '/@'; }, true);
  form.addEventListener('submit', (event) => {
    if (window.Portal.active()) return;
    dismiss();
    const named = find(state.draft);
    if (!named?.open || question(state.draft)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    write('');
    named.open();
  }, true);

  return { paint, key, question, examples, ROADMAP };
})();
