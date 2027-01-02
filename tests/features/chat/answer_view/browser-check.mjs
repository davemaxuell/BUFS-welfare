// Draws every synthetic answer in the real page (index.html, its scripts, both stylesheets) in local headless Chrome.
// Only the backend is replaced: a stand-in server answers the page's own API calls with saved-conversation shapes.
//   node tests/features/chat/answer_view/browser-check.mjs [--shots <dir>]
// No network, no Gemini, no packages. Exits 0 with "skipped" when Chrome is missing, 1 when an assertion fails.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PROJECT = path.join(HERE, '../../../..');
const STATIC = path.join(PROJECT, 'app/frontend');
const CHROME = process.env.CHROME ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const shotsArg = process.argv.indexOf('--shots');
const SHOTS = path.resolve(shotsArg > 0 ? process.argv[shotsArg + 1] : fs.mkdtempSync(path.join(os.tmpdir(), 'answer-shots-')));

if (!fs.existsSync(CHROME)) {
  console.log(`skipped: no Chrome at ${CHROME} (set CHROME to override)`);
  process.exit(0);
}

const { cases } = JSON.parse(fs.readFileSync(path.join(HERE, 'cases.json'), 'utf8'));
const failures = [];
const fail = (where, message) => failures.push(`${where}: ${message}`);

/** The page's own policy, read out of app/core/web_policy.py so the two cannot drift. */
function pagePolicy() {
  const block = /PAGE_POLICY = \(([\s\S]*?)\n\)/.exec(fs.readFileSync(path.join(PROJECT, 'app/core/web_policy.py'), 'utf8'));
  const policy = block && [...block[1].matchAll(/"([^"]*)"/g)].map((m) => m[1]).join('');
  if (!policy?.includes("script-src 'self'")) throw new Error('PAGE_POLICY not found in app/core/web_policy.py');
  return policy;
}

/** What GET /api/runs/<id>/research returns for a saved run, with the kinds of value the trace must show as text. */
function researchOf(runId, queryCount) {
  const at = NOW - 70;
  return {
    run_id: runId, status: 'completed', max_steps: 30, steps_used: 6, completion: 'complete',
    goal: { objective: '공지 찾기', checks: ['첫째 공지의 날짜', '둘째 공지의 날짜'], constraints: [], unknowns: [], plan: [] },
    evidence: [{ check_id: 1, verdict: 'supported', read_ids: [1], basis: '공지 본문에 날짜가 있음' }, { check_id: 2, verdict: 'open', read_ids: [], basis: '찾지 못함', issue: 'not_found' }],
    progress: [{ id: 1, state: 'supported', finding: 1, search: 'useful', read: 'page read', read_id: 1 }, { id: 2, state: 'open' }],
    without_findings: [2], open_leads: [],
    reads: [{ recorded_at: at + 9, id: 1, check_id: 1, kind: 'page', outcome: 'read', source_url: 'https://www.bufs.ac.kr/notice/1', title: '공지 1', detail: '게시일 2026-03-02 <script>window.__pwned = true</script>' }],
    searches: [{ recorded_at: at + 4, id: 1, check_id: 1, origin: 'tool', query: '부산외대 공지', source: 'bufs.ac.kr', page: 1, outcome: 'useful', hit_count: 12, observation: '목록 12건' }],
    notes: [{ id: 1, recorded_at: at + 12, check_id: 1, kind: 'finding', content: '날짜는 3월 2일', source_url: 'javascript:window.__pwned=true', coverage: 'supported', read_id: 1 }],
    fetched: queryCount,
  };
}

const uuid = (n) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const NOW = Math.floor(Date.now() / 1000);
const LIVE = { ...cases.find((c) => c.id === 'deadline-table'), id: 'live-stream', title: '진행 중인 검색', live: true };
const ALL = [...cases, LIVE];
const ENDS = [
  { id: 'ended-error', title: '오류로 끝난 검색', result: { type: 'error', message: 'Traceback (most recent call last): secret_internal.py line 3', seconds: 3 } },
  { id: 'ended-stopped', title: '중지한 검색', result: { type: 'stopped', seconds: 4 } },
  { id: 'ended-interrupted', title: '중단된 검색', result: { type: 'interrupted', seconds: 5 } },
  { id: 'live-poll', title: '진행 중인 추적', live: true, answer: '완료했어요.', completion: 'complete', success: true, hold: 1500 },
  { id: 'ended-unfinished', title: '끝내지 못한 검색', result: { type: 'done', status: 'max_steps', success: false, answer: '', steps: 30, tokens: { input: 1000, cache_read: 0, output: 10 }, cost_usd: 0.01, seconds: 90 } },
];

function savedResult(item) {
  return {
    type: 'done',
    status: item.status ?? 'completed',
    ...(item.success !== undefined && { success: item.success }),
    ...(item.completion && !item.legacy && { completion: item.completion }),
    answer: item.answer,
    steps: 6,
    tokens: { input: 18200, cache_read: 4100, output: 640 },
    cost_usd: 0.0123,
    seconds: 47,
  };
}

/** One conversation per case, shaped like conversations.snapshot. */
function threadOf(item, index) {
  const messageId = uuid(1000 + index);
  const runId = uuid(2000 + index);
  return {
    conversation_id: uuid(3000 + index),
    message_id: messageId,
    turns: [{
      message_id: messageId,
      run_id: runId,
      task: item.title,
      created_at: NOW - 90,
      started_at: NOW - 80,
      status: item.live ? 'running' : 'completed',
      goal: null,
      result: item.live ? null : item.result ?? savedResult(item),
      steps: item.live ? [] : ['공식 공지 게시판 열기', '공지 본문 읽기', '답변 정리'],
    }],
  };
}

const CONTENT_TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.json': 'application/json', '.png': 'image/png', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.otf': 'font/otf' };

let researchFetches = 0;
let researchFailures = 0;

