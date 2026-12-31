'use strict';

/** Reviewed passages belong to the answer. Only explicit student choices go back to the checklist endpoint. */
const ApplicationPlans = (() => {
  let plans = [];
  let saved = null;
  let loading = 0;
  let writing = false;
  let failed = false;
  let unsaved = ''; // the answer whose last change did not reach the server
  const korean = () => state.lang === 'ko';
  const when = (step) => step.due ? [step.due, step.time, 'KST'].filter(Boolean).join(' ') : '';
  const progress = (count, total) => korean() ? total + '개 중 ' + count + '개 완료' : count + ' of ' + total + ' done';

  function paint() {
    const ko = korean();
    const view = JSON.stringify([state.lang, plans, failed]);
    if (saved === view) return;
    saved = view;
    setText($('#tasks-title'), ko ? '내 할 일' : 'My tasks');
    const list = $('#plan-list');
    list.replaceChildren(h('h3', {}, ko ? '신청 계획' : 'Application plans'));
    if (failed) list.append(h('p', {}, ko ? '계획을 불러오지 못했어요. 다시 열어 주세요.' : 'Could not load plans. Reopen to retry.'));
    else if (!plans.length) list.append(h('p', {}, ko ? '채팅에서 신청 절차와 마감일을 물어보고, 답변에서 계획을 저장하세요.' :
      'Ask about an application and its deadlines in chat, then track the checklist in the answer.'));
    for (const { application, message_id, done } of plans) {
      const { title, steps } = application;
      const due = steps.filter((step, i) => !done.includes(i) && step.due).map(when).sort()[0];
      list.append(h('a', { className: 'plan-link', href: '/t/' + encodeURIComponent(message_id) },
        h('strong', {}, title), h('span', {}, progress(done.length, steps.length)),
        due ? h('span', {}, (ko ? '마감 ' : 'Due ') + due) : null));
    }
  }

  /** While a change is on its way the controls wait. A disabled one would lose the keyboard focus. */
  function pause(box) {
    box.querySelectorAll('.plan-track, input').forEach((control) => control.setAttribute('aria-disabled', String(writing)));
  }

  function sync(box) {
    const plan = plans.find((entry) => entry.run_id === box.dataset.run);
    const button = box.querySelector('.plan-track');
    const checks = box.querySelectorAll('input');
    const ko = korean();
    setText(button, plan ? (ko ? '추적 중지' : 'Stop tracking') : (ko ? '내 할 일에 저장' : 'Track plan'));
    const label = plan ? progress(plan.done.length, checks.length) : (ko ? '신청 계획' : 'Application plan');
    setText(box.querySelector('.plan-progress'), label);
    checks.forEach((check, index) => {
      check.checked = plan?.done.includes(index) ?? false;
      check.disabled = !plan;
    });
    pause(box);
    setText(box.querySelector('[role=status]'), failed && !plan ? (ko ? '저장한 진행 상황을 불러오지 못했어요.' : 'Could not load your progress.') :
      unsaved === box.dataset.run ? (ko ? '저장하지 못했어요.' : 'Could not save changes.') : '');
  }

  async function request(id, body) {
    if (signedOut() || writing) return;
    const ticket = ++loading;
    const boxes = () => document.querySelectorAll('.application-plan');
    if (id) {
      writing = true;
      unsaved = '';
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
        writing = false;
        boxes().forEach(sync);
        paint();
      }
    }
  }

  function checklist(runId, application, evidence, sources) {
    const ko = korean();
    const track = h('button', { type: 'button', className: 'plan-track' });
    track.addEventListener('click', () => request(runId, { tracking: !plans.some((plan) => plan.run_id === runId) }));
    const box = h('section', { className: 'application-plan' },
      h('div', { className: 'plan-head' }, h('div', {}, h('span', { className: 'plan-progress' }), h('h3', {}, application.title)), track),
      h('p', {}, ko ? '원문을 확인하고 직접 신청하세요. 체크 표시는 진행 상황만 저장합니다.' :
        'Check the original notice and apply yourself. Ticking a step only records progress.'));
    box.dataset.run = runId;
    application.steps.forEach((step, index) => {
      const check = h('input', { type: 'checkbox' });
      check.addEventListener('click', (event) => writing && event.preventDefault());
      check.addEventListener('change', () => request(runId, { step: index, done: check.checked }));
      const source = h('button', { type: 'button', className: 'plan-source' }, (ko ? '근거 ' : 'Source ') + (step.source + 1));
      source.addEventListener('click', () => {
        // Open at the final height so keyboard focus can land on any entry, even the last.
        evidence.classList.add('keep');
        evidence.open = true;
        sources[step.source].focus();
        evidence.classList.remove('keep');
      });
      box.append(h('div', { className: 'plan-step' }, h('label', {}, check, h('span', {}, step.action,
        step.due ? h('time', { dateTime: step.due }, when(step)) : null)), source));
    });
    box.append(h('p', { role: 'status' }));
    sync(box);
    return box;
  }

  function append(card, turn) {
    const { sources, application } = turn.result.raw;
    const ko = korean();
    const rows = sources.map(({ url, title, location, kind, excerpt }) => {
      const href = AnswerView.safeHref(url);
      const name = [title || url, location].filter(Boolean).join(' · ');
      const link = href ? h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, name, icon('external')) : h('span', {}, name);
      const note = kind === 'visual' ? (ko ? '이미지에서 확인했어요. 원본을 열어 보세요.' : 'Checked in an image. Open the original to inspect it.') :
        (ko ? '정확한 인용문은 원문에서 확인하세요.' : 'Open the original for the exact wording.');
      return h('li', { tabIndex: -1 }, link, excerpt ? h('blockquote', {}, excerpt) : h('p', {}, note));
    });
    const evidence = h('details', { className: 'answer-sources' },
      h('summary', {}, (ko ? '답변 근거' : 'View evidence') + ' · ' + rows.length), h('ol', {}, ...rows));
    if (application) card.append(checklist(turn.runId, application, evidence, rows));
    card.append(evidence);
  }

  return { append, paint, load: () => request() };
})();
