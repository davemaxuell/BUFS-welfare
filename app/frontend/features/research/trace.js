'use strict';
/**
 * The developer's trace of one run: what the server recorded about it, drawn under the turn it belongs to. A classic
 * script, loaded before features/chat/turns.js:
 *
 *   <link rel="stylesheet" href="/static/features/research/trace.css">     (index.html, after answer-view.css)
 *   <script src="/static/features/research/trace.js"></script>             (index.html, before features/chat/turns.js)
 *   TraceView.mount({ runId, running, startedAt, createdAt, result, labels, open, onToggle })   (features/chat/turns.js, paintTurn)
 *
 * The page never learns the wire shape of GET /api/runs/<id>/research: `parse` is the only place that names its fields,
 * and `draw` turns the parsed trace into DOM with textContent only, so nothing a page or the model said becomes markup.
 * Nothing is fetched until the disclosure is opened. A mounted trace ends its own polling when its node leaves the
 * page, so a turn that is rebuilt never has to tell it.
 *
 * @typedef {{at: number, kind: 'search' | 'read' | 'note', check: number | null, head: string, meta: string[],
 *   body: string, url: string | null, tone: '' | 'ok' | 'warn' | 'fail'}} TraceEvent One recorded action, worded for display.
 * @typedef {{id: number, text: string, state: string, verdict: string, issue: string, basis: string, finding: number | null,
 *   tone: '' | 'ok' | 'warn' | 'fail'}} TraceCheck
 * @typedef {{facts: [string, string][], checks: TraceCheck[], events: TraceEvent[], raw: object}} Trace
 * @typedef {{runId: string, running: () => boolean, startedAt: () => number, createdAt: () => number | null,
 *   result: () => object | null, labels: Record<string, string>, open: boolean, onToggle: (open: boolean) => void}} TraceSource
 */
