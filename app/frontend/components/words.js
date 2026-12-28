'use strict';

const MAX_STEPS = 30;

const WORDS = {
  ko: {
    title: '브라우저 도우미',
    recordDraft: '추가 질문을 미리 작성하세요…',
    recordQuestion: '내 기록에 대해 질문하세요…',
    recordWaiting: '비공개 · 조회 후 전송 가능',
    recordReady: '비공개 · Gemini에 질문',
    recordEnded: '위 창을 닫으면 일반 대화로 보낼 수 있어요.',
    records: '학생포털에서 다시 확인',
    portalGuide: '학생포털에서도 찾아보기',
    portalForm: '신청서 함께 작성하기',
    eclass: 'e-Class에서 다시 확인',
    library: '도서관에서 다시 확인',
    university: '부산외국어대학교',
    newQuestion: '새 질문',
    newChat: '새 대화',
    recent: '최근 대화',
    close: '닫기',
    noHistory: '아직 대화가 없어요.',
    opening: '대화를 불러오는 중…',
    deleteChat: '대화 삭제',
    deleteItem: '삭제',
    confirmDeleteLabel: '정말 삭제할까요?',
    deleteFailed: '삭제하지 못했어요. 다시 시도해 주세요.',
    chatActions: '대화 관리',
    renameChat: '이름 바꾸기',
    renameLabel: '대화 이름',
    renameFailed: '이름을 바꾸지 못했어요. 다시 시도해 주세요.',
    pinChat: '고정',
    unpinChat: '고정 해제',
    pinFailed: '고정을 바꾸지 못했어요. 다시 시도해 주세요.',
    recentPinned: '고정됨',
    recentToday: '오늘',
    recentYesterday: '어제',
    recentWeek: '지난 7일',
    recentMonth: '지난 30일',
    recentOlder: '이전',
    recentResults: '검색 결과',
    searchChats: '대화 검색',
    clearSearch: '검색어 지우기',
    noResults: '검색 결과가 없어요',
    deleteAll: '모든 대화 삭제',
    confirmDeleteAll: '정말 모두 삭제할까요?',
    deleteAllFailed: '대화를 모두 삭제하지 못했어요. 다시 시도해 주세요.',
    unavailable: '이 브라우저에서 해당 대화를 열 수 없습니다.',
    sending: '질문을 보내는 중…',
    retry: '다시 시도',
    sendFailed: '전송을 확인하지 못했어요. 같은 질문을 다시 보내도 중복 실행되지 않습니다.',
    changed: '다른 탭에서 대화가 이어졌어요. 새 메시지를 확인한 뒤 다시 보내 주세요.',
    reconnecting: '저장된 진행 상황을 다시 불러오는 중…',
    queued: '앞선 작업이 끝나기를 기다리는 중…',
    queuePlace: (position) => `검색 대기 순서 ${position}번째`,
    queueFull: '검색 대기열이 가득 찼어요. 잠시 후 다시 보내 주세요.',
    liveStats: (step, tokens, cost) => `단계 ${step} · 토큰 ${tokens}\n예상 비용 ${cost}`,
    inFlight: '응답 대기 중',
    incomplete: '확인된 사용량만 표시',
    updating: '내용을 추가하면 검색을 다시 시작합니다.',
    superseded: '추가한 내용을 반영해 검색을 다시 시작했어요.',
    interrupted: '서버가 재시작되어 검색이 중단됐어요. 질문을 다시 보내 주세요.',
    stopFailed: '중지 요청을 확인하지 못했어요. 다시 시도해 주세요.',
    darkTheme: '다크 모드',
    interfaceLanguage: '화면 언어',
    menu: '메뉴',
    settings: '설정',
    profile: '프로필',
    profileHint: '답변과 추천을 나에게 맞추고, 나에게 맞는 공지를 표시하는 데 써요. 이 브라우저에서만 불러올 수 있고, 이름은 AI에 보내지 않아요.',
    profileName: '이름 또는 별명',
    profileDepartment: '전공',
    profileEntryYear: '입학년도',
    profileYear: '학년',
    year1: '1학년',
    year2: '2학년',
    year3: '3학년',
    year4: '4학년',
    yearGraduate: '대학원',
    yearExchange: '교환학생',
    profileGroup: '학생 구분',
    groupDomestic: '내국인',
    groupInternational: '외국인',
    profileNationality: '국적',
    profileMore: '나를 더 알려 주기',
    profileMoreHint: '채울수록 나에게 맞는 정보와 프로그램을 추천해요',
    profileInterests: '관심사',
    interestScholarships: '장학금',
    interestStudyAbroad: '교환학생·연수',
    interestCareers: '취업·인턴',
    interestCareersAbroad: '해외취업',
    interestStartups: '창업',
    interestCertificates: '자격증·어학시험',
    interestContests: '공모전·대회',
    interestVolunteering: '봉사활동',
    interestClubsAndEvents: '동아리·행사',
    interestCampusJobs: '교내 근로',
    interestGraduateSchool: '대학원 진학',
    interestAiAndDigital: 'AI·디지털',
    profileSpeaks: '할 수 있는 언어',
    profileLearns: '배우고 싶은 언어',
    profileNote: 'AI가 알아 두면 좋은 점 (이름이나 연락처는 빼고 적어 주세요)',
    profileNoteExample: '예: TOPIK 4급이고, 졸업 후 일본에서 일하고 싶어요',
    profileNoteUsed: '내 메모',
    pickHints: { department: '전공 검색', nationality: '나라 검색', entry_year: '연도 선택', languages_spoken: '언어 검색', languages_to_learn: '언어 검색' },
    pickMore: '더 추가',
    pickFull: (most) => `${most}개까지 골랐어요`,
    pickNothing: '찾는 항목이 없어요.',
    pickOwn: '직접 입력',
    pickOwnText: (text) => `‘${text}’ 직접 입력`,
    pickOwnHint: '전공 이름을 적어 주세요',
    pickRemove: (name) => `${name} 빼기`,
    profileSaved: '저장했어요',
    profileSaveFailed: '저장하지 못했어요. 잠시 후 다시 시도해 주세요.',
    profileLoadFailed: '프로필을 불러오지 못했어요.',
    enteredIn: (year) => `${year}학번`,
    basedOn: (details) => `${details} 기준`,
    openProfile: '프로필 열기',
    tellMore: {
      department: '전공을 알려주면 더 정확해요',
      entry_year: '입학년도를 알려주면 더 정확해요',
      year_of_study: '학년을 알려주면 더 정확해요',
      student_group: '내국인인지 외국인인지 알려주면 더 정확해요',
      nationality: '국적을 알려주면 더 정확해요',
      interests: '관심사를 알려주면 더 잘 추천해요',
      languages_spoken: '할 수 있는 언어를 알려주면 더 잘 추천해요',
      languages_to_learn: '배우고 싶은 언어를 알려주면 더 잘 추천해요',
    },
    tellMoreHint: '프로필에 저장하고 다시 찾아봐요.',
    tellMoreReply: '답장으로 알려주면 더 정확해요',
    earlierYears: '그 이전',
    saveDetail: '저장',
    profileChanged: '이 답변 뒤에 프로필이 바뀌었어요',
    askWithProfile: '바뀐 프로필로 다시 찾아보기',
    clearProfile: '프로필 지우기',
    confirmClearProfile: '정말 프로필을 지울까요?',
    greeting: (name) => `${name}님, `,
    developerMode: '개발자 모드',
    developerHint: '검색 과정, 토큰 사용량, 추적 기록을 함께 보여 줍니다. 끄면 질문과 답변만 보입니다.',
    // One per visit (pickHero). Each line here and its line in `en` say the same thing, so a language switch keeps it.
    heroTitles: [
      '부산외대, 무엇이 궁금하세요?',
      '학식? 장학금? 셔틀버스?',
      '부산외대 소식이 궁금해요?',
      '부산외대 정보, 찾아드릴게요',
      '캠퍼스 정보가 필요하세요?',
    ],
    intro: '오늘도 부산외대에서의 하루를 응원해요. 캠퍼스 생활, 무엇이든 물어보세요!',
    askLabel: '질문',
    askPlaceholder: '찾아볼 내용을 입력하세요.',
    followUp: '이어서 질문하기',
    askHint: 'Google Gemini가 질문을 처리해요. 학사 기록은 허용할 때만 전송해요. 채팅에 비밀번호나 개인정보를 입력하지 마세요.',
    hintToggle: '이용 안내',
    hintUnread: '안 읽음',
    send: '보내기',
    examplesLabel: '질문 예시',
    noticesTitle: '꼭 챙겨야 할 공지',
    calendarTitle: '학사일정',
    noticesLoading: '공지를 불러오는 중…',
    noticesChecking: '학교 게시판에서 중요한 공지를 고르는 중이에요…',
    noticesEmpty: '아직 고른 공지가 없어요.',
    noticesError: '공지를 불러오지 못했어요.',
    askNotice: '이 공지로 질문하기',
    noticeTabs: '공지 보기',
    tabTop: '추천 공지',
    tabSaved: '저장한 공지',
    tabSavedCount: '저장한 공지 {n}',
    filterNotices: '공지 필터',
    filterAll: '전체',
    filterMine: '나에게 맞는 공지',
    filterSoon: '곧 마감',
    filterOn: (name, count) => `${name} ${count}개`,
    filterOff: (name) => `${name} 필터 끄기`,
    filterNone: '이 조건에 맞는 공지가 없어요.',
    filterNoneMine: '지금은 나에게 딱 맞는 공지가 없어요.',
    filterNoProfile: '프로필을 채우면 나에게 맞는 공지를 골라 볼 수 있어요.',
    filterShowAll: '전체 보기',
    saveNotice: '저장',
    unsaveNotice: '저장 해제',
    unseenNotice: '새 공지',
    noticeForMe: '나에게 해당',
    noticeSuits: '관심 분야',
    savedEmpty: '저장한 공지가 없어요. 공지의 북마크를 눌러 저장해 보세요.',
    noticeClosed: '마감됨',
    noticeAttached: '질문에 첨부됨',
    removeNotice: '첨부한 공지 빼기',
    tooManyNotices: '공지는 한 번에 {n}개까지 첨부할 수 있어요. 하나를 빼고 다시 골라 주세요.',
    noticeGone: '표시된 공지가 BUFS 사이트에서 삭제됐어요. 그 공지를 빼고 다시 보내 주세요.',
    noticesGone: '표시된 공지 {count}개가 BUFS 사이트에서 삭제됐어요. 빼고 다시 보내 주세요.',
    noticeGoneTag: '사이트에서 삭제된 공지',
    noticeUnreachable: 'BUFS 사이트가 응답하지 않아 첨부한 공지를 읽지 못했어요. 잠시 후 다시 보내 주세요.',
    askAboutNotice: '이 공지에 대해 무엇이든 물어보세요',
    askAboutNotices: '이 공지들에 대해 무엇이든 물어보세요',
    turnNotice: '함께 보낸 공지',
    closesToday: '오늘 마감',
    closesTomorrow: '내일 마감',
    closesSoon: 'D-{n}',
    closesOn: '{date} 마감',
    closesTodayAt: '오늘 {time} 마감',
    closesTomorrowAt: '내일 {time} 마감',
    closesSoonAt: 'D-{n} · {time}',
    closesOnAt: '{date} {time} 마감',
    nextStep: '신청했다면 {when}까지: {what}',
    newPost: '새 공지',
    officialSites: 'BUFS 공식 사이트',
    siteWww: '대학 홈페이지',
    sitePortal: '학생포털',
    siteEclass: 'e-Class',
    siteSugang: '수강신청',
    siteLibrary: '중앙도서관',
    siteDorm: '기숙사',
    siteEnter: '입학안내',
    siteOia: '국제교류처(OIA)',
    stepsLabel: '진행한 단계',
    understanding: '질문의 요점을 파악하고 있어요…',
    goal: '검색 목표',
    checks: '확인할 내용',
    optional_context: '함께 확인되면 유용한 정보',
    constraints: '질문에 담긴 조건',
    unknowns: '아직 불분명한 점',
    plan: '검색 계획',
    starting: '검색을 준비하고 있어요…',
    working: '브라우저에서 작업 중',
    watchHint: '아래에서 검색 진행 상황을 확인할 수 있어요.',
    stop: '중지',
    result: '결과',
    partial: '일부만 확인했어요',
    clarify: '추가로 확인할 내용이 있어요',
    noAnswer: '(답변이 없습니다)',
    answerView: {
      newTab: '새 탭에서 열림', table: '표',
      images: { open: '이미지 크게 보기', source: '원본', close: '닫기', previous: '이전 이미지', next: '다음 이미지',
        zoom: '확대', fit: '화면에 맞추기', missing: '이미지를 불러올 수 없어요. 원본을 확인해 주세요.' },
    },
    // Under each finished answer: copy it as plain text, and ask the same question again for a fresh search.
    answerActions: {
      copy: '복사', copyLabel: '답변 복사', copied: '복사했어요', copyFailed: '복사하지 못했어요', links: '링크', imageSources: '이미지 원본',
      again: '다시 찾아보기', askedAgain: '다시 찾아본 질문',
    },
    stopped: (steps) => `중지했습니다. 로그 ${steps}줄까지 진행했습니다.`,
    notDone: {
      completed: '도우미가 작업을 끝내지 못했다고 보고했습니다.',
      timeout: '시간 제한에 도달해 답을 받지 못했습니다.',
      max_steps: '최대 단계 수에 도달해 답을 받지 못했습니다.',
    },
    worked: (time) => `${time} 동안 작업했습니다`,
    stats: ({ steps, time, input, cache, output, cost }) =>
      `단계 ${steps} · ${time} · 토큰 입력 ${input} (캐시 ${cache}), 출력 ${output} · 예상 비용 ${cost}`,
    disconnected: '서버와 연결할 수 없습니다.',
    failed: (message) => message,
    trace: {
      title: '추적',
      run: '실행',
      checks: '확인 항목',
      timeline: '타임라인',
      raw: '원본 JSON',
      search: '검색',
      read: '읽기',
      note: '메모',
      empty: '아직 기록이 없습니다.',
      loading: '불러오는 중…',
      failed: '추적 기록을 불러오지 못했습니다.',
      unavailable: '이 브라우저에서는 이 기록을 볼 수 없습니다.',
      retry: '다시 시도',
    },
  },
  en: {
    title: 'Browser assistant',
    recordDraft: 'Draft a follow-up…',
    recordQuestion: 'Ask about my records…',
    recordWaiting: 'Private · Send after lookup',
    recordReady: 'Private · Ask Gemini',
    recordEnded: 'Close the panel above to send in saved chat.',
    records: 'Check the student portal',
    portalGuide: 'Look in the student portal too',
    portalForm: 'Fill in the form together',
    eclass: 'Check e-Class',
    library: 'Check the library',
    university: 'Busan University of Foreign Studies',
    newQuestion: 'New question',
    newChat: 'New chat',
    recent: 'Recent chats',
    close: 'Close',
    noHistory: 'No conversations yet.',
    opening: 'Opening conversation…',
    deleteChat: 'Delete chat',
    deleteItem: 'Delete',
    confirmDeleteLabel: 'Delete this chat?',
    deleteFailed: 'Couldn’t delete the chat. Try again.',
    chatActions: 'Chat options',
    renameChat: 'Rename',
    renameLabel: 'Chat name',
    renameFailed: 'Couldn’t rename the chat. Try again.',
    pinChat: 'Pin',
    unpinChat: 'Unpin',
    pinFailed: 'Couldn’t change the pin. Try again.',
    recentPinned: 'Pinned',
    recentToday: 'Today',
    recentYesterday: 'Yesterday',
    recentWeek: 'Previous 7 days',
    recentMonth: 'Previous 30 days',
    recentOlder: 'Older',
    recentResults: 'Results',
    searchChats: 'Search chats',
    clearSearch: 'Clear search',
    noResults: 'No matching chats',
    deleteAll: 'Delete all chats',
    confirmDeleteAll: 'Delete all chats?',
    deleteAllFailed: 'Couldn’t delete the chats. Try again.',
    unavailable: 'This conversation isn’t available in this browser.',
    sending: 'Sending question…',
    retry: 'Retry',
    sendFailed: 'Delivery wasn’t confirmed. You can resend the same question without starting a duplicate search.',
    changed: 'Another tab continued this chat. Check the latest message before sending again.',
    reconnecting: 'Reconnecting to the saved search…',
    queued: 'Waiting for the previous search…',
    queuePlace: (position) => `Queue position ${position}`,
    queueFull: 'The search queue is full. Please try again shortly.',
    liveStats: (step, tokens, cost) => `Step ${step} · ${tokens} tokens\nEst. cost ${cost}`,
    inFlight: 'Awaiting response',
    incomplete: 'Reported usage only',
    updating: 'Add a detail to restart this search',
    superseded: 'Search restarted with your update.',
    interrupted: 'The server restarted and interrupted this search. Send your question again to retry.',
    stopFailed: 'Couldn’t confirm the stop request. Please try again.',
    darkTheme: 'Dark mode',
    interfaceLanguage: 'Interface language',
    menu: 'Menu',
    settings: 'Settings',
    profile: 'Profile',
    profileHint: 'Used to fit answers and recommendations to you and to mark the notices that suit you. Only this browser can open it, and your name is never sent to the AI.',
    profileName: 'Name or nickname',
    profileDepartment: 'Major',
    profileEntryYear: 'Entry year',
    profileYear: 'Year of study',
    year1: 'Year 1',
    year2: 'Year 2',
    year3: 'Year 3',
    year4: 'Year 4',
    yearGraduate: 'Graduate',
    yearExchange: 'Exchange',
    profileGroup: 'Student type',
    groupDomestic: 'Domestic',
    groupInternational: 'International',
    profileNationality: 'Nationality',
    profileMore: 'More about you',
    profileMoreHint: 'The more you add, the better the recommendations',
    profileInterests: 'Interests',
    interestScholarships: 'Scholarships',
    interestStudyAbroad: 'Study abroad',
    interestCareers: 'Jobs & internships',
    interestCareersAbroad: 'Jobs abroad',
    interestStartups: 'Startups',
    interestCertificates: 'Certificates & language tests',
    interestContests: 'Contests',
    interestVolunteering: 'Volunteering',
    interestClubsAndEvents: 'Clubs & events',
    interestCampusJobs: 'Campus jobs',
    interestGraduateSchool: 'Graduate school',
    interestAiAndDigital: 'AI & digital',
    profileSpeaks: 'Languages you speak',
    profileLearns: 'Languages you want to learn',
    profileNote: 'Anything else the AI should know (leave out names and contacts)',
    profileNoteExample: 'e.g. I have TOPIK 4 and want to work in Japan after graduating',
    profileNoteUsed: 'your note',
    pickHints: { department: 'Search majors', nationality: 'Search countries', entry_year: 'Choose a year', languages_spoken: 'Search languages', languages_to_learn: 'Search languages' },
    pickMore: 'Add more',
    pickFull: (most) => `That’s all ${most}`,
    pickNothing: 'Nothing matches.',
    pickOwn: 'Write it yourself',
    pickOwnText: (text) => `Use “${text}”`,
    pickOwnHint: 'Write the name of your major',
    pickRemove: (name) => `Remove ${name}`,
    profileSaved: 'Saved',
    profileSaveFailed: 'Could not save. Please try again shortly.',
    profileLoadFailed: 'Could not load your profile.',
    enteredIn: (year) => `entered ${year}`,
    basedOn: (details) => `Based on ${details}`,
    openProfile: 'Open profile',
    tellMore: {
      department: 'Add your major for a more exact answer',
      entry_year: 'Add your entry year for a more exact answer',
      year_of_study: 'Add your year of study for a more exact answer',
      student_group: 'Say if you are a domestic or international student for a more exact answer',
      nationality: 'Add your nationality for a more exact answer',
      interests: 'Add your interests for better recommendations',
      languages_spoken: 'Add the languages you speak for better recommendations',
      languages_to_learn: 'Add the languages you want to learn for better recommendations',
    },
    tellMoreHint: 'Saves to your profile and searches again.',
    tellMoreReply: 'Reply with this for a more exact answer',
    earlierYears: 'Earlier',
    saveDetail: 'Save',
    profileChanged: 'Your profile changed after this answer',
    askWithProfile: 'Search again with it',
    clearProfile: 'Clear profile',
    confirmClearProfile: 'Clear your profile?',
    greeting: (name) => `Hi ${name}! `,
    developerMode: 'Developer mode',
    developerHint: 'Shows the search process, token use and trace records. Off shows only your question and the answer.',
    heroTitles: [
      'Got a BUFS question?',
      'Meals? Scholarships? Buses?',
      'What’s new at BUFS?',
      'I’ll look up BUFS for you',
      'Need campus info?',
    ],
    intro: 'Here’s to another great day at BUFS. Ask me anything about campus life!',
    askLabel: 'Your question',
    askPlaceholder: 'What would you like to find?',
    followUp: 'Ask a follow-up',
    askHint: 'Google Gemini processes your question. You choose whether to share BUFS records. Leave passwords and personal details out of chat.',
    hintToggle: 'Usage note',
    hintUnread: 'Unread',
    send: 'Send',
    examplesLabel: 'Try a question',
    noticesTitle: 'Must-read notices',
    calendarTitle: 'Academic calendar',
    noticesLoading: 'Loading notices…',
    noticesChecking: 'Picking the important notices from the BUFS boards…',
    noticesEmpty: 'No notices picked yet.',
    noticesError: 'Couldn’t load the notices.',
    askNotice: 'Ask about this',
    noticeTabs: 'Notice views',
    tabTop: 'Top notices',
    tabSaved: 'Saved',
    tabSavedCount: 'Saved ({n})',
    filterNotices: 'Filter notices',
    filterAll: 'All',
    filterMine: 'Suits you',
    filterSoon: 'Closing soon',
    filterOn: (name, count) => `${name} · ${count}`,
    filterOff: (name) => `Turn off the ${name} filter`,
    filterNone: 'No notices match this filter.',
    filterNoneMine: 'No notice suits you in particular right now.',
    filterNoProfile: 'Fill in your profile to see the notices that suit you.',
    filterShowAll: 'Show all',
    saveNotice: 'Save',
    unsaveNotice: 'Unsave',
    unseenNotice: 'New',
    noticeForMe: 'For you',
    noticeSuits: 'Your interests',
    savedEmpty: 'No saved notices yet. Tap a notice’s bookmark to save it.',
    noticeClosed: 'Closed',
    noticeAttached: 'Attached',
    removeNotice: 'Remove the notice',
    tooManyNotices: 'You can attach up to {n} notices at a time. Remove one to add another.',
    noticeGone: 'The marked notice was removed from the BUFS site. Take it off and send again.',
    noticesGone: 'The {count} marked notices were removed from the BUFS site. Take them off and send again.',
    noticeGoneTag: 'Removed from the site',
    noticeUnreachable: 'The BUFS site didn’t answer, so the attached notice couldn’t be read. Please send again shortly.',
    askAboutNotice: 'Ask anything about this notice',
    askAboutNotices: 'Ask anything about these notices',
    turnNotice: 'Notice attached',
    closesToday: 'Closes today',
    closesTomorrow: 'Closes tomorrow',
    closesSoon: '{n} days left',
    closesOn: 'Closes {date}',
    closesTodayAt: 'Closes today at {time}',
    closesTomorrowAt: 'Closes tomorrow at {time}',
    closesSoonAt: '{n} days left · {time}',
    closesOnAt: 'Closes {date}, {time}',
    nextStep: 'If you applied, by {when}: {what}',
    newPost: 'New',
    officialSites: 'Official BUFS sites',
    siteWww: 'University home',
    sitePortal: 'Student portal',
    siteEclass: 'e-Class',
    siteSugang: 'Course registration',
    siteLibrary: 'Library',
    siteDorm: 'Dormitory',
    siteEnter: 'Admissions',
    siteOia: 'International Affairs (OIA)',
    stepsLabel: 'Steps taken',
    understanding: 'Understanding your question…',
    goal: 'Search goal',
    checks: 'What to verify',
    optional_context: 'Helpful if already available',
    constraints: 'Details you gave',
    unknowns: 'Still unclear',
    plan: 'Search plan',
    starting: 'Preparing the search…',
    working: 'Working in the browser',
    watchHint: 'You can follow the search here.',
    stop: 'Stop',
    result: 'Result',
    partial: 'Partial answer',
    clarify: 'A question for you',
    noAnswer: '(no answer)',
    answerView: {
      newTab: 'opens in a new tab', table: 'Table',
      images: { open: 'Enlarge image', source: 'Source', close: 'Close', previous: 'Previous image', next: 'Next image',
        zoom: 'Zoom in', fit: 'Fit to screen', missing: 'Image unavailable. Try the source link.' },
    },
    answerActions: {
      copy: 'Copy', copyLabel: 'Copy answer', copied: 'Copied', copyFailed: 'Couldn’t copy', links: 'Links', imageSources: 'Image sources',
      again: 'Research again', askedAgain: 'Asked again',
    },
    stopped: (steps) => `Stopped after ${steps} log ${steps === 1 ? 'line' : 'lines'}.`,
    notDone: {
      completed: 'The agent reported that it did not finish the task.',
      timeout: 'The time limit was reached before an answer.',
      max_steps: 'The step limit was reached before an answer.',
    },
    worked: (time) => `Worked for ${time}`,
    stats: ({ steps, time, input, cache, output, cost }) =>
      `${steps} ${steps === 1 ? 'step' : 'steps'} · ${time} · tokens ${input} in (${cache} cached), ${output} out · est. cost ${cost}`,
    disconnected: 'Could not reach the server.',
    failed: (message) => message,
    trace: {
      title: 'Trace',
      run: 'Run',
      checks: 'Checks',
      timeline: 'Timeline',
      raw: 'Raw JSON',
      search: 'Search',
      read: 'Read',
      note: 'Note',
      empty: 'No records yet.',
      loading: 'Loading…',
      failed: 'Could not load the trace.',
      unavailable: 'This record is not available in this browser.',
      retry: 'Retry',
    },
  },
};

