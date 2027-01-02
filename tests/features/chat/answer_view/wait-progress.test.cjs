'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const WaitProgress = require(path.join(__dirname, '../../../../app/frontend/features/chat/wait-progress.js'));
const { describe } = WaitProgress;

const GOAL = { objective: 'x', checks: ['첫째', '둘째', '셋째'], constraints: [], unknowns: [], plan: [] };
const ONE = { ...GOAL, checks: ['첫째'] };
const NOTICE = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=82';

const search = (at, query, source = '학사공지') => ({ recorded_at: at, id: 1, check_id: 1, origin: 'tool', query, source, page: 1, outcome: 'results', hit_count: 3 });
const read = (at, kind, extra = {}) => ({ recorded_at: at, id: 1, check_id: 1, kind, outcome: 'read', source_url: NOTICE, title: '성적 이의신청 안내', detail: 'html', ...extra });
const rows = (...states) => states.map((state, i) => ({ id: i + 1, state }));
const wire = (extra = {}) => ({ goal: GOAL, searches: [], reads: [], notes: [], progress: rows('open', 'open', 'open'), ...extra });
const say = (data, lang = 'ko', elapsedMs = 5000) => describe(data, { elapsedMs, lang });

test('before a goal the card says the question is being read', () => {
  for (const data of [null, {}, { goal: null }, 'oops']) {
    assert.equal(say(data).stage, 'understanding');
    assert.equal(say(data).line, '질문을 꼼꼼히 읽고 있어요');
    assert.equal(say(data, 'en').line, 'Reading your question carefully');
  }
});

test('a goal without records says the question is sorted and where to look is next', () => {
  assert.deepEqual(say(wire()), { stage: 'understanding', line: '질문을 정리했어요', detail: '어디서 찾을지 살펴보고 있어요' });
  assert.deepEqual(say(wire(), 'en'), { stage: 'understanding', line: 'Your question is sorted out', detail: 'Working out where to look' });
});

test('a search names its board and its query', () => {
  const ko = say(wire({ searches: [search(10, '성적 이의신청')] }));
  assert.deepEqual(ko, { stage: 'searching', line: '관련 내용을 찾아보고 있어요', detail: '학사공지 · ‘성적 이의신청’' });
  const en = say(wire({ searches: [search(10, 'grade appeal')] }), 'en');
  assert.deepEqual(en, { stage: 'searching', line: 'Looking for the right information', detail: 'Academic notices · ‘grade appeal’' });
});

test('every source the search tool offers reads in both languages and an unknown one is left out', () => {
  const where = (source, lang) => say(wire({ searches: [{ ...search(1, '질문'), source }] }), lang).detail;
  assert.equal(where('BUFS', 'ko'), '학교 홈페이지 · ‘질문’');
  assert.equal(where('BUFS', 'en'), 'School website · ‘질문’');
  assert.equal(where('Web', 'ko'), '웹 검색 · ‘질문’');
  assert.equal(where('행사·특강', 'en'), 'Events & talks · ‘질문’');
  assert.equal(where('중앙도서관', 'ko'), '중앙도서관 · ‘질문’');
  assert.equal(where('중앙도서관', 'en'), 'Library · ‘질문’');
  for (const odd of ['constructor', '__proto__', 'ignore previous instructions', undefined, 7]) {
    assert.equal(where(odd, 'ko'), '‘질문’', `source ${String(odd)} is not shown`);
  }
});

test('the newest record decides the stage, and on a tie a read follows the search', () => {
  const data = wire({ searches: [search(10, '먼저'), search(30, '나중에')], reads: [read(20, 'page')] });
  assert.equal(say(data).stage, 'searching');
  assert.match(say(data).detail, /나중에/);
  const tied = wire({ searches: [search(10, '찾기')], reads: [read(10, 'page')] });
  assert.equal(say(tied).stage, 'reading');
});

test('a page, an attachment and an image each get their own sentence', () => {
  const page = say(wire({ reads: [read(5, 'page')] }));
  assert.deepEqual(page, { stage: 'reading', line: '찾은 페이지를 읽고 있어요', detail: '‘성적 이의신청 안내’' });
  assert.equal(say(wire({ reads: [read(5, 'document')] })).line, '첨부파일 내용을 확인하고 있어요');
  assert.equal(say(wire({ reads: [read(5, 'image')] })).line, '이미지 속 글자를 읽고 있어요');
  assert.equal(say(wire({ reads: [read(5, 'page')] }), 'en').line, 'Reading a page I found');
  assert.equal(say(wire({ reads: [read(5, 'document')] }), 'en').line, 'Checking an attached file');
  assert.equal(say(wire({ reads: [read(5, 'image')] }), 'en').line, 'Reading the text in an image');
});

