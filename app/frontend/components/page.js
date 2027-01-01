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
  $('meta[name="theme-color"]').content = theme === 'dark' ? '#20211e' : '#ffffff';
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

/** Every string goes in as a text node, so what a page or the model said never becomes markup. */
function h(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child != null));
  return node;
}

const setText = (node, text) => {
  if (node.textContent !== text) node.textContent = text;
};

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

const monthDay = (iso) => localDay(iso).toLocaleDateString(state.lang === 'ko' ? 'ko-KR' : 'en-US', { month: 'short', day: 'numeric' });

/** Resolves once every transition running on the card has ended or been replaced. With motion off there are none, so it resolves at once. */
const settled = (card) => Promise.allSettled(card.getAnimations().map((animation) => animation.finished));