/**
 * Wording for a student, for the few strings that describe the process or carry the server's own text. The rest of a
 * student's words are WORDS' own. Each key must exist in WORDS with the same type, or the override would never apply.
 */
const PLAIN = {
  ko: {
    queued: '앞선 질문을 먼저 살펴보고 있어요. 차례가 되면 바로 시작할게요',
    working: '학교 공식 사이트에서 찾아보고 있어요',
    noAnswer: '답변을 찾지 못했어요.',
    interrupted: '검색이 중단됐어요. 질문을 다시 보내 주세요.',
    stopped: () => '검색을 중지했어요.',
    failed: () => '문제가 생겨 답변을 가져오지 못했어요. 잠시 후 다시 질문해 주세요.',
    notDone: {
      completed: '답변을 끝까지 확인하지 못했어요. 아래 내용은 완전하지 않을 수 있어요.',
      timeout: '시간이 오래 걸려 검색을 마치지 못했어요. 질문을 더 구체적으로 다시 보내 주세요.',
      max_steps: '찾아볼 수 있는 범위 안에서 답을 확인하지 못했어요. 질문을 나누어 다시 보내 주세요.',
    },
  },
  en: {
    queued: 'Another question is being looked at first. Yours starts as soon as it’s your turn',
    working: 'Looking through the official sites',
    noAnswer: 'No answer was found.',
    interrupted: 'The search was interrupted. Please send your question again.',
    stopped: () => 'Search stopped.',
    failed: () => 'Something went wrong and no answer came back. Please try again in a moment.',
    notDone: {
      completed: 'This answer could not be fully checked, so it may be incomplete.',
      timeout: 'The search took too long to finish. Try a more specific question.',
      max_steps: 'No answer was found within the search limit. Try splitting your question.',
    },
  },
};

/** The four voices, made once, so a voice is the same object every time and `paintTurns` can tell a new one by identity. */
const VOICES = Object.fromEntries(Object.entries(WORDS).map(([lang, developer]) => [lang, { developer, student: { ...developer, ...PLAIN[lang] } }]));
for (const [lang, plain] of Object.entries(PLAIN)) {
  for (const [key, value] of Object.entries(plain)) {
    const same = key in WORDS[lang] && typeof WORDS[lang][key] === typeof value && (typeof value !== 'object' || Object.keys(WORDS[lang][key]).join() === Object.keys(value).join());
    console.assert(same, `PLAIN.${lang}.${key} does not match WORDS.${lang}.${key}`);
  }
}

/**
 * What a finished turn ended in. `ok` is the page's reading of the server's status and success flag.
 * @typedef {{kind: 'done', ok?: boolean, status: string, completion?: 'complete' | 'partial' | 'clarify', answer: string, seconds?: number}
 *  | {kind: 'error', message: string, seconds: number}
 *  | {kind: 'stopped' | 'superseded' | 'interrupted', seconds: number}} Result
 * A null result means this message is queued or running. Every result also carries `raw`, the terminal stream line as received.
 * @typedef {{objective: string, checks: string[], constraints: string[], unknowns: string[], plan: string[], optional_context?: string[],
 *   profile_used?: Record<string, string | number>, profile_missing?: string[]}} Goal `profile_used` holds the details as they were when the question was asked.
 * @typedef {{steps: number, max_steps: number, tokens: {input: number, output: number}, cost_usd: number, in_flight: number,
 *   usage_incomplete: boolean, limits: {max_seconds?: number, max_tokens?: number, max_usd?: number}}} Usage
 * @typedef {{task: string, goal: Goal | null, steps: string[], startedAt: number, createdAt: number | null, stepsOpen: boolean, traceOpen: boolean,
 *   usage: Usage | null, queuePosition?: number,
 *   messageId: string, runId: string, status: string, result: Result | null, retry: boolean,
 *   notices: {url: string, title: {ko: string, en: string}, board: {ko: string, en: string}}[]}} Turn
 * @typedef {'student' | 'developer'} Mode Who the page is drawn for. Student is the product; developer adds the process behind each answer.
 */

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

const store = {
  read(key, allowed) {
    try {
      const value = localStorage.getItem(`playground.${key}`);
      return allowed.includes(value) ? value : null;
    } catch {
      return null;
    }
  },
  readList(key, allowed) {
    try {
      return (localStorage.getItem(`playground.${key}`) ?? '').split(',').filter((value) => allowed.includes(value));
    } catch {
      return [];
    }
  },
  /** What `write` stored as JSON, or null when there is none or it does not parse. The caller checks its shape. */
  readJson(key) {
    try {
      return JSON.parse(localStorage.getItem(`playground.${key}`));
    } catch {
      return null;
    }
  },
  write(key, value) {
    try {
      localStorage.setItem(`playground.${key}`, value);
    } catch {}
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
  const ids = Object.keys(EXAMPLES);
  const shown = store.readList('examples', ids);
  const picked = [...shuffled(ids.filter((id) => !shown.includes(id))), ...shuffled(shown)].slice(0, 3);
  store.write('examples', picked.join(','));
  return picked;
}

/** A different welcome line on each visit: any but the one shown last time. Returns its index in `heroTitles`. */
function pickHero() {
  const ids = WORDS.ko.heroTitles.map((_, i) => String(i));
  const last = store.read('hero', ids);
  const choices = ids.filter((id) => id !== last);
  const pick = choices[Math.floor(Math.random() * choices.length)];
  store.write('hero', pick);
  return Number(pick);
}

/** @typedef {{name: string | null, department: string | null, entry_year: number | null, year_of_study: string | null, student_group: string | null, nationality: string | null}} Profile */
/** @type {Profile} */
const BLANK_PROFILE = { name: null, department: null, entry_year: null, year_of_study: null, student_group: null, nationality: null, interests: [], languages_spoken: [], languages_to_learn: [], note: null };

// A filter by board carries the board's Korean label, which is the same in either language.
const BOARD = 'board:';

/** The page's whole state. Everything on screen is drawn from it by `render`. */
const state = {
  lang: store.read('lang', ['ko', 'en']) ?? (navigator.language.startsWith('ko') ? 'ko' : 'en'),
  theme: store.read('theme', ['light', 'dark']) ?? 'light',
  /** @type {Mode} */
  mode: store.read('mode', ['student', 'developer']) ?? 'student',
  draft: '',
  hintOpen: false,
  hintSeen: store.read('hintSeen', ['1']) === '1',
  conversationId: null,
  opening: location.pathname.startsWith('/t/'),
  sending: false,
  sendingSlow: false,
  issue: '',
  /** @type {(keyof typeof EXAMPLES)[]} */
  examples: pickExamples(),
  hero: pickHero(),
  /** @type {{status: 'loading' | 'ready' | 'error', checking: boolean, items: NoticeItem[]}} */
  notices: { status: 'loading', checking: false, items: [] },
  /** Copies of the notices the next question carries, in the order they were attached, so they outlive a refresh of the panel. @type {NoticeItem[]} */
  attached: [],
  /** The attached notices the server last said are gone from the BUFS site, marked on their cards until taken off. @type {string[]} */
  goneNotices: [],
  /** The notices the student bookmarked, newest first. Copies, so they outlive the day's lineup; they live on this device only. @type {SavedNotice[]} */
  saved: readSaved(),
  /** Which list the notices panel shows. It lasts the browser tab's session. @type {'top' | 'saved'} */
  noticeTab: readNoticeTab(),
  noticeFilter: readNoticeFilter(),
  /** The keys of the notices whose deadlines the server still rechecks; null until it has answered. @type {Set<string> | null} */
  followed: null,
  /** Today's notices the student had not seen before this visit. It only grows while the page is open, so the dots stay until the next visit. @type {Set<string>} */
  unseen: new Set(),
  labels: new Map(), // by notice key: 'group' for one meant for this student, 'interest' for one close to what they want
  /** @type {Turn[]} */
  turns: [],
  /**
   * `saved` is the server's copy, null until one has loaded. `draft` is what the fields show.
   * `queued` counts the writes still on their way. `resend` holds the fields to send again even if they look unchanged.
   * @type {{saved: Profile | null, draft: Profile, queued: number, resend: Set<string>, status: '' | 'saved' | 'saveFailed' | 'loadFailed'}}
   */
  profile: { saved: null, draft: { ...BLANK_PROFILE }, queued: 0, resend: new Set(), status: '' },
};

/** The words for the current language and audience. */
const words = () => VOICES[state.lang][state.mode];
const lastTurn = () => state.turns.at(-1);
const isRunning = () => lastTurn()?.result === null;
/** 'home' before the first question, 'working' while the last turn runs, 'answer' once it has ended. */
const viewOf = () => state.opening ? 'opening' : !state.turns.length ? 'home' : isRunning() ? 'working' : 'answer';

// ───────────────────────────────────────────── the run

/** Reads newline-delimited JSON from a fetch body, one parsed object per line. */
async function* ndjson(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const lines = buffer.split('\n');
    buffer = done ? '' : lines.pop();
    for (const line of lines) if (line.trim()) yield JSON.parse(line);
    if (done) return;
  }
}

function resultOf(line) {
  if (!line) return null;
  if (line.type !== 'done') return { kind: line.type, message: line.message, seconds: line.seconds, raw: line };
  return {
    raw: line,
    kind: 'done',
    // Older conversations may contain just the answer. Leave its outcome neutral.
    ok: line.status == null ? line.success : line.status === 'completed' && line.success !== false,
    status: line.status ?? 'completed',
    completion: line.completion,
    answer: line.answer,
    seconds: line.seconds,
  };
}

const post = (path, data) => fetch(path, {
  method: 'POST',
  headers: { 'content-type': 'application/json', 'accept-language': state.lang },
  body: JSON.stringify(data),
});
const questionAt = () => location.pathname.split('/t/')[1];
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// This controller only detaches an observer. The Stop button makes a separate, authenticated request.
let observer;
async function follow(turn) {
  observer?.abort();
  const { signal } = (observer = new AbortController());
  let delay = 500;
  while (!signal.aborted && !turn.result) {
    try {
      const response = await fetch(`/api/runs/${turn.runId}/events?after=${turn.steps.length}`, { signal });
      if (response.status === 401 || response.status === 404) {
        state.issue = 'unavailable';
        state.opening = true;
        render();
        return;
      }
      if (!response.ok) throw new Error();
      for await (const line of ndjson(response.body)) {
        if (signal.aborted) return;
        if (state.issue === 'reconnecting') state.issue = '';
        delay = 500;
        if (line.type === 'goal') {
          turn.goal ??= line.goal;
        } else if (line.type === 'usage') {
          turn.usage = line;
        } else if (line.type === 'step') {
          if (line.seq === turn.steps.length + 1) turn.steps.push(line.text);
        } else if (line.type === 'running' || line.type === 'queued') {
          turn.status = line.type;
          turn.queuePosition = line.queue_position;
          if (line.started_at) turn.startedAt = line.started_at * 1000;
        } else {
          // A second tab may have replaced this search while this page was open.
          if (line.type === 'superseded' && !state.sending) return openQuestion();
          turn.result = resultOf(line);
          if ($('#recent-disclosure').open) loadRecent();
        }
        render();
      }
      if (!turn.result) throw new Error();
    } catch {
      if (signal.aborted) return;
      state.issue = 'reconnecting';
      render();
      await wait(delay);
      delay = Math.min(delay * 2, 5000);
    }
  }
}

/** `sent` is a question this page just sent; `again` that it was a Research-again tap, which sends no words from the composer. */
function showThread(thread, sent, again = false) {
  // A thread opened from a link or a reload is history, so its turns paint quietly instead of arriving.
  if (!sent && !turnNodes.length) paintedWords = null;
  state.conversationId = thread.conversation_id;
  clearSendingTimer();
  state.opening = state.sending = false;
  state.turns = thread.turns.map((item, i) => {
    // Preserve the object held by an expanded step log or trace.
    const turn = state.turns[i] ?? { stepsOpen: false, traceOpen: false };
    return Object.assign(turn, {
      // A saved link or restored thread never starts a connection.
      fresh: Boolean(sent && i === thread.turns.length - 1),
      messageId: item.message_id,
      runId: item.run_id,
      task: item.task,
      goal: item.goal ?? null,
      steps: item.steps,
      status: item.status,
      usage: item.usage ?? null,
      queuePosition: item.queue_position,
      startedAt: (item.started_at ?? item.created_at) * 1000,
      createdAt: item.created_at == null ? null : item.created_at * 1000,
      result: resultOf(item.result),
      notices: item.notices ?? [],
      retry: Boolean(item.retry),
    });
  });
  if (sent && !again) state.draft = '';
  render();
  if (!sent) {
    const index = state.turns.findIndex(turn => turn.messageId === thread.message_id);
    turnNodes[index]?.root.scrollIntoView({ block: 'start' });
  }
  if (isRunning()) follow(lastTurn());
}

async function openQuestion(sent = false, issue = '', again = false) {
  observer?.abort();
  state.issue = '';
  try {
    const response = await fetch(`/api/messages/${questionAt()}`, { cache: 'no-store' });
    if (response.ok) {
      const thread = await response.json();
      state.issue = issue;
      const display = () => showThread(thread, sent, again);
      if (sent && canAnimateSend()) {
        await finishHomeExit();
        flySent(display, again);
      } else {
        cancelHomeExit();
        display();
      }
      return;
    }
    state.issue = [401, 404].includes(response.status) ? 'unavailable' : 'disconnected';
  } catch {
    state.issue = 'disconnected';
  }
  cancelHomeExit();
  clearSendingTimer();
  state.opening = true;
  state.sending = false;
  if (sent && !again) state.draft = '';
  render();
}

// A lost acknowledgement must not turn a retry into a second agent execution.
// Retain the envelope only in this tab, only until the receipt arrives.
const pendingKey = () => 'playground.send.' + location.pathname;
let pending = null;
// The server keeps no more per question (MAX_NOTICES in server.py): each one is read into every step of the research.
const MAX_ATTACHED = 5;
function rememberPending(value) {
  pending = value;
  try {
    // The cards ride beside the envelope, not in it: the envelope is what the server is sent.
    if (value) {
      sessionStorage.setItem(pendingKey(), JSON.stringify(value));
      sessionStorage.setItem(pendingKey() + '.cards', JSON.stringify(state.attached));
    } else {
      sessionStorage.removeItem(pendingKey());
      sessionStorage.removeItem(pendingKey() + '.cards');
    }
  } catch {}
}

/** Sets the notices riding with the next question, and drops a message that was about a notice no longer among them. */
function attach(notices) {
  state.attached = notices;
  state.goneNotices = state.goneNotices.filter((key) => notices.some((notice) => notice.key === key));
  if (state.issue === 'noticeGone' && state.goneNotices.length === 0) state.issue = '';
  if (state.issue === 'tooManyNotices' && notices.length < MAX_ATTACHED) state.issue = '';
}

