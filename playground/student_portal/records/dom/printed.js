// A printed document is positioned words inside the portal's own viewer frame.
// Rebuild its lines from where the words sit. Known totals keep their column names.
// Some of them fill the whole page instead of a frame.
({ visible, bare, signedOut }) => ({ path, fields, whole, turn, where }) => {
  if (location.origin !== 'https://m.bufs.ac.kr' || signedOut() ||
      location.pathname.toLowerCase() !== path.toLowerCase()) return null;
  const unique = list => list.length === 1 ? list[0] : null;
  const skip = 'script,style,button,input,select,textarea,[class*=toolbar],[role=toolbar],[hidden],[aria-hidden=true]';

  function wordsIn(doc) {
    const words = [], range = doc.createRange();
    const texts = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
    for (let n; (n = texts.nextNode());) {
      const text = n.data.replace(/\s+/g, ' ').trim();
      if (!text || n.parentElement.closest(skip) || !visible(n.parentElement)) continue;
      range.selectNodeContents(n);
      const r = range.getBoundingClientRect();
      if (r.width && r.height) words.push({ text, value: bare(text), left: r.left, right: r.right, x: r.x + r.width / 2, y: r.y + r.height / 2, h: r.height });
    }
    return words;
  }

  // Keep a blank cell from shifting a figure into the wrong column.
  function totals(words) {
    const number = s => /^\d{1,3}(?:\.\d{1,2})?$/.test(s);
    const gap = unique(words.filter(w => w.value === fields.measure));
    if (!gap) return null;
    const labels = words.filter(w => fields.rows.includes(w.value) && Math.abs(gap.x - w.x) < gap.h * 2 &&
      w.y <= gap.y && gap.y - w.y < 7 * gap.h);
    if (labels.length < 2 || new Set(labels.map(w => w.value)).size !== labels.length) return null;
    const top = Math.min(...labels.map(w => w.y));
    const heads = words.filter(w => fields.columns.includes(w.value) && w.x > gap.x && w.y < top && top - w.y < 6 * gap.h);
    if (!unique(heads.filter(w => w.value === fields.total))) return null;
    const lines = [];
    for (const head of heads) {
      if (heads.some(w => w !== head && w.value === head.value)) continue;
      const values = labels.flatMap(row => {
        const cell = unique(words.filter(w => number(w.value) && Math.abs(w.y - row.y) < gap.h / 2 && Math.abs(w.x - head.x) < gap.h));
        return cell ? [row.value + ' ' + cell.value] : [];
      });
      if (values.length) lines.push(head.value + ' · ' + values.join(' · '));
    }
    if (!lines.some(s => s.startsWith(fields.total + ' · ') && s.includes(fields.measure + ' '))) return null;
    return { lines, top: Math.min(...heads.map(w => w.y)) - gap.h / 2, bottom: gap.y + gap.h / 2 };
  }

  // In a printed table a blank cell leaves no trace, so the next figure would seem to belong to it.
  // Name each figure after the heading right above it, or leave the row alone when that is not clear.
  const figure = s => !/[가-힣]|[A-Za-z]{2}/.test(s);
  function named(lines) {
    return lines.map((line, i) => {
      const values = line.words.filter(w => figure(w.text));
      // A leading zero is a code, such as the parts of a phone number. It belongs to no column of amounts.
      if (values.length < 3 || values.some(w => /^\(?0\d/.test(w.text))) return line.words;
      const heads = new Map();
      for (const value of values) {
        // A narrow heading runs over several lines.
        const stack = [];
        for (let k = i - 1; k >= 0 && line.y - lines[k].y < 12 * line.h; k--) {
          if (stack.length && stack[0].y - lines[k].y > 1.7 * line.h) break;
          if (lines[k].words.some(w => figure(w.text))) continue;
          const head = unique(lines[k].words.filter(w => Math.abs(w.x - value.x) < value.h * 0.8));
          if (head) stack.unshift(head);
          // Something else stands right above, so a heading further up belongs to another table.
          else if (!stack.length && lines[k].words.some(w => w.left < value.right && w.right > value.left)) break;
        }
        if (stack.length) heads.set(value, stack.map(w => w.text).join(' '));
      }
      if (heads.size < values.length || new Set(heads.values()).size < values.length) return line.words;
      return line.words.map(w => heads.has(w) ? { ...w, text: heads.get(w) + ' ' + w.text } : w);
    });
  }

  function rows(words) {
    const lines = [];
    for (const word of [...words].sort((a, b) => a.y - b.y || a.x - b.x)) {
      const line = lines.at(-1);
      if (line && Math.abs(word.y - line.y) < Math.min(word.h, line.h) * 0.6) line.words.push(word);
      else lines.push({ y: word.y, h: word.h, words: [word] });
    }
    for (const { words } of lines) words.sort((a, b) => a.left - b.left);
    return (whole ? named(lines) : lines.map(line => line.words)).map(words => {
      return words.reduce((text, w, i) => {
        const gap = i ? w.left - words[i - 1].right : 0;
        // Boxes that touch hold one word in two pieces.
        const between = !i || (whole && Math.abs(gap) < w.h * 0.08) ? '' : gap < w.h * 0.4 ? ' ' : ' · ';
        return text + between + w.text;
      }, '');
    });
  }

  const viewers = [];
  const frames = [...document.querySelectorAll('iframe')].map(frame => visible(frame) && frame.contentDocument);
  for (const doc of whole ? [document] : frames) {
    if (!doc?.body || [...doc.querySelectorAll('input[type=password]')].some(visible)) continue;
    const words = wordsIn(doc);
    if (words.length) viewers.push({ doc, words });
  }
  const viewer = unique(viewers);
  if (!viewer) return null;
  if (where) return whole ? null : viewer.doc.defaultView.frameElement;
  // The viewer greys out its page buttons on the first and the last sheet.
  const pager = names => {
    const el = unique([...viewer.doc.querySelectorAll('button[title],button[aria-label]')].filter(el => visible(el) &&
      names.includes(bare(el.title || el.getAttribute('aria-label')))));
    return el && !el.disabled && !el.closest('[aria-disabled=true],[class*=disable]') ? el : null;
  };
  const next = pager(['뒷페이지로이동', '다음페이지로이동', '다음페이지', '다음']);
  const previous = pager(['앞페이지로이동', '이전페이지로이동', '이전페이지', '이전']);
  if (turn) { (turn > 0 ? next : previous)?.click(); return null; }
  const sums = fields && totals(viewer.words);
  if (fields && !sums) return null;
  const rest = sums ? viewer.words.filter(w => w.y < sums.top || w.y > sums.bottom) : viewer.words;
  return { lines: [...(sums ? sums.lines : []), ...rows(rest)], more: !!next, earlier: !!previous };
}