function startServer() {
  const policy = pagePolicy();
  const page = fs.readFileSync(path.join(STATIC, 'index.html'));
  const threads = new Map([...ALL, ...ENDS].map((item, i) => [threadOf(item, i).message_id, { item, thread: threadOf(item, i) }]));
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://local');
    const json = (body) => { res.writeHead(200, { 'content-type': 'application/json', 'cache-control': 'no-store' }); res.end(JSON.stringify(body)); };
    const missing = () => { res.writeHead(404, { 'content-type': 'application/json' }); res.end('{"message":"Question not found."}'); };
    if (url.pathname === '/' || /^\/t\/[0-9a-f-]{36}$/.test(url.pathname)) {
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'content-security-policy': policy, 'cache-control': 'no-store' });
      return res.end(page);
    }
    if (url.pathname.startsWith('/static/')) {
      const file = path.join(STATIC, decodeURIComponent(url.pathname.slice('/static/'.length)));
      if (!file.startsWith(STATIC + path.sep) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) return missing();
      res.writeHead(200, { 'content-type': CONTENT_TYPES[path.extname(file)] ?? 'application/octet-stream', 'cache-control': 'no-store' });
      return res.end(fs.readFileSync(file));
    }
    const message = /^\/api\/messages\/([0-9a-f-]{36})$/.exec(url.pathname);
    if (message) return threads.has(message[1]) ? json(threads.get(message[1]).thread) : missing();
    const research = /^\/api\/runs\/([0-9a-f-]{36})\/research$/.exec(url.pathname);
    if (research) {
      researchFetches += 1;
      if (researchFailures > 0) {
        researchFailures -= 1;
        res.writeHead(500, { 'content-type': 'application/json' });
        return res.end('{}');
      }
      return json(researchOf(research[1], researchFetches));
    }
    if (url.pathname === '/api/notices') return json({ checking: false, items: [] });
    if (url.pathname === '/api/notices/watches') return json([]);
    if (url.pathname === '/api/plans') return json([]);
    if (url.pathname === '/api/calendar') return json({ checked_at: null, years: [] });
    if (url.pathname === '/api/profile') return json({ name: null, department: null, entry_year: null, year_of_study: null, student_group: null, nationality: null });
    if (url.pathname === '/api/conversations') return json([]);
    const events = /^\/api\/runs\/([0-9a-f-]{36})\/events$/.exec(url.pathname);
    if (events) {
      const found = [...threads.values()].find(({ thread }) => thread.turns[0].run_id === events[1]);
      if (!found?.item.live) return missing();
      res.writeHead(200, { 'content-type': 'application/x-ndjson', 'cache-control': 'no-store' });
      const send = (line) => res.write(`${JSON.stringify(line)}\n`);
      send({ type: 'running', started_at: NOW - 80 });
      setTimeout(() => send({ type: 'step', seq: 1, text: '공식 공지 게시판 열기' }), 150);
      setTimeout(() => { send(savedResult(found.item)); res.end(); }, found.item.hold ?? 500);
      return undefined;
    }
    return missing();
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve({ server, origin: `http://127.0.0.1:${server.address().port}` })));
}

// ───────────────────────────────────────────────────────────── Chrome over CDP

class Cdp {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 0;
    this.waiting = new Map();
    this.listeners = [];
    ws.addEventListener('message', ({ data }) => {
      const message = JSON.parse(data);
      if (message.id) {
        const done = this.waiting.get(message.id);
        this.waiting.delete(message.id);
        if (message.error) done.reject(new Error(`${done.method}: ${message.error.message}`));
        else done.resolve(message.result);
      } else {
        for (const listener of this.listeners) listener(message);
      }
    });
  }

  send(method, params = {}, sessionId) {
    const id = ++this.nextId;
    return new Promise((resolve, reject) => {
      this.waiting.set(id, { resolve, reject, method });
      this.ws.send(JSON.stringify({ id, method, params, sessionId }));
    });
  }

  on(listener) {
    this.listeners.push(listener);
  }
}