async function restore() {
  try { pending = JSON.parse(sessionStorage.getItem(pendingKey())); } catch {}
  if (pending) {
    state.opening = true;
    render();
    try {
      const response = await fetch(`/api/messages/${pending.message_id}`);
      if (response.ok) {
        const thread = await response.json();
        rememberPending(null);
        history.replaceState(null, '', `/t/${thread.message_id}`);
        showThread(thread, false);
        return;
      }
    } catch {}
    // A reload never submits a new prompt on its own. A Research-again envelope holds no words, so the draft stays as it is.
    state.draft = pending.task ?? state.draft;
    if (pending.notice_keys) {
      let cards = [];
      try { cards = JSON.parse(sessionStorage.getItem(pendingKey() + '.cards')) ?? []; } catch {}
      attach(pending.notice_keys.map((key) => cards.find((card) => card.key === key)).filter(Boolean));
    }
    state.issue = 'sendFailed';
    state.opening = Boolean(questionAt());
  }
  if (questionAt()) await openQuestion(false, state.issue);
  else render();
}

/**
 * Sends the composer's words as the next question. With `again` it asks the latest question once more for a fresh search:
 * the envelope then holds only `retry_of`, and the server takes the words and the notices from that turn.
 */
async function send(again = false) {
  const task = again ? '' : state.draft.trim();
  if ((!task && !again) || state.sending || state.opening || window.Portal.active()) return;
  if (again && !lastTurn()?.result) return;
  const parent_id = lastTurn()?.messageId ?? null;
  const noticeKeys = state.attached.map((notice) => notice.key);
  const content = again ? { retry_of: parent_id } : { task, ...(noticeKeys.length > 0 && { notice_keys: noticeKeys }) };
  const asked = ({ parent_id, task, retry_of, notice_keys }) => JSON.stringify([parent_id, task, retry_of, notice_keys]);
  if (!pending || asked(pending) !== asked({ parent_id, ...content })) {
    rememberPending({ message_id: crypto.randomUUID(), parent_id, max_steps: MAX_STEPS, ...content });
  }
  state.sending = true;
  state.sendingSlow = false;
  state.issue = '';
  clearSendingTimer();
  sendingTimer = setTimeout(() => {
    sendingTimer = 0;
    if (!state.sending) return;
    state.sendingSlow = true;
    render();
  }, 450);
  if (!again) pressSend();
  render();
  try {
    const response = await post('/api/messages', pending);
    if (response.status === 409 && questionAt()) {
      rememberPending(null);
      return openQuestion(false, 'changed');
    }
    if (response.status === 429) {
      state.issue = 'queueFull';
    } else if (response.status === 400 || response.status === 503) {
      const { reason, notice_keys } = await response.json().catch(() => ({}));
      if (reason === 'gone') state.goneNotices = notice_keys;
      state.issue = reason === 'gone' ? 'noticeGone' : reason === 'unreachable' ? 'noticeUnreachable' : 'sendFailed';
    } else if (!response.ok) {
      state.issue = [401, 404].includes(response.status) ? 'unavailable' : 'sendFailed';
    } else {
      const receipt = await response.json();
      rememberPending(null);
      if (!again) attach([]);
      if (app.dataset.task === '' && canAnimateSend()) startHomeExit();
      history.pushState(null, '', receipt.url);
      if ($('#recent-disclosure').open) loadRecent();
      return openQuestion(true, '', again);
    }
  } catch {
    state.issue = 'sendFailed';
  }
  clearSendingTimer();
  state.sending = false;
  render();
}

/** Runs `update` as a view transition of the given type (playground.css styles each type), or at once when motion is reduced. */
function smoothly(update, type) {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches || matchMedia('(forced-colors: active)').matches || !document.startViewTransition) return update();
  document.startViewTransition({ update, types: [type] });
}

/**
 * Draws the page for another audience. Every turn is rebuilt in the new voice through the path a language switch
 * takes, and the question the reader was looking at stays where it was on screen.
 */
function setMode(mode) {
  if (mode === state.mode) return;
  state.mode = mode;
  store.write('mode', mode);
  const barBottom = $('header.bar').getBoundingClientRect().bottom;
  const at = turnNodes.findIndex((nodes) => nodes.student.getBoundingClientRect().bottom > barBottom);
  const top = at < 0 ? 0 : turnNodes[at].student.getBoundingClientRect().top;
  smoothly(() => {
    render();
    if (at >= 0 && turnNodes[at]) window.scrollBy({ top: turnNodes[at].student.getBoundingClientRect().top - top, behavior: 'instant' });
  }, 'mode');
  if ($('#recent-disclosure').open) loadRecent();
}

const SEND_EASE = 'cubic-bezier(0.22, 1, 0.36, 1)';
const SEND_GLIDE = 'cubic-bezier(0.16, 1, 0.3, 1)';
const canAnimateSend = () =>
  typeof Element.prototype.animate === 'function'
  && !matchMedia('(prefers-reduced-motion: reduce)').matches
  && !matchMedia('(forced-colors: active)').matches;

let sendingTimer = 0;
let suppressArrivalScroll = false;
/** @type {Animation[]} */
let homeExitAnims = [];

function clearSendingTimer() {
  if (!sendingTimer) return;
  clearTimeout(sendingTimer);
  sendingTimer = 0;
  state.sendingSlow = false;
}

/** Dissolves the home welcome & examples upward while the thread snapshot fetches, keeping the sidebar and composer steady. */
function startHomeExit() {
  cancelHomeExit();
  const nodes = [...document.querySelectorAll('.hero, #closing-soon, .examples, #ask-hint')].filter(
    (node) => !node.hidden && !node.hasAttribute('data-empty') && !node.hasAttribute('data-dismissed'),
  );
  homeExitAnims = nodes.map((node) =>
    node.animate(
      [
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
        { opacity: 0, transform: 'translate3d(0, -10px, 0)' },
      ],
      { duration: 140, easing: 'cubic-bezier(0.4, 0, 1, 1)', fill: 'forwards' },
    ),
  );
}

async function finishHomeExit() {
  if (!homeExitAnims.length) return;
  await Promise.allSettled(homeExitAnims.map((anim) => anim.finished));
  cancelHomeExit();
}

function cancelHomeExit() {
  for (const anim of homeExitAnims.splice(0)) anim.cancel();
}

function pressSend() {
  submit.removeAttribute('data-pop');
  void submit.offsetWidth;
  submit.setAttribute('data-pop', '');
  submit.addEventListener('animationend', () => submit.removeAttribute('data-pop'), { once: true });
}

/**
 * Orchestrates the prompt-sent motion purely on the GPU compositor (transform + opacity) without full-viewport snapshots:
 * on Home -> Chat the composer glides smoothly into the bottom dock while the sent bubble rises cleanly into place; on
 * follow-ups the composer stays steady, prior turns glide up by the exact scroll delta, and the new bubble lifts in smoothly.
 */
function flySent(display, again = false) {
  const wasHome = app.dataset.task === '';
  const fromInput = input.getBoundingClientRect();
  const fromForm = form.getBoundingClientRect();
  const beforeScrollY = window.scrollY;

  // Suppress app.css's delayed dock/wait CSS rise animations so every piece moves once in lockstep.
  $('#dock').dataset.quiet = '';
  $('#wait').dataset.quiet = '';

  suppressArrivalScroll = true;
  try {
    display();
  } finally {
    suppressArrivalScroll = false;
  }

  const turnRoot = turnsEl.querySelector('.turn:last-child');
  const bubble = turnRoot?.querySelector('.student');
  const timeEl = turnRoot?.querySelector('.turn-time');
  const retryEl = turnRoot?.querySelector('.turn-again');
  const noticesEl = turnRoot?.querySelector('.turn-notices');

  if (turnRoot) turnRoot.scrollIntoView({ block: 'nearest', behavior: 'instant' });
  const deltaScroll = window.scrollY - beforeScrollY;
  const duration = again ? 320 : 380;

  // Measure final layout coordinates BEFORE applying any transforms so bubble + turns stay strictly monotonic.
  const toBubble = bubble?.getBoundingClientRect();
  const dockTop = $('#dock').getBoundingClientRect().top;

  if (deltaScroll !== 0) {
    turnsEl.animate(
      [{ transform: `translate3d(0, ${deltaScroll}px, 0)` }, { transform: 'translate3d(0, 0, 0)' }],
      { duration, easing: SEND_GLIDE },
    );
  }

  if (bubble && toBubble) {
    bubble.dataset.landing = '';
    const launchAnchorY = wasHome ? fromInput.top : Math.min(fromInput.top, dockTop + 8);
    const rise = again ? 22 : Math.max(24, Math.min(180, launchAnchorY - toBubble.top));
    const startScreenY = toBubble.top + rise;
    const dy = startScreenY - (toBubble.top + deltaScroll);
    const rawDx = fromInput.left - toBubble.left;
    const dx = again ? 0 : Math.max(-36, Math.min(0, rawDx * 0.1));

    bubble.style.transformOrigin = '100% 100%';
    const move = bubble.animate(
      [
        { transform: `translate3d(${dx}px, ${dy}px, 0) scale(${again ? 0.96 : 0.94})` },
        { transform: 'translate3d(0, 0, 0) scale(1)' },
      ],
      { duration, easing: SEND_GLIDE },
    );
    bubble.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 150, easing: SEND_EASE });
    move.finished.catch(() => {}).finally(() => {
      bubble.style.transformOrigin = '';
      bubble.dataset.quiet = '';
    });

    if (!again) {
      bubble.dataset.glint = '';
      const clearGlint = (event) => {
        if (event.animationName !== 'glint') return;
        bubble.removeAttribute('data-glint');
        bubble.removeEventListener('animationend', clearGlint);
      };
      bubble.addEventListener('animationend', clearGlint);
    }
  }

  for (const meta of [timeEl, retryEl, noticesEl]) {
    if (!meta || meta.hidden) continue;
    meta.dataset.quiet = '';
    meta.animate(
      [
        { opacity: 0, transform: 'translate3d(0, 8px, 0)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      ],
      { duration: 240, delay: 70, easing: SEND_EASE, fill: 'backwards' },
    );
  }

  if (wasHome) {
    const toForm = form.getBoundingClientRect();
    const formDy = Math.max(-260, Math.min(260, fromForm.bottom - toForm.bottom));
    if (Math.abs(formDy) > 4) {
      form.animate(
        [{ transform: `translate3d(0, ${formDy}px, 0)` }, { transform: 'translate3d(0, 0, 0)' }],
        { duration: 380, easing: SEND_GLIDE },
      );
      form.animate([{ opacity: 0.72 }, { opacity: 1 }], { duration: 180, easing: SEND_EASE });
    }
    for (const action of [$('#new-question'), $('#new-chat')]) {
      if (!action || action.hidden) continue;
      action.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, delay: 80, easing: SEND_EASE, fill: 'backwards' });
    }
  }

  const waitEl = $('#wait');
  if (waitEl && !waitEl.hidden) {
    waitEl.animate(
      [
        { opacity: 0, transform: 'translate3d(0, 10px, 0)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      ],
      { duration: 240, delay: wasHome ? 130 : 60, easing: SEND_EASE, fill: 'backwards' },
    );
  }
}

async function stop() {
  if (!isRunning()) return;
  const turn = lastTurn();
  $('#stop').disabled = true;
  try {
    const response = await post(`/api/runs/${turn.runId}/stop`, {});
    if (!response.ok) throw new Error();
    if (turn === lastTurn() && !turn.result) follow(turn);
  } catch {
    state.issue = 'stopFailed';
    render();
  } finally {
    $('#stop').disabled = false;
  }
}

/*
 * Recent chats. `recentChats` is the one list the menu is drawn from, in the server's order: pinned first, then newest.
 * A reload, a rename, a pin and a deletion each edit it and call `paintRecent`, which reconciles the rows in place by
 * conversation id. A row that stays is the same node, and a row that moves glides to its new place (FLIP), so a small
 * action never looks like a refresh.
 */

/** @typedef {{conversation_id: string, message_id: string, status: string, title: string, renamed: boolean, pinned: boolean, updated_at: number}} Chat */

/** @type {Chat[]} */
let recentChats = [];
let recentLoaded = false;
let recentSeq = 0;
// Chats whose DELETE is in flight, so a reload of the list does not bring a folding row back.
const deletingChats = new Set();
let deleteNoteTimer = 0;

const GROUP_WORDS = {
  pinned: 'recentPinned', today: 'recentToday', yesterday: 'recentYesterday', week: 'recentWeek', month: 'recentMonth', older: 'recentOlder', results: 'recentResults',
};
const chatById = (id) => recentChats.find((chat) => chat.conversation_id === id);
const recentQuery = () => $('#recent-search').value.trim();

/** The heading a chat sits under: Pinned, else the calendar day (local time) it was last active. */
function groupOf(chat, now = new Date()) {
  if (chat.pinned) return 'pinned';
  const day = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const days = Math.round((day(now) - day(new Date(chat.updated_at * 1000))) / DAY_MS);
  return days <= 0 ? 'today' : days === 1 ? 'yesterday' : days <= 7 ? 'week' : days <= 30 ? 'month' : 'older';
}

/** The list's two parts, made on the first paint: the groups, and the one line that says why there are none. */
function recentParts() {
  const list = $('#recent-list');
  if (!list.firstElementChild) list.replaceChildren(h('div', { className: 'recent-groups' }), h('p', { className: 'recent-message' }));
  return { groups: list.firstElementChild, message: list.lastElementChild };
}

/** Puts `nodes` in order under `parent`, moving only what is out of place, so a node that stays keeps its focus. */
function arrange(parent, nodes) {
  let next = parent.firstElementChild;
  for (const node of nodes) {
    if (node === next) next = next.nextElementSibling;
    else parent.insertBefore(node, next);
  }
}

function recentRow() {
  const more = h('button', { type: 'button', className: 'recent-more' }, icon('more'));
  more.setAttribute('aria-haspopup', 'menu');
  more.setAttribute('aria-expanded', 'false');
  return h('li', {}, h('div', { className: 'recent-row' }, h('a', {}, h('span', { className: 'recent-text' })), more));
}

function recentSection(key) {
  const section = h('section', { className: 'recent-group' }, h('h3'), h('ul'));
  section.dataset.group = key;
  return section;
}

function updateRow(li, chat, t) {
  li.dataset.id = chat.conversation_id;
  const link = li.querySelector('a');
  const href = `/t/${chat.message_id}`;
  if (link.getAttribute('href') !== href) link.setAttribute('href', href);
  setText(link.querySelector('.recent-text'), chat.title);
  // Right after a send the page has its new address before it knows the chat's id.
  if (chat.conversation_id === state.conversationId || href === location.pathname) link.setAttribute('aria-current', 'page');
  else link.removeAttribute('aria-current');
  const pin = link.querySelector('.recent-pin');
  if (chat.pinned && !pin) link.prepend(h('span', { className: 'recent-pin' }, icon('pushpin')));
  else if (!chat.pinned) pin?.remove();
  let dot = link.querySelector('.recent-running');
  if (['queued', 'running'].includes(chat.status)) {
    dot ??= link.appendChild(h('span', { className: 'recent-running' }));
    dot.title = chat.status === 'queued' ? t.queued : t.working;
  } else {
    dot?.remove();
  }
  const more = li.querySelector('.recent-more');
  more.setAttribute('aria-label', `${t.chatActions} · ${chat.title}`);
  more.title = t.chatActions;
}

/**
 * Draws `recentChats`. Rows and headings are measured first and last, and the ones that moved start where they were and
 * spring to where they are. A row that is new pops in; the first fill of the list plays nothing.
 */
function paintRecent() {
  const t = words();
  const { groups, message } = recentParts();
  const searching = recentQuery() !== '';
  const buckets = new Map();
  for (const chat of recentChats) {
    const key = searching ? 'results' : groupOf(chat);
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(chat);
  }
  const keys = Object.keys(GROUP_WORDS).filter((key) => buckets.has(key));

  const active = document.activeElement;
  const before = new Map([...groups.querySelectorAll('li:not([data-leaving]), h3')].map((node) => [node, node.getBoundingClientRect().top]));
  for (const node of before.keys()) node.getAnimations().forEach((animation) => animation.id === 'flip' && animation.cancel());

  const rows = new Map([...groups.querySelectorAll('li')].map((li) => [li.dataset.id, li]));
  const wanted = new Set(recentChats.map((chat) => chat.conversation_id));
  for (const [id, li] of rows) if (!wanted.has(id)) li.remove();
  const sections = new Map([...groups.children].map((section) => [section.dataset.group, section]));
  const placed = new Set();
  const ordered = keys.map((key) => {
    const section = sections.get(key) ?? recentSection(key);
    setText(section.firstElementChild, t[GROUP_WORDS[key]]);
    arrange(section.lastElementChild, buckets.get(key).map((chat) => {
      const li = rows.get(chat.conversation_id) ?? recentRow();
      updateRow(li, chat, t);
      placed.add(li);
      return li;
    }));
    return section;
  });
  for (const [key, section] of sections) if (!keys.includes(key)) section.remove();
  arrange(groups, ordered);
  if (active && active !== document.activeElement && groups.contains(active)) active.focus({ preventScroll: true });
  if (openRow && !openRow.isConnected) openRow = null;
  message.textContent = recentChats.length ? '' : searching ? t.noResults : t.noHistory;

  const glide = getComputedStyle(root).getPropertyValue('--spring-glide').trim();
  if (!glide || !before.size) return;
  for (const [node, top] of before) {
    if (!node.isConnected) continue;
    const dy = top - node.getBoundingClientRect().top;
    if (Math.abs(dy) > 1) node.animate({ translate: [`0 ${dy}px`, '0 0'] }, { duration: 420, easing: glide, id: 'flip' });
  }
  const bounce = getComputedStyle(root).getPropertyValue('--spring-bounce').trim();
  for (const li of placed) if (!before.has(li)) li.animate({ opacity: [0, 1], scale: [0.92, 1] }, { duration: 340, easing: bounce });
}

/** Replaces `recentChats` with the server's list, keeping a row that is folding away, where it was, until its request settles. */
function adoptRecent(fetched) {
  const next = [...fetched];
  recentChats.forEach((chat, at) => {
    if (deletingChats.has(chat.conversation_id) && !next.some((other) => other.conversation_id === chat.conversation_id)) next.splice(Math.min(at, next.length), 0, chat);
  });
  recentChats = next;
  recentLoaded = true;
}

/** Fills the recent chats in the menu while that section is open: when it opens, when a question is sent or answered, on a language switch and as the search box changes. */
async function loadRecent() {
  const t = words();
  const seq = ++recentSeq;
  const { groups, message } = recentParts();
  $('#recent-search').placeholder = t.searchChats;
  if (!recentLoaded && !groups.firstElementChild) message.textContent = t.opening;
  const query = recentQuery();
  try {
    const response = await fetch(`/api/conversations${query ? `?q=${encodeURIComponent(query)}` : ''}`, { cache: 'no-store' });
    if (!response.ok) throw new Error();
    const fetched = await response.json();
    if (seq !== recentSeq) return;
    adoptRecent(fetched);
    paintRecent();
  } catch {
    if (seq === recentSeq && !groups.firstElementChild) message.textContent = t.disconnected;
  }
}

function noteRecent(text) {
  const note = $('#recent-status');
  clearTimeout(deleteNoteTimer);
  note.textContent = text;
  if (text) deleteNoteTimer = setTimeout(() => { note.textContent = ''; }, 6000);
}

/**
 * Folds `item` (a whole chat from the server, or just the fields that changed) into the list and repaints it. A chat keeps
 * its place unless it is pinned or unpinned: the newest pin leads, and an unpinned chat goes back among the rest by its day.
 */
function mergeChat(item) {
  const at = recentChats.findIndex((chat) => chat.conversation_id === item.conversation_id);
  if (at < 0) return;
  const was = recentChats[at];
  const chat = { ...was, ...item };
  recentChats.splice(at, 1);
  if (chat.pinned === was.pinned) {
    recentChats.splice(at, 0, chat);
  } else if (chat.pinned) {
    recentChats.unshift(chat);
  } else {
    const to = recentChats.findIndex((other) => !other.pinned && other.updated_at <= chat.updated_at);
    recentChats.splice(to < 0 ? recentChats.length : to, 0, chat);
  }
  paintRecent();
}

/** The chat as the server now has it, or null when the request failed. */
const patchChat = (id, body) => fetch(`/api/conversations/${encodeURIComponent(id)}`, {
  method: 'PATCH',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
}).then((response) => (response.ok ? response.json() : null), () => null);

/** Pinning moves the row to its new group before the server answers, and moves it back if the server says no. */
async function togglePin(li) {
  const id = li.dataset.id;
  const chat = chatById(id);
  if (!chat) return;
  const pinned = !chat.pinned;
  mergeChat({ conversation_id: id, pinned });
  const item = await patchChat(id, { pinned });
  if (item) {
    mergeChat(item);
  } else {
    mergeChat({ conversation_id: id, pinned: !pinned });
    noteRecent(words().pinFailed);
  }
}

/** The row's title becomes a field of the same size. Enter or leaving it saves, Escape keeps the old name. */
function startRename(li) {
  const chat = chatById(li.dataset.id);
  const link = li.querySelector('a');
  if (!chat || li.querySelector('.recent-rename')) return;
  const field = h('input', { type: 'text', className: 'recent-rename', value: chat.title, maxLength: 80 });
  field.setAttribute('aria-label', words().renameLabel);
  field.enterKeyHint = 'done';
  field.autocomplete = 'off';
  link.hidden = true;
  link.after(field);
  field.focus();
  field.select();
  let finished = false;
  const finish = (save, refocus) => {
    if (finished) return;
    finished = true;
    const value = field.value;
    field.remove();
    link.hidden = false;
    if (refocus) link.focus({ preventScroll: true });
    if (save) renameChat(li, value);
  };
  field.addEventListener('keydown', (event) => {
    // Enter that commits an IME composition (Korean, Japanese, Chinese) is not a save.
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Enter') {
      event.preventDefault();
      finish(true, true);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      finish(false, true);
    }
  });
  field.addEventListener('blur', () => finish(true, false));
}

