({ label, bare, visible, signedOut }) => (title, filters, section = '') => {
  if (location.origin !== 'https://m.bufs.ac.kr' || signedOut()) return [];
  const seen = el => visible(el) && !el.closest('nav,header,footer,aside,[role=navigation],[contenteditable]');
  const headingSelector = 'h1,h2,h3,h4,h5,h6,[role=heading],.page-title,.page_tit,.sub-title';
  const match = el => seen(el) && bare(label(el)) === bare(title);
  const headings = [...document.querySelectorAll(headingSelector)].filter(match);
  if (headings.length > 1) return [];
  const heading = headings[0];
  const scope = heading?.closest('section,article,main,[role=main]') || heading?.parentElement;
  const rank = h => Number(h.getAttribute('aria-level') || h.tagName.match(/^H(\d)$/)?.[1] || 6);
  const follows = (a, b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  // A report can contain lower-ranked sections and captions. Stop at the
  // next peer heading, even when the portal wraps several reports in one form.
  const end = scope && [...scope.querySelectorAll(headingSelector)].find(h =>
    seen(h) && follows(heading, h) && rank(h) <= rank(heading));
  const inside = el => scope?.contains(el) && follows(heading, el) && (!end || follows(el, end));
  const lines = [];
  let options = filters && scope ? filters(scope, inside) : [];
  const result = single => filters ? { lines, single, options } : { lines, single };
  const interactive = 'input,textarea,select,button,[contenteditable],table,form,iframe,[role=grid],[role=table]';
  function add(values) {
    if (!values.some(Boolean)) return;
    const line = values.join(' · ').trim().replace(/\s+/g, ' ');
    if (line.length > 240 || /@|:\/\/|\d{7,}|\d{2,3}[- ]\d{3,4}[- ]\d{4}/.test(line)) return;
    const evidence = section ? section + ' · ' + line : line;
    if (evidence.length <= 240 && !lines.includes(evidence)) lines.push(evidence);
  }
  let tables = [];
  for (const table of document.querySelectorAll('table,[role=table],[role=grid],dl')) {
    if (!seen(table) || table.parentElement?.closest('table,[role=table],[role=grid],dl')) continue;
    const named = (table.caption && match(table.caption)) || bare(table.getAttribute('aria-label') || '') === bare(title);
    if (heading ? !inside(table) : !named) continue;
    if (!named && (table.hasAttribute('aria-label') || table.hasAttribute('aria-labelledby'))) continue;
    if (!named && table.caption && !table.querySelector('th,[role=columnheader]')) continue;
    tables.push(table);
  }
  // Several tables can belong to one verified report. Offer only distinct
  // visible captions first. Keep the cells in the browser until one is chosen.
  if (filters && heading && tables.length > 1 && tables.length + options.length <= 24) {
    const captions = tables.map(table => {
      const caption = table.caption;
      if (!caption || !seen(caption) || caption.querySelector(interactive + ',a')) return '';
      const value = label(caption);
      return /^[\p{L} .()·/-]{1,32}$/u.test(value) ? value : '';
    });
    const names = [...captions, ...options.map(o => o.label)].map(bare);
    if (captions.every(Boolean) && new Set(names).size === names.length) {
      options = [
        ...captions.filter(name => name !== section).map(label => ({ label, section: true })),
        ...options,
      ];
      if (!section || !captions.includes(section)) return result(false);
      tables = [tables[captions.indexOf(section)]];
    } else if (section) return result(false);
  } else if (section) return result(false);
  for (const table of tables) {
    if (table.matches('dl')) {
      for (const key of table.querySelectorAll('dt')) {
        const value = key.nextElementSibling;
        if (!value?.matches('dd') || !seen(key) || !seen(value) ||
            key.querySelector(interactive) || value.querySelector(interactive)) continue;
        const pair = [label(key), label(value)];
        if (pair.every(text => text && text.length <= 90)) add(pair);
        if (lines.length === 32) return result(false);
      }
      continue;
    }
    let fields = [];
    for (const row of table.rows || table.querySelectorAll('[role=row]')) {
      if (!seen(row) || row.querySelector(interactive)) continue;
      const fieldsInRow = row.cells || row.querySelectorAll('[role=columnheader],[role=rowheader],[role=cell],[role=gridcell]');
      const cells = [...fieldsInRow].filter(seen);
      const text = cells.map(label);
      if (!text.some(Boolean) || text.some(s => s.length > 90)) continue;
      if (cells.every(c => c.matches('th,[role=columnheader]'))) { fields = text; continue; }
      add(text.map((s, i) => fields.length === text.length && fields[i] ? fields[i] + ' ' + s : s));
      if (lines.length === 32) return result(false);
    }
  }
  return result(tables.length === 1);
}