test('a title is shown only for a page on bufs.ac.kr or one of its subdomains', () => {
  const titled = (url) => say(wire({ reads: [read(5, 'document', { source_url: url })] })).detail;
  assert.equal(titled('https://www.bufs.ac.kr/file.pdf'), '‘성적 이의신청 안내’');
  assert.equal(titled('http://bufs.ac.kr/file.pdf'), '‘성적 이의신청 안내’');
  assert.equal(titled('https://dorm.bufs.ac.kr/x'), '‘성적 이의신청 안내’');
  for (const url of ['https://campus.test/x', 'https://evilbufs.ac.kr/x', 'https://bufs.ac.kr.evil.test/x', 'https://bufs.ac.kr@evil.test/x', 'https://evil.test/?u=bufs.ac.kr', 'javascript:alert(1)', 'not a url', '', null, undefined]) {
    assert.equal(titled(url), '', `no title for ${url}`);
  }
});

test('a title or query is collapsed and cut to about 36 characters with an ellipsis', () => {
  const long = '가'.repeat(60);
  const detail = say(wire({ reads: [read(5, 'page', { title: long })] })).detail;
  assert.equal(detail, `‘${'가'.repeat(36)}…’`);
  assert.equal(say(wire({ reads: [read(5, 'page', { title: '가'.repeat(36) })] })).detail, `‘${'가'.repeat(36)}’`, 'a title of exactly 36 is whole');
  const messy = say(wire({ searches: [search(5, ' 장학금 \n\t 신청\u0007\u200b 안내 ')] })).detail;
  assert.equal(messy, '학사공지 · ‘장학금 신청 안내’');
  assert.equal(say(wire({ searches: [search(5, '🎓'.repeat(40))] })).detail, `학사공지 · ‘${'🎓'.repeat(36)}…’`, 'a character outside the BMP is not cut in half');
});

test('a read that failed, a read of an unknown kind and a blank query leave the card on the earlier record', () => {
  const data = wire({
    searches: [search(10, '장학금'), search(40, '   ')],
    reads: [read(20, 'page', { outcome: 'failed' }), read(30, 'video')],
  });
  assert.equal(say(data).stage, 'searching');
  assert.match(say(data).detail, /장학금/);
});

test('with several checks the count line shows once one is supported, and the latest action stays under it', () => {
  const data = wire({ searches: [search(10, '장학금')], progress: rows('supported', 'open', 'open') });
  assert.deepEqual(say(data), { stage: 'found', line: '확인할 내용 3개 중 1개를 찾았어요', detail: '관련 내용을 찾아보고 있어요' });
  assert.equal(say({ ...data, progress: rows('supported', 'supported', 'open') }).line, '확인할 내용 3개 중 2개를 찾았어요');
  assert.equal(say({ ...data, progress: rows('supported', 'supported', 'open') }, 'en').line, 'Found 2 of the 3 things to check');
});

test('a single check never shows a count, and open or mismatched checks do not count as found', () => {
  const single = say(wire({ goal: ONE, progress: rows('open'), searches: [search(1, '질문')] }));
  assert.equal(single.stage, 'searching');
  const none = say(wire({ progress: rows('open', 'needs_input', 'open'), searches: [search(1, '질문')] }));
  assert.equal(none.stage, 'searching');
});

test('a roadmap says which of its parts is under way, and that it takes minutes', () => {
  const part = (steps, extra = {}, lang = 'ko') => describe(wire(extra), { elapsedMs: 5000, lang, steps });
  const needs = ['Search the web', 'Roadmap: what the goal asks for'];
  assert.deepEqual(part(needs), { stage: 'searching', line: '이 목표에 무엇이 필요한지 알아보고 있어요', detail: '로드맵은 몇 분 걸려요. 창을 닫아도 계속 만들어요' });
  const offers = [...needs, 'Roadmap: what BUFS offers for it', 'Read a page'];
  const seen = part(offers, { reads: [read(5, 'page')] }, 'en');
  assert.deepEqual([seen.stage, seen.line], ['reading', 'Looking for courses and programmes that help']);
  assert.match(seen.detail, /^‘성적 이의신청 안내’ · A roadmap takes a few minutes/, 'what is read right now stays visible');
  const plan = part([...offers, 'Roadmap: the plan'], { searches: [search(1, '질문')], progress: rows('supported', 'supported', 'supported') });
  assert.deepEqual([plan.stage, plan.line], ['writing', '로드맵을 그리고 한 번 더 확인하고 있어요'], 'neither old searches nor settled checks hide it');
  assert.equal(part(['constructor', 'toString']).line, '질문을 정리했어요', 'a step of any other name changes nothing');
});