/** An empty name goes back to the chat's first question (the server answers with it). */
async function renameChat(li, value) {
  const id = li.dataset.id;
  const chat = chatById(id);
  const typed = value.trim();
  if (!chat || typed === chat.title || (!typed && !chat.renamed)) return;
  const title = typed.slice(0, 80);
  const before = { conversation_id: id, title: chat.title, renamed: chat.renamed };
  if (title) mergeChat({ conversation_id: id, title, renamed: true });
  const item = await patchChat(id, { title: title || null });
  if (item) {
    mergeChat(item);
  } else {
    mergeChat(before);
    noteRecent(words().renameFailed);
  }
}

/*
 * A chat's menu is one popover that opens beside the row's ⋯ button. Delete takes two taps: the first turns the item
 * into a red question, and the second deletes. The question goes back to the plain word on Escape, a tap elsewhere,
 * leaving the item, closing the menu, or after four seconds. Only one button is armed at a time, and the same goes for
 * "delete all chats" in the settings and "clear profile" in the profile.
 */
let armedDelete = null;
let menuRow = null;
let menuToggledOff = false;

function armDelete(button) {
  disarmDelete();
  armedDelete = { button, timer: setTimeout(disarmDelete, 4000) };
  button.toggleAttribute('data-armed', true);
}

function disarmDelete() {
  if (!armedDelete) return;
  const { button, timer } = armedDelete;
  armedDelete = null;
  clearTimeout(timer);
  button.removeAttribute('data-armed');
}

function openMenu(li) {
  const menu = $('#recent-menu');
  const more = li.querySelector('.recent-more');
  const chat = chatById(li.dataset.id);
  if (!chat) return;
  const t = words();
  menuRow = li;
  disarmDelete();
  for (const other of document.querySelectorAll('.recent-more[aria-expanded="true"]')) other.setAttribute('aria-expanded', 'false');
  setText($('#recent-pin-text'), chat.pinned ? t.unpinChat : t.pinChat);
  menu.showPopover();
  const anchor = more.getBoundingClientRect();
  const left = Math.max(8, Math.min(anchor.right - menu.offsetWidth, innerWidth - menu.offsetWidth - 8));
  const below = anchor.bottom + 4 + menu.offsetHeight <= innerHeight - 8;
  menu.style.left = `${left}px`;
  menu.style.top = `${below ? anchor.bottom + 4 : Math.max(8, anchor.top - 4 - menu.offsetHeight)}px`;
  menu.style.transformOrigin = `${anchor.right - left}px ${below ? '0' : '100%'}`;
  more.setAttribute('aria-expanded', 'true');
  menu.querySelector('[role="menuitem"]').focus();
}

function menuAct(act, button) {
  const li = menuRow;
  if (!li) return;
  if (act === 'delete' && button !== armedDelete?.button) {
    armDelete(button);
    return;
  }
  $('#recent-menu').hidePopover();
  li.querySelector('.recent-more').focus({ preventScroll: true });
  if (act === 'rename') startRename(li);
  else if (act === 'pin') togglePin(li);
  else deleteChat(li);
}

/** The row folds away while the request runs and leaves the list only once the server agrees, so a failure can spring it back. */
async function deleteChat(li) {
  const id = li.dataset.id;
  const open = state.conversationId === id || li.querySelector('a[aria-current]') !== null;
  const hadFocus = li.contains(document.activeElement);
  const links = [...$('#recent-list').querySelectorAll('li:not([data-leaving]) a')];
  const at = links.indexOf(li.querySelector('a'));
  const neighbour = links[at + 1] ?? links[at - 1];
  disarmDelete();
  noteRecent('');
  deletingChats.add(id);
  const request = fetch(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE', headers: { 'content-type': 'application/json' } })
    .then((response) => response.status === 204, () => false);
  li.dataset.leaving = '';
  li.inert = true;
  const folded = Promise.allSettled(li.getAnimations().map((animation) => animation.finished));
  const [, deleted] = await Promise.all([folded, request]);
  deletingChats.delete(id);
  if (!deleted) {
    if (li.isConnected) {
      li.inert = false;
      delete li.dataset.leaving;
      settleRow(li, 0);
      if (hadFocus) li.querySelector('.recent-more').focus({ preventScroll: true });
    } else {
      loadRecent();
    }
    noteRecent(words().deleteFailed);
    return;
  }
  recentChats = recentChats.filter((chat) => chat.conversation_id !== id);
  if (open) {
    rememberPending(null);
    location.assign('/');
    return;
  }
  paintRecent();
  if (hadFocus) (neighbour?.isConnected ? neighbour : $('#recent-disclosure > summary')).focus();
}

/** Every chat goes, including those the list does not show. The rows fold away together, and an open chat takes the page home. */
async function deleteAllChats() {
  disarmDelete();
  noteRecent('');
  const settings = $('#settings');
  if (settings.matches(':popover-open')) settings.hidePopover();
  const doomed = recentChats.map((chat) => chat.conversation_id);
  const rows = [...document.querySelectorAll('#recent-list li')];
  const sections = [...document.querySelectorAll('#recent-list .recent-group')];
  const open = location.pathname.startsWith('/t/');
  for (const id of doomed) deletingChats.add(id);
  const request = fetch('/api/conversations', { method: 'DELETE', headers: { 'content-type': 'application/json' } })
    .then((response) => response.status === 204, () => false);
  for (const node of [...rows, ...sections]) node.dataset.leaving = '';
  for (const li of rows) li.inert = true;
  const folded = Promise.allSettled(rows.flatMap((li) => li.getAnimations().map((animation) => animation.finished)));
  const [, deleted] = await Promise.all([folded, request]);
  for (const id of doomed) deletingChats.delete(id);
  if (!deleted) {
    for (const node of [...rows, ...sections]) delete node.dataset.leaving;
    for (const li of rows) li.inert = false;
    noteRecent(words().deleteAllFailed);
    return;
  }
  recentChats = [];
  if (open) {
    rememberPending(null);
    location.assign('/');
    return;
  }
  paintRecent();
}

/*
 * Swipe a row left with a finger or a pen and it follows, uncovering Pin and Delete behind it. Let go past 40% of the
 * buttons' width and they stay; swipe past 60% of the row and the chat is deleted; anything less snaps back. Every
 * release is a fast spring that starts at full speed. A mouse uses the ⋯ menu.
 */
const SWIPE_SLOP = 8;
const SWIPE_OPEN = 0.4;
const SWIPE_DELETE = 0.6;
let swipe = null;
let openRow = null;
let swipedAt = 0;
const rowOf = (li) => li.querySelector('.recent-row');
const rowShift = (row) => parseFloat(getComputedStyle(row).translate) || 0;

function swipeActions(li) {
  const t = words();
  let actions = li.querySelector('.recent-actions');
  if (!actions) {
    actions = h('div', { className: 'recent-actions' },
      h('button', { type: 'button', className: 'recent-act recent-act-pin' }),
      h('button', { type: 'button', className: 'recent-act recent-act-delete' }));
    actions.inert = true;
    li.prepend(actions);
  }
  const [pin, remove] = actions.children;
  setText(pin, chatById(li.dataset.id)?.pinned ? t.unpinChat : t.pinChat);
  setText(remove, t.deleteItem);
  remove.setAttribute('aria-label', t.deleteChat);
  return actions;
}

/** Moves the row to `target` px (0 closed, negative open) from wherever it is, on a quick spring that starts fast. */
function settleRow(li, target) {
  const row = rowOf(li);
  const from = rowShift(row);
  row.getAnimations().forEach((animation) => animation.cancel());
  row.style.translate = target ? `${target}px` : '';
  li.removeAttribute('data-full');
  li.toggleAttribute('data-open', target !== 0);
  delete li.dataset.swiping;
  const actions = li.querySelector('.recent-actions');
  if (actions) actions.inert = !target;
  if (target) openRow = li;
  else if (openRow === li) openRow = null;
  if (from !== target && matchMedia('(prefers-reduced-motion: no-preference)').matches) {
    row.animate({ translate: [`${from}px 0`, `${target}px 0`] }, { duration: 150, easing: target ? 'cubic-bezier(0.2, 0.9, 0.3, 1.12)' : 'cubic-bezier(0.2, 0.9, 0.3, 1)' });
  }
}

/** A full swipe: the row leaves the way it was heading, and the chat goes through the usual fold-away. */
function swipeDelete(li) {
  settleRow(li, -rowOf(li).offsetWidth);
  openRow = null;
  deleteChat(li);
}

function endSwipe(event, cancelled) {
  if (!swipe || event.pointerId !== swipe.id) return;
  const { li, active, width, reach, base, x, samples } = swipe;
  swipe = null;
  if (!active) return;
  swipedAt = performance.now();
  const [startedAt, startedX] = samples[0];
  const [endedAt, endedX] = samples.at(-1);
  const speed = endedAt > startedAt ? (endedX - startedX) / (endedAt - startedAt) : 0;
  if (cancelled) settleRow(li, base);
  else if (x <= -SWIPE_DELETE * width) swipeDelete(li);
  else if (x <= -SWIPE_OPEN * reach || (speed < -0.5 && x < -0.25 * reach)) settleRow(li, -reach);
  else settleRow(li, 0);
}

/** Arrow keys, Home and End move through a menu's items. */
function walkMenu(menu) {
  menu.addEventListener('keydown', (event) => {
    const items = [...menu.querySelectorAll('[role^="menuitem"]')];
    const at = items.indexOf(document.activeElement);
    const to = { ArrowDown: (at + 1) % items.length, ArrowUp: (at - 1 + items.length) % items.length, Home: 0, End: items.length - 1 }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    items[to].focus();
  });
}

function wireRecent() {
  const list = $('#recent-list');
  const menu = $('#recent-menu');
  const search = $('#recent-search');
  const clear = $('#recent-search-clear');
  let searchTimer = 0;
  const clearSearch = () => {
    search.value = '';
    clear.hidden = true;
    clearTimeout(searchTimer);
    loadRecent();
    search.focus();
  };

  let swallowTap = false;
  document.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.matches('.recent-more')) {
      if (menuToggledOff) menuToggledOff = false;
      else openMenu(button.closest('li'));
    } else if (button.dataset.recentAct) {
      menuAct(button.dataset.recentAct, button);
    } else if (button.matches('.recent-act-pin')) {
      const li = button.closest('li');
      settleRow(li, 0);
      togglePin(li);
    } else if (button.matches('.recent-act-delete')) {
      swipeDelete(button.closest('li'));
    } else if (button === clear) {
      clearSearch();
    } else if (button.id === 'delete-all') {
      if (button === armedDelete?.button) deleteAllChats();
      else armDelete(button);
    } else if (button.id === 'clear-profile') {
      if (button === armedDelete?.button) clearProfile();
      else armDelete(button);
    }
  });
  // A tap on the ⋯ of the row whose menu is open closes the menu; the light dismiss has already done it by the click.
  document.addEventListener('pointerdown', (event) => {
    menuToggledOff = menu.matches(':popover-open') && event.target.closest('.recent-more')?.closest('li') === menuRow;
    if (armedDelete && !armedDelete.button.contains(event.target)) disarmDelete();
    // As on iOS, a tap elsewhere in the list only closes a row swiped open: it does not also open the chat it lands on.
    swallowTap = Boolean(openRow && !openRow.contains(event.target) && event.target.closest('#recent-list'));
    if (openRow && !openRow.contains(event.target)) settleRow(openRow, 0);
  }, true);
  document.addEventListener('click', (event) => {
    if (!swallowTap) return;
    swallowTap = false;
    event.preventDefault();
    event.stopPropagation();
  }, true);
  document.addEventListener('keydown', (event) => event.key === 'Escape' && disarmDelete());
  document.addEventListener('focusout', (event) => event.target === armedDelete?.button && disarmDelete());
  $('#settings').addEventListener('toggle', (event) => event.newState === 'closed' && disarmDelete());

  menu.addEventListener('toggle', (event) => {
    if (event.newState !== 'closed') return;
    disarmDelete();
    menuRow?.querySelector('.recent-more')?.setAttribute('aria-expanded', 'false');
    menuRow = null;
  });
  walkMenu(menu);
  // The menu stands where its row was, so it closes once the row moves.
  $('#notice-panel').addEventListener('scroll', () => menu.matches(':popover-open') && menu.hidePopover(), { capture: true, passive: true });

  search.addEventListener('input', () => {
    clear.hidden = !search.value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadRecent, 200);
  });
  search.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !search.value) return;
    event.preventDefault();
    clearSearch();
  });

  list.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'mouse' || !event.isPrimary || event.target.closest('input, .recent-actions')) return;
    const row = event.target.closest('.recent-row');
    if (!row || row.parentElement.hasAttribute('data-leaving')) return;
    const base = rowShift(row);
    row.getAnimations().forEach((animation) => animation.cancel());
    row.style.translate = base ? `${base}px` : '';
    swipe = { li: row.parentElement, row, id: event.pointerId, x0: event.clientX, y0: event.clientY, base, x: base, active: false, samples: [[event.timeStamp, base]] };
  });
  list.addEventListener('pointermove', (event) => {
    if (!swipe || event.pointerId !== swipe.id) return;
    const dx = event.clientX - swipe.x0;
    const dy = event.clientY - swipe.y0;
    if (!swipe.active) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < SWIPE_SLOP) return;
      if (Math.abs(dy) > Math.abs(dx)) {
        swipe = null;
        return;
      }
      const actions = swipeActions(swipe.li);
      swipe.active = true;
      swipe.width = swipe.row.offsetWidth;
      swipe.reach = [...actions.children].reduce((sum, button) => sum + button.offsetWidth, 0);
      swipe.x0 += Math.sign(dx) * SWIPE_SLOP;
      if (openRow && openRow !== swipe.li) settleRow(openRow, 0);
      swipe.li.dataset.swiping = '';
      swipe.row.setPointerCapture(event.pointerId);
    }
    const moved = swipe.base + event.clientX - swipe.x0;
    swipe.x = moved > 0 ? moved * 0.25 : Math.max(moved, -swipe.width);
    swipe.row.style.translate = `${swipe.x}px 0`;
    swipe.li.toggleAttribute('data-full', swipe.x <= -SWIPE_DELETE * swipe.width);
    swipe.samples.push([event.timeStamp, swipe.x]);
    if (swipe.samples.length > 5) swipe.samples.shift();
  });
  list.addEventListener('pointerup', (event) => endSwipe(event, false));
  list.addEventListener('pointercancel', (event) => endSwipe(event, true));
  // A swipe's last touch is not a tap on the chat under it, and a tap on an open row closes it instead of opening the chat.
  list.addEventListener('click', (event) => {
    const row = event.target.closest('.recent-row');
    if (!row) return;
    const closing = openRow !== null && row === rowOf(openRow);
    if (!closing && performance.now() - swipedAt > 400) return;
    event.preventDefault();
    event.stopPropagation();
    if (closing) settleRow(openRow, 0);
  }, true);
}

// ───────────────────────────────────────────── drawing

const $ = (selector) => document.querySelector(selector);
const root = document.documentElement;
const app = $('#app');
const input = $('#ask-text');
const chatLimit = input.maxLength;
const form = $('#ask');
const submit = form.querySelector('button[type="submit"]');
const turnsEl = $('#turns');

const SVG = 'http://www.w3.org/2000/svg';
const icon = (name) => {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(SVG, 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
};

/** Every string goes in as a text node, so what a page or the model said never becomes markup. */
function h(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child != null));
  return node;
}

const setText = (node, text) => {
  if (node.textContent !== text) node.textContent = text;
};

function duration(lang, total) {
  const seconds = Math.round(total);
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (lang === 'ko') return minutes ? `${minutes}분 ${rest}초` : `${rest}초`;
  return minutes ? `${minutes}m ${rest}s` : `${rest}s`;
}

const clock = (ms) => {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
};

function paintWords(t) {
  for (const node of document.querySelectorAll('[data-t]')) setText(node, t[node.dataset.t]);
  setText($('.hero-title'), t.heroTitles[state.hero]);
  for (const node of document.querySelectorAll('[data-t-label]')) {
    const label = t[node.dataset.tLabel];
    node.setAttribute('aria-label', label);
    if (node.tagName === 'BUTTON') node.title = label;
  }
  for (const node of document.querySelectorAll('[data-t-alt]')) node.alt = t[node.dataset.tAlt];
  document.title = t.title;
}

function paintExamples() {
  const buttons = document.querySelectorAll('[data-example]');
  state.examples.forEach((id, i) => {
    const example = EXAMPLES[id];
    buttons[i].dataset.example = id;
    buttons[i].querySelector('use').setAttribute('href', `#${example.icon}`);
    setText(buttons[i].querySelector('span'), example[state.lang].label);
  });
}

/**
 * @typedef {{ko: string, en: string}} Both
 * @typedef {{day: string, closes_at: string | null, what: Both}} NextStep what someone who applied must still do, by that day and hour
 * @typedef {{key: string, url: string, board: Both, title: Both, posted: string, deadline: string | null, closes_at?: string | null, next_steps?: NextStep[]}} NoticeItem
 *   `closes_at` is the 'HH:MM' in Korea on the deadline day. Notices saved earlier, and an older server's, have neither it nor `next_steps`.
 * @typedef {NoticeItem & {saved_at: number}} SavedNotice
 */

const DAY_MS = 24 * 60 * 60 * 1000;
const SOON = 7; // days: a date this near is in the warning colour and in the closing-soon filter
const localDay = (iso) => {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
};

const monthDay = (iso) => localDay(iso).toLocaleDateString(state.lang === 'ko' ? 'ko-KR' : 'en-US', { month: 'short', day: 'numeric' });

/** The line at a notice's foot: closing soon in the warning colour, a later deadline, that it has closed, or that it is new. */
function noticeWhen(item, t) {
  if (item.deadline) {
    if (AcademicCalendar.passed(item.deadline, item.closes_at)) return { text: t.noticeClosed, soon: false, closed: true };
    const days = AcademicCalendar.daysUntil(item.deadline);
    const say = (name) => (item.closes_at ? t[`${name}At`].replace('{time}', item.closes_at) : t[name]);
    if (days === 0) return { text: say('closesToday'), soon: true };
    if (days === 1) return { text: say('closesTomorrow'), soon: true };
    if (days <= SOON) return { text: say('closesSoon').replace('{n}', days), soon: true };
    return { text: say('closesOn').replace('{date}', monthDay(item.deadline)), soon: false };
  }
  if (AcademicCalendar.daysUntil(item.posted) >= -2) return { text: t.newPost, soon: false };
  return null;
}

/** Which of these notices' dates are over. It changes when an hour passes, so it is part of what decides a repaint. */
const datesOver = (items) => items.map((item) => AcademicCalendar.noticeDates(item).map(({ day, time }) => AcademicCalendar.passed(day, time)));

function stepLine({ day, closes_at: time, what }, t) {
  const when = time ? `${monthDay(day)}${state.lang === 'en' ? ',' : ''} ${time}` : monthDay(day);
  const text = t.nextStep.replace('{when}', when).replace('{what}', () => what[state.lang]);
  return h('p', { className: 'notice-step', textContent: text });
}

