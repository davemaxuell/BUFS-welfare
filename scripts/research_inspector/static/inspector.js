'use strict';
/*
 * The research inspector page. One classic script, no framework. Every value from the server reaches the page through
 * textContent or a text node, links exist only for http(s) addresses, and the answer goes through AnswerView only.
 *
 * Data: the server returns a Bundle (inspection.py's dataclasses as JSON). The page reads those field names as they are.
 * State lives in one object plus the URL hash: #src=<file or chat>&run=<index>&sec=<section>&sel=<ref>.
 */
(() => {
  const NR = 'not recorded';
  const SVG = 'http://www.w3.org/2000/svg';
  const SECTIONS = [
    ['overview', 'Overview'],
    ['timeline', 'Timeline'],
    ['records', 'Records'],
    ['steps', 'Steps'],
    ['answer', 'Answer'],
    ['raw', 'Raw'],
  ];
  const TONE_WORD = { good: 'OK', warning: 'Warning', critical: 'Problem', neutral: 'Note' };
  const GLYPH = {
    good: 'M8 12.5l3 3 5-6',
    warning: 'M12 9v4.5M12 16.6v.1',
    critical: 'M9.2 9.2l5.6 5.6M14.8 9.2l-5.6 5.6',
    neutral: 'M12 11v5M12 8.2v.1',
  };
  const RING = { good: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z', critical: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z', neutral: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z', warning: 'M12 3.4l9.6 16.8H2.4z' };
  const SHAPE = {
    search: 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z',
    read: 'M4.5 4.5h15v15h-15z',
    note: 'M12 2.8l9.2 9.2-9.2 9.2L2.8 12z',
  };
  const KIND_LABEL = { search: 'Search', read: 'Source', note: 'Note', check: 'Check', evidence: 'Evidence', step: 'Step', turn: 'Turn', result: 'Result', score: 'Evaluator' };
  const REL_LABEL = {
    about: 'is about', has: 'has', cites: 'cites', cited_by: 'cited by', closes: 'closes lead', closed_by: 'closed by', turn_of: 'ran in', in_turn: 'ran here',
  };
  const STOP = {
    finished: 'Finished', steps_spent: 'Steps used', step_limit: 'Step limit', timed_out: 'Timed out', agent_error: 'Error', stopped_by_user: 'Stopped',
    interrupted: 'Interrupted', superseded: 'Superseded', scope_reply: 'Scope reply', queued: 'Queued', running: 'Running',
    time_limit: 'Time limit', token_limit: 'Token limit', cost_limit: 'Spending limit', usage_unknown: 'Missing receipt',
  };
  const SECTION_OF = { check: 'overview', evidence: 'overview', result: 'overview', score: 'overview', search: 'records', read: 'records', note: 'records', step: 'steps', turn: 'steps' };

  const S = {
    tab: 'live',
    conversations: null,
    catalog: null,
    railError: '',
    filter: '',
    bundle: null,
    src: null,
    loading: false,
    error: '',
    route: { src: null, run: null, sec: 'overview', sel: null },
    readKind: 'all',
    stepFilter: 'all',
    open: new Set(),
    poll: null,
    theme: 'light',
  };
  const $ = (selector) => document.querySelector(selector);

  /* ── DOM helpers */
  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [name, value] of Object.entries(props ?? {})) {
      if (value == null || value === false) continue;
      if (name === 'class') el.className = value;
      else if (name === 'text') el.textContent = value;
      else if (name.startsWith('on')) el.addEventListener(name.slice(2), value);
      else el.setAttribute(name, value === true ? '' : String(value));
    }
    el.append(...kids.flat(Infinity).filter((kid) => kid != null && kid !== false));
    return el;
  }
  function svg(tag, attrs, ...kids) {
    const el = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attrs ?? {})) el.setAttribute(name, value);
    el.append(...kids);
    return el;
  }
  const path = (d, extra) => svg('path', { d, ...extra });
  function icon(name) {
    const el = svg('svg', { class: 'icon', 'aria-hidden': 'true' });
    el.append(svg('use', { href: `#i-${name}` }));
    return el;
  }
  function toneIcon(tone) {
    return svg('svg', { class: 'tone-icon', viewBox: '0 0 24 24', 'aria-hidden': 'true' }, path(RING[tone], { class: 'ring' }), path(GLYPH[tone], { class: 'glyph' }));
  }
  function chip(tone, word, title) {
    return h('span', { class: `badge tone-${tone}`, title }, toneIcon(tone), h('span', { text: word }));
  }
  const muted = (text = NR) => h('span', { class: 'nr', text });
  const num = (n) => (n == null ? null : Number(n).toLocaleString('en-US'));
  const usd = (n) => (n == null ? null : `$${Number(n).toFixed(4)}`);
  const secs = (n) => (n == null ? null : `${Number(n).toLocaleString('en-US', { maximumFractionDigits: 1 })} s`);
  const orNR = (value) => (value == null || value === '' ? muted() : value);
  function link(url, text) {
    try {
      const u = new URL(url);
      if (u.protocol === 'http:' || u.protocol === 'https:') {
        return h('a', { href: u.href, target: '_blank', rel: 'noopener noreferrer', class: 'ext' }, text ?? url, h('span', { class: 'visually-hidden', text: ' (opens in a new tab)' }));
      }
    } catch {
      /* not a URL */
    }
    return h('span', { class: 'mono', text: url });
  }
  const split = (ref) => {
    const [kind, n] = ref.split(':');
    return [kind, n === undefined ? null : Number(n)];
  };
  const refLabel = (ref) => {
    const [kind, n] = split(ref);
    return n === null ? KIND_LABEL[kind].toLowerCase() : `${KIND_LABEL[kind].toLowerCase()} ${n}`;
  };
  function refChip(ref, label) {
    return h('button', { type: 'button', class: 'ref', 'data-ref': ref, onclick: () => go({ sel: ref }) }, label ?? refLabel(ref));
  }
  const refs = (list, label) => h('span', { class: 'refs' }, list.map((r) => refChip(r, label?.(r))));

  /* ── tones and words for each record */
  const SEARCH_TONE = { useful: 'good', partial: 'warning', irrelevant: 'warning', empty: 'warning', blocked: 'critical', error: 'critical', results: 'neutral' };
  const STATE_TONE = { supported: 'good', open: 'warning', needs_input: 'warning', mismatch: 'warning', conflict: 'warning' };
  const SCORE_TONE = { pass: 'good', review: 'warning', fail: 'critical' };
  const COMPLETION_TONE = { complete: 'good', partial: 'warning', clarify: 'warning' };
  const PHASE_TONE = { queued: 'neutral', running: 'neutral', done: 'neutral', error: 'critical', interrupted: 'warning', stopped: 'warning', superseded: 'warning', recorded: 'neutral' };
  const words = (s) => String(s).replaceAll('_', ' ');

  function judge(t, ref) {
    const [kind] = split(ref);
    const r = recordOf(t, ref);
    if (!r) return { tone: 'neutral', word: NR };
    if (kind === 'search') return { tone: SEARCH_TONE[r.outcome] ?? 'neutral', word: r.outcome ? words(r.outcome) : NR };
    if (kind === 'read') {
      if (r.usable === false) return { tone: 'critical', word: `unusable: ${words(r.unusable_because ?? r.outcome)}` };
      return { tone: r.usable ? (r.outcome === 'read' ? 'good' : 'warning') : 'neutral', word: r.outcome ? words(r.outcome) : NR };
    }
    if (kind === 'note') {
      if (r.kind === 'failed') return { tone: 'critical', word: 'failed attempt' };
      if (r.kind === 'lead') return { tone: r.closed_by ? 'neutral' : 'warning', word: r.closed_by ? 'lead, closed' : 'lead, open' };
      const tone = r.coverage === 'supported' ? 'good' : STATE_TONE[r.coverage] ?? 'neutral';
      return { tone, word: r.coverage ? `finding, ${words(r.coverage)}` : 'finding' };
    }
    return { tone: 'neutral', word: '' };
  }

  function recordOf(t, ref) {
    const [kind, n] = split(ref);
    const find = (list, key = 'id') => list?.find((item) => item[key] === n);
    switch (kind) {
      case 'check': return find(t.checks);
      case 'search': return find(t.searches);
      case 'read': return find(t.reads);
      case 'note': return find(t.notes);
      case 'evidence': return find(t.evidence, 'check_id');
      case 'step': return find(t.steps, 'seq');
      case 'turn': return find(t.turns, 'turn');
      case 'result': return { outcome: t.outcome, usage: t.usage };
      case 'score': return t.score;
      default: return undefined;
    }
  }

  function summaryOf(t, ref) {
    const [kind] = split(ref);
    const r = recordOf(t, ref);
    if (!r) return '';
    if (kind === 'search') return `${r.query ?? ''} in ${r.source ?? '?'}, page ${r.page ?? '?'}${r.hit_count != null ? `, ${r.hit_count} ${r.hit_count === 1 ? 'hit' : 'hits'}` : ''}`;
    if (kind === 'read') return `${r.kind ?? 'source'}: ${r.title ?? r.source_url ?? r.detail ?? ''}`;
    if (kind === 'note') return `${r.kind}: ${r.content ?? ''}`;
    if (kind === 'step') return r.text;
    return '';
  }

  /* ── routing */
  const encode = (v) => encodeURIComponent(v).replaceAll('%2F', '/').replaceAll('%3A', ':');
  function parseHash() {
    const route = { src: null, run: null, sec: 'overview', sel: null };
    for (const part of location.hash.slice(1).split('&')) {
      const at = part.indexOf('=');
      if (at < 1) continue;
      const key = part.slice(0, at);
      const value = decodeURIComponent(part.slice(at + 1));
      if (key === 'src' || key === 'sel') route[key] = value || null;
      if (key === 'run' && /^\d+$/.test(value)) route.run = Number(value);
      if (key === 'sec' && SECTIONS.some(([id]) => id === value)) route.sec = value;
    }
    return route;
  }
  function hashOf(route) {
    const parts = [];
    if (route.src) parts.push(`src=${encode(route.src)}`);
    if (route.run != null) parts.push(`run=${route.run}`);
    if (route.sec !== 'overview') parts.push(`sec=${route.sec}`);
    if (route.sel) parts.push(`sel=${encode(route.sel)}`);
    return parts.length ? `#${parts.join('&')}` : '';
  }
  function go(patch, { replace = false } = {}) {
    const next = { ...S.route, ...patch };
    if (patch.src !== undefined && patch.src !== S.route.src) Object.assign(next, { run: patch.run ?? null, sel: patch.sel ?? null });
    if (patch.run !== undefined && patch.run !== S.route.run && patch.sel === undefined) next.sel = null;
    const hash = hashOf(next);
    if (replace) {
      history.replaceState(null, '', hash || location.pathname);
      apply();
    } else if (hash !== location.hash) {
      location.hash = hash;
    }
  }

  /* ── data */
  async function api(url) {
    let response;
    try {
      response = await fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' });
    } catch {
      throw new Error('The inspector server is not reachable.');
    }
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.message ?? `The server answered ${response.status}.`);
    return body;
  }
  async function loadRail(tab, force = false) {
    S.railError = '';
    try {
      if (tab === 'live' && (force || !S.conversations)) S.conversations = await api('/inspect/conversations');
      if (tab === 'files' && (force || !S.catalog)) S.catalog = await api('/inspect/files');
    } catch (error) {
      S.railError = error.message;
      if (tab === 'live') S.conversations = null;
      else S.catalog = null;
    }
    renderRail();
  }
  const bundleUrl = (src) => (src.startsWith('live/') ? `/inspect/live/${src.slice(5)}` : `/inspect/files/${src.slice(6)}`);
  async function loadBundle(src, { quiet = false } = {}) {
    if (!quiet) {
      S.loading = true;
      S.error = '';
      renderMain();
    }
    try {
      const bundle = await api(bundleUrl(src));
      if (S.route.src !== src) return;
      S.bundle = bundle;
      S.error = '';
    } catch (error) {
      if (S.route.src !== src) return;
      S.error = error.message;
      if (!quiet) S.bundle = null;
    }
    S.loading = false;
    render(true);
    schedulePoll();
  }
  function schedulePoll() {
    clearTimeout(S.poll);
    const active = S.bundle?.format === 'live' && S.bundle.traces.some((t) => ['queued', 'running'].includes(t.outcome.phase));
    if (active && S.route.src) S.poll = setTimeout(() => loadBundle(S.route.src, { quiet: true }), 2000);
  }

  /* ── applying the route */
  let shown = { src: null, run: undefined, sec: null, bundle: null };
  function apply() {
    S.route = parseHash();
    if (S.route.src !== S.src) {
      clearTimeout(S.poll);
      S.src = S.route.src;
      S.bundle = null;
      S.error = '';
      S.loading = false;
      if (S.src) {
        S.tab = S.src.startsWith('live/') ? 'live' : 'files';
        loadRail(S.tab);
        loadBundle(S.src);
        return;
      }
    }
    render();
  }
  function render(force = false) {
    const main = $('#main');
    const same = shown.src === S.route.src && shown.run === S.route.run;
    if (force || !same || shown.sec !== S.route.sec || shown.bundle !== S.bundle) {
      const keep = main.scrollTop;
      renderMain();
      main.scrollTop = same ? keep : 0;
      shown = { src: S.route.src, run: S.route.run, sec: S.route.sec, bundle: S.bundle };
    }
    renderRail();
    applySelection();
  }

  /* ── rail */
  function renderRail() {
    document.querySelectorAll('.tabs [role="tab"]').forEach((tab) => {
      const on = tab.id === `tab-${S.tab}`;
      tab.setAttribute('aria-selected', String(on));
      tab.tabIndex = on ? 0 : -1;
    });
    const list = $('#rail-list');
    const needle = S.filter.trim().toLowerCase();
    $('#rail-status').textContent = S.railError;
    const items = [];
    if (S.tab === 'live') {
      for (const c of S.conversations ?? []) {
        if (needle && !`${c.title} ${c.status}`.toLowerCase().includes(needle)) continue;
        const src = `live/${c.message_id}`;
        items.push(
          h('li', {}, h('button', { type: 'button', class: 'rail-item list-row', 'aria-current': S.route.src === src ? 'true' : null, onclick: () => go({ src }) },
            h('span', { class: 'rail-title', text: c.title || '(untitled)' }),
            h('span', { class: 'rail-meta' }, chip(PHASE_TONE[c.status] ?? 'neutral', words(c.status ?? '?')))))
        );
      }
      if (!items.length && !S.railError && S.conversations) items.push(h('li', { class: 'rail-note', text: needle ? 'No chat matches the filter.' : 'This browser has no chats yet. Ask the assistant a question first.' }));
    } else {
      for (const f of S.catalog ?? []) {
        if (needle && !`${f.key}`.toLowerCase().includes(needle)) continue;
        const src = `files/${f.key}`;
        items.push(
          h('li', {}, h('button', { type: 'button', class: 'rail-item list-row', 'aria-current': S.route.src === src ? 'true' : null, onclick: () => go({ src }) },
            h('span', { class: 'rail-title mono', text: f.name }),
            h('span', { class: 'rail-meta', text: `${f.folder} · ${(f.bytes / 1024).toFixed(f.bytes < 10240 ? 1 : 0)} KB · ${new Date(f.modified * 1000).toLocaleDateString('en-CA')}` })))
        );
      }
      if (!items.length && !S.railError && S.catalog) items.push(h('li', { class: 'rail-note', text: needle ? 'No file matches the filter.' : 'No JSON files in the listed folders.' }));
    }
    list.replaceChildren(...items);
    list.setAttribute('aria-label', S.tab === 'live' ? 'Recent chats' : 'Saved evaluation files');
  }

  /* ── main */
  const traceOf = () => {
    const b = S.bundle;
    if (!b) return null;
    if (b.traces.length === 1) return b.traces[0];
    return S.route.run != null ? b.traces[S.route.run] ?? null : null;
  };
  function renderMain() {
    const main = $('#main');
    if (S.loading) return main.replaceChildren(h('p', { class: 'empty', role: 'status', text: 'Loading...' }));
    if (!S.bundle) {
      return main.replaceChildren(
        S.error
          ? h('div', { class: 'notice callout tone-critical', role: 'alert' }, chip('critical', 'Problem'), h('p', { text: S.error }))
          : h('div', { class: 'empty' }, h('h2', { text: 'Pick a run' }), h('p', { text: 'Choose a chat under Live or a saved evaluation file under Files. Both are read-only.' }))
      );
    }
    const b = S.bundle;
    const trace = traceOf();
    const parts = [bundleHeader(b)];
    if (S.error) parts.push(h('div', { class: 'notice callout tone-warning', role: 'alert' }, chip('warning', 'Warning'), h('p', { text: `Refresh failed: ${S.error}` })));
    if (b.traces.length > 1) parts.push(suiteTable(b, trace != null));
    if (trace) parts.push(traceView(trace));
    else if (b.traces.length > 1) parts.push(h('p', { class: 'empty', text: 'Pick a run in the table to see what it did.' }));
    main.replaceChildren(...parts);
  }

  function bundleHeader(b) {
    const meta = Object.entries(b.meta ?? {});
    return h('section', { class: 'bundle-head' },
      h('p', { class: 'crumb' }, h('span', { class: 'mono', text: b.source }), ' ', chip('neutral', words(b.format))),
      meta.length
        ? h('details', { class: 'meta' }, h('summary', { text: 'File details' }), h('dl', {}, meta.flatMap(([k, v]) => [h('dt', { text: words(k) }), h('dd', { text: v })])))
        : null);
  }

  /* ── suite table */
  function sumOf(traces, pick) {
    const values = traces.map(pick).filter((v) => v != null);
    return values.length ? values.reduce((a, b) => a + b, 0) : null;
  }
  function suiteTable(b, collapsed) {
    const live = b.format === 'live';
    const rows = b.traces.map((t, i) => {
      const u = t.usage;
      return h('tr', { class: S.route.run === i ? 'is-current' : null },
        h('th', { scope: 'row' }, h('button', { type: 'button', class: 'row-open', 'aria-current': S.route.run === i ? 'true' : null, onclick: () => go({ run: i }) }, t.label || `Run ${i + 1}`)),
        live ? h('td', {}, chip(PHASE_TONE[t.outcome.phase], words(t.outcome.phase))) : null,
        h('td', {}, t.score ? scoreChip(t.score) : muted(live ? 'none' : NR)),
        h('td', {}, t.outcome.completion ? chip(COMPLETION_TONE[t.outcome.completion], t.outcome.completion) : muted()),
        h('td', { class: 'n' }, u.steps_used == null ? muted() : `${u.steps_used} / ${u.max_steps ?? '?'}`),
        h('td', { class: 'n' }, orNR(secs(u.seconds))),
        h('td', { class: 'n' }, u.tokens ? `${num(u.tokens.input)} / ${num(u.tokens.output)}` : muted()),
        h('td', { class: 'n' }, resultOf(t).usage_incomplete ? 'Unknown' : orNR(usd(u.cost_usd))));
    });
    const traces = b.traces;
    const scored = traces.filter((t) => t.score);
    const count = (name) => scored.filter((t) => t.score.outcome === name).length;
    const total = {
      runs: traces.length, passed: count('pass'), review: count('review'), failed: count('fail'),
      input: sumOf(traces, (t) => t.usage.tokens?.input), cache: sumOf(traces, (t) => t.usage.tokens?.cache_read), output: sumOf(traces, (t) => t.usage.tokens?.output),
      seconds: sumOf(traces, (t) => t.usage.seconds), cost: sumOf(traces, (t) => t.usage.cost_usd),
    };
    const rec = b.recorded_totals;
    const differs = [];
    const cell = (value, text, recorded, tolerance) => {
      const off = recorded != null && value != null && Math.abs(value - recorded) > tolerance;
      return { text, off };
    };
    const outcomeText = scored.length ? `${total.passed} pass, ${total.review} review, ${total.failed} fail` : null;
    const sumRow = h('tr', { class: 'total' }, h('th', { scope: 'row', text: `Sum of the ${traces.length} runs` }), live ? h('td') : null, h('td', { text: outcomeText ?? '' }), h('td'), h('td'), h('td', { class: 'n' }, orNR(secs(total.seconds))),
      h('td', { class: 'n' }, total.input == null ? muted() : `${num(total.input)} / ${num(total.output)}`),
      h('td', { class: 'n' }, traces.some(t => resultOf(t).usage_incomplete) ? 'Incomplete' : orNR(usd(total.cost))));
    const out = [sumRow];
    if (rec) {
      const c = {
        seconds: cell(total.seconds, secs(rec.seconds), rec.seconds, 0.15 * traces.length),
        tokens: cell(total.input, rec.tokens ? `${num(rec.tokens.input)} / ${num(rec.tokens.output)}` : null, rec.tokens?.input, 0),
        output: cell(total.output, null, rec.tokens?.output, 0),
        cost: cell(total.cost, usd(rec.estimated_usd), rec.estimated_usd, 1e-5 * traces.length + 1e-6),
        runs: cell(total.runs, null, rec.runs, 0),
        passed: cell(total.passed, null, rec.passed, 0),
      };
      if (c.seconds.off) differs.push('seconds');
      if (c.tokens.off || c.output.off) differs.push('tokens');
      if (c.cost.off) differs.push('cost');
      if (c.runs.off) differs.push('run count');
      if (scored.length && (rec.passed != null && c.passed.off)) differs.push('passed count');
      const recordedOutcome = rec.passed != null ? `${rec.passed} pass, ${rec.review ?? 0} review, ${rec.failed ?? 0} fail` : '';
      const flag = (x) => (x.off ? [' ', chip('warning', 'differs')] : []);
      out.push(h('tr', { class: 'total' }, h('th', { scope: 'row', text: "The file's own totals" }), live ? h('td') : null, h('td', { text: recordedOutcome }), h('td'), h('td'),
        h('td', { class: 'n' }, orNR(c.seconds.text), flag(c.seconds)), h('td', { class: 'n' }, c.tokens.text ? c.tokens.text : muted(), flag(c.tokens)), h('td', { class: 'n' }, orNR(c.cost.text), flag(c.cost))));
    }
    const body = [
      h('table', { class: 'grid' },
        h('caption', { text: 'Runs. Open one to see what it did.' }),
        h('thead', {}, h('tr', {}, h('th', { scope: 'col', text: 'Run' }), live ? h('th', { scope: 'col', text: 'Status' }) : null, h('th', { scope: 'col', text: 'Evaluator' }), h('th', { scope: 'col', text: 'Completion' }),
          h('th', { scope: 'col', class: 'n', text: 'Steps used / limit' }), h('th', { scope: 'col', class: 'n', text: 'Time' }), h('th', { scope: 'col', class: 'n', text: 'Tokens in / out' }), h('th', { scope: 'col', class: 'n', text: 'Cost' }))),
        h('tbody', {}, rows), h('tfoot', {}, out)),
      rec ? (differs.length ? h('p', { class: 'differs' }, chip('warning', 'Warning'), ` The sum of the runs differs from the file's own totals: ${differs.join(', ')}.`) : h('p', { class: 'differs ok' }, chip('good', 'OK'), " The sum of the runs matches the file's own totals.")) : null,
    ];
    if (!collapsed) return h('section', { class: 'suite card', 'aria-label': 'Runs in this source' }, body);
    const mismatch = rec && differs.length;
    return h('details', { class: 'suite card' }, h('summary', {}, `All ${traces.length} runs and their totals`, mismatch ? [' ', chip('warning', 'totals differ')] : null), body);
  }
  function scoreChip(score) {
    const outcome = score.outcome ?? (score.passed == null ? null : score.passed ? 'pass' : 'fail');
    if (!outcome) return muted();
    return chip(SCORE_TONE[outcome], score.outcome ? outcome : `${outcome} (no outcome field)`);
  }

  /* ── trace */
  function resultOf(t) {
    return t.raw?.result ?? t.raw?.turn?.result ?? t.raw?.research?.usage ?? t.raw?.turn?.usage ?? {};
  }
  function tile(label, content, ref, note) {
    const body = content == null || content === '' ? muted() : content;
    const el = h('div', { class: `tile${note ? ' wide' : ''}` }, h('div', { class: 'tile-label', text: label }), h('div', { class: 'tile-value' }, body), note ? h('div', { class: 'sub', text: note }) : null);
    if (!ref) return el;
    el.dataset.ref = ref;
    return el;
  }
  function traceView(t) {
    const u = t.usage;
    const result = resultOf(t);
    const stop = t.reasons.find((r) => STOP[r.code]);
    const tk = u.tokens;
    const tokenNote = tk
      ? `${num(tk.cache_read)} of the input cached${u.vision ? `; vision ${num(u.vision.input)} in and ${num(u.vision.output)} out, already inside` : ''}`
      : null;
    const tiles = h('div', { class: 'tiles' },
      tile('Stop cause', stop ? chip(stop.tone, STOP[stop.code]) : null, 'result'),
      tile('Completion', t.outcome.completion ? chip(COMPLETION_TONE[t.outcome.completion], t.outcome.completion) : t.outcome.scope_reply ? chip('neutral', 'no research') : null),
      tile('Steps used', u.steps_used == null ? null : `${u.steps_used} of ${u.max_steps ?? '?'}`),
      tile('Elapsed', u.seconds == null ? null : [secs(u.seconds), u.queue_seconds >= 1 ? h('span', { class: 'sub', text: ` · waited ${secs(u.queue_seconds)} in the queue` }) : null]),
      tile(result.usage_incomplete ? 'Known tokens' : 'Tokens', tk ? `${num(tk.input)} in · ${num(tk.output)} out` : null, null, tokenNote),
      result.usage_incomplete ? tile('Total cost', 'Unknown', 'result', 'A request returned no usage receipt.') : tile('Cost, as recorded', usd(u.cost_usd)),
      Array.isArray(result.goal_failures) ? tile('Goal request failures', result.goal_failures.join(' · '), 'result') : null,
      t.score ? tile('Evaluator', scoreChip(t.score), 'score') : null);
    return h('article', { class: 'trace' },
      h('header', { class: 'trace-head' },
        t.label && t.label !== t.question ? h('p', { class: 'eyebrow', text: t.label }) : null,
        h('h2', { class: 'question', lang: 'ko', text: t.question ?? 'Question not recorded' }),
        t.goal?.objective ? h('p', { class: 'objective' }, h('span', { class: 'sub', text: 'Interpreted goal: ' }), h('span', { lang: 'ko', text: t.goal.objective })) : h('p', { class: 'objective' }, h('span', { class: 'sub', text: 'Interpreted goal: ' }), muted(t.outcome.scope_reply ? 'none, this was a scope reply' : NR)),
        tiles),
      sectionTabs(),
      h('div', { class: 'section', id: 'section', role: 'tabpanel', 'aria-labelledby': `sec-${S.route.sec}` }, sectionBody(t)));
  }
  function sectionTabs() {
    return h('div', { class: 'sec-tabs', role: 'tablist', 'aria-label': 'Sections' }, SECTIONS.map(([id, label], i) =>
      h('button', { type: 'button', role: 'tab', id: `sec-${id}`, 'aria-selected': String(S.route.sec === id), tabindex: S.route.sec === id ? 0 : -1, onclick: () => go({ sec: id }) }, label, h('kbd', { text: String(i + 1) }))));
  }
  function sectionBody(t) {
    return { overview, timeline, records, steps, answer, raw }[S.route.sec](t);
  }
  const empty = (text) => h('p', {}, muted(text));
  const card = (title, ...kids) => h('section', { class: 'card' }, h('h3', { text: title }), ...kids);

  /* ── overview */
  function overview(t) {
    const g = t.goal;
    const list = (title, items) => (items == null ? null : h('div', {}, h('h4', { text: title }), items.length ? h('ul', { lang: 'ko' }, items.map((x) => h('li', { text: x }))) : h('p', { class: 'nr', text: 'none' })));
    const goal = card('Interpreted goal',
      g ? [h('p', { lang: 'ko', class: 'objective-text', text: g.objective }), list('Constraints', g.constraints), list('Unknowns', g.unknowns), list('Plan', g.plan), g.optional_context?.length ? list('Optional context', g.optional_context) : null] : empty(t.outcome.scope_reply ? 'No goal. The scope check answered with a fixed reply.' : 'This source did not record a goal.'));
    const why = card('Why it ended this way', t.reasons.length ? h('ul', { class: 'why' }, t.reasons.map((r) =>
      h('li', { class: `why-item tone-${r.tone}` }, chip(r.tone, TONE_WORD[r.tone]), h('span', { class: 'why-text', text: r.text }), r.derived ? h('span', { class: 'derived', title: 'Follows from a documented server rule rather than one stored field.', text: 'derived' }) : null, refs(r.refs)))) : empty('Nothing to explain from what was recorded.'));
    const cards = [h('div', { class: 'cols' }, goal, why)];
    if (t.score) cards.push(evaluatorCard(t.score));
    cards.push(unresolvedCard(t), checksCard(t));
    return h('div', {}, cards);
  }
  function evaluatorCard(score) {
    const crit = score.criteria ? Object.entries(score.criteria).map(([k, ok]) => chip(ok ? 'good' : 'critical', `${k}: ${ok ? 'pass' : 'fail'}`)) : null;
    const lists = Object.entries(score.lists ?? {}).filter(([, v]) => v.length);
    const diag = Object.entries(score.diagnostics ?? {});
    return h('section', { class: 'card', 'data-ref': 'score' }, h('h3', { text: 'Evaluator, copied from the file' }),
      h('p', {}, scoreChip(score), score.variant ? h('span', { class: 'sub', text: ` · variant ${score.variant}` }) : null),
      crit ? h('p', { class: 'chips' }, crit) : null,
      lists.length ? h('dl', { class: 'facts' }, lists.flatMap(([k, v]) => [h('dt', { text: k }), h('dd', { lang: 'ko', text: v.join(', ') })])) : null,
      diag.length ? h('dl', { class: 'facts compact' }, diag.flatMap(([k, v]) => [h('dt', { text: words(k) }), h('dd', { text: v == null ? NR : String(v) })])) : null,
      score.review ? h('p', {}, chip(score.review.correct ? 'good' : score.review.correct === false ? 'critical' : 'neutral', score.review.correct ? 'reviewer: correct' : score.review.correct === false ? 'reviewer: not correct' : 'reviewer: no verdict'), ' ', h('span', { text: score.review.note ?? '' })) : null);
  }
  function unresolvedCard(t) {
    const items = [];
    for (const c of t.checks ?? []) if (c.state === 'open' || c.state === 'needs_input') items.push(h('li', {}, refChip(`check:${c.id}`), ` is ${words(c.state)}${c.text ? `: ${c.text}` : ''}`));
    for (const n of t.notes ?? []) if (n.kind === 'lead' && !n.closed_by) items.push(h('li', {}, refChip(`note:${n.id}`), ` is an open lead: ${n.content}`));
    for (const u of t.goal?.unknowns ?? []) items.push(h('li', { lang: 'ko', text: `Unknown from the goal: ${u}` }));
    const known = t.checks != null || t.goal != null;
    return card('Unresolved', items.length ? h('ul', { class: 'plain' }, items) : known ? h('p', { class: 'nr', text: 'Nothing is recorded as unresolved.' }) : empty());
  }
  function checksCard(t) {
    if (!t.checks) return card('Checks', empty('This source did not record the goal checks.'));
    const rows = t.checks.flatMap((c) => {
      const ev = c.evidence;
      const findings = t.notes ? t.notes.filter((n) => n.check_id === c.id && n.kind === 'finding').length : null;
      const open = S.open.has(c.id);
      const main = h('tr', { 'data-ref': `check:${c.id}`, 'data-row': `check:${c.id}` },
        h('th', { scope: 'row' }, h('button', { type: 'button', class: 'row-open', 'aria-expanded': String(open), onclick: () => { open ? S.open.delete(c.id) : S.open.add(c.id); go({ sel: `check:${c.id}` }); renderMain(); applySelection(); document.querySelector(`[data-row="check:${c.id}"] .row-open`)?.focus(); } }, icon('next'), `Check ${c.id}`)),
        h('td', { lang: 'ko', class: 'text', text: c.text ?? '' }, c.text == null ? muted() : null),
        h('td', {}, c.state ? chip(STATE_TONE[c.state], words(c.state)) : muted()),
        h('td', { 'data-ref': ev ? `evidence:${c.id}` : null }, ev ? (ev.verdict ? chip(STATE_TONE[ev.verdict] ?? 'neutral', words(ev.verdict)) : muted()) : muted()),
        h('td', {}, ev?.issue ? chip('critical', words(ev.issue)) : c.issue ? chip('warning', words(c.issue)) : ev ? h('span', { class: 'nr', text: 'none' }) : muted()),
        h('td', { lang: 'ko', class: 'text' }, ev ? (ev.basis ?? h('span', { class: 'nr', text: 'dropped by the server' })) : muted(),
          ev?.replacement_reason ? h('p', { class: 'sub' }, h('strong', { text: 'Source changed ' }), ev.replacement_reason) : null),
        h('td', { class: 'n' }, c.searches == null ? muted() : c.searches.length),
        h('td', { class: 'n' }, c.reads == null ? muted() : c.reads.length),
        h('td', { class: 'n' }, findings == null ? (c.has_finding == null ? muted() : c.has_finding ? 'yes' : 0) : findings),
        h('td', { class: 'n' }, c.open_leads == null ? muted() : c.open_leads.length));
      const out = [main];
      if (open) out.push(h('tr', { class: 'detail' }, h('td', { colspan: 10 }, checkDetail(t, c))));
      return out;
    });
    const head = ['Check', 'Text', 'Final state', 'Server verdict', 'Issue', 'Basis', 'Searches', 'Reads', 'Findings', 'Open leads'];
    return card('Checks and the evidence assessment',
      h('div', { class: 'scroll' }, h('table', { class: 'grid checks' }, h('thead', {}, h('tr', {}, head.map((x, i) => h('th', { scope: 'col', class: i > 5 ? 'n' : null, text: x })))), h('tbody', {}, rows))),
      h('p', { class: 'foot-note' }, 'Final state is what the run recorded. The server verdict is the evidence review of the agent\u2019s assessment. A check with a server issue lost its basis.'));
  }
  function checkDetail(t, c) {
    const group = (label, kind, ids) => (ids == null ? h('p', {}, h('span', { class: 'sub', text: `${label}: ` }), muted()) : h('p', {}, h('span', { class: 'sub', text: `${label}: ` }), ids.length ? refs(ids.map((i) => `${kind}:${i}`)) : h('span', { class: 'nr', text: 'none' })));
    const hist = c.history == null
      ? h('p', {}, h('span', { class: 'sub', text: 'State history, replayed with the current rules: ' }), muted('not replayed, a note or read does not fit today\u2019s model or there are no notes'))
      : h('p', {}, h('span', { class: 'sub', text: 'State history, replayed with the current rules: ' }), c.history.length ? c.history.map((s) => h('span', { class: 'step-chip' }, refChip(`note:${s.note_id}`), ' ', chip(STATE_TONE[s.state], words(s.state)), s.issue ? h('span', { class: 'sub', text: ` ${words(s.issue)}` }) : null)) : h('span', { class: 'nr', text: 'no note changed this check\u2019s state' }));
    return h('div', { class: 'detail-body' }, group('Searches', 'search', c.searches), group('Sources opened', 'read', c.reads), group('Notes', 'note', c.notes), hist);
  }

  /* ── timeline */
  const TICK_COLS = 96;
  function timeline(t) {
    const c = t.chronology;
    const out = [];
    if (!c.placed.length) {
      out.push(card('Timeline', empty(c.clock === 'none' ? 'This source did not record when anything happened. The table below lists the records in id order.' : 'No record is placed on a clock in this source. The table below lists them in id order.')));
    } else {
      out.push(card('Timeline', timelineLegend(), timelineChart(t)));
    }
    out.push(card('Chronology as a table', chronologyTable(t)));
    return h('div', {}, out);
  }
  function timelineLegend() {
    const kinds = ['search', 'read', 'note'].map((k) => h('span', { class: 'key-item' }, markIcon(k, 'neutral'), KIND_LABEL[k]));
    const tones = ['good', 'warning', 'critical', 'neutral'].map((tone) => h('span', { class: 'key-item' }, chip(tone, TONE_WORD[tone])));
    return h('p', { class: 'legend' }, h('span', { class: 'sub', text: 'Shape is the kind of record. The glyph and its tone are the outcome. ' }), kinds, tones);
  }
  function markIcon(kind, tone) {
    return svg('svg', { class: `mark-icon tone-${tone}`, viewBox: '0 0 24 24', 'aria-hidden': 'true' }, path(SHAPE[kind], { class: 'shape' }), path(GLYPH[tone], { class: 'glyph' }));
  }
  function niceTicks(max) {
    const raw = max / 6;
    const mag = 10 ** Math.floor(Math.log10(raw || 1));
    const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? mag;
    const ticks = [];
    for (let v = 0; v <= max + 1e-9; v += step) ticks.push(Math.round(v * 100) / 100);
    return ticks;
  }
  function timelineChart(t) {
    const c = t.chronology;
    const byTurn = c.clock === 'turn';
    const turns = byTurn ? Math.max(t.turns?.length ?? 0, ...c.placed.map((p) => p.at)) : 0;
    const span = byTurn ? turns : Math.max(t.usage.seconds ?? 0, ...c.placed.map((p) => p.at), 1);
    const cap = byTurn ? 4 : 1;
    const lanes = new Map();
    const laneOf = (ref) => {
      const id = recordOf(t, ref)?.check_id;
      return t.checks?.some((x) => x.id === id) ? id : null;
    };
    for (const p of c.placed) {
      const lane = laneOf(p.key);
      if (!lanes.has(lane)) lanes.set(lane, []);
      lanes.get(lane).push(p);
    }
    const order = [...(t.checks ?? []).map((x) => x.id), null].filter((id) => lanes.has(id));
    const xOf = (at) => (byTurn ? ((at - 0.5) / span) * 100 : (at / span) * 100);
    const grid = h('div', { class: 'tl' });
    grid.style.setProperty('--cols', String(byTurn ? turns : 8));
    const ticks = byTurn ? Array.from({ length: turns + 1 }, (_, i) => i / turns * 100) : niceTicks(span).map((v) => (v / span) * 100);
    for (const id of order) {
      const placed = lanes.get(id);
      const buckets = new Map();
      for (const p of placed) {
        const bucket = byTurn ? p.at : Math.round((p.at / span) * 33);
        if (!buckets.has(bucket)) buckets.set(bucket, []);
        buckets.get(bucket).push(p);
      }
      let rows = 1;
      const marks = [];
      for (const items of buckets.values()) {
        items.forEach((p, i) => {
          const row = Math.floor(i / cap);
          const inRow = Math.min(cap, items.length - row * cap);
          const offset = (i % cap - (inRow - 1) / 2) * 22;
          rows = Math.max(rows, row + 1);
          marks.push([p, row, offset]);
        });
      }
      const plot = h('div', { class: 'tl-plot' });
      plot.style.height = `${rows * 26 + 14}px`;
      for (const x of ticks) {
        const line = h('span', { class: 'tl-tick', 'aria-hidden': 'true' });
        line.style.left = `${x}%`;
        plot.append(line);
      }
      for (const [p, row, offset] of marks) plot.append(markButton(t, p, xOf(p.at), offset, row, byTurn));
      const check = t.checks?.find((x) => x.id === id);
      const label = id == null ? h('span', { class: 'tl-name' }, h('span', { class: 'sub', text: t.checks ? 'No check' : 'All records' })) : h('button', { type: 'button', class: 'tl-name', 'data-ref': `check:${id}`, onclick: () => go({ sel: `check:${id}` }) }, h('strong', { text: `Check ${id}` }), check?.text ? h('span', { lang: 'ko', class: 'tl-text', title: check.text, text: check.text }) : null);
      grid.append(h('div', { class: 'tl-label' }, label), h('div', { class: 'tl-cell' }, plot));
    }
    const axis = h('div', { class: 'tl-axis', 'aria-hidden': 'true' });
    if (byTurn) {
      for (let i = 1; i <= turns; i += 1) {
        const tick = h('span', { class: 'tl-label-x', text: String(i) });
        tick.style.left = `${xOf(i)}%`;
        axis.append(tick);
      }
    } else {
      for (const v of niceTicks(span)) {
        const tick = h('span', { class: 'tl-label-x', text: String(v) });
        tick.style.left = `${(v / span) * 100}%`;
        axis.append(tick);
      }
    }
    grid.append(h('div', { class: 'tl-label axis-title' }, byTurn ? 'Model turn' : 'Seconds since the run started'), h('div', { class: 'tl-axis-wrap' }, axis));
    return h('div', { class: 'tl-scroll', role: 'group', 'aria-label': 'Timeline of searches, sources and notes, one lane per check' }, grid);
  }
  function markButton(t, p, x, offset, row, byTurn) {
    const { tone, word } = judge(t, p.key);
    const [kind] = split(p.key);
    const r = recordOf(t, p.key);
    const when = byTurn ? `turn ${p.at}` : `${p.at} s`;
    const button = h('button', { type: 'button', class: `mark tone-${tone}`, 'data-ref': p.key, 'aria-label': `${refLabel(p.key)}, ${word}, ${when}, ${summaryOf(t, p.key)}`, onclick: () => go({ sel: p.key }) }, markIcon(kind, tone));
    button.style.left = `calc(${x}% + ${offset}px)`;
    button.style.top = `${7 + row * 26}px`;
    attachTip(button, () => [[word, `${refLabel(p.key)}${r?.check_id ? ` · check ${r.check_id}` : ''} · ${when}`], [summaryOf(t, p.key), '']]);
    return button;
  }
  function chronologyTable(t) {
    const c = t.chronology;
    const out = [];
    const recordRow = (key, extra) => {
      const { tone, word } = judge(t, key);
      const r = recordOf(t, key);
      return h('tr', { 'data-ref': key, 'data-row': key },
        h('td', { text: KIND_LABEL[split(key)[0]] }), h('td', {}, refChip(key)), h('td', { class: 'n' }, r?.check_id ?? muted('none')),
        h('td', { lang: 'ko', class: 'text', text: summaryOf(t, key) }), h('td', {}, chip(tone, word)), extra ?? null);
    };
    const head = (...extra) => h('thead', {}, h('tr', {}, ['Kind', 'Record', 'Check', 'What', 'Outcome', ...extra].map((x) => h('th', { scope: 'col', text: x }))));
    if (c.placed.length && c.clock === 'turn') {
      const turns = Math.max(t.turns?.length ?? 0, ...c.placed.map((p) => p.at));
      const rows = [];
      for (let n = 1; n <= turns; n += 1) {
        const tools = t.turns?.find((x) => x.turn === n)?.actions ?? [];
        const counts = [...tools.reduce((m, a) => m.set(a, (m.get(a) ?? 0) + 1), new Map())].map(([a, k]) => (k > 1 ? `${a} x${k}` : a));
        rows.push(h('tr', { class: 'group', 'data-ref': t.turns ? `turn:${n}` : null }, h('th', { scope: 'rowgroup', colspan: 5 }, `Turn ${n}: `, counts.length ? h('span', { class: 'mono', text: counts.join(', ') }) : muted('no tools recorded'))));
        const here = c.placed.filter((p) => p.at === n);
        if (!here.length) rows.push(h('tr', { class: 'none' }, h('td', { colspan: 5 }, muted('no search or read placed on this turn'))));
        for (const p of here) rows.push(recordRow(p.key));
      }
      out.push(h('div', { class: 'scroll' }, h('table', { class: 'grid' }, head(), h('tbody', {}, rows))));
    } else if (c.placed.length) {
      let prev = 0;
      const gaps = c.placed.map((p) => { const g = p.at - prev; prev = p.at; return g; });
      const widest = Math.max(...gaps, 1);
      const rows = c.placed.map((p, i) => {
        const bar = h('span', { class: 'gap-bar' });
        bar.style.width = `${Math.max(2, (gaps[i] / widest) * 100)}%`;
        return recordRow(p.key, [h('td', { class: 'n' }, `${p.at} s`), h('td', { class: 'gap' }, bar, h('span', { class: 'sub', text: ` +${Math.round(gaps[i] * 10) / 10} s` }))]);
      });
      out.push(h('div', { class: 'scroll' }, h('table', { class: 'grid' }, head('At', 'Gap since the previous record'), h('tbody', {}, rows))));
    }
    for (const group of c.unplaced) {
      out.push(h('div', { class: 'unplaced' }, h('h4', { text: `${group.kind === 'step' ? 'Step lines' : `${KIND_LABEL[group.kind]}s`} without a time` }), h('p', { class: 'sub', text: `Not placed because ${group.why}.` }),
        group.kind === 'step' ? h('p', { class: 'chips' }, h('span', { class: 'sub', text: `${group.keys.length} lines, see the Steps section.` }))
          : h('div', { class: 'scroll' }, h('table', { class: 'grid' }, head(), h('tbody', {}, group.keys.map((k) => recordRow(k)))))));
    }
    return out.length ? out : empty('Nothing recorded.');
  }

  /* ── records */
  function records(t) {
    return h('div', {}, searchesCard(t), readsCard(t), notesCard(t));
  }
  const table = (head, rows, klass = '') => h('div', { class: 'scroll' }, h('table', { class: `grid ${klass}` }, h('thead', {}, h('tr', {}, head.map((x) => h('th', { scope: 'col', class: x.startsWith('#') ? 'n' : null, text: x.replace(/^#/, '') })))), h('tbody', {}, rows)));
  function searchesCard(t) {
    if (!t.searches) return card('Searches', empty('This source did not record searches.'));
    if (!t.searches.length) return card('Searches', h('p', { class: 'nr', text: 'No search was recorded.' }));
    const rows = t.searches.map((s) => {
      const { tone, word } = judge(t, `search:${s.id}`);
      return h('tr', { 'data-ref': `search:${s.id}`, 'data-row': `search:${s.id}` }, h('td', {}, refChip(`search:${s.id}`)), h('td', { class: 'n' }, s.check_id ?? muted()), h('td', { text: s.origin ?? NR, class: s.origin ? null : 'nr' }),
        h('td', { lang: 'ko', class: 'text', text: s.query ?? '' }), h('td', { lang: 'ko', text: s.source ?? '' }), h('td', { class: 'n' }, s.page ?? muted()), h('td', {}, chip(tone, word)), h('td', { class: 'n' }, s.hit_count ?? muted('n/a')), h('td', { lang: 'ko', class: 'text' }, s.observation ?? muted('none')));
    });
    return card(`Searches (${t.searches.length})`, table(['Search', '#Check', 'Origin', 'Query', 'Source', '#Page', 'Outcome', '#Hits', 'Observation'], rows));
  }
  function readsCard(t) {
    if (!t.reads) return card('Sources opened', empty('This source did not record the sources opened.'));
    const kinds = ['all', 'page', 'document', 'image'];
    const filter = h('div', { class: 'seg', role: 'group', 'aria-label': 'Kind of source' }, kinds.map((k) => h('button', { type: 'button', class: 'chip small', 'aria-pressed': String(S.readKind === k), onclick: () => { S.readKind = k; renderMain(); applySelection(); } }, `${k}${k === 'all' ? '' : ` (${t.reads.filter((r) => r.kind === k).length})`}`)));
    const shownReads = t.reads.filter((r) => S.readKind === 'all' || r.kind === S.readKind);
    const rows = shownReads.map((r) => {
      const { tone, word } = judge(t, `read:${r.id}`);
      return h('tr', { 'data-ref': `read:${r.id}`, 'data-row': `read:${r.id}` }, h('td', {}, refChip(`read:${r.id}`)), h('td', { class: 'n' }, r.check_id ?? muted('none')), h('td', { text: r.kind ?? NR }),
        h('td', {}, chip(tone, word)), h('td', {}, r.limitation ? words(r.limitation) : h('span', { class: 'nr', text: 'none' })),
        h('td', { lang: 'ko', class: 'text wrap' }, r.title ? h('div', { text: r.title }) : null, r.source_url ? link(r.source_url) : muted('no URL')), h('td', { class: 'text', text: r.detail ?? '' }));
    });
    return card(`Sources opened (${t.reads.length})`, filter,
      shownReads.length ? table(['Source', '#Check', 'Kind', 'Outcome', 'Limitation', 'Title and address', 'Reader detail'], rows) : h('p', { class: 'nr', text: t.reads.length ? 'No source of this kind.' : 'No source was opened.' }),
      h('p', { class: 'foot-note' }, 'Only a read that is not failed or empty, has no limitation and has an address can support a check.'));
  }
  function notesCard(t) {
    if (!t.notes) return card('Notes', empty('This source did not record the agent\u2019s notes.'));
    if (!t.notes.length) return card('Notes', h('p', { class: 'nr', text: 'No note was recorded.' }));
    const groups = [['finding', 'Findings'], ['lead', 'Leads'], ['failed', 'Failed attempts']];
    return h('div', {}, groups.map(([kind, title]) => {
      const mine = t.notes.filter((n) => n.kind === kind);
      const rows = mine.map((n) => {
        const { tone, word } = judge(t, `note:${n.id}`);
        const relation = n.kind === 'lead' ? (n.closed_by ? h('span', {}, 'closed by ', refChip(`note:${n.closed_by}`)) : chip('warning', 'open')) : n.lead_id ? h('span', {}, 'closes ', refChip(`note:${n.lead_id}`)) : h('span', { class: 'nr', text: 'none' });
        return h('tr', { 'data-ref': `note:${n.id}`, 'data-row': `note:${n.id}` }, h('td', {}, refChip(`note:${n.id}`)), h('td', { class: 'n' }, n.check_id ?? muted()), h('td', { lang: 'ko', class: 'text', text: n.content ?? '' }),
          h('td', {}, n.source_url ? link(n.source_url, n.title ?? undefined) : muted('no URL'), n.location ? h('div', { class: 'sub', text: n.location }) : null), h('td', {}, n.read_id ? refChip(`read:${n.read_id}`) : muted('none')), h('td', {}, relation), h('td', {}, n.coverage ? chip(STATE_TONE[n.coverage] ?? 'neutral', words(n.coverage)) : h('span', { class: 'nr', text: 'none' })), h('td', {}, chip(tone, word)));
      });
      return card(`${title} (${mine.length})`, mine.length ? table(['Note', '#Check', 'Content', 'Source', 'Read', 'Lead', 'Coverage', 'Outcome'], rows) : h('p', { class: 'nr', text: 'none recorded' }));
    }));
  }

  /* ── steps */
  function steps(t) {
    if (t.steps) {
      const modes = [['all', 'All'], ['problems', 'Errors and warnings']];
      const filter = h('div', { class: 'seg', role: 'group', 'aria-label': 'Which step lines' }, modes.map(([id, label]) => h('button', { type: 'button', class: 'chip small', 'aria-pressed': String(S.stepFilter === id), onclick: () => { S.stepFilter = id; renderMain(); applySelection(); } }, label)));
      const lines = t.steps.filter((s) => S.stepFilter === 'all' || s.kind === 'warning' || s.error);
      return card(`Step log (${t.steps.length} lines)`, h('p', { class: 'sub', text: 'The browser agent\u2019s log lines, in order. They carry no timestamps and no reasoning text. Research tools such as search and notes do not produce lines; they produce the records.' }), filter,
        lines.length ? h('ol', { class: 'steps' }, lines.map((s) => h('li', { class: `step ${s.error ? 'has-error' : ''}`, 'data-ref': `step:${s.seq}`, 'data-row': `step:${s.seq}` },
          refChip(`step:${s.seq}`, String(s.seq)), s.kind === 'warning' ? chip('warning', 'warning') : s.error ? chip('critical', 'error') : h('span', { class: 'kind', text: s.kind }), h('code', { text: s.text })))) : h('p', { class: 'nr', text: t.steps.length ? 'No error or warning lines.' : 'No step line was recorded.' }));
    }
    if (t.turns) {
      const rows = t.turns.map((m) => {
        const here = t.chronology.placed.filter((p) => p.at === m.turn && t.chronology.clock === 'turn').map((p) => p.key);
        return h('tr', { 'data-ref': `turn:${m.turn}`, 'data-row': `turn:${m.turn}` }, h('td', {}, refChip(`turn:${m.turn}`)), h('td', {}, m.actions.length ? m.actions.map((a) => h('code', { class: 'tool', text: a })) : muted('no tools')), h('td', {}, here.length ? refs(here) : h('span', { class: 'nr', text: 'none placed' })));
      });
      return card(`Model turns (${t.turns.length})`, h('p', { class: 'sub', text: 'The tools the model asked for in each response. Searches and reads are placed on the turn the evaluation captured them.' }), table(['Turn', 'Tools requested', 'Records placed'], rows));
    }
    return card('Steps', empty('This source did not record a step log or the model\u2019s turns.'));
  }

  /* ── answer */
  function answer(t) {
    const r = resultOf(t);
    const out = [];
    if (t.answer_replaced) {
      const bad = (t.evidence ?? []).filter((e) => e.issue);
      out.push(h('div', { class: 'notice callout tone-warning' }, chip('warning', 'Warning'), h('p', {}, 'The server replaced the agent\u2019s answer with the supported bases and a fixed "could not verify" sentence, because the assessment of ', refs(bad.map((e) => `evidence:${e.check_id}`)), ' was rejected. The agent\u2019s own draft is not stored.')));
    }
    const meta = ['decision', 'reason', 'dropped', 'scope_checked'].filter((k) => r[k] !== undefined);
    const text = t.answer;
    let body;
    if (text == null) body = empty(t.outcome.phase === 'running' || t.outcome.phase === 'queued' ? 'No answer yet.' : 'This source did not record the answer.');
    else if (text === '') body = h('p', { class: 'nr', text: 'The answer is empty.' });
    else {
      const view = h('div', { lang: 'ko' });
      const raw = h('pre', { class: 'raw-answer', hidden: true, text });
      const toggle = h('button', { type: 'button', class: 'small', 'aria-pressed': 'false', onclick: (e) => { const on = raw.hidden; raw.hidden = !on; view.hidden = on; e.currentTarget.setAttribute('aria-pressed', String(on)); } }, 'Show raw text');
      if (typeof AnswerView === 'undefined') view.append(h('p', { text }));
      else view.append(AnswerView.render(text, { labels: { newTab: 'opens in a new tab', table: 'Table' }, icon }));
      body = h('div', {}, h('div', { class: 'toolbar' }, toggle), view, raw);
    }
    out.push(card('Final answer', body));
    out.push(card('Completion',
      h('p', {}, t.outcome.completion ? chip(COMPLETION_TONE[t.outcome.completion], t.outcome.completion) : muted('completion not recorded'), t.outcome.success != null ? h('span', { class: 'sub', text: ` · success ${t.outcome.success}` }) : null, t.outcome.agent_status ? h('span', { class: 'sub', text: ` · agent status ${t.outcome.agent_status}` }) : null),
      meta.length ? h('dl', { class: 'facts compact' }, meta.flatMap((k) => [h('dt', { text: words(k) }), h('dd', { text: typeof r[k] === 'object' ? JSON.stringify(r[k]) : String(r[k]) })])) : null,
      t.outcome.message ? h('p', { class: 'error-text', text: t.outcome.message }) : null));
    return h('div', {}, out);
  }

  /* ── raw */
  function raw(t) {
    const json = JSON.stringify(t.raw, null, 2);
    return card('Source record, as loaded', h('p', { class: 'sub', text: t.key.startsWith('live:') ? 'The chat API turn and its research payload.' : 'The run as it is stored in the file.' }), h('details', { open: json.length < 6000 }, h('summary', { text: `${num(json.length)} characters of JSON` }), h('pre', { class: 'json', text: json })));
  }

  /* ── selection and drawer */
  function applySelection() {
    const t = traceOf();
    const sel = S.route.sel;
    const linked = new Set((sel && t?.links?.[sel]?.map((l) => l.to)) ?? []);
    document.querySelectorAll('[data-ref]').forEach((el) => {
      const ref = el.dataset.ref;
      el.classList.toggle('is-selected', ref === sel);
      el.classList.toggle('is-linked', linked.has(ref));
    });
    renderDrawer();
    if (sel) {
      document.querySelector(`[data-row="${CSS.escape(sel)}"]`)?.scrollIntoView({ block: 'nearest' });
    }
  }
  function renderDrawer() {
    const drawer = $('#drawer');
    const t = traceOf();
    const sel = S.route.sel;
    const record = t && sel ? recordOf(t, sel) : null;
    document.body.classList.toggle('with-drawer', Boolean(record));
    if (!record) {
      drawer.hidden = true;
      return drawer.replaceChildren();
    }
    const [kind] = split(sel);
    const { tone, word } = ['search', 'read', 'note'].includes(kind) ? judge(t, sel) : { tone: null };
    const links = t.links?.[sel] ?? [];
    const groups = new Map();
    for (const l of links) {
      if (!groups.has(l.rel)) groups.set(l.rel, []);
      groups.get(l.rel).push(l.to);
    }
    const section = SECTION_OF[kind];
    drawer.replaceChildren(
      h('div', { class: 'drawer-head' },
        h('button', { type: 'button', class: 'icon-button small', 'aria-label': 'Back', onclick: () => history.back() }, icon('prev')),
        h('h2', { text: refLabel(sel) }),
        tone ? chip(tone, word) : null,
        h('button', { type: 'button', class: 'icon-button small', 'aria-label': 'Close the detail panel', onclick: () => go({ sel: null }) }, icon('close'))),
      section && section !== S.route.sec ? h('p', {}, h('button', { type: 'button', class: 'small', onclick: () => { go({ sec: section }); } }, `Show in ${SECTIONS.find(([id]) => id === section)[1]}`)) : null,
      h('h3', { text: 'Fields' }), fieldList(record),
      h('h3', { text: 'Linked records' }),
      groups.size ? h('dl', { class: 'facts' }, [...groups].flatMap(([rel, to]) => [h('dt', { text: REL_LABEL[rel] ?? rel }), h('dd', {}, refs(to))])) : h('p', { class: 'nr', text: 'No other record points here or is pointed at.' }),
      h('h3', { text: 'Raw JSON' }), h('pre', { class: 'json', text: JSON.stringify(record, null, 2) }));
    drawer.hidden = false;
  }
  function fieldList(record) {
    const rows = [];
    for (const [key, value] of Object.entries(record)) {
      let shownValue;
      if (value == null) shownValue = muted();
      else if (typeof value === 'object') shownValue = h('code', { text: JSON.stringify(value) });
      else if (/url$/.test(key)) shownValue = link(String(value));
      else if (key === 'recorded_at' && typeof value === 'number') shownValue = h('span', { text: new Date(value * 1000).toLocaleString('en-CA', { hour12: false, dateStyle: 'medium', timeStyle: 'medium' }) });
      else shownValue = h('span', { lang: 'ko', text: String(value) });
      rows.push(h('dt', { text: words(key) }), h('dd', {}, shownValue));
    }
    return h('dl', { class: 'facts' }, rows);
  }

  /* ── tooltip */
  function attachTip(el, build) {
    const show = () => {
      const tip = $('#tooltip');
      tip.replaceChildren(...build().map(([strong, rest]) => h('div', {}, h('strong', { text: strong }), rest ? h('span', { class: 'sub', text: ` ${rest}` }) : null)));
      tip.hidden = false;
      const box = el.getBoundingClientRect();
      const width = tip.offsetWidth;
      tip.style.left = `${Math.max(8, Math.min(window.innerWidth - width - 8, box.left + box.width / 2 - width / 2))}px`;
      tip.style.top = `${box.bottom + 6 + tip.offsetHeight > window.innerHeight ? box.top - tip.offsetHeight - 6 : box.bottom + 6}px`;
    };
    const hide = () => { $('#tooltip').hidden = true; };
    el.addEventListener('pointerenter', show);
    el.addEventListener('focus', show);
    el.addEventListener('pointerleave', hide);
    el.addEventListener('blur', hide);
  }

  /* ── keyboard, theme, help */
  function setTheme(theme) {
    S.theme = theme;
    document.documentElement.dataset.theme = theme;
    const toggle = $('#theme-toggle');
    toggle.setAttribute('aria-pressed', String(theme === 'dark'));
    toggle.querySelector('span').textContent = theme === 'dark' ? 'Light' : 'Dark';
    try { localStorage.setItem('inspector-theme', theme); } catch { /* private mode */ }
  }
  function stepTrace(delta) {
    const b = S.bundle;
    if (!b || b.traces.length < 2) return;
    const at = S.route.run ?? (delta > 0 ? -1 : b.traces.length);
    go({ run: Math.min(b.traces.length - 1, Math.max(0, at + delta)) });
  }
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const typing = e.target.matches?.('input, textarea, select');
    if (e.key === 'Escape') {
      if (typing) return e.target.blur();
      if (S.route.sel) go({ sel: null });
      return;
    }
    if (typing || $('#help').open) return;
    if (e.key === '/') { e.preventDefault(); $('#filter').focus(); }
    else if (e.key === '?') $('#help').showModal();
    else if (e.key === 't') setTheme(S.theme === 'dark' ? 'light' : 'dark');
    else if (e.key === 'j') stepTrace(-1);
    else if (e.key === 'k') stepTrace(1);
    else if (/^[1-6]$/.test(e.key) && traceOf()) go({ sec: SECTIONS[Number(e.key) - 1][0] });
  });
  window.addEventListener('hashchange', () => apply());
  window.addEventListener('popstate', () => apply());

  function init() {
    let stored = null;
    try { stored = localStorage.getItem('inspector-theme'); } catch { /* ignore */ }
    setTheme(stored ?? (window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
    $('#theme-toggle').addEventListener('click', () => setTheme(S.theme === 'dark' ? 'light' : 'dark'));
    $('#help-open').addEventListener('click', () => $('#help').showModal());
    $('#help-close').addEventListener('click', () => $('#help').close());
    $('#filter').addEventListener('input', (e) => { S.filter = e.target.value; renderRail(); });
    $('#rail-refresh').addEventListener('click', () => loadRail(S.tab, true));
    for (const tab of ['live', 'files']) {
      $(`#tab-${tab}`).addEventListener('click', () => { S.tab = tab; renderRail(); loadRail(tab); });
    }
    document.querySelector('.tabs').addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      S.tab = S.tab === 'live' ? 'files' : 'live';
      renderRail();
      loadRail(S.tab);
      $(`#tab-${S.tab}`).focus();
    });
    loadRail(S.tab);
    apply();
  }
  init();
})();
