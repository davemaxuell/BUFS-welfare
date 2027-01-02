/**
 * Draws the model's answer string as Markdown, built from DOM nodes only. A classic script, loaded before features/chat/turns.js:
 *
 *   <link rel="stylesheet" href="/static/features/chat/answer-view.css">     (index.html, after styles/student-page.css)
 *   <script src="/static/features/chat/answer-view.js"></script>             (index.html, before features/chat/turns.js)
 *   AnswerView.render(answer, { labels: t.answerView, icon })  (features/chat/turns.js, buildCard)
 *   AnswerView.stream(card)                                    (features/chat/turns.js, paintTurn, a card that arrives live)
 *   AnswerView.plainText(answer, { images })                   (features/chat/turns.js, the Copy button)
 *
 * Invariants, each held in one place:
 *  - No model text becomes markup. The file uses no API that parses a string as HTML, so text reaches the page through
 *    createTextNode only (el).
 *  - A link exists only if safeHref accepted its destination, and `href` is written in one function (anchor) with
 *    setAttribute, so the attribute is the string the model wrote, character for character.
 *  - The module never reads the answer's words to decide how it looks. Structure comes from Markdown syntax alone.
 *  - `stream` only hides and reveals nodes `render` already built. It adds no markup, and finishing leaves the exact DOM `render` made.
 *
 * The data shape is `string -> Block[] -> DOM`, or `-> plain text` for a copy. The tree has no HTML node, so raw HTML in an answer can only be text.
 *
 * @typedef {string & {readonly __safeHref: true}} SafeHref A destination the link policy accepted, as written.
 * @typedef {{type: 'text', value: string}
 *   | {type: 'code', value: string}
 *   | {type: 'break'}
 *   | {type: 'strong' | 'em' | 'del', children: Inline[]}
 *   | {type: 'link', href: SafeHref, children: Inline[], cite?: true}} Inline
 * @typedef {{type: 'paragraph', children: Inline[]}
 *   | {type: 'heading', level: 1|2|3|4|5|6, children: Inline[]}
 *   | {type: 'list', ordered: boolean, start: number | null, items: Block[][]}
 *   | {type: 'table', aligns: ('left'|'right'|'center'|null)[], head: Inline[][], rows: Inline[][][]}
 *   | {type: 'quote', children: Block[]}
 *   | {type: 'code', value: string}
 *   | {type: 'rule'}} Block
 * @typedef {{slot: number, after_block: number, caption: string, source_url: string}} Visual
 * @typedef {{labels: {newTab: string, table: string, images?: Object}, icon: (name: string) => Element,
 *   images?: Visual[], runId?: string}} ViewOptions
 */