let paintedNotices = '';
function paintNotices(t) {
  const notices = state.notices;
  const tab = state.noticeTab;
  const status =
    notices.status === 'loading' ? t.noticesLoading
    : notices.status === 'error' ? t.noticesError
    : notices.items.length ? ''
    : notices.checking ? t.noticesChecking
    : t.noticesEmpty;
  setText($('#notice-status'), status);
  $('#notice-status').hidden = !status || tab !== 'top';
  // Whole items, today's date in Korea and what is over, so an edit, a new day or a passed hour repaints a page left open.
  const painted = JSON.stringify([state.lang, AcademicCalendar.today(), notices.items, datesOver(notices.items)]);
  if (painted !== paintedNotices) {
    paintedNotices = painted;
    rebuildNotices(t);
  }
  paintSaved(t);
  const section = $('#notice-disclosure');
  section.dataset.tab = tab;
  for (const button of section.querySelectorAll('[data-notice-tab]')) button.setAttribute('aria-pressed', String(button.dataset.noticeTab === tab));
  const count = state.saved.length;
  setText($('#saved-tab'), count ? t.tabSavedCount.replace('{n}', count) : t.tabSaved);
  setText($('#saved-status'), t.savedEmpty);
  $('#saved-status').hidden = tab !== 'saved' || count > 0;
  // Attaching, bookmarking and the new dots only update the cards in place, so the cards never replay their arrival.
  const saved = new Set(state.saved.map((notice) => notice.key));
  const { keeps } = noticeFilter();
  const kept = new Set([...state.notices.items, ...state.saved].filter((item) => keeps(item, t)).map((item) => item.key));
  paintFilter(t, kept);
  for (const card of section.querySelectorAll('.notice-list > li:not([data-leaving])')) {
    const key = card.dataset.noticeCard;
    card.hidden = !kept.has(key);
    card.toggleAttribute('data-unseen', state.unseen.has(key));
    const mine = card.querySelector('.notice-mine');
    const suits = state.labels.get(key);
    mine.hidden = !suits;
    if (suits) {
      mine.dataset.label = suits;
      setText(mine, suits === 'group' ? t.noticeForMe : t.noticeSuits);
    }
    const attached = state.attached.some((notice) => notice.key === key);
    const ask = card.querySelector('.notice-ask');
    ask.setAttribute('aria-pressed', String(attached));
    ask.setAttribute('aria-disabled', String(!attached && state.attached.length >= MAX_ATTACHED));
    ask.querySelector('use').setAttribute('href', attached ? '#i-check' : '#i-plus');
    setText(ask.querySelector('.notice-ask-label'), attached ? t.noticeAttached : t.askNotice);
    const keep = card.querySelector('.notice-save');
    const marked = saved.has(key);
    const label = marked ? t.unsaveNotice : t.saveNotice;
    keep.setAttribute('aria-pressed', String(marked));
    keep.querySelector('use').setAttribute('href', marked ? '#i-bookmark-fill' : '#i-bookmark');
    if (keep.title !== label) {
      keep.title = label;
      keep.setAttribute('aria-label', label);
    }
  }
}

function buildNotice(item, t) {
  const lang = state.lang;
  const when = noticeWhen(item, t);
  const link = h('a', { className: 'notice-link', href: item.url, target: '_blank', rel: 'noopener noreferrer' }, h('span', { textContent: item.title[lang] }));
  link.append(icon('external'));
  const ask = h('button', { type: 'button', className: 'notice-ask' }, icon('plus'), h('span', { className: 'notice-ask-label' }));
  ask.dataset.noticeKey = item.key;
  const keep = h('button', { type: 'button', className: 'notice-save' }, icon('bookmark'));
  keep.dataset.saveKey = item.key;
  const dot = h('span', { className: 'notice-new' });
  dot.setAttribute('role', 'img');
  dot.setAttribute('aria-label', t.unseenNotice);
  const card = h(
    'li',
    {},
    h('p', { className: 'notice-meta' }, dot, h('span', { className: 'notice-category', textContent: item.board[lang] }), h('span', { className: 'notice-mine', hidden: true }), keep),
    h('h3', {}, link),
    ...(item.next_steps ?? []).filter((step) => !AcademicCalendar.passed(step.day, step.closes_at)).map((step) => stepLine(step, t)),
    h(
      'div',
      { className: 'notice-foot' },
      ask,
      when && h('span', { className: `notice-change${when.soon ? ' soon' : ''}${when.closed ? ' closed' : ''}` }, icon('calendar'), h('span', { textContent: when.text })),
    ),
  );
  card.dataset.noticeCard = item.key;
  return card;
}

function rebuildNotices(t) {
  $('#notice-list').replaceChildren(...state.notices.items.map((item) => buildNotice(item, t)));
}

/** The Saved list follows `state.saved` card by card: a new bookmark is added at the top, an unsaved one folds away, and the rest stay as they are. */
function paintSaved(t) {
  const list = $('#saved-list');
  const day = AcademicCalendar.today();
  const standing = new Map([...list.children].filter((card) => !card.hasAttribute('data-leaving')).map((card) => [card.dataset.noticeCard, card]));
  state.saved.forEach((item, i) => {
    const look = JSON.stringify([state.lang, day, item, datesOver([item])]);
    let card = standing.get(item.key);
    standing.delete(item.key);
    if (card?.dataset.look !== look) {
      const fresh = buildNotice(item, t);
      fresh.dataset.look = look;
      card?.replaceWith(fresh);
      card = fresh;
    }
    const here = [...list.children].filter((other) => !other.hasAttribute('data-leaving'))[i];
    if (here !== card) list.insertBefore(card, here ?? null);
  });
  for (const card of standing.values()) foldNotice(card);
}

/** An unsaved card folds to nothing and is dropped when its transitions end; the cards below slide up as it goes. */
function foldNotice(card) {
  if (card.contains(document.activeElement)) {
    const next = [card.nextElementSibling, card.previousElementSibling].find((other) => other && !other.hasAttribute('data-leaving'));
    (next?.querySelector('.notice-save') ?? $('[data-notice-tab="saved"]')).focus({ preventScroll: true });
  }
  card.dataset.leaving = '';
  card.inert = true;
  settled(card).then(() => card.remove());
}

/** What is stored is not trusted: an entry that is not a whole notice is dropped, so one bad value cannot break the panel. */
function readSaved() {
  const list = store.readJson('saved');
  const both = (value) => typeof value?.ko === 'string' && typeof value?.en === 'string';
  const day = (value) => /^\d{4}-\d{2}-\d{2}$/.test(value);
  const whole = (n) => typeof n?.key === 'string' && /^https?:\/\//.test(n.url) && both(n.title) && both(n.board) && day(n.posted)
    && (n.deadline === null || day(n.deadline)) && Number.isFinite(n.saved_at);
  const hour = (value) => value === null || /^(([01]\d|2[0-3]):[0-5]\d|24:00)$/.test(value);
  // The hour and the later dates came after the first saved notices. A wrong one costs only itself, never the entry.
  const sound = ({ closes_at, next_steps, ...notice }) => {
    if (hour(closes_at)) notice.closes_at = closes_at;
    if (Array.isArray(next_steps)) {
      notice.next_steps = next_steps
        .filter((step) => day(step?.day) && both(step.what))
        .slice(0, 3)
        .map((step) => ({ ...step, closes_at: hour(step.closes_at) ? step.closes_at : null }));
    }
    return notice;
  };
  return Array.isArray(list) ? list.filter(whole).map(sound).sort((a, b) => b.saved_at - a.saved_at) : [];
}

const writeSaved = () => store.write('saved', JSON.stringify(state.saved));

/** Bookmarks, or removes the bookmark of, a notice. The list is read again first, so a second tab's change is not overwritten. */
function toggleSaved(button) {
  const key = button.dataset.saveKey;
  state.saved = readSaved();
  const item = state.notices.items.find((notice) => notice.key === key);
  const kept = state.saved.some((notice) => notice.key === key);
  if (kept) state.saved = state.saved.filter((notice) => notice.key !== key);
  else if (item) state.saved = [{ ...structuredClone(item), deadline: item.deadline ?? null, saved_at: Date.now() }, ...state.saved].slice(0, 100);
  writeSaved();
  paintNotices(words());
  paintDates();
  button.toggleAttribute('data-pop', !kept && item !== undefined);
}

/** A notice that the server still follows, on the panel or standing by, shows today's wording and deadline in the Saved list too. */
function refreshSaved(followed) {
  let changed = false;
  state.saved = readSaved(); // another tab may have saved or removed one since
  state.saved = state.saved.map((kept) => {
    const live = followed.find((notice) => notice.key === kept.key);
    if (!live) return kept;
    const fresh = { ...kept, url: live.url, title: live.title, board: live.board, posted: live.posted, deadline: live.deadline ?? null, closes_at: live.closes_at, next_steps: live.next_steps };
    changed ||= JSON.stringify(fresh) !== JSON.stringify(kept);
    return fresh;
  });
  if (changed) writeSaved();
}

function readNoticeTab() {
  try {
    return sessionStorage.getItem('playground.noticeTab') === 'saved' ? 'saved' : 'top';
  } catch {
    return 'top';
  }
}

/** Scrolls the menu back to a section's heading if it has gone past it. */
function backToHeading(section) {
  const menu = $('#notice-panel');
  if (menu.scrollTop > section.offsetTop) menu.scrollTop = section.offsetTop;
}

/** Another tab or filter starts at its top. A narrow screen scrolls the section, a wide one the whole menu. */
function showNoticesTop() {
  $('#notice-disclosure .notice-body').scrollTop = 0;
  backToHeading($('#notice-disclosure'));
}

function setNoticeTab(tab) {
  if (tab === state.noticeTab) return;
  state.noticeTab = tab;
  try {
    sessionStorage.setItem('playground.noticeTab', tab);
  } catch {}
  paintNotices(words());
  showNoticesTop();
  watchSeen();
}

/** The filter narrows both lists. */
const NOTICE_FILTERS = {
  all: { name: (t) => t.filterAll, keeps: () => true },
  mine: { name: (t) => t.filterMine, keeps: (item) => state.labels.has(item.key) },
  soon: { name: (t) => t.filterSoon, keeps: (item) => AcademicCalendar.noticeDates(item).some(({ day, time }) => AcademicCalendar.daysUntil(day) <= SOON && !AcademicCalendar.passed(day, time)) },
};

function noticeFilter(id = state.noticeFilter) {
  if (Object.hasOwn(NOTICE_FILTERS, id)) return NOTICE_FILTERS[id];
  const board = id.slice(BOARD.length);
  const from = (item) => item.board.ko === board;
  return { name: () => [...state.notices.items, ...state.saved].find(from)?.board[state.lang] ?? board, keeps: from };
}

function readNoticeFilter() {
  let id = null;
  try {
    id = sessionStorage.getItem('playground.noticeFilter');
  } catch {}
  return id === 'mine' || id === 'soon' || id?.startsWith(BOARD) ? id : 'all';
}

function setNoticeFilter(id) {
  if (id === state.noticeFilter) return;
  state.noticeFilter = id;
  try {
    sessionStorage.setItem('playground.noticeFilter', id);
  } catch {}
  // Cards that come back from here on fade in. Without this they would replay the arrival of a freshly loaded page.
  $('#notice-disclosure').dataset.filtered = '';
  paintNotices(words());
  showNoticesTop();
  watchSeen();
}

const listedNotices = () => (state.noticeTab === 'saved' ? state.saved : state.notices.items);

function paintFilter(t, kept) {
  const id = state.noticeFilter;
  const name = noticeFilter().name(t);
  const listed = listedNotices();
  const count = listed.filter((item) => kept.has(item.key)).length;
  const open = $('#notice-filter');
  const label = id === 'all' ? t.filterNotices : `${t.filterNotices}: ${name}`;
  open.title = t.filterNotices;
  open.setAttribute('aria-label', label);
  open.toggleAttribute('data-on', id !== 'all');
  const on = $('#notice-filter-on');
  on.hidden = id === 'all';
  setText(on.firstElementChild, t.filterOn(name, count));
  on.setAttribute('aria-label', `${t.filterOn(name, count)}. ${t.filterOff(name)}`);
  const none = $('#notice-none');
  none.hidden = !listed.length || count > 0;
  const { saved } = state.profile;
  const noProfile = id === 'mine' && saved !== null && factsKey(saved) === factsKey(BLANK_PROFILE);
  setText(none.firstElementChild, none.hidden ? '' : noProfile ? t.filterNoProfile : id === 'mine' ? t.filterNoneMine : t.filterNone);
  setText($('#notice-none-act'), noProfile ? t.openProfile : t.filterShowAll);
  $('#notice-none-act').dataset.act = noProfile ? 'profile' : 'all';
}

/** The menu lists the filters with how many notices of the open list each one keeps, then the boards that list has. */
function fillFilterMenu() {
  const t = words();
  const listed = listedNotices();
  const boards = new Set(listed.map((item) => BOARD + item.board.ko));
  if (state.noticeFilter.startsWith(BOARD)) boards.add(state.noticeFilter);
  const choice = (id) => {
    const { name, keeps } = noticeFilter(id);
    const button = h('button', { type: 'button' }, icon('check'), h('span', { className: 'filter-name' }, name(t)), h('span', { className: 'filter-count' }, String(listed.filter((item) => keeps(item, t)).length)));
    button.dataset.filter = id;
    button.setAttribute('role', 'menuitemradio');
    button.setAttribute('aria-checked', String(id === state.noticeFilter));
    return button;
  };
  const line = h('div', { className: 'filter-line' });
  line.setAttribute('role', 'separator');
  $('#notice-filter-menu').replaceChildren(...Object.keys(NOTICE_FILTERS).map(choice), ...(boards.size ? [line] : []), ...[...boards].map(choice));
}

function wireNoticeFilter() {
  const open = $('#notice-filter');
  const menu = $('#notice-filter-menu');
  const clear = () => {
    setNoticeFilter('all');
    open.focus({ preventScroll: true });
  };
  // This runs before the browser opens the menu, on whichever side of the button has more room.
  open.addEventListener('click', () => {
    if (menu.matches(':popover-open')) return;
    fillFilterMenu();
    const at = open.getBoundingClientRect();
    const below = at.top + at.bottom < innerHeight;
    menu.style.right = `${Math.max(8, document.documentElement.clientWidth - at.right)}px`;
    menu.style.top = below ? `${at.bottom + 4}px` : 'auto';
    menu.style.bottom = below ? 'auto' : `${innerHeight - at.top + 4}px`;
    menu.style.maxHeight = `${(below ? innerHeight - at.bottom : at.top) - 12}px`;
    menu.style.transformOrigin = `100% ${below ? '0' : '100%'}`;
  });
  menu.addEventListener('toggle', (event) => event.newState === 'open' && menu.querySelector('[aria-checked="true"]')?.focus());
  menu.addEventListener('click', (event) => {
    const id = event.target.closest('button')?.dataset.filter;
    if (!id) return;
    menu.hidePopover();
    setNoticeFilter(id);
  });
  walkMenu(menu);
  $('#notice-filter-on').addEventListener('click', clear);
  $('#notice-none-act').addEventListener('click', (event) => (event.currentTarget.dataset.act === 'profile' ? openProfile() : clear()));
}

/**
 * What is new: the keys of the notices the student has seen, each with the time. There are none on a first visit, when
 * nothing counts as new. A notice that is not among them gets a dot, and the dot stays for the whole visit.
 */
function readSeen() {
  const seen = store.readJson('seen');
  return seen && typeof seen === 'object' && !Array.isArray(seen) ? seen : null;
}

function noteUnseen() {
  const seen = readSeen();
  if (!seen) return;
  for (const { key } of state.notices.items) if (!Object.hasOwn(seen, key)) state.unseen.add(key);
}

function markSeen() {
  const before = readSeen();
  const seen = before ?? {};
  // A notice the filter hides has not been seen. On a first visit nothing counts as new, hidden or not.
  const { keeps } = noticeFilter();
  const shown = before ? state.notices.items.filter((notice) => keeps(notice, words())) : state.notices.items;
  const fresh = shown.map((notice) => notice.key).filter((key) => !Object.hasOwn(seen, key));
  if (!fresh.length) return;
  const now = Date.now();
  for (const key of fresh) seen[key] = now;
  const newest = Object.entries(seen).sort((a, b) => b[1] - a[1]).slice(0, 300);
  store.write('seen', JSON.stringify(Object.fromEntries(newest)));
}

let seenTimer = 0;
let looked = false;
const lookingAtNotices = () => $('#notice-disclosure').open && state.noticeTab === 'top' && document.visibilityState === 'visible';

/** Today's notices count as seen once the panel has been in front of the student for a few seconds, or when they leave having looked. */
function watchSeen() {
  if (!state.notices.items.length || !lookingAtNotices()) return;
  looked = true;
  seenTimer ||= setTimeout(() => {
    seenTimer = 0;
    if (lookingAtNotices()) markSeen();
  }, 5000);
}

$('#notice-disclosure').addEventListener('click', (event) => {
  const button = event.target.closest('button');
  if (button?.dataset.noticeTab) setNoticeTab(button.dataset.noticeTab);
  else if (button?.dataset.saveKey !== undefined) toggleSaved(button);
});
$('#notice-disclosure').addEventListener('toggle', watchSeen);
addEventListener('pagehide', () => looked && markSeen());
document.addEventListener('visibilitychange', () => document.visibilityState === 'hidden' && looked && markSeen());

