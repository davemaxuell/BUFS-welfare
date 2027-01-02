/**
 * What a student reads on the wait card while the assistant researches. A classic script, loaded before features/chat/composer.js:
 *
 *   <link rel="stylesheet" href="/static/features/chat/wait-progress.css">   (index.html, after trace.css)
 *   <script src="/static/features/chat/wait-progress.js"></script>            (index.html, before features/chat/composer.js)
 *   WaitProgress.watch({ onChange }).view(turn, lang)           (features/chat/composer.js, paintWait)
 *
 * The data shape is `GET /api/runs/{id}/research -> Research -> View`. `describe` is the pure step from a payload to
 * words. `watch` keeps one payload fresh while a run is open and decides when a new message may replace the old one.
 *
 * Invariants:
 *  - Only these payload fields are read: goal.checks, progress[].state, notes[] (check_id, coverage, recorded_at),
 *    searches[] (query, source, recorded_at) and reads[] (kind, outcome, title, source_url, recorded_at). The parser is
 *    this file's own, so a change to the developer trace cannot move it.
 *  - Text from the record (a query, a title) is untrusted. It is collapsed, clipped, and only ever reaches the page as
 *    textContent. A title is shown only for a page on bufs.ac.kr. No URL, path or tool name is ever shown.
 *  - Every sentence says only what the record says. Nothing says the answer is close.
 *  - Sentences avoid Korean particles that depend on the last sound of a word taken from the record. A particle follows
 *    only a fixed word of this file's own.
 *
 * @typedef {'understanding' | 'searching' | 'reading' | 'found' | 'writing'} Stage
 * @typedef {{stage: Stage, line: string, detail: string}} View `line` names the stage and is read aloud. `detail` is the specific.
 * @typedef {{kind: 'search' | 'page' | 'document' | 'image', at: number, order: number, query?: string, source?: string, title?: string}} Record
 */
