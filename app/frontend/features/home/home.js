'use strict';

/**
 * Example questions. Each visit shows three, drawn from those the last visit did not show.
 */
const EXAMPLES = {
  notices: {
    icon: 'i-notices',
    ko: { label: '최근 학교 공지', ask: '요즘 학교에 올라온 중요한 공지 뭐 있어요?' },
    en: { label: 'Recent notices', ask: 'What are the most important campus notices posted recently?' },
  },
  shuttle: {
    icon: 'i-bus',
    ko: { label: '통학·셔틀버스 안내', ask: '학교 셔틀버스 시간표랑 요금이 어떻게 되나요?' },
    en: { label: 'Shuttle bus info', ask: 'What is the campus shuttle bus schedule and fare?' },
  },
  calendar: {
    icon: 'i-calendar',
    ko: { label: '이번 달 학사일정', ask: '이번 달에 챙겨야 할 학사일정 알려주세요.' },
    en: { label: 'Academic calendar', ask: 'What academic dates should I keep track of this month?' },
  },
  meal: {
    icon: 'i-meal',
    ko: { label: '이번 주 학식 메뉴', ask: '이번 주 학생식당 학식 메뉴 뭐 나와요?' },
    en: { label: 'Cafeteria menu', ask: 'What is on the student cafeteria menu this week?' },
  },
  scholarship: {
    icon: 'i-award',
    ko: { label: '장학금 신청 안내', ask: '지금 신청할 수 있는 교내외 장학금 어떤 게 있나요?' },
    en: { label: 'Scholarships', ask: 'Which scholarships are open for applications right now?' },
  },
  workStudy: {
    icon: 'i-award',
    ko: { label: '근로장학생 신청', ask: '국가근로장학생이나 교내 근로 신청 기간이랑 방법 알려주세요.' },
    en: { label: 'Work-study', ask: 'When and how do I apply for the work-study scholarship?' },
  },
  library: {
    icon: 'i-site-library',
    ko: { label: '도서관 이용시간', ask: '중앙도서관 열람실이랑 자료실 몇 시까지 열어요?' },
    en: { label: 'Library hours', ask: 'What time do the Central Library reading rooms close?' },
  },
  studyRoom: {
    icon: 'i-site-library',
    ko: { label: '그룹스터디룸 예약', ask: '도서관 그룹스터디룸이나 좌석 예약은 어떻게 하나요?' },
    en: { label: 'Study room booking', ask: 'How do I book a seat or group study room at the library?' },
  },
  dorm: {
    icon: 'i-site-dorm',
    ko: { label: '기숙사 입사·공지', ask: '기숙사 입사 신청 일정이나 최근 공지 알려주세요.' },
    en: { label: 'Dormitory info', ask: 'Are there any recent dormitory announcements or move-in dates?' },
  },
  registration: {
    icon: 'i-site-sugang',
    ko: { label: '수강신청·정정 기간', ask: '다음 수강신청이랑 수강정정 기간이 언제인가요?' },
    en: { label: 'Course registration', ask: 'When are course registration and the add/drop period?' },
  },
  seasonal: {
    icon: 'i-site-sugang',
    ko: { label: '계절학기 신청', ask: '계절학기 신청 기간이랑 등록금 납부 일정 알려주세요.' },
    en: { label: 'Seasonal term', ask: 'When do summer or winter session applications open and how much is tuition?' },
  },
  leaveReturn: {
    icon: 'i-site-portal',
    ko: { label: '휴학·복학 신청', ask: '휴학이나 복학 신청은 언제, 어디서 해야 하나요?' },
    en: { label: 'Leave & return', ask: 'When and how do I apply for a leave of absence or return to school?' },
  },
  graduation: {
    icon: 'i-site-enter',
    ko: { label: '졸업 요건 확인', ask: '졸업하려면 꼭 채워야 하는 필수 요건이 뭐가 있나요?' },
    en: { label: 'Graduation rules', ask: 'What requirements do I need to meet in order to graduate?' },
  },
  doubleMajor: {
    icon: 'i-site-enter',
    ko: { label: '복수전공·전과 신청', ask: '복수전공이나 전과 신청 조건이랑 시기가 궁금해요.' },
    en: { label: 'Double major', ask: 'When can I apply for a double major or change my major, and what are the requirements?' },
  },
  tuition: {
    icon: 'i-site-portal',
    ko: { label: '등록금 납부·분납', ask: '등록금 납부 기간이랑 분할납부 신청 방법 알려주세요.' },
    en: { label: 'Tuition payment', ask: 'When is tuition due, and how do I apply for installment payments?' },
  },
  certificates: {
    icon: 'i-notices',
    ko: { label: '증명서 발급 방법', ask: '재학증명서나 성적증명서는 온라인으로 어떻게 발급받나요?' },
    en: { label: 'Certificates', ask: 'How can I get an enrollment certificate or transcript online?' },
  },
  grades: {
    icon: 'i-site-portal',
    ko: { label: '성적 확인·이의신청', ask: '이번 학기 성적 확인이랑 이의신청 기간이 언제예요?' },
    en: { label: 'Checking grades', ask: 'When can I check final grades and request a grade review?' },
  },
  eclass: {
    icon: 'i-site-eclass',
    ko: { label: 'e-Class 할 일', ask: '제 e-Class에서 지금 들어야 할 강의랑 과제 마감 알려주세요.' },
    en: { label: 'My e-Class to-dos', ask: 'Which lectures and assignments do I still need to finish on e-Class?' },
  },
  myLibrary: {
    icon: 'i-site-library',
    ko: { label: '빌린 책 반납일', ask: '제가 도서관에서 빌린 책 반납일이 언제인지 알려주세요.' },
    en: { label: 'My library loans', ask: 'When are the books I borrowed from the library due?' },
  },
  exchange: {
    icon: 'i-site-oia',
    ko: { label: '교환학생·파견 안내', ask: '교환학생 지원 자격이랑 모집 일정이 어떻게 되나요?' },
    en: { label: 'Exchange programs', ask: 'What are the eligibility requirements and deadlines for exchange programs?' },
  },
  international: {
    icon: 'i-site-oia',
    ko: { label: '유학생 비자·체류', ask: '외국인 유학생 비자 연장이나 시간제 취업 허가 절차가 궁금해요.' },
    en: { label: 'Visa & OIA info', ask: 'How do international students extend their visa or apply for a part-time work permit?' },
  },
  career: {
    icon: 'i-career',
    ko: { label: '취업·현장실습 안내', ask: '요즘 신청할 수 있는 취업 특강이나 현장실습 프로그램 있나요?' },
    en: { label: 'Career & internships', ask: 'Are there any career workshops or internship programs open for sign-up?' },
  },
  directions: {
    icon: 'i-pin',
    ko: { label: '캠퍼스 가는 길', ask: '남산역이나 부산역에서 학교까지 대중교통으로 어떻게 가요?' },
    en: { label: 'Getting to campus', ask: 'How do I get to the BUFS campus from Namsan Station or Busan Station?' },
  },
  facilities: {
    icon: 'i-site-www',
    ko: { label: '캠퍼스 편의시설', ask: '교내 보건실, 카페, 무인민원발급기 같은 편의시설 위치 알려주세요.' },
    en: { label: 'Campus facilities', ask: 'Where are campus facilities like the health center, cafes, and certificate kiosks?' },
  },
  contact: {
    icon: 'i-megaphone',
    ko: { label: '부서 연락처·위치', ask: '학사지원팀이랑 학생복지팀 위치랑 전화번호 알려주세요.' },
    en: { label: 'Campus offices', ask: 'Where are the Academic Affairs and Student Welfare offices, and what are their phone numbers?' },
  },
};