async function launchChrome() {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'answer-chrome-'));
  const args = ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', '--no-default-browser-check',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', '--hide-scrollbars', '--force-color-profile=srgb', 'about:blank'];
  const chrome = spawn(CHROME, args, { stdio: ['ignore', 'ignore', 'pipe'] });
  const wsUrl = await new Promise((resolve, reject) => {
    let buffer = '';
    chrome.stderr.on('data', (chunk) => {
      buffer += chunk;
      const found = /DevTools listening on (ws:\/\/\S+)/.exec(buffer);
      if (found) resolve(found[1]);
    });
    chrome.on('exit', () => reject(new Error(`Chrome exited early: ${buffer}`)));
    setTimeout(() => reject(new Error(`no DevTools URL: ${buffer}`)), 20000);
  });
  const ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => { ws.addEventListener('open', resolve, { once: true }); ws.addEventListener('error', reject, { once: true }); });
  const close = async () => {
    try { await cdp.send('Browser.close'); } catch {}
    ws.close();
    await Promise.race([new Promise((resolve) => chrome.once('exit', resolve)), sleep(3000)]);
    chrome.kill();
    try { fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch {}
  };
  const cdp = new Cdp(ws);
  return { cdp, close };
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// ───────────────────────────────────────────────────────────── in-page inspection

/** Runs inside the page. Returns plain data; the assertions live in Node. */
function inspectPage(source) {
  const { expectedLabel } = source;
  const card = document.querySelector('.answer');
  if (!card) return { card: false };
  const body = card.querySelector('.answer-body');
  const toRgba = (css) => {
    const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = css;
    canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
    return { r, g, b, a: a / 255 };
  };
  const backgroundOf = (el) => {
    const layers = [];
    for (let node = el; node; node = node.parentElement) {
      const color = toRgba(getComputedStyle(node).backgroundColor);
      if (color.a > 0) layers.push(color);
      if (color.a === 1) break;
    }
    return layers.reduceRight((under, over) => ({
      r: over.r * over.a + under.r * (1 - over.a), g: over.g * over.a + under.g * (1 - over.a), b: over.b * over.a + under.b * (1 - over.a), a: 1,
    }), { r: 255, g: 255, b: 255, a: 1 });
  };
  const luminance = ({ r, g, b }) => [r, g, b].map((v) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; })
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (el) => {
    const bg = backgroundOf(el);
    const fg = toRgba(getComputedStyle(el).color);
    const mixed = { r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a) };
    const [hi, lo] = [luminance(mixed), luminance(bg)].sort((a, b) => b - a);
    return Number(((hi + 0.05) / (lo + 0.05)).toFixed(2));
  };
  const contrasts = [];
  const sample = (label, el) => el && contrasts.push({ label, ratio: contrast(el) });
  const statusEl = card.querySelector('.answer-status');
  sample('card status', statusEl);
  if (body) {
    sample('body text', body.querySelector('p, li'));
    sample('link', body.querySelector('a'));
    sample('table header', body.querySelector('th'));
    sample('table cell', body.querySelector('td'));
    sample('inline code', body.querySelector('code'));
    sample('subheading', body.querySelector('h3, h4'));
  }
  const links = body ? [...body.querySelectorAll('a')].map((a) => {
    const clone = a.cloneNode(true);
    clone.querySelectorAll('.visually-hidden, .icon').forEach((n) => n.remove());
    return {
      text: clone.textContent, href: a.getAttribute('href'), target: a.getAttribute('target'), rel: a.getAttribute('rel'),
      spoken: [...a.querySelectorAll('.visually-hidden')].map((n) => n.textContent), icons: a.querySelectorAll('.icon').length,
    };
  }) : [];
  const all = body ? [body, ...body.querySelectorAll('*')] : [];
  const forbidden = body ? body.querySelectorAll('script, iframe, img, style, object, embed, form, input, link, meta, base, svg:not(.icon)').length : 0;
  const attributes = all.flatMap((el) => [...el.attributes].map((a) => a.name)).filter((name) => /^on/i.test(name) || name === 'style');
  const plainProbe = document.createElement('p'); // the answer as plain text, which stands in when the renderer is missing
  plainProbe.className = 'answer-text';
  card.append(plainProbe);
  const plain = getComputedStyle(plainProbe);
  const only = body?.children.length === 1 && body.firstElementChild.tagName === 'P' ? getComputedStyle(body.firstElementChild) : null;
  const plainLook = only && {
    same: only.fontSize === plain.fontSize && only.fontWeight === plain.fontWeight && only.lineHeight === plain.lineHeight,
    own: [only.fontSize, only.fontWeight, only.lineHeight], plain: [plain.fontSize, plain.fontWeight, plain.lineHeight],
  };
  plainProbe.remove();
  const overflowing = all.filter((el) => !el.closest('.answer-table, pre, .visually-hidden') && getComputedStyle(el).display !== 'inline' && el.scrollWidth > el.clientWidth + 1)
    .map((el) => `${el.tagName.toLowerCase()}(${el.scrollWidth}>${el.clientWidth}) ${el.textContent.slice(0, 40)}`);
  const stat = document.querySelector('.run-stats');
  const cardStyle = getComputedStyle(card);
  const statusStyle = statusEl ? getComputedStyle(statusEl) : null;
  const statusRect = statusEl?.getBoundingClientRect();
  const cardRect = card.getBoundingClientRect();
  const bodyRect = body?.getBoundingClientRect();
  const ink2 = toRgba(getComputedStyle(document.documentElement).getPropertyValue('--fg-muted'));
  const statusColor = statusStyle ? toRgba(statusStyle.color) : null;
  const statusBg = statusStyle ? toRgba(statusStyle.backgroundColor) : null;
  const statusLayout = statusRect && bodyRect ? {
    belowBody: statusRect.top >= bodyRect.bottom - 1,
    atRight: Math.abs((cardRect.right - parseFloat(cardStyle.paddingRight)) - statusRect.right) <= 2,
    muted: !!statusColor && statusColor.r === ink2.r && statusColor.g === ink2.g && statusColor.b === ink2.b,
    transparentBg: !!statusBg && statusBg.a === 0,
  } : null;
  return {
    card: true,
    statusTone: statusEl?.dataset.tone ?? '',
    statusIcon: statusEl?.querySelector('use')?.getAttribute('href') ?? null,
    statusLayout,
    hasBody: !!body,
    plain: body?.hasAttribute('data-plain') ?? false,
    text: body?.textContent ?? '',
    topTags: body ? [...body.children].map((n) => n.tagName.toLowerCase()) : [],
    tags: [...new Set(all.map((el) => el.tagName.toLowerCase()))],
    headings: body ? [...body.querySelectorAll('h1,h2,h3,h4,h5,h6')].map((n) => n.tagName.toLowerCase()) : [],
    links, forbidden, attributes, plainLook, overflowing, contrasts,
    runNote: !!card.querySelector('.run-note'),
    stats: !!stat,
    tables: body ? [...body.querySelectorAll('.answer-table')].map((t) => ({
      role: t.getAttribute('role'), tabindex: t.getAttribute('tabindex'), label: t.getAttribute('aria-label'),
      client: t.clientWidth, scroll: t.scrollWidth, overflowX: getComputedStyle(t).overflowX, hasTable: !!t.querySelector('table'),
    })) : [],
    // On mobile Chrome, innerWidth can expand to the overflowing content as the page zooms out.
    page: { scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth },
    pwned: typeof window.__pwned !== 'undefined',
    expectedLabel,
  };
}

const INSTALL_WATCHERS = `
  window.__violations = [];
  document.addEventListener('securitypolicyviolation', (e) => window.__violations.push(e.violatedDirective + ' ' + e.blockedURI));
`;

// ───────────────────────────────────────────────────────────── run

const LOOKS = [
  { name: 'light-1280-ko', theme: 'light', width: 1280, lang: 'ko' },
  { name: 'dark-1280-ko', theme: 'dark', width: 1280, lang: 'ko' },
  { name: 'light-390-ko', theme: 'light', width: 390, lang: 'ko' },
  { name: 'dark-390-en', theme: 'dark', width: 390, lang: 'en' },
];
const LABELS = { ko: '새 탭에서 열림', en: 'opens in a new tab' };
const TABLE_LABELS = { ko: '표', en: 'Table' };
const ALLOWED_TAGS = new Set('div p br strong em del code pre a span svg use h3 h4 h5 h6 ul ol li table thead tbody tr th td blockquote hr'.split(' '));

const { server, origin } = await startServer();
const { cdp, close } = await launchChrome();
const events = { console: [], blocked: [] };
let session;
let scriptId;

