'use strict';

/**
 * Draws the page for another audience. Every turn is rebuilt in the new voice through the path a language switch
 * takes, and the question the reader was looking at stays where it was on screen.
 */
function setMode(mode) {
  if (mode === state.mode) return;
  state.mode = mode;
  store.write('mode', mode);
  const barBottom = $('header.bar').getBoundingClientRect().bottom;
  const at = turnNodes.findIndex((nodes) => nodes.student.getBoundingClientRect().bottom > barBottom);
  const top = at < 0 ? 0 : turnNodes[at].student.getBoundingClientRect().top;
  render();
  if (at >= 0 && turnNodes[at]) window.scrollBy({ top: turnNodes[at].student.getBoundingClientRect().top - top, behavior: 'instant' });
  if ($('#recent-disclosure').open) loadRecent();
}

function paintWords(t) {
  for (const node of document.querySelectorAll('[data-t]')) setText(node, t[node.dataset.t]);
  setText($('.hero-title'), t.heroTitles[state.hero]);
  for (const node of document.querySelectorAll('[data-t-label]')) {
    const label = t[node.dataset.tLabel];
    node.setAttribute('aria-label', label);
    if (node.tagName === 'BUTTON') node.title = label;
  }
  for (const node of document.querySelectorAll('[data-t-alt]')) node.alt = t[node.dataset.tAlt];
  // The privacy page takes its language from the address.
  for (const link of document.querySelectorAll('.to-privacy')) link.hash = state.lang;
  document.title = t.title;
}

function paintFrame(view) {
  root.lang = state.lang;
  root.dataset.mode = state.mode;
  root.toggleAttribute('data-blocked', isBlocked());
  $('#developer-switch').setAttribute('aria-checked', String(state.mode === 'developer'));
  for (const button of document.querySelectorAll('[data-lang]')) {
    button.setAttribute('aria-pressed', String(button.dataset.lang === state.lang));
  }
  $('#new-question').hidden = view === 'home';
  $('#new-chat').hidden = view === 'home';
  app.dataset.task = view === 'home' ? '' : 'run';
  for (const node of document.querySelectorAll('[data-home]')) node.hidden = view !== 'home';
  $('#thread').hidden = view === 'home';
  const waitEl = $('#wait');
  if (!waitEl.hidden && view !== 'working' && view !== 'home' && uiMotion.allowed) fadeOutWait(waitEl);
  waitEl.hidden = view !== 'working';
  form.hidden = view === 'opening';
  $('#dock nav').hidden = view === 'opening';
}

let paintedView = null;

function render() {
  const t = words();
  const view = viewOf();
  paintAccount();
  paintWords(t);
  paintExamples();
  paintNotices(t);
  $('#tasks-disclosure').hidden = signedOut();
  ApplicationPlans.paint();
  NoticeWatches.paint();
  paintDates();
  paintFrame(view);
  paintProfile(t);
  paintComposer(t, view);
  paintTurns(t);
  paintWait();
  if (!window.Portal.active() && view !== paintedView && view !== 'opening') input.focus({ preventScroll: true });
  paintedView = view;
}

function showTheme() {
  applyTheme(state.theme);
  $('#theme-switch').setAttribute('aria-checked', String(state.theme === 'dark'));
}

// Keep settings live during each change. A full-page view transition would intercept a second tap.
function wireControls() {
  showTheme();
  window.addEventListener('storage', (event) => {
    if (event.key !== 'playground.theme' && event.key !== null) return;
    state.theme = store.read('theme', ['light', 'dark']) ?? 'light';
    showTheme();
  });

  document.addEventListener('click', (event) => {
    const target = event.target.closest('button');
    if (!target) return;
    if (target.dataset.example !== undefined) {
      state.draft = EXAMPLES[target.dataset.example][state.lang].ask;
      render();
      input.focus();
      input.setSelectionRange(state.draft.length, state.draft.length);
    } else if (target.dataset.noticeKey !== undefined) {
      const key = target.dataset.noticeKey;
      const item = state.notices.items.find((notice) => notice.key === key) ?? state.saved.find((notice) => notice.key === key);
      if (state.attached.some((notice) => notice.key === key)) attach(state.attached.filter((notice) => notice.key !== key));
      else if (state.attached.length >= MAX_ATTACHED) state.issue = 'tooManyNotices';
      else if (item) attach([...state.attached, structuredClone(item)]);
      render();
      input.focus();
    } else if (target.dataset.removeNotice !== undefined) {
      attach(state.attached.filter((notice) => notice.key !== target.dataset.removeNotice));
      render();
      input.focus();
    } else if (target.dataset.lang) {
      if (target.dataset.lang === state.lang) return;
      state.lang = target.dataset.lang;
      store.write('lang', state.lang);
      render();
      if ($('#recent-disclosure').open) loadRecent();
    } else if (target.id === 'theme-switch') {
      state.theme = state.theme === 'dark' ? 'light' : 'dark';
      store.write('theme', state.theme);
      showTheme();
    } else if (target.id === 'developer-switch') {
      setMode(state.mode === 'developer' ? 'student' : 'developer');
    } else if (target.id === 'thorough-switch') {
      state.thorough = !state.thorough;
      store.write('thorough', state.thorough ? 'on' : 'off');
      if (state.thorough) showThoroughHint();
      else clearThoroughHint();
      render();
    } else if (target.id === 'hint-toggle') {
      state.hintOpen = !state.hintOpen;
      if (state.hintOpen && !state.hintSeen) {
        state.hintSeen = true;
        store.write('hintSeen', '1');
      }
      render();
    } else if (target.id === 'new-question') {
      location.assign('/');
    } else if (target.id === 'retry') {
      openQuestion();
    } else if (target.id === 'stop') {
      stop();
    }
  });

  // A ring shows where the keyboard is: after a click or tap nothing lights up until Tab is pressed (app.css, `data-pointer`).
  document.addEventListener('keydown', (event) => event.key === 'Tab' && root.removeAttribute('data-pointer'), true);
  document.addEventListener('pointerdown', () => root.setAttribute('data-pointer', ''), true);
}