function shuffled(items) {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

function pickExamples() {
  const skipPrivate = OwnChrome.offered && (matchMedia('(pointer: coarse)').matches || !window.chrome?.runtime?.sendMessage);
  const ids = Object.keys(EXAMPLES).filter((id) => !skipPrivate || (id !== 'eclass' && id !== 'myLibrary'));
  const shown = store.readList('examples', ids);
  const picked = [...shuffled(ids.filter((id) => !shown.includes(id))), ...shuffled(shown)].slice(0, 3);
  store.write('examples', picked.join(','));
  return picked;
}

/** Picks a different index on each visit: any but the one shown last time. */
function pickDifferentIndex(key, count) {
  const ids = Array.from({ length: count }, (_, i) => String(i));
  const last = store.read(key, ids);
  const choices = ids.filter((id) => id !== last);
  const pick = choices[Math.floor(Math.random() * choices.length)] ?? ids[0];
  store.write(key, pick);
  return Number(pick);
}

/** A different welcome line on each visit: any but the one shown last time. Returns its index in `heroTitles`. */
function pickHero() {
  return pickDifferentIndex('hero', WORDS.ko.heroTitles.length);
}

/** A different intro line on each visit: any but the one shown last time. Returns its index in `intros`. */
function pickIntro() {
  return pickDifferentIndex('intro', WORDS.ko.intros.length);
}

function paintExamples() {
  const buttons = document.querySelectorAll('[data-example]');
  state.examples.forEach((id, i) => {
    const example = EXAMPLES[id];
    buttons[i].dataset.example = id;
    setIcon(buttons[i], example.icon);
    setText(buttons[i].querySelector('span'), example[state.lang].label);
    buttons[i].disabled = isBlocked();
  });
}

/** Another greeting, other examples and another scene, as on every visit to the start screen. */
function changeHome() {
  Object.assign(state, { examples: pickExamples(), hero: pickHero(), intro: pickIntro() });
  showScene();
}

/** A different campus scene on each visit: any but the one shown last time. */
function showScene() {
  const scenes = [...document.querySelectorAll('svg[data-scene]')];
  const names = scenes.map((svg) => svg.dataset.scene);
  const last = store.read('scene', names);
  const choices = names.filter((name) => name !== last);
  const pick = choices[Math.floor(Math.random() * choices.length)] ?? names[0];
  for (const svg of scenes) svg.toggleAttribute('hidden', svg.dataset.scene !== pick);
  store.write('scene', pick);
}
