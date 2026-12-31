'use strict';

/** Topic watches are private. Join matches to the current public lineup so a closed notice drops out immediately. */
const NoticeWatches = (() => {
  const form = $('#watch-form');
  const topic = $('#watch-topic');
  const days = $('#watch-days');
  const feedback = $('#watch-feedback');
  let watches = [];
  let notices = new Map();
  let previous = '';
  let ticket = 0;
  let timer;
  let saving = false;
  let error = '';
  let attempts = 0;

  function paint() {
    const ko = state.lang === 'ko';
    const view = JSON.stringify([state.lang, watches, error]);
    if (previous === view) return;
    previous = view;
    setText($('#watch-title'), ko ? '관심 공지 알림' : 'Topic watches');
    setText($('#watch-label'), ko ? '어떤 공지를 찾고 있나요?' : 'Which notices are you looking for?');
    topic.placeholder = ko ? '예: 여름 해외 인턴십' : 'Summer internships abroad';
    setText($('#watch-info'), ko ?
      '개인정보는 쓰지 마세요. Gemini가 자리를 비운 동안에도 주제와 공개 공지의 제목·대상을 비교합니다. 일일 한도에 포함되며 여기에서만 알려 드려요.' :
      'Leave out personal details. Gemini compares your topic with public notice titles and audiences, even while you’re away. Checks count toward your daily limit. Alerts appear here only.');
    days.setAttribute('aria-label', ko ? '알림 기간' : 'Watch duration');
    for (const option of days.options) setText(option, option.value + (ko ? '일' : ' days'));
    setText($('#watch-start'), ko ? '알림 시작' : 'Start watch');
    const list = $('#watch-list');
    list.replaceChildren();
    let total = 0;
    const messages = ko ? {
      pending: '공지 확인 중…', limit: '오늘 한도를 다 썼어요. 내일 다시 확인합니다.', delayed: '잠시 후 다시 확인합니다.',
      ready: '현재 일치하는 공지가 없어요.', conflict: '이미 확인 중인 주제이거나 5개 한도에 도달했어요.', failed: '불러오거나 저장하지 못했어요. 다시 시도하세요.',
    } : {
      pending: 'Checking notices…', limit: 'Daily limit reached. Checks resume tomorrow.', delayed: 'Check delayed. We’ll retry soon.',
      ready: 'No matching open notices yet.', conflict: 'Already watching this topic or at the five-watch limit.', failed: 'Could not load or save watches. Try again.',
    };
    setText(feedback, messages[error] ?? '');
    for (const watch of watches) {
      const stop = h('button', { type: 'button', className: 'watch-stop' }, ko ? '알림 중지' : 'Stop watch');
      stop.addEventListener('click', () => request('DELETE', watch.id));
      const row = h('article', { className: 'watch-row' }, h('strong', {}, watch.topic),
        h('p', {}, (ko ? watch.until + '까지' : 'Through ' + watch.until) + ' · KST'));
      const versions = [];
      const shown = watch.matches.filter((match) => notices.has(match.key));
      if (watch.status !== 'ready' || !shown.length) row.append(h('p', {}, messages[watch.status]));
      for (const match of shown) {
        const item = notices.get(match.key);
        const link = h('a', { href: item.url, rel: 'noopener noreferrer', target: '_blank' }, item.title[state.lang], icon('external'));
        if (match.unread) {
          versions.push(match.version);
          link.prepend(h('span', { className: 'watch-new' }, ko ? '새 공지' : 'New'));
        }
        const keep = h('button', { type: 'button', className: 'watch-save' }, icon('bookmark'));
        keep.dataset.saveKey = item.key;
        paintBookmark(keep, state.saved.some((entry) => entry.key === item.key), words());
        keep.addEventListener('click', () => toggleSaved(keep, item));
        row.append(h('div', { className: 'watch-hit' }, link, keep));
      }
      const actions = h('div', {}, stop);
      if (versions.length) {
        total += versions.length;
        const read = h('button', { type: 'button', className: 'watch-read' }, ko ? '읽음 표시' : 'Mark as read');
        read.addEventListener('click', () => request('PATCH', watch.id, { versions }));
        actions.prepend(read);
      }
      row.append(actions);
      list.append(row);
    }
    const count = $('#watch-count');
    count.hidden = !total;
    setText(count, (ko ? '새 소식 ' : 'New ') + total);
  }

  async function request(method = 'GET', id = '', body) {
    if (signedOut() || saving) return;
    const current = ++ticket;
    clearTimeout(timer);
    if (method !== 'GET') {
      saving = true;
      form.inert = true;
      $('#watch-list').inert = true;
    }
    try {
      const response = await fetch('/api/notices/watches' + (id ? '/' + encodeURIComponent(id) : ''), {
        cache: 'no-store', method, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json();
      if (current !== ticket) return;
      watches = data;
      error = '';
      if (method === 'POST') {
        topic.value = '';
        attempts = 0;
      }
    } catch (reason) {
      if (ticket === current) error = reason.message === '409' ? 'conflict' : 'failed';
    } finally {
      if (ticket === current) {
        form.inert = false;
        $('#watch-list').inert = false;
        saving = false;
        paint();
        if (watches.some((watch) => watch.status === 'pending') && attempts++ < 8) {
          timer = setTimeout(() => request(), Math.min(15000, 1500 * attempts));
        }
      }
    }
  }

  function start() {
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      if (!topic.value.trim()) return topic.focus();
      request('POST', '', { topic: topic.value.trim(), days: Number(days.value) });
    });
  }

  function lineup(items) {
    notices = new Map(items.map((item) => [item.key, item]));
    previous = '';
    request();
  }

  return { start, paint, lineup, load: () => request() };
})();