const TraceView = (() => {
  const POLL_MS = 3000;
  const POLL_CAP_MS = 12000;
  /** @type {Map<string, {wire: any, shown: Set<string>}>} The last good payload of each run, and which parts of it were open. */
  const seen = new Map();

  function el(tag, props, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child != null));
    return node;
  }

  /** A destination only if it is an absolute http(s) address, as the page's own link policy has it. */
  function safeHttpUrl(raw) {
    try {
      const url = new URL(raw);
      return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
    } catch {
      return null;
    }
  }

  const show = (value) => value !== null && typeof value === 'object' ? JSON.stringify(value) : String(value);
  const list = (items) => (items?.length ? items.join(', ') : '-');
  const offset = (seconds) => `+${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;

  const SEARCH_TONE = { useful: 'ok', partial: 'warn', irrelevant: 'warn', empty: 'warn', blocked: 'fail', error: 'fail' };
  const READ_TONE = { read: 'ok', partial: 'warn', empty: 'warn', failed: 'fail' };
  const NOTE_TONE = { finding: 'ok', failed: 'fail' };
  const VERDICT_TONE = { supported: 'ok', open: 'warn', needs_input: 'warn', mismatch: 'fail', conflict: 'fail' };

  /**
   * Wire to domain. Pure. Merges searches, reads and notes into one list ordered by `recorded_at`, joins the goal's
   * checks, `progress` and `evidence` by check id, and tolerates any missing field, since older runs lack some.
   * @param {any} wire The /research payload.
   * @param {{raw: any, queueWait: number | null}} extra The terminal line as received, and how long the run queued, in seconds.
   * @returns {Trace}
   */
  function parse(wire, { raw, queueWait }) {
    const result = raw ?? {};
    /** @type {[string, string][]} */
    const facts = [];
    const add = (name, value) => {
      if (value !== undefined && value !== null && value !== '') facts.push([name, show(value)]);
    };
    add('run_id', wire.run_id);
    add('status', wire.status);
    add('result.status', result.status);
    add('completion', wire.completion);
    add('success', result.success);
    add('steps', `${wire.steps_used ?? '-'} / ${wire.max_steps ?? '-'}`);
    add('decision', result.decision);
    add('reason', result.reason);
    add('dropped', result.dropped);
    add('scope_checked', result.scope_checked);
    add('goal_failures', result.goal_failures);
    const usage = wire.usage ?? {};
    add('limit_reason', result.limit_reason ?? usage.limit_reason);
    add('limits', usage.limits);
    add('requests', usage.requests);
    add('in_flight', usage.in_flight);
    add('stages', usage.stages);
    add('usage_incomplete', result.usage_incomplete ?? usage.usage_incomplete);
    add('vision_tokens', result.vision_tokens);
    add('check_states', result.check_states);
    add('tokens', result.tokens ?? usage.tokens);
    add('cost_usd', result.cost_usd ?? usage.cost_usd);
    add('seconds', result.seconds ?? usage.seconds);
    const waited = result.queue_seconds ?? queueWait;
    if (Number.isFinite(waited)) add('queue_wait', `${waited.toFixed(1)} s`);
    add('without_findings', list(wire.without_findings));
    add('open_leads', list(wire.open_leads));

    const progress = new Map((wire.progress ?? []).map((row) => [row.id, row]));
    const evidence = new Map((wire.evidence ?? []).map((row) => [row.check_id, row]));
    const count = Math.max(wire.goal?.checks?.length ?? 0, progress.size, evidence.size);
    const checks = Array.from({ length: count }, (_, i) => {
      const id = i + 1;
      const row = progress.get(id) ?? {};
      const judged = evidence.get(id) ?? {};
      const verdict = judged.verdict ?? '';
      return {
        id,
        text: wire.goal?.checks?.[i] ?? '',
        state: row.state ?? '',
        verdict,
        issue: judged.issue ?? row.issue ?? '',
        basis: judged.basis ?? '',
        finding: row.finding ?? null,
        tone: VERDICT_TONE[verdict] ?? VERDICT_TONE[row.state] ?? '',
      };
    });

    const events = [
      ...(wire.searches ?? []).map((s) => ({
        at: s.recorded_at, kind: 'search', check: s.check_id ?? null, head: s.query ?? '',
        meta: [s.source, `p${s.page}`, s.outcome, s.hit_count != null && `${s.hit_count} hits`, s.origin].filter(Boolean),
        body: s.observation ?? '', url: null, tone: SEARCH_TONE[s.outcome] ?? '',
      })),
      ...(wire.reads ?? []).map((r) => ({
        at: r.recorded_at, kind: 'read', check: r.check_id ?? null, head: r.title || r.source_url || `#${r.id}`,
        meta: [r.kind, r.outcome, r.limitation, `#${r.id}`].filter(Boolean),
        body: r.detail ?? '', url: r.source_url ?? null, tone: READ_TONE[r.outcome] ?? '',
      })),
      ...(wire.notes ?? []).map((n) => ({
        at: n.recorded_at, kind: 'note', check: n.check_id ?? null, head: n.content ?? '',
        meta: [n.kind, n.coverage, n.location, n.read_id != null && `read #${n.read_id}`, n.lead_id != null && `lead #${n.lead_id}`].filter(Boolean),
        body: '', url: n.source_url ?? null, tone: NOTE_TONE[n.kind] ?? '',
      })),
    ].sort((a, b) => a.at - b.at);

    return { facts, checks, events, raw: { research: wire, result: raw } };
  }

  function section(title, ...content) {
    return el('section', { className: 'trace-section' }, el('h3', { textContent: title }), ...content);
  }

  /** Domain to DOM. Pure: the same trace draws the same nodes. A link exists only for an http(s) address. */
  function draw(trace, labels, startedAt) {
    const origin = trace.events[0]?.at ?? 0;
    const since = (at) => offset(Math.max(0, startedAt ? at - startedAt / 1000 : at - origin));
    const out = el('div', { className: 'trace-content' });

    out.append(section(labels.run, el('dl', { className: 'trace-facts' }, ...trace.facts.flatMap(([name, value]) => [el('dt', { textContent: name }), el('dd', { textContent: value })]))));

    if (trace.checks.length) {
      const head = el('tr', {}, ...['#', 'check', 'state', 'verdict', 'issue', 'basis'].map((name) => el('th', { scope: 'col', textContent: name })));
      const rows = trace.checks.map((check) => {
        const row = el('tr', {}, ...[check.id, check.text, check.state, check.verdict, check.issue, check.basis].map((value) => el('td', { textContent: String(value) })));
        if (check.tone) row.dataset.tone = check.tone;
        return row;
      });
      const table = el('table', { className: 'trace-checks' }, el('thead', {}, head), el('tbody', {}, ...rows));
      out.append(section(labels.checks, el('div', { className: 'trace-scroll', role: 'region', tabIndex: 0, ariaLabel: labels.checks }, table)));
    }

    const items = trace.events.map((event) => {
      const link = event.url && safeHttpUrl(event.url);
      const item = el('li', { className: 'trace-event' },
        el('p', { className: 'trace-line' },
          el('span', { className: 'trace-time', textContent: since(event.at) }),
          el('span', { className: 'trace-kind', textContent: labels[event.kind] }),
          event.check !== null && el('span', { className: 'trace-check', textContent: `#${event.check}` }),
        ),
        el('p', { className: 'trace-head', textContent: event.head }),
        event.meta.length && el('p', { className: 'trace-meta', textContent: event.meta.join(' · ') }),
        event.body && el('p', { className: 'trace-body-text', textContent: event.body }),
        link && el('a', { className: 'trace-link', href: link, target: '_blank', rel: 'noopener noreferrer', textContent: event.url }),
      );
      item.dataset.kind = event.kind;
      if (event.tone) item.dataset.tone = event.tone;
      return item;
    });
    out.append(section(labels.timeline, items.length ? el('ol', { className: 'trace-events' }, ...items) : el('p', { className: 'trace-empty', textContent: labels.empty })));

    const raw = el('details', { className: 'trace-raw' }, el('summary', { textContent: labels.raw }), el('pre', { textContent: JSON.stringify(trace.raw, null, 2) }));
    raw.dataset.key = 'raw';
    out.append(raw);
    return out;
  }

  /**
   * A `<details class="steps trace" data-dev>` that owns its own loading. While it is open it fetches the run's records,
   * and while the run goes it fetches again every 3 s, backing off to 12 s after a failure. The fetch that sees the run
   * end is followed by one more, so the final records are never missed. Closing it, or the node leaving the page, ends
   * the loop; opening it starts the loop again.
   * @param {TraceSource} source
   * @returns {HTMLDetailsElement}
   */
  function mount(source) {
    const { labels, runId } = source;
    const count = el('span', { className: 'count' });
    const message = el('span', { className: 'trace-message' });
    const retry = el('button', { type: 'button', className: 'trace-retry small', textContent: labels.retry, hidden: true });
    const notice = el('p', { className: 'trace-status', role: 'status', hidden: true }, message, retry);
    const body = el('div', { className: 'trace-panel' });
    const root = el('details', { className: 'steps trace' }, el('summary', {}, el('span', { className: 'steps-label', textContent: labels.title }), count), notice, body);
    root.dataset.dev = '';
    root.open = source.open;
    let timer = 0;
    let busy = false;
    let settled = false;
    let failures = 0;

    function say(text, canRetry) {
      notice.hidden = !text;
      message.textContent = text;
      retry.hidden = !canRetry;
    }

    function paint() {
      const kept = seen.get(runId);
      if (!kept) return;
      const createdAt = source.createdAt();
      const startedAt = source.startedAt();
      const queueWait = createdAt !== null && startedAt > createdAt ? (startedAt - createdAt) / 1000 : null;
      const trace = parse(kept.wire, { raw: source.result(), queueWait });
      body.replaceChildren(draw(trace, labels, startedAt));
      for (const details of body.querySelectorAll('details[data-key]')) details.open = kept.shown.has(details.dataset.key);
      count.textContent = String(trace.events.length);
    }

    async function refresh() {
      clearTimeout(timer);
      if (busy || !root.isConnected || !root.open) return;
      if (document.hidden) {
        timer = setTimeout(refresh, POLL_MS);
        return;
      }
      busy = true;
      const wasRunning = source.running();
      let ok = false;
      try {
        const response = await fetch(`/api/runs/${runId}/research`, { cache: 'no-store' });
        if (response.status === 401 || response.status === 404) {
          settled = true;
          say(labels.unavailable, false);
          return;
        }
        if (!response.ok) throw new Error();
        seen.set(runId, { wire: await response.json(), shown: seen.get(runId)?.shown ?? new Set() });
        ok = true;
        failures = 0;
        say('', false);
        paint();
      } catch {
        failures++;
        say(labels.failed, true);
      } finally {
        busy = false;
      }
      if (wasRunning) timer = setTimeout(refresh, Math.min(POLL_MS * 2 ** failures, POLL_CAP_MS));
      else if (ok) settled = true;
    }

    root.addEventListener('toggle', () => {
      source.onToggle(root.open);
      clearTimeout(timer);
      if (root.open && !settled) refresh();
    });
    body.addEventListener('toggle', (event) => {
      const kept = seen.get(runId);
      const details = event.target;
      if (kept && details.dataset?.key) kept.shown[details.open ? 'add' : 'delete'](details.dataset.key);
    }, true);
    retry.addEventListener('click', () => {
      failures = 0;
      refresh();
    });

    if (source.open) {
      if (seen.has(runId)) paint();
      else say(labels.loading, false);
      queueMicrotask(refresh);
    }
    return root;
  }

  return Object.freeze({ mount, parse, draw, safeHttpUrl });
})();

if (typeof module === 'object' && module.exports) module.exports = TraceView;
