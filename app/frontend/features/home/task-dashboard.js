'use strict';

/** Bring together the student's saved notices, tracked applications and unread matches without another copy in storage. */
const TaskDashboard = (() => {
  const dialog = $('#task-dashboard');
  const body = $('#dashboard-body');
  const download = $('#download-deadlines');
  const selected = new Set();
  let previous = '';
  let asking = false;
  let dates = [];
  const ko = () => state.lang === 'ko';
  const planLink = (plan) => '/t/' + encodeURIComponent(plan.message_id);

  function upcoming(plans) {
    const entries = new Map();
    function add({ url, day, time, title, id, primary = false, unconfirmed = false }) {
      if (!day || AcademicCalendar.passed(day, time)) return;
      const key = JSON.stringify([url, day, time || '']);
      if (!entries.has(key)) entries.set(key, { key, id: key, day, time, titles: new Set(), unconfirmed: true });
      const entry = entries.get(key);
      // A date of a notice can move. Its calendar event keeps this name, so a new import replaces the old date.
      if (id) entry.id = id;
      entry.unconfirmed &&= unconfirmed;
      // A saved notice can repeat the plan deadline. Keep separate actions on that same date together.
      if (!primary || !entry.titles.size) entry.titles.add(title);
    }
    const dateOf = (notice, which) => JSON.stringify([notice, which]);
    if (!ApplicationPlans.failed()) {
      for (const { application, done } of plans) {
        application.steps.forEach((step, i) => {
          if (done.includes(i) || step.proposal || !step.source_url) return;
          add({
            url: step.source_url, day: step.due, time: step.time, title: application.title + ' · ' + step.action,
            id: step.notice && dateOf(step.notice, 'deadline'), unconfirmed: step.unconfirmed,
          });
        });
      }
    }
    if (state.notices.status === 'ready') {
      for (const notice of state.saved) {
        if (!state.followed?.has(notice.key)) continue;
        AcademicCalendar.noticeDates(notice).forEach(({ day, time, title, step }, i) => add({
          url: notice.url.split('#')[0], day, time, title: title[state.lang],
          id: dateOf(notice.key, step ? i : 'deadline'), primary: !step,
        }));
      }
    }
    const order = (entry) => entry.day + (entry.time || '24:00');
    return [...entries.values()].sort((a, b) => order(a).localeCompare(order(b)))
      .map(({ titles, ...entry }) => ({ ...entry, title: [...titles].join(' / ') }));
  }

  function showChange(key) {
    dialog.close();
    $('#notice-disclosure').open = true;
    setNoticeFilter('all');
    setNoticeTab('saved');
    const card = [...$('#saved-list').children].find((node) => node.dataset.noticeCard === key);
    const history = card?.querySelector('.notice-history');
    if (history) {
      history.open = true;
      history.querySelector('summary').focus();
      history.scrollIntoView({ block: 'nearest' });
    }
  }

  function selection() {
    download.disabled = !selected.size;
    setText(download, (ko() ? '캘린더 파일 받기' : 'Download calendar file') + ' (' + selected.size + ')');
    setText($('#download-result'), '');
  }

  function deadline({ key, day, time, title, unconfirmed }) {
    const check = h('input', { type: 'checkbox', checked: selected.has(key) });
    check.dataset.focus = key;
    check.addEventListener('change', () => {
      if (check.checked) selected.add(key);
      else selected.delete(key);
      selection();
    });
    const left = AcademicCalendar.daysUntil(day);
    const relative = (ko() ? ['오늘', '내일'] : ['Today', 'Tomorrow'])[left];
    return h('label', { className: 'dashboard-date list-row' }, check,
      h('span', {}, h('time', { dateTime: day }, [relative, dateWords.moment(day, time)].filter(Boolean).join(' · ')), h('span', {}, title),
        unconfirmed ? h('small', {}, ko() ? '마감일 확인 필요' : 'Check the deadline') : null));
  }

  function section(title, rows, name) {
    if (!rows.length) return;
    body.append(h('section', { className: name },
      h('h3', {}, title, h('span', {}, String(rows.length))), ...rows));
  }

  function row(node, key, title, detail) {
    node.dataset.focus = key;
    node.className = 'dashboard-link list-row';
    node.append(h('span', {}, h('strong', {}, title), h('small', {}, detail)), icon(node.target ? 'external' : 'next'));
    return node;
  }

  /** Asks for everything once more. Meanwhile the note about it is gone, and comes back if something fails again. */
  async function reload() {
    asking = true;
    paint();
    await Promise.allSettled([ApplicationPlans.load(), NoticeWatches.load(), loadNotices()]);
    asking = false;
    paint();
  }

  function paint() {
    setText($('#open-dashboard span'), ko() ? '내 일정 한눈에 보기' : 'Open dashboard');
    if (!dialog.open) return;
    if (signedOut()) return dialog.close();
    const plans = ApplicationPlans.current();
    const changed = state.saved.filter((notice) => notice.unreadChange);
    const hits = NoticeWatches.unread();
    const today = AcademicCalendar.today();
    const failed = !asking && (ApplicationPlans.failed() || NoticeWatches.failed() || state.notices.status === 'error');
    dates = upcoming(plans);
    const view = JSON.stringify([state.lang, today, dates, plans, changed, hits, failed]);
    if (view === previous) return;
    previous = view;
    const focus = document.activeElement?.dataset.focus;
    const keys = new Set(dates.map(({ key }) => key));
    for (const key of selected) if (!keys.has(key)) selected.delete(key);
    setText($('#dashboard-title'), ko() ? '내 할 일' : 'My tasks');
    setText($('#dashboard-day'), dateWords.day(today) + (ko() ? ' · 한국 시간' : ' · Korean time (KST)'));
    $('#close-dashboard').setAttribute('aria-label', ko() ? '닫기' : 'Close');
    body.replaceChildren();
    if (failed) body.append(h('div', { className: 'callout tone-warning', role: 'status' },
      h('span', {}, ko() ? '일부 정보를 불러오지 못했어요.' : 'Some items couldn’t be loaded.'), retryButton(reload, 'small')));
    const reviews = [];
    const stamp = ({ due, time }) => dateWords.moment(due, time);
    for (const plan of plans) {
      const changes = plan.application.steps.filter((step, i) => !plan.done.includes(i) && (step.proposal || step.unconfirmed));
      if (!changes.length) continue;
      const details = changes.map((step) => step.proposal ? stamp(step) + ' → ' + stamp(step.proposal)
        : (ko() ? '마감일 확인 필요' : 'Check the deadline') + ' · ' + stamp(step));
      reviews.push(row(h('a', { href: planLink(plan) }), 'review-' + plan.run_id,
        plan.application.title, [...new Set(details)].join(' / ')));
    }
    for (const notice of changed) {
      const button = h('button', { type: 'button' });
      button.addEventListener('click', () => showChange(notice.key));
      reviews.push(row(button, notice.key, notice.title[state.lang], ko() ? '저장한 공지 변경 내역' : 'See what changed in the saved notice'));
    }
    section(ko() ? '확인할 변경 사항' : 'Changes to review', reviews, 'dashboard-changes');
    section(ko() ? '다가오는 마감일' : 'Upcoming deadlines', dates.map(deadline), 'dashboard-dates');
    const open = plans.filter(({ application, done }) => done.length < application.steps.length);
    section(ko() ? '진행 중인 계획' : 'Plans in progress', open.map((plan) => {
      const { application, done } = plan;
      const next = application.steps.find((step, i) => !done.includes(i));
      const count = ko() ? application.steps.length + '개 중 ' + done.length + '개 완료' :
        done.length + ' of ' + application.steps.length + ' done';
      return row(h('a', { href: planLink(plan) }), plan.run_id, application.title, count + ' · ' + next.action);
    }), 'dashboard-plans');
    const matches = [];
    for (const { topic, notice } of hits) {
      const href = AnswerView.safeHref(notice.url);
      if (!href) continue;
      const link = h('a', { href, target: '_blank', rel: 'noopener noreferrer' });
      matches.push(row(link, JSON.stringify([topic, notice.key]), notice.title[state.lang], topic));
    }
    section(ko() ? '새 관심 공지' : 'New topic matches', matches, 'dashboard-matches');
    if (!body.childElementCount) body.append(h('div', { className: 'dashboard-empty empty' }, ...instead('tasks', ko()
      ? '아직 챙길 일이 없어요.\n공지를 저장하거나 신청 계획을 추적하면 다가오는 마감일을 볼 수 있어요. 관심 공지 알림도 여기에 표시돼요.'
      : 'Nothing to do yet.\nSave a notice or track an application to see upcoming deadlines. New topic matches will appear here too.')));
    dialog.querySelector('footer').hidden = dates.length === 0;
    setText($('#calendar-help'), ko() ? '마감일을 선택해 Google 또는 Apple 캘린더로 가져오세요. 변경 사항은 자동 반영되지 않아요.' :
      'Choose dates to import into Google or Apple Calendar. Later changes won’t sync.');
    selection();
    if (focus) {
      const same = [...body.querySelectorAll('[data-focus]')].find((node) => node.dataset.focus === focus);
      (same ?? $('#close-dashboard')).focus({ preventScroll: true });
    }
  }

  function start() {
    $('#open-dashboard').addEventListener('click', () => {
      selected.clear();
      previous = '';
      dialog.showModal();
      paint();
      body.scrollTop = 0;
      ApplicationPlans.load();
      NoticeWatches.load();
    });
    $('#close-dashboard').addEventListener('click', () => dialog.close());
    download.addEventListener('click', () => {
      paint(); // A deadline could have passed while the dialog was open.
      if (!dialog.open || !selected.size) return;
      try {
        DeadlineCalendar.download(dates.filter(({ key }) => selected.has(key)));
        setText($('#download-result'), ko() ? '내려받은 파일을 캘린더 앱에서 열어 일정을 추가해 주세요.' : 'Import the downloaded file in your calendar.');
      } catch {
        setText($('#download-result'), ko() ? '파일을 만들지 못했어요. 다시 시도해 주세요.' : 'Couldn’t create the file. Please try again.');
      }
    });
  }

  return { start, paint };
})();
