"""A short-lived dialogue with Gemini. Browser access is scoped separately from sign-in."""

import asyncio
import contextlib
import re
import time
from dataclasses import dataclass, field, replace
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import UUID4, Field, StringConstraints, model_validator

from app.core.ai.private_gemini import infer
from app.core.sessions.connections import Conflict, Expired, PortalFailure
from app.core.sessions.failures import FAILURES
from app.core.sessions.visit import SIGN_IN_SECONDS, close_window
from app.core.sessions.wire import Input
from app.core.spending import payer
from app.features.student_portal.container.boundary import excerpts, valid_menu, valid_rows
from app.features.student_portal.container.catalog import FORMS, REPORTS, Access, describe, guides, public_question
from app.features.student_portal.container.view import MAX_LONG, MAX_OPTIONS, PART_LINES, mask, withhold
from app.features.student_portal.demo.examples import SAMPLES

from .bridge import PrivateBrowser
from .overview import Tour, about
from .reasoning import PURPOSE, REPLY, Purpose, Reply, Row, Talk, analyze, choose_menu, inquiry, laid_out, select, understand
from .research import FORM_LIMITS, MAX_ENTRIES, MAX_EVIDENCE, MAX_REPORTS, MESSAGE, Given, Investigation, Limits, Option, wording

MAX_SHARED = 2600
MAX_MEANT = 600
MAX_ASKED = 500
# Someone who writes a whole paragraph for a form in the chat should not be cut off.
MAX_REPLY = 2000
MAX_KEPT = 3
MAX_SAID = 14
# From here the student can say something new, also to correct what was understood.
ASKABLE = (
	'question',
	'consent',
	'general',
	'elsewhere',
	'unsupported',
	'clarify',
	'offline',
	'answered',
	'missing',
	'blocked',
	'ended',
	'overview',
)

# From here the page in question can be opened for the student, who looks at it themselves.
SHOWN_FROM = ('consent', 'answered', 'missing', 'blocked', 'manual')
# A new message belongs to what was asked before it.
FOLLOWED = ('consent', 'answered', 'missing', 'blocked', 'choose', 'submit', 'ended', 'overview', 'page')
# Other BUFS sites with a sign-in and a card of their own.
ELSEWHERE = {'Eclass': 'eclass', 'Library': 'library', 'StudyRooms': 'study_rooms'}

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_SHARED)]
Said = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REPLY)]
Index = Annotated[int, Field(ge=0, lt=PART_LINES)]


class StartRecords(Input):
	op: Literal['start_records']
	language: Literal['en', 'ko']


class Answer(Input):
	"""What the student chose or typed for one place of the form, by its position in the question."""

	place: Annotated[int, Field(ge=0, lt=MAX_ENTRIES)]
	option: Annotated[int, Field(ge=0, lt=MAX_OPTIONS)] | None = None
	text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_LONG)] | None = None

	@model_validator(mode='after')
	def one_kind(self):
		if (self.option is None) == (self.text is None):
			raise ValueError('Choose an option or give a text.')
		return self


class Command(Input):
	op: Literal['records']
	message_id: UUID4
	step: UUID4
	action: Literal[
		'plan',
		'personal',
		'research',
		'assist',
		'connect',
		'lookup',
		'resume',
		'verify',
		'excerpt',
		'scan',
		'sample',
		'share',
		'approve',
		'next',
		'again',
		'retry',
		'guide',
		'pick',
		'reply',
		'answer',
		'done',
		'leave',
		'stop',
		'continue',
		'fresh',
		'show',
	]
	text: Text | None = None
	selected: list[Index] | None = Field(default=None, min_length=1, max_length=PART_LINES)
	answers: list[Answer] | None = Field(default=None, min_length=1, max_length=MAX_ENTRIES)
	public_message_id: UUID4 | None = None
	# The chat message this card was opened from. What the student wrote up to it helps to understand them.
	about: UUID4 | None = None
	# What they wrote in the card before, also in a session that was lost. It never left their own tab since then.
	said: list[Said] | None = Field(default=None, min_length=1, max_length=MAX_SAID)
	pause_after_signin: bool = False
	# The web was searched first and left something open, so a general question may look at the portal too.
	searched: bool = False
	# The student chose to do a form together after they asked how to apply.
	helping: bool = False

	@model_validator(mode='after')
	def payload(self):
		if self.pause_after_signin and self.action != 'connect':
			raise ValueError('Cannot request a lookup and sign-in only together.')
		if (self.searched or self.helping or self.about or self.said) and self.action != 'plan':
			raise ValueError('Only a question can follow what was said before.')
		if (self.action in ('plan', 'share', 'reply', 'leave')) != bool(self.text):
			raise ValueError('Unexpected text.')
		if (self.action in ('approve', 'pick', 'continue')) != bool(self.selected) or (self.action == 'guide') != bool(
			self.public_message_id
		):
			raise ValueError('Unexpected selection.')
		if (self.action == 'answer') != bool(self.answers):
			raise ValueError('Unexpected answers.')
		if self.answers and len({answer.place for answer in self.answers}) != len(self.answers):
			raise ValueError('One answer for each place.')
		if self.selected and len(set(self.selected)) != len(self.selected):
			raise ValueError('Duplicate selection.')
		if self.action in ('pick', 'continue') and len(self.selected) != 1:
			raise ValueError('One choice at a time.')
		if (
			self.action in ('plan', 'leave')
			and len(self.text) > MAX_ASKED
			or self.action == 'reply'
			and len(self.text) > MAX_REPLY
		):
			raise ValueError('Question too long.')
		if self.action == 'share' and not excerpts(self.text):
			raise ValueError('Use short excerpts without identifiers.')
		return self