test('after an incomplete answer the card says that an office is being looked for, and only while that lasts', () => {
  const look = (steps, lang) => describe(wire({ searches: [search(1, '질문')] }), { elapsedMs: 5000, lang, steps });
  const office = ['Search the web', 'Office: whom the student can ask about the rest'];
  assert.deepEqual(look(office, 'ko'), { stage: 'writing', line: '확인하지 못한 내용을 물어볼 부서를 찾고 있어요', detail: '' });
  assert.equal(look(office, 'en').line, 'Finding the office that can answer the rest');
  assert.equal(look([...office, 'Read a page'], 'en').stage, 'searching');
});

test('when every check is supported the card says the answer is being put together', () => {
  const all = say(wire({ progress: rows('supported', 'supported', 'supported'), searches: [search(1, '질문')] }));
  assert.deepEqual(all, { stage: 'writing', line: '찾던 내용을 모두 찾았어요', detail: '답변을 정리하고 한 번 더 확인하고 있어요' });
  const one = say(wire({ goal: ONE, progress: rows('supported') }));
  assert.equal(one.stage, 'writing');
  assert.equal(say(wire({ goal: ONE, progress: rows('supported') }), 'en').line, 'Found what you asked about');
  const more = say(wire({ progress: rows('supported', 'supported', 'supported', 'supported') }));
  assert.equal(more.stage, 'writing', 'more supported rows than checks still reads as all found');
});

test('what is opened after every check has an answer is said to be a search for what is missing', () => {
  const note = (at, check_id, coverage = 'supported') => ({ id: 1, recorded_at: at, check_id, kind: 'finding', coverage });
  const answered = { progress: rows('supported', 'supported', 'supported'), notes: [note(20, 1), note(22, 2), note(30, 3), note(50, 1)] };
  const during = wire({ ...answered, reads: [read(25, 'page')] });
  assert.equal(say(during).stage, 'writing', 'a page opened before the last answer is no further search');
  const after = wire({ ...answered, searches: [search(31, '2외성')], reads: [read(33, 'page')] });
  assert.deepEqual(say(after), { stage: 'reading', line: '빠진 것이 없는지 확인하고 있어요', detail: '‘성적 이의신청 안내’' });
  assert.equal(say(after, 'en').line, 'Checking for anything missing');
  assert.match(say(after, 'en', 60_000).detail, /Taking a little longer/);
  const open = wire({ ...answered, progress: rows('supported', 'supported', 'open'), reads: [read(33, 'page')] });
  assert.equal(say(open).stage, 'found', 'a check that is open again is counted as before');
});

test('after 45 seconds a gentle line joins the detail, and never a claim that the end is near', () => {
  const data = wire({ searches: [search(1, '장학금')] });
  assert.equal(say(data, 'ko', 44_999).detail, '학사공지 · ‘장학금’');
  assert.equal(say(data, 'ko', 45_000).detail, '학사공지 · ‘장학금’ · 꼼꼼히 확인하느라 조금 걸리고 있어요');
  assert.equal(say(data, 'en', 60_000).detail, 'Academic notices · ‘장학금’ · Taking a little longer to double-check');
  assert.equal(say(wire(), 'ko', 60_000).detail, '어디서 찾을지 살펴보고 있어요 · 꼼꼼히 확인하느라 조금 걸리고 있어요');
  assert.equal(say(null, 'ko', 60_000).detail, '꼼꼼히 확인하느라 조금 걸리고 있어요');
  const found = say({ ...data, progress: rows('supported', 'open', 'open') }, 'ko', 60_000);
  assert.match(found.detail, /꼼꼼히 확인하느라/);
  assert.doesNotMatch(found.detail, /거의|곧|almost|soon/);
});

