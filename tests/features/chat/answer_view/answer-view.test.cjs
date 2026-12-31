'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { fakeDocument, fakeIcon } = require('./fake-dom.cjs');

const SOURCE_FILE = path.join(__dirname, '../../../../app/frontend/features/chat/answer-view.js');
const { cases } = JSON.parse(fs.readFileSync(path.join(__dirname, 'cases.json'), 'utf8'));
const corpus = JSON.parse(fs.readFileSync(path.join(__dirname, 'corpus.json'), 'utf8'));

globalThis.document = fakeDocument();
const AnswerView = require(SOURCE_FILE);
const LABELS = { newTab: '새 탭에서 열림', table: '표' };
const OPTIONS = { labels: LABELS, icon: fakeIcon(document) };

const ALLOWED_TAGS = new Set('div p br strong em del code pre a span svg use h3 h4 h5 h6 ul ol li table thead tbody tr th td blockquote hr'.split(' '));
const ALLOWED_ATTRIBUTES = new Set(['class', 'href', 'target', 'rel', 'role', 'tabindex', 'aria-label', 'aria-hidden', 'scope', 'data-align', 'start', 'data-plain']);

const view = (answer) => AnswerView.render(answer, OPTIONS);
const isHidden = (node) => node.nodeType === 1 && (node.getAttribute('class') === 'visually-hidden' || node.tagName === 'svg');

/** The words a student reads inside a node: no icon, no spoken label. */
function visibleText(node) {
  if (node.nodeType === 3) return node.data;
  return isHidden(node) ? '' : node.childNodes.map(visibleText).join('');
}

/** Visible text with each link's destination after its words, to check that no letter of the source was dropped. */
function textWithDestinations(node) {
  if (node.nodeType === 3) return node.data;
  if (isHidden(node)) return '';
  const inner = node.childNodes.map(textWithDestinations).join('');
  return node.tagName === 'a' ? inner + node.getAttribute('href') : inner;
}

function observe(root) {
  const all = root.descendants();
  return {
    tags: all.map((node) => node.tagName),
    links: all.filter((node) => node.tagName === 'a').map((a) => ({
      text: visibleText(a),
      href: a.getAttribute('href'),
      target: a.getAttribute('target'),
      rel: a.getAttribute('rel'),
      spoken: a.descendants().filter((n) => n.getAttribute('class') === 'visually-hidden').map((n) => n.textContent),
      icons: a.descendants().filter((n) => n.tagName === 'svg').length,
      nestedLinks: a.descendants().filter((n) => n.tagName === 'a').length,
    })),
    text: visibleText(root),
    headings: all.filter((node) => /^h[1-6]$/.test(node.tagName)).map((node) => node.tagName),
    attributes: all.flatMap((node) => [...node.attributes.keys()]),
    all,
  };
}

function lettersSurvive(source, root) {
  const expected = [...source.replace(/<br\s*\/?>/gi, '\n').matchAll(/\p{L}/gu)].map((m) => m[0]);
  const actual = textWithDestinations(root);
  let at = 0;
  for (const letter of expected) {
    at = actual.indexOf(letter, at);
    if (at < 0) return false;
    at++;
  }
  return true;
}

function assertSafeTree(seen, source, label) {
  for (const tag of seen.tags) assert.ok(ALLOWED_TAGS.has(tag), `${label}: unexpected <${tag}>`);
  for (const name of seen.attributes) assert.ok(ALLOWED_ATTRIBUTES.has(name), `${label}: unexpected attribute ${name}`);
  for (const link of seen.links) {
    assert.ok(AnswerView.safeHref(link.href), `${label}: href passes the link policy: ${link.href}`);
    assert.ok(source.includes(link.href), `${label}: href is a substring of the answer, unchanged: ${link.href}`);
    assert.equal(link.nestedLinks, 0, `${label}: links do not nest`);
    if (/^https?:/i.test(link.href)) {
      assert.equal(link.target, '_blank', `${label}: web link opens in a new tab`);
      assert.equal(link.rel, 'noopener noreferrer', `${label}: web link has noopener noreferrer`);
      assert.deepEqual(link.spoken, [` (${LABELS.newTab})`], `${label}: web link says it opens in a new tab`);
      assert.equal(link.icons, 1, `${label}: web link carries the external icon`);
    } else {
      assert.equal(link.target, null, `${label}: ${link.href} stays in the same tab`);
    }
  }
}

for (const { id, answer, expect } of cases) {
  test(`case ${id}: what a student sees`, () => {
    const root = view(answer);
    const seen = observe(root);
    assert.equal(root.getAttribute('data-plain'), null, 'the answer was drawn as Markdown, not as the plain fallback');
    assertSafeTree(seen, answer, id);
    assert.deepEqual(seen.links.map((l) => [l.text, l.href]), expect.links ?? [], 'links are exactly [text, destination] in order');
    for (const tag of expect.tags ?? []) assert.ok(seen.tags.includes(tag), `draws a <${tag}>`);
    for (const tag of expect.noElements ?? []) assert.ok(!seen.tags.includes(tag), `draws no <${tag}>`);
    for (const literal of expect.noLiteral ?? []) assert.ok(!seen.text.includes(literal), `no stray ${JSON.stringify(literal)} on screen`);
    for (const kept of expect.textKept ?? []) assert.ok(seen.text.includes(kept), `keeps ${JSON.stringify(kept)} as visible text`);
    if (expect.headings) assert.deepEqual(seen.headings, expect.headings, 'heading levels start at h3 and keep the answer hierarchy');
    if (expect.blocks) assert.deepEqual(root.children.map((c) => c.tagName), expect.blocks, 'top-level blocks');
    if (expect.single) assert.equal(root.children.length, 1, 'a simple answer is one paragraph');
    if (expect.tables !== undefined) assert.equal(seen.tags.filter((t) => t === 'table').length, expect.tables, 'table count');
    if (expect.aligns) {
      const header = seen.all.filter((n) => n.tagName === 'th');
      assert.deepEqual(header.map((th) => th.getAttribute('data-align')), expect.aligns, 'column alignment');
    }
    if (expect.orderedStarts) {
      const lists = seen.all.filter((n) => n.tagName === 'ol');
      assert.deepEqual(lists.map((ol) => Number(ol.getAttribute('start') ?? 1)), expect.orderedStarts, 'ordered list starts');
    }
    assert.ok(lettersSurvive(answer, root), 'every letter of the answer is still on the page, in order');
  });
}

