/**
 * A field that is searched, not typed: a text box with a list that opens under it. It holds one value, or several as tokens.
 *
 * @typedef {{value: string | number, ko: string, en: string, also?: string, flag?: number | null, group?: string[], detail?: string[]}} Option
 *   Names in both languages, so a search finds either. `also` is what else it is searched by, `flag` its place in
 *   flags.webp (or null for a neutral globe mark when a language has no single country flag). `group` is the heading it is listed under and `detail` the small text beside it, both [Korean, English].
 */
window.Picker = (() => {
  'use strict';

  const FLAGS_ACROSS = 14;
  const LEADS = [...'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'];
  const VOWELS = 'ㅏ ㅐ ㅑ ㅒ ㅓ ㅔ ㅕ ㅖ ㅗ ㅗㅏ ㅗㅐ ㅗㅣ ㅛ ㅜ ㅜㅓ ㅜㅔ ㅜㅣ ㅠ ㅡ ㅡㅣ ㅣ'.split(' ');
  const TAILS = ' ㄱ ㄲ ㄱㅅ ㄴ ㄴㅈ ㄴㅎ ㄷ ㄹ ㄹㄱ ㄹㅁ ㄹㅂ ㄹㅅ ㄹㅌ ㄹㅍ ㄹㅎ ㅁ ㅂ ㅂㅅ ㅅ ㅆ ㅇ ㅈ ㅊ ㅋ ㅌ ㅍ ㅎ'.split(' ');

  /**
   * The keys that type each character, one string per character. Hangul is compared key by key because a half-typed word ends
   * in a syllable the name does not have: on the way to 인도네시아 the box reads 인도넷.
   */
  const keys = (text) => [...text.replaceAll('&', ' and ').normalize('NFC').toLowerCase()].flatMap((char) => {
    const at = char.charCodeAt(0) - 0xac00;
    if (at >= 0 && at < 11172) return [LEADS[Math.floor(at / 588)] + VOWELS[Math.floor(at / 28) % 21] + TAILS[at % 28]];
    const plain = char.normalize('NFD').replace(/[^\p{L}\p{N}]/gu, '');
    return plain ? [plain] : [];
  });

  /** How well a name answers a search: 0 starts with it, 1 has it inside, 2 has its characters in order (컴공), 9 not at all. */
  function closeness(name, wanted) {
    const query = wanted.join('');
    for (let i = 0; i < name.length; i++) {
      if (name.slice(i).join('').startsWith(query)) return i ? 1 : 0;
    }
    if (wanted.length < 2 || !name[0]?.startsWith(wanted[0])) return 9;
    let next = 0;
    for (const char of name) if (next < wanted.length && char.startsWith(wanted[next])) next++;
    return next === wanted.length ? 2 : 9;
  }

  const spelled = new WeakMap();
  function rank(option, wanted, lang) {
    if (!spelled.has(option)) {
      const side = [...(option.detail ?? []), ...(option.group ?? [])];
      spelled.set(option, { names: [keys(option.ko), keys(option.en)], also: (option.also ?? '').split(' ').map(keys), side: side.map(keys) });
    }
    const { names, also, side } = spelled.get(option);
    const close = Math.min(...names.map((name, i) => closeness(name, wanted) + (i === (lang === 'en' ? 1 : 0) ? 0 : 0.5)));
    // The start of another name (US for 미국) says more than the middle of a name (Australia).
    if (also.some((name) => closeness(name, wanted) === 0)) return Math.min(close, 0.75);
    // Elsewhere in another name, and in a division or a college, only what is written there counts, after the names themselves.
    return close < 2 ? close : Math.min(close + 2, ...[...also, ...side].map((name) => (closeness(name, wanted) < 2 ? 3 : 9)));
  }

  function search(options, text, lang = 'ko') {
    const wanted = keys(text);
    if (!wanted.length) return options;
    return options.map((option) => [rank(option, wanted, lang), option]).filter(([place]) => place < 9).sort(([a], [b]) => a - b).map(([, option]) => option);
  }

  /** What a text left in the box can only mean: the option of that name, or the one option that starts with it. */
  function meant(options, text, lang) {
    const wanted = keys(text);
    if (!wanted.length) return undefined;
    const found = search(options, text, lang);
    const whole = wanted.join('');
    return found.find((option) => [option.ko, option.en].some((name) => keys(name).join('') === whole))
      ?? (found.length === 1 && rank(found[0], wanted, lang) < 1 ? found[0] : undefined);
  }

  function flag(option) {
    const node = document.createElement('span');
    node.setAttribute('aria-hidden', 'true');
    if (option.flag === null) {
      node.className = 'pick-flag pick-flag-globe';
      node.append(icon('site-oia'));
      return node;
    }
    node.className = 'pick-flag';
    node.style.setProperty('--column', option.flag % FLAGS_ACROSS);
    node.style.setProperty('--row', Math.floor(option.flag / FLAGS_ACROSS));
    return node;
  }

  let made = 0;

  /**
   * @param {{options: Option[], many?: number, own?: boolean, numeric?: boolean, sorted?: boolean, inline?: boolean, change: (value: any, how: 'picked' | 'left' | 'typing') => void}} setup
   *   `many` is how many values it holds at most, given as an array. `own` lets the student write a value that is not listed.
   *   `sorted` lists the options by name in the page's language.
   *   `inline` makes the list push what follows down instead of covering it. `how` tells a value the student chose from one
   *   that stood in the box when they left it, and from one of their own that they are still writing.
   */
  function create({ options, many = 0, own = false, numeric = false, sorted = false, inline = false, change }) {
    const id = `pick-${++made}`;
    const input = h('input', { type: 'text', id: `${id}-input`, autocomplete: 'off', spellcheck: false, enterKeyHint: 'done', maxLength: many && own ? 40 : 60 });
    if (numeric) input.inputMode = 'numeric';
    for (const [name, value] of Object.entries({ role: 'combobox', 'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': `${id}-list`, 'aria-haspopup': 'listbox' })) input.setAttribute(name, value);
    const lead = h('span', { className: 'pick-lead' });
    const box = h('div', { className: 'pick-box' }, lead, input, icon('next'));
    const glow = h('span', { className: 'pick-glow' });
    const list = h('ul', { id: `${id}-list`, className: 'pick-list' });
    list.setAttribute('role', 'listbox');
    if (many) list.setAttribute('aria-multiselectable', 'true');
    if (own) list.setAttribute('aria-owns', `${id}-own`);
    const none = h('p', { className: 'pick-none' });
    none.setAttribute('role', 'status');
    const write = h('button', { type: 'button', id: `${id}-own`, className: 'pick-own', tabIndex: -1, hidden: !own }, icon('pencil'), h('span', {}));
    const panel = h('div', { className: 'pick-panel' }, h('div', { className: 'pick-scroll' }, glow, list), none, write);
    write.setAttribute('role', 'option');
    const root = h('div', { className: `pick${inline ? ' pick-inline' : ''}` }, box, panel);
    const scroller = panel.firstElementChild;

    const rows = new Map();
    const tokens = new Map();
    let view = { value: many ? [] : null, lang: 'ko', t: null, label: '', placeholder: '', disabled: false };
    let open = false;
    let typed = null; // what is being searched for; null while the box shows the value
    let writing = false; // the student writes a value of their own
    let before = null; // the value to return to when they give that up
    let composing = false; // a Korean syllable is still being put together
    let flushing = false;
    let added = null; // the value being picked right now, the only one that animates in
    let active = null; // the option the arrow keys are on, or the write button

    const orders = {};
    const ordered = () => (sorted ? (orders[view.lang] ??= [...options].sort((a, b) => a[view.lang].localeCompare(b[view.lang], view.lang))) : options);
    const chosen = () => (many ? view.value : view.value === null ? [] : [view.value]);
    const same = (option, value) => option.value === value || option.ko === value || option.en === value;
    const find = (value) => options.find((option) => same(option, value));
    const holds = (option) => chosen().some((value) => same(option, value));
    const nameOf = (value) => find(value)?.[view.lang] ?? String(value);

    function row(option) {
      let node = rows.get(option);
      if (!node) {
        node = h('li', { id: `${id}-${rows.size}`, className: 'pick-option' }, ...(option.flag === undefined ? [] : [flag(option)]), h('span', { className: 'pick-name' }), h('small', {}), icon('check'));
        node.setAttribute('role', 'option');
        node.addEventListener('pointermove', (event) => event.pointerType === 'mouse' && active !== option && point(option, false));
        node.addEventListener('click', () => take(option));
        rows.set(option, node);
      }
      setText(node.querySelector('.pick-name'), option[view.lang]);
      const beside = [typed ? option.group : null, option.detail].filter(Boolean).map((pair) => pair[view.lang === 'ko' ? 0 : 1]);
      setText(node.querySelector('small'), beside.join(' · '));
      node.setAttribute('aria-selected', String(holds(option)));
      node.setAttribute('aria-disabled', String(Boolean(many) && view.value.length >= many && !holds(option)));
      return node;
    }

    /** Fills the list for what is typed. Rows are kept and moved, so a search never redraws the ones that stay. */
    function fill() {
      const found = search(ordered(), typed ?? '', view.lang);
      const nodes = [];
      let group = null;
      for (const option of found) {
        if (!typed && option.group && option.group[0] !== group) {
          [group] = option.group;
          const heading = h('li', { className: 'pick-group' }, option.group[view.lang === 'ko' ? 0 : 1]);
          heading.setAttribute('role', 'presentation');
          nodes.push(heading);
        }
        nodes.push(row(option));
      }
      const before = new Set(list.children);
      for (const node of nodes) node.toggleAttribute('data-new', open && typed !== null && !before.has(node));
      list.replaceChildren(...nodes);
      const canWrite = own && (!many || (Boolean(typed?.trim()) && view.value.length < many));
      write.hidden = !canWrite;
      setText(none, found.length || canWrite ? '' : view.t.pickNothing);
      setText(write.lastElementChild, typed?.trim() ? view.t.pickOwnText(typed.trim()) : view.t.pickOwn);
      scroller.style.height = `${Math.min(list.offsetHeight, 264, innerHeight * 0.36)}px`;
      return found;
    }

    function point(option, scroll = true) {
      active = option;
      const node = option === write ? write : rows.get(option);
      write.toggleAttribute('data-active', option === write);
      glow.toggleAttribute('data-on', Boolean(option) && option !== write);
      if (option && option !== write) {
        glow.style.setProperty('--top', `${node.offsetTop}px`);
        glow.style.setProperty('--height', `${node.offsetHeight}px`);
        if (scroll) node.scrollIntoView({ block: 'nearest' });
      }
      if (option) input.setAttribute('aria-activedescendant', node.id);
      else input.removeAttribute('aria-activedescendant');
    }

    /** @param {boolean} [select] Not while typing: the next letter would replace the one just typed. */
    function show(select = true) {
      if (open || writing || view.disabled) return;
      open = true;
      root.dataset.open = '';
      input.setAttribute('aria-expanded', 'true');
      if (!many && select) input.select();
      fill();
      const held = many ? null : find(view.value);
      point(held ?? null, false);
      if (held) scroller.scrollTop = rows.get(held).offsetTop - (parseFloat(scroller.style.height) - rows.get(held).offsetHeight) / 2;
      requestAnimationFrame(reveal);
    }

    /** Scrolls until the whole list shows. The keyboard of a phone takes the lower half of the screen, so there the field goes to the top. */
    function reveal() {
      if (!open) return;
      const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
      const touch = matchMedia('(pointer: coarse)').matches;
      (touch ? root : panel).scrollIntoView({ block: touch ? 'start' : 'nearest', behavior: still ? 'auto' : 'smooth' });
    }

    function hide() {
      open = false;
      typed = null;
      delete root.dataset.open;
      input.setAttribute('aria-expanded', 'false');
      point(null);
      draw();
      // What is typed next is a new search and not the end of the name in the box.
      if (!many && document.activeElement === input) input.select();
    }

    function give(value, how = 'picked') {
      view = { ...view, value };
      change(value, how);
    }

    /** Ends a half-made syllable. Otherwise the keyboard would still put it in the box, over the name that was just picked. */
    function flush() {
      if (!composing) return;
      flushing = true;
      input.blur();
      input.focus({ preventScroll: true });
      flushing = false;
      composing = false;
    }

    function take(option) {
      flush();
      if (many) {
        const rest = view.value.filter((value) => !same(option, value));
        if (rest.length === view.value.length && rest.length >= many) return;
        typed = null;
        input.value = '';
        added = option.value;
        give(rest.length < view.value.length ? rest : [...rest, option.value]);
        draw();
        added = null;
        fill();
        point(option);
        requestAnimationFrame(reveal);
        return;
      }
      added = option.value;
      give(option.value);
      hide();
      added = null;
      // Takes the phone's keyboard away. With a mouse the focus stays, so the next Tab goes on from here.
      if (matchMedia('(pointer: coarse)').matches) input.blur();
    }

    /** With something typed, that text becomes the value. With nothing typed, the box is emptied for the student to write in. */
    function writeOwn() {
      flush();
      const text = typed?.trim();
      if (many) {
        if (!text || view.value.length >= many) return;
        const value = find(text)?.value ?? text;
        if (view.value.includes(value)) return;
        typed = null;
        input.value = '';
        added = value;
        give([...view.value, value]);
        draw();
        added = null;
        fill();
        point(null);
        return;
      }
      if (text) {
        give(find(text)?.value ?? text);
        hide();
        return;
      }
      const kept = view.value !== null && !find(view.value) ? view.value : '';
      hide();
      writing = true;
      before = view.value;
      draw();
      input.value = kept;
      input.focus({ preventScroll: true });
    }

    function drawTokens() {
      for (const [value, node] of tokens) {
        if (view.value.includes(value)) continue;
        node.remove();
        tokens.delete(value);
      }
      for (const value of view.value) {
        let node = tokens.get(value);
        if (!node) {
          const option = find(value);
          node = h('button', { type: 'button', className: 'pick-token' }, ...(option?.flag === undefined ? [] : [flag(option)]), h('span', { className: 'pick-token-name' }), icon('close'));
          node.addEventListener('click', () => {
            give(view.value.filter((other) => other !== value));
            draw();
            if (open) fill();
            input.focus({ preventScroll: true });
          });
          node.toggleAttribute('data-new', value === added);
          tokens.set(value, node);
        }
        node.disabled = view.disabled;
        setText(node.querySelector('.pick-token-name'), nameOf(value));
        node.setAttribute('aria-label', view.t.pickRemove(nameOf(value)));
      }
      // One that is moved plays its entrance again and loses the focus, so those in place are left alone.
      const placed = box.getElementsByClassName('pick-token');
      view.value.forEach((value, i) => placed[i] !== tokens.get(value) && box.insertBefore(tokens.get(value), placed[i] ?? input));
    }

    function draw() {
      if (many) drawTokens();
      const option = many ? null : find(view.value);
      if (lead.dataset.value !== String(option?.flag)) {
        lead.dataset.value = String(option?.flag);
        lead.replaceChildren(...(option?.flag === undefined ? [] : [flag(option)]));
        lead.firstElementChild?.toggleAttribute('data-new', option.value === added);
      }
      if (typed === null && !writing) input.value = many || view.value === null ? '' : nameOf(view.value);
      const full = Boolean(many) && view.value.length >= many;
      input.placeholder = writing ? view.t.pickOwnHint : full ? view.t.pickFull(many) : many && view.value.length ? view.t.pickMore : view.placeholder;
      input.disabled = view.disabled;
      input.setAttribute('aria-label', view.label);
      root.toggleAttribute('data-full', full);
      root.toggleAttribute('data-writing', writing);
    }

    input.addEventListener('input', (event) => {
      event.stopPropagation(); // the search is not a change to the profile
      if (writing) {
        give(input.value.trim() ? input.value : null, 'typing');
        return;
      }
      show(false);
      typed = input.value;
      const [first] = fill();
      scroller.scrollTop = 0;
      point(typed.trim() ? first ?? (own && !write.hidden ? write : null) : null);
    });
    input.addEventListener('change', (event) => event.stopPropagation());
    input.addEventListener('compositionstart', () => { composing = true; });
    input.addEventListener('compositionend', () => { composing = false; });
    input.addEventListener('keydown', (event) => {
      if (event.isComposing) return;
      const { key } = event;
      if (key === 'Escape' && (open || writing)) {
        event.preventDefault(); // closes the list and not the window around it
        event.stopPropagation();
        if (writing) {
          writing = false;
          give(before, 'left');
        }
        hide();
      } else if (key === 'Enter') {
        if (!open && !writing) return;
        event.preventDefault();
        if (writing) leave('picked');
        else if (active === write) writeOwn();
        else if (active) take(active);
      } else if ((key === 'ArrowDown' || key === 'ArrowUp') && !writing) {
        event.preventDefault();
        if (!open) return show();
        const listed = [...search(ordered(), typed ?? '', view.lang), ...(own && !write.hidden ? [write] : [])];
        if (!listed.length) return undefined;
        const at = listed.indexOf(active);
        point(listed[key === 'ArrowDown' ? (at + 1) % listed.length : (Math.max(at, 0) - 1 + listed.length) % listed.length]);
      } else if (key === 'Backspace' && !event.repeat && many && !input.value && view.value.length) { // held down, it stops at the search
        give(view.value.slice(0, -1));
        draw();
        if (open) fill();
      }
      return undefined;
    });

    /**
     * Leaving takes what the box plainly says: a name in full, the start of only one, or a value of the student's own that
     * no option answers. An emptied box clears the value. Half a search keeps what was there.
     */
    function leave(how = 'left') {
      if (writing) {
        writing = false;
        const text = String(view.value ?? '').trim();
        give(text ? meant(options, text, view.lang)?.value ?? text : null, how);
      } else if (typed?.trim()) {
        const option = meant(options, typed, view.lang);
        if (many) {
          if (option && !holds(option) && view.value.length < many) give([...view.value, option.value], how);
          else if (own && !search(options, typed, view.lang).length && view.value.length < many && !view.value.includes(typed.trim())) give([...view.value, typed.trim()], how);
        } else if (option) give(option.value, how);
        else if (own && !search(options, typed, view.lang).length) give(typed.trim(), how);
      } else if (!many && typed !== null && view.value !== null) give(null, how);
      if (many) input.value = '';
      hide();
    }
    root.addEventListener('focusout', (event) => {
      // In a window that is only switched away from, the box stays the active element and the student comes back to it.
      if (!flushing && !root.contains(event.relatedTarget) && document.activeElement !== input && (open || writing)) leave();
    });
    scroller.addEventListener('transitionend', (event) => event.target === scroller && reveal()); // it grew back after a search
    // The list never takes the focus from the box. A finger may still scroll it.
    panel.addEventListener('mousedown', (event) => event.preventDefault());
    box.addEventListener('mousedown', (event) => event.target !== input && event.preventDefault());
    // Otherwise it would play again each time the window opens.
    for (const over of ['animationend', 'animationcancel']) box.addEventListener(over, (event) => event.target.removeAttribute('data-new'));
    write.addEventListener('click', writeOwn);
    box.addEventListener('click', (event) => {
      if (event.target.closest('.pick-token') || view.disabled) return;
      input.focus({ preventScroll: true });
      if (open && !event.target.closest('input')) leave();
      else show();
    });

    return {
      root,
      input,
      /** @param {Partial<typeof view>} next */
      paint(next) {
        const turned = next.lang !== undefined && next.lang !== view.lang;
        view = { ...view, ...next };
        draw();
        if (open && turned) fill();
      },
    };
  }

  return { create, search };
})();