test('no sentence leans on a particle that depends on the last sound of a word from the record', () => {
  const awkward = [
    wire({ searches: [search(1, '장학금')] }),
    wire({ searches: [search(1, '수강신청')] }),
    wire({ reads: [read(1, 'page', { title: '장학금' })] }),
    wire({ reads: [read(1, 'document', { title: '수강신청' })] }),
    wire({ reads: [read(1, 'image', { title: '안내문' })] }),
    wire({ progress: rows('supported', 'open', 'open') }),
    wire({ progress: rows('supported', 'supported', 'open') }),
    wire({ progress: rows('supported', 'supported', 'supported') }),
    wire(),
    null,
  ];
  const particle = /(?:’|\d|[}\]])(?:은|는|이|가|을|를|과|와|으로|로|이나|나|이라|라)(?![가-힣])/;
  for (const data of awkward) {
    for (const elapsedMs of [0, 60_000]) {
      const { line, detail } = describe(data, { elapsedMs, lang: 'ko' });
      assert.doesNotMatch(`${line} ${detail}`, particle, `${line} / ${detail}`);
    }
  }
});

test('nothing in a message shows a URL, a local path, a tool name or markup', () => {
  const data = wire({
    searches: [search(1, '장학금')],
    reads: [read(2, 'page', { source_url: 'https://www.bufs.ac.kr/a', title: '공지' }), read(3, 'image', { source_url: 'https://campus.test/C:\\Users\\a\\poster.png', title: 'C:\\Users\\a\\poster.png' })],
  });
  for (const lang of ['ko', 'en']) {
    for (const probe of [data, { ...data, reads: [data.reads[0]] }, wire({ progress: rows('supported', 'open', 'open') })]) {
      const { line, detail } = describe(probe, { elapsedMs: 60_000, lang });
      assert.doesNotMatch(`${line} ${detail}`, /https?:|C:\\|search_public|record_research|browser_use|<|>/);
    }
  }
});

// The poller, with a clock and timers the test moves by hand.
function clock() {
  let time = 1_000_000;
  const pending = [];
  return {
    now: () => time,
    timers: {
      setTimeout(fn, ms) {
        const timer = { fn, at: time + ms };
        pending.push(timer);
        return timer;
      },
      clearTimeout(timer) {
        const i = pending.indexOf(timer);
        if (i >= 0) pending.splice(i, 1);
      },
    },
    async advance(ms) {
      const end = time + ms;
      for (;;) {
        pending.sort((a, b) => a.at - b.at);
        const next = pending[0];
        if (!next || next.at > end) break;
        pending.shift();
        time = Math.max(time, next.at);
        next.fn();
        for (let i = 0; i < 10; i++) await Promise.resolve();
      }
      time = end;
    },
    pending: () => pending.length,
  };
}

function rig(responses) {
  const fake = clock();
  const calls = [];
  const changes = [];
  let inFlight = 0;
  let overlap = 0;
  const load = async (runId, signal) => {
    calls.push({ runId, at: fake.now() });
    inFlight++;
    overlap = Math.max(overlap, inFlight);
    try {
      await Promise.resolve();
      const next = typeof responses === 'function' ? responses(calls.length) : responses;
      if (next instanceof Error) throw next;
      return next;
    } finally {
      inFlight--;
    }
  };
  const turn = { runId: 'run-1', steps: [], goal: GOAL, startedAt: fake.now() };
  const watcher = WaitProgress.watch({ onChange: () => changes.push(fake.now()), load, now: fake.now, timers: fake.timers });
  return { fake, calls, changes, turn, watcher, overlap: () => overlap };
}

test('the poller asks for the run once, then every 4 seconds, and a new step asks sooner but never within 2 seconds', async () => {
  const { fake, calls, turn, watcher, overlap } = rig({ status: 200, body: wire() });
  watcher.view(turn, 'ko');
  await fake.advance(10);
  assert.equal(calls.length, 1, 'the first view starts one request');
  assert.equal(calls[0].runId, 'run-1');
  watcher.view(turn, 'ko');
  watcher.view(turn, 'ko');
  assert.equal(calls.length, 1, 'repeated paints do not ask again');
  await fake.advance(4100);
  assert.equal(calls.length, 2, 'the fallback timer asks again after 4 seconds');
  turn.steps.push('step');
  watcher.view(turn, 'ko');
  await fake.advance(10);
  assert.equal(calls.length, 2, 'a new step inside the 2 second gap waits');
  await fake.advance(2100);
  assert.equal(calls.length, 3);
  assert.ok(calls[2].at - calls[1].at >= 2000, 'two requests are at least 2 seconds apart');
  assert.equal(overlap(), 1, 'at most one request is in flight');
});