test('table scroller is a labelled, focusable region and carries no style attribute', () => {
  const seen = observe(view('| a | b |\n|---|---|\n| 1 | 2 |'));
  const region = seen.all.find((n) => n.tagName === 'div' && n.getAttribute('class') === 'answer-table');
  assert.equal(region.getAttribute('role'), 'region');
  assert.equal(region.getAttribute('tabindex'), '0');
  assert.equal(region.getAttribute('aria-label'), LABELS.table);
  assert.ok(!seen.attributes.includes('style'), 'no style attribute anywhere');
  assert.deepEqual(seen.all.filter((n) => n.tagName === 'th').map((n) => n.getAttribute('scope')), ['col', 'col']);
});

test('a short answer stays one paragraph and an item with one paragraph draws without it', () => {
  const root = view('- 하나\n- 둘');
  assert.deepEqual(observe(root).tags, ['ul', 'li', 'li']);
  assert.equal(observe(view('안녕하세요')).tags.join(), 'p');
});

test('saved answers without completion draw the way the page used to, line for line', () => {
  const seen = observe(view('첫 줄\n둘째 줄\n셋째 줄'));
  assert.deepEqual(seen.tags, ['p', 'br', 'br']);
  assert.equal(seen.text, '첫 줄둘째 줄셋째 줄');
});