/** Scrolls the menu back to a section's heading if it has gone past it. */
function backToHeading(section) {
  const menu = $('#notice-panel');
  if (menu.scrollTop > section.offsetTop) menu.scrollTop = section.offsetTop;
}

// The menu's sections fold. On a wide screen each opens as the student last left it, the notices and the calendar open and
// the recent chats folded at first; on a narrow one the shortcuts share a single open panel.
const wide = matchMedia('(min-width: 960px)');
const MENU = {
  recent: { section: $('#recent-disclosure'), first: 'closed' },
  tasks: { section: $('#tasks-disclosure'), first: 'closed' },
  notices: { section: $('#notice-disclosure'), first: 'open' },
  calendar: { section: $('#calendar-disclosure'), first: 'open' },
};
function foldMenu() {
  for (const [key, { section, first }] of Object.entries(MENU)) {
    // Native disclosure groups also apply when a deadline opens the calendar from the home screen.
    if (wide.matches) section.removeAttribute('name');
    else section.name = 'campus-menu';
    section.open = wide.matches && (store.read(`menu.${key}`, ['open', 'closed']) ?? first) === 'open';
  }
}
// On a wide screen the whole menu also folds away to the side, and comes back as the student last left it.
// The button's aria-expanded is the one place this is kept: student-page.css reads it.
const menuToggle = $('#menu-toggle');
/** @type {Animation | null} */
let menuFlipAnim = null;

// On a phone all four disclosures occupy the same space. Close the previous
// body immediately and animate the shared panel once, from its visible height.
function wirePhonePanel(panel) {
  let frame, resize;
  // Capture the visible height before the notice tabs replace their list.
  panel.addEventListener('click', (event) => {
    if (wide.matches || !uiMotion.allowed || !event.target.closest('#notice-panel > details > summary, [data-notice-tab]')) return;
    if (!CSS.supports('selector(details::details-content) and (width: 1cqi)')) return;
    const height = panel.offsetHeight;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      resize?.cancel();
      if (wide.matches || !uiMotion.allowed) return;
      const target = panel.offsetHeight;
      if (target === height) return;
      // Let the height follow incoming content where possible. Other browsers need two pixel values.
      const auto = getComputedStyle(panel).getPropertyValue('interpolate-size') === 'allow-keywords';
      resize = panel.animate(
        [{ height: `${height}px`, overflow: 'clip' }, { height: auto ? 'auto' : `${target}px`, overflow: 'clip' }],
        { duration: uiMotion.regular, easing: uiMotion.glide },
      );
    });
  }, { capture: true });
  wide.addEventListener('change', () => resize?.cancel());
}

function wireSideMenu() {
  wirePhonePanel($('#notice-panel'));
  for (const [key, { section }] of Object.entries(MENU)) {
    section.addEventListener('toggle', () => {
      if (wide.matches) store.write(`menu.${key}`, section.open ? 'open' : 'closed');
      if (key === 'recent' && section.open) loadRecent();
      if (key === 'tasks' && section.open) {
        ApplicationPlans.load();
        NoticeWatches.load();
      }
      if (!section.open) backToHeading(section); // or the heading just tapped would leave at the top with the content
    });
  }
  // Sections that a load finds open are simply there. The slide is for a tap, and it would push the list below on every visit.
  const sections = Object.values(MENU).map(({ section }) => section);
  for (const section of sections) section.classList.add('keep');
  foldMenu();
  for (const section of sections) {
    section.getBoundingClientRect(); // settles the open height before the slide comes back
    section.classList.remove('keep');
  }
  wide.addEventListener('change', foldMenu);
  menuToggle.setAttribute('aria-expanded', String(store.read('menu.panel', ['open', 'closed']) !== 'closed'));
  menuToggle.addEventListener('click', () => {
    const open = menuToggle.getAttribute('aria-expanded') === 'false';
    const animate = wide.matches && uiMotion.allowed;
    const before = animate ? app.getBoundingClientRect() : null;
    menuFlipAnim?.cancel();
    menuFlipAnim = null;
    menuToggle.setAttribute('aria-expanded', String(open));
    store.write('menu.panel', open ? 'open' : 'closed');
    if (before) {
      const after = app.getBoundingClientRect();
      const dx = (before.left + before.width / 2) - (after.left + after.width / 2);
      if (Math.abs(dx) > 1) {
        const slide = app.animate(
          [{ transform: `translate3d(${dx}px, 0, 0)` }, { transform: 'translate3d(0, 0, 0)' }],
          { duration: uiMotion.enter, easing: uiMotion.glide },
        );
        menuFlipAnim = slide;
        slide.finished.catch(() => {}).finally(() => {
          if (menuFlipAnim === slide) menuFlipAnim = null;
        });
      }
    }
  });

}