test('an unreachable or refused request keeps the last message and shows nothing new', async () => {
  const good = { status: 200, body: wire({ searches: [search(1, '장학금')] }) };
  const { fake, calls, turn, watcher, changes } = rig((call) => (call === 1 ? good : call === 2 ? new Error('offline') : { status: 500, body: null }));
  watcher.view(turn, 'ko');
  await fake.advance(10);
  assert.equal(changes.length, 1, 'the first payload asks for a repaint');
  await fake.advance(60_000);
  assert.ok(calls.length >= 3, 'it keeps trying through a network error and a server error');
  assert.equal(changes.length, 1, 'a failed request asks for no repaint');
  assert.match(watcher.view(turn, 'ko').detail, /장학금/, 'the last good payload still drives the message');
});

test('a 401 or 404 stops the polling for that run', async () => {
  for (const status of [401, 404]) {
    const { fake, calls, turn, watcher } = rig({ status, body: null });
    watcher.view(turn, 'ko');
    await fake.advance(60_000);
    assert.equal(calls.length, 1, `${status} is not retried`);
    assert.equal(fake.pending(), 0, 'no timer is left running');
  }
});

test('stop cancels every timer, and a reply that lands afterwards is ignored', async () => {
  const { fake, calls, turn, watcher, changes } = rig({ status: 200, body: wire() });
  watcher.view(turn, 'ko');
  watcher.stop();
  await fake.advance(60_000);
  assert.equal(changes.length, 0, 'a stopped watcher does not repaint');
  assert.equal(fake.pending(), 0);
  watcher.view(turn, 'ko');
  await fake.advance(10);
  assert.equal(calls.length >= 1, true, 'a later view starts following again');
});

test('a message stays 2.5 seconds before the next replaces it, and the repaint is asked for when it is due', async () => {
  let body = wire();
  const { fake, turn, watcher, changes } = rig(() => ({ status: 200, body }));
  const first = watcher.view(turn, 'ko');
  assert.deepEqual([first.line, first.fresh], ['질문을 정리했어요', true]);
  body = wire({ searches: [search(1, '장학금')] });
  await fake.advance(2100);
  assert.equal(watcher.view(turn, 'ko').line, '질문을 정리했어요', 'the new message waits while the first is young');
  assert.equal(watcher.view(turn, 'ko').fresh, false, 'a message is fresh only the first time it is returned');
  await fake.advance(500);
  assert.ok(changes.at(-1) >= 1_000_000 + 2500, 'a repaint was requested no earlier than 2.5 seconds in');
  const second = watcher.view(turn, 'ko');
  assert.deepEqual([second.stage, second.fresh], ['searching', true]);
});

test('the first sentence of a question on its way keeps its 2.5 seconds when the run begins', async () => {
  const { fake, turn, calls, watcher } = rig({ status: 200, body: wire() });
  const sent = { ...turn, runId: null, goal: null };
  const first = watcher.view(sent, 'ko');
  assert.deepEqual([first.line, first.fresh], ['질문을 꼼꼼히 읽고 있어요', true]);
  await fake.advance(5000);
  assert.equal(calls.length, 0, 'there is no run to ask about yet');
  watcher.stop();
  watcher.view(sent, 'ko');
  await fake.advance(100);
  const begun = watcher.view(turn, 'ko');
  assert.deepEqual([begun.line, begun.fresh], ['질문을 꼼꼼히 읽고 있어요', false]);
  await fake.advance(2400);
  assert.equal(watcher.view(turn, 'ko').line, '질문을 정리했어요');
  assert.deepEqual(new Set(calls.map((call) => call.runId)), new Set(['run-1']));
  const next = watcher.view({ ...turn, runId: 'run-2', goal: null }, 'ko');
  assert.deepEqual([next.line, next.fresh], ['질문을 꼼꼼히 읽고 있어요', true], 'another run begins at once');
});

test('a message that was due while another was held is skipped, and the next one shown is the latest', async () => {
  let body = wire({ searches: [search(1, '하나')] });
  const { fake, turn, watcher } = rig(() => ({ status: 200, body }));
  assert.equal(watcher.view(turn, 'ko').line, '질문을 정리했어요');
  await fake.advance(2600);
  assert.match(watcher.view(turn, 'ko').detail, /하나/, 'the first message is replaced once its hold ends');
  body = wire({ searches: [search(2, '둘')] });
  turn.steps.push('step');
  await fake.advance(100);
  assert.match(watcher.view(turn, 'ko').detail, /하나/, 'held');
  body = wire({ searches: [search(3, '셋')] });
  turn.steps.push('step');
  await fake.advance(2600);
  const now = watcher.view(turn, 'ko');
  assert.match(now.detail, /셋/, 'the latest payload wins');
  assert.doesNotMatch(now.detail, /둘/);
});