test('corpus replay: the four saved Gemini answers draw as Markdown with every URL linked as written', () => {
  const entries = Object.entries(corpus);
  assert.equal(entries.length, 4, 'four saved answers');
  for (const [name, answer] of entries) {
    const root = view(answer);
    const seen = observe(root);
    assert.equal(root.getAttribute('data-plain'), null, `${name}: no plain fallback`);
    assert.ok(!seen.text.includes('**'), `${name}: no literal ** left`);
    assert.ok(!/^#{1,6} /m.test(seen.text), `${name}: no literal heading marker left`);
    assertSafeTree(seen, answer, name);
    for (const link of seen.links) if (/^https?:/.test(link.text)) assert.equal(link.text, link.href, `${name}: a bare URL shows its destination`);
    for (const [url] of answer.matchAll(/https?:\/\/[A-Za-z0-9\-._~:/?#@!$&'*+,;=%]+/g)) {
      const want = url.replace(/[.,;:)]+$/, '');
      assert.ok(seen.links.some((l) => l.href.startsWith(want)), `${name}: ${want} is linked`);
    }
    assert.ok(lettersSurvive(answer, root), `${name}: no letter lost`);
  }
});

test('safeHref link policy', () => {
  const accepted = [
    'https://www.bufs.ac.kr/',
    'http://bufs.ac.kr/x?a=1&b=통학',
    'HTTPS://WWW.BUFS.AC.KR/A',
    'https://www.bufs.ac.kr/bbs/board.php?bo_table=camp_guide&sca=통학버스안내',
    'https://www.bufs.ac.kr/a%20b',
    'mailto:welfare@bufs.ac.kr',
    'tel:+82-51-509-5160',
  ];
  const rejected = [
    'javascript:alert(1)', 'JaVaScRiPt:alert(1)', 'java\tscript:alert(1)', ' javascript:alert(1)', 'data:text/html,x', 'vbscript:x',
    'file:///C:/Windows', 'blob:https://a.kr/x', 'ftp://a.kr/x', '/bbs/x', '//evil.example', 'bbs/x', 'www.bufs.ac.kr', 'bufs.ac.kr',
    'downloads/visuals/a.png', 'https://', 'http:evil', 'https:///x', 'https:/x', 'https://a b.kr', 'https://bufs.ac.kr@evil.example/',
    'https://user:pass@bufs.ac.kr/', 'https://a.kr/\u0000', 'https://a.kr/\nb', '', null, undefined, 42, {},
  ];
  for (const raw of accepted) assert.equal(AnswerView.safeHref(raw), raw, `accepts ${raw} unchanged`);
  for (const raw of rejected) assert.equal(AnswerView.safeHref(raw), null, `rejects ${JSON.stringify(raw)}`);
});

function hrefsOf(source) {
  const hrefs = [];
  const visit = (nodes) => nodes.forEach((n) => {
    if (n.type === 'link') hrefs.push(n.href);
    visit(n.children ?? []);
    (n.items ?? []).forEach(visit);
    (n.head ?? []).forEach(visit);
    (n.rows ?? []).forEach((row) => row.forEach(visit));
  });
  visit(AnswerView.parse(source));
  return hrefs;
}

test('a bare URL ends where the address ends, not where a Korean particle begins', () => {
  const base = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_sch&wr_id=804';
  const rows = [
    [`${base}에서 확인하세요`, base],
    [`${base} 에서 확인하세요`, base],
    [`(${base}&a=1)를 보세요`, `${base}&a=1`],
    [`(${base})에는`, base],
    [`${base}.`, base],
    ['https://www.bufs.ac.kr/bbs/board.php?bo_table=camp_guide&sca=통학버스안내', 'https://www.bufs.ac.kr/bbs/board.php?bo_table=camp_guide&sca=통학버스안내'],
    ['https://www.bufs.ac.kr/한글/파일.pdf', 'https://www.bufs.ac.kr/한글/파일.pdf'],
    ['https://www.bufs.ac.kr/2026학년도', 'https://www.bufs.ac.kr/2026학년도'],
    ['https://www.bufs.ac.kr/bbs/board.php?sca=TOPIK장학금', 'https://www.bufs.ac.kr/bbs/board.php?sca=TOPIK장학금'],
    ['https://www.bufs.ac.kr/file/2026학년도.pdf를 받으세요', 'https://www.bufs.ac.kr/file/2026학년도.pdf'],
    ['https://en.wikipedia.org/wiki/Busan_(disambiguation).', 'https://en.wikipedia.org/wiki/Busan_(disambiguation)'],
    ['“https://www.bufs.ac.kr/a”라고', 'https://www.bufs.ac.kr/a'],
    ['「https://www.bufs.ac.kr/a」참고', 'https://www.bufs.ac.kr/a'],
    ['see https://www.bufs.ac.kr/a, then', 'https://www.bufs.ac.kr/a'],
    // Known misses, pinned as they behave: the Korean after "/" or "=" is read as part of the address.
    ['https://www.bufs.ac.kr/에서 보세요', 'https://www.bufs.ac.kr/에서'],
    ['https://www.bufs.ac.kr/bbs/board.php?stx=휴학을 찾으세요', 'https://www.bufs.ac.kr/bbs/board.php?stx=휴학을'],
  ];
  for (const [source, href] of rows) assert.deepEqual(hrefsOf(source), [href], source);
});

test('bare URL starts only at http(s):// that is not glued to a word', () => {
  assert.deepEqual(hrefsOf('xhttps://a.kr/x'), []);
  assert.deepEqual(hrefsOf('www.bufs.ac.kr bufs.ac.kr'), []);
  assert.deepEqual(hrefsOf('http://a.kr/x'), ['http://a.kr/x']);
  assert.deepEqual(hrefsOf('HTTPS://A.KR/X'), ['HTTPS://A.KR/X']);
});

test('delimited spans that fail the policy stay whole text and are never rescanned', () => {
  for (const source of ['<https://a.kr/x y>', '[x](https://exa mple.com)', '[c](https://bufs.ac.kr@evil.example/)', '<javascript:alert(1)>', '[x](https://a.kr/ "t" extra)']) {
    const seen = observe(view(source));
    assert.deepEqual(seen.links, [], `${source}: no link`);
    assert.equal(seen.text, source, `${source}: shown in full`);
  }
});

test('markdown links, autolinks, images and references', () => {
  assert.deepEqual(hrefsOf('[a](https://a.kr/x "title")'), ['https://a.kr/x']);
  assert.deepEqual(hrefsOf('[a](<https://a.kr/x y>)'), []);
  assert.deepEqual(hrefsOf('<https://a.kr/x?y=통학>'), ['https://a.kr/x?y=통학']);
  assert.deepEqual(hrefsOf('![alt](https://a.kr/p.png)'), ['https://a.kr/p.png']);
  assert.deepEqual(hrefsOf('[연락](mailto:a@bufs.ac.kr) [전화](tel:+82515095160)'), ['mailto:a@bufs.ac.kr', 'tel:+82515095160']);
  assert.deepEqual(hrefsOf('[https://a.kr](https://b.kr)'), ['https://b.kr']);
  assert.deepEqual(hrefsOf('[1] and [2]\n\n[1]: https://a.kr/1'), ['https://a.kr/1', 'https://a.kr/1']);
  assert.deepEqual(hrefsOf('[A]: https://a.kr/a "t"\nsee [a]'), ['https://a.kr/a', 'https://a.kr/a']);
  assert.deepEqual(hrefsOf('[x](https://a.kr/a_(b))'), ['https://a.kr/a_(b)']);
  const mail = observe(view('[연락](mailto:a@bufs.ac.kr)')).links[0];
  assert.deepEqual([mail.target, mail.rel, mail.icons], [null, null, 0], 'mailto stays in the same tab, without the new-tab marks');
});

test('parentheses in link labels after a newline do not interfere with the destination', () => {
  const seen = observe(view('공지\n[안내 (수정](https://a.kr/notice)'));
  assert.equal(seen.links[0].text, '안내 (수정');
  assert.equal(seen.links[0].href, 'https://a.kr/notice');
});

test('shorter or different fence markers cannot turn code into citation definitions', () => {
  for (const marker of ['```', '~~~', '````js']) {
    const source = ['See [1]', '````', marker, '[1]: https://a.kr/inside', '````', '[1]: https://a.kr/real'].join('\n');
    assert.deepEqual(hrefsOf(source), ['https://a.kr/real', 'https://a.kr/real']);
  }
});

test('raw HTML never becomes elements, and <br> is a break', () => {
  const seen = observe(view('<script>alert(1)</script><img src=x onerror=alert(1)><b>x</b>\n<style>a{}</style> a<br>b<BR/>c'));
  assert.deepEqual([...new Set(seen.tags)], ['p', 'br']);
  assert.ok(seen.text.includes('<script>alert(1)</script>') && seen.text.includes('<img src=x onerror=alert(1)>'));
  assert.equal(seen.tags.filter((t) => t === 'br').length, 3, 'one newline and two <br> variants');
});

test('emphasis pairs by position, so Korean particles after the closer do not break it', () => {
  const strong = (source) => observe(view(source)).tags.filter((t) => t === 'strong').length;
  assert.equal(strong('**“신청완료”**이라고'), 1);
  assert.equal(strong('**「매뉴얼(대학용)」(2026. 9.)**이'), 1);
  assert.equal(strong('**`[신청완료]`**을'), 1);
  assert.equal(observe(view('**`[신청완료]`**')).tags.join(), 'p,strong,code');
  assert.equal(observe(view('***굵게 기울임***')).tags.join(), 'p,strong,em');
  assert.equal(observe(view('~~지난 일정~~')).tags.join(), 'p,del');
  assert.equal(observe(view('*(예산에 따라)* 조기 종료')).tags.join(), 'p,em');
  for (const literal of ['5 * 3 = 15 * 2', '필수* 항목', '*필수', '**a\nb**', 'snake_case_name _x_ __y__', 'a ** b ** c', 'a **** b', '~~a', 'a ' + '*'.repeat(9) + ' b']) {
    const seen = observe(view(literal));
    assert.ok(!seen.tags.some((t) => ['strong', 'em', 'del'].includes(t)), `${JSON.stringify(literal)} stays plain`);
    assert.equal(seen.text, literal.replace(/\n/g, ''), `${JSON.stringify(literal)} keeps its characters`);
  }
});

test('a web address alone in backticks is actionable, including Gemini’s older shuttle notice', () => {
  assert.deepEqual(hrefsOf('Previous: `https://campus.test/bus/12`\nCurrent: https://campus.test/bus/17'),
    ['https://campus.test/bus/12', 'https://campus.test/bus/17']);
  assert.deepEqual(hrefsOf('`D118` `https://a.kr/ with text` `javascript:alert(1)` `https://u@a.kr`'), []);
  assert.deepEqual(hrefsOf('[`https://a.kr`](https://b.kr)'), ['https://b.kr']);
  assert.deepEqual(hrefsOf('```\nhttps://a.kr/\n```'), []);
});

test('other code spans are literal and line-bound', () => {
  const seen = observe(view('`**x** [a](https://a.kr)` and ``a ` b`` and `open\nclosed` and ```'));
  assert.equal(seen.links.length, 0);
  assert.equal(seen.tags.filter((t) => t === 'code').length, 2);
  assert.ok(seen.text.includes('**x** [a](https://a.kr)') && seen.text.includes('a ` b') && seen.text.includes('`open'));
});

test('a line that looks like a date is text, a list item that holds a date stays an item', () => {
  const tagsOf = (source) => observe(view(source)).tags.filter((t) => ['ol', 'ul', 'li', 'p'].includes(t)).join();
  assert.equal(tagsOf('12. 20.(일) 마감'), 'p');
  assert.equal(tagsOf('2026. 10. 30.(금) ~ 2026. 11. 12.(목)까지 신청'), 'p');
  assert.equal(tagsOf('2026. 10. 30.(금)'), 'p');
  assert.equal(tagsOf('1. 2026. 10. 30.(금): 신청 시작\n2. 2026. 11. 12.(목): 신청 마감'), 'ol,li,li');
  assert.equal(tagsOf('1. 12월 신청\n2. 1월 선발'), 'ol,li,li');
  assert.equal(tagsOf('- 12. 20.(일) 마감'), 'ul,li');
});

test('heading levels start at h3 whatever level the model used', () => {
  const levels = (source) => observe(view(source)).headings.join();
  assert.equal(levels('# a\n## b\n### c'), 'h3,h4,h5');
  assert.equal(levels('### a\n#### b'), 'h3,h4');
  assert.equal(levels('###### a'), 'h3');
  assert.equal(levels('## a\n# b'), 'h4,h3');
  assert.equal(levels('# a\n###### b'), 'h3,h6');
  assert.equal(levels('#태그 아님\n#'), '');
  assert.equal(levels('> ## in quote\n\n- ### in list'), 'h3,h4');
});

test('lists nest at the 2, 3 and 4 spaces Gemini uses, and a line back at the margin ends the list', () => {
  for (const indent of [2, 3, 4]) {
    const pad = ' '.repeat(indent);
    const seen = observe(view(`- 가\n${pad}- 나\n${pad}- 다\n- 라\n${pad}* 마`));
    assert.equal(seen.tags.join(), 'ul,li,ul,li,li,li,ul,li', `bullets at ${indent} spaces`);
  }
  const ordered = observe(view('1. **신청**\n   - [공지](https://a.kr/x)\n2. **발표**\n   - 12월'));
  assert.equal(ordered.tags.filter((t) => t === 'ol').length, 1);
  assert.equal(ordered.tags.filter((t) => t === 'ul').length, 2);
  assert.equal(observe(view('- 가\n- 나\n끝 줄')).tags.join(), 'ul,li,li,p');
  assert.equal(observe(view('3. 셋째\n4. 넷째')).all[0].getAttribute('start'), '3');
  assert.equal(observe(view('- 가\n\n  이어지는 문단\n- 나')).tags.join(), 'ul,li,p,p,li');
});

test('tables need a delimiter row, pad short rows and keep extra cells', () => {
  assert.equal(observe(view('a | b\nno delimiter')).tags.includes('table'), false);
  const padded = observe(view('| a | b | c |\n|---|---|---|\n| 1 |\n| 1 | 2 | 3 | 4 | 5 |'));
  assert.equal(padded.tags.filter((t) => t === 'td').length, 6, 'two body rows of three cells');
  assert.ok(padded.text.includes('3 | 4 | 5'), 'extra cells fold into the last cell, nothing is lost');
  const escaped = observe(view('| a | `x|y` | c\\|d |\n|---|---|---|\n| 1 | 2 | 3 |'));
  assert.equal(escaped.tags.filter((t) => t === 'th').length, 3);
  assert.ok(escaped.text.includes('c|d'));
});

test('quotes, rules and fenced code', () => {
  assert.equal(observe(view('> 인용 **강조**\n> 둘째 줄')).tags.join(), 'blockquote,p,strong,br');
  assert.equal(observe(view('위\n\n---\n\n아래')).tags.join(), 'p,hr,p');
  const code = observe(view('```js\nconst a = "**x**";\n```\n끝'));
  assert.equal(code.tags.join(), 'pre,code,p');
  assert.ok(code.text.includes('const a = "**x**";'));
  assert.equal(observe(view('```\n열린 채로 끝')).tags.join(), 'pre,code');
  assert.equal(observe(view('    들여쓴 평문')).tags.join(), 'p', 'indented text is not a code block');
});

test('render never throws and guards its input', () => {
  assert.equal(view('').childNodes.length, 0);
  for (const odd of [null, undefined, 42, {}, ['x']]) assert.equal(view(odd).childNodes.length, 0, `${String(odd)} gives an empty body`);
  assert.equal(observe(view('a\r\nb\rc')).tags.filter((t) => t === 'br').length, 2, 'CR and CRLF are newlines');
  const huge = 'a'.repeat(200_001);
  const plain = view(huge);
  assert.equal(plain.getAttribute('data-plain'), '');
  assert.equal(plain.textContent, huge);
  const broken = AnswerView.render('ok', { labels: LABELS, icon: null });
  assert.equal(broken.getAttribute('data-plain'), null, 'no link, so the icon is never needed');
  const failing = AnswerView.render('https://a.kr/x', { labels: LABELS, icon: () => { throw new Error('icon failed'); } });
  assert.equal(failing.getAttribute('data-plain'), '', 'a draw error falls back to plain text');
  assert.equal(failing.textContent, 'https://a.kr/x');
});

test('the module never names a markup sink and writes href once', () => {
  const source = fs.readFileSync(SOURCE_FILE, 'utf8');
  for (const sink of ['innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'DOMParser', 'createContextualFragment', 'eval(', 'new Function', 'srcdoc', '.style', 'setAttributeNS']) {
    assert.ok(!source.includes(sink), `answer-view.js does not use ${sink}`);
  }
  assert.equal(source.match(/setAttribute\('href'/g).length, 1, 'one place writes href');
});

function mulberry32(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Measured on this machine on 2026-12-20 (Node 24): 500 fuzz strings in 35 ms, the slowest 100 KB hostile pattern in 52 ms. Budgets are 5x. */
const FUZZ_BUDGET_MS = 200;
const HOSTILE_BUDGET_MS = 300;

const FUZZ_MARKUP = ['*', '**', '***', '~~', '`', '``', '[', ']', '(', ')', '<', '>', '!', '\\', '|', '|---|', '#', '## ', '- ', '1. ', '> ', '\n', '\n\n',
  '  ', '    ', '<br>', '<br/>', '&', ':', '.', 'http://', 'https://www.bufs.ac.kr/a?b=1', 'https://a.kr/', 'javascript:alert(1)', '](https://www.bufs.ac.kr/x)',
  '[1]: https://www.bufs.ac.kr/r', '[1]', '<script>', '</script>', '<img src=x onerror=1>', '\n```\n', '<https://a.kr/z>', '-', '12. 20.', '_'];
const FUZZ_WORDS = ['장학금', '신청', 'abc', 'Hello', '에서', '를', '2026', '마감'];

function fuzzString(random) {
  const parts = [];
  for (let n = 3 + Math.floor(random() * 28); n > 0; n--) {
    const pool = random() < 0.55 ? FUZZ_MARKUP : FUZZ_WORDS;
    parts.push(pool[Math.floor(random() * pool.length)], random() < 0.4 ? ' ' : '');
  }
  return parts.join('');
}

test('seeded fuzz: no throw, only allowed elements, every href a policy-passing substring, no letter lost', () => {
  const random = mulberry32(20261220);
  let elapsed = 0;
  for (let n = 0; n < 500; n++) {
    const source = fuzzString(random);
    const begun = performance.now();
    const root = view(source);
    elapsed += performance.now() - begun;
    assert.equal(root.getAttribute('data-plain'), null, `#${n} ${JSON.stringify(source)}: drawn, not the fallback`);
    assertSafeTree(observe(root), source, `#${n} ${JSON.stringify(source)}`);
    assert.ok(lettersSurvive(source, root), `#${n} ${JSON.stringify(source)}: no letter lost`);
  }
  assert.ok(elapsed < FUZZ_BUDGET_MS, `500 strings rendered in ${elapsed.toFixed(0)} ms, under ${FUZZ_BUDGET_MS} ms`);
});

test('hostile input stays linear: each pattern at 100 KB draws in bounded time and never takes the fallback', () => {
  const patterns = {
    stars: '*'.repeat(100_000),
    'open stars': '**a '.repeat(25_000),
    'single stars': '*a '.repeat(33_000),
    'nested emphasis': '*a **b '.repeat(14_000),
    'open brackets': '['.repeat(100_000),
    'nested brackets': '['.repeat(50_000) + ']'.repeat(10),
    'link starts': '[x]('.repeat(25_000),
    'link starts with closer': '[x](a '.repeat(16_000) + ')',
    backticks: '`'.repeat(100_000),
    'mixed backticks': '`a ``b ```c '.repeat(9_000),
    'angle brackets': '<a '.repeat(33_000),
    autolinks: '<https://a.kr/'.repeat(7_000),
    pipes: '|'.repeat(100_000),
    'table rows': '|a|b|\n|-|-|\n' + '|1|2|3|4|\n'.repeat(11_000),
    quotes: '> '.repeat(40_000) + 'x',
    'deep list': Array.from({ length: 300 }, (_, n) => `${' '.repeat(n * 2)}- x`).join('\n'),
    urls: 'https://a.kr/'.repeat(8_000),
    'urls with parens': 'https://a.kr/(('.repeat(8_000),
    'URL with trailing brackets': 'https://a.kr/x' + ')]'.repeat(50_000),
    'emphasis around links': '*[a](https://a.kr/x) '.repeat(5_000),
    'long lines': ('word '.repeat(5_000) + '\n').repeat(4),
  };
  for (const [name, source] of Object.entries(patterns)) {
    const started = performance.now();
    const root = view(source);
    const elapsed = performance.now() - started;
    assert.equal(root.getAttribute('data-plain'), null, `${name}: drawn, not the fallback`);
    assert.ok(elapsed < HOSTILE_BUDGET_MS, `${name}: ${elapsed.toFixed(0)} ms, under ${HOSTILE_BUDGET_MS} ms`);
  }
});

// ───────────────────────────────────────────────────────────── arrival stream

const LONG_ANSWER = [
  '## 2027학년도 1학기 장학금 안내',
  '',
  '신청 기간은 **2월 3일부터 2월 14일까지**입니다. 자세한 내용은 [장학 공지](https://www.bufs.ac.kr/notice?id=804)에서 확인하세요.',
  '',
  ...Array.from({ length: 6 }, (_, n) => `- ${n + 1}번째 서류는 학과 사무실에서 받을 수 있고, 제출은 온라인으로도 가능합니다. 😀`),
  '',
  '| 구분 | 대상 | 마감 |',
  '|---|---|---|',
  ...Array.from({ length: 6 }, (_, n) => `| 장학 ${n + 1} | 재학생 전원 | 2월 ${n + 10}일 |`),
  '',
  '문의는 학생지원팀으로 해 주세요. '.repeat(20),
].join('\n');

/** A card shaped like the page's: heading, the rendered body, a stats line. */
function card(answer) {
  const root = document.createElement('section');
  const text = (value) => { const p = document.createElement('p'); p.append(document.createTextNode(value)); return p; };
  const heading = document.createElement('h2');
  heading.append(document.createTextNode('결과'));
  root.append(heading, view(answer), text('단계 1 · 비용 $0.001'));
  return root;
}

function fakeClock() {
  let time = 1000;
  let pending = null;
  return {
    now: () => time,
    frame: (run) => { pending = run; return () => { pending = null; }; },
    get waiting() { return pending !== null; },
    /** One animation frame, `ms` later. */
    tick(ms) {
      time += ms;
      const run = pending;
      pending = null;
      run?.();
    },
  };
}

const shape = (node) => (node.nodeType === 3 ? node.data : { tag: node.tagName, attrs: [...node.attributes].sort(), kids: node.childNodes.map(shape) });
/** What a student can read now: text outside any element still waiting for the cursor. */
const shown = (node) => (node.nodeType === 3 ? node.data : node.getAttribute('data-pending') !== null ? '' : node.childNodes.map(shown).join(''));
const pendingElements = (root) => root.descendants().filter((node) => node.getAttribute('data-pending') !== null);
const lengthOf = (answer) => shown(card(answer)).length;

test('stream: finishing leaves exactly the DOM render builds, with no marker and no aria-busy left', () => {
  for (const answer of [LONG_ANSWER, ...Object.values(corpus), ...cases.map((c) => c.answer), '😀😀😀', '']) {
    const instant = card(answer);
    const streamed = card(answer);
    const clock = fakeClock();
    AnswerView.stream(streamed, { now: clock.now, frame: clock.frame });
    while (clock.waiting) clock.tick(16);
    assert.deepEqual(shape(streamed), shape(instant), `${JSON.stringify(answer.slice(0, 30))}: the final DOM equals the instant render`);
  }
});

test('stream: the first paint shows nothing of the answer, and aria-busy is on until the end', () => {
  const root = card(LONG_ANSWER);
  const clock = fakeClock();
  AnswerView.stream(root, { now: clock.now, frame: clock.frame });
  assert.equal(root.getAttribute('aria-busy'), 'true', 'busy while playing');
  assert.equal(shown(root), '', 'no word is visible before the first frame');
  assert.ok(pendingElements(root).length > 10, 'every element waits for the cursor');
  clock.tick(100);
  assert.equal(root.getAttribute('aria-busy'), 'true', 'still busy mid-stream');
  while (clock.waiting) clock.tick(16);
  assert.equal(root.getAttribute('aria-busy'), null, 'busy cleared at the end');
});

test('stream: elements appear in document order and the visible text only ever grows as a prefix', () => {
  const root = card(LONG_ANSWER);
  const order = root.descendants();
  const full = shown(card(LONG_ANSWER));
  const clock = fakeClock();
  AnswerView.stream(root, { now: clock.now, frame: clock.frame });
  let previous = '';
  let frames = 0;
  while (clock.waiting) {
    const waiting = new Set(pendingElements(root));
    const firstWaiting = order.findIndex((node) => waiting.has(node));
    assert.ok(order.slice(firstWaiting < 0 ? order.length : firstWaiting).every((node) => waiting.has(node)), 'every element after the first waiting one waits too');
    const now = shown(root);
    assert.ok(full.startsWith(now), `frame ${frames}: the visible text is a prefix of the answer`);
    assert.ok(now.startsWith(previous) && now.length >= previous.length, `frame ${frames}: the visible text never shrinks`);
    previous = now;
    frames++;
    clock.tick(16);
  }
  assert.ok(frames > 20, `the text arrives over many frames (${frames})`);
  assert.equal(shown(root), full, 'the whole answer at the end');
});

test('stream: no frame ever ends between the two halves of a surrogate pair', () => {
  const root = card('😀'.repeat(300) + '가나다'.repeat(30));
  const clock = fakeClock();
  AnswerView.stream(root, { now: clock.now, frame: clock.frame });
  while (clock.waiting) {
    const text = root.descendants().flatMap((node) => node.childNodes.filter((n) => n.nodeType === 3).map((n) => n.data)).join('|');
    assert.ok(!/[\ud800-\udbff](?![\udc00-\udfff])/.test(text) && !/(?<![\ud800-\udbff])[\udc00-\udfff]/.test(text), 'no lone surrogate on screen');
    clock.tick(1);
  }
});

test('stream: finish completes at once, is idempotent, and a later frame changes nothing', () => {
  const root = card(LONG_ANSWER);
  const clock = fakeClock();
  const finish = AnswerView.stream(root, { now: clock.now, frame: clock.frame });
  clock.tick(60);
  assert.ok(shown(root).length < lengthOf(LONG_ANSWER), 'mid-stream before finish');
  finish();
  assert.deepEqual(shape(root), shape(card(LONG_ANSWER)), 'the full card at once');
  assert.equal(clock.waiting, false, 'the frame loop is cancelled');
  finish();
  clock.tick(500);
  assert.deepEqual(shape(root), shape(card(LONG_ANSWER)), 'still the full card');
});

test('stream: a click or a key press in the card finishes it, and the listeners are gone afterwards', () => {
  for (const gesture of ['click', 'keydown']) {
    const root = card(LONG_ANSWER);
    const clock = fakeClock();
    AnswerView.stream(root, { now: clock.now, frame: clock.frame });
    clock.tick(40);
    root.dispatch(gesture, { key: 'a' });
    assert.deepEqual(shape(root), shape(card(LONG_ANSWER)), `${gesture} finishes at once`);
    assert.equal(root.getAttribute('aria-busy'), null, `${gesture} clears aria-busy`);
    assert.equal(root.listeners.get('click').length + root.listeners.get('keydown').length, 0, `${gesture}: no listener left on the card`);
  }
});

test('stream: a short answer plays at 1000 characters a second', () => {
  for (const answer of ['짧은 답변입니다. '.repeat(10), '가나다라마바사 '.repeat(100)]) {
    const total = lengthOf(answer);
    assert.ok(total > 60 && total < 1200, `the sample is below the 1.2 s cap's own rate (${total} characters)`);
    const root = card(answer);
    const clock = fakeClock();
    AnswerView.stream(root, { now: clock.now, frame: clock.frame });
    clock.tick(50);
    const chars = shown(root).length;
    assert.ok(chars >= 49 && chars <= 51, `${total} characters: 50 ms shows about 50 (${chars})`);
    const doneAt = Math.ceil(total / 1.0);
    clock.tick(doneAt - 50 - 20);
    assert.equal(clock.waiting, true, `${total} characters: still playing 20 ms before ${doneAt} ms`);
    clock.tick(21);
    assert.equal(clock.waiting, false, `${total} characters: finished at ${doneAt} ms`);
    assert.equal(shown(root).length, total, `${total} characters: every character shown`);
  }
});

test('stream: the whole card finishes within 1.2 seconds however long the answer is', () => {
  for (const repeat of [1, 5, 40]) {
    const answer = LONG_ANSWER.repeat(repeat);
    const total = lengthOf(answer);
    const root = card(answer);
    const clock = fakeClock();
    AnswerView.stream(root, { now: clock.now, frame: clock.frame });
    clock.tick(600);
    const half = shown(root).length;
    if (total > 1200) assert.ok(half >= total * 0.45 && half <= total * 0.55, `${total} characters: half of it after 0.6 s (${half})`);
    clock.tick(590);
    assert.ok(shown(root).length < total || total <= 1200, `${total} characters: not finished at 1190 ms`);
    clock.tick(10);
    assert.equal(clock.waiting, false, `${total} characters: finished by 1200 ms`);
    assert.equal(shown(root).length, total, `${total} characters: all of it visible`);
  }
});

test('stream: a frame that comes late shows the whole answer, as a background tab returning does', () => {
  const root = card(LONG_ANSWER);
  const clock = fakeClock();
  AnswerView.stream(root, { now: clock.now, frame: clock.frame });
  clock.tick(60_000);
  assert.deepEqual(shape(root), shape(card(LONG_ANSWER)), 'one late frame completes the card');
});

test('stream: system colours show the complete answer immediately', () => {
  const win = fakePage();
  win.matchMedia = (query) => ({ matches: query === '(forced-colors: active)' });
  const root = cardAt(win, () => ({ top: 100, bottom: 300 }));
  const clock = fakeClock();
  AnswerView.stream(root, { now: clock.now, frame: clock.frame, win });
  assert.equal(clock.waiting, false);
  assert.deepEqual(shape(root), shape(card(LONG_ANSWER)));
});

test('stream: prefers-reduced-motion and an empty card leave the DOM as render built it', () => {
  const root = card(LONG_ANSWER);
  const clock = fakeClock();
  const win = { matchMedia: (query) => ({ matches: query === '(prefers-reduced-motion: reduce)' }) };
  AnswerView.stream(root, { now: clock.now, frame: clock.frame, win })();
  assert.deepEqual(shape(root), shape(card(LONG_ANSWER)), 'reduced motion: the full card, no marker, no aria-busy');
  assert.equal(clock.waiting, false, 'reduced motion: no frame scheduled');
  const empty = document.createElement('section');
  AnswerView.stream(empty, { now: clock.now, frame: clock.frame });
  assert.equal(empty.getAttribute('aria-busy'), null, 'a card with no text is finished at once');
});

/** A page stand-in: a viewport, the page's scroll-padding, and a card at a given rectangle. */
function fakePage({ innerHeight = 800, paddingTop = 72, paddingBottom = 120 } = {}) {
  const document = new FakeTarget();
  const win = new FakeTarget();
  Object.assign(win, {
    document,
    innerHeight,
    scrolls: [],
    matchMedia: () => ({ matches: false }),
    getComputedStyle: (node) => (node === win.root ? { scrollMarginTop: '0px', scrollMarginBottom: '0px' } : { scrollPaddingTop: `${paddingTop}px`, scrollPaddingBottom: `${paddingBottom}px` }),
    scrollBy: (options) => win.scrolls.push(options.top),
  });
  document.documentElement = {};
  document.selection = null;
  document.getSelection = () => document.selection;
  return win;
}

class FakeTarget {
  constructor() { this.listeners = new Map(); }
  addEventListener(type, listener) { this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]); }
  removeEventListener(type, listener) { this.listeners.set(type, (this.listeners.get(type) ?? []).filter((known) => known !== listener)); }
  dispatch(type, event = {}) { for (const listener of this.listeners.get(type) ?? []) listener(event); }
}

function cardAt(win, rect) {
  const root = card(LONG_ANSWER);
  win.root = root;
  root.getBoundingClientRect = () => rect();
  root.contains = (node) => node === root;
  return root;
}

test('stream follow: the page scrolls down to the growing edge but never lifts the card top above the bar', () => {
  const win = fakePage();
  let rect = { top: 300, bottom: 900 };
  const root = cardAt(win, () => rect);
  const clock = fakeClock();
  AnswerView.stream(root, { now: clock.now, frame: clock.frame, win });
  clock.tick(16);
  assert.deepEqual(win.scrolls, [900 - (800 - 120)], 'scrolls by how far the card bottom is under the dock');
  rect = { top: 100, bottom: 1500 };
  clock.tick(16);
  assert.deepEqual(win.scrolls.slice(1), [100 - 72], 'a card taller than the page stops with its top at the scroll padding');
  rect = { top: 72, bottom: 1500 };
  clock.tick(16);
  assert.equal(win.scrolls.length, 2, 'no scroll once the top sits at the bar');
  rect = { top: 300, bottom: 600 };
  clock.tick(16);
  assert.equal(win.scrolls.length, 2, 'no scroll while the card fits above the dock');
});

test('stream follow: a wheel, a touch, a press or a scroll key stops following; an ordinary key does not', () => {
  for (const [target, type, event, stops] of [['win', 'wheel', {}, true], ['win', 'touchstart', {}, true], ['win', 'pointerdown', {}, true], ['win', 'keydown', { key: 'PageDown' }, true], ['win', 'keydown', { key: 'a' }, false]]) {
    const win = fakePage();
    const root = cardAt(win, () => ({ top: 300, bottom: 900 }));
    const clock = fakeClock();
    AnswerView.stream(root, { now: clock.now, frame: clock.frame, win });
    win.dispatch(type, event);
    clock.tick(16);
    assert.equal(win.scrolls.length, stops ? 0 : 1, `${target} ${type} ${event.key ?? ''}: ${stops ? 'stops' : 'keeps'} following`);
  }
});

test('stream: a text selection inside the card finishes it, a collapsed one does not, and the page listeners are removed', () => {
  const win = fakePage();
  const root = cardAt(win, () => ({ top: 300, bottom: 400 }));
  const clock = fakeClock();
  AnswerView.stream(root, { now: clock.now, frame: clock.frame, win });
  clock.tick(30);
  win.document.selection = { isCollapsed: true, anchorNode: root };
  win.document.dispatch('selectionchange');
  assert.equal(root.getAttribute('aria-busy'), 'true', 'a caret does not finish it');
  win.document.selection = { isCollapsed: false, anchorNode: {} };
  win.document.dispatch('selectionchange');
  assert.equal(root.getAttribute('aria-busy'), 'true', 'a selection elsewhere does not finish it');
  win.document.selection = { isCollapsed: false, anchorNode: root };
  win.document.dispatch('selectionchange');
  assert.equal(root.getAttribute('aria-busy'), null, 'a selection inside the card finishes it');
  assert.deepEqual(shape(root), shape(card(LONG_ANSWER)), 'the full card');
  const left = [...win.listeners.values(), ...win.document.listeners.values()].flat().length;
  assert.equal(left, 0, 'no listener left on the page');
});

test('plainText: headings and bullets stay lines, emphasis marks go, and a link keeps its words with its address listed on its own line', () => {
  const url = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_sch&wr_id=804';
  const text = AnswerView.plainText([
    '## 신청 안내',
    '- **신청처**: *한국장학재단* ~~삭제~~',
    '  - 하위 항목 `[신청하기]`',
    '2. 둘째 줄',
    '',
    `자세히는 [공지 보기](${url}) 또는 ${url} 를 보세요.`,
    '',
    '| 이름 | 링크 |',
    '| --- | --- |',
    `| 학교 | [홈](${url}) |`,
  ].join('\n'));
  assert.equal(text, [
    '신청 안내',
    '• 신청처: 한국장학재단 삭제',
    '  - 하위 항목 [신청하기]',
    '',
    '2. 둘째 줄',
    '',
    `자세히는 공지 보기 또는 ${url} 를 보세요.`,
    '',
    '이름 | 링크',
    '학교 | 홈',
    '',
    `• 공지 보기: ${url}`,
  ].join('\n'));
  assert.ok(!/[*~#]|\]\(/.test(text), 'no Markdown mark is left');
});

test('plainText: a citation, an address that is its own words and an e-mail address are not repeated', () => {
  const text = AnswerView.plainText('근거 [1] 와 <https://a.kr/x> 와 [mail](mailto:a@b.kr) 와 [a@b.kr](mailto:a@b.kr)\n\n[1]: https://a.kr/ref', { linksHeading: '링크' });
  assert.equal(text, '근거 [1] 와 https://a.kr/x 와 mail 와 a@b.kr\n\n[1]: https://a.kr/ref\n\n링크\n• mail: a@b.kr');
});

test('plainText: quotes lose their mark, code stays, rules vanish, and a nested list indents under its item', () => {
  const text = AnswerView.plainText('> 인용\n\n```\n코드 줄\n```\n\n---\n\n1. 하나\n   - 안쪽\n     - 더 안쪽\n2. 둘');
  assert.equal(text, '인용\n\n코드 줄\n\n1. 하나\n  - 안쪽\n    - 더 안쪽\n2. 둘');
});

test('plainText: the sources of pictures follow the answer, and only usable ones', () => {
  const images = [
    { slot: 1, caption: '셔틀 시간표', source_url: 'https://www.bufs.ac.kr/a.png' },
    { slot: 2, caption: '  ', source_url: 'https://www.bufs.ac.kr/b.png' },
    { slot: 3, caption: '위험', source_url: 'javascript:alert(1)' },
  ];
  assert.equal(AnswerView.plainText('답', { images, imagesHeading: '이미지 원본' }), '답\n\n이미지 원본\n• 셔틀 시간표: https://www.bufs.ac.kr/a.png');
  assert.equal(AnswerView.plainText('답', { images: [] }), '답');
});

test('plainText: an answer drawn as plain text is returned as it is, and a non-string gives nothing', () => {
  const long = '**굵게** '.repeat(40_000);
  assert.ok(long.length > 200_000);
  assert.equal(AnswerView.plainText(long), long);
  for (const value of [null, undefined, 42, {}]) assert.equal(AnswerView.plainText(value), '');
  assert.equal(AnswerView.plainText(''), '');
});

test('plainText: the saved Gemini answers copy with every address and no Markdown mark', () => {
  for (const [id, answer] of Object.entries(corpus)) {
    const text = AnswerView.plainText(answer);
    assert.ok(!text.includes('**') && !text.includes('](') && !/^#{1,6} /m.test(text), `${id}: no mark is left`);
    const asked = (answer.match(/https?:\/\/[^\s)\]]+/g) ?? []).map((url) => url.replace(/[.,;]+$/, ''));
    for (const url of asked) assert.ok(text.includes(url), `${id}: keeps ${url}`);
  }
});