@dataclass(repr=False)
class Records:
	language: str
	step: UUID = field(default_factory=uuid4)
	stage: str = 'question'
	question: str = ''
	previous: str = ''
	# Counts the questions, so that the page knows when a new one began.
	topic: int = 0
	report: str = ''
	open_report: str = ''
	related: tuple[str, ...] = ()
	tried: tuple[str, ...] = ()
	mode: str = ''
	bridge: PrivateBrowser | None = None
	demo: bool = False
	samples_only: bool = False
	live: bool = False
	progress: str = ''
	login_deadline: float = 0
	recheck: asyncio.Event = field(default_factory=asyncio.Event)
	verified: bool = False
	sign_in_only: bool = False
	authorized_report: str = ''
	authorized_scope: tuple[str, ...] = ()
	limits: Limits = field(default_factory=Limits)
	candidates: list[Row] = field(default_factory=list)
	approved: list[Row] = field(default_factory=list)
	public: str = ''
	alternate: str = ''
	# A lookup that waits for the student to say which one they mean.
	paused: Investigation | None = None
	meant: str = ''
	searched: bool = False
	# The student asked for help with a form. They check it and send it themselves.
	filling: bool = False
	# The page is only to be opened for the student. Nothing of it is read.
	showing: bool = False
	# The language the student writes in. The page around the chat can be set to another one.
	speaks: str = ''
	talk: Talk = field(default_factory=Talk)
	# What the same message asked for besides, to be offered once this is done.
	later: str = ''
	# Forms that were left for something else, by page. Everything the student said for them is still known.
	kept: dict[str, Investigation] = field(default_factory=dict)
	# The pages the student agreed to for this question, for another try.
	allowed: tuple[str, ...] = ()
	# The form pages to look through for what is open now, and what they said.
	tour: tuple[str, ...] = ()
	open_now: list[dict] = field(default_factory=list)
	# The lookup ended on a printed document, and the student may take it home.
	paper: bool = False
	# What the student sees now. A question in between changes nothing about it.
	shown: dict = field(default_factory=dict)
	revoked: bool = False

	def __post_init__(self):
		if self.samples_only:
			self.mode = 'sample'

	def revoke(self):
		self.revoked = True
		self.verified = False
		self.sign_in_only = False
		self.login_deadline = 0
		self.recheck.clear()
		self.progress = self.report = self.open_report = self.alternate = ''
		self.tried = ()
		self.authorized_report = ''
		self.authorized_scope = self.related = ()
		self.candidates.clear()
		self.approved.clear()
		self.paused = None
		self.previous = self.question = self.public = self.meant = self.later = ''
		self.filling = self.paper = self.showing = False
		self.talk, self.allowed, self.tour, self.shown = Talk(), (), (), {}
		self.kept.clear()
		self.open_now.clear()
		if self.bridge:
			bridge, self.bridge = self.bridge, None
			return close_window(bridge)

	@property
	def tongue(self) -> str:
		return self.speaks or ('Korean' if self.language == 'ko' else 'English')

	@property
	def showable(self) -> bool:
		"""Whether the page in question can be opened for the student."""
		return self.live and bool(self.report) and self.mode in ('', 'portal') and self.stage in SHOWN_FROM

	def login_expired(self):
		return bool(self.login_deadline and time.monotonic() >= self.login_deadline)

	async def check(self):
		if self.verified and (not self.bridge or not await self.bridge.valid()):
			raise PortalFailure(getattr(self.bridge, 'failure', 'unconfirmed'))
		# A disconnect can complete while the browser is checking the grant.
		if self.revoked:
			raise Expired

	def current_progress(self):
		if self.verified and getattr(self.bridge, 'rechecking', False):
			return 'revalidating'
		return self.progress

	def view(self, stage: str, **extra):
		if self.revoked:
			raise Expired
		self.step = uuid4()
		self.stage = stage
		self.paper = self.paper and stage in ('answered', 'blocked')
		self.progress = 'waiting' if stage == 'waiting' else ''
		data = {
			'stage': stage,
			'step': str(self.step),
			'topic': self.topic,
			'connected': self.verified,
			'mode': self.mode,
			**extra,
		}
		if self.mode in ('', 'portal'):
			if self.live:
				data['live'] = True
			elif self.demo:
				data['demo'] = True
		if stage == 'waiting' and self.sign_in_only:
			data['sign_in_only'] = True
		if stage == 'consent' and self.mode == 'sample':
			data['sample_available'] = self.report in SAMPLES
		if self.filling:
			data['filling'] = True
		if self.showing:
			data['showing'] = True
		if self.showable and (self.verified or stage == 'consent'):
			data['can_show'] = True
		if self.paper:
			data['paper'] = True
		if self.question:
			data['question'] = self.question
		if self.tour and stage in ('consent', 'waiting'):
			data['tour'] = [describe(key) for key in self.tour]
		if self.report:
			data['report'] = describe(self.report)
			if self.related and stage in ('consent', 'waiting'):
				data['related'] = [describe(key) for key in self.related]
			data['guides'] = guides([*self.tried, self.report], self.language)
			if stage == 'consent' and not self.tried and not self.mode and not self.searched:
				if self.public:
					data['researched'] = True
				else:
					data['public_question'] = public_question(self.report, self.language)
		if stage == 'review':
			data['rows'] = [row.text for row in self.candidates]
			data['origin'] = self.candidates[0].origin
			data['can_scan'] = self.verified and self.open_report == self.report
		if stage == 'blocked' and self.allowed:
			data['can_retry'] = True
		if stage == 'missing':
			data['selected_rows'] = [item.display() for item in self.approved]
			if self.alternate:
				data['alternate'] = describe(self.alternate)
		if self.later:
			data['later'] = self.later
		if self.kept and self.verified:
			data['kept'] = [{**describe(key), **({'sent': True} if agent.sent else {})} for key, agent in self.kept.items()]
		self.shown = data
		return data

	def keep(self, agent: Investigation | None):
		"""Set a form aside that the student may want to go on with."""
		if agent and agent.filling:
			key = agent.scope[0]
			self.kept.pop(key, None)
			self.kept[key] = agent
			for old in list(self.kept)[:-MAX_KEPT]:
				del self.kept[old]

	def begin(self, question: str, previous: str = ''):
		self.question, self.previous = question, previous
		self.topic += 1

	@staticmethod
	def count_question():
		"""Another question than the one that is open. Only this counts for the day, so what was begun can be finished. It comes
		before anything is closed for the new question, because at the limit everything stays as it is."""
		if student := payer():
			student.begin()

	async def plan(self, model, text: str, *, clarified=False, searched=False, helping=False, talk: Talk | None = None):
		# Numbers such as a bank account never reach the model. A draft goes back as the student wrote it.
		wrote, text = text, withhold(text)
		prior = self.question if self.stage in FOLLOWED else ''
		if prior and self.meant:
			prior = f'{prior} ({self.meant})'
		self.keep(self.paused)
		self.paused, self.meant, self.searched, self.allowed, self.tour = None, '', searched, (), ()
		self.filling = self.showing = False
		self.talk = talk or replace(self.talk, meaning='')
		if text == self.later:
			self.later = ''
		if clarified:
			purpose = await infer(model, PURPOSE, inquiry(text), Purpose)
			if not purpose:
				return self.view('offline', draft=wrote)
			if purpose.operation != 'Class' and (purpose.actor != 'Self' or purpose.operation != 'Read'):
				return self.view(
					'unsupported' if purpose.actor == 'Other' or purpose.operation in ('Change', 'Unsafe') else 'general'
				)
		context = 'I want a read-only lookup in the student portal with my own account.' if clarified else prior
		decision = await understand(model, text, context, self.talk)
		if not decision:
			return self.view('offline', draft=wrote)
		if re.fullmatch(r'[A-Z][A-Za-z ()-]{2,30}', decision.language):
			self.speaks = decision.language
		first, later = wording(decision.first, MAX_ASKED), wording(decision.later, MAX_ASKED)
		if first and later:
			# What is said in one breath belongs together, so the first wish may rest on the whole message.
			self.talk = replace(self.talk, said=(*self.talk.said, text))
			text, self.later = first, later
		if decision.intent == 'Fill' or (helping and decision.intent == 'General'):
			return await self.plan_form(model, text, prior, wrote)
		if decision.intent == 'Overview':
			return await self.plan_tour(model, text, prior, wrote)
		if decision.intent == 'Show':
			return await self.plan_page(model, text, prior, wrote)
		if decision.intent not in ('Own', 'Class') and not (searched and decision.intent == 'General'):
			self.begin(text)
			self.report = self.public = ''
			self.approved.clear()
			self.tried = ()
			if decision.intent in ELSEWHERE:
				return self.view('elsewhere', site=ELSEWHERE[decision.intent])
			public = wording(withhold(decision.public), MAX_ASKED) if decision.intent == 'General' else ''
			return self.view(
				{'General': 'general', 'Forbidden': 'unsupported', 'Unclear': 'clarify'}[decision.intent],
				can_clarify=not clarified,
				**({'public': public} if public else {}),
			)
		if prior and self.approved:
			# A follow-up may already be answered by the rows the student shared.
			result = await analyze(model, text, self.approved, self.tongue, prior, self.public, talk=self.talk)
			if result is None:
				return self.view('offline', draft=wrote)
			if result.get('answer'):
				self.begin(text, prior)
				return self.view('answered', **result)
		selection = await select(model, text, prior, talk=self.talk)
		if not selection:
			return self.view('offline', draft=wrote)
		key = selection.source
		self.begin(text, prior)
		self.alternate = ''
		if key == 'Unknown':
			self.report = self.public = ''
			self.approved.clear()
			self.tried = ()
			return self.view('clarify')
		if prior and key == self.report and self.approved and not self.verified:
			return await self.missing(model)
		self.approved.clear()
		self.tried = ()
		self.report = key
		self.related = tuple(selection.related)
		self.public = ''
		return self.view('consent')

	async def plan_form(self, model, text, prior, wrote):
		"""Offer to fill in one of the forms the student may get help with. Any other change stays theirs."""
		selection = await select(model, text, prior, among=FORMS, talk=self.talk)
		if not selection:
			return self.view('offline', draft=wrote)
		self.begin(text, prior)
		self.report = self.public = self.alternate = ''
		self.approved.clear()
		self.tried = self.related = ()
		if selection.source == 'Unknown':
			return self.view('unsupported', can_clarify=True)
		self.report, self.related, self.filling = selection.source, tuple(selection.related), True
		return self.view('consent')

	async def plan_page(self, model, text, prior, wrote):
		"""Open a page for the student, who looks at it or uses it alone. That works for every page of the portal."""
		selection = await select(model, text, prior, talk=self.talk)
		if not selection:
			return self.view('offline', draft=wrote)
		self.begin(text, prior)
		self.report = self.public = self.alternate = ''
		self.approved.clear()
		self.tried = self.related = ()
		if selection.source == 'Unknown':
			return self.view('clarify')
		self.report, self.showing = selection.source, self.live
		# Nothing of the page goes anywhere, so there is nothing to agree to once the student is signed in.
		return await self.show() if self.showing and self.verified else self.view('consent')

	async def show(self):
		"""The student gets a page of the portal to themselves. Neither the assistant nor anyone else reads it."""
		self.showing, self.progress = False, 'opening'
		opened = await self.bridge.show(self.report)
		await self.check()
		# Whatever the assistant had open before is gone.
		self.open_report = ''
		if not opened:
			return self.view('blocked', issue='page', checked=[describe(self.report)])
		# What they type on a page with places is lost when it is closed, so they are asked first.
		return self.view('page', typing=REPORTS[self.report].access is not Access.OPEN)

	async def plan_tour(self, model, text, prior, wrote):
		"""Offer to look through the form pages for what is open now."""
		pages = await about(model, text, self.talk)
		if not pages:
			return self.view('offline', draft=wrote)
		self.begin(text, prior)
		self.report = self.public = self.alternate = ''
		self.approved.clear()
		self.tried = self.related = ()
		self.tour = pages
		return self.view('consent')

	async def look_around(self, model):
		"""Open each page once. Which one to go on with is the student's choice."""
		pages, self.tour = self.tour, ()
		self.authorized_report, self.authorized_scope = '', ()
		if not self.verified or not self.bridge or not pages:
			raise Expired
		self.open_now = await Tour(self.explorer(model, pages), pages).run()
		# The tour left the browser on some other page than the last report.
		self.open_report = ''
		return self.view('overview', pages=self.open_now)

	async def fill_from(self, model, chosen: int):
		"""Help with one of the pages that the overview showed. The student chose it, so nothing else is asked first."""
		key = self.open_now[chosen]['report']['id']
		title = REPORTS[key]
		wish = f'{title.title} 작성을 도와주세요.' if self.tongue == 'Korean' else f'Help me fill in “{title.en}”.'
		self.begin(wish, self.question)
		self.report, self.filling = key, True
		self.authorized_report, self.authorized_scope = key, (key,)
		return await self.investigate(model)

	async def use_excerpt(self):
		# Keep fictional rows and student-provided evidence in separate sessions.
		if self.mode == 'portal':
			self.verified = self.sign_in_only = False
			self.login_deadline = 0
			self.recheck.clear()
			self.authorized_report = self.open_report = self.alternate = self.previous = ''
			self.authorized_scope = self.tried = self.related = self.allowed = ()
			self.candidates.clear()
			self.approved.clear()
			self.kept.clear()
			bridge, self.bridge = self.bridge, None
			if bridge:
				await close_window(bridge)
		self.mode = 'shared'

	def preview(self, lines, origin):
		self.candidates = [Row(self.report, line, origin) for line in lines]
		return self.view('review')

	def phase(self, progress):
		if self.revoked:
			raise Expired
		self.progress = progress

	async def investigate(self, model):
		scope, self.authorized_scope = self.authorized_scope, ()
		review_first = not self.authorized_report
		self.authorized_report = ''
		if not self.verified or not self.bridge or not scope or scope[0] != self.report:
			raise Expired
		self.allowed = () if review_first or self.filling else scope
		if self.filling:
			# The student starts this form anew, so an earlier attempt at it is over.
			self.kept.pop(scope[0], None)
		agent = self.explorer(
			model,
			scope,
			public=self.public,
			# Lines from before say nothing about the form as it is now.
			retained=() if self.filling else tuple(self.approved),
			limits=FORM_LIMITS if self.filling else self.limits,
			review_first=review_first,
			filling=self.filling,
		)
		return await self.settle(agent, await agent.run())

	def explorer(self, model, scope: tuple[str, ...], **more) -> Investigation:
		return Investigation(
			browser=self.bridge,
			model=model,
			check=self.check,
			progress=self.phase,
			scope=scope,
			question=self.question,
			language=self.language,
			speaks=self.speaks,
			previous=self.previous,
			talk=self.talk,
			**more,
		)

	async def settle(self, agent, result):
		await self.check()
		# While a form is filled in, another record can be the last page that was looked at.
		self.open_report, self.report = result.report, agent.scope[0] if agent.filling else result.report
		self.related = ()
		self.tried = tuple(dict.fromkeys((*self.tried, *result.tried)))
		# A message box speaks of one moment only, so a later question cannot rest on it.
		self.approved.extend(row for row in result.rows if row not in self.approved and not row.text.startswith(MESSAGE))
		if result.question:
			self.paused = agent
			return self.ask_back()
		if result.handover:
			self.paused = agent
			return self.view('submit', ask=result.handover.text, filled=list(result.handover.filled))
		if self.live and not result.review:
			# Only the browser knows whether a document is open. The student decides whether to take it.
			self.paper = await self.bridge.has_paper(result.report)
			await self.check()
		if result.answer:
			return self.view('answered', **result.answer)
		if result.review:
			self.candidates = result.review
			self.report = result.review[0].report
			return self.view('review')
		found = [] if self.filling else [row for row in result.rows if not row.text.startswith(MESSAGE)]
		self.keep(agent)
		return self.view(
			'blocked',
			issue=result.issue,
			checked=[describe(key) for key in result.tried],
			**({'found': laid_out(found)} if found else {}),
			**({'looked': [row.text for row in agent.searched]} if agent.searched and not self.filling else {}),
		)

	async def heard(self, model, text: str) -> Reply | None:
		"""What the student's message does to the question or the page that is open, or None when the model gave nothing."""
		if self.stage == 'page':
			page = REPORTS[self.report]
			said = f'I opened the page “{page.title} / {page.en}” for you. I cannot see what is on it.'
		else:
			told = self.paused.result
			said = (told.question or told.handover).text
		data = {
			'assistant_said': said,
			'filling_in_a_form': self.filling,
			**inquiry(text, self.question),
		}
		reply = await infer(model, REPLY, data, Reply)
		await self.check()
		return reply

	def aside(self, reply: Reply | None) -> dict | None:
		"""What is open here stays as it is, because the message was a public question in between, which is answered outside.
		So it does when nobody understood the message. Taking a form back for that could cost the student what they typed."""
		if not reply:
			return {**self.shown, 'unheard': True}
		question = wording(withhold(reply.public), MAX_ASKED) if reply.kind == 'General' else ''
		return {**self.shown, 'aside': question} if question else None

	async def anything_sent(self):
		"""Note whether something left the form while the student has it. Nobody looks at what it was."""
		self.paused.sent |= not await self.bridge.unsent()
		await self.check()

	async def take_back(self):
		"""End the student's turn on the page, so that nothing can be sent from it any more."""
		if self.stage == 'submit':
			await self.anything_sent()
			await self.bridge.navigate('reclaim', self.report, filling=True)
			await self.check()
		elif self.stage == 'page':
			await self.bridge.hide()
			await self.check()

	async def stop(self):
		"""The student wants to leave it at that. What was said is kept, in case they come back to it."""
		# They can have sent something at every turn they had, also when the assistant has asked something else since then.
		handed = self.stage == 'submit' or any('form_was_shown' in turn for turn in self.paused.asked)
		await self.take_back()
		self.keep(self.paused)
		self.paused = None
		return self.view('ended', handed=handed)

	async def fresh(self):
		"""Begin a new talk without signing in again."""
		await self.take_back()
		self.keep(self.paused)
		self.begin('')
		self.report = self.public = self.alternate = self.meant = self.later = ''
		self.paused, self.filling, self.searched = None, False, False
		self.tried = self.related = self.allowed = self.tour = ()
		self.talk = Talk()
		self.approved.clear()
		self.candidates.clear()
		if self.mode != 'portal' and not self.samples_only:
			self.mode = ''
		return self.view('question')

	async def go_on(self, key: str):
		"""Take up a form that was left for something else."""
		await self.take_back()
		self.keep(self.paused)
		agent = self.kept.pop(key)
		self.paused, self.filling, self.searched = None, True, False
		self.begin(agent.question, agent.previous)
		self.report = key
		self.public = self.alternate = ''
		self.meant = '; '.join(turn['student'] for turn in agent.asked)[-MAX_MEANT:]
		self.tried = self.related = ()
		self.approved.clear()
		return await self.settle(agent, await agent.afresh())

	def ask_back(self):
		question = self.paused.result.question
		return self.view(
			'choose',
			ask=question.text,
			choices=[option.label for option in question.options],
			**({'fields': list(question.fields)} if question.fields else {}),
		)

	async def give_back(self, reply: str = ''):
		"""The student is done with the form on the page, or wants something in it changed."""
		agent, self.paused = self.paused, None
		self.approved = [row for row in self.approved if REPORTS[row.report].access is not Access.FILL]
		self.meant = '; '.join(filter(None, [self.meant, reply]))[-MAX_MEANT:]
		return await self.settle(agent, await agent.give_back(reply))

	async def fill_in(self, answers: list[Answer]):
		"""The student answered in the places that the question showed. They go into the form as they are."""
		fields = self.paused.result.question.fields
		given, said = [], []
		for answer in sorted(answers, key=lambda one: one.place):
			if answer.place >= len(fields):
				raise Conflict
			place = fields[answer.place]
			if answer.option is None if place['options'] else answer.text is None:
				raise Conflict
			if answer.option is not None and answer.option >= len(place['options']):
				raise Conflict
			# Paragraphs stay as the student wrote them where a place has room for them.
			text = '\n'.join(' '.join(line.split()) for line in (answer.text or '').splitlines())
			if place.get('type') != 'long':
				text = ' '.join(text.split())
			given.append(Given(answer.place, answer.option, text))
			words = withhold(text, amount=place.get('type') == 'number')
			said.append(f'{place["label"]}: {words or place["options"][answer.option]}')
		return await self.carry_on('\n'.join(said), given=tuple(given))

	async def carry_on(self, reply: str, option: Option | None = None, given: tuple[Given, ...] = ()):
		agent, self.paused = self.paused, None
		self.meant = '; '.join(filter(None, [self.meant, reply]))[-MAX_MEANT:]
		return await self.settle(agent, await agent.resume(reply, option.row if option else None, given))

	async def visit(self, navigate: bool, model=None):
		if navigate and self.showing:
			return await self.show()
		if navigate and self.tour:
			return await self.look_around(model)
		if navigate and self.authorized_scope:
			return await self.investigate(model)
		self.progress = 'reading'
		# Consume this permission once, even when the report cannot be opened.
		grant, self.authorized_report = self.authorized_report, ''
		result = await self.bridge.read(self.report, navigate=navigate)
		await self.check()
		if result['state'] == 'menu':
			if not (navigate and REPORTS[self.report].readable and valid_menu(result.get('options'))):
				raise Expired
			self.progress = 'exploring'
			choice = await choose_menu(model, self.report, result['options'])
			await self.check()
			self.progress = 'reading'
			result = await self.bridge.explore(self.report, choice or 0)
			await self.check()
		if result['state'] == 'expired':
			raise Expired
		if navigate:
			self.open_report = self.report
		if result['state'] == 'review' and valid_rows(result.get('rows')):
			lines = [mask(line, REPORTS[self.report].public) for line in result['rows']]
			if navigate and grant == self.report and result.get('targeted') is True:
				if self.fits(lines):
					self.approved.extend(Row(self.report, line, 'portal') for line in lines)
					self.tried = (*self.tried, self.report)
					return await self.answer(model)
			return self.preview(lines, 'portal')
		self.candidates.clear()
		return self.view('manual', **({} if navigate else {'issue': 'empty'}))

	def fits(self, lines):
		return sum(len(row.text) for row in self.approved) + sum(map(len, lines)) <= MAX_EVIDENCE

	async def connect(self, factory, model, automatic: bool, *, sign_in_only=False, research=False):
		if automatic and not self.tour and (self.showing or not REPORTS[self.report].readable):
			raise Conflict
		if self.tour and not (research or sign_in_only):
			raise Conflict
		if factory is None:
			raise Conflict
		if self.filling and not (research or sign_in_only):
			# The agent has to read a form to fill it in.
			raise Conflict
		if sign_in_only and (self.mode or self.bridge or self.verified or automatic):
			raise Conflict
		self.authorized_report = self.report if automatic else ''
		self.authorized_scope = (self.report, *self.related) if automatic and research and not self.tour else ()
		preview = self.live and not (automatic or sign_in_only or self.tour or self.showing)
		if preview and REPORTS[self.report].readable:
			# Same read-only controls in preview mode. No row may be sent before selection.
			self.authorized_scope = (self.report,)
		if self.verified:
			return await self.visit(True, model)
		self.bridge = factory()
		self.bridge.language = self.language
		try:
			await self.bridge.open()
		except Exception:
			self.authorized_report = ''
			self.authorized_scope = ()
			if self.bridge:
				await close_window(self.bridge)
				self.bridge = None
			return self.view('consent', issue='browser')
		await self.check()
		self.mode = 'portal'
		self.sign_in_only = sign_in_only
		self.recheck.clear()
		self.login_deadline = time.monotonic() + SIGN_IN_SECONDS
		return self.view('waiting')

	async def show_this(self, factory, model):
		"""The student wants to see the page in question themselves."""
		if not self.verified:
			self.showing, self.filling = True, False
			return await self.connect(factory, model, False)
		if self.stage != 'consent':
			page = REPORTS[self.report]
			wish = f'‘{page.title}’ 화면을 열어 주세요.' if self.tongue == 'Korean' else f'Open “{page.en}” for me.'
			self.begin(wish, self.question)
		self.filling = False
		return await self.show()

	async def put_away(self):
		"""The student is done with the page that they had to themselves."""
		await self.take_back()
		return self.view('ended', seen=True)

	def request_recheck(self, step: UUID) -> None:
		if self.revoked or self.login_expired():
			raise Expired
		if self.stage != 'waiting' or self.verified or self.step != step or not self.bridge or not self.login_deadline:
			raise Conflict
		# Wake the existing job. A button press is never proof of authentication.
		if self.progress != 'checking_login':
			self.progress = 'checking_login'
			self.recheck.set()

	async def resume(self, model, *, once=False):
		"""The student gets one sign-in deadline, even across retries and manual verification."""
		try:
			if self.login_expired() or not self.login_deadline:
				raise TimeoutError
			async with asyncio.timeout(self.login_deadline - time.monotonic()):
				while True:
					refresh = self.recheck.is_set()
					self.recheck.clear()
					confirmed = await self.bridge.verify(refresh=refresh)
					await self.check()
					if confirmed:
						break
					if refresh:
						self.progress = 'login_pending'
					if once:
						return self.view('waiting', issue='login')
					with contextlib.suppress(TimeoutError):
						await asyncio.wait_for(self.recheck.wait(), timeout=0.85)
					await self.check()
			await self.check()
			if self.login_expired():
				raise TimeoutError
		except (TimeoutError, RuntimeError):
			failure = getattr(self.bridge, 'failure', '')
			self.login_deadline = 0
			self.sign_in_only = False
			self.recheck.clear()
			self.authorized_report = ''
			self.authorized_scope = ()
			if self.bridge:
				await close_window(self.bridge)
				self.bridge = None
			self.mode = ''
			return self.view('consent', issue=failure if failure in FAILURES else 'login')
		self.login_deadline = 0
		self.recheck.clear()
		self.verified = True
		await self.check()
		if self.sign_in_only:
			# Displaying BUFS and confirming the session grant no access to a report.
			self.sign_in_only = False
			return self.view('consent', signed_in=True)
		return await self.visit(True, model)

	async def answer(self, model):
		await self.check()
		self.progress = 'reviewing'
		result = await analyze(model, self.question, self.approved, self.tongue, self.previous, self.public, talk=self.talk)
		if result is None:
			return self.view('offline_answer')
		if result.get('answer'):
			return self.view('answered', **result)
		return await self.missing(model)

	async def missing(self, model):
		self.alternate = ''
		if len(self.tried) < MAX_REPORTS:
			selection = await select(model, self.question, self.previous, self.tried, talk=self.talk)
			if selection and selection.source != 'Unknown':
				self.alternate = selection.source
		return self.view('missing')

	async def advance(self, command: Command, model, factory=None, public_lookup=None, talk=None):
		if self.step != command.step:
			raise Conflict
		await self.check()
		stage, action = self.stage, command.action
		if action == 'plan' and stage in ASKABLE:
			self.count_question()
			if talk and command.about:
				talk = talk(str(command.about), command.text)
			else:
				talk = None
			if command.said:
				talk = talk or replace(self.talk, said=())
				talk = replace(talk, said=(*talk.said, *map(withhold, command.said)))
			return await self.plan(model, command.text, searched=command.searched, helping=command.helping, talk=talk)
		if action == 'fresh' and stage not in ('question', 'waiting'):
			return await self.fresh()
		if action == 'continue' and stage != 'waiting' and self.verified:
			forms = list(self.kept)
			if command.selected[0] >= len(forms):
				raise Conflict
			return await self.go_on(forms[command.selected[0]])
		if action == 'show' and self.showable:
			return await self.show_this(factory, model)
		if action == 'personal' and stage in ('general', 'unsupported', 'clarify') and self.question:
			return await self.plan(model, self.question, clarified=True)
		if stage == 'consent':
			if action == 'guide' and not self.tried and not self.mode and not self.public and public_lookup:
				self.public = public_lookup(str(command.public_message_id), public_question(self.report, self.language))
				return self.view('consent', **({} if self.public else {'issue': 'guide'}))
			if action in ('connect', 'lookup', 'research') and self.mode in ('', 'portal'):
				return await self.connect(
					factory, model, action != 'connect', research=action == 'research', sign_in_only=command.pause_after_signin
				)
			if action == 'sample' and self.mode in ('', 'sample') and self.report in SAMPLES:
				self.mode = 'sample'
				return self.preview(SAMPLES[self.report], 'sample')
		if stage == 'choose' and self.paused:
			if action == 'pick':
				options = self.paused.result.question.options
				if command.selected[0] >= len(options):
					raise Conflict
				option = options[command.selected[0]]
				return await self.carry_on(option.row.text, option)
			if action == 'answer':
				return await self.fill_in(command.answers)
			if action == 'stop':
				return await self.stop()
			if action == 'reply':
				said = withhold(command.text)
				reply = await self.heard(model, said)
				if aside := self.aside(reply):
					return aside
				if reply.kind == 'New' and len(command.text) <= MAX_ASKED:
					self.count_question()
					return await self.plan(model, command.text)
				if reply.kind == 'Stop':
					return await self.stop()
				return await self.carry_on(said)
		if stage == 'submit' and self.paused:
			if action == 'done':
				await self.anything_sent()
				if not self.paused.sent and self.paused.result.handover.filled and 'unsent' not in self.shown:
					# Without anything sent there is no result to look for, so the form comes back to them once.
					self.shown = {**self.shown, 'unsent': True}
					return self.shown
				return await self.give_back()
			if action == 'stop':
				return await self.stop()
			if action == 'leave':
				self.count_question()
				# Another question ends the student's turn on the page first.
				await self.take_back()
				return await self.plan(model, command.text)
			if action == 'reply':
				said = withhold(command.text)
				reply = await self.heard(model, said)
				if aside := self.aside(reply):
					return aside
				if reply.kind == 'New' and len(command.text) <= MAX_ASKED:
					# What they typed on the page themselves would be lost, so they decide about it.
					return {**self.shown, 'leaving': command.text}
				if reply.kind == 'Stop':
					return await self.stop()
				await self.anything_sent()
				return await self.give_back(said)
		if stage == 'page':
			if action in ('done', 'stop'):
				return await self.put_away()
			if action == 'leave':
				self.count_question()
				await self.take_back()
				return await self.plan(model, command.text)
			if action == 'reply' and len(command.text) <= MAX_ASKED:
				reply = await self.heard(model, withhold(command.text))
				if aside := self.aside(reply):
					return aside
				if reply.kind == 'Stop':
					return await self.put_away()
				if REPORTS[self.report].access is not Access.OPEN:
					# They may be in the middle of something on it.
					return {**self.shown, 'leaving': command.text}
				self.count_question()
				await self.take_back()
				return await self.plan(model, command.text)
		if stage == 'waiting' and action == 'resume':
			return await self.resume(model)
		if stage == 'waiting' and action == 'verify' and not self.authorized_report:
			return await self.resume(model, once=True)
		if stage == 'waiting' and action == 'excerpt':
			await self.use_excerpt()
			return self.view('consent')
		if stage == 'overview' and action == 'pick' and self.verified:
			if command.selected[0] >= len(self.open_now):
				raise Conflict
			return await self.fill_from(model, command.selected[0])
		if action == 'assist' and self.verified and stage == 'blocked':
			result = await self.bridge.assist(self.report)
			await self.check()
			if result != {'state': 'manual'}:
				raise Expired
			return self.view('manual')
		if action == 'scan' and self.verified and self.open_report == self.report and stage in ('manual', 'review'):
			return await self.visit(False)
		if (
			action == 'share'
			and stage in ('consent', 'manual', 'review', 'blocked')
			and self.mode != 'sample'
			# A page is closed to the assistant because of the personal details on it, so its lines are not asked for either.
			and self.report
			and REPORTS[self.report].readable
		):
			await self.use_excerpt()
			return self.preview(excerpts(command.text), 'shared')
		if stage == 'review' and action == 'approve':
			if any(i >= len(self.candidates) for i in command.selected):
				raise Conflict
			rows = [self.candidates[i] for i in sorted(command.selected)]
			if not self.fits(row.text for row in rows):
				return self.view('review', issue='size')
			self.approved.extend(rows)
			self.candidates.clear()
			self.tried = tuple(key for key in self.tried if key != self.report) + (self.report,)
			return await self.answer(model)
		if action == 'retry' and stage == 'offline_answer':
			return await self.answer(model)
		if action == 'retry' and stage == 'blocked' and self.allowed and self.verified:
			# The same question on the same pages, so what the student agreed to still covers it.
			self.report, self.authorized_scope, self.authorized_report = self.allowed[0], self.allowed, self.allowed[0]
			self.tried = ()
			self.approved.clear()
			return await self.investigate(model)
		if action == 'next' and stage == 'missing' and self.alternate:
			self.report, self.alternate = self.alternate, ''
			self.related = ()
			return self.view('consent')
		if action == 'again' and stage == 'missing':
			self.candidates = [row for row in self.approved if row.report == self.report]
			self.approved = [row for row in self.approved if row.report != self.report]
			self.tried = self.tried[:-1]
			self.alternate = ''
			return self.view('review')
		raise Conflict
