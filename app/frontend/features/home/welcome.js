'use strict';

/** The welcome tour is shared by the home page and the conversation links. */
const WelcomeTour = (() => {
  const dialog = $('#welcome');
  const back = $('#welcome-back');
  const next = $('#welcome-next');
  const jump = $('#welcome-jump');
  const seek = $('#welcome-seek');
  const questions = $('#welcome-questions');
  const copy = $('.welcome-copy');
  const dots = $('.welcome-dots');
  const demo = $('#welcome-demo');
  const pause = $('#welcome-pause');
  const size = $('#welcome-size');
  const t = (english, korean) => state.lang === 'ko' ? korean : english;
  let slides, index, paused, parts;
  let offered = false;

  function contents() {
    return [
      ['welcome', t('Welcome', '시작하기'),
        t('Hi, I’m your BUFS\nAI assistant', '반가워요!\n부산외대 AI 도우미예요'),
        t('What’s on your mind? From catching the last shuttle to applying for an exchange, we can figure it out together.',
          '작은 궁금증도 편하게 물어보세요. 막차 시간부터 교환학생 준비까지, 어디서 시작할지 함께 찾아볼게요.')],
      ['ask', t('Ask a question', '질문하기'),
        t('Ask in your\nown words', '평소 말하듯\n물어보세요'),
        t('Tell me what you need. I’ll look through BUFS pages and show you where I found each answer.',
          '어떤 말로 검색할지 몰라도 괜찮아요. 학교 자료에서 답을 찾아, 직접 확인할 수 있는 원문도 함께 보여 드려요.')],
      ['skills', words().skills,
        t('Take it one step\nat a time', '신청 준비를\n한 걸음씩 해봐요'),
        t('Choose /checklist in Skills and tell me what you’re applying for. Save the steps to My tasks and tick them off as you go.',
          '스킬에서 /준비를 고르고 신청할 일을 알려 주세요. 함께 만든 체크리스트를 내 할 일에 저장하고 하나씩 표시해 보세요.')],
      ['tasks', t('My tasks', '내 할 일'),
        t('Save the dates\nthat matter', '중요한 마감일은\n달력에 담아 두세요'),
        t('Open My tasks and choose the deadlines you want to keep. Download them to your calendar so you know when to apply.',
          '내 할 일에서 ‘내 일정 한눈에 보기’를 열어 보세요. 교환학생이나 장학금 신청 마감일을 골라 내 캘린더에 옮길 수 있어요.')],
      ['overview', t('Full demo', '한눈에 보기'),
        t('A day at BUFS\nin one demo', '외대에서의 하루를\n함께 둘러봐요'),
        t('Find your next class, check assignments or pick a study room. Drag the slider to explore, or get started anytime.',
          '다음 강의실을 찾고 스터디룸을 고르는 모습까지 한 번에 볼 수 있어요. 아래 막대를 움직여 궁금한 장면부터 살펴보세요.')],
    ];
  }

  // One timeline on the last slide. Only include tools offered by this installation.
  function timeline() {
    return [
      ['timetable', t('Find your next class', '다음 수업 찾기')],
      ['eclass', t('Check assignments', 'e-Class 과제 확인하기')],
      ['library', t('Check due dates', '도서 반납일 확인하기')],
      ['rooms', t('Find a study room', '빈 스터디룸 찾기')],
      ['profile', t('Set your interests', '프로필에 관심사 담기')],
      ['notices', t('Ask about a notice', '공지로 질문하기')],
      ['ask', t('Read the source', '답변의 출처 읽기')],
      ['thorough', t('Compare scholarships', '장학금 꼼꼼히 비교하기')],
      root.hasAttribute('data-daily-limit') && ['limit', t('Check today’s limit', '남은 질문 횟수 보기')],
      ['portal', t('Review your credits', '이수 학점 확인하기')],
      ['skills', t('Make a checklist', '신청 준비 목록 만들기')],
      ['tasks', t('Save a deadline', '마감일 저장하기')],
      ['calendar', t('Check exam dates', '시험 기간 확인하기')],
      root.hasAttribute('data-roadmap') && ['roadmap', t('Plan your semesters', '학기별 로드맵 그리기')],
      ['watches', t('Watch for internships', '인턴십 공지 알림 받기')],
      root.hasAttribute('data-account') && ['account', t('Sign in with Google', 'Google로 로그인하기')],
      ['recent', t('Pin a conversation', '자주 보는 대화 고정하기')],
    ].filter(Boolean);
  }

  function playPart() {
    const [key, label] = parts[seek.valueAsNumber];
    seek.ariaValueText = label;
    WelcomePlayer.show(key, () => {
      seek.value = (seek.valueAsNumber + 1) % parts.length;
      playPart();
    });
  }

  function messages() {
    const bubble = (symbol, text) => h('li', {}, h('span', { className: 'welcome-message' }, icon(symbol), text));
    questions.replaceChildren(
      bubble('meal', t('What’s for lunch today?', '오늘 학식 뭐 나와?')),
      bubble('award', t('Any scholarships I could apply for?', '나도 신청할 수 있는 장학금 있어?')),
      bubble('bus', t('When’s the last shuttle?', '오늘 셔틀 막차가 몇 시야?')),
      bubble('site-oia', t('How do I apply for an exchange?', '교환학생 준비는 어디서 시작해?')),
      bubble('site-eclass', t('What’s due this week?', '이번 주에 낼 과제가 뭐지?')),
      bubble('people', t('Is there a study room for four?', '네 명이 쓸 스터디룸 있을까?')),
    );
  }

  function playback() {
    pause.hidden = !index || !uiMotion.allowed;
    pause.ariaLabel = paused ? t('Play demo', '예시 재생') : t('Pause demo', '예시 일시 정지');
    demo.toggleAttribute('data-paused', paused);
    WelcomePlayer.pause(paused);
  }

  function enlarge(on) {
    dialog.toggleAttribute('data-large', on);
    size.ariaLabel = on ? t('Show description', '설명과 함께 보기') : t('Enlarge example', '예시 크게 보기');
    size.title = size.ariaLabel;
  }

  function show(at, keepPosition = false) {
    const [key, feature, title, info] = slides[at];
    // Only a fresh opening plays the conversation. Going back should show all six questions at once.
    dialog.toggleAttribute('data-intro', !dialog.open && uiMotion.allowed);
    for (const element of [copy, questions, demo]) element.getAnimations().forEach(motion => motion.cancel());
    if (dialog.open && uiMotion.allowed && at !== index) {
      const shift = at > index ? 14 : -14;
      const enter = [{ opacity: 0, transform: 'translateX(' + shift + 'px)' }, { opacity: 1, transform: 'none' }];
      const timing = { duration: uiMotion.enter, easing: uiMotion.glide };
      copy.animate(enter, timing);
      if (!index || !at) (at ? demo : questions).animate(enter, timing);
    }
    index = at;
    jump.value = key;
    setText($('#welcome-step'), (at + 1) + ' / ' + slides.length);
    setText($('#welcome-feature'), feature);
    setText($('#welcome-title'), title);
    setText($('#welcome-info'), info);
    setText(next, at === slides.length - 1 ? t('Get started', '시작하기') : t('Next', '다음으로'));
    if (!at) {
      if ([back, pause, size].includes(document.activeElement)) next.focus({ preventScroll: true });
      enlarge(false);
    }
    back.disabled = !at;
    size.hidden = !at;
    questions.hidden = at !== 0;
    demo.hidden = !at;
    [...dots.children].forEach((dot, i) => dot.toggleAttribute('data-current', i === at));
    seek.hidden = key !== 'overview';
    if (!seek.hidden) {
      if (!keepPosition) seek.value = 0;
      playPart();
    } else if (at) WelcomePlayer.show(key);
    else WelcomePlayer.clear();
    playback();
  }

  function open() {
    slides = contents();
    paused = false;
    setText($('.welcome-brand span'), t('Student Assistant', '학생 도우미'));
    setText(back, t('Back', '이전으로'));
    setText($('#welcome-today span'), t('Hide for today', '오늘 그만 보기'));
    parts = timeline();
    seek.ariaLabel = t('Explore the demo', '예시 장면 찾기');
    seek.max = parts.length - 1;
    jump.ariaLabel = t('Jump to a slide', '슬라이드 선택');
    jump.replaceChildren(...slides.map(([key, label], i) => h('option', { value: key }, (i + 1) + '. ' + label)));
    dots.replaceChildren(...slides.map(() => h('span')));
    messages();
    show(0);
    dialog.showModal();
  }

  // The initial load and in-page navigation can both finish restoring a chat. Offer the tour once per document.
  function offer() {
    if (offered) return;
    // If sign-in has already opened a dialog, let the student finish with it first.
    const active = $('dialog[open]');
    if (active) return active.addEventListener('close', offer, { once: true });
    offered = true;
    if (!store.read('welcomeSeen', [AcademicCalendar.today()])) open();
  }

  function start() {
    next.addEventListener('click', () => index + 1 === slides.length ? dialog.close() : show(index + 1));
    back.addEventListener('click', () => show(index - 1));
    jump.addEventListener('change', () => show(jump.selectedIndex));
    seek.addEventListener('input', () => {
      paused = uiMotion.allowed;
      playback();
      playPart();
    });
    dialog.addEventListener('keydown', (event) => {
      if (event.target === jump || event.target === seek || event.altKey || event.ctrlKey || event.metaKey) return;
      const last = slides.length - 1;
      const to = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: last }[event.key];
      if (to === undefined) return;
      event.preventDefault();
      if (to >= 0 && to <= last) show(to);
    });
    size.addEventListener('click', () => enlarge(!dialog.hasAttribute('data-large')));
    pause.addEventListener('click', () => {
      paused = !paused;
      playback();
    });
    uiMotion.media.addEventListener('change', () => {
      if (dialog.open) show(index, true);
    });
    $('#welcome-close').addEventListener('click', () => dialog.close());
    $('#welcome-today').addEventListener('click', () => {
      store.write('welcomeSeen', AcademicCalendar.today());
      dialog.close();
    });
    dialog.addEventListener('close', () => WelcomePlayer.clear());
    $('#welcome-replay').addEventListener('click', () => {
      offered = true;
      $('#settings').hidePopover();
      $('#settings-toggle').focus({ preventScroll: true });
      open();
    });
  }

  return { start, offer };
})();