cdp.on((message) => {
  if (message.sessionId !== session) return;
  const { method, params } = message;
  if (method === 'Runtime.consoleAPICalled' && ['error', 'assert'].includes(params.type)) events.console.push(params.args.map((a) => a.value ?? a.description).join(' '));
  else if (method === 'Runtime.exceptionThrown') events.console.push(`exception: ${params.exceptionDetails.text} ${params.exceptionDetails.exception?.description ?? ''}`);
  else if (method === 'Log.entryAdded' && params.entry.level === 'error') events.console.push(`log: ${params.entry.text} ${params.entry.url ?? ''}`);
  else if (method === 'Fetch.requestPaused') {
    const local = params.request.url.startsWith(origin) || params.request.url.startsWith('data:');
    if (!local) events.blocked.push(params.request.url);
    cdp.send(local ? 'Fetch.continueRequest' : 'Fetch.failRequest', local ? { requestId: params.requestId } : { requestId: params.requestId, errorReason: 'BlockedByClient' }, session).catch(() => {});
  }
});

const page = (method, params) => cdp.send(method, params, session);
const evaluate = async (expression) => {
  const { result, exceptionDetails } = await page('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (exceptionDetails) throw new Error(`evaluate failed: ${exceptionDetails.exception?.description ?? exceptionDetails.text}`);
  return result.value;
};

async function until(expression, what, timeout = 15000) {
  const stop = Date.now() + timeout;
  while (Date.now() < stop) {
    if (await evaluate(expression)) return;
    await sleep(40);
  }
  const dump = await evaluate(`document.body.innerText.slice(0, 300) + ' | ' + location.href`);
  throw new Error(`timed out waiting for ${what}: ${dump} console=${events.console.join(' ; ')} blocked=${events.blocked}`);
}

/** Opens one saved conversation. The existing checks look at the process, so they open it in developer mode; null clears the stored mode, as a first visit has it. */
async function open(item, index, look, mode = 'developer', wait = true) {
  const lang = item.id.startsWith('english') ? 'en' : look.lang;
  if (scriptId) await page('Page.removeScriptToEvaluateOnNewDocument', { identifier: scriptId });
  const stored = mode === null ? `localStorage.removeItem('playground.mode');` : `localStorage.setItem('playground.mode', '${mode}');`;
  ({ identifier: scriptId } = await page('Page.addScriptToEvaluateOnNewDocument', {
    source: `${INSTALL_WATCHERS} try { localStorage.setItem('playground.theme', '${look.theme}'); localStorage.setItem('playground.lang', '${lang}'); ${stored} } catch {}`,
  }));
  await page('Emulation.setDeviceMetricsOverride', { width: look.width, height: 1000, deviceScaleFactor: look.width < 600 ? 2 : 1, mobile: look.width < 600 });
  events.console.length = events.blocked.length = 0;
  await page('Page.navigate', { url: `${origin}/t/${threadOf(item, index).message_id}` });
  if (!wait) return lang;
  await until(`!!document.querySelector('.answer')`, 'the answer card');
  await evaluate(`document.fonts.ready.then(() => true)`);
  await sleep(250);
  return lang;
}

function check(where, item, lang, seen, look) {
  const { expect } = item;
  const bad = (message) => fail(where, message);
  if (!seen.card) return bad('no answer card on the page');
  if (seen.pwned) bad('window.__pwned is set: model text ran as script');
  if (seen.plain) bad('the answer fell back to plain text');
  if (!seen.hasBody) return bad('no .answer-body');
  if (seen.forbidden) bad(`${seen.forbidden} forbidden element(s) inside the answer`);
  if (seen.attributes.length) bad(`on*/style attributes inside the answer: ${seen.attributes}`);
  for (const tag of seen.tags) if (!ALLOWED_TAGS.has(tag)) bad(`unexpected <${tag}>`);
  if (seen.statusTone !== expect.tone) bad(`status tone is "${seen.statusTone}", expected "${expect.tone}"`);
  if (expect.headingIcon && seen.statusIcon !== `#i-${expect.headingIcon}`) bad(`status icon is ${seen.statusIcon}, expected #i-${expect.headingIcon}`);
  if (!expect.headingIcon && seen.statusIcon) bad(`status has an unexpected icon ${seen.statusIcon}`);
  if (!seen.statusLayout?.belowBody) bad(`status is not below the answer body: ${JSON.stringify(seen.statusLayout)}`);
  if (!seen.statusLayout?.atRight) bad(`status is not aligned to the bottom-right corner: ${JSON.stringify(seen.statusLayout)}`);
  if (!seen.statusLayout?.muted || !seen.statusLayout?.transparentBg) bad(`status is not styled minorly without warning colour: ${JSON.stringify(seen.statusLayout)}`);
  if (Boolean(expect.runNote) !== seen.runNote) bad(`run note ${seen.runNote ? 'shown' : 'missing'}`);
  if (!seen.stats) bad('run stats line missing');
  if (JSON.stringify(seen.links.map((l) => [l.text, l.href])) !== JSON.stringify(expect.links)) bad(`links are ${JSON.stringify(seen.links.map((l) => [l.text, l.href]))}`);
  for (const link of seen.links) {
    if (!item.answer.includes(link.href)) bad(`href is not a substring of the answer: ${link.href}`);
    if (!/^(https?:|mailto:|tel:)/i.test(link.href)) bad(`unsafe href ${link.href}`);
    if (/^https?:/i.test(link.href)) {
      if (link.target !== '_blank') bad(`${link.href}: target is ${link.target}`);
      if (!link.rel?.split(' ').includes('noopener')) bad(`${link.href}: rel is ${link.rel}`);
      if (link.spoken.join('').trim() !== `(${LABELS[lang]})`) bad(`${link.href}: spoken label is ${JSON.stringify(link.spoken)}`);
      if (link.icons !== 1) bad(`${link.href}: ${link.icons} icons`);
    }
  }
  if (seen.headings.some((h) => !/^h[3-6]$/.test(h))) bad(`heading levels in the answer: ${seen.headings}`);
  if (expect.headings && JSON.stringify(seen.headings) !== JSON.stringify(expect.headings)) bad(`headings ${seen.headings}, expected ${expect.headings}`);
  for (const kept of expect.textKept ?? []) if (!seen.text.includes(kept)) bad(`missing text ${JSON.stringify(kept)}`);
  for (const literal of expect.noLiteral ?? []) if (seen.text.includes(literal)) bad(`literal ${JSON.stringify(literal)} on screen`);
  if (expect.single && (seen.topTags.join() !== 'p' || !seen.plainLook?.same)) bad(`a simple answer should be one paragraph that looks like plain text: ${JSON.stringify([seen.topTags, seen.plainLook])}`);
  if (expect.tables !== undefined && seen.tables.length !== expect.tables) bad(`${seen.tables.length} tables`);
  for (const table of seen.tables) {
    if (table.role !== 'region' || table.tabindex !== '0' || table.label !== TABLE_LABELS[lang]) bad(`table scroller is not a labelled focusable region: ${JSON.stringify(table)}`);
    if (table.overflowX !== 'auto') bad(`table scroller overflow-x is ${table.overflowX}`);
    if (expect.scrollsOnPhone && look.width === 390 && table.scroll <= table.client) bad(`the table does not scroll inside its box at 390 px (${table.scroll} <= ${table.client})`);
  }
  if (seen.page.scrollWidth > seen.page.clientWidth + 1) bad(`the page scrolls sideways: ${seen.page.scrollWidth} > ${seen.page.clientWidth}`);
  for (const text of seen.overflowing) bad(`text overflows its box: ${text}`);
  for (const { label, ratio } of seen.contrasts) if (ratio < 4.5) bad(`contrast of ${label} is ${ratio}`);
  if (events.console.length) bad(`console errors: ${events.console.join(' | ')}`);
  if (events.blocked.length) bad(`requests left the page: ${events.blocked.join(' ')}`);
}

async function checkCsp(where) {
  const violations = await evaluate('window.__violations');
  if (violations.length) fail(where, `CSP violations: ${violations.join(' | ')}`);
}

async function pressTab() {
  for (const type of ['rawKeyDown', 'keyUp']) {
    await page('Input.dispatchKeyEvent', { type, key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 });
  }
}

/** Tab from the top of the page until focus is inside the answer; returns what is focused and whether a ring is drawn. */
async function focusRing(selector) {
  await evaluate(`document.activeElement?.blur(); window.scrollTo(0, 0); true`);
  for (let n = 0; n < 250; n++) {
    await pressTab();
    const hit = await evaluate(`(() => {
      const el = document.activeElement;
      if (!el || !el.matches(${JSON.stringify(selector)}) || !el.closest('.answer-body')) return null;
      const style = getComputedStyle(el);
      return { tag: el.tagName.toLowerCase(), outline: style.outlineStyle, width: parseFloat(style.outlineWidth), visible: el.matches(':focus-visible') };
    })()`);
    if (hit) return hit;
  }
  return null;
}

async function clickTest(item) {
  const where = `${item.id} click`;
  const before = await cdp.send('Target.getTargets');
  const known = new Set(before.targetInfos.map((t) => t.targetId));
  const url = await evaluate('location.href');
  const point = await evaluate(`(() => {
    const a = document.querySelector('.answer-body a[target="_blank"]');
    a.scrollIntoView({ block: 'center' });
    const first = a.getClientRects()[0];
    return { x: first.left + Math.min(first.width, 20) / 2, y: first.top + first.height / 2, href: a.getAttribute('href') };
  })()`);
  await page('Input.dispatchMouseEvent', { type: 'mouseMoved', x: point.x, y: point.y });
  await page('Input.dispatchMouseEvent', { type: 'mousePressed', x: point.x, y: point.y, button: 'left', clickCount: 1 });
  await page('Input.dispatchMouseEvent', { type: 'mouseReleased', x: point.x, y: point.y, button: 'left', clickCount: 1 });
  let opened;
  for (let n = 0; n < 50 && !opened; n++) {
    await sleep(100);
    opened = (await cdp.send('Target.getTargets')).targetInfos.find((t) => !known.has(t.targetId) && t.type === 'page');
  }
  if (!opened) return fail(where, 'clicking the link opened no new tab');
  if (opened.canAccessOpener !== false) fail(where, `the new tab can reach the page that opened it (canAccessOpener=${opened.canAccessOpener})`);
  if (!opened.url.startsWith(point.href.slice(0, 30)) && opened.url !== 'about:blank') fail(where, `the new tab went to ${opened.url}, not ${point.href}`);
  if ((await evaluate('location.href')) !== url) fail(where, 'the original page navigated away');
  await cdp.send('Target.closeTarget', { targetId: opened.targetId });
}

function contactSheet() {
  const rows = ALL.map((item) => `<h2>${item.id}</h2><div class="row">${LOOKS.filter((l) => !item.live || l.name === 'light-1280-ko')
    .map((l) => `<figure><img src="${item.id}--${l.name}.png" alt="${item.id} ${l.name}"><figcaption>${l.name}</figcaption></figure>`).join('')}</div>`).join('\n');
  fs.writeFileSync(path.join(SHOTS, 'index.html'), `<!doctype html><meta charset="utf-8"><title>Answer presentation screenshots</title>
<style>body{font:14px system-ui;margin:24px;background:#eee}h2{margin:32px 0 8px}.row{display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap}figure{margin:0}img{max-width:640px;border:1px solid #bbb;background:#fff}figure:nth-child(n+3) img{max-width:300px}figcaption{color:#555;font-size:12px}</style>
${rows}`);
}

// ───────────────────────────────────────────────────────────── settings: student and developer

const click = (selector) => evaluate(`document.querySelector(${JSON.stringify(selector)}).click(); true`);
const press = (name, code) => page('Input.dispatchKeyEvent', { type: 'rawKeyDown', key: name, code: name, windowsVirtualKeyCode: code });

/** Runs inside the page: what a student could see of one opened conversation. */
function seenByReader() {
  const shown = (selector) => [...document.querySelectorAll(selector)].some((el) => getComputedStyle(el).display !== 'none');
  return {
    mode: document.documentElement.dataset.mode,
    stored: localStorage.getItem('playground.mode'),
    switched: document.querySelector('#developer-switch').getAttribute('aria-checked'),
    question: shown('.student'),
    answer: shown('.answer'),
    process: ['.steps', '.goal-brief', '.run-stats', '.progress.live', '.trace', '.wait-hint', '[data-dev]'].filter(shown),
    text: document.querySelector('#turns').innerText,
    note: document.querySelector('.run-note')?.textContent ?? null,
    dot: getComputedStyle(document.querySelector('#settings-toggle'), '::after').content,
  };
}

/** Runs inside the page: the menu, as the keyboard and a screen reader meet it. */
function seenInMenu() {
  const menu = document.querySelector('#settings');
  const rows = [...menu.querySelectorAll('button')].filter((row) => row.checkVisibility()); // what the student sees
  return {
    open: menu.matches(':popover-open'),
    rows: rows.map((row) => [row.id, row.getAttribute('role'), row.getAttribute('aria-checked')]),
    labelled: rows.every((row) => (document.getElementById(row.getAttribute('aria-labelledby')) ?? row).textContent.trim()),
    box: (({ left, right, top, bottom }) => ({ left, right, top, bottom }))(menu.getBoundingClientRect()),
    bar: document.querySelector('header.bar').getBoundingClientRect().bottom,
    viewport: document.documentElement.clientWidth,
  };
}

async function checkSettings() {
  const look = { name: 'settings', theme: 'light', width: 1280, lang: 'ko' };
  const want = (where, what, got, expected) => {
    if (JSON.stringify(got) !== JSON.stringify(expected)) fail(`settings ${where}`, `${what}: ${JSON.stringify(got)}, expected ${JSON.stringify(expected)}`);
  };
  const find = (id) => ALL.findIndex((item) => item.id === id);
  const done = find('single-link');

  researchFetches = 0;
  await open(ALL[done], done, look, null);
  let seen = await evaluate(`(${seenByReader})()`);
  want('first visit', 'mode and switch', [seen.mode, seen.stored, seen.switched], ['student', null, 'false']);
  want('first visit', 'question and answer are shown', [seen.question, seen.answer], [true, true]);
  want('first visit', 'process nodes still shown', seen.process, []);
  if (/토큰|token|비용|cost/i.test(seen.text)) fail('settings first visit', `numbers on a student's page: ${seen.text}`);
  if (seen.dot !== 'none') fail('settings first visit', `the developer dot is drawn (${seen.dot})`);
  want('first visit', 'research requests before anyone asked', researchFetches, 0);

  await click('#settings-toggle');
  let menu = await evaluate(`(${seenInMenu})()`);
  want('menu', 'open, rows, roles and states', [menu.open, menu.rows], [true, [['lang-ko', null, null], ['lang-en', null, null], ['theme-switch', 'switch', 'false'], ['developer-switch', 'switch', 'false'], ['welcome-replay', null, null], ['delete-all', null, null]]]);
  want('menu', 'every row has an accessible name', menu.labelled, true);
  if (menu.box.top < menu.bar - 8 || menu.box.right > menu.viewport || menu.box.left < 0) fail('settings menu', `the menu is out of place: ${JSON.stringify(menu)}`);
  await sleep(250);
  fs.writeFileSync(path.join(SHOTS, 'settings-student-1280.png'), Buffer.from((await page('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
  await press('Escape', 27);
  await sleep(100);
  want('menu', 'Escape closes it', (await evaluate(`(${seenInMenu})()`)).open, false);
  await click('#settings-toggle');
  await page('Input.dispatchMouseEvent', { type: 'mousePressed', x: 30, y: 700, button: 'left', clickCount: 1 });
  await page('Input.dispatchMouseEvent', { type: 'mouseReleased', x: 30, y: 700, button: 'left', clickCount: 1 });
  await sleep(100);
  want('menu', 'a click outside closes it', (await evaluate(`(${seenInMenu})()`)).open, false);

  await click('#settings-toggle');
  await press('Tab', 9);
  const ring = await evaluate(`(() => { const row = document.querySelector('#developer-switch'); row.focus(); const style = getComputedStyle(row); return { visible: row.matches(':focus-visible'), outline: style.outlineStyle, width: parseFloat(style.outlineWidth) }; })()`);
  if (!ring.visible || ring.outline === 'none' || !(ring.width > 0)) fail('settings menu', `no visible keyboard focus on the switch: ${JSON.stringify(ring)}`);

  await click('#theme-switch');
  want('theme switch', 'dark appearance from the menu', await evaluate(`[document.documentElement.dataset.theme, document.querySelector('#theme-switch').getAttribute('aria-checked')]`), ['dark', 'true']);
  await click('#theme-switch');
  want('theme switch', 'light again', await evaluate(`document.documentElement.dataset.theme`), 'light');

  await click('#developer-switch');
  await sleep(300);
  seen = await evaluate(`(${seenByReader})()`);
  want('developer on', 'mode, store and switch', [seen.mode, seen.stored, seen.switched], ['developer', 'developer', 'true']);
  for (const selector of ['.run-stats', '.steps', '.trace']) if (!seen.process.includes(selector)) fail('settings developer on', `${selector} is not shown`);
  if (seen.dot === 'none') fail('settings developer on', 'no dot on the settings button');
  want('developer on', 'the trace has not fetched while closed', researchFetches, 0);
  const track = await evaluate(`getComputedStyle(document.querySelector('#developer-switch .switch-track')).backgroundColor`);
  const off = await evaluate(`getComputedStyle(document.querySelector('#theme-switch .switch-track')).backgroundColor`);
  if (track === off) fail('settings developer on', `the switch looks the same on and off (${track})`);
  fs.writeFileSync(path.join(SHOTS, 'settings-developer-1280.png'), Buffer.from((await page('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
  await press('Escape', 27);

  await click('.trace > summary');
  await until(`!!document.querySelector('.trace .trace-facts')`, 'the trace');
  const trace = await evaluate(`(() => {
    const box = document.querySelector('.trace');
    return {
      text: box.innerText, open: box.open,
      kinds: [...box.querySelectorAll('.trace-kind')].map((el) => el.textContent),
      links: [...box.querySelectorAll('a')].map((el) => el.getAttribute('href')),
      scripts: box.querySelectorAll('script').length, pwned: typeof window.__pwned !== 'undefined',
      raw: box.querySelector('.trace-raw pre')?.textContent ?? '',
      facts: Object.fromEntries([...box.querySelectorAll('.trace-facts dt')].map((dt) => [dt.textContent, dt.nextElementSibling.textContent])),
      time: /\\+\\d+:\\d\\d/.test(box.querySelector('.trace-time')?.textContent ?? ''),
    };
  })()`);
  want('trace', 'a search, a read and a note in time order', trace.kinds, ['검색', '읽기', '메모']);
  want('trace', 'only the http link is a link', trace.links, ['https://www.bufs.ac.kr/notice/1']);
  want('trace', 'nothing in it ran', [trace.scripts, trace.pwned], [0, false]);
  for (const part of ['첫째 공지의 날짜', 'supported', 'not_found', '부산외대 공지', '<script>window.__pwned = true</script>', '날짜는 3월 2일']) {
    if (!trace.text.includes(part)) fail('settings trace', `the trace does not show ${JSON.stringify(part)}`);
  }
  if (!trace.raw.includes('"research"') || !trace.raw.includes('"result"')) fail('settings trace', 'the raw JSON lacks the research and the result');
  want('trace', 'queue wait, open leads and findings gap', [trace.facts.queue_wait, trace.facts.open_leads, trace.facts.without_findings, trace.facts.steps], ['10.0 s', '-', '2', '6 / 30']);
  want('trace', 'a time offset on each event', trace.time, true);
  const box = await evaluate(`(() => { const r = document.querySelector('article.turn').getBoundingClientRect(); return { x: Math.max(0, r.left + scrollX - 8), y: Math.max(0, r.top + scrollY - 8), width: r.width + 16, height: r.height + 16 }; })()`);
  fs.writeFileSync(path.join(SHOTS, 'settings-trace-1280.png'), Buffer.from((await page('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { ...box, scale: 1 } })).data, 'base64'));
  const fetches = researchFetches;
  await sleep(3600);
  want('trace', 'a finished run is fetched once, not polled', researchFetches, fetches);

  await click('#developer-switch');
  await sleep(300);
  seen = await evaluate(`(${seenByReader})()`);
  want('developer off', 'mode and store', [seen.mode, seen.stored], ['student', 'student']);
  want('developer off', 'process nodes shown', seen.process, []);
  await click('#developer-switch');
  await sleep(300);
  const back = await evaluate(`(() => ({ open: document.querySelector('.trace').open, drawn: !!document.querySelector('.trace .trace-facts') }))()`);
  want('developer on again', 'the trace reopens already drawn', back, { open: true, drawn: true });
  await click('[data-lang="en"]');
  await sleep(300);
  want('language switch', 'the open trace is redrawn in English', await evaluate(`[...document.querySelectorAll('.trace-kind')].map((el) => el.textContent)`), ['Search', 'Read', 'Note']);
  await click('[data-lang="ko"]');

  await page('Page.removeScriptToEvaluateOnNewDocument', { identifier: scriptId });
  ({ identifier: scriptId } = await page('Page.addScriptToEvaluateOnNewDocument', { source: INSTALL_WATCHERS }));
  await page('Page.reload');
  await until(`!!document.querySelector('.answer')`, 'the reloaded answer');
  want('reload', 'developer mode persists', (await evaluate(`(${seenByReader})()`)).mode, 'developer');
  await click('#settings-toggle');
  await click('#developer-switch');
  await sleep(300);

  // What a student reads when a search does not end in an answer.
  const ends = [
    ['ended-error', '문제가 생겨 답변을 가져오지 못했어요. 잠시 후 다시 질문해 주세요.', ['Traceback', 'secret_internal']],
    ['ended-stopped', '검색을 중지했어요.', ['줄까지']],
    ['ended-interrupted', '검색이 중단됐어요. 질문을 다시 보내 주세요.', ['서버']],
    ['ended-unfinished', '찾아볼 수 있는 범위 안에서 답을 확인하지 못했어요. 질문을 나누어 다시 보내 주세요.', ['최대 단계']],
  ];
  for (const [id, plain, never] of ends) {
    const item = ENDS.find((end) => end.id === id);
    await open(item, ALL.length + ENDS.indexOf(item), look, null);
    seen = await evaluate(`(${seenByReader})()`);
    want(id, 'student wording', seen.note, plain);
    for (const word of never) if ((await evaluate(`document.body.textContent`)).includes(word)) fail(`settings ${id}`, `${JSON.stringify(word)} is in a student's page`);
    await open(item, ALL.length + ENDS.indexOf(item), look, 'developer');
    seen = await evaluate(`(${seenByReader})()`);
    if (seen.note === plain) fail(`settings ${id}`, 'developer mode shows the student wording');
    if (id === 'ended-error' && !seen.note.includes('Traceback')) fail(`settings ${id}`, 'developer mode hides the server message');
  }

  // A trace opened while a run goes is fetched again every 3 s, once more after it ends, and then left alone.
  const live = ENDS.find((end) => end.id === 'live-poll');
  researchFetches = 0;
  await open(live, ALL.length + ENDS.indexOf(live), look, 'developer', false);
  await until(`!!document.querySelector('.trace > summary')`, 'the live turn');
  await click('.trace > summary');
  await until(`!!document.querySelector('.trace .trace-facts')`, 'the first trace');
  want('live trace', 'fetches right after opening', researchFetches, 1);
  await sleep(3700);
  want('live trace', 'fetches one more time after the run ended', researchFetches, 2);
  want('live trace', 'the final record has the result line', await evaluate(`[...document.querySelectorAll('.trace .trace-facts dt')].some((dt) => dt.textContent === 'cost_usd')`), true);
  await sleep(3500);
  want('live trace', 'then stops', researchFetches, 2);

  // A failed fetch keeps what is shown, says so, and offers a retry.
  await open(ALL[done], done, look, 'developer');
  researchFailures = 1;
  await click('.trace > summary');
  await until(`!document.querySelector('.trace-status').hidden && !document.querySelector('.trace-retry').hidden`, 'the retry button');
  await click('.trace-retry');
  await until(`!!document.querySelector('.trace .trace-facts') && document.querySelector('.trace-status').hidden`, 'the trace after a retry');

  // The bar at 320 px, with the menu open, in both appearances of the switch.
  const narrow = { name: 'settings-320', theme: 'light', width: 320, lang: 'ko' };
  await open(ALL[done], done, narrow, null);
  const bar = await evaluate(`(() => { const bar = document.querySelector('header.bar'); const toggle = document.querySelector('#settings-toggle').getBoundingClientRect(); return { fits: bar.scrollWidth <= bar.clientWidth, page: document.documentElement.scrollWidth <= document.documentElement.clientWidth, right: toggle.right, width: toggle.width, hasLang: !!bar.querySelector('.lang') }; })()`);
  want('320px bar', 'the bar and the page fit without the language switcher', [bar.fits, bar.page, bar.hasLang], [true, true, false]);
  await click('#settings-toggle');
  await sleep(250);
  menu = await evaluate(`(${seenInMenu})()`);
  if (menu.box.left < 0 || menu.box.right > menu.viewport || menu.box.top < menu.bar - 8) fail('settings 320px', `the menu is out of place: ${JSON.stringify(menu)}`);
  fs.writeFileSync(path.join(SHOTS, 'settings-student-320.png'), Buffer.from((await page('Page.captureScreenshot', { format: 'png' })).data, 'base64'));

  await page('Emulation.setEmulatedMedia', { features: [{ name: 'forced-colors', value: 'active' }, { name: 'prefers-reduced-motion', value: 'reduce' }] });
  const forced = await evaluate(`getComputedStyle(document.querySelector('#theme-switch .switch-track')).borderTopWidth`);
  if (forced !== '1px') fail('settings forced colours', `the switch track has no border (${forced})`);
  await page('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'no-preference' }] });
  const moving = await evaluate(`getComputedStyle(document.querySelector('#theme-switch .switch-track')).transitionDuration`);
  if (moving === '0s') fail('settings motion', 'the switch does not animate when motion is allowed');
  await page('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });
  const still = await evaluate(`getComputedStyle(document.querySelector('#theme-switch .switch-track')).transitionDuration`);
  if (still !== '0s') fail('settings motion', `the switch animates under reduced motion (${still})`);
  await page('Emulation.setDeviceMetricsOverride', { width: 1280, height: 1000, deviceScaleFactor: 1, mobile: false });
}

fs.mkdirSync(SHOTS, { recursive: true });
let shots = 0;

try {
  const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
  ({ sessionId: session } = await cdp.send('Target.attachToTarget', { targetId, flatten: true }));
  await Promise.all(['Page.enable', 'Runtime.enable', 'Log.enable'].map((method) => page(method)));
  await page('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
  await page('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });

  // Use the same choice as a student who wants to work through saved answers without the tour taking focus.
  await page('Page.navigate', { url: `${origin}/` });
  await until(`!!document.querySelector('#welcome:modal')`, 'the welcome tour');
  await click('#welcome-today');

  for (const [index, item] of ALL.entries()) {
    for (const look of LOOKS) {
      if (item.live && look.name !== 'light-1280-ko') continue;
      const where = `${item.id} ${look.name}`;
      try {
        const lang = await open(item, index, look);
        const seen = await evaluate(`(${inspectPage})(${JSON.stringify({ expectedLabel: LABELS[lang] })})`);
        check(where, item, lang, seen, look);
        await checkCsp(where);
        const box = await evaluate(`(() => { const r = document.querySelector('article.turn').getBoundingClientRect(); return { x: Math.max(0, r.left + scrollX - 8), y: Math.max(0, r.top + scrollY - 8), width: r.width + 16, height: r.height + 16 }; })()`);
        const shot = await page('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { ...box, scale: 1 } });
        fs.writeFileSync(path.join(SHOTS, `${item.id}--${look.name}.png`), Buffer.from(shot.data, 'base64'));
        shots++;
        if (seen.tables.length) {
          const fade = await evaluate(`(async () => {
            const table = document.querySelector('.answer-body .answer-table');
            const edges = () => ['--fade-start', '--fade-end'].map((name) => parseFloat(getComputedStyle(table).getPropertyValue(name)) || 0);
            const frame = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            const overflows = table.scrollWidth > table.clientWidth + 1;
            await frame();
            const atStart = edges();
            table.scrollLeft = table.scrollWidth;
            await frame();
            const atEnd = edges();
            table.scrollLeft = 0;
            await frame();
            return { overflows, atStart, atEnd };
          })()`);
          const shows = (edge) => edge > 0;
          if (!fade.overflows && (fade.atStart.some(shows) || fade.atEnd.some(shows))) fail(where, `a table that fits has a faded edge: ${JSON.stringify(fade)}`);
          if (fade.overflows && (shows(fade.atStart[0]) || !shows(fade.atStart[1]))) fail(where, `an unscrolled wide table should fade only its end edge: ${JSON.stringify(fade)}`);
          if (fade.overflows && (!shows(fade.atEnd[0]) || shows(fade.atEnd[1]))) fail(where, `a wide table scrolled to its end should fade only its start edge: ${JSON.stringify(fade)}`);
          if (item.id === 'deadline-table' && look.width === 390 && !fade.overflows) fail(where, 'the deadline table should overflow and scroll at 390 px');
        }
        if (look.name === 'light-1280-ko') {
          if (seen.links.length) {
            const ring = await focusRing('a');
            if (!ring) fail(where, 'Tab never reached an answer link');
            else if (ring.outline === 'none' || !(ring.width > 0) || !ring.visible) fail(where, `no visible focus ring on a link: ${JSON.stringify(ring)}`);
          }
          if (seen.tables.length) {
            const ring = await focusRing('.answer-table');
            if (!ring) fail(where, 'Tab never reached the table scroller');
            else if (ring.outline === 'none' || !(ring.width > 0)) fail(where, `no visible focus ring on the table: ${JSON.stringify(ring)}`);
          }
          if (item.id === 'single-link') await clickTest(item);
        }
      } catch (error) {
        fail(where, error.message);
      }
    }
  }
  try {
    await checkSettings();
  } catch (error) {
    fail('settings', error.stack ?? error.message);
  }
  contactSheet();
} finally {
  await close();
  server.close();
}

console.log(`${ALL.length} cases, ${shots} screenshots in ${SHOTS}`);
if (failures.length) {
  console.log(`\n${failures.length} failed check(s):`);
  for (const line of failures) console.log(`  - ${line}`);
  process.exit(1);
}
console.log('all browser checks passed');
