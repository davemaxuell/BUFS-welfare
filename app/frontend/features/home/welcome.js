'use strict';

/** The welcome tour is shared by the home page and the conversation links. */
const WelcomeTour = (() => {
  const dialog = $('#welcome');
  const back = $('#welcome-back');
  const next = $('#welcome-next');
  const jump = $('#welcome-jump');
  const questions = $('#welcome-questions');
  const dots = $('.welcome-dots');
  const demo = $('#welcome-demo');
  const pause = $('#welcome-pause');
  const size = $('#welcome-size');
  const t = (english, korean) => state.lang === 'ko' ? korean : english;
  let slides, index, paused;
  let offered = false;

  function contents() {
    const w = words();
    return [
      ['welcome', t('Welcome', '시작하기'),
        t('Hi, I’m your BUFS\nAI assistant', '반가워요!\n부산외대 AI 도우미예요'),
        t('What’s on your mind? From catching the last shuttle to applying for an exchange, we can figure it out together.',
          '작은 궁금증도 편하게 물어보세요. 막차 시간부터 교환학생 준비까지, 어디서 시작할지 함께 찾아볼게요.')],
      ['ask', t('Ask a question', '질문하기'),
        t('Ask in your\nown words', '평소 말하듯\n물어보세요'),
        t('Tell me what you need. I’ll look through BUFS pages and show you where I found each answer.',
          '어떤 말로 검색할지 몰라도 괜찮아요. 학교 자료에서 답을 찾아, 직접 확인할 수 있는 원문도 함께 보여 드려요.')],
      ['skills', w.skills,
        t('Take it one step\nat a time', '신청 준비를\n한 걸음씩 해봐요'),
        t('Choose /checklist in Skills and tell me what you’re applying for. Save the steps to My tasks and tick them off as you go.',
          '스킬에서 /준비를 고르고 신청할 일을 알려 주세요. 함께 만든 체크리스트를 내 할 일에 저장하고 하나씩 표시해 보세요.')],
      ['thorough', w.thorough,
        t('Let’s compare\nyour options', '여러 조건도\n차근차근 비교해요'),
        t('Comparing scholarships? Turn on Thorough search. It takes longer and uses more of your daily limit. You can switch it off anytime.',
          '장학금 조건을 비교할 땐 ‘꼼꼼하게 찾기’를 켜 보세요. 시간이 더 걸리고 하루 한도를 더 써요. 언제든 다시 끌 수 있어요.')],
      root.hasAttribute('data-daily-limit') && ['limit', t('Daily limit', '오늘의 질문 한도'),
        t('See how many\nquestions are left', '오늘은 얼마나 더\n물어볼 수 있을까요?'),
        t('The bar below the chat box estimates how many questions you have left. It resets at midnight in Korea.',
          '입력창 아래 막대가 남은 질문 횟수를 대략 알려 드려요. 한도는 한국 시간 자정에 다시 채워져요.')],
      ['notices', t('Notices', '추천 공지'),
        t('Find a notice\nworth keeping', '마음에 든 공지를\n저장해 두세요'),
        t('Use the bookmark to keep a notice handy. Choose “Ask about this” and we can read the details together.',
          '책갈피를 누르면 저장한 공지에서 다시 볼 수 있어요. 궁금한 부분은 ‘이 공지로 질문하기’로 함께 살펴봐요.')],
      ['watches', t('Topic watches', '관심 공지 알림'),
        t('Keep an eye on\na topic you love', '기다리는 소식을\n알려 주세요'),
        t('In My tasks, enter a topic like summer internships. I’ll flag new matches right here in the app.',
          '내 할 일에 ‘여름 해외 인턴십’처럼 관심 있는 주제를 적어 보세요. 관련 공지가 올라오면 여기에서 알려 드려요.')],
      ['tasks', t('My tasks', '내 할 일'),
        t('See what’s due\nat a glance', '다가오는 마감을\n한눈에 살펴봐요'),
        t('Open your dashboard in My tasks. Pick the deadlines you want and download them for your own calendar.',
          '내 할 일에서 ‘내 일정 한눈에 보기’를 열어 보세요. 필요한 마감일만 골라서 내 캘린더에 옮길 수 있어요.')],
      ['calendar', w.calendarTitle,
        t('Make room for\nwhat’s ahead', '이번 달 일정을\n함께 살펴봐요'),
        t('Pick a day on the academic calendar to see BUFS events, exam periods and deadlines from your saved notices.',
          '학사일정에서 날짜를 눌러 보세요. 시험 기간과 학교 행사, 저장한 공지의 마감일까지 함께 볼 수 있어요.')],
      ['profile', w.profile,
        t('Tell me a little\nabout yourself', '나에게 맞는 정보를\n함께 찾아봐요'),
        t('Share your major, year or interests in Profile. I’ll use what you choose to tailor answers and flag relevant notices.',
          '프로필에 전공이나 학년, 관심사 중 편한 것만 알려 주세요. 답변에 참고하고 나와 관련 있는 공지를 표시해 드려요.')],
      root.hasAttribute('data-roadmap') && ['roadmap', t('Roadmap', '로드맵'),
        t('Turn a goal into\na semester plan', '꿈꾸는 진로까지\n한 학기씩 그려봐요'),
        t('Choose @roadmap and share a goal. We can plan courses and experiences for each semester, then adjust as you go.',
          '@로드맵 뒤에 꿈꾸는 직업이나 진학 목표를 적어 보세요. 학기별로 어떤 수업과 경험이 좋을지 함께 계획해 봐요.')],
      ['portal', w.sitePortalShort,
        t('Get help with\nyour records', '학생포털에서\n필요한 기록을 찾아요'),
        t('Choose @portal and ask about your credits. You choose what to share and sign in on the university’s own page.',
          '@학생포털을 고르고 이수 학점처럼 궁금한 내용을 물어보세요. 확인할 범위를 직접 정하고 학교 화면에서 로그인해요.')],
      ['timetable', t('Timetable', '시간표'),
        t('Know where to\nhead next', '다음 수업은\n어디로 갈까요?'),
        t('When the portal offers a timetable, you can enter classes yourself. Check your next room or see the whole week.',
          '학생포털에서 시간표를 물어보면 직접 입력할 수도 있어요. 다음 수업의 강의실이나 이번 주 수업을 확인해 보세요.')],
      ['eclass', w.siteEclass,
        t('See which class\nneeds you first', '오늘 할 과제부터\n함께 확인해요'),
        t('Choose @e-Class and sign in to see assignments and lecture videos. Ask me which deadlines are coming up first.',
          '@e-Class를 고르고 로그인하면 과제와 강의 영상을 모아 볼 수 있어요. 무엇부터 하면 좋을지 마감 순서로 살펴봐요.')],
      ['library', w.siteLibrary,
        t('Check when your\nbooks are due', '빌린 책은 언제\n돌려주면 될까요?'),
        t('Choose @library and sign in to see the books you borrowed, their due dates and any holds you’re waiting for.',
          '@도서관을 고르고 로그인해 보세요. 빌린 책의 반납일과 기다리고 있는 예약 도서를 한곳에서 확인할 수 있어요.')],
      ['rooms', t('Study rooms', '스터디룸'),
        t('Find a spot for\nyour study group', '같이 공부할 곳을\n찾아봐요'),
        t('Choose @study-rooms and sign in to the library. Check times and group sizes, then book on the library site.',
          '@스터디룸을 고르고 도서관에 로그인해 보세요. 인원과 시간에 맞는 방을 찾고 도서관 사이트에서 직접 예약할 수 있어요.')],
      root.hasAttribute('data-account') && ['account', t('Google sign-in', 'Google 로그인'),
        t('Pick up on\nanother device', '다른 기기에서도\n이어서 이야기해요'),
        t('Sign in with Google to find your chats and profile on another device. Your BUFS logins stay separate.',
          '같은 Google 계정으로 로그인하면 다른 기기에서도 대화와 프로필을 볼 수 있어요. 학교 사이트에는 따로 로그인해요.')],
      ['recent', w.recent,
        t('Let’s pick up\nwhere we left off', '하던 이야기부터\n이어서 나눠요'),
        t('Find a question in Recent chats and open it to ask a follow-up. Pin a conversation to keep it close.',
          '최근 대화에서 지난 질문을 찾아 이어서 물어보세요. 자주 보는 대화는 맨 위에 고정해 두면 편해요.')],
    ].filter(Boolean);
  }

  function messages() {
    const bubble = (symbol, text) => h('li', {}, icon(symbol), text);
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

  function show(at) {
    const [key, feature, title, info] = slides[at];
    index = at;
    jump.value = key;
    setText($('#welcome-step'), String(at + 1).padStart(2, '0') + ' / ' + slides.length);
    setText($('#welcome-feature'), feature);
    setText($('#welcome-title'), title);
    setText($('#welcome-info'), info);
    setText(next, at === slides.length - 1 ? t('Done', '확인 완료') : t('Next', '다음으로'));
    if (!at) {
      if ([back, pause, size].includes(document.activeElement)) next.focus({ preventScroll: true });
      enlarge(false);
    }
    back.disabled = !at;
    size.hidden = !at;
    questions.hidden = at !== 0;
    demo.hidden = $('#welcome-example').hidden = !at;
    [...dots.children].forEach((dot, i) => dot.toggleAttribute('data-current', i === at));
    if (at) WelcomePlayer.show(key);
    else WelcomePlayer.clear();
    playback();
  }

  function open() {
    slides = contents();
    paused = false;
    setText($('.welcome-brand span'), t('Student Assistant', '학생 도우미'));
    setText(back, t('Back', '이전으로'));
    setText($('#welcome-today span'), t('Hide for today', '오늘 그만 보기'));
    setText($('#welcome-example'), t('Example', '사용 예시'));
    jump.ariaLabel = t('Jump to a feature', '기능 바로 보기');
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
    dialog.addEventListener('keydown', (event) => {
      if (event.target === jump || event.altKey || event.ctrlKey || event.metaKey) return;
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
      if (dialog.open) show(index);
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
