'use strict';

/** A local example of the student assistant. Nothing here uses the real composer or a student's saved plans. */
const WelcomeTour = (() => {
  const dialog = $('#welcome');
  const back = $('#welcome-back');
  const next = $('#welcome-next');
  const questions = $('#welcome-questions');
  const demo = $('#welcome-demo');
  const pause = $('#welcome-pause');
  const ko = () => state.lang === 'ko';
  const t = (english, korean) => ko() ? korean : english;

  function examples() {
    const bubble = (symbol, text) => h('li', {}, icon(symbol), text);
    questions.querySelector('ul').replaceChildren(
      bubble('award', t('Which scholarships are open?', '지금 신청할 수 있는 장학금 있어?')),
      bubble('bus', t('When’s the last shuttle?', '오늘 셔틀 막차가 몇 시야?')),
      bubble('site-oia', t('How do I apply for exchange?', '교환학생 신청하려면 뭘 준비해야 해?')),
    );
  }

  function checklist() {
    const name = t('/checklist', '/준비');
    const topic = t('Exchange application', '교환학생 신청');
    const row = (symbol, text) => h('div', {}, icon(symbol), text);
    const preview = h('div', { className: 'welcome-compose' },
      h('div', { className: 'welcome-entry' },
        h('span', {}, words().askPlaceholder), h('strong', {}, name), h('span', {}, topic)),
      h('div', { className: 'welcome-menu' },
        row('notices', t('/summary', '/요약')), row('id-card', t('/eligible', '/자격')), row('check', name),
        row('calendar', t('/deadlines', '/마감')), row('mention', '@')),
      h('div', { className: 'welcome-tools' }, row('skills', words().skills), icon('mention'), icon('send')),
    );
    const result = h('div', { className: 'welcome-result' },
      h('span', {}, name + ' ' + topic),
      h('div', { className: 'welcome-plan' },
        h('strong', {}, topic),
        h('div', {}, t('Check eligibility', '지원 자격 확인하기')),
        h('div', {}, t('Prepare your transcript', '성적증명서 준비하기')),
        h('div', {}, t('Submit your application', '지원서 제출하기')),
        h('span', {}, t('Track plan', '내 할 일에 저장'))),
    );
    demo.replaceChildren(h('div', { className: 'welcome-window' },
      h('div', { className: 'welcome-bar' }, h('img', { src: '/static/assets/bufs-mark.svg', alt: '' }),
        'BUFS', h('span', {}, t('Example', '사용 예시'))),
      h('div', { className: 'welcome-screen' }, preview, result, h('span', { className: 'welcome-pointer' }))));
  }

  function playback(paused) {
    demo.toggleAttribute('data-paused', paused);
    pause.hidden = demo.hidden || !uiMotion.allowed;
    pause.ariaLabel = paused ? t('Play demo', '예시 재생') : t('Pause demo', '예시 일시 정지');
  }

  function show(second) {
    const title = second ? t('Turn an application\ninto a checklist', '신청 준비도\n한눈에 확인하세요') :
      t('Meet your BUFS\nAI assistant', '부산외대에도\nAI 도우미가 있어요');
    const info = second ?
      t('Pick /checklist in Skills. Type “Exchange application” and send. Save the steps to My tasks.',
        '스킬에서 /준비를 고르고 ‘교환학생 신청’을 적어 보내세요. 준비할 일은 내 할 일에 저장할 수 있어요.') :
      t('Ask about scholarships, shuttles or studying abroad. Get answers with links to BUFS notices.',
        '장학금부터 셔틀버스 시간까지, 궁금한 걸 물어보세요. 학교 공지에서 답을 찾아 원문과 함께 보여 드려요.');
    setText($('#welcome-step'), second ? t('Step 2 of 2', '두 번째 단계') : t('Step 1 of 2', '첫 번째 단계'));
    setText($('#welcome-title'), title);
    setText($('#welcome-info'), info);
    setText(next, second ? t('Done', '확인 완료') : t('Next', '다음으로'));
    back.disabled = !second;
    questions.hidden = second;
    demo.hidden = !second;
    playback(false);
    if (dialog.open) next.focus({ preventScroll: true });
  }

  function open() {
    setText($('.welcome-brand span'), t('Student Assistant', '학생 도우미'));
    setText(back, t('Back', '이전으로'));
    examples();
    checklist();
    show(false);
    dialog.showModal();
  }

  /** Opens the tour on the first home screen of this browser. A draft, a sign-in or a conversation goes on without a tour on top of it. */
  function offer() {
    if (location.pathname === '/' && viewOf() === 'home' && !state.draft && !state.attached.length && !state.issue &&
        !state.sending && !isBlocked() && !window.Portal.active() && !$('dialog[open]') && !store.read('welcomeSeen', ['1'])) open();
  }

  function start() {
    next.addEventListener('click', () => demo.hidden ? show(true) : dialog.close());
    back.addEventListener('click', () => show(false));
    pause.addEventListener('click', () => playback(!demo.hasAttribute('data-paused')));
    uiMotion.media.addEventListener('change', () => playback(false));
    $('#welcome-close').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => store.write('welcomeSeen', '1'));
    $('#welcome-replay').addEventListener('click', () => {
      $('#settings').hidePopover();
      $('#settings-toggle').focus({ preventScroll: true });
      open();
    });
  }

  return { start, offer };
})();
