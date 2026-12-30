"""Server-owned copy. No student text or free-form model output goes into a scope notice."""

from app.research.question import Language

from .goals import Assessment, Reason

# What the chat says when only a private lookup can answer. The card below it does the lookup.
PRIVATE_LOOKUP = {
	'student_records': {
		'ko': '학생포털에서 도와드릴게요.',
		'en': 'I can help you with this in the student portal.',
	},
	'eclass': {
		'ko': '내 e-Class를 확인해야 답할 수 있어요.',
		'en': 'I need to check your e-Class to answer this.',
	},
	'library': {
		'ko': '내 도서관 대출 현황을 확인해야 답할 수 있어요.',
		'en': 'I need to check your library account to answer this.',
	},
	'study_rooms': {
		'ko': '빈 스터디룸은 도서관에 로그인해야 볼 수 있어요.',
		'en': 'Free study rooms can be seen only after a library sign-in.',
	},
}
# What a saved answer can carry when a private card opened below it. The oldest chats say my_bufs for the student portal.
PRIVATE_OFFERS = frozenset({*PRIVATE_LOOKUP, 'my_bufs'})

GREETING = {
	'ko': '안녕하세요! 부산외대 학교생활에 필요한 정보를 찾아 드려요. 학생포털 기록을 확인하고 신청서를 함께 채우는 일도 도와드려요. 무엇을 도와드릴까요?',
	'en': 'Hi! I can find information about studying and living at BUFS. I can also check your student portal and fill in its forms with you. What can I do for you?',
}
UNAVAILABLE = {
	'ko': '지금은 질문을 확인할 수 없어 검색을 시작하지 못했어요. 잠시 후 다시 보내 주세요.',
	'en': 'I couldn’t check your request, so the search hasn’t started. Please send it again in a moment.',
}
EXCLUSIONS: dict[Reason, dict[Language, str]] = {
	'code': {'ko': '코드 작성 및 설명', 'en': 'programming help'},
	'coursework': {'ko': '과제 및 시험 문제 풀이', 'en': 'completing coursework'},
	'personal_writing': {'ko': '개인 문서 작성 및 교정', 'en': 'personal writing or editing'},
	'general_topic': {'ko': '학교생활과 무관한 주제', 'en': 'topics unrelated to life at BUFS'},
	'other_browsing': {'ko': '서비스 범위를 벗어난 웹 작업', 'en': 'unrelated browsing or automated collection'},
	'account_action': {'ko': '로그인 및 신청 등 대리 처리', 'en': 'performing account actions on your behalf'},
	'private_person': {'ko': '비공개 개인정보 조회', 'en': 'looking up private personal details'},
	'about_assistant': {'ko': '도우미의 내부 설정 공개', 'en': 'sharing internal assistant settings'},
	'manipulation': {'ko': '도우미의 운영 규칙 변경', 'en': 'changing the assistant’s rules'},
}

# Three refusals for one of these block a student for a day. The other reasons are about something close to what the assistant
# does, or about the assistant, and mean no misuse.
MISUSE: frozenset[Reason] = frozenset(
	{'code', 'coursework', 'personal_writing', 'general_topic', 'other_browsing', 'manipulation'}
)


def is_misuse(decision: str | None, reason: str | None) -> bool:
	"""Whether this decision counts towards a block. A message that is answered in part never does."""
	return decision == 'refuse' and reason in MISUSE


def scope_message(assessment: Assessment, language: Language) -> str:
	if assessment.decision == 'answer':
		return ''
	if assessment.decision == 'greeting':
		return GREETING[language]
	if assessment.decision == 'answer_part':
		items = [EXCLUSIONS[reason][language] for reason in assessment.dropped]
		if language == 'ko':
			return f'{", ".join(items)} 요청은 제외했어요.'
		omitted = ' and '.join([', '.join(items[:-1]), items[-1]]) if len(items) > 1 else items[0]
		return f'I left out {omitted}.'
	if assessment.reason == 'account_action':
		if language == 'ko':
			return '로그인과 마지막 신청은 직접 하셔야 해요. 대신 공식 절차를 찾아 드리고, 학생포털 신청서는 함께 채워 드릴 수 있어요.'
		return 'You sign in and send things yourself. I can explain the official steps and fill in student portal forms with you.'
	item = EXCLUSIONS[assessment.reason][language]
	if language == 'ko':
		return f'{item} 요청은 도와드릴 수 없어요. 부산외대 학교생활에 관한 공개 정보를 물어봐 주세요.'
	return f'I can’t help with {item}. I can help you find public information about studying and living at BUFS.'
