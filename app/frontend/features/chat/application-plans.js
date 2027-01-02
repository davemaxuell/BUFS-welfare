'use strict';

/** Reviewed passages belong to the answer. Only explicit student choices go back to the checklist endpoint. */
const ApplicationPlans = (() => {
  let plans = [];
  let saved = null;
  let loading = 0;
  let writing = false;
  let known = false; // whether the server has answered, or could not
  let failed = false;
  let unsaved = ''; // the answer whose last change did not reach the server
  let stale = '';
  const korean = () => state.lang === 'ko';
  const when = (step) => step.due ? dateWords.moment(step.due, step.time) : '';
  const progress = (count, total) => korean() ? total + '개 중 ' + count + '개 완료' : count + ' of ' + total + ' done';
  /** The first steps of a roadmap can be tracked like an application. */
  const kindOf = (roadmap) => roadmap ? (korean() ? '로드맵' : 'Roadmap') : (korean() ? '신청 계획' : 'Application plan');

  function paint() {
    const ko = korean();
    const view = JSON.stringify([state.lang, plans, known, failed]);
    if (saved === view) return;
    saved = view;
    TaskDashboard.paint();
    setText($('#tasks-title'), ko ? '내 할 일' : 'My tasks');
    const list = $('#plan-list');
    list.replaceChildren(h('h3', {}, ko ? '계획' : 'Plans'));
    if (failed) list.append(h('p', {}, ko ? '계획을 불러오지 못했어요.' : 'Couldn’t load your plans.'), retryButton(retry, 'small'));
    else if (!known) list.append(h('i', { className: 'bone' }), h('i', { className: 'bone' }));
    else if (!plans.length) list.append(h('p', {}, ko ? '대화에서 신청 절차와 마감일을 물어보고, 답변에서 계획을 저장해 보세요.' :
      'Ask about an application and its deadlines in chat, then track the checklist in the answer.'));
    for (const { application, message_id, done } of plans) {
      const { title, steps } = application;
      const left = steps.filter((step, i) => !done.includes(i));
      const order = ({ due, time }) => due + (time ?? '24:00'); // a day without an hour lasts to its end
      const next = left.filter((step) => step.due && !step.proposal).sort((a, b) => order(a).localeCompare(order(b)))[0];
      const review = left.some((step) => step.proposal || step.unconfirmed);
      list.append(h('a', { className: 'plan-link list-row', href: '/t/' + encodeURIComponent(message_id) },
        h('strong', {}, title), h('span', {}, progress(done.length, steps.length)),
        review ? h('span', { className: 'plan-alert badge tone-warning' }, ko ? '마감일 확인 필요' : 'Review deadline') : null,
        next ? h('span', {}, ko ? `${when(next)} 마감` : `Due ${when(next)}`) : null));
    }
  }

  function retry() {
    known = failed = false;
    paint();
    request();
  }

  /** While a change is on its way the controls wait. A disabled one would lose the keyboard focus. */
  function pause(box) {
    box.querySelectorAll('.plan-track, .plan-accept, input').forEach((control) => control.setAttribute('aria-disabled', String(writing)));
  }

  function reviewDate(row, step, index, runId) {
    const date = row.querySelector('time');
    if (!date) return;
    const ko = korean();
    const review = row.nextElementSibling;
    const active = review.contains(document.activeElement);
    const view = JSON.stringify([state.lang, step]);
    if (review.dataset.view === view) return;
    review.dataset.view = view;
    date.dateTime = step?.due ?? date.dataset.original;
    setText(date, step ? when(step) : date.dataset.label);
    review.replaceChildren();
    if (step?.proposal || step?.unconfirmed || step?.revised) {
      const href = AnswerView.safeHref(step.source_url);
      const message = step.proposal ? (ko ? '공지의 새 마감일' : 'New deadline in the notice') + ' · ' + when(step.proposal)
        : step.unconfirmed ? (ko ? '현재 마감일을 확인할 수 없어요.' : 'The current deadline couldn’t be confirmed.')
          : step.due === date.dataset.original ? (ko ? '마감 시각은 공지에서 가져왔어요.' : 'The hour comes from the notice.')
            : (ko ? '공지에 따라 마감일을 변경했어요.' : 'Deadline updated from the notice.');
      review.append(h('span', {}, message));
      if (href) review.append(h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, ko ? '공지 확인' : 'Check notice'));
      if (step.proposal) {
        const accept = h('button', { type: 'button', className: 'plan-accept small solid' }, ko ? '새 마감일 적용' : 'Use new deadline');
        accept.addEventListener('click', () => request(runId, { step: index, accept: step.proposal.version }));
        review.append(accept);
      }
    }
    if (active) (review.querySelector('a') ?? row.querySelector('input')).focus({ preventScroll: true });
  }

  function sync(box) {
    const plan = plans.find((entry) => entry.run_id === box.dataset.run);
    const button = box.querySelector('.plan-track');
    const checks = box.querySelectorAll('input');
    const ko = korean();
    setText(button, plan ? (ko ? '추적 중지' : 'Stop tracking') : (ko ? '내 할 일에 저장' : 'Track plan'));
    const label = plan ? progress(plan.done.length, checks.length) : kindOf('roadmap' in box.dataset);
    setText(box.querySelector('.plan-progress'), label);
    checks.forEach((check, index) => {
      check.checked = plan?.done.includes(index) ?? false;
      check.disabled = !plan;
      reviewDate(check.closest('.plan-step'), plan?.application.steps[index], index, box.dataset.run);
    });
    pause(box);
    setText(box.querySelector('[role=status]'), failed && !plan ? (ko ? '저장한 진행 상황을 불러오지 못했어요.' : 'Couldn’t load your progress.') :
      unsaved === box.dataset.run ? (ko ? '저장하지 못했어요.' : 'Couldn’t save your changes.') :
        stale === box.dataset.run ? (ko ? '마감일이 다시 바뀌었어요. 확인해 주세요.' : 'The deadline changed again. Please review it.') : '');
  }

  async function request(id, body) {
    if (signedOut() || writing) return;
    const ticket = ++loading;
    const boxes = () => document.querySelectorAll('.application-plan');
    if (id) {
      writing = true;
      unsaved = '';
      stale = '';
      boxes().forEach(pause);
    }
    try {
      const response = await fetch('/api/plans' + (id ? '/' + encodeURIComponent(id) : ''), id ? {
        method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
      } : { cache: 'no-store' });
      if (id && await wantsSignIn(response)) {
        render();
        return askToSignIn();
      }
      if (response.status === 409 && body?.accept) {
        stale = id;
        writing = false;
        return request();
      }
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (ticket !== loading) return;
      plans = data;
      failed = false;
    } catch {
      if (ticket !== loading) return;
      if (id) unsaved = id;
      else failed = true;
    } finally {
      if (ticket === loading) {
        known = true;
        writing = false;
        boxes().forEach(sync);
        paint();
      }
    }
  }

  function checklist(runId, application, evidence, sources, roadmap) {
    const ko = korean();
    const track = h('button', { type: 'button', className: 'plan-track small' });
    track.addEventListener('click', () => request(runId, { tracking: !plans.some((plan) => plan.run_id === runId) }));
    const box = h('section', { className: 'application-plan card' },
      h('div', { className: 'plan-head' }, h('div', {}, h('span', { className: 'plan-progress' }), h('h3', {}, roadmap ? (ko ? '먼저 할 일' : 'First steps') : application.title)), track),
      h('p', {}, roadmap
        ? (ko ? '지금과 바로 다음 시기의 계획이에요. 체크 표시는 진행 상황만 저장해요.' : 'What is planned for now and for the next period. Ticking a step only records progress.')
        : (ko ? '원문을 확인하고 직접 신청해 주세요. 체크 표시는 진행 상황만 저장해요.' : 'Check the original notice and apply yourself. Ticking a step only records progress.'),
        application.steps.some((step) => step.time) ? (ko ? ' 시각은 모두 한국 시간이에요.' : ' All times are Korean time.') : null));
    box.dataset.run = runId;
    box.toggleAttribute('data-roadmap', Boolean(roadmap));
    application.steps.forEach((step, index) => {
      const check = h('input', { type: 'checkbox' });
      check.addEventListener('click', (event) => writing && event.preventDefault());
      check.addEventListener('change', () => request(runId, { step: index, done: check.checked }));
      // Advice of a roadmap can have no source.
      const source = step.source === undefined ? null : h('button', { type: 'button', className: 'plan-source small ghost' }, (ko ? '근거 ' : 'Source ') + (step.source + 1));
      source?.addEventListener('click', () => {
        // Open at the final height so keyboard focus can land on any entry, even the last.
        evidence.classList.add('keep');
        evidence.open = true;
        sources[step.source].focus();
        evidence.classList.remove('keep');
      });
      const date = step.due ? h('time', { dateTime: step.due }, when(step)) : null;
      if (date) Object.assign(date.dataset, { original: step.due, label: when(step) });
      box.append(h('div', { className: 'plan-step' }, h('label', {}, check, h('span', {}, step.action, date)), source));
      if (date) box.append(h('div', { className: 'plan-review callout tone-warning' }));
    });
    box.append(h('p', { role: 'status' }));
    sync(box);
    return box;
  }

  function append(card, turn) {
    const { sources, application, roadmap } = turn.result.raw;
    const ko = korean();
    const rows = sources.map(({ url, title, location, kind, excerpt }) => {
      const href = AnswerView.safeHref(url);
      const name = [title || url, location].filter(Boolean).join(' · ');
      const link = href ? h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, ...outward(name)) : h('span', {}, name);
      const note = kind === 'visual' ? (ko ? '이미지에서 확인했어요. 원본을 열어 보세요.' : 'Checked in an image. Open the original to inspect it.') :
        (ko ? '정확한 인용문은 원문에서 확인해 주세요.' : 'Open the original for the exact wording.');
      return h('li', { tabIndex: -1 }, link, excerpt ? h('blockquote', {}, excerpt) : h('p', {}, note));
    });
    const evidence = h('details', { className: 'answer-sources' },
      h('summary', {}, (ko ? '답변 근거' : 'View evidence') + ' · ' + rows.length), h('ol', {}, ...rows));
    if (application) card.append(checklist(turn.runId, application, evidence, rows, roadmap));
    card.append(evidence);
  }

  return { append, paint, load: () => request(), current: () => plans, failed: () => failed };
})();
