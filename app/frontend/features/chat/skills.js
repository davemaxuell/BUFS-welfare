'use strict';

/**
 * Skills: a message that begins with "/" and one of these names gets the help that app/research/skills.py has prepared for it.
 * The name is part of the message, so a question with a skill is written, sent, saved and asked again like any other. This script
 * only helps to find a name. Its list opens with "/" in the box, or with the button that puts the "/" there.
 */
const Skills = (() => {
  /** `ko` and `en` are the names. Both work in either language of the page. `does` is what the list says about it. */
  const ALL = [
    { ko: '요약', en: 'summary', icon: 'notices', does: { ko: '공지 하나를 짧게 정리해요', en: 'Sum up one notice' } },
    { ko: '자격', en: 'eligible', icon: 'id-card', does: { ko: '신청 조건에 내가 맞는지 확인해요', en: 'Check whether you meet the conditions' } },
    { ko: '준비', en: 'checklist', icon: 'check', does: { ko: '신청 순서를 체크리스트로 만들어요', en: 'Make a checklist for an application' } },
    { ko: '과제', en: 'eclass', icon: 'site-eclass', does: { ko: 'e-Class에 로그인해 과제와 마감을 봐요', en: 'Sign in to e-Class to see your assignments' } },
    { ko: '도서관', en: 'library', icon: 'site-library', does: { ko: '도서관에 로그인해 빌린 책과 반납일을 봐요', en: 'Sign in to the library to see your loans' } },
    // The server does not know this one. It opens what the page keeps anyway, so there is nothing to ask.
    { ko: '마감', en: 'deadlines', icon: 'calendar', does: { ko: '내 할 일에 모아 둔 마감을 봐요', en: 'See the deadlines you keep in My tasks' }, open: openTasks },
  ];
  const menu = $('#skill-menu');
  const button = $('#skill-button');
  /** @type {typeof ALL} */
  let shown = [];
  let active = 0;
  let painted = '';
  /** Whether the list may show. Writing and the button allow it. A text that could not be sent and comes back does not. */
  let open = false;

  function openTasks() {
    if (signedOut()) askToSignIn();
    else $('#open-dashboard').click();
  }

  const find = (text) => ALL.find(({ ko, en }) => [`/${ko}`, `/${en}`].includes(text.trim().split(/\s/, 1)[0].toLowerCase()));

  /** The part of a name that is being typed. Null if the text begins with something else, or goes on behind a name. */
  function typed(text) {
    const match = /^\s*\/(?:(\S*)$|\s)/.exec(text);
    return match && (match[1] ?? '');
  }

  const behind = (text) => text.replace(/^\s*\/\S*\s*/, '');
  /** The student's own words, without the name of a skill in front. A private card gets only these. */
  const question = (text) => (find(text) ? behind(text) : text);
  /** The same, also without a part of a name that they are still typing. */
  const rest = (text) => (typed(text) === null ? question(text) : behind(text));

  function mark(index) {
    active = index;
    [...menu.children].forEach((row, i) => row.setAttribute('aria-selected', String(i === index)));
    if (menu.hidden) input.removeAttribute('aria-activedescendant');
    else input.setAttribute('aria-activedescendant', menu.children[index].id);
  }

  function option(skill, index) {
    const row = h('div', { id: `skill-${skill.en}`, className: 'skill-option' }, icon(skill.icon),
      h('span', { className: 'skill-name' }, `/${skill[state.lang]}`), ' ', h('span', { className: 'skill-does' }, skill.does[state.lang]));
    row.setAttribute('role', 'option');
    row.addEventListener('pointermove', (event) => event.pointerType === 'mouse' && active !== index && mark(index));
    row.addEventListener('click', () => pick(skill));
    return row;
  }

  /** Brings the button and the list in line with the box. The chat box calls it whenever it is painted itself. */
  function paint() {
    const name = state.lang === 'en' ? 'Skills' : '스킬';
    setText(button.lastElementChild, name);
    menu.setAttribute('aria-label', name);
    button.disabled = input.readOnly || window.Portal.active();
    const wanted = open && !button.disabled ? typed(state.draft) : null;
    const found = wanted === null ? [] : Picker.search(ALL, wanted, state.lang);
    const look = JSON.stringify([state.lang, found.map(({ en }) => en)]);
    if (look === painted) return;
    painted = look;
    shown = found;
    menu.replaceChildren(...found.map(option));
    menu.hidden = !found.length;
    button.setAttribute('aria-expanded', String(!menu.hidden));
    mark(0);
    if (!menu.hidden) menu.scrollIntoView({ block: 'nearest' });
  }

  /** Changes what stands in the box. Only the box is painted, so a press on something else on the page is not disturbed. */
  function write(text) {
    state.draft = text;
    paintComposer(words(), viewOf());
  }

  /** Closes the list. A "/" without a name goes with it, because it was there only to open it. */
  function dismiss() {
    open = false;
    write(typed(state.draft) === '' ? behind(state.draft) : state.draft);
  }

  /** Puts the name in front of what the student wrote. They can go on writing or send it as it is. */
  function pick(skill) {
    const writing = document.activeElement === input;
    input.blur(); // finishes a Korean syllable, which would come back into the box otherwise
    write(skill.open ? rest(state.draft) : `/${skill[state.lang]} ${rest(state.draft)}`);
    if (writing || !skill.open) {
      input.focus({ preventScroll: true });
      input.setSelectionRange(input.value.length, input.value.length);
    }
    skill.open?.();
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

  button.addEventListener('click', () => {
    if (!menu.hidden) return dismiss();
    open = true;
    write(`/ ${rest(state.draft)}`.trimEnd());
    // On a phone the keyboard would cover what the list is for.
    if (!matchMedia('(pointer: coarse)').matches) input.focus({ preventScroll: true });
  });
  menu.addEventListener('mousedown', (event) => event.preventDefault()); // the box keeps the focus
  document.addEventListener('pointerdown', (event) => {
    if (!menu.hidden && !form.contains(event.target)) dismiss();
  });
  input.addEventListener('input', () => { open = true; }, true);
  form.addEventListener('submit', (event) => {
    open = false;
    const skill = window.Portal.active() ? null : find(state.draft);
    if (!skill?.open || question(state.draft)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    pick(skill);
  }, true);

  return { paint, key, question };
})();
