'use strict';

const store = {
  read(key, allowed) {
    try {
      const value = localStorage.getItem(`playground.${key}`);
      return allowed.includes(value) ? value : null;
    } catch {
      return null;
    }
  },
  readList(key, allowed) {
    try {
      return (localStorage.getItem(`playground.${key}`) ?? '').split(',').filter((value) => allowed.includes(value));
    } catch {
      return [];
    }
  },
  /** What `write` stored as JSON, or null when there is none or it does not parse. The caller checks its shape. */
  readJson(key) {
    try {
      return JSON.parse(localStorage.getItem(`playground.${key}`));
    } catch {
      return null;
    }
  },
  write(key, value) {
    try {
      localStorage.setItem(`playground.${key}`, value);
    } catch {}
  },
};

// Read the same millisecond values that drive the CSS. The preference can change while a page is open.
const uiMotion = (() => {
  const media = matchMedia('(prefers-reduced-motion: no-preference) and (forced-colors: none)');
  const style = getComputedStyle(document.documentElement);
  const time = (name) => parseFloat(style.getPropertyValue(name));
  return {
    media,
    get allowed() { return media.matches && typeof Element.prototype.animate === 'function'; },
    get scroll() { return media.matches ? 'smooth' : 'instant'; },
    quick: time('--quick'),
    state: time('--state'),
    regular: time('--regular'),
    enter: time('--enter'),
    ease: style.getPropertyValue('--ease').trim(),
    glide: style.getPropertyValue('--ease-enter').trim(),
    fold: style.getPropertyValue('--ease-fold').trim(),
  };
})();

/** Arrow keys, Home and End move through a menu's items. */
function walkMenu(menu) {
  menu.addEventListener('keydown', (event) => {
    const items = [...menu.querySelectorAll('[role^="menuitem"]')];
    const at = items.indexOf(document.activeElement);
    const to = { ArrowDown: (at + 1) % items.length, ArrowUp: (at - 1 + items.length) % items.length, Home: 0, End: items.length - 1 }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    items[to].focus();
  });
}

// ───────────────────────────────────────────── drawing

const $ = (selector) => document.querySelector(selector);
const root = document.documentElement;
// The head loads this script after the styles, before the body can flash in the wrong theme.
function applyTheme(theme) {
  root.dataset.theme = theme;
  $('meta[name="theme-color"]').content = theme === 'dark' ? '#16171b' : '#ffffff';
}
applyTheme(store.read('theme', ['light', 'dark']) ?? 'light');

const SVG = 'http://www.w3.org/2000/svg';
const icon = (name) => {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(SVG, 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
};

/** Puts another picture into an icon. Written again, even the same one makes the browser build the icon anew. */
function setIcon(node, name) {
  const use = node.querySelector('use'), href = `#${name}`;
  if (use.getAttribute('href') !== href) use.setAttribute('href', href);
}

/** Every string goes in as a text node, so what a page or the model said never becomes markup. */
function h(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child != null));
  return node;
}

/** A name that leads out of the app, and the arrow that says so. The class keeps the arrow beside the last word (app.css). */
const outward = (...name) => [h('span', { className: 'out' }, ...name), icon('external')];

const setText = (node, text) => {
  if (node.textContent !== text) node.textContent = text;
};

/** Puts new parts into a place, unless it says the same already. So a button in it keeps the focus, and a screen reader says nothing twice. */
function fill(place, ...parts) {
  const fresh = h('div', {}, ...parts);
  if (place.textContent !== fresh.textContent) place.replaceChildren(...fresh.childNodes);
}

/** What stands in the place of a list that has nothing to show: a sign, what is so, after a line break in `text` what to do, and the button that does it. */
function instead(sign, text, act = null) {
  const [what, then] = text.split('\n');
  return [icon(sign), h('strong', {}, what), then ? ` ${then}` : null, act];
}

/** Asks once more for what did not come. The button goes with its message, so the keyboard goes on at the head of the section or the window. */
const retryButton = (act, look = '') => h('button', {
  type: 'button', className: look,
  onclick: ({ target }) => {
    target.closest('details, dialog').querySelector('summary, .window-head button').focus({ preventScroll: true });
    act();
  },
}, words().retry);

function duration(lang, total) {
  const seconds = Math.round(total);
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (lang === 'ko') return minutes ? `${minutes}분 ${rest}초` : `${rest}초`;
  return minutes ? `${minutes}m ${rest}s` : `${rest}s`;
}

const clock = (ms) => {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
};

const DAY_MS = 24 * 60 * 60 * 1000;
const localDay = (iso) => {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
};

const dayFormats = new Map();
/**
 * A day in the words of a language. The browser needs far longer to make a format than to use it, so each is made once. It reads the
 * day as UTC. In the time zone it was made in, it would be a day off after the student's computer moves to another one.
 */
function dayText(lang, date, options) {
  const key = lang + JSON.stringify(options);
  if (!dayFormats.has(key)) dayFormats.set(key, new Intl.DateTimeFormat(lang === 'ko' ? 'ko-KR' : 'en-US', { ...options, timeZone: 'UTC' }));
  return dayFormats.get(key).format(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
}

const monthDay = (iso) => dayText(state.lang, localDay(iso), { month: 'short', day: 'numeric' });

/** Resolves once every transition running on the card has ended or been replaced. With motion off there are none, so it resolves at once. */
const settled = (card) => Promise.allSettled(card.getAnimations().map((animation) => animation.finished));