async function loadNotices() {
  let checking = false;
  try {
    const response = await fetch('/api/notices', { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    state.notices = { status: 'ready', checking: data.checking, items: data.items };
    checking = data.checking;
    noteUnseen();
    const followed = [...data.items, ...(data.standby ?? [])];
    state.followed = new Set(followed.map((notice) => notice.key));
    refreshSaved(followed);
  } catch {
    state.notices = { ...state.notices, status: 'error' };
    state.followed ??= new Set();
  }
  render();
  watchSeen();
  loadLabels();
  // While the server is picking, look again shortly; otherwise every 10 minutes, so a page left open sees edits and closings.
  setTimeout(loadNotices, checking ? 20_000 : 600_000);
}

let labelsAsked = 0;

/**
 * Asks which notices are for a group the student is in or close to their interests, once both the notices and the profile are here. The list and its
 * order stay the same for everyone; this only marks cards. The server remembers its answers, so asking again is free.
 */
async function loadLabels() {
  const { saved } = state.profile;
  if (!saved || state.notices.status !== 'ready' || state.notices.checking) return;
  const asked = ++labelsAsked;
  let labels = {};
  if (factsKey(saved) !== factsKey(BLANK_PROFILE)) {
    try {
      const response = await fetch('/api/notices/mine', { cache: 'no-store' });
      if (!response.ok) return;
      labels = (await response.json()).labels ?? {};
    } catch {
      return;
    }
  }
  if (asked !== labelsAsked) return;
  state.labels = new Map(Object.entries(labels));
  render();
}

/** Fades out a retiring wait bar smoothly on the compositor while `#wait` hides immediately for layout and tests. */
function fadeOutWait(waitEl) {
  const rect = waitEl.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const ghost = waitEl.cloneNode(true);
  ghost.removeAttribute('id');
  ghost.className = 'wait-ghost';
  ghost.setAttribute('aria-hidden', 'true');
  ghost.inert = true;
  for (const node of ghost.querySelectorAll('[id]')) node.removeAttribute('id');
  ghost.style.left = `${rect.left}px`;
  ghost.style.top = `${rect.top}px`;
  ghost.style.width = `${rect.width}px`;
  document.body.append(ghost);
  const anim = ghost.animate(
    [
      { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      { opacity: 0, transform: 'translate3d(0, 8px, 0)' },
    ],
    { duration: 200, easing: 'cubic-bezier(0.4, 0, 1, 1)', fill: 'forwards' },
  );
  anim.finished.catch(() => {}).finally(() => ghost.remove());
}

function paintFrame(view) {
  root.lang = state.lang;
  root.dataset.theme = state.theme;
  root.dataset.mode = state.mode;
  $('meta[name="theme-color"]').content = state.theme === 'dark' ? '#20211e' : '#ffffff';
  $('#theme-switch').setAttribute('aria-checked', String(state.theme === 'dark'));
  $('#developer-switch').setAttribute('aria-checked', String(state.mode === 'developer'));
  for (const button of document.querySelectorAll('[data-lang]')) {
    button.setAttribute('aria-pressed', String(button.dataset.lang === state.lang));
  }
  $('#new-question').hidden = view === 'home';
  $('#new-chat').hidden = view === 'home';
  app.dataset.task = view === 'home' ? '' : 'run';
  for (const node of document.querySelectorAll('[data-home]')) node.hidden = view !== 'home';
  $('#thread').hidden = view === 'home';
  const waitEl = $('#wait');
  if (!waitEl.hidden && view !== 'working' && view !== 'home' && canAnimateSend()) fadeOutWait(waitEl);
  waitEl.hidden = view !== 'working';
  form.hidden = view === 'opening';
  $('#dock nav').hidden = view === 'opening';
}

/** Resolves once every transition running on the card has ended or been replaced. With motion off there are none, so it resolves at once. */
const settled = (card) => Promise.allSettled(card.getAnimations().map((animation) => animation.finished));

function buildAttachment(key) {
  const card = h(
    'div',
    { className: 'ask-notice' },
    h('span', { className: 'ask-notice-tile' }, icon('notices')),
    h('span', { className: 'ask-notice-text' }, h('span', { className: 'ask-notice-board' }), h('span', { className: 'ask-notice-title' })),
    h('button', { type: 'button', className: 'ask-notice-remove' }, icon('close')),
  );
  card.dataset.cardKey = key;
  card.querySelector('button').dataset.removeNotice = key;
  return card;
}

/**
 * Brings the attachment row in line with `state.attached` without redrawing it. A new notice's card is appended and springs in,
 * a cleared one folds away and is dropped when its transitions end, and the cards that stay are only relabelled.
 */
function paintAttached(t) {
  const row = $('#ask-notices');
  const standing = new Map([...row.querySelectorAll('.ask-notice:not([data-leaving])')].map((card) => [card.dataset.cardKey, card]));
  let newest = null;
  let firstGone = null;
  for (const { key, board, title } of state.attached) {
    let card = standing.get(key);
    if (card) {
      standing.delete(key);
    } else {
      card = newest = buildAttachment(key);
      row.append(card);
    }
    const gone = state.goneNotices.includes(key);
    if (gone && !card.hasAttribute('data-gone')) firstGone ??= card;
    card.toggleAttribute('data-gone', gone);
    setText(card.querySelector('.ask-notice-board'), gone ? t.noticeGoneTag : board[state.lang]);
    setText(card.querySelector('.ask-notice-title'), title[state.lang]);
    const remove = card.querySelector('.ask-notice-remove');
    const label = `${t.removeNotice}: ${title[state.lang]}`;
    if (remove.title !== label) {
      remove.title = label;
      remove.setAttribute('aria-label', label);
    }
  }
  for (const card of standing.values()) {
    card.dataset.leaving = '';
    settled(card).then(() => card.remove());
  }
  row.toggleAttribute('data-empty', state.attached.length === 0);
  // The new card is still narrow when it is appended, so the row scrolls to it once it has its full width.
  if (newest) settled(newest).then(() => row.scrollWidth > row.clientWidth && row.scrollTo({ left: row.scrollWidth, behavior: 'smooth' }));
  // The row scrolls sideways, so the first card the student must take off is brought into sight, by its start: the row
  // snaps to card starts and would pull any other position away.
  const box = row.getBoundingClientRect(), card = firstGone?.getBoundingClientRect();
  if (card && (card.left < box.left || card.right > box.right)) firstGone.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'start' });
}

function paintComposer(t, view) {
  const records = window.Portal.composer();
  const label = records ? (records.ready ? records.question ?? t.recordQuestion : t.recordDraft)
    : view === 'home' ? t.askLabel : view === 'working' ? t.updating : t.followUp;
  setText($('#ask-label'), label);
  const info = records ? (records.ready ? t.recordReady : t.recordWaiting)
    : window.Portal.active() ? t.recordEnded : '';
  setText($('#ask-info'), info);
  $('#ask-info').parentElement.hidden = !info;
  form.toggleAttribute('data-private', !!records);
  // The dock is already in use when a portal takes over. Skip its entrance animation.
  if (records) $('#dock').dataset.quiet = '';
  input.maxLength = records ? records.limit ?? 500 : chatLimit;
  if (records) input.spellcheck = false;
  else input.removeAttribute('spellcheck');
  const count = state.attached.length;
  input.placeholder = records ? label : count > 1 ? t.askAboutNotices : count ? t.askAboutNotice : view === 'home' ? t.askPlaceholder : label;
  if (!records) paintAttached(t);
  const draft = (records ?? state).draft;
  if (input.value !== draft) input.value = draft;
  input.readOnly = state.sending;
  submit.disabled = state.sending || !draft.trim() || (window.Portal.active() && !records?.ready);
  form.setAttribute('aria-busy', String(state.sending));
  const note = state.issue || (state.opening ? 'opening' : state.sending && state.sendingSlow ? 'sending' : '');
  $('#message-status').hidden = !note;
  const words = note === 'noticeGone' && state.goneNotices.length > 1 ? t.noticesGone : t[note];
  setText($('#message-status span'), note ? words.replace('{n}', MAX_ATTACHED).replace('{count}', state.goneNotices.length) : '');
  $('#retry').hidden = note !== 'disconnected';
  $('#hint-toggle').setAttribute('aria-expanded', String(state.hintOpen));
  $('#hint-unread').hidden = state.hintSeen;
  $('#hint-text').hidden = !state.hintOpen;
}

/** Follows the running turn's research for the student's wait card, and paints again when a held message is due. */
const waitProgress = typeof WaitProgress === 'undefined' ? null : WaitProgress.watch({ onChange: () => paintWait() });

function liveStats(t, usage) {
  if (!usage) return '';
  const { limits, tokens } = usage;
  const range = (value, limit) => limit == null ? value : `${value}/${limit}`;
  const count = range((tokens.input + tokens.output).toLocaleString(), limits.max_tokens?.toLocaleString());
  const cap = limits.max_usd;
  const cost = range(`$${usage.cost_usd.toFixed(4)}`, cap == null ? null : `$${Number.isInteger(cap * 100) ? cap.toFixed(2) : cap}`);
  const label = t.liveStats(range(usage.steps, usage.max_steps), count, cost);
  const status = usage.usage_incomplete ? t.incomplete : usage.in_flight ? t.inFlight : '';
  return [label, status].filter(Boolean).join(' · ');
}

function paintWait() {
  const turn = lastTurn();
  if (!isRunning()) return waitProgress?.stop();
  const t = words();
  const browsing = turn.goal || turn.steps.length;
  const live = state.mode === 'student' && turn.status !== 'queued' ? waitProgress?.view(turn, state.lang) : null;
  const waiting = turn.queuePosition ? t.queuePlace(turn.queuePosition) : t.queued;
  const detail = state.mode === 'developer' ? liveStats(t, turn.usage) : live?.detail;
  setText($('#work-label'), turn.status === 'queued' ? waiting : live ? live.line : browsing ? t.working : t.understanding);
  setText($('#work-detail'), detail ?? '');
  $('#work-detail').hidden = !detail;
  if (live?.fresh) {
    WaitProgress.fade($('#work-label'));
    if (!$('#work-detail').hidden) WaitProgress.fade($('#work-detail'));
  }
  $('#wait .wait-hint').hidden = !browsing;
  const elapsed = clock(Math.max(0, Date.now() - turn.startedAt));
  const limit = state.mode === 'developer' && turn.usage?.limits.max_seconds;
  setText($('#clock'), limit ? `${elapsed} / ${clock(limit * 1000)}` : elapsed);
}

/** Formats a turn's timestamp as a quiet centered header (e.g. "Today at 10:36 AM" / "오늘 오전 10:36"). */
function formatTurnTime(ms, lang, t) {
  if (!Number.isFinite(ms)) return '';
  const date = new Date(ms);
  const now = new Date();
  const dayOf = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const diffDays = Math.round((dayOf(now) - dayOf(date)) / DAY_MS);
  const h12 = date.getHours() % 12 || 12;
  const mm = String(date.getMinutes()).padStart(2, '0');
  const am = date.getHours() < 12;
  let day;
  if (diffDays === 0) day = t.recentToday;
  else if (diffDays === 1) day = t.recentYesterday;
  else if (lang === 'ko') day = date.getFullYear() === now.getFullYear()
    ? `${date.getMonth() + 1}월 ${date.getDate()}일`
    : `${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일`;
  else day = date.toLocaleDateString('en-US', date.getFullYear() === now.getFullYear()
    ? { month: 'short', day: 'numeric' }
    : { year: 'numeric', month: 'short', day: 'numeric' });
  return lang === 'ko' ? `${day} ${am ? '오전' : '오후'} ${h12}:${mm}` : `${day} at ${h12}:${mm} ${am ? 'AM' : 'PM'}`;
}

/** The nodes of one turn. They are made once and updated in place, so a log left open stays open and an arrival animates once. */
function buildTurn(turn, quiet) {
  const log = {
    label: h('span', { className: 'steps-label' }),
    count: h('span', { className: 'count' }),
    list: h('div'),
    shown: 0,
  };
  log.root = h('details', { className: 'steps' }, h('summary', {}, log.label, log.count), log.list);
  log.root.addEventListener('toggle', () => {
    turn.stepsOpen = log.root.open;
  });
  const live = { text: h('span', { className: 'live-text' }) };
  live.root = h('p', { className: 'progress live' }, live.text);
  const feed = h('div', { className: 'feed' }, log.root, live.root);
  const time = h('time', { className: 'turn-time' });
  const student = h('p', { className: 'student' });
  if (quiet) for (const child of [time, student, ...feed.children]) child.dataset.quiet = '';
  return { root: h('article', { className: 'turn' }, time, student, feed), time, student, feed, log, live, goal: null, trace: null, card: null, notices: null, retry: null, actions: null, tell: null };
}

function buildGoal(t, goal, quiet) {
  const summary = h('summary', {}, h('span', { className: 'steps-label' }, t.goal), h('span', {}, goal.objective));
  const body = h('div');
  for (const field of ['checks', 'constraints', 'unknowns', 'plan', 'optional_context']) {
    if (!goal[field]?.length) continue;
    const list = h(field === 'plan' ? 'ol' : 'ul', {}, ...goal[field].map(text => h('li', {}, text)));
    body.append(h('p', {}, t[field]), list);
  }
  const details = h('details', { className: 'steps goal-brief' }, summary, body);
  if (quiet) details.dataset.quiet = '';
  return details;
}

const TONES = { complete: 'confirmed', partial: 'conflicts', clarify: 'asks' };
const ICONS = { conflicts: 'warning', asks: 'info' };

function buildCard(t, turn, quiet) {
  const { result } = turn;
  if (result.kind === 'superseded') return h('p', { className: 'progress update-note' }, t.superseded);
  const ok = result.kind === 'done' && result.ok;
  const completion = result.kind === 'done' && result.status === 'completed' ? result.completion : null;
  const title = completion === 'clarify' ? t.clarify : completion === 'partial' ? t.partial : t.result;
  const tone = TONES[completion] ?? (ok === undefined ? '' : ok ? 'confirmed' : 'conflicts');
  const card = h('section', { className: 'answer' });
  if (quiet) card.dataset.quiet = '';
  if (result.kind === 'done') {
    if (!result.answer) card.append(h('p', { className: 'none' }, t.noAnswer));
    else if (typeof AnswerView === 'undefined') card.append(h('p', { className: 'statement answer-text' }, result.answer));
    else card.append(AnswerView.render(result.answer, {
      labels: t.answerView, icon, runId: turn.runId, images: result.raw.images,
    }));
    if (ok === false && !completion) card.append(h('p', { className: 'run-note' }, t.notDone[result.status] ?? t.notDone.completed));
    if (result.raw.portal_only) {
      card.classList.add('portal-only');
      card.replaceChildren();
      return card;
    }
  } else {
    const note = result.kind === 'error' ? t.failed(result.message) : result.kind === 'interrupted' ? t.interrupted : t.stopped(turn.steps.length);
    card.append(h('p', { className: 'run-note' }, note));
  }
  const { steps, seconds, tokens, cost_usd: cost, usage_incomplete: incomplete } = result.raw;
  const { input, cache_read: cache, output } = tokens ?? {};
  if ([steps, seconds, input, cache, output, cost].every(Number.isFinite)) {
    card.append(
      h(
        'p',
        { className: 'run-stats' },
        t.stats({
          steps,
          time: duration(state.lang, seconds),
          input: input.toLocaleString(),
          cache: cache.toLocaleString(),
          output: output.toLocaleString(),
          cost: `$${cost.toFixed(4)}${incomplete ? ' · ' + t.incomplete : ''}`,
        }),
      ),
    );
  }
  const status = h('p', { className: tone ? `answer-status ${tone}` : 'answer-status' }, ICONS[tone] ? icon(ICONS[tone]) : null, title);
  if (tone) status.dataset.tone = tone;
  card.append(h('div', { className: 'answer-foot' }, status));
  return card;
}

// ───────────────────────────────────────────── answer actions

/** How long a Copy tap's outcome stays on its button, in ms. */
const COPY_NOTE_MS = { copied: 1500, failed: 2500 };

/**
 * The buttons under a finished answer. `copied` is the last Copy tap's outcome while it still shows.
 * @typedef {{row: HTMLElement, copy: HTMLButtonElement, again: HTMLButtonElement, status: HTMLElement,
 *   copied: '' | 'copied' | 'failed', timer: number}} Actions
 */

/** Writes `text` to the clipboard. A page that is not secure has no clipboard API, so a selected hidden field stands in. */
async function writeClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return;
  } catch {}
  const holder = document.activeElement;
  const field = h('textarea', { value: text, readOnly: true, className: 'visually-hidden' });
  document.body.append(field);
  field.focus({ preventScroll: true });
  field.select();
  const done = document.execCommand('copy');
  field.remove();
  holder?.focus?.({ preventScroll: true });
  if (!done) throw new Error('copy refused');
}

/** What a Copy tap puts on the clipboard: the answer without Markdown, then its pictures' sources. */
function answerText(turn, t) {
  const { answer, raw } = turn.result;
  if (typeof AnswerView === 'undefined') return answer;
  return AnswerView.plainText(answer, { images: raw.images, linksHeading: t.answerActions.links, imagesHeading: t.answerActions.imageSources });
}

/** Copies the answer and shows how it went on the button for a moment. */
async function copyAnswer(turn, actions) {
  try {
    await writeClipboard(answerText(turn, words()));
    actions.copied = 'copied';
  } catch {
    actions.copied = 'failed';
  }
  clearTimeout(actions.timer);
  paintActions(actions, turn, words());
  actions.timer = setTimeout(() => {
    actions.copied = '';
    paintActions(actions, turn, words());
  }, COPY_NOTE_MS[actions.copied]);
}

/**
 * Copy sits on every finished answer that has words. Research again only on the newest turn, and waits while a send is in
 * flight. Both live in the card, so a card with neither shows no row. Painted again on every render, in place.
 * @param {Actions} actions
 */
function paintActions({ row, copy, again, status, copied }, turn, t) {
  const words = t.answerActions;
  const note = copied === 'copied' ? words.copied : copied === 'failed' ? words.copyFailed : '';
  copy.hidden = !(turn.result.kind === 'done' && turn.result.answer);
  copy.dataset.state = copied || 'idle';
  copy.dataset.tip = note || words.copy;
  copy.setAttribute('aria-label', note || words.copyLabel);
  copy.querySelector('use').setAttribute('href', copied === 'copied' ? '#i-check' : '#i-copy');
  setText(status, note);
  again.hidden = turn !== lastTurn();
  again.disabled = state.sending || state.opening;
  setText(again.lastElementChild, words.again);
  row.hidden = copy.hidden && again.hidden;
}

/** The action row for a card that holds an answer, or null for a card that is only a note. */
function buildActions(card, turn, t) {
  if (!card.matches('.answer:not(.portal-only)')) return null;
  const copy = h('button', { type: 'button', className: 'answer-action answer-copy' }, icon('copy'));
  const again = h('button', { type: 'button', className: 'answer-action answer-again' }, icon('refresh'), h('span'));
  const status = h('span', { className: 'visually-hidden' });
  status.setAttribute('role', 'status');
  /** @type {Actions} */
  const actions = { row: h('div', { className: 'answer-actions' }, copy, again, status), copy, again, status, copied: '', timer: 0 };
  copy.addEventListener('click', () => copyAnswer(turn, actions));
  again.addEventListener('click', () => send(true));
  card.querySelector('.answer-foot').prepend(actions.row);
  paintActions(actions, turn, t);
  return actions;
}

// ───────────────────────────────────────────── what an answer was based on

/** The profile window's own chips for a field, so its choices and their words are listed once. */
const profileChips = (field) => [...document.querySelectorAll(`#profile [data-chip="${field}"]`)];

function detailWord(field, value, t) {
  if (Array.isArray(value)) return value.map((one) => detailWord(field, one, t)).join(', ');
  if (field === 'entry_year') return t.enteredIn(value);
  if (field === 'note') return t.profileNoteUsed;
  const chip = profileChips(field).find((choice) => choice.value === value);
  if (chip) return t[chip.dataset.t];
  return PICKS[field]?.options.find((option) => [option.value, option.ko, option.en].includes(value))?.[state.lang] ?? String(value);
}

/** The line under an answer that names the profile details it used. It opens the profile, where a wrong one can be put right. */
function buildBasis(turn, t) {
  const used = Object.entries(turn.goal?.profile_used ?? {});
  if (!used.length) return null;
  const text = t.basedOn(used.map(([field, value]) => detailWord(field, value, t)).join(' · '));
  const line = h('button', { type: 'button', className: 'answer-basis' }, icon('person'), h('span', {}, text));
  line.setAttribute('aria-haspopup', 'dialog');
  line.setAttribute('aria-label', `${text}. ${t.openProfile}`);
  line.addEventListener('click', openProfile);
  return line;
}

const given = (value) => value !== null && value.length !== 0;
const lacks = (profile, field) => !given(profile[field]) && (field !== 'nationality' || profile.student_group === 'international');

/**
 * Under the newest answer: the missing profile details that would make it more exact, each with its choices. A choice is
 * saved to the profile, and once none is missing the question is asked again. `picked` is the field being saved.
 * @typedef {{root: HTMLElement, rows: Map<string, HTMLElement>, hint: HTMLElement, reply: HTMLElement | null,
 *   changed: HTMLElement, status: HTMLElement, picked: string, pickers: {field: string, picker: ReturnType<typeof Picker.create>, value: any}[]}} Tell
 */

/** What is chosen under an answer and not saved yet, by field. The page is rebuilt in the other language, and this stays. @type {WeakMap<Turn, Map<string, any>>} */
const tellChosen = new WeakMap();

function buildChoices(tell, turn, field, t) {
  const chosen = tellChosen.get(turn);
  const choice = (value, text) => {
    const button = h('button', { type: 'button', textContent: text });
    button.addEventListener('click', () => tellDetail(tell, turn, field, value, button));
    return button;
  };
  // Several can be chosen here, so nothing is saved before the button.
  const save = (value) => {
    const button = h('button', { type: 'button', className: 'tell-save', textContent: t.saveDetail });
    button.addEventListener('click', () => value().length && tellDetail(tell, turn, field, value()));
    return button;
  };
  if (field === 'interests') {
    const chips = profileChips(field).map((chip) => h('button', { type: 'button', value: chip.value, textContent: t[chip.dataset.t] }));
    const pressed = () => chips.filter((chip) => chip.getAttribute('aria-pressed') === 'true').map((chip) => chip.value);
    for (const chip of chips) {
      chip.setAttribute('aria-pressed', String(Boolean(chosen.get(field)?.includes(chip.value))));
      chip.addEventListener('click', () => {
        chip.setAttribute('aria-pressed', String(chip.getAttribute('aria-pressed') !== 'true'));
        chosen.set(field, pressed());
      });
    }
    return h('div', { className: 'tell-row' }, h('div', { className: 'tell-many' }, ...chips), save(pressed));
  }
  if (profileChips(field).length) return h('div', { className: 'tell-chips' }, ...profileChips(field).map((chip) => choice(chip.value, t[chip.dataset.t])));
  if (field === 'entry_year') {
    const chips = PICKS.entry_year.options.slice(0, 14).map(({ value }) => value).map((year) => choice(year, String(year)));
    const older = chips.slice(7);
    for (const chip of older) chip.hidden = true;
    const more = h('button', { type: 'button', textContent: t.earlierYears });
    more.addEventListener('click', () => {
      for (const chip of older) chip.hidden = false;
      more.hidden = true;
      older[0].focus({ preventScroll: true });
    });
    return h('div', { className: 'tell-chips' }, ...chips.slice(0, 7), more, ...older);
  }
  const { many } = PICKS[field];
  const held = { field, value: chosen.get(field) ?? (many ? [] : null), picker: null };
  // One value needs the button only when it was left in the box. A choice from the list is an answer by itself.
  const button = save(() => (typeof held.value === 'string' ? held.value.trim() : held.value ?? []));
  button.hidden = !many && held.value === null;
  held.picker = Picker.create({
    ...PICKS[field],
    inline: true,
    change: (value, how) => {
      held.value = value;
      chosen.set(field, value);
      button.hidden = !many && value === null;
      if (!many && how === 'picked' && value !== null) tellDetail(tell, turn, field, value);
    },
  });
  tell.pickers.push(held);
  return h('div', { className: 'tell-row' }, held.picker.root, button);
}

