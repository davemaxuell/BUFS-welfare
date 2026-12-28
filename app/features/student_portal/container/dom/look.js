// What a person would see in the content area, in reading order: lines of text
// and the controls among them. Describes the page only. Which controls may be
// used, and what text may leave the browser, is decided by the caller.
({ visible, label, signedOut, own, face }) => ({ path, panels, columns = [], whole, form, open, typed, pick, option }) => {
  if (location.origin !== 'https://m.bufs.ac.kr' || signedOut() ||
      location.pathname.toLowerCase() !== path.toLowerCase()) return null;
  const tidy = s => (s || '').normalize('NFC').replace(/\s+/g, ' ').trim();
  const chrome = 'nav,header,footer,aside,[role=navigation],[contenteditable],script,style,template,svg';
  const lines = [], controls = [], found = [];
  let text = '', panel = '';
  const lettered = s => /[\p{L}\p{N}]/u.test(s || '');
  const flow = el => getComputedStyle(el).display;
  const inline = el => flow(el).startsWith('inline');
  const flush = () => { if (tidy(text)) lines.push(tidy(text)); text = ''; };

  function target(el) {
    const href = el.getAttribute('href') || '';
    const id = el.getAttribute('aria-controls') || (href.startsWith('#') && decodeURIComponent(href.slice(1))) ||
      (el.dataset.target || el.dataset.bsTarget || '').replace(/^#/, '');
    return id ? document.getElementById(id) : null;
  }

  function caption(el) {
    const own = [...(el.labels || [])].map(label).join(' ') || el.title || el.getAttribute('aria-label') || el.placeholder;
    const cell = el.closest('td')?.previousElementSibling;
    return tidy(own || (cell && label(cell)) || el.previousElementSibling && label(el.previousElementSibling) ||
      (el.id || '').replace(/^.*_(ddl|txt)?/, ''));
  }

  // Tick boxes exist only on a page the student may have asked to fill in. Radio buttons
  // are also a filter on a lookup page, such as which of several dormitories it shows.
  // A styled one is often invisible itself, with a visible label in its place.
  const mark = el => (open && el.matches('input[type=radio]')) || (form && el.matches('input[type=checkbox]'));
  const seen = el => visible(el) || (mark(el) && [...el.labels].some(visible)) || (form && (faces.has(el) || drawn(el)));

  // What follows is for a form the student asked for help with. A lookup page is read as before.
  // The drop-downs a page hides behind a box of its own, and those boxes. The box says nothing more.
  const faces = new Map(), covers = new Set();
  // A tick box that is only see-through, or whose surrounding box can be pressed, is drawn by that box.
  function drawn(el) {
    const box = el.parentElement;
    if (!mark(el) || el.labels.length || !box || !visible(box) || box.querySelectorAll(PLACE).length > 1) return false;
    return (el.checkVisibility({ checkVisibilityCSS: true }) && !el.closest('[hidden],[inert],[aria-hidden=true]')) ||
      getComputedStyle(box).cursor === 'pointer';
  }
  // Where something can be put in. A rich text editor is one place, however much is drawn around it.
  const TYPED = 'input:not([type=hidden],[type=button],[type=submit],[type=image],[type=reset]),select,textarea';
  const EDITOR = '[contenteditable]:not([contenteditable=false])', PLACE = TYPED + ',' + EDITOR;
  const written = el => form && ((el.isContentEditable && !el.parentElement?.isContentEditable) ||
    (el.tagName === 'BODY' && el.ownerDocument.designMode === 'on'));
  const holds = node => node.nodeType === Node.ELEMENT_NODE && [node, ...node.querySelectorAll(PLACE)].some(el => el.matches(PLACE) && seen(el));

  // The document of a frame when the frame is a part of the form: an editor, or places of its own.
  function inside(el) {
    if (!form || el.tagName !== 'IFRAME' || !visible(el)) return null;
    let doc = null;
    try { doc = el.contentDocument; } catch { return null; }
    const body = doc?.body;
    if (!body) return null;
    return written(body) || [...body.querySelectorAll(PLACE)].some(seen) || [...body.querySelectorAll('iframe')].some(inside) ? body : null;
  }
  // An editor often comes as a frame of its own with many tools around it. Only the place to write matters then.
  function sole(body) {
    if (written(body)) return body;
    const all = [body, ...framed(body)].flatMap(part => [...(written(part) ? [part] : []), ...[...part.querySelectorAll(PLACE)].filter(seen)]);
    return all.length === 1 && written(all[0]) ? all[0] : null;
  }
  // Where such an editor stands on the page.
  function outside(el) {
    for (let doc = el.ownerDocument; doc !== document; doc = doc.defaultView.frameElement.ownerDocument) if (sole(doc.body)) el = doc.defaultView.frameElement;
    return el;
  }
  const framed = part => [...part.querySelectorAll('iframe')].map(inside).filter(Boolean).flatMap(body => [body, ...framed(body)]);

  // The words around a place, without the names of buttons.
  function around(node) {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE || node.matches(chrome + ',button,a,[role=button],i') || beyond(node)) return '';
    return ' ' + label(node) + ' ';
  }
  const trimmed = s => tidy(s).replace(/^[^\p{L}\p{N}(]+|[^\p{L}\p{N})%]+$/gu, '');

  // What stands before a place, in its own line or in the block above it.
  function lead(el) {
    for (let node = el, up = 0; node && up < 5 && !node.matches('td,th,body,form,#content,main,[role=main]'); node = node.parentElement, up++) {
      let words = '';
      for (let p = node.previousSibling; p; p = p.previousSibling) {
        if (holds(p)) {
          if (lettered(words)) break;
          // Places side by side, such as a beginning and an end, share one name.
          const last = (up === 0 || inline(p)) && [p, ...p.querySelectorAll(PLACE)].filter(n => n.matches(PLACE) && seen(n)).at(-1);
          return last ? asked(last, false) : '';
        }
        words = around(p) + words;
        if (lettered(words) && p.nodeType === Node.ELEMENT_NODE && (p.tagName === 'BR' || !inline(p))) break;
      }
      if (lettered(words)) return trimmed(words).slice(-80);
    }
    return '';
  }

  // Which of several places in one cell this is, by the words before it, or by the unit after it.
  function part(el, box) {
    const all = [...box.querySelectorAll(PLACE)].filter(n => seen(n) && !(n.matches('[type=radio],[type=checkbox]')));
    if (all.length < 2) return '';
    const words = [];
    let open = '';
    (function read(node) {
      if (all.includes(node)) { words.push(open); open = ''; return; }
      if (node !== box && (node.nodeType === Node.TEXT_NODE || (node.nodeType === Node.ELEMENT_NODE && !holds(node)))) { open += around(node); return; }
      for (const child of node.childNodes) read(child);
    })(box);
    words.push(open);
    const at = all.indexOf(el);
    if (lettered(words[0])) return trimmed(words[at] || '').slice(-40);
    const unit = trimmed(words[at + 1] || '');
    return unit.length <= 12 ? unit : '';
  }

  // Whether the places of a cell stand in several blocks of it.
  function spread(cell) {
    const block = el => { let box = el.parentElement; while (box !== cell && inline(box)) box = box.parentElement; return box; };
    return new Set([...cell.querySelectorAll(PLACE)].filter(seen).map(block)).size > 1;
  }

  // The name of a place in a form. The words of the page come before an example shown in the place itself.
  function asked(el, alone = true) {
    const named = (el.getAttribute('aria-labelledby') || '').split(/\s+/).map(id => id && el.ownerDocument.getElementById(id)).filter(Boolean);
    // The title of a frame names the editor in it, not what the student writes there.
    const own = el.tagName === 'IFRAME' ? '' : [...(el.labels || [])].map(label).join(' ') || el.getAttribute('aria-label') || named.map(label).join(' ') || el.title;
    if (lettered(own)) return tidy(own);
    const cell = el.closest('td,th'), row = cell?.parentElement;
    let name = '';
    if (cell) {
      const left = cell.previousElementSibling, column = headed(el);
      if (left?.tagName !== 'TH' && spread(cell)) {
        // This cell only arranges the page. What stands beside it is something else.
      } else if (column && left?.tagName !== 'TH') {
        const first = [...new Set(grid(cell.closest('table'))[row.rowIndex])].filter(c => c && !holds(c)).map(label);
        name = [(first.find(w => /\p{L}/u.test(w)) || first.find(lettered) || '').slice(0, 40), column].filter(Boolean).join(' · ');
      } else {
        name = left && lettered(label(left)) && !holds(left) ? label(left) : '';
        // A caption beside several rows, such as a first and a second choice, belongs to the name of each.
        const line = grid(cell.closest('table'))[row.rowIndex], over = name && line[line.indexOf(left) - 1];
        if (over && over.tagName === 'TH' && over.rowSpan > 1) name = `${label(over)} › ${name}`;
        if (!name) {
          const above = [...cell.closest('table').rows][row.rowIndex - 1];
          const top = above?.cells.length === row.cells.length && above.cells[cell.cellIndex];
          if (top && !holds(top)) name = label(top);
        }
        if (!name && left && holds(left)) {
          const last = [left, ...left.querySelectorAll(PLACE)].filter(n => n.matches(PLACE) && seen(n) && n !== el).at(-1);
          if (last) name = asked(last, alone);
        }
      }
      // Beside the name of its row, a place under a heading is told apart from the others by that heading.
      if (name && column && column !== name && left?.tagName === 'TH' && [...row.cells].filter(holds).length > 1) name = `${name} · ${column}`;
      const which = part(el, cell);
      if (which && which !== name) name = name ? `${name} · ${which}` : which;
    }
    name ||= lead(el);
    return tidy(name || (alone && (el.placeholder || (el.id || '').replace(/^.*_(ddl|txt)?/, ''))) || '');
  }

  // A star drawn by the style of the page says the same as one that is written.
  function needed(el, name) {
    if (/[*＊]|필수/.test(name)) return name;
    const star = n => n && [n, ...n.children].some(e => ['::before', '::after'].some(at => /[*＊]/.test(getComputedStyle(e, at).content)));
    const must = el.required || el.getAttribute('aria-required') === 'true' || [...(el.labels || [])].some(star) || star(el.closest('td')?.previousElementSibling);
    return must ? `${name} (필수)` : name;
  }

  // A place that cannot be typed into, but opens a calendar that the page tied to it.
  function dated(el) {
    if (!el.readOnly || el.disabled) return false;
    const jq = el.ownerDocument.defaultView?.jQuery;
    const tied = node => node && jq?.hasData?.(node) && Object.entries(jq.data(node)).some(([key, tool]) => tool && typeof tool === 'object' && /date|calendar/i.test(key));
    return !!el._flatpickr || !!tied(el) || !!(tied(el.parentElement) && el.parentElement.querySelectorAll(PLACE).length === 1);
  }

  // Whether something stands in a place that nobody told the assistant. What it is stays on the page.
  const taken = el => {
    const now = el.value ?? tidy(el.innerText);
    return !!now && !typed.includes(now) && !(/^(19|20)\d\d$/.test(now) && el.type !== 'tel') && !el.matches('[type=range],[type=color]');
  };
  const stuck = el => el.matches(':disabled') || getComputedStyle(el).pointerEvents === 'none';
  const NO = '(선택할 수 없음)', TICK = ['선택 안 함', '선택함'];

  function dropdown(el) {
    const name = needed(el, asked(el)), locked = faces.has(el) ? el.matches(':disabled') : stuck(el);
    const gone = o => getComputedStyle(o).display === 'none';
    const all = [...el.options];
    const group = o => o.parentElement.tagName === 'OPTGROUP' ? o.parentElement : null;
    const text = o => tidy([group(o)?.label, tidy(o.text)].filter(Boolean).join(' › ') + (o.disabled || group(o)?.disabled || gone(o) ? ' ' + NO : ''));
    if (el.multiple && all.length <= 20) {
      // Several of these can hold at once, so each one is a choice of its own.
      return { kind: 'choice', each: all.map(o => ({ el: o, item: { kind: 'choice', label: tidy(`${name} · ${text(o)}`), options: TICK, selected: Number(o.selected), locked: locked || o.disabled } })) };
    }
    const whole = { kind: 'choice', label: name, selected: el.selectedIndex, options: all.slice(0, SIZE).map(text), locked };
    // An entry without a value is the list's own way to say that nothing is chosen.
    const at = all.findIndex(o => !o.value), blank = at >= 0 && at < SIZE ? { blank: at } : {};
    if (all.length <= SIZE) return { ...whole, ...blank };
    // A list longer than one control can hold, such as all countries.
    const cuts = Math.min(Math.ceil(all.length / SIZE), 5);
    return { kind: 'choice', each: Array.from({ length: cuts }, (_, i) => {
      const now = el.selectedIndex - i * SIZE;
      return { el, item: { ...whole, label: `${name} (${i + 1}/${cuts})`, options: all.slice(i * SIZE, (i + 1) * SIZE).map(text),
        selected: now >= 0 && now < SIZE ? now : -1, from: i * SIZE, ...(i ? {} : blank) } };
    }) };
  }
  const SIZE = 120;

  // Radio buttons that stand in rows of a list are told apart by the words of their rows.
  function rows(group, names) {
    if (new Set(names).size === names.length && names.every(lettered)) return names;
    const lines = group.map(r => { const row = r.closest('tr'); return row ? tidy([...row.cells].filter(c => !holds(c)).map(label).filter(Boolean).join(' · ')) : ''; });
    return new Set(lines).size === lines.length && lines.every(Boolean) ? lines : names;
  }

  // The cells of a table by row and column, where one that reaches further stands in each of its places.
  const grids = new Map();
  function grid(table) {
    if (grids.has(table)) return grids.get(table);
    const all = [...table.rows].map(() => []);
    [...table.rows].forEach((row, y) => {
      let x = 0;
      for (const c of row.cells) {
        while (all[y][x]) x++;
        const end = c.rowSpan ? Math.min(y + c.rowSpan, all.length) : all.length;
        for (let down = y; down < end; down++) for (let i = 0; i < c.colSpan; i++) all[down][x + i] = c;
      }
    });
    grids.set(table, all);
    return all;
  }
  function headed(el) {
    const cell = el.closest('td'), table = cell?.closest('table');
    if (!table) return '';
    const all = grid(table), row = all[cell.parentElement.rowIndex];
    const above = all.slice(0, cell.parentElement.rowIndex).findLast(r => r.length === row.length && new Set(r).size > 1 && r.every(c => c?.tagName === 'TH'));
    return above ? label(above[row.indexOf(cell)]) : '';
  }

  // The words right after a place.
  function beside(el) {
    let next = (form && !visible(el) && drawn(el) ? el.parentElement : el).nextSibling;
    while (next?.nodeType === Node.TEXT_NODE && !next.data.trim()) next = next.nextSibling;
    if (next?.nodeType === Node.TEXT_NODE) return next.data;
    const words = next?.matches?.('label,span') || (form && next?.nodeType === Node.ELEMENT_NODE &&
      !next.matches(`a[href],${PLACE}`) && !next.querySelector(PLACE) && getComputedStyle(next).display === 'inline');
    return words ? label(next) : '';
  }

  // These places take a value in one form only, so their name says which.
  const FORMATS = { date: 'YYYY-MM-DD', month: 'YYYY-MM', time: 'HH:MM', 'datetime-local': 'YYYY-MM-DDTHH:MM' };

  // What kind of value a place of a form takes, so that the student can be shown the same kind of place.
  function shape(el, day) {
    const type = el.matches('textarea') ? 'long' : day ? 'date' : el.matches('[type=number]') || FORMATS[el.type] ? el.type : '';
    return { ...(type ? { type } : {}), ...(el.maxLength > 0 ? { size: el.maxLength } : {}) };
  }

  const named = el => tidy([...el.labels].map(label).join(' ') || el.getAttribute('aria-label') || beside(el) || headed(el));

  // What a group of radio buttons asks: its legend, or the rest of the row it is drawn in.
  function asks(group) {
    const set = group[0].closest('fieldset,[role=radiogroup]'), legend = set?.querySelector('legend');
    const title = set && (set.getAttribute('aria-label') || (legend && label(legend)));
    if (title) return tidy(title);
    let box = group[0].parentElement;
    while (!group.every(el => box.contains(el))) box = box.parentElement;
    for (let row = box.closest('tr'); row; row = row.parentElement.closest('tr')) {
      const cells = [...row.cells], own = c => group.some(el => c.contains(el)), other = c => !own(c) && c.querySelector(PLACE);
      const name = list => list.filter(c => !own(c)).map(label).filter(Boolean).join(' · ');
      // In a form, what stands before the last place in the row or after the next one belongs to another question.
      const at = cells.findIndex(own), next = cells.findIndex((c, i) => i > at && other(c));
      const near = form ? cells.slice(cells.slice(0, at).findLastIndex(other) + 1, next < 0 ? cells.length : next) : [];
      const lead = name(near.slice(0, near.findIndex(own)));
      // A row that opens with a place has the words after each one.
      const opens = form && !name(cells.slice(0, cells.findIndex(c => c.querySelector(PLACE))));
      const rest = opens ? name(near.slice(near.findLastIndex(own) + 1)) : '';
      // A number alone, as in a numbered list, does not say what is asked.
      const words = rest || (/\p{L}/u.test(lead) ? lead : name(near) || name(cells));
      if (words) return tidy(words);
    }
    // Buttons in several rows share the caption that reaches down beside them.
    const start = form && group[0].closest('td')?.previousElementSibling;
    return start && start.rowSpan > 1 && !holds(start) ? label(start) : '';
  }

  // Ticks without a label of their own take turns with words, in one line or in the cells of a row. When the line starts with a tick,
  // the words after each one are its own, and when it ends with a tick, the words before. With words at both ends nobody can tell
  // from the outside. Each tick is then named by the line as it stands, with its own place in it.
  function turns(el, group) {
    const cell = el.closest('td'), row = cell && !lettered(label(cell)) && cell.parentElement;
    let box = el.parentElement;
    while (inline(box) && !box.matches('td,th')) box = box.parentElement;
    const parts = [];
    (function read(node) {
      if (node.nodeType === Node.TEXT_NODE) return void parts.push(node.data);
      if (node.nodeType !== Node.ELEMENT_NODE || node.matches(chrome) || !seen(node)) return;
      if (mark(node)) return void parts.push(node);
      if (node.matches(PLACE)) return void parts.push(' [입력칸] ');
      const apart = node !== box && !row && (node.tagName === 'BR' || !inline(node));
      if (apart) parts.push(null);
      for (const child of node.childNodes) read(child);
      parts.push(apart ? null : inline(node) ? '' : ' ');
    })(row || box);
    const at = parts.indexOf(el), end = parts.indexOf(null, at);
    const ticks = [], words = [''];
    for (const part of parts.slice(parts.lastIndexOf(null, at) + 1, end < 0 ? parts.length : end)) {
      if (typeof part === 'string') words[words.length - 1] += part;
      else { ticks.push(part); words.push(''); }
    }
    if (ticks.length < 2 || ticks.some(t => t.labels.length || t.getAttribute('aria-label')) || !words.slice(1, -1).every(lettered)) return '';
    const i = ticks.indexOf(el);
    if (!lettered(words[0])) return tidy(words[i + 1]);
    if (!lettered(words.at(-1))) return tidy(words[i]);
    // In a line of its own, what stands first is the question. Beside a caption it can be the words of the first tick.
    if (!row && !lettered(asks(group))) return tidy(words[i + 1]);
    return tidy(words.map((w, n) => (n ? (n - 1 === i ? ' [이 칸] ' : ' □ ') : '') + w).join(''));
  }

  function marked(el) {
    if (el.type === 'checkbox') {
      const name = turns(el, [el]) || named(el) || asks([el]);
      return { kind: 'choice', label: name && needed(el, name), options: TICK, selected: Number(el.checked), locked: el.matches(':disabled'), quiet: true };
    }
    const group = [...el.ownerDocument.querySelectorAll('input[type=radio]')]
      .filter(r => (r === el || (r.name && r.name === el.name && r.form === el.form)) && seen(r)).slice(0, 120);
    if (group[0] !== el) return { kind: 'other' };
    if (form) {
      const names = group.map(r => turns(r, group) || named(r) || tidy(r.value)), told = rows(group, names);
      const cell = el.closest('td');
      const title = (cell && cell.previousElementSibling?.tagName !== 'TH' && spread(cell) && !group.some(r => !cell.contains(r)) && lead(el)) ||
        asks(group) || (told !== names && headed(el)) || lead(el);
      return { kind: 'choice', label: title && needed(el, title), options: told.map((name, i) => group[i].matches(':disabled') ? `${name} ${NO}` : name),
        selected: group.findIndex(r => r.checked), locked: group.every(r => r.matches(':disabled')), quiet: true, answer: true, group };
    }
    return { kind: 'choice', label: asks(group), options: group.map(r => named(r) || tidy(r.value)),
      selected: group.findIndex(r => r.checked), locked: group.every(r => r.matches(':disabled')), quiet: true, group };
  }

  function describe(el) {
    if (mark(el)) return marked(el);
    if (written(el)) {
      const now = tidy(el.innerText);
      return { kind: 'field', label: asked(outside(el)), locked: false, answer: true, filled: taken(el), type: 'long', ...(now && typed.includes(now) ? { value: now } : {}) };
    }
    if (form && el.matches('select')) return dropdown(el);
    if (el.matches('select')) {
      return { kind: 'choice', label: caption(el), selected: el.selectedIndex,
        options: [...el.options].slice(0, 120).map(o => tidy(o.text)), locked: el.matches(':disabled') };
    }
    if (el.matches('input,textarea')) {
      if (el.matches('[type=submit],[type=button],[type=image]')) {
        return { kind: 'button', label: tidy(el.type === 'image' ? el.alt || el.title : el.value), locked: el.matches(':disabled') };
      }
      if (el.type === 'file') return { kind: 'other', says: el.files.length ? '[파일 첨부됨]' : '[파일 첨부]' };
      const day = form && dated(el);
      const format = day ? FORMATS.date : el.matches('input') && (FORMATS[el.type] || (form && el.type === 'range' && `${el.min || 0}-${el.max || 100}`));
      const typing = 'textarea,' + ['text', 'search', 'number', ...(form ? ['tel', 'email', 'url'] : [])].map(t => `[type=${t}]`) + ',input:not([type])';
      if (!format && !el.matches(typing)) return { kind: 'other' };
      // A plain year says which period the page shows. No other field value is ever read, except the assistant's own words.
      return { kind: 'field', label: (form ? needed(el, asked(el)) : caption(el)) + (format ? ` (${format})` : ''), locked: el.matches(':disabled') || (el.readOnly && !day),
        ...(form ? { filled: taken(el), ...(el.matches('textarea') ? { answer: true } : {}), ...(day ? { day } : {}), ...shape(el, day) } : {}),
        ...((/^(19|20)\d\d$/.test(el.value) && el.type !== 'tel') || (form && el.value && typed.includes(el.value)) ? { value: el.value } : {}) };
    }
    // An arrow or an icon alone says nothing. Its spoken name does.
    const words = tidy(label(el));
    const name = /[\p{L}\p{N}]/u.test(words) ? words : tidy(el.getAttribute('aria-label') || el.title) || words;
    const locked = el.matches(':disabled,[aria-disabled=true]');
    const panel = target(el);
    if (el.matches('[data-toggle=tab],[data-toggle=pill],[data-toggle=collapse],[data-bs-toggle=tab],[aria-controls]') && panel) {
      return { kind: 'tab', label: name, active: visible(panel), locked };
    }
    if (el.matches('button,[role=button]')) return { kind: 'button', label: name, locked };
    if (!el.matches('a[href],a[onclick]')) return null;
    const href = el.getAttribute('href') || '';
    if (!href || /^(#|javascript:)/i.test(href)) return { kind: 'button', label: name, locked };
    return { kind: el.hasAttribute('download') ? 'file' : 'link', label: name, href: el.href, locked };
  }

  function record(el, item, row = '') {
    if (item.each) { for (const one of item.each) record(one.el, one.item, row); return; }
    // In a form a place without a name is still a place.
    if (item.kind === 'other' || !(item.label || item.kind === 'choice' || (form && item.kind === 'field'))) return;
    // Inside an approved panel, a control that folds part of it open belongs to that panel.
    if (item.kind === 'tab' && panel) {
      if (!panel.el.contains(target(el))) return;
      row = panel.label;
    }
    // The same tab can be drawn twice for small and large screens.
    if (item.kind === 'tab' && controls.some(c => c.kind === 'tab' && c.label === item.label)) return;
    const { quiet, group, ...shown } = item;
    if (form && el.ownerDocument !== document) shown.framed = true;
    // A question often stands in the text just before its rating buttons.
    if (quiet && !shown.label) shown.label = (tidy(text) || lines.at(-1) || '').replace(/^# /, '');
    controls.push({ ...shown, ...(row ? { row } : {}), at: lines.length });
    found.push(group || el);
  }

  // A link reads as its words. A place to type or choose is named, so that it is not taken for a blank.
  const spoken = item => item.says ? item.says : item.quiet ? '' : item.kind === 'link' ? item.label : item.kind === 'field' || item.kind === 'choice' ? (item.filled ? '[이미 적힌 칸]' : '[입력칸]') : '';
  // The box in place of a drop-down says nothing more, and the tools of an editor are no controls of the form.
  const beyond = node => form && (covers.has(node) || (node.matches('[role=toolbar]') && !!node.parentElement?.querySelector(EDITOR)));

  // Text of one table cell. Its controls are kept with the row they belong to.
  function cell(node, held) {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE || (node.matches(chrome) && !written(node)) || !seen(node) || beyond(node)) return '';
    const frame = inside(node);
    if (frame) return sole(frame) ? cell(sole(frame), held) : [...frame.childNodes].map(n => cell(n, held)).join('');
    const item = describe(node);
    if (item) { held.push([node, item]); return ' ' + spoken(item) + ' '; }
    if (node.matches('i,[class*=material-]')) return '';
    return [...node.childNodes].map(n => cell(n, held)).join('') + (flow(node) === 'inline' ? '' : ' ');
  }

  function table(el) {
    let fields = [];
    // Cells that reach down over several rows, by column. Each of those rows says them again.
    const spans = [];
    if (el.caption) { walk(el.caption); flush(); }
    for (const row of el.rows) {
      if (!visible(row)) { for (const s of spans) if (s?.left) s.left--; continue; }
      const held = [], cells = [];
      let column = 0;
      const repeat = () => {
        for (let s; (s = spans[column])?.left; column += s.width) { s.left--; cells.push({ value: s.value, head: s.head, repeated: true }); }
      };
      const own = [...row.cells].filter(c => c.checkVisibility({ checkVisibilityCSS: true }));
      for (const c of own) {
        repeat();
        const count = held.length;
        // Most cells are plain text. Only the others need a closer look.
        const value = tidy(c.childElementCount ? cell(c, held) : c.textContent);
        const head = c.tagName === 'TH';
        cells.push({ value, head, occupied: held.length > count });
        if (c.rowSpan > 1) spans[column] = { value: value.length > 80 ? '' : value, head, left: c.rowSpan - 1, width: c.colSpan };
        column += c.colSpan;
      }
      repeat();
      const values = cells.map(c => c.value);
      const plain = own.every(c => c.colSpan === 1);
      if (cells.length > 1 && cells.every(c => c.head)) {
        fields = plain ? values : [];
        // A tick in a heading ticks every row, so it is left out. A place to type there is a place like any other.
        if (form) for (const [node, item] of held) if (item.kind === 'field' || (item.kind === 'choice' && !item.quiet)) record(node, item, values.join(' | '));
        lines.push(values.join(' | '));
        continue;
      }
      const named = plain && fields.length === values.length;
      // Where only some columns may be read, a cell counts only under one of their headings.
      // A message that fills its row alone stays.
      if (columns.length && (cells.length > 1 || row.querySelector('table'))) {
        values.forEach((_, i) => { if (!named || !columns.includes(tidy(fields[i].split('(')[0]))) values[i] = ''; });
      }
      // A heading cell right after another one names a part of it.
      if (!named) for (let i = cells.length - 1; i > 0; i--) {
        if (!(cells[i].head && cells[i - 1].head && values[i] && values[i - 1])) continue;
        values[i - 1] += ' › ' + values[i];
        values.splice(i, 1); cells.splice(i, 1);
      }
      // Beside a caption in the same row, a blank cell is a fact and keeps its place.
      const blank = i => !named && i && values[i - 1] && !cells[i].occupied && !cells[i].repeated;
      const line = tidy(values.map((v, i) => v ? (named && fields[i] ? fields[i] + (cells[i].head ? ' › ' : ' ') + v : v) : blank(i) ? '(빈칸)' : '').filter(Boolean).join(' · '));
      for (const [node, item] of held) record(node, item, line);
      if (line) lines.push(line);
    }
  }

  // A caption and its value drawn as separate boxes read as one fact. A value
  // that is still blank matters too, because the result may not be posted yet.
  function pair(el) {
    const parts = [...el.children].filter(visible);
    const simple = node => [...node.querySelectorAll('*')].every(n => n.matches('span,br,strong,b,em,i,u,small,font,label,sup,sub'));
    if (parts.length < 2 || parts.length > 4 || tidy(el.textContent).length > 160 || el.matches('ul,ol,tr') ||
        el.querySelector('table,a,button,input,select,textarea,iframe,img') || !parts.every(simple) ||
        (form && holds(el)) || parts.some(p => /^H[1-6]$/.test(p.tagName) || inline(p))) return '';
    if ([...el.childNodes].some(n => n.nodeType === Node.TEXT_NODE && n.data.trim())) return '';
    const values = parts.map(p => tidy(label(p)));
    return values[0] ? values.map(v => v || '(빈칸)').join(' · ') : '';
  }

  function walk(node) {
    if (node.nodeType === Node.TEXT_NODE) { text += node.data; return; }
    if (node.nodeType !== Node.ELEMENT_NODE || (node.matches(chrome) && !written(node)) || !seen(node) || beyond(node)) return;
    const frame = inside(node);
    if (frame) return walk(sole(frame) || frame);
    if (node.matches('i,[class*=material-icons]')) return;
    if (node.tagName === 'BR') return flush();
    const item = describe(node);
    if (item) {
      text += ' ' + spoken(item) + ' ';
      return record(node, item);
    }
    if (node.tagName === 'TABLE') { flush(); return table(node); }
    if (/^H[1-6]$/.test(node.tagName)) {
      flush();
      // A download link or a button often stands inside the heading it belongs to.
      const held = [];
      for (const child of node.childNodes) cell(child, held);
      for (const [el, item] of held) record(el, item);
      if (label(node)) lines.push('# ' + label(node));
      return;
    }
    const within = inline(node);
    if (!within) flush();
    const fact = within ? '' : pair(node);
    if (fact) lines.push(fact);
    else for (const child of node.childNodes) walk(child);
    if (!within) flush();
    // A bold caption often touches the value that follows it.
    else if (node.matches('strong,b,label') || flow(node) !== 'inline') text += ' ';
  }

  const root = document.querySelector('#content,main,[role=main]') || document.body;
  // A window drawn over the page often stands outside its content.
  const over = form && !whole && !panels.length ? [...document.querySelectorAll('dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true],.modal')]
    .filter((el, _, all) => visible(el) && !root.contains(el) && !el.contains(root) && !all.some(o => o !== el && o.contains(el) && visible(o))) : [];
  const parts = [root, ...over];
  if (form) {
    for (const el of [...parts, ...parts.flatMap(framed)].flatMap(p => [...p.querySelectorAll('select')])) {
      const box = face(el);
      if (box && !covers.has(box)) { faces.set(el, box); covers.add(box); }
    }
  }
  if (panels.length) {
    // Only the named panels of this page may be read. Nothing around them is described.
    for (const el of root.querySelectorAll('a,button')) {
      const item = visible(el) && describe(el);
      if (item && item.kind === 'tab' && panels.includes(item.label)) {
        record(el, item);
        if (!item.active) continue;
        lines.push('# ' + item.label);
        panel = { el: target(el), label: item.label };
        walk(panel.el);
        flush();
        panel = '';
      }
    }
  } else if (!whole) { for (const p of parts) { walk(p); flush(); } }
  if (form) {
    // Places that share one name, such as a beginning and an end, are counted.
    const same = new Map();
    let run = 0, prior = null;
    controls.forEach((c, i) => {
      if (c.kind !== 'field' && c.kind !== 'choice') return;
      // Outside a table they follow each other directly, under the same heading.
      if (prior && (prior.label !== c.label || prior.row || lines.slice(prior.at, c.at).some(line => line.startsWith('# ')))) run++;
      prior = { ...c };
      const key = JSON.stringify([c.label, c.row, c.row ? c.at : run]);
      same.set(key, [...(same.get(key) || []), i]);
    });
    // The same names in other rows, such as those of a first and a second choice, are told apart by what their row starts with.
    const across = new Map(), placed = controls.filter(c => c.row && (c.kind === 'field' || c.kind === 'choice'));
    for (const c of placed) across.set(c.label, (across.get(c.label) || new Set()).add(c.row));
    const shared = new Set([...across].filter(([name, all]) => name && all.size > 1).map(([name]) => name));
    for (const at of same.values()) if (at.length > 1) at.forEach((i, n) => { controls[i].label = tidy(`${controls[i].label} (${n + 1}/${at.length})`); });
    for (const c of placed) {
      const start = c.row.split(/ [·›|] /)[0], name = c.label.replace(/ \(\d+\/\d+\)$/, '');
      if (shared.has(name) && lettered(start) && !start.startsWith('[') && !name.startsWith(start)) c.label = `${start} › ${c.label}`;
    }
  }
  if (pick !== undefined) return (Array.isArray(found[pick]) ? found[pick][option] : found[pick]) || null;
  // A frame that is still empty is a place for a document, not a document.
  const shown = el => visible(el) && el.clientHeight > 80 && el.contentDocument?.body?.textContent.trim() !== '';
  // Only a digest of what it shows. It tells a new document from the one already read.
  const digest = s => { let h = 7; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619); return s.length + ':' + (h >>> 0); };
  const printed = whole ? [digest(document.body.textContent)] : panels.length ? [] : [...root.querySelectorAll('iframe')].filter(el => shown(el) && !inside(el))
    .map(el => digest(el.contentDocument?.body?.textContent || ''));
  // A panel that is still fading in looks empty. Ignore decorations that never stop.
  const moving = document.getAnimations().some(a => a.playState === 'running' && a.effect?.getComputedTiming().endTime !== Infinity);
  // Whatever the page would send besides its hidden values, however it is drawn and even in a step that is not shown.
  // A tick box or a list can be drawn without any real one. It is not offered, but it stands for an answer all the same.
  const custom = ['radio', 'checkbox', 'switch', 'combobox', 'listbox', 'textbox', 'searchbox', 'slider', 'spinbutton'].map(role => `[role=${role}]`).join();
  const within = form ? [...parts, ...parts.flatMap(framed)] : [root];
  const open_ = within.flatMap(p => [...(form && written(p) ? [p] : []), ...p.querySelectorAll(form ? PLACE + ',' + custom : TYPED)])
    .filter(el => !el.disabled);
  return { lines, controls, printed, moving, identity: own(), places: open_.length > 0,
    answers: open_.some(el => !el.matches('select') && seen(el)) };
}