const WaitProgress = (() => {
  const SLOW_MS = 45_000;
  const HOLD_MS = 2500;
  const FETCH_GAP_MS = 2000;
  const FALLBACK_MS = 4000;
  const CLIP = 36;

  const TEXT = {
    ko: {
      reading: '질문을 꼼꼼히 읽고 있어요',
      organized: '질문을 정리했어요',
      whereTo: '어디서 찾을지 살펴보고 있어요',
      searching: '관련 내용을 찾아보고 있어요',
      page: '찾은 페이지를 읽고 있어요',
      document: '첨부파일 내용을 확인하고 있어요',
      image: '이미지 속 글자를 읽고 있어요',
      found: (n, k) => `확인할 내용 ${n}개 중 ${k}개를 찾았어요`,
      more: '빠진 것이 없는지 확인하고 있어요',
      complete: '찾던 내용을 모두 찾았어요',
      writing: '답변을 정리하고 한 번 더 확인하고 있어요',
      slow: '꼼꼼히 확인하느라 조금 걸리고 있어요',
      needs: '이 목표에 무엇이 필요한지 알아보고 있어요',
      offers: '도움이 될 수업과 학교 프로그램을 찾고 있어요',
      plan: '로드맵을 그리고 한 번 더 확인하고 있어요',
      minutes: '로드맵은 몇 분 걸려요. 창을 닫아도 계속 만들어요',
      office: '확인하지 못한 내용을 물어볼 부서를 찾고 있어요',
      quote: (text) => `‘${text}’`,
    },
    en: {
      reading: 'Reading your question carefully',
      organized: 'Your question is sorted out',
      whereTo: 'Working out where to look',
      searching: 'Looking for the right information',
      page: 'Reading a page I found',
      document: 'Checking an attached file',
      image: 'Reading the text in an image',
      found: (n, k) => `Found ${k} of the ${n} things to check`,
      more: 'Checking for anything missing',
      complete: 'Found what you asked about',
      writing: 'Writing and checking your answer',
      slow: 'Taking a little longer to double-check',
      needs: 'Finding out what this goal asks for',
      offers: 'Looking for courses and programmes that help',
      plan: 'Drawing your roadmap and checking it once more',
      minutes: 'A roadmap takes a few minutes. It goes on if you close this page',
      office: 'Finding the office that can answer the rest',
      quote: (text) => `‘${text}’`,
    },
  };

  /** Where a search looked. Only these names are shown, so a source string the page does not know never reaches a student. */
  const SOURCES = {
    BUFS: { ko: '학교 홈페이지', en: 'School website' },
    Web: { ko: '웹 검색', en: 'Web search' },
    중앙도서관: { ko: '중앙도서관', en: 'Library' },
    교외장학금: { ko: '교외 장학금', en: 'Outside scholarships' },
    일반공지: { ko: '일반공지', en: 'General notices' },
    학사공지: { ko: '학사공지', en: 'Academic notices' },
    장학공지: { ko: '장학공지', en: 'Scholarship notices' },
    '행사·특강': { ko: '행사·특강', en: 'Events & talks' },
    '취업·현장실습': { ko: '취업·현장실습', en: 'Jobs & internships' },
    '학생회 행사': { ko: '학생회 행사', en: 'Student council' },
    장애대학생지원: { ko: '장애대학생지원', en: 'Disability support' },
  };

  /** The steps with which app/research/agents/roadmap.py begins its parts, which take minutes together. */
  const ROADMAP = {
    'Roadmap: what the goal asks for': 'needs',
    'Roadmap: what BUFS offers for it': 'offers',
    'Roadmap: the plan': 'plan',
  };

  /** The last step of an answer that stayed incomplete (app/research/run.py). */
  const OFFICE = 'Office: whom the student can ask about the rest';

  /** Collapses whitespace and control characters, then keeps about CLIP characters. */
  function clip(value) {
    if (typeof value !== 'string') return '';
    const letters = [...value.replace(/[\p{Cc}\p{Cf}\s]+/gu, ' ').trim()];
    return letters.length > CLIP ? letters.slice(0, CLIP).join('').trimEnd() + '…' : letters.join('');
  }

  /** True for bufs.ac.kr and its subdomains over http or https. */
  function isBufsPage(href) {
    try {
      const url = new URL(href);
      return /^https?:$/.test(url.protocol) && (url.hostname === 'bufs.ac.kr' || url.hostname.endsWith('.bufs.ac.kr'));
    } catch {
      return false;
    }
  }

  const number = (value) => (typeof value === 'number' && Number.isFinite(value) ? value : 0);

  /**
   * The few facts of a payload that the card uses.
   * @returns {{checks: number, supported: number, settledAt: number, latest: Record | null}} `settledAt` is when the last
   *   check got its first answer.
   */
  function parse(wire) {
    const list = (value) => (Array.isArray(value) ? value.filter((item) => item && typeof item === 'object') : []);
    const checks = Array.isArray(wire?.goal?.checks) ? wire.goal.checks.length : 0;
    const supported = list(wire?.progress).filter((row) => row.state === 'supported').length;
    const answeredAt = new Map();
    for (const { coverage, check_id, recorded_at } of list(wire?.notes)) {
      if (coverage === 'supported' && !answeredAt.has(check_id)) answeredAt.set(check_id, number(recorded_at));
    }
    let order = 0;
    /** @type {Record[]} */
    const records = [];
    for (const search of list(wire?.searches)) {
      const query = clip(search.query);
      if (query) records.push({ kind: 'search', at: number(search.recorded_at), order: order++, query, source: search.source });
    }
    for (const read of list(wire?.reads)) {
      if (!['page', 'document', 'image'].includes(read.kind) || read.outcome === 'failed') continue;
      const title = typeof read.source_url === 'string' && isBufsPage(read.source_url) ? clip(read.title) : '';
      records.push({ kind: read.kind, at: number(read.recorded_at), order: order++, title });
    }
    // A read follows the search that found it, so on a tie the later kind wins.
    const rank = { search: 0, page: 1, document: 1, image: 1 };
    records.sort((a, b) => a.at - b.at || rank[a.kind] - rank[b.kind] || a.order - b.order);
    return { checks, supported: Math.min(supported, checks), settledAt: Math.max(0, ...answeredAt.values()), latest: records.at(-1) ?? null };
  }

  /**
   * @param {unknown} wire The research payload, or null before the first one arrives.
   * @param {{elapsedMs: number, lang: 'ko' | 'en', steps?: string[]}} when
   * @returns {View}
   */
  function describe(wire, { elapsedMs, lang, steps = [] }) {
    const text = TEXT[lang === 'ko' ? 'ko' : 'en'];
    const { checks, supported, settledAt, latest } = parse(wire);
    const slow = elapsedMs >= SLOW_MS ? text.slow : '';
    const view = (stage, line, ...details) => ({ stage, line, detail: details.filter(Boolean).join(' · ') });

    if (!wire?.goal) return view('understanding', text.reading, slow);
    if (steps.at(-1) === OFFICE) return view('writing', text.office, slow);
    const doing = latest && action(latest, text, lang);
    const part = ROADMAP[steps.findLast((step) => Object.hasOwn(ROADMAP, step))];
    if (part === 'plan') return view('writing', text.plan, text.minutes);
    if (part) return view(doing?.stage ?? 'searching', text[part], doing?.detail, text.minutes);
    if (checks > 0 && supported === checks) {
      // What was opened after that is there to find what the answer would lack.
      return doing && settledAt && latest.at > settledAt
        ? view(doing.stage, text.more, doing.detail, slow)
        : view('writing', text.complete, text.writing);
    }
    if (!doing) return view('understanding', text.organized, text.whereTo, slow);
    if (checks > 1 && supported > 0) return view('found', text.found(checks, supported), doing.line, slow);
    return view(doing.stage, doing.line, doing.detail, slow);
  }

  /** What the latest record shows the assistant doing now: its stage, the stage's sentence, and the specific. */
  function action(record, text, lang) {
    if (record.kind === 'search') {
      const where = Object.hasOwn(SOURCES, record.source) ? SOURCES[record.source][lang === 'ko' ? 'ko' : 'en'] : '';
      return { stage: 'searching', line: text.searching, detail: [where, text.quote(record.query)].filter(Boolean).join(' · ') };
    }
    return { stage: 'reading', line: text[record.kind], detail: record.title ? text.quote(record.title) : '' };
  }

  async function loadResearch(runId, signal) {
    const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/research`, { cache: 'no-store', signal });
    return { status: response.status, body: response.ok ? await response.json() : null };
  }

  /**
   * Follows one run's research while it is open. One request at a time, at least FETCH_GAP_MS apart, started when the
   * step count moves and otherwise every FALLBACK_MS. A refused or failed request keeps what was last shown.
   * `view` is paced: a message stays HOLD_MS before another replaces it, and `onChange` is called when a held one is due.
   * @param {{onChange: () => void, load?: typeof loadResearch, now?: () => number, timers?: Pick<typeof globalThis, 'setTimeout' | 'clearTimeout'>}} options
   */
  function watch({ onChange, load = loadResearch, now = Date.now, timers = globalThis }) {
    let epoch = 0;
    let runId = null;
    let seenSteps = -1;
    let wire = null;
    let inFlight = false;
    let lastStart = -Infinity;
    let abort = null;
    let fetchTimer = null;
    let fallbackTimer = null;
    let holdTimer = null;
    let shown = null;

    const clear = (timer) => timer !== null && timers.clearTimeout(timer);

    function stop() {
      epoch++;
      clear(fetchTimer);
      clear(fallbackTimer);
      clear(holdTimer);
      abort?.abort();
      fetchTimer = fallbackTimer = holdTimer = abort = null;
      runId = wire = shown = null;
      seenSteps = -1;
      inFlight = false;
    }

    function request() {
      if (inFlight || fetchTimer !== null || runId === null) return;
      fetchTimer = timers.setTimeout(fetchNow, Math.max(0, lastStart + FETCH_GAP_MS - now()));
    }

    async function fetchNow() {
      fetchTimer = null;
      clear(fallbackTimer);
      const mine = epoch;
      inFlight = true;
      lastStart = now();
      abort = new AbortController();
      let again = true;
      try {
        const { status, body } = await load(runId, abort.signal);
        if (mine !== epoch) return;
        if (status === 401 || status === 404) again = false;
        else if (body) {
          wire = body;
          onChange();
        }
      } catch {
        // The last message stays. The fallback timer tries again.
      } finally {
        if (mine === epoch) {
          inFlight = false;
          if (again) fallbackTimer = timers.setTimeout(request, FALLBACK_MS);
        }
      }
    }

    function follow(id, steps) {
      if (id !== runId) {
        // The question on its way has got its run. It is still the same one, so the sentence on the card keeps its time.
        const sent = runId === null ? shown : null;
        stop();
        shown = sent;
        runId = id;
        seenSteps = steps;
        request();
      } else if (steps !== seenSteps) {
        seenSteps = steps;
        request();
      }
    }

    /** Shows `next` at once when nothing has been shown or the shown one has had its time, else holds the shown one. */
    function pace(next) {
      const key = `${next.line}\n${next.detail}`;
      const t = now();
      if (shown && key !== shown.key && t - shown.since < HOLD_MS) {
        holdTimer ??= timers.setTimeout(() => {
          holdTimer = null;
          onChange();
        }, shown.since + HOLD_MS - t);
        return { ...shown.view, fresh: false };
      }
      clear(holdTimer);
      holdTimer = null;
      if (!shown || key !== shown.key) shown = { key, view: next, since: t, announced: false };
      const fresh = !shown.announced;
      shown.announced = true;
      return { ...shown.view, fresh };
    }

    /**
     * The message to show for the turn that is running, and the start of following it. A question on its way has no `runId` yet.
     * @param {{runId: string | null, steps: string[], goal: object | null, startedAt: number}} turn
     * @returns {View & {fresh: boolean}}
     */
    function view(turn, lang) {
      follow(turn.runId, turn.steps.length);
      const known = { ...wire, goal: wire?.goal ?? turn.goal };
      return pace(describe(known, { elapsedMs: Math.max(0, now() - turn.startedAt), lang, steps: turn.steps }));
    }

    return { view, stop };
  }

  /** A soft micro-settle for a new status line, skipped when motion is reduced or colours are forced. */
  function fade(node) {
    if (!node?.animate || !uiMotion.allowed) return;
    node.animate(
      [
        { opacity: 0, transform: 'translate3d(0, 3px, 0)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      ],
      { duration: uiMotion.regular, easing: uiMotion.glide },
    );
  }

  return Object.freeze({ describe, watch, fade, HOLD_MS, SLOW_MS });
})();

if (typeof module === 'object' && module.exports) module.exports = WaitProgress;
