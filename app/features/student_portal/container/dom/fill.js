// Puts one answer into one place, as a person would. Runs only while nothing may leave the browser.
// Every step reports whether the page really took the answer.
({ bare, visible, label, face }) => {
  const pause = ms => new Promise(done => setTimeout(done, ms));
  const tell = (el, ...names) => names.forEach(name => el.dispatchEvent(new Event(name, { bubbles: true })));

  // One press on what lies at the middle of a box, which can be a layer of its own.
  function press(box) {
    box.scrollIntoView({ block: 'nearest' });
    const at = box.getBoundingClientRect();
    const top = box.ownerDocument.elementFromPoint(at.x + at.width / 2, at.y + at.height / 2);
    // A drawing such as an arrow cannot be pressed by itself.
    const el = (top && box.contains(top) ? top : box).closest(':not(svg,svg *)');
    for (const [Kind, name] of [[PointerEvent, 'pointerdown'], [MouseEvent, 'mousedown'], [PointerEvent, 'pointerup'], [MouseEvent, 'mouseup']]) {
      el.dispatchEvent(new Kind(name, { bubbles: true, cancelable: true, view: box.ownerDocument.defaultView, button: 0 }));
    }
    el.click();
  }

  // What a list that has just opened offers under exactly these words.
  function offered(words, doc) {
    const items = [...doc.querySelectorAll('li,[role=option],[role=menuitem]')]
      .filter(el => visible(el) && el.getClientRects().length && bare(label(el)) === words);
    return items.filter(el => !items.some(other => other !== el && el.contains(other)));
  }

  // The words in the box that stands in place of a drop-down.
  const reads = box => bare(label(box));

  // One entry of a drop-down. A box that stands in its place has to show it too, or the student would see something else.
  async function choose(el, index) {
    const option = el.options[index], box = face(el);
    if (!option || option.disabled || option.parentElement.disabled || el.matches(':disabled') || getComputedStyle(option).display === 'none') return false;
    if (el.selectedIndex !== index) {
      el.selectedIndex = index;
      tell(el, 'input', 'change');
    }
    if (!box) return el.selectedIndex === index;
    const words = bare(option.text), right = () => el.selectedIndex === index && [box, ...box.querySelectorAll('*')].some(n => reads(n) === words && visible(n) && !n.closest('li'));
    await pause(60);
    if (right()) return true;
    // It did not notice. Open it and press the same entry there.
    const back = document.activeElement, before = offered(words, el.ownerDocument);
    const part = 'a,button,[tabindex],[role=combobox],[role=listbox],[role=button]';
    press(box.matches(part) ? box : [...box.querySelectorAll(part)].find(visible) || box);
    await pause(250);
    const [item, second] = offered(words, el.ownerDocument).filter(entry => !before.includes(entry));
    if (item && !second) press(item);
    await pause(250);
    if (!right()) back?.blur?.();
    return right();
  }

  // One entry of a list in which several can hold at once.
  async function toggle(option, wanted) {
    const el = option.closest('select'), box = face(el);
    if (option.disabled) return false;
    if (option.selected !== wanted) {
      option.selected = wanted;
      tell(el, 'input', 'change');
    }
    await pause(60);
    return option.selected === wanted && (!box || reads(box).includes(bare(option.text)) === wanted);
  }

  // A tick box or a radio button. One that is drawn by something else can listen only to a press on that.
  async function tick(el, wanted) {
    if (el.checked !== wanted) el.click();
    await pause(30);
    if (el.checked !== wanted) {
      const box = [...el.labels].find(visible) || (visible(el) ? null : el.parentElement);
      if (box) press(el.parentElement && !visible(el) && visible(el.parentElement) ? el.parentElement : box);
      await pause(60);
    }
    return el.checked === wanted;
  }

  const set = (el, option) => el.tagName === 'SELECT' ? choose(el, option) : el.tagName === 'OPTION' ? toggle(el, !!option) : tick(el, el.type === 'radio' || !!option);

  // A calendar is a run of the days 1 to 28 that was not there before the place was pressed.
  function calendars(doc) {
    const groups = new Map();
    for (const el of doc.querySelectorAll('td,a,span,button,div')) {
      const day = el.textContent.trim();
      if (!/^\d{1,2}$/.test(day) || [...el.children].some(c => c.textContent.trim() === day) || !visible(el) || !el.getClientRects().length) continue;
      const group = el.closest('table,[role=grid]') || el.parentElement;
      groups.set(group, [...(groups.get(group) || []), el]);
    }
    return [...groups].flatMap(([group, cells]) => {
      const start = cells.findIndex((_, i) => Array.from({ length: 28 }, (_, n) => n).every(n => Number(cells[i + n]?.textContent) === n + 1));
      return start < 0 ? [] : [{ group, days: cells.slice(start) }];
    });
  }

  const MONTHS = ['ko-KR', 'en-US'].flatMap(place => ['long', 'short'].map(month =>
    Array.from({ length: 12 }, (_, i) => new Intl.DateTimeFormat(place, { month }).format(new Date(2026, i, 1)).toLowerCase())));

  // The words over the days, with what is chosen in its lists of years and months.
  function heading(node, days) {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE || days.includes(node) || !visible(node)) return '';
    if (node.matches('select')) return ` ${node.selectedOptions[0]?.text || ''} `;
    if (node.matches('input')) return ` ${node.value} `;
    return [...node.childNodes].map(n => heading(n, days)).join(' ');
  }

  // Which month a calendar shows, counted from the year 0, and the box that says so.
  function month({ group, days }) {
    for (let box = group, up = 0; box && up < 5; box = box.parentElement, up++) {
      const words = heading(box, days).toLowerCase(), year = words.match(/(?:19|20)\d\d/)?.[0];
      if (!year) continue;
      const rest = words.replace(year, ' '), number = rest.match(/(\d{1,2})\s*월/)?.[1];
      const named = MONTHS.map(names => names.findIndex(name => rest.split(/[^\p{L}\p{N}]+/u).includes(name))).find(i => i >= 0);
      const alone = [...rest.matchAll(/(?<!\d)(0?[1-9]|1[0-2])(?!\d)/g)];
      const at = number ? number - 1 : named >= 0 ? named : alone.length === 1 ? alone[0][1] - 1 : -1;
      return at < 0 ? null : { box, at: year * 12 + at };
    }
    return null;
  }

  // The arrows beside the name of the month, from the outside in.
  function arrows({ group, days }, box, later) {
    const top = days[0].getBoundingClientRect().top;
    const found = [...box.querySelectorAll('a,button,[role=button],th,span,div,i')].filter(el => {
      const at = el.getBoundingClientRect();
      return visible(el) && at.width && at.bottom <= top + 2 && !days.some(d => el.contains(d)) && !el.querySelector('select,input') &&
        !/(?:19|20)\d\d/.test(el.textContent) && (el.matches('a,button,[role=button]') || getComputedStyle(el).cursor === 'pointer');
    }).filter((el, _, all) => !all.some(o => o !== el && o.contains(el)));
    const middle = el => { const at = el.getBoundingClientRect(); return at.x + at.width / 2; };
    found.sort((a, b) => later ? middle(b) - middle(a) : middle(a) - middle(b));
    return found.slice(0, 2);
  }

  // One day in the calendar that belongs to a place, with the limits and the notation of that calendar.
  async function date(el, [year, wanted, day]) {
    const doc = el.ownerDocument, before = calendars(doc).map(c => c.group), goal = year * 12 + wanted - 1;
    const now = () => calendars(doc).find(c => !before.includes(c.group));
    const open = async box => { press(box); if (box === el) el.focus(); for (let i = 0; i < 8 && !now(); i++) await pause(60); return now(); };
    const beside = el.nextElementSibling;
    let shown = await open(el);
    if (!shown && beside && visible(beside) && !beside.matches('input,select,textarea') && beside.type !== 'submit' &&
        (beside.matches('[class*=datepicker]') || !/[\p{L}\p{N}]/u.test(label(beside)))) shown = await open(beside);
    let done = false;
    // How far each arrow turns, once it was pressed. Beside the one for the month there can be one for the year.
    const turns = [];
    // It must be over before anybody else gets the page.
    const until = performance.now() + 9000;
    while (shown && performance.now() < until) {
      const page = month(shown);
      if (!page) break;
      if (page.at === goal) {
        const cell = shown.days[day - 1];
        if (Number(cell?.textContent) === day) { press(cell); done = true; await pause(150); }
        break;
      }
      const way = goal - page.at, sides = arrows(shown, page.box, way > 0);
      const next = sides.findIndex((_, i) => turns[i] === undefined || Math.abs(Math.abs(way) - turns[i]) < Math.abs(way));
      if (next < 0) break;
      press(sides[next]);
      let turned = 0;
      for (let i = 0; i < 10 && !turned; i++) {
        await pause(30);
        shown = now();
        turned = ((shown && month(shown))?.at ?? page.at) - page.at;
      }
      if (turned * way < 0) break;
      turns[next] = Math.abs(turned);
    }
    el.blur();
    if (now()) {
      for (const name of ['keydown', 'keyup']) el.dispatchEvent(new KeyboardEvent(name, { key: 'Escape', keyCode: 27, which: 27, bubbles: true }));
      // A press beside it closes it too. It is only told to the page, so that no control lies under it.
      if (now()) doc.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, view: doc.defaultView }));
    }
    const parts = el.value.match(/\d+/g) || [], two = n => String(n).padStart(2, '0');
    return done && (parts.length === 3 ? [wanted, day].every(n => parts.some(p => Number(p) === n)) && parts.some(p => Number(p) % 100 === year % 100)
      : parts.join('').startsWith(`${year}${two(wanted)}${two(day)}`));
  }

  // Whether something lies over the page instead of being a part of it.
  const floats = el => { for (; el; el = el.parentElement) if (/absolute|fixed/.test(getComputedStyle(el).position)) return true; return false; };

  // What stands on the page in exactly these words before they are typed, such as an entry of a menu.
  const offers = (el, text) => offered(bare(text), el.ownerDocument);

  // What a list under a field offers in exactly the words that were typed, such as the name of a department.
  async function suggested(el, text, before) {
    if (!el.matches('[role=combobox],[aria-autocomplete],[aria-haspopup],[autocomplete=off]')) return;
    await pause(450);
    const [item, second] = offers(el, text).filter(entry => floats(entry) && !before.includes(entry));
    if (item && !second && !item.contains(el)) { press(item); await pause(100); }
  }

  // How a place looks where the page draws it itself, and whether it could be made to look like that again.
  function drawing(el) {
    const box = el.matches('option') ? face(el.closest('select')) : face(el);
    // The entries of its open list are not what it shows.
    if (box) return el.multiple || el.matches('option') ? reads(box) : [box, ...box.querySelectorAll('*')].filter(n => !n.childElementCount && !n.closest('ul,ol,[role=listbox] *')).map(reads).join(' ').trim();
    if (!el.matches('[type=radio],[type=checkbox]')) return '';
    const all = el.type === 'radio' && el.name ? [...el.ownerDocument.querySelectorAll('[type=radio]')].filter(r => r.name === el.name && r.form === el.form) : [el];
    return all.map(e => [...e.labels, e.parentElement].map(n => [...(n?.classList || [])].filter(c => !/focus|hover/.test(c)).sort().join(' ')).join()).join(';');
  }
  async function redraw(el, was) {
    if (drawing(el) === was) return true;
    const list = el.closest('select');
    tell(list || el, 'change');
    await pause(400);
    if (drawing(el) === was) return true;
    if (el === list) await choose(el, el.selectedIndex);
    const now = el.type === 'radio' && [...el.ownerDocument.querySelectorAll('[type=radio]')].find(r => r.name === el.name && r.form === el.form && r.checked);
    const face = now && [...now.labels].find(visible);
    if (face) press(face);
    await pause(400);
    return drawing(el) === was;
  }

  return { set, date, offers, suggested, drawing, redraw };
}
