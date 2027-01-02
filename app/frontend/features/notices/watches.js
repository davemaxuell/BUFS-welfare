'use strict';

/** Topic watches are private. Join matches to the current public lineup so a closed notice drops out immediately. */
const NoticeWatches = (() => {
  const form = $('#watch-form');
  const topic = $('#watch-topic');
  const days = $('#watch-days');
  const feedback = $('#watch-feedback');
  let watches = [];
  let notices = null; // the lineup by key, once it is here
  let previous = '';
  let ticket = 0;
  let timer;
  let saving = false;
  let error = '';
  let attempts = 0;

  function paint() {
    const ko = state.lang === 'ko';
    const found = watches.map(({ matches }) => matches.filter(({ key }) => notices?.has(key)));
    const view = JSON.stringify([state.lang, watches, error, !notices, found.flat().map(({ key }) => [notices.get(key).url, notices.get(key).title])]);
    if (previous === view) return;
    previous = view;
    setText($('#watch-title'), ko ? '관심 공지 알림' : 'Topic watches');
    setText($('#watch-label'), ko ? '어떤 공지를 찾고 있나요?' : 'Which notices are you looking for?');
    topic.placeholder = ko ? '예: 여름 해외 인턴십' : 'Summer internships abroad';
    setText($('#watch-info'), ko ?
      '개인정보는 쓰지 마세요. 자리를 비운 동안에도 Gemini가 이 주제를 공개 공지의 제목·대상과 비교해요. 하루 한도의 절반까지만 쓰고, 여기에서만 알려 드려요.' :
      'Leave out personal details. Gemini compares your topic with public notice titles and audiences, even while you’re away. Checks use up to half of your daily limit. Alerts appear here only.');
    days.setAttribute('aria-label', ko ? '알림 기간' : 'Watch duration');
    for (const option of days.options) setText(option, option.value + (ko ? '일' : ' days'));
    setText($('#watch-start'), ko ? '알림 시작' : 'Start watch');
    const list = $('#watch-list');
    const used = list.contains(document.activeElement) ? document.activeElement : null;
    const place = used && [used.closest('.watch-row').dataset.watch, used.dataset.control];
    list.replaceChildren();
    let total = 0;
    const messages = ko ? {
      pending: '공지 확인 중…', limit: '오늘은 더 확인하지 않아요. 내일 다시 확인할게요.', delayed: '잠시 후 다시 확인할게요.',
      ready: '현재 일치하는 공지가 없어요.', unlisted: '일치하는 공지가 있어요. 공지 목록을 불러오는 중이에요.', conflict: '이미 확인 중인 주제이거나 5개 한도에 도달했어요.',
      unloaded: '관심 공지 알림을 불러오지 못했어요.', failed: '저장하지 못했어요. 다시 시도해 주세요.',
    } : {
      pending: 'Checking notices…', limit: 'No more checks today. They resume tomorrow.', delayed: 'Check delayed. We’ll retry soon.',
      ready: 'No matching open notices yet.', unlisted: 'Found a match. Loading the notices list…', conflict: 'Already watching this topic or at the five-watch limit.',
      unloaded: 'Couldn’t load your topic watches.', failed: 'Couldn’t save that. Try again.',
    };
    fill(feedback, messages[error] && h('span', {}, messages[error]), error === 'unloaded' ? retryButton(retry, 'small') : null);
    watches.forEach((watch, index) => {
      const stop = h('button', { type: 'button', className: 'watch-stop small ghost' }, ko ? '알림 중지' : 'Stop watch');
      stop.dataset.control = 'stop';
      stop.addEventListener('click', () => request('DELETE', watch.id));
      const row = h('article', { className: 'watch-row', tabIndex: -1 }, h('strong', {}, watch.topic),
        h('p', {}, ko ? `${dateWords.plain(watch.until)}까지` : `Until ${dateWords.plain(watch.until)}`));
      row.dataset.watch = watch.id;
      const versions = [];
      const shown = found[index];
      const unlisted = !notices && watch.matches.length > 0;
      if (watch.status !== 'ready' || !shown.length) row.append(h('p', {}, messages[unlisted ? 'unlisted' : watch.status]));
      for (const match of shown) {
        const item = notices.get(match.key);
        const link = h('a', { href: item.url, rel: 'noopener noreferrer', target: '_blank' }, ...outward(item.title[state.lang]));
        link.dataset.control = 'open ' + item.key;
        if (match.unread) {
          versions.push(match.version);
          link.prepend(h('span', { className: 'watch-new badge' }, ko ? '새 공지' : 'New'));
        }
        const keep = h('button', { type: 'button', className: 'watch-save icon-button small' }, icon('bookmark'));
        keep.dataset.saveKey = item.key;
        keep.dataset.control = 'save ' + item.key;
        paintBookmark(keep, state.saved.some((entry) => entry.key === item.key), words());
        keep.addEventListener('click', () => toggleSaved(keep, item));
        row.append(h('div', { className: 'watch-hit' }, link, keep));
      }
      const actions = h('div', {}, stop);
      if (versions.length) {
        total += versions.length;
        const read = h('button', { type: 'button', className: 'watch-read small' }, ko ? '읽음 표시' : 'Mark as read');
        read.dataset.control = 'read';
        read.addEventListener('click', () => request('PATCH', watch.id, { versions }));
        actions.prepend(read);
      }
      row.append(actions);
      list.append(row);
    });
    if (place) {
      // Never the next button instead of one that has gone, or a second press of Enter would stop the watch.
      const row = [...list.children].find((entry) => entry.dataset.watch === place[0]);
      const same = row && [...row.querySelectorAll('[data-control]')].find((entry) => entry.dataset.control === place[1]);
      (same ?? row ?? topic).focus({ preventScroll: true });
    }
    const count = $('#watch-count');
    count.hidden = !total;
    count.replaceChildren(h('span', {}, ko ? '새 소식 ' : 'New '), String(total));
    TaskDashboard.paint();
  }

  function retry() {
    error = '';
    paint();
    request();
  }

  async function request(method = 'GET', id = '', body) {
    if (signedOut() || saving) return;
    const current = ++ticket;
    clearTimeout(timer);
    saving = method !== 'GET';
    try {
      const response = await fetch('/api/notices/watches' + (id ? '/' + encodeURIComponent(id) : ''), {
        cache: 'no-store', method, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
      });
      if (saving && await wantsSignIn(response)) {
        render();
        return askToSignIn();
      }
      if (id && response.status === 404) {
        // It ended, or the student stopped it on another device. The list says what is left.
        saving = false;
        return request();
      }
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json();
      if (current !== ticket) return;
      watches = data;
      error = '';
      if (method === 'POST') {
        if (topic.value.trim() === body.topic) topic.value = '';
        attempts = 0;
      }
    } catch (reason) {
      if (ticket === current) error = reason.message === '409' ? 'conflict' : saving ? 'failed' : 'unloaded';
    } finally {
      if (ticket === current) {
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
    request();
  }

  function unread() {
    return watches.flatMap(({ topic, matches }) => matches
      .filter((match) => match.unread && notices?.has(match.key))
      .map(({ key }) => ({ topic, notice: notices.get(key) })));
  }

  return { start, paint, lineup, load: () => request(), unread, failed: () => error === 'unloaded' };
})();