const AnswerView = (() => {
  /**
   * The link policy, whole. A scheme absent from this table is never a link. `web` schemes must carry "://", a host and
   * no credentials; `newTab` links open in a new tab with the external icon and a spoken label. Nothing here, or anywhere,
   * reads the host: the page makes no claim about which source is trustworthy.
   */
  const SCHEMES = Object.freeze({
    'http:': { web: true, newTab: true },
    'https:': { web: true, newTab: true },
    'mailto:': { web: false, newTab: false },
    'tel:': { web: false, newTab: false },
  });

  /** Past this many characters the answer is drawn as plain pre-wrapped text, as before this module existed. */
  const MAX_SOURCE = 200_000;
  /** Lists, quotes and emphasis nest this deep; deeper markers are text. Bounds recursion and re-scanning on hostile input. */
  const MAX_DEPTH = 8;

  const schemeOf = (raw) => /^([a-z][a-z0-9+.-]*:)/i.exec(raw)?.[1].toLowerCase() ?? null;

  /**
   * Returns `raw` unchanged when the page may link to it, or null. The scheme is read from `raw` itself and again from
   * `new URL(raw)`; both must agree, so "java\tscript:" and scheme-relative "//host" fail. Relative paths, "www." without a
   * scheme, local file paths, javascript:, data:, vbscript: and file: all return null.
   * @param {string} raw
   * @returns {SafeHref | null}
   */
  function safeHref(raw) {
    if (typeof raw !== 'string' || !raw || /[\s\u0000-\u001f\u007f]/.test(raw)) return null;
    const scheme = schemeOf(raw);
    const policy = scheme && Object.hasOwn(SCHEMES, scheme) ? SCHEMES[scheme] : null;
    if (!policy) return null;
    let url;
    try {
      url = new URL(raw);
    } catch {
      return null;
    }
    if (url.protocol !== scheme) return null;
    if (policy.web && (!/^[a-z]+:\/\/[^/?#]/i.test(raw) || !url.hostname || url.username || url.password)) return null;
    return /** @type {SafeHref} */ (raw);
  }

  // ───────────────────────────────────────────────────────────── bare URLs

  /** Delimiters that can precede a Korean path segment or query value. */
  const KEEP_HANGUL_AFTER = '/=&?#-_+%';
  const TRAILING_PUNCTUATION = ".,;:!?'*_~";
  const URL_STOP = /[\s<>"`|\\^{}\u3000-\u303f\uff00-\uff0f\uff1a-\uff20\u2018-\u201f\u00ab\u00bb]/;
  const isNonAscii = (ch) => ch > '\u007f';

  /**
   * Where a bare "http(s)://" URL that starts at `start` ends. Markdown gives a bare URL no delimiter, so this is the one
   * heuristic in the module; "[text](url)" and "<url>" never pass through it. It stops at whitespace, URL_STOP characters
   * and CJK or full-width punctuation, then trims from the end:
   *   - allow mixed-language path segments and text query values ("/2026학년도", "sca=TOPIK장학금"). After a numeric
   *     query value or a file extension, treat a trailing non-ASCII run as prose ("…wr_id=804에서", "…pdf를");
   *   - sentence punctuation, and a ")" or "]" with no opener inside the URL.
   * Known misses, kept as written: "kr/에서" and "stx=휴학을" keep the Korean.
   * @param {string} s
   * @param {number} start
   * @returns {number} exclusive end index
   */
  function bareUrlEnd(s, start) {
    let end = start;
    let rounds = 0;
    let squares = 0;
    while (end < s.length && !URL_STOP.test(s[end])) {
      const ch = s[end++];
      if (ch === '(') rounds++;
      if (ch === ')') rounds--;
      if (ch === '[') squares++;
      if (ch === ']') squares--;
    }
    for (;;) {
      const last = s[end - 1];
      if (isNonAscii(last)) {
        let runStart = end;
        while (runStart > start && isNonAscii(s[runStart - 1])) runStart--;
        if (KEEP_HANGUL_AFTER.includes(s[runStart - 1])) return end;
        let prefix = runStart;
        while (prefix > start && /[a-z0-9]/i.test(s[prefix - 1])) prefix--;
        if (s[prefix - 1] === '/' && s[prefix - 2] !== '/') return end;
        if (s[prefix - 1] === '=' && /[a-z]/i.test(s.slice(prefix, runStart))) return end;
        end = runStart;
      } else if (TRAILING_PUNCTUATION.includes(last)) {
        end--;
      } else if (last === ')' && rounds < 0) {
        rounds++;
        end--;
      } else if (last === ']' && squares < 0) {
        squares++;
        end--;
      } else {
        return end;
      }
    }
  }

  // ───────────────────────────────────────────────────────────── inlines

  const text = (value) => ({ type: 'text', value });
  const link = (href, children, cite) => ({ type: 'link', href, children, ...(cite && { cite }) });
  const lineEnd = (s, from) => { const nl = s.indexOf('\n', from); return nl < 0 ? s.length : nl; };

  function pushNode(out, node) {
    const last = out.at(-1);
    if (node.type === 'text' && last?.type === 'text') last.value += node.value;
    else out.push(node);
  }

  /**
   * Matching "[" "]" and "(" ")" positions for a string, on one pass, so no bracket is ever scanned for twice.
   * A match never crosses a newline, and a backslash escapes the next character.
   */
  function pairsOf(s) {
    const square = new Map();
    const round = new Map();
    const squares = [];
    const rounds = [];
    for (let i = 0; i < s.length; i++) {
      const ch = s[i];
      if (ch === '\\' && s[i + 1] !== '\n') i++;
      else if (ch === '\n') squares.length = rounds.length = 0;
      else if (ch === '[') squares.push(i);
      else if (ch === ']' && squares.length) square.set(squares.pop(), i);
      else if (ch === '(') rounds.push(i);
      else if (ch === ')' && rounds.length) round.set(rounds.pop(), i);
    }
    return { square, round };
  }

  const BREAK_TAG = /^<br\s*\/?>/i;
  const AUTOLINK = /^<([a-z][a-z0-9+.-]*:[^<>\n]*)>/i;
  const HTML_TAG = /^<\/?[a-z][a-z0-9-]*(?:\s[^<>\n]*)?\/?>/i;
  const LINK_TARGET = /^<([^<>]*)>(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?$|^(\S*)(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?$/;

  /**
   * A span the model delimited itself, found at `i`, or null. Returns `{end, node}`, plus `label` when the node is an
   * inline link whose children the caller still has to parse. A delimited span that fails the link policy comes back as
   * its whole source text, so it is never scanned again for bare URLs or emphasis, and nothing the model wrote vanishes.
   *   `code`            -> code (an unmatched run is literal text)
   *   <br>              -> break (Gemini writes it inside table cells)
   *   <scheme:dest>     -> link when safeHref accepts, else text; any other <tag …> is text
   *   [label](dest)     -> link when safeHref accepts, else the whole source as text
   *   ![alt](dest)      -> the same, since the page loads no remote images
   *   [label]           -> link to refs.get(label) with the text "[label]", unless a ":" follows (the definition line)
   */
  function atomAt(s, i, refs, memo) {
    const ch = s[i];
    if (ch === '`') return codeAt(s, i, memo);
    if (ch === '<') {
      const rest = s.slice(i, i + 4096);
      let m = BREAK_TAG.exec(rest);
      if (m) return { end: i + m[0].length, node: { type: 'break' } };
      m = AUTOLINK.exec(rest);
      if (m) {
        const href = safeHref(m[1]);
        return { end: i + m[0].length, node: href ? link(href, [text(m[1])]) : text(m[0]) };
      }
      m = HTML_TAG.exec(rest);
      return m ? { end: i + m[0].length, node: text(m[0]) } : null;
    }
    const open = ch === '!' ? i + 1 : i;
    const { square, round } = (memo.pairs ??= pairsOf(s));
    const close = square.get(open);
    if (close === undefined) return null;
    const label = s.slice(open + 1, close);
    if (s[close + 1] !== '(') {
      const href = ch === '[' && s[close + 1] !== ':' && refs.get(label.trim().toLowerCase());
      return href ? { end: close + 1, node: link(href, [text(`[${label}]`)], true) } : null;
    }
    const end = round.get(close + 1);
    if (end === undefined) return null;
    const target = LINK_TARGET.exec(s.slice(close + 2, end).trim());
    const href = target && safeHref(target[1] ?? target[2]);
    if (!href) return { end: end + 1, node: text(s.slice(i, end + 1)) };
    return { end: end + 1, node: link(href, []), label };
  }

  function codeAt(s, i, memo) {
    let n = 1;
    while (s[i + n] === '`') n++;
    const stop = lineEnd(s, i);
    let from = i + n;
    let close = -1;
    // A failed search for a run of this length also fails from every later start on the same line.
    if (!(memo.ticks[n] > i)) {
      while (from < stop) {
        const tick = s.indexOf('`', from);
        if (tick < 0 || tick >= stop) break;
        let run = 1;
        while (s[tick + run] === '`') run++;
        if (run === n) { close = tick; break; }
        from = tick + run;
      }
      if (close < 0) memo.ticks[n] = stop;
    }
    if (close < 0) return { end: i + n, node: text(s.slice(i, i + n)) };
    return { end: close + n, node: { type: 'code', value: s.slice(i + n, close).replace(/^ (.*) $/, '$1') } };
  }

  /**
   * The next run of exactly `run` copies of `ch` on this line that is preceded by a non-space, skipping code spans, links
   * and tags. Returns its start, or -1. Not CommonMark's flanking rule, which leaves "**“…”**이라고" literal before a Hangul
   * particle. A failed search is remembered until the line ends, so "**a **a **a …" stays linear.
   */
  function closerOf(s, from, ch, run, refs, memo) {
    const key = ch + run;
    if (memo.closers[key] > from) return -1;
    const stop = lineEnd(s, from);
    for (let i = from; i < stop; i++) {
      const c = s[i];
      if (c === '\\') { i++; continue; }
      if (c === '`' || c === '[' || c === '<') {
        const atom = atomAt(s, i, refs, memo);
        if (atom) { i = atom.end - 1; continue; }
      }
      if (c !== ch) continue;
      let length = 1;
      while (s[i + length] === ch) length++;
      if (length === run && !/\s/.test(s[i - 1])) return i;
      i += length - 1;
    }
    memo.closers[key] = stop;
    return -1;
  }

  /** `*em*`, `**strong**`, `***both***` and `~~del~~` at `i`, or null. `_` is never emphasis: bo_table and wr_id are everywhere. */
  function emphasisAt(s, i, refs, depth, inLink, memo) {
    const ch = s[i];
    let run = 1;
    while (s[i + run] === ch) run++;
    const valid = ch === '~' ? run === 2 : run <= 3;
    if (!valid || depth >= MAX_DEPTH || !s[i + run] || /\s/.test(s[i + run])) return null;
    const close = closerOf(s, i + run, ch, run, refs, memo);
    if (close < 0) return null;
    const children = parseInline(s.slice(i + run, close), refs, depth + 1, inLink);
    const type = ch === '~' ? 'del' : run === 1 ? 'em' : 'strong';
    const node = { type, children: run === 3 ? [{ type: 'em', children }] : children };
    return { end: close + run, node };
  }

  const ESCAPABLE = /[!-/:-@[-`{-~]/;

  /**
   * One run of text to inlines, scanning left to right. A single newline is a break, because saved plain-text answers
   * depend on it. Links do not nest: inside a link label only emphasis, code and breaks are read.
   * @param {string} s
   * @param {ReadonlyMap<string, SafeHref>} refs
   * @param {number} [depth]
   * @param {boolean} [inLink]
   * @returns {Inline[]}
   */
  function parseInline(s, refs, depth = 0, inLink = false) {
    const out = [];
    const memo = { pairs: null, ticks: {}, closers: {} };
    let i = 0;
    while (i < s.length) {
      const ch = s[i];
      if (ch === '\n') {
        out.push({ type: 'break' });
        i++;
      } else if (ch === '\\' && ESCAPABLE.test(s[i + 1] ?? '')) {
        pushNode(out, text(s[i + 1]));
        i += 2;
      } else {
        const atom = ch === '`' || ch === '<' || (!inLink && (ch === '[' || (ch === '!' && s[i + 1] === '[')))
          ? atomAt(s, i, refs, memo)
          : null;
        if (atom) {
          let { node } = atom;
          // Gemini sometimes puts a source address alone in backticks. Never scan inside code for links.
          if (!inLink && node.type === 'code' && /^https?:\/\//i.test(node.value)) {
            const href = safeHref(node.value);
            if (href) node = link(href, [text(href)]);
          }
          if (node.type === 'link' && inLink) node = text(s.slice(i, atom.end));
          else if (atom.label !== undefined) node.children = parseInline(atom.label, refs, depth + 1, true);
          if (node.type === 'link' && !node.children.length) node.children = [text(node.href)];
          pushNode(out, node);
          i = atom.end;
          continue;
        }
        if (!inLink && (ch === 'h' || ch === 'H') && /^https?:\/\//i.test(s.slice(i, i + 8)) && !/[A-Za-z0-9]/.test(s[i - 1] ?? '')) {
          const end = bareUrlEnd(s, i);
          const raw = s.slice(i, end);
          if (safeHref(raw)) {
            out.push(link(raw, [text(raw)]));
            i = end;
            continue;
          }
        }
        if (ch === '*' || ch === '~') {
          const emphasis = emphasisAt(s, i, refs, depth, inLink, memo);
          if (emphasis) {
            out.push(emphasis.node);
            i = emphasis.end;
            continue;
          }
          let run = 1;
          while (s[i + run] === ch) run++;
          pushNode(out, text(s.slice(i, i + run)));
          i += run;
          continue;
        }
        pushNode(out, text(ch));
        i++;
      }
    }
    return out;
  }

  // ───────────────────────────────────────────────────────────── blocks

  const RE = {
    heading: /^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/,
    rule: /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/,
    fence: /^ {0,3}(`{3,}(?=[^`]*$)|~{3,})(.*)$/,
    quote: /^ {0,3}>[ \t]?(.*)$/,
    item: /^([ \t]*)([-*+]|\d{1,3}[.)])([ \t]+)(\S.*)$/,
    /** "12. 20.(일) 마감" is a date line, not item 12 holding item 20; a 4-digit year such as "1. 2026. 10. 30." is a real item. */
    dateStart: /^\d{1,2}\./,
    delimiter: /^[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$/,
    definition: /^ {0,3}\[([^\]\n]+)\]:[ \t]+<?(\S+?)>?(?:[ \t]+(?:"[^"]*"|'[^']*'|\([^)]*\)))?[ \t]*$/,
  };

  const indentOf = (line) => /^[ \t]*/.exec(line)[0].replace(/\t/g, '    ').length;

  /** @returns {{indent: number, ordered: boolean, number: number | null, content: string, offset: number} | null} */
  function itemStart(line) {
    const m = RE.item.exec(line);
    if (!m) return null;
    const ordered = /\d/.test(m[2]);
    if (ordered && RE.dateStart.test(m[4])) return null;
    return { indent: indentOf(m[1]), ordered, number: ordered ? parseInt(m[2], 10) : null, content: m[4], offset: m[1].length + m[2].length + m[3].length };
  }

  /** The cells of one table line. "|" splits outside code spans; "\|" is a literal bar; extra cells fold into the last one. */
  function cellsOf(line, width = Infinity) {
    const cells = [];
    let cell = '';
    let inCode = false;
    const body = line.trim().replace(/^\|/, '').replace(/(?<!\\)\|$/, '');
    for (let i = 0; i < body.length; i++) {
      const ch = body[i];
      if (ch === '\\' && body[i + 1] === '|') { cell += '|'; i++; continue; }
      if (ch === '`') inCode = !inCode;
      if (ch === '|' && !inCode && cells.length < width - 1) { cells.push(cell.trim()); cell = ''; continue; }
      cell += ch;
    }
    cells.push(cell.trim());
    return cells;
  }

  const alignOf = (cell) => {
    const left = cell.startsWith(':');
    const right = cell.endsWith(':');
    return left && right ? 'center' : right ? 'right' : left ? 'left' : null;
  };

  /** The header and alignments of a table whose header line is `lines[i]`, or null. A table needs its delimiter row. */
  function tableHead(lines, i) {
    if (!lines[i].includes('|') || i + 1 >= lines.length || !RE.delimiter.test(lines[i + 1])) return null;
    const head = cellsOf(lines[i]);
    const aligns = cellsOf(lines[i + 1]).map(alignOf);
    return head.length === aligns.length ? { head, aligns } : null;
  }

  const startsBlock = (line) => RE.heading.test(line) || RE.rule.test(line) || RE.fence.test(line) || RE.quote.test(line) || !!itemStart(line);

  const closingFence = (marker) => new RegExp(`^ {0,3}${marker[0]}{${marker.length},}[ \\t]*$`);

  /** Block readers: each takes the lines and a start index and returns `{block, next}`, or null when the line is not theirs. */
  const READERS = [
    function fence(lines, i) {
      const m = RE.fence.exec(lines[i]);
      if (!m) return null;
      const closing = closingFence(m[1]);
      const body = [];
      let next = i + 1;
      while (next < lines.length && !closing.test(lines[next])) body.push(lines[next++]);
      return { block: { type: 'code', value: body.join('\n') }, next: next + 1 };
    },
    function heading(lines, i, refs) {
      const m = RE.heading.exec(lines[i]);
      return m && { block: { type: 'heading', level: m[1].length, children: parseInline(m[2], refs) }, next: i + 1 };
    },
    function rule(lines, i) {
      return RE.rule.test(lines[i]) ? { block: { type: 'rule' }, next: i + 1 } : null;
    },
    function table(lines, i, refs) {
      const found = tableHead(lines, i);
      if (!found) return null;
      const { head, aligns } = found;
      const rows = [];
      let next = i + 2;
      while (next < lines.length && lines[next].trim() && lines[next].includes('|')) {
        const cells = cellsOf(lines[next++], head.length);
        rows.push(head.map((_, column) => parseInline(cells[column] ?? '', refs)));
      }
      return { block: { type: 'table', aligns, head: head.map((cell) => parseInline(cell, refs)), rows }, next };
    },
    function quote(lines, i, refs, depth) {
      if (depth >= MAX_DEPTH || !RE.quote.test(lines[i])) return null;
      const body = [];
      let next = i;
      for (let m; next < lines.length && (m = RE.quote.exec(lines[next])); next++) body.push(m[1]);
      return { block: { type: 'quote', children: parseBlocks(body, refs, depth + 1) }, next };
    },
    function list(lines, i, refs, depth) {
      const first = depth < MAX_DEPTH && itemStart(lines[i]);
      if (!first) return null;
      const siblingAt = (k) => {
        const item = itemStart(lines[k] ?? '');
        return item && item.indent === first.indent && item.ordered === first.ordered ? item : null;
      };
      const items = [];
      let next = i;
      for (let item = first; item; item = siblingAt(next)) {
        const body = [' '.repeat(item.offset) + item.content];
        next++;
        // An item owns the lines indented deeper than its marker, and blank lines when the next text is still deeper.
        // A line back at the marker's indent that is not a sibling ends the list: no lazy continuation.
        while (next < lines.length) {
          if (!lines[next].trim()) {
            let k = next;
            while (k < lines.length && !lines[k].trim()) k++;
            if (k < lines.length && indentOf(lines[k]) > first.indent) { body.push(''); next++; continue; }
            break;
          }
          if (indentOf(lines[next]) <= first.indent) break;
          body.push(lines[next++]);
        }
        const margin = Math.min(...body.filter((line) => line.trim()).map(indentOf));
        items.push(parseBlocks(body.map((line) => line.replace(/\t/g, '    ').slice(margin)), refs, depth + 1));
        let k = next;
        while (k < lines.length && !lines[k].trim()) k++;
        if (siblingAt(k)) next = k;
      }
      return { block: { type: 'list', ordered: first.ordered, start: first.number, items }, next };
    },
  ];

  /** A paragraph runs to a blank line or to a line that starts another block. Its single newlines stay breaks. */
  function paragraph(lines, i, refs) {
    const rows = [lines[i].trim()];
    let next = i + 1;
    while (next < lines.length && lines[next].trim() && !startsBlock(lines[next]) && !tableHead(lines, next)) rows.push(lines[next++].trim());
    return { block: { type: 'paragraph', children: parseInline(rows.join('\n'), refs) }, next };
  }

  /**
   * @param {string[]} lines
   * @param {ReadonlyMap<string, SafeHref>} refs
   * @param {number} depth
   * @returns {Block[]}
   */
  function parseBlocks(lines, refs, depth) {
    const blocks = [];
    let i = 0;
    while (i < lines.length) {
      if (!lines[i].trim()) { i++; continue; }
      let found = null;
      for (const read of READERS) if ((found = read(lines, i, refs, depth))) break;
      found ??= paragraph(lines, i, refs);
      blocks.push(found.block);
      i = found.next;
    }
    return blocks;
  }

  /**
   * The answer string to its blocks. Pure: no DOM, no globals. A first pass collects reference definitions
   * ("[1]: https://…", outside fences) whose destination passes safeHref. The definition lines stay in the text, with the
   * URL linked, so a source list never disappears. A non-string or empty source gives [].
   * @param {string} source
   * @returns {Block[]}
   */
  function parse(source) {
    if (typeof source !== 'string') return [];
    const lines = source.replace(/\r\n?/g, '\n').split('\n');
    const refs = new Map();
    let closing = null;
    for (const line of lines) {
      if (closing) {
        if (closing.test(line)) closing = null;
        continue;
      }
      const fence = RE.fence.exec(line);
      if (fence) {
        closing = closingFence(fence[1]);
        continue;
      }
      const m = RE.definition.exec(line);
      const label = m && m[1].trim().toLowerCase();
      if (m && !refs.has(label) && safeHref(m[2])) refs.set(label, m[2]);
    }
    return parseBlocks(lines, refs, 0);
  }

  // ───────────────────────────────────────────────────────────── DOM

  /** The one place an element is made. Strings become text nodes, never markup. */
  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs ?? {})) node.setAttribute(name, value);
    for (const child of children) node.append(typeof child === 'string' ? document.createTextNode(child) : child);
    return node;
  }

  // Only the server can supply a slot. No URL in the answer, caption or source is ever used to load an image.
  /** A picture record from the server that may be shown: a slot, a caption and a web address for its source. */
  function visualOf(item) {
    if (!Number.isSafeInteger(item?.slot) || item.slot < 1 || typeof item.caption !== 'string' || !item.caption.trim()) return null;
    const source = safeHref(item.source_url);
    return source && SCHEMES[schemeOf(source)].web ? { slot: item.slot, caption: item.caption, source } : null;
  }

  function visualGroups(options, blockCount) {
    const { images, runId } = options;
    const groups = new Map();
    if (!Array.isArray(images) || !options.labels.images || !/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(runId)) return groups;
    for (const item of images) {
      const visual = visualOf(item);
      if (!visual) continue;
      const at = Number.isInteger(item.after_block) && item.after_block > 0 && item.after_block <= blockCount
        ? item.after_block : blockCount;
      if (!groups.has(at)) groups.set(at, []);
      groups.get(at).push({
        path: `/api/runs/${runId}/images/${visual.slot}`, caption: visual.caption, source: visual.source,
        width: item.width, height: item.height,
      });
    }
    return groups;
  }

  // answer_images.py cuts the preview of a picture taller than this to its top, at the same shape.
  const isTall = (item) => item.height > item.width * 2;

  /** The preview's size on the page: the picture's own shape, never enlarged, and smaller when it has company. */
  function previewSize(item, alone) {
    const [maxWidth, maxHeight] = alone ? [320, 240] : [272, 200];
    const height = isTall(item) ? item.width * 2 : item.height;
    const scale = Math.min(1, maxWidth / item.width, maxHeight / height);
    return { width: Math.round(item.width * scale), height: Math.round(height * scale) };
  }

  function sourceLink(item, options) {
    const a = anchor(item.source, [options.labels.images.source], options);
    a.setAttribute('aria-label', `${options.labels.images.source} · ${item.caption} (${options.labels.newTab})`);
    return a;
  }

  /** A native dialog keeps focus inside the viewer and handles Escape and returning to the trigger. */
  function showVisual(items, index, options) {
    const text = options.labels.images;
    const action = (label, glyph, fn) => {
      const button = el('button', { type: 'button', class: 'icon-button', title: label, 'aria-label': label }, options.icon(glyph));
      button.addEventListener('click', fn);
      return button;
    };
    const modal = el('dialog', { class: 'visual-viewer', 'aria-label': text.open });
    const stage = el('div', { class: 'visual-stage', tabindex: '0' });
    const info = el('div', { class: 'visual-info', 'aria-live': 'polite', 'aria-atomic': 'true' });
    const close = action(text.close, 'close', () => modal.close());
    close.autofocus = true;
    const counter = el('span', { class: 'visual-counter' });
    const zoom = action(text.zoom, 'zoom', () => setZoom(!stage.hasAttribute('data-zoom')));
    const toolbar = el('div', { class: 'visual-toolbar' });
    if (items.length > 1) toolbar.append(
      action(text.previous, 'prev', () => move(-1)), counter, action(text.next, 'next', () => move(1)),
    );
    toolbar.append(zoom, close);
    modal.append(toolbar, stage, info);
    function setZoom(enlarged) {
      stage.toggleAttribute('data-zoom', enlarged);
      zoom.setAttribute('aria-label', enlarged ? text.fit : text.zoom);
      zoom.title = enlarged ? text.fit : text.zoom;
      zoom.replaceChildren(options.icon(enlarged ? 'enlarge' : 'zoom'));
      stage.scrollTo(0, 0);
    }
    function move(delta) {
      index = (index + delta + items.length) % items.length;
      const item = items[index];
      const image = el('img', { alt: item.caption, decoding: 'async' });
      image.addEventListener('error', () => {
        if (!stage.contains(image)) return;
        stage.replaceChildren(el('span', { role: 'status' }, text.missing));
        zoom.disabled = true;
      });
      image.addEventListener('click', () => zoom.click());
      counter.textContent = `${index + 1} / ${items.length}`;
      info.replaceChildren(el('span', {}, item.caption), sourceLink(item, options));
      stage.replaceChildren(image);
      stage.toggleAttribute('data-tall', isTall(item));
      zoom.disabled = false;
      setZoom(false);
      image.src = item.path;
    }
    modal.addEventListener('keydown', (event) => {
      if (items.length < 2 || event.altKey || event.metaKey || event.ctrlKey || stage.hasAttribute('data-zoom')) return;
      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        move(event.key === 'ArrowLeft' ? -1 : 1);
      }
    });
    modal.addEventListener('click', (event) => {
      if (event.target === modal || event.target === stage) modal.close();
    });
    // This viewer is built on demand. Keep it mounted just long enough for the native dialog exit.
    modal.addEventListener('close', async () => {
      await Promise.allSettled(modal.getAnimations().map((animation) => animation.finished));
      modal.remove();
    }, { once: true });
    document.body.append(modal);
    move(0);
    modal.showModal();
  }

  function gallery(items, ordered, options) {
    const text = options.labels.images;
    const group = el('div', { class: 'answer-visuals' });
    for (const item of items) {
      const size = previewSize(item, items.length === 1);
      const thumbnail = el('img', { loading: 'lazy', decoding: 'async', alt: item.caption, ...size });
      const trigger = el('button', {
        type: 'button', class: 'visual-open', 'aria-label': `${text.open} · ${item.caption}`, 'aria-haspopup': 'dialog',
      }, thumbnail, el('span', { class: 'visual-expand' }, options.icon('enlarge')));
      const caption = el('figcaption', {}, el('span', {}, item.caption), sourceLink(item, options));
      const figure = el('figure', isTall(item) ? { 'data-tall': '' } : {}, trigger, caption);
      group.append(figure);
      thumbnail.addEventListener('error', () => {
        // Keep the original link and remove the broken preview, including its button.
        trigger.remove();
        figure.setAttribute('data-unavailable', '');
      });
      trigger.addEventListener('click', () => showVisual(ordered, ordered.indexOf(item), options));
      thumbnail.src = item.path + '?size=preview';
    }
    return group;
  }

  /** The only place an href is written. New-tab links also get the icon and a spoken label. */
  function anchor(href, children, options, cite) {
    const a = el('a', cite ? { class: 'cite' } : {});
    a.setAttribute('href', href);
    const { newTab } = SCHEMES[schemeOf(href)];
    a.append(...(newTab ? [el('span', { class: 'out' }, ...children)] : children));
    if (newTab) {
      a.setAttribute('target', '_blank');
      a.setAttribute('rel', 'noopener noreferrer');
      a.append(options.icon('external'), el('span', { class: 'visually-hidden' }, ` (${options.labels.newTab})`));
    }
    return a;
  }

  function inlineNodes(inlines, options) {
    return inlines.map((node) => {
      switch (node.type) {
        case 'text': return document.createTextNode(node.value);
        case 'code': return el('code', {}, node.value);
        case 'break': return el('br');
        case 'link': return anchor(node.href, inlineNodes(node.children, options), options, node.cite);
        default: return el(node.type, {}, ...inlineNodes(node.children, options));
      }
    });
  }

  /** An item's first paragraph is drawn without its <p> when only nested lists follow, so a tight list keeps tight spacing. */
  function itemNodes(item, options, shallowest) {
    const [first, ...rest] = item;
    if (first?.type !== 'paragraph' || !rest.every((block) => block.type === 'list')) return blockNodes(item, options, shallowest);
    return [...inlineNodes(first.children, options), ...blockNodes(rest, options, shallowest)];
  }

  function shallowestHeading(blocks) {
    let shallowest = 6;
    for (const block of blocks) {
      if (block.type === 'heading') shallowest = Math.min(shallowest, block.level);
      else if (block.type === 'quote') shallowest = Math.min(shallowest, shallowestHeading(block.children));
      else if (block.type === 'list') for (const item of block.items) shallowest = Math.min(shallowest, shallowestHeading(item));
    }
    return shallowest;
  }

  /**
   * Blocks to nodes. An answer's shallowest heading becomes h3, and deeper ones follow, capped at h6.
   * A table sits in a focusable, labelled scroller so a wide one scrolls inside the card; alignment is a data attribute
   * because the page's CSP blocks style attributes.
   */
  function blockNodes(blocks, options, shallowest) {
    return blocks.map((block) => {
      switch (block.type) {
        case 'paragraph': return el('p', {}, ...inlineNodes(block.children, options));
        case 'heading': return el(`h${Math.min(6, 3 + block.level - shallowest)}`, {}, ...inlineNodes(block.children, options));
        case 'list': return el(
          block.ordered ? 'ol' : 'ul',
          block.ordered && block.start !== 1 ? { start: String(block.start) } : {},
          ...block.items.map((item) => el('li', {}, ...itemNodes(item, options, shallowest))),
        );
        case 'table': {
          const cell = (tag, inlines, column) => el(tag, {
            ...(tag === 'th' && { scope: 'col' }),
            ...(block.aligns[column] && { 'data-align': block.aligns[column] }),
          }, ...inlineNodes(inlines, options));
          return el('div', { class: 'answer-table', role: 'region', tabindex: '0', 'aria-label': options.labels.table },
            el('table', {},
              el('thead', {}, el('tr', {}, ...block.head.map((inlines, column) => cell('th', inlines, column)))),
              el('tbody', {}, ...block.rows.map((row) => el('tr', {}, ...row.map((inlines, column) => cell('td', inlines, column)))))));
        }
        case 'quote': return el('blockquote', {}, ...blockNodes(block.children, options, shallowest));
        case 'code': return el('pre', {}, el('code', {}, block.value));
        default: return el('hr');
      }
    });
  }

  /**
   * The module's one entry for the page. Always returns `<div class="answer-body">` and never throws. A source longer than
   * MAX_SOURCE, or any error while parsing or drawing, gives the same div with `data-plain` holding the source as one text
   * node (CSS: white-space: pre-wrap), which is what the page drew before this module. A non-string or empty source gives
   * an empty div; the caller handles an empty answer.
   * @param {string} source the answer, as the server sent it
   * @param {ViewOptions} options
   * @returns {HTMLDivElement}
   */
  function render(source, options) {
    const body = el('div', { class: 'answer-body' });
    if (typeof source !== 'string' || !source) return body;
    if (source.length <= MAX_SOURCE) {
      try {
        const blocks = parse(source);
        const nodes = blockNodes(blocks, options, shallowestHeading(blocks));
        body.append(...nodes);
        if (options.images?.length) {
          // Optional media must never downgrade the Markdown or leave placeholder IDs in the text.
          try {
            const groups = [...visualGroups(options, nodes.length)].sort(([a], [b]) => a - b);
            const ordered = groups.flatMap(([, items]) => items);
            for (const [at, items] of groups) {
              nodes[at - 1]?.after(gallery(items, ordered, options));
            }
          } catch {}
        }
        return body;
      } catch {}
    }
    return el('div', { class: 'answer-body', 'data-plain': '' }, source);
  }

  // ───────────────────────────────────────────────────────────── plain text

  /**
   * Links met while copying, listed after the answer. A messenger's linkifier can glue a Hangul particle or a closing
   * bracket onto an address in running text (`wr_id=804에서`), so an address goes on its own line instead.
   * @type {Map<string, string> | null}
   */
  let copiedLinks = null;

  /**
   * Inlines as words with no Markdown. The address of a link goes into `copiedLinks`. A citation "[1]" and a link whose words
   * already are its address stay as written, because the address is in the text.
   * @param {Inline[]} inlines
   * @returns {string}
   */
  function inlineText(inlines) {
    return inlines.map((node) => {
      switch (node.type) {
        case 'text':
        case 'code': return node.value;
        case 'break': return '\n';
        case 'link': {
          const words = inlineText(node.children);
          const address = node.href.replace(/^(?:mailto|tel):/i, '');
          if (!node.cite && words !== node.href && words !== address && !copiedLinks?.has(address)) copiedLinks?.set(address, words);
          return words;
        }
        default: return inlineText(node.children);
      }
    }).join('');
  }

  /** @param {Block} block */
  function blockText(block, depth) {
    switch (block.type) {
      case 'paragraph':
      case 'heading': return inlineText(block.children);
      case 'list': return block.items.map((item, at) => {
        const marker = block.ordered ? `${(block.start ?? 1) + at}.` : depth ? '-' : '•';
        return `${'  '.repeat(depth)}${marker} ${blocksText(item, depth + 1).trimStart()}`;
      }).join('\n');
      case 'table': return [block.head, ...block.rows].map((row) => row.map(inlineText).join(' | ')).join('\n');
      case 'quote': return blocksText(block.children, depth);
      case 'code': return block.value;
      default: return '';
    }
  }

  /** Blocks apart by a blank line; a heading sits right on what it heads, and a list item's blocks sit on each other. */
  function blocksText(blocks, depth) {
    let out = '';
    let previous = null;
    for (const block of blocks) {
      const text = blockText(block, depth);
      if (!text) continue;
      if (previous) out += previous.type === 'heading' || depth > 0 ? '\n' : '\n\n';
      out += text;
      previous = block;
    }
    return out;
  }

  /**
   * The answer as text to paste somewhere that shows no Markdown: headings and bullets stay lines and emphasis marks go. The
   * addresses of its links follow under `linksHeading`, and the sources of its pictures under `imagesHeading`.
   * A source drawn as plain text (see `render`) is returned as it is. Never throws.
   * @param {string} source the answer, as the server sent it
   * @param {{images?: Visual[], imagesHeading?: string, linksHeading?: string}} [options]
   * @returns {string}
   */
  function plainText(source, options = {}) {
    if (typeof source !== 'string') return '';
    let text = source;
    const links = new Map();
    if (source.length <= MAX_SOURCE) {
      copiedLinks = links;
      try {
        text = blocksText(parse(source), 0).trim();
      } catch {
        links.clear();
      } finally {
        copiedLinks = null;
      }
    }
    const listed = (heading, lines) => lines.length ? [heading, ...lines].filter(Boolean).join('\n') : '';
    const visuals = Array.isArray(options.images) ? options.images.map(visualOf).filter(Boolean) : [];
    return [
      text,
      listed(options.linksHeading, [...links].map(([address, words]) => `• ${words}: ${address}`)),
      listed(options.imagesHeading, visuals.map((visual) => `• ${visual.caption}: ${visual.source}`)),
    ].filter(Boolean).join('\n\n');
  }

  // ───────────────────────────────────────────────────────────── arrival stream

  /** The answer is already checked when it arrives, so it is played back, not generated: fast enough to read as typing. */
  const STREAM_MIN_CHARS_PER_SECOND = 1000;
  /** A long answer speeds up to finish inside this, so a student never waits on text the server already holds. */
  const STREAM_MAX_MS = 1200;
  /** Hidden by answer-view.css until the cursor reaches the element. A data attribute, since the page CSP blocks style attributes. */
  const PENDING = 'data-pending';
  const SCROLL_KEYS = new Set([' ', 'PageUp', 'PageDown', 'Home', 'End', 'ArrowUp', 'ArrowDown']);

  const isHighSurrogate = (code) => code >= 0xd800 && code <= 0xdbff;
  /** The first `count` UTF-16 units of `value`, never ending between the halves of a surrogate pair. */
  const prefixOf = (value, count) => value.slice(0, count > 0 && isHighSurrogate(value.charCodeAt(count - 1)) ? count - 1 : count);

  /**
   * The reveal cursor, in document order. Every element after `root` costs 0 characters and appears when the cursor reaches
   * it; every text node costs its length and fills in; whitespace-only text costs 0. Because progress is a pure function of
   * elapsed time, a background tab whose frames paused shows the whole card on its next frame.
   * @typedef {{node: Node, at: number, text?: string, cost?: number}} RevealStep
   * @param {Element} root
   * @returns {{steps: RevealStep[], total: number}}
   */
  function revealPlan(root) {
    const steps = [];
    let total = 0;
    const walk = (parent) => {
      for (const node of parent.childNodes) {
        if (node.nodeType === 1) {
          steps.push({ node, at: total });
          walk(node);
        } else if (node.nodeType === 3) {
          const cost = node.data.trim() ? node.data.length : 0;
          steps.push({ node, at: total, text: node.data, cost });
          total += cost;
        }
      }
    };
    walk(root);
    return { steps, total };
  }

  /**
   * Plays the already-rendered `root` onto the screen over a fraction of a second, and returns a function that finishes it
   * at once. The final DOM is exactly what `render` built. Reduced motion and forced colours both show the complete text immediately.
   * While it runs `root` has aria-busy="true"; a click or key press inside it, or a text selection in it, finishes it.
   * While the student has not scrolled, the page follows the growing card, never moving the card's top above the page's
   * scroll-padding (its sticky top bar). A wheel, touch, press or scroll key stops the following.
   * @param {Element} root
   * @param {{now?: () => number, frame?: (run: () => void) => () => void, win?: Window}} [options] a fake clock for tests
   * @returns {() => void}
   */
  function stream(root, options = {}) {
    const win = options.win ?? globalThis.window;
    if (win?.matchMedia?.('(prefers-reduced-motion: reduce)').matches || win?.matchMedia?.('(forced-colors: active)').matches) {
      return () => {};
    }
    const now = options.now ?? (() => performance.now());
    const frame = options.frame ?? ((run) => { const id = requestAnimationFrame(run); return () => cancelAnimationFrame(id); });
    const { steps, total } = revealPlan(root);
    const rate = Math.max(STREAM_MIN_CHARS_PER_SECOND, total / (STREAM_MAX_MS / 1000));
    const startedAt = now();
    let next = 0;
    let done = false;
    let following = !!win;
    let cancelFrame = () => {};

    /** Shows everything the cursor has passed once it stands at `count` characters. */
    const advance = (count) => {
      for (; next < steps.length; next++) {
        const step = steps[next];
        if (step.at > count) return;
        if (step.text === undefined) step.node.removeAttribute(PENDING);
        else if (count - step.at < step.cost) return void (step.node.data = prefixOf(step.text, count - step.at));
        else step.node.data = step.text;
      }
    };

    let topSpace = null;
    let bottomSpace = 0;

    const follow = () => {
      if (topSpace === null) {
        const page = win.getComputedStyle(win.document.documentElement);
        const own = win.getComputedStyle(root);
        const px = (value) => parseFloat(value) || 0;
        topSpace = px(page.scrollPaddingTop) + px(own.scrollMarginTop);
        bottomSpace = px(page.scrollPaddingBottom) + px(own.scrollMarginBottom);
      }
      const rect = root.getBoundingClientRect();
      const scroll = Math.min(rect.bottom - (win.innerHeight - bottomSpace), rect.top - topSpace);
      if (scroll > 0) win.scrollBy({ top: scroll, behavior: 'instant' });
    };

    const stopFollowing = () => { following = false; };
    const onScrollKey = (event) => { if (SCROLL_KEYS.has(event.key)) following = false; };
    const onSelection = () => {
      const selection = win.document.getSelection();
      if (selection && !selection.isCollapsed && root.contains(selection.anchorNode)) finish();
    };
    const listeners = [[root, 'click', () => finish()], [root, 'keydown', () => finish()]];
    if (win) {
      listeners.push(
        [win.document, 'selectionchange', onSelection],
        [win, 'wheel', stopFollowing, { passive: true }],
        [win, 'touchstart', stopFollowing, { passive: true }],
        [win, 'pointerdown', stopFollowing, { passive: true }],
        [win, 'keydown', onScrollKey],
      );
    }

    function finish() {
      if (done) return;
      done = true;
      cancelFrame();
      advance(Infinity);
      for (const [target, type, listener, flags] of listeners) target.removeEventListener(type, listener, flags);
      root.removeAttribute('aria-busy');
    }

    const tick = () => {
      const count = Math.floor(((now() - startedAt) / 1000) * rate);
      if (count >= total) finish();
      else advance(count);
      if (following) follow();
      if (!done) cancelFrame = frame(tick);
    };

    for (const { node, text } of steps) {
      if (text === undefined) node.setAttribute(PENDING, '');
      else node.data = '';
    }
    root.setAttribute('aria-busy', 'true');
    for (const [target, type, listener, flags] of listeners) target.addEventListener(type, listener, flags);
    advance(0);
    if (total === 0) finish();
    else cancelFrame = frame(tick);
    return finish;
  }

  return Object.freeze({ render, plainText, stream, parse, safeHref });
})();

if (typeof module === 'object' && module.exports) module.exports = AnswerView;