/** @returns {Tell | null} null for an answer that used no profile detail and lacks none. */
function buildTell(turn, t) {
  const { profile_used: used, profile_missing: missing = [], unknowns = [] } = turn.goal ?? {};
  // An answer that asks the student a question already says what it needs.
  const replies = turn.result.completion === 'clarify' ? [] : unknowns;
  if (!used && !missing.length && !replies.length) return null;
  const tell = { root: h('div', { className: 'answer-tell' }), rows: new Map(), picked: '', pickers: [] };
  if (!tellChosen.has(turn)) tellChosen.set(turn, new Map());
  for (const field of missing) {
    const row = h('div', { className: 'tell-row' }, h('p', {}, t.tellMore[field]), buildChoices(tell, turn, field, t));
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', t.tellMore[field]);
    tell.rows.set(field, row);
  }
  tell.hint = h('p', { className: 'tell-hint' }, t.tellMoreHint);
  tell.reply = replies.length ? h('div', { className: 'tell-row' }, h('p', {}, t.tellMoreReply), h('ul', {}, ...replies.map((text) => h('li', {}, text)))) : null;
  const again = h('button', { type: 'button', className: 'tell-again' }, icon('refresh'), h('span', {}, t.askWithProfile));
  again.addEventListener('click', () => send(true));
  tell.changed = h('div', { className: 'tell-changed' }, h('p', {}, t.profileChanged), again);
  tell.status = h('p', { className: 'tell-hint' });
  tell.status.setAttribute('role', 'status');
  tell.root.append(...[...tell.rows.values(), tell.hint, tell.status, tell.reply, tell.changed].filter(Boolean));
  return tell;
}

/** @param {Tell} tell */
function paintTell(tell, turn, t) {
  const { saved, status } = state.profile;
  const newest = turn === lastTurn();
  const open = (field) => newest && saved !== null && (tell.picked === field || lacks(saved, field));
  for (const [field, row] of tell.rows) row.hidden = !open(field);
  const asking = [...tell.rows.keys()].some(open);
  tell.hint.hidden = !asking;
  setText(tell.status, asking && status === 'saveFailed' ? t.profileSaveFailed : '');
  if (tell.reply) tell.reply.hidden = !newest;
  const used = Object.entries(turn.goal.profile_used ?? {});
  const changed = newest && saved !== null && !tell.picked
    && (used.some(([field, value]) => JSON.stringify(saved[field]) !== JSON.stringify(value)) || [...tell.rows.keys()].some((field) => given(saved[field])));
  tell.changed.hidden = !changed;
  tell.root.hidden = !asking && !changed && !(tell.reply && newest);
  const disabled = Boolean(tell.picked) || state.sending || state.opening;
  for (const control of tell.root.querySelectorAll('button, input')) control.disabled = disabled;
  for (const { field, picker, value } of tell.pickers) picker.paint({ value, lang: state.lang, t, label: t.tellMore[field], placeholder: t.pickHints[field], disabled });
}

/** Saves one detail to the profile. When it was the last one missing, asks the question again. */
async function tellDetail(tell, turn, field, value, button) {
  if (tell.picked || state.sending || turn !== lastTurn()) return;
  tell.picked = field;
  button?.setAttribute('aria-pressed', 'true');
  state.profile.draft[field] = value;
  saveProfile();
  render();
  await profileWrites;
  const { saved } = state.profile;
  if (given(saved[field])) {
    loadLabels();
    if (turn === lastTurn() && ![...tell.rows.keys()].some((other) => lacks(saved, other))) await send(true);
  }
  tell.picked = '';
  button?.removeAttribute('aria-pressed');
  render();
}

function paintTurn(nodes, turn, t, quiet) {
  const running = turn.result === null;
  const at = turn.createdAt ?? turn.startedAt;
  const stamp = formatTurnTime(at, state.lang, t);
  nodes.time.hidden = !stamp;
  if (stamp) {
    nodes.time.dateTime = new Date(at).toISOString();
    setText(nodes.time, stamp);
  }
  setText(nodes.student, turn.task);
  if (turn.retry && !nodes.retry) {
    nodes.retry = h('p', { className: 'turn-again' }, icon('refresh'), t.answerActions.askedAgain);
    if (quiet) nodes.retry.dataset.quiet = '';
    nodes.time.after(nodes.retry);
  }
  if (turn.notices.length && !nodes.notices) {
    nodes.notices = h(
      'div',
      { className: 'turn-notices' },
      ...turn.notices.map(({ url, board, title }) => {
        const link = h(
          'a',
          { className: 'turn-notice', href: url, target: '_blank', rel: 'noopener noreferrer' },
          icon('notices'),
          h('span', { textContent: `${board[state.lang]} · ${title[state.lang]}` }),
        );
        link.setAttribute('aria-label', `${t.turnNotice}: ${title[state.lang]}`);
        return link;
      }),
    );
    nodes.student.before(nodes.notices);
  }
  nodes.feed.toggleAttribute('data-done', !running);
  if (turn.goal && !nodes.goal) {
    nodes.goal = buildGoal(t, turn.goal, quiet);
    nodes.feed.prepend(nodes.goal);
  }

  if (!nodes.trace && turn.runId && typeof TraceView !== 'undefined') {
    nodes.trace = TraceView.mount({
      runId: turn.runId,
      running: () => turn.result === null,
      startedAt: () => turn.startedAt,
      createdAt: () => turn.createdAt,
      result: () => turn.result?.raw ?? null,
      labels: t.trace,
      open: turn.traceOpen,
      onToggle: (open) => { turn.traceOpen = open; },
    });
    if (quiet) nodes.trace.dataset.quiet = '';
    nodes.log.root.after(nodes.trace);
  }

  const { log, live } = nodes;
  log.root.hidden = turn.steps.length === 0;
  for (; log.shown < turn.steps.length; log.shown++) log.list.append(h('p', { className: 'progress' }, turn.steps[log.shown]));
  if (log.root.open !== turn.stepsOpen) log.root.open = turn.stepsOpen;
  log.root.toggleAttribute('data-worked', !running);
  setText(log.label, running || !Number.isFinite(turn.result.seconds) ? t.stepsLabel : t.worked(duration(state.lang, turn.result.seconds)));
  setText(log.count, String(turn.steps.length));

  live.root.hidden = !running || (!turn.goal && !turn.steps.length);
  setText(live.text, turn.steps.at(-1) ?? t.starting);

  if (nodes.actions) paintActions(nodes.actions, turn, t);
  if (nodes.tell) paintTell(nodes.tell, turn, t);
  if (!running && nodes.card === null) {
    nodes.card = buildCard(t, turn, quiet);
    nodes.actions = buildActions(nodes.card, turn, t);
    if (nodes.actions && turn.result.kind === 'done' && turn.result.answer) {
      const foot = nodes.card.querySelector('.answer-foot');
      nodes.tell = buildTell(turn, t);
      foot.before(...[buildBasis(turn, t), nodes.tell?.root].filter(Boolean));
      if (nodes.tell) paintTell(nodes.tell, turn, t);
    }
    if (!quiet && typeof AnswerView !== 'undefined') AnswerView.stream(nodes.card);
    nodes.feed.append(nodes.card);
    const { offer } = turn.result.raw;
    if (['student_records', 'my_bufs', 'portal_guide', 'portal_form', 'eclass', 'library', 'study_rooms'].includes(offer)) {
      const slot = h('div', { className: 'portal-slot' });
      nodes.feed.append(slot);
      window.Portal.mount(slot, turn, { portal_guide: t.portalGuide, portal_form: t.portalForm, eclass: t.eclass, library: t.library, study_rooms: t.library }[offer] ?? t.records);
    }
    turn.fresh = false;
    return true;
  }
  return false;
}

/** The words the turns on screen were drawn in. A different voice, by language or by audience, makes them all stale. */
let paintedWords = null;
/** @type {ReturnType<typeof buildTurn>[]} */
let turnNodes = [];

function paintTurns(t) {
  const reset = paintedWords !== t || turnNodes.length > state.turns.length;
  if (reset) {
    turnsEl.replaceChildren();
    turnNodes = [];
    paintedWords = t;
  }
  let arrival = null;
  state.turns.forEach((turn, i) => {
    if (!turnNodes[i]) {
      turnNodes[i] = buildTurn(turn, reset);
      turnsEl.append(turnNodes[i].root);
      if (!reset) arrival = turnNodes[i].root;
    }
    if (paintTurn(turnNodes[i], turn, t, reset) && !reset) arrival = turnNodes[i].card;
  });
  if (arrival && !suppressArrivalScroll) arrival.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

let paintedView = null;

function render() {
  const t = words();
  const view = viewOf();
  paintWords(t);
  paintExamples();
  paintNotices(t);
  paintDates();
  paintFrame(view);
  paintProfile(t);
  paintComposer(t, view);
  paintTurns(t);
  paintWait();
  if (!window.Portal.active() && view !== paintedView && view !== 'opening') input.focus({ preventScroll: true });
  paintedView = view;
}

// ───────────────────────────────────────────── the profile

/** What each searchable field offers. The words come from profile-choices.js. */
const PICKS = (() => {
  const { majors, countries, languages } = window.PROFILE_CHOICES;
  const spoken = (list, group) => list.map(([ko, en, also]) => ({ value: en, ko, en, also, group }));
  const taught = spoken(languages.taught, ['부산외대 개설 언어', 'Taught at BUFS']);
  const other = spoken(languages.other, ['그 밖의 언어', 'Other languages']);
  const years = [];
  for (let year = new Date().getFullYear() + 1; year >= 1990; year--) years.push({ value: year, ko: String(year), en: String(year) });
  return {
    // A major is saved by its Korean name, the one BUFS uses on its pages.
    department: { own: true, options: majors.flatMap(({ college, majors: list }) => list.map(({ ko, en, division, was, also }) => ({
      value: ko, ko, en, group: college, detail: division,
      // Many students still call a 전공 by the 학과 it was.
      also: [ko.replace(/학?전공$/, '학과'), was, also].filter(Boolean).join(' '),
    }))) },
    entry_year: { numeric: true, options: years },
    nationality: { sorted: true, options: countries.map(([, ko, en, also], flag) => ({ value: en, ko, en, also, flag })) },
    languages_spoken: { many: 8, options: [...taught, ...other].map((option) => ({ ...option, group: undefined })) },
    languages_to_learn: { many: 8, options: [...taught, ...other] },
  };
})();
/** @type {Map<string, ReturnType<typeof Picker.create>>} the profile window's own pickers, by field */
const pickers = new Map();

/**
 * As the server will store it: text trimmed with single spaces, blank as null, keys in one order so two can be compared.
 * Only an international student has a nationality. One typed before switching to domestic stays in the field, unsent.
 */
function normalProfile(profile) {
  const tidy = (text) => text?.replace(/\s+/g, ' ').trim() || null;
  const nationality = profile.student_group === 'international' ? tidy(profile.nationality) : null;
  return { ...BLANK_PROFILE, ...profile, name: tidy(profile.name), department: tidy(profile.department), nationality, note: tidy(profile.note) };
}
const profileKey = (profile) => JSON.stringify(normalProfile(profile));
const factsKey = (profile) => profileKey({ ...profile, name: null });

function unsavedProfile() {
  const { saved, draft, queued, status } = state.profile;
  return queued > 0 || status === 'saveFailed' || (saved !== null && profileKey(draft) !== profileKey(saved));
}

async function loadProfile() {
  if (unsavedProfile()) return;
  const profile = state.profile;
  const before = profile.saved;
  let saved = null;
  try {
    const response = await fetch('/api/profile', { cache: 'no-store' });
    // A server that still runs older code does not know the newer fields.
    if (response.ok) saved = { ...BLANK_PROFILE, ...await response.json() };
  } catch {
    // Offline reads the same as a refusal.
  }
  // Something typed or written while this was on its way is newer than the answer.
  if (unsavedProfile() || profile.saved !== before) return;
  if (saved) Object.assign(profile, { saved, draft: { ...saved }, status: '' });
  else profile.status = 'loadFailed';
  render();
}

let profileWrites = Promise.resolve();

/** The fields to send: what the student changed here, and what a failed write may or may not have stored. */
function profileChanges() {
  const { saved, draft, resend } = state.profile;
  const [next, kept] = [normalProfile(draft), normalProfile(saved)];
  const changes = Object.fromEntries(Object.entries(next).filter(([field, value]) => resend.has(field) || JSON.stringify(value) !== JSON.stringify(kept[field])));
  if (changes.nationality) changes.student_group = next.student_group; // one is refused without the other
  return changes;
}

/**
 * Sends only what changed, so a tab that has been open for long cannot put old details back over newer ones. Writes go one
 * after another, so an older one cannot land last. After a failure the next call sends again.
 */
function saveProfile() {
  const profile = state.profile;
  // Until a load has succeeded, the blank fields must not replace what is stored.
  if (!profile.saved || !Object.keys(profileChanges()).length) return;
  profile.queued++;
  profileWrites = profileWrites.then(async () => {
    const changes = profileChanges();
    if (Object.keys(changes).length) {
      try {
        const response = await fetch('/api/profile', { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify(changes), keepalive: true });
        if (!response.ok) throw new Error(response.statusText);
        takeSaved(await response.json(), changes);
      } catch {
        profile.resend = new Set([...profile.resend, ...Object.keys(changes)]);
        profile.status = 'saveFailed';
      }
    }
    profile.queued--;
    render();
  });
}

/** The answer holds the whole profile, so it also brings what another tab stored. What the student has typed since stays. */
function takeSaved(saved, sent) {
  const profile = state.profile;
  const [before, draft] = [normalProfile(profile.saved), normalProfile(profile.draft)];
  for (const field of Object.keys(BLANK_PROFILE)) {
    const mine = JSON.stringify(draft[field]);
    const untouched = mine === JSON.stringify((field in sent ? sent : before)[field]);
    if (untouched && mine !== JSON.stringify(saved[field])) profile.draft[field] = saved[field];
  }
  Object.assign(profile, { saved, resend: new Set(), status: 'saved' });
  if (factsKey(saved) !== factsKey(before)) {
    // The marks were for the old details. The window asks for new ones when it closes, not after every field.
    labelsAsked++;
    state.labels = new Map();
  }
}

function clearProfile() {
  disarmDelete();
  state.profile.draft = { ...BLANK_PROFILE };
  state.profile.resend = new Set(Object.keys(BLANK_PROFILE)); // also what another tab may have added
  // The button is about to hide, and focus should stay in the window.
  $('#profile-title').focus({ preventScroll: true });
  saveProfile();
  render();
}

function paintProfile(t) {
  const { saved, draft, status } = state.profile;
  const name = saved?.name;
  setText($('.hero .intro'), (name ? t.greeting(name) : '') + t.intro);
  for (const badge of document.querySelectorAll('.profile-badge')) {
    setText(badge, name ? Array.from(name)[0].toUpperCase() : '');
    badge.hidden = !name;
    badge.previousElementSibling.toggleAttribute('hidden', Boolean(name));
  }
  setText($('#menu-name'), name || t.profile);
  $('#menu-profile').setAttribute('aria-label', name ? `${t.profile}, ${name}` : t.profile);

  $('#profile-fields').disabled = !saved;
  for (const field of document.querySelectorAll('[data-profile]')) {
    const value = String(draft[field.dataset.profile] ?? '');
    if (field.value !== value) field.value = value;
  }
  $('#profile-note').placeholder = t.profileNoteExample;
  $('#profile-nationality').inert = draft.student_group !== 'international';
  for (const [field, picker] of pickers) {
    const label = t[document.querySelector(`#profile [data-pick="${field}"] label`).dataset.t];
    picker.paint({ value: draft[field], lang: state.lang, t, label, placeholder: t.pickHints[field], disabled: !saved });
  }
  for (const chip of document.querySelectorAll('#profile [data-chip]')) {
    const held = draft[chip.dataset.chip];
    chip.setAttribute('aria-pressed', String(Array.isArray(held) ? held.includes(chip.value) : held === chip.value));
  }
  document.querySelectorAll('.profile-chips').forEach(slidePick);
  const notes = { saved: t.profileSaved, saveFailed: t.profileSaveFailed, loadFailed: t.profileLoadFailed };
  setText($('#profile-status'), notes[status] ?? '');
  $('#clear-profile').hidden = !saved || [draft, saved].every((profile) => profileKey(profile) === profileKey(BLANK_PROFILE));
}

/** Puts the dark pick of a row of choices under the chosen one. */
function slidePick(group) {
  const pick = group.querySelector('.chip-pick');
  const chip = group.querySelector('[aria-pressed="true"]');
  pick.toggleAttribute('data-on', Boolean(chip));
  if (!chip?.offsetWidth) return;
  pick.style.setProperty('--left', `${chip.offsetLeft}px`);
  pick.style.setProperty('--top', `${chip.offsetTop}px`);
  pick.style.setProperty('--width', `${chip.offsetWidth}px`);
  pick.style.setProperty('--height', `${chip.offsetHeight}px`);
}

function openProfile() {
  $('#profile').showModal();
  loadProfile();
}

function wireProfile() {
  const panel = $('#profile');
  const changed = () => {
    if (state.profile.status === 'saved') state.profile.status = '';
  };
  for (const host of panel.querySelectorAll('[data-pick]')) {
    const field = host.dataset.pick;
    const picker = Picker.create({
      ...PICKS[field],
      change: (value, how) => {
        state.profile.draft[field] = value;
        changed();
        if (how !== 'typing') saveProfile();
        render();
      },
    });
    host.append(picker.root);
    host.querySelector('label').htmlFor = picker.input.id;
    pickers.set(field, picker);
  }
  // Tells the pick where to be when the window opens or turns, without a glide.
  const watch = new ResizeObserver((entries) => entries.forEach(({ target }) => {
    delete target.dataset.live;
    slidePick(target);
  }));
  panel.querySelectorAll('.profile-chips').forEach((group) => watch.observe(group));
  panel.addEventListener('input', (event) => {
    const field = event.target.dataset.profile;
    if (!field) return;
    state.profile.draft[field] = event.target.value || null;
    changed();
    render();
  });
  panel.addEventListener('change', saveProfile);
  panel.addEventListener('click', (event) => {
    const chip = event.target.closest('[data-chip]');
    if (!chip) return;
    const { draft } = state.profile;
    const { chip: field } = chip.dataset;
    const held = draft[field];
    if (Array.isArray(held)) draft[field] = held.includes(chip.value) ? held.filter((value) => value !== chip.value) : [...held, chip.value];
    else draft[field] = held === chip.value ? null : chip.value;
    if (!Array.isArray(held)) chip.parentElement.dataset.live = '';
    saveProfile();
    render();
  });
  // At the foot of the side menu on a wide screen, in the top bar on a narrow one, which has no side menu.
  for (const opener of [$('#menu-profile'), $('#profile-toggle')]) opener.addEventListener('click', openProfile);
  $('#profile-close').addEventListener('click', () => panel.close());
  // A press on the dimmed page closes it. One that began inside, such as selecting text, does not.
  let pressedOutside = false;
  panel.addEventListener('pointerdown', (event) => { pressedOutside = event.target === panel; });
  panel.addEventListener('click', (event) => event.target === panel && pressedOutside && panel.close());
  panel.addEventListener('close', () => {
    disarmDelete();
    saveProfile();
    profileWrites.then(loadLabels);
  });
  // Text still in a field when the tab closes has had no change event yet.
  addEventListener('pagehide', saveProfile);
}

// ───────────────────────────────────────────── input

input.addEventListener('input', () => {
  const records = window.Portal.composer();
  if (records) {
    records.draft = input.value;
    submit.disabled = !records.ready || !records.draft.trim();
    return;
  }
  state.draft = input.value;
  if (['sendFailed', 'queueFull', 'changed', 'noticeUnreachable'].includes(state.issue)) state.issue = '';
  render();
});

input.addEventListener('keydown', (event) => {
  // Enter that commits an IME composition (Korean, Japanese, Chinese) is not a send.
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  if (!submit.disabled) form.requestSubmit();
});

form.addEventListener('submit', (event) => {
  event.preventDefault();
  if (window.Portal.active()) return window.Portal.composer()?.submit();
  send();
});

document.addEventListener('click', (event) => {
  const target = event.target.closest('button');
  if (!target) return;
  if (target.dataset.example !== undefined) {
    state.draft = EXAMPLES[target.dataset.example][state.lang].ask;
    render();
    input.focus();
    input.setSelectionRange(state.draft.length, state.draft.length);
  } else if (target.dataset.noticeKey !== undefined) {
    const key = target.dataset.noticeKey;
    const item = state.notices.items.find((notice) => notice.key === key) ?? state.saved.find((notice) => notice.key === key);
    if (state.attached.some((notice) => notice.key === key)) attach(state.attached.filter((notice) => notice.key !== key));
    else if (state.attached.length >= MAX_ATTACHED) state.issue = 'tooManyNotices';
    else if (item) attach([...state.attached, structuredClone(item)]);
    render();
    input.focus();
  } else if (target.dataset.removeNotice !== undefined) {
    attach(state.attached.filter((notice) => notice.key !== target.dataset.removeNotice));
    render();
    input.focus();
  } else if (target.dataset.lang) {
    if (target.dataset.lang === state.lang) return;
    state.lang = target.dataset.lang;
    store.write('lang', state.lang);
    smoothly(render, 'lang');
    if ($('#recent-disclosure').open) loadRecent();
  } else if (target.id === 'theme-switch') {
    state.theme = state.theme === 'dark' ? 'light' : 'dark';
    store.write('theme', state.theme);
    render();
  } else if (target.id === 'developer-switch') {
    setMode(state.mode === 'developer' ? 'student' : 'developer');
  } else if (target.id === 'hint-toggle') {
    state.hintOpen = !state.hintOpen;
    if (state.hintOpen && !state.hintSeen) {
      state.hintSeen = true;
      store.write('hintSeen', '1');
    }
    render();
  } else if (target.id === 'new-question') {
    location.assign('/');
  } else if (target.id === 'retry') {
    openQuestion();
  } else if (target.id === 'stop') {
    stop();
  }
});

// A ring shows where the keyboard is: after a click or tap nothing lights up until Tab is pressed (app.css, `data-pointer`).
document.addEventListener('keydown', (event) => event.key === 'Tab' && root.removeAttribute('data-pointer'), true);
document.addEventListener('pointerdown', () => root.setAttribute('data-pointer', ''), true);
wireRecent();
wireProfile();
wireNoticeFilter();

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

setInterval(() => isRunning() && paintWait(), 1000);
showScene();
// The menu's sections fold. On a wide screen each opens as the student last left it, the notices and the calendar open and
// the recent chats folded at first; on a narrow one all fold into bars above the conversation.
const wide = matchMedia('(min-width: 960px)');
const MENU = { recent: { section: $('#recent-disclosure'), first: 'closed' }, notices: { section: $('#notice-disclosure'), first: 'open' }, calendar: { section: $('#calendar-disclosure'), first: 'open' } };
function foldMenu() {
  for (const [key, { section, first }] of Object.entries(MENU)) {
    section.open = wide.matches && (store.read(`menu.${key}`, ['open', 'closed']) ?? first) === 'open';
  }
}
for (const [key, { section }] of Object.entries(MENU)) {
  section.addEventListener('toggle', () => {
    if (wide.matches) store.write(`menu.${key}`, section.open ? 'open' : 'closed');
    if (key === 'recent' && section.open) loadRecent();
    if (!section.open) backToHeading(section); // or the heading just tapped would leave at the top with the content
  });
}
// Sections that a load finds open are simply there. The slide is for a tap, and it would push the list below on every visit.
const sections = Object.values(MENU).map(({ section }) => section);
for (const section of sections) section.classList.add('keep');
foldMenu();
for (const section of sections) {
  section.getBoundingClientRect(); // settles the open height before the slide comes back
  section.classList.remove('keep');
}
wide.addEventListener('change', foldMenu);
// On a wide screen the whole menu also folds away to the side, and comes back as the student last left it.
// The button's aria-expanded is the one place this is kept: playground.css reads it.
const menuToggle = $('#menu-toggle');
menuToggle.setAttribute('aria-expanded', String(store.read('menu.panel', ['open', 'closed']) !== 'closed'));
/** @type {Animation | null} */
let menuFlipAnim = null;
menuToggle.addEventListener('click', () => {
  const open = menuToggle.getAttribute('aria-expanded') === 'false';
  const animate = wide.matches && canAnimateSend();
  const before = animate ? app.getBoundingClientRect() : null;
  menuFlipAnim?.cancel();
  menuFlipAnim = null;
  menuToggle.setAttribute('aria-expanded', String(open));
  store.write('menu.panel', open ? 'open' : 'closed');
  if (before) {
    const after = app.getBoundingClientRect();
    const dx = (before.left + before.width / 2) - (after.left + after.width / 2);
    if (Math.abs(dx) > 1) {
      menuFlipAnim = app.animate(
        [{ transform: `translate3d(${dx}px, 0, 0)` }, { transform: 'translate3d(0, 0, 0)' }],
        { duration: 340, easing: SEND_GLIDE },
      );
      menuFlipAnim.finished.catch(() => {}).finally(() => { menuFlipAnim = null; });
    }
  }
});

/** Where the student's dates show: the calendar and the 곧 마감 strip. */
function paintDates() {
  AcademicCalendar.paint(state.lang, state.saved, state.followed);
  ClosingSoon.paint(state.lang, state.saved, state.followed);
}
// "Tomorrow" must not outlive the day, nor "today at 10:00" the hour, on a page left open or a laptop that slept.
const moment = () => JSON.stringify([AcademicCalendar.today(), datesOver([...state.notices.items, ...state.saved])]);
let paintedMoment = moment();
function turnMoment() {
  const now = moment();
  if (paintedMoment === now) return;
  paintedMoment = now;
  render();
}
setInterval(turnMoment, 60_000);
document.addEventListener('visibilitychange', turnMoment);
window.addEventListener('storage', (event) => {
  if (event.key === 'playground.closingDismissed') {
    ClosingSoon.sync();
    paintDates();
    return;
  }
  if (event.key !== 'playground.saved' && event.key !== null) return;
  if (event.key === null) ClosingSoon.sync();
  state.saved = readSaved();
  render();
});
function dismissClosingSoon() {
  const strip = $('#closing-soon');
  const animate = canAnimateSend() && strip.checkVisibility();
  const campus = animate ? $('.campus:not([hidden])') : null;
  const campusWasHidden = campus ? !campus.getBoundingClientRect().height : false;
  const movers = animate ? [...document.querySelectorAll('.campus:not([hidden]), .hero-title, .hero .intro, #dock, .examples, .home-sites')] : [];
  const before = movers.map((node) => node.getBoundingClientRect().top);

  ClosingSoon.dismiss();
  paintDates();

  if (animate) {
    if (campusWasHidden && campus.getBoundingClientRect().height) {
      campus.animate(
        [
          { opacity: 0, transform: 'translate3d(0, -6px, 0)' },
          { opacity: 1, transform: 'translate3d(0, 0, 0)' },
        ],
        { duration: 240, easing: SEND_EASE },
      );
    }
    movers.forEach((node, i) => {
      const dy = before[i] - node.getBoundingClientRect().top;
      if (Math.abs(dy) > 1) {
        node.animate(
          [{ transform: `translate3d(0, ${dy}px, 0)` }, { transform: 'translate3d(0, 0, 0)' }],
          { duration: 240, easing: SEND_EASE },
        );
      }
    });
  }
}
$('#closing-soon').addEventListener('click', (event) => {
  if (event.target.closest('#closing-dismiss')) {
    dismissClosingSoon();
    if (event.detail === 0 || !root.hasAttribute('data-pointer')) input.focus({ preventScroll: true });
    return;
  }
  if (event.target.closest('#closing-more')) {
    ClosingSoon.toggle();
    paintDates();
    return;
  }
  const day = event.target.closest('[data-calendar-show]')?.dataset.calendarShow;
  if (!day) return;
  if (menuToggle.getAttribute('aria-expanded') === 'false') menuToggle.click();
  const { section } = MENU.calendar;
  AcademicCalendar.show(day);
  // Opened at once: during the slide the browser would scroll along and carry the calendar out of view.
  section.classList.add('keep');
  section.open = true;
  section.getBoundingClientRect();
  section.classList.remove('keep');
  $(`[data-calendar-day="${day}"]`).focus({ preventScroll: true });
  // The menu scrolls on a wide screen, the page on a narrow one.
  if (wide.matches) $('#notice-panel').scrollTo({ top: section.offsetTop, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  else section.querySelector('summary').scrollIntoView({ block: 'nearest' });
});

// The official sites magnify like the macOS Dock. As the mouse comes near, or keyboard focus lands on an icon, the
// icons there grow and their slots widen, so the neighbours slide aside; a spring carries each icon to its size, so
// the row glides. Closeness is measured from where the icons rest, not where they have grown to, or the row would
// chase its own growth.
function magnifySites() {
  const PEAK = 1.7; // zoom right under the mouse: 18px icons reach 31px, still inside the 40px row
  const REACH = 2.6; // slots away from the mouse at which an icon stops growing
  const NEAR = 32; // px above or below the row at which growing begins
  const STIFFNESS = 990, DAMPING = 54; // a 0.2 s spring just short of critical: it settles without a bounce
  const motion = matchMedia('(prefers-reduced-motion: no-preference)');
  const mouse = matchMedia('(hover: hover) and (pointer: fine)');
  const rows = [...document.querySelectorAll('.home-sites .sites, .dock .sites')].map((list) => {
    const links = [...list.querySelectorAll('a')];
    return { list, links, zoom: links.map(() => 1), speed: links.map(() => 0) };
  });
  let pointer = null;
  let focused = null;
  let frame = 0;
  let last = 0;

  function goals({ list, links }) {
    const key = links.indexOf(focused);
    const byMouse = pointer && mouse.matches;
    if (!motion.matches || (!byMouse && key < 0) || !list.getClientRects().length) return links.map(() => 1);
    const style = getComputedStyle(list);
    const gap = parseFloat(style.columnGap);
    const site = parseFloat(style.getPropertyValue('--site'));
    const step = site + gap;
    const box = list.getBoundingClientRect();
    const rest = (i) => box.left + box.width / 2 + (i - (links.length - 1) / 2) * step;
    // The magnified slots together widen the row by about REACH resting slots times (peak - 1); keep that inside the row.
    const peak = Math.min(PEAK, 1 + Math.max(0, box.width - links.length * step + gap) / (REACH * site));
    const around = (x, near) => links.map((_, i) => {
      const t = Math.min(1, Math.abs(x - rest(i)) / (REACH * step));
      return 1 + (peak - 1) * near * (1 + Math.cos(Math.PI * t)) / 2;
    });
    const zooms = [];
    if (key >= 0) zooms.push(around(rest(key), 1));
    if (byMouse) {
      const away = Math.max(0, box.top + parseFloat(style.paddingTop) - pointer.y, pointer.y - box.bottom + parseFloat(style.paddingBottom));
      zooms.push(around(pointer.x, Math.max(0, 1 - away / NEAR) ** 2));
    }
    return links.map((_, i) => Math.max(...zooms.map((zoom) => zoom[i])));
  }

  function tick(now) {
    const dt = last ? Math.min((now - last) / 1000, 1 / 30) : 1 / 60;
    const targets = rows.map(goals);
    let moving = false;
    rows.forEach((row, r) => row.links.forEach((link, i) => {
      const goal = targets[r][i];
      row.speed[i] += (STIFFNESS * (goal - row.zoom[i]) - DAMPING * row.speed[i]) * dt;
      row.zoom[i] += row.speed[i] * dt;
      if (Math.abs(goal - row.zoom[i]) < 5e-4 && Math.abs(row.speed[i]) < 5e-3) {
        row.zoom[i] = goal;
        row.speed[i] = 0;
      } else {
        moving = true;
      }
      if (row.zoom[i] === 1) link.style.removeProperty('--zoom');
      else link.style.setProperty('--zoom', row.zoom[i].toFixed(4));
    }));
    last = moving ? now : 0;
    frame = moving ? requestAnimationFrame(tick) : 0;
  }

  const wake = () => { frame ||= requestAnimationFrame(tick); };
  document.addEventListener('pointermove', (event) => {
    if (event.pointerType !== 'mouse') return;
    pointer = { x: event.clientX, y: event.clientY };
    wake();
  }, { passive: true });
  document.addEventListener('pointerout', (event) => {
    if (event.relatedTarget) return;
    pointer = null;
    wake();
  });
  // Only keyboard focus magnifies. A click focuses the link too, but the mouse is already magnifying it.
  document.addEventListener('focusin', (event) => {
    focused = event.target.matches('.sites a:focus-visible') ? event.target : null;
    wake();
  });
  document.addEventListener('focusout', () => {
    focused = null;
    wake();
  });
  // The row can move under a still mouse when the page scrolls or the conversation grows.
  addEventListener('scroll', wake, { passive: true, capture: true });
  motion.addEventListener('change', wake);
  mouse.addEventListener('change', wake);
}
magnifySites();

// The ends of the recent chats list stretch like a rubber band, as a list in a phone app does. The notices and the
// conversation stop dead at their ends: the user asked for no bounce there. A wheel
// step that pushes on an end, or that carries the scroll past one, flings the content out, and it snaps straight back
// without swinging past the edge. Quick steps build on each other, each against more resistance, so there is no wall to
// hit. Pressing the mouse and dragging the content past an end pulls it out
// against the same resistance as on iOS, and the moment the mouse lets go it snaps back.
// This is for a mouse or a touchpad; a touch screen keeps its own overscroll. What moves is the scrolled box inside a
// frame that clips it (the menu section), never the content inside the box: that would change how
// far the box scrolls, and its scroll position would jump. The box has a layer of its own and the clip stays on
// (playground.css), so a bounce only moves a layer: nothing is laid out or painted again, and no frame is dropped.
function bounceAtEnds() {
  // 1/s, how fast the content comes back. Flung out, it rides a critically damped spring of this rate until it turns.
  // From then on, and from the moment the mouse lets go, the gap shrinks by e every 1/W s: it starts back at full speed,
  // a third of the way in the first frame, and slows into the edge without passing it. Far quicker than iOS's spring
  // (10) on purpose, a snap rather than a drift.
  const W = 28;
  const C = 0.55; // iOS's rubber band constant, the share of a short pull past an end that the content follows
  const KICK = 1.8 * W; // 1/s, how hard a wheel step flings the content, so one 100px notch carries it about 33px out
  const FRESH = 800; // ms after a wheel step within which arriving at an end is the student's doing, not the app's
  const motion = matchMedia('(prefers-reduced-motion: no-preference) and (forced-colors: none)');
  const mouse = matchMedia('(hover: hover) and (pointer: fine)');
  const live = () => motion.matches && mouse.matches;
  // At its end the list hands the wheel on to the menu around it. It bounces only when the menu has nowhere to go either.
  const menu = $('#notice-panel');
  const menuGoesOn = (way) => (way > 0 ? menu.scrollTop > 1 : menu.scrollTop + menu.clientHeight < menu.scrollHeight - 1);
  // How far the content goes when pulled `pull` px past an end of a box `dim` px tall, as on iOS. The further the pull,
  // the less the content follows, and it never goes as far as dim. unrubber is the pull that takes the content `out` px.
  const rubber = (pull, dim) => dim * (1 - 1 / (pull * C / dim + 1));
  const unrubber = (out, dim) => dim / C * out / (dim - out);
  const elastic = (list) => {
    let x = 0; // px the content sits past an end, positive pulled down past the top, negative pushed up past the bottom
    let v = 0; // px/s the content moves at, 0 while the mouse holds it
    let then = 0;
    let frame = 0;
    let drag = null; // { id, y, way } while the mouse holds the content; way is 1 pulling down, -1 up, 0 not yet
    let wheeledAt = -Infinity; // when a wheel step last came in
    let aim = null; // where the wheel steps in flight are taking the scroll, past an end when they overshoot it
    let swallow = false; // the click that ends a pull is not a click on what lies under the mouse
    // A pixel of slack: on a scaled screen a box can stop a fraction of a pixel short of its last position.
    const atTop = () => list.scrollTop <= 1;
    const atBottom = () => list.scrollTop + list.clientHeight >= list.scrollHeight - 1;
    // Once a frame the content moves toward rest, unless the mouse holds it, and at rest the loop stops. Out past an end
    // and not heading further out, it heads home at -W * x; on that path the spring keeps it there.
    const tick = (now) => {
      const free = !drag?.way;
      if (free) {
        if (x && x * v <= 0) v = -W * x;
        const dt = then ? Math.min((now - then) / 1000, 1 / 30) : 1 / 60;
        const b = v + W * x, e = Math.exp(-W * dt);
        x = (x + b * dt) * e;
        v = (v - W * b * dt) * e;
      }
      if (free && Math.abs(x) < 0.2 && Math.abs(v) < 5) {
        x = v = then = frame = 0;
        list.style.translate = '';
        return;
      }
      list.style.translate = `0 ${x}px`;
      then = now;
      frame = requestAnimationFrame(tick);
    };
    const wake = () => { frame ||= requestAnimationFrame(tick); };
    // A wheel step flings the content by as much as pulling it px further would stretch it, so the further out the
    // content already is, the less a step adds. A step that finds the content on its way home catches it first.
    const push = (way, px) => {
      if (drag?.way || !live() || menuGoesOn(way)) return;
      const dim = list.clientHeight, out = Math.max(0, way * x);
      if (way * v < 0) v = 0;
      v += way * (rubber(unrubber(out, dim) + px, dim) - out) * KICK;
      wake();
    };

    // Wheel steps that overshoot an end push on it once the scroll gets there, by as much as they overshoot it.
    list.addEventListener('scroll', () => {
      if (aim === null || performance.now() - wheeledAt > FRESH) return;
      const beyond = Math.max(-aim, aim - (list.scrollHeight - list.clientHeight));
      if (beyond > 0 && (aim < 0 ? atTop() : atBottom())) {
        push(aim < 0 ? 1 : -1, beyond);
        aim = null;
      }
    }, { passive: true });
    // Every wheel step that pushes on an end it has already reached flings the content. A step heading for an end adds
    // to where the steps before it are taking the scroll, since a browser that scrolls smoothly is still easing toward
    // them. A step the other way starts over from where the scroll is.
    list.addEventListener('wheel', (event) => {
      if (!live() || event.ctrlKey || !event.deltaY) return;
      const now = performance.now(), down = event.deltaY > 0, top = list.scrollTop;
      const step = Math.abs(event.deltaY) * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? list.clientHeight : 1);
      if (now - wheeledAt > FRESH) aim = null;
      wheeledAt = now;
      if (down ? atBottom() : atTop()) push(down ? -1 : 1, step);
      else aim = down ? Math.max(aim ?? top, top) + step : Math.min(aim ?? top, top) - step;
    }, { passive: true });

    // Dragging with the mouse: past an end the content follows, held back more the further it goes.
    list.addEventListener('pointerdown', (event) => {
      swallow = false;
      if (event.pointerType !== 'mouse' || event.button !== 0 || !live()) return;
      if (event.target.closest('textarea, input, select, [contenteditable]')) return;
      const box = list.getBoundingClientRect();
      if (event.clientX > box.left + list.clientLeft + list.clientWidth) return; // its scrollbar
      drag = { id: event.pointerId, y: event.clientY, way: 0 };
    });
    list.addEventListener('pointermove', (event) => {
      if (!drag || event.pointerId !== drag.id) return;
      const dim = list.clientHeight;
      if (!drag.way) {
        const dy = event.clientY - drag.y;
        if (Math.abs(dy) < 4) return;
        drag.way = dy > 0 && atTop() ? 1 : dy < 0 && atBottom() ? -1 : 0;
        if (!drag.way) {
          drag = null; // dragging into the content: it selects text, as it always has
          return;
        }
        // A bounce under way counts as pull already made, so catching one does not jump.
        drag.y = event.clientY - drag.way * (drag.way * x > 0 ? unrubber(Math.abs(x), dim) : 0);
        v = 0;
        list.setPointerCapture(event.pointerId);
        getSelection()?.removeAllRanges();
        wake();
      }
      x = drag.way * rubber(Math.max(0, (event.clientY - drag.y) * drag.way), dim);
    });
    // Let go, the content heads home on the next frame (tick), even if the mouse was still moving out.
    const release = (event) => {
      if (!drag || event.pointerId !== drag.id) return;
      if (drag.way) swallow = Math.abs(x) > 3;
      drag = null;
    };
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) list.addEventListener(type, release);
    list.addEventListener('click', (event) => {
      if (!swallow) return;
      swallow = false;
      event.preventDefault();
      event.stopPropagation();
    }, true);
    list.addEventListener('dragstart', (event) => {
      if (drag) event.preventDefault(); // a link or picture under the mouse is not dragged away instead
    });
    list.addEventListener('selectstart', (event) => {
      if (drag?.way) event.preventDefault(); // nothing is selected while the content is pulled
    });
  };
  elastic($('#recent-disclosure .notice-body'));
}
bounceAtEnds();

window.addEventListener('popstate', () => location.reload());
window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload(); });
window.addEventListener('portal-composer', () => paintComposer(words(), viewOf()));
window.addEventListener('portal-closed', () => {
  paintComposer(words(), viewOf());
  input.focus({ preventScroll: true });
});
render();
restore();
loadNotices();
AcademicCalendar.start(render);
loadProfile().then(loadLabels);
