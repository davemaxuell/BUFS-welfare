"""Names that a message can begin with: a skill, as in "/요약 <title or link>", or a university site, as in "@e-Class".

A skill says what to do. It is a few plain sentences for the agents, added to what they get for every question. A site says where to
look, and its private card opens at once. Code looks up the name, and only as the first word. What the message is about, what matters
in it and whether something is missing stays for the model to judge.
app/frontend/features/chat/skills.js offers the same names on the page.
"""

import json
from dataclasses import dataclass
from typing import Literal

from app.features.profile.profiles import Profile

Card = Literal['student_records', 'eclass', 'library', 'study_rooms']


@dataclass(frozen=True)
class Skill:
	names: tuple[str, str]  # Korean and English. Saved chats hold them as the student wrote them, so a name never changes
	goal: str  # for the intake: what they want to know
	reply: str  # for the agents that write the reply or look at it: what helps them most
	compares: bool = False  # whether the reply needs what the student saved about themselves


@dataclass(frozen=True)
class Site:
	card: Card  # the private card that opens at once, without a search
	names: tuple[str, str]  # as for a skill
	answers: bool = False  # whether this card can be asked the words behind the name
	once: tuple[str, ...] = ()  # its names from the time when it was a skill, which saved chats hold


SKILLS = (
	Skill(
		('요약', 'summary'),
		goal="""They want one notice, page or file in short. This source is the objective, so open it in start, and search only if no
listed link leads to it. One check is enough: whom it is for, what it offers or asks for, by when, what to prepare, and where to
apply or ask.""",
		reply="""They want this source in short, to see whether it concerns them and what to do. Say in one sentence what it is. Then
give what matters in it as short points, each with its name in bold: usually whom it is for, what it offers or asks for, by when,
what to prepare, and where to apply or ask. If the source leaves one of these open, say so. That is no gap to search for.""",
	),
	Skill(
		('자격', 'eligible'),
		goal="""They want to know whether they themselves meet the conditions. One check is enough: every condition, and what rules
somebody out. Conditions are public, so this is never a lookup of records only. In profile_used, name each saved detail that such a
condition can depend on.""",
		reply="""They want to know whether they themselves meet the conditions. Say first how it looks for them. Then go through the
conditions: what the source asks for, what student_details says about it, and whether they meet it. What student_details leaves
open they have to check themselves. Never guess it, and never promise that they will be chosen.""",
		compares=True,
	),
	Skill(
		('준비', 'checklist'),
		goal="""They want to get through an application or another procedure step by step. Check the steps in order, with what to
prepare and where to do each, and the dates and hours that go with them.""",
		reply="""They want steps to tick off. Give them in order, with what to prepare and by when, and say what the sources leave open.
If your output has the field application, it is for exactly this.""",
	),
)
SITES = (
	Site('student_records', ('학생포털', 'portal'), answers=True),
	Site('eclass', ('e-Class', 'e-Class'), answers=True, once=('과제', 'eclass')),
	Site('library', ('도서관', 'library'), once=('도서관', 'library')),
	Site('study_rooms', ('스터디룸', 'study-rooms')),
)
NAMES = {f'/{name}': skill for skill in SKILLS for name in skill.names}
SITE_NAMES = {f'@{name.lower()}': site for site in SITES for name in site.names} | {
	f'/{name}': site for site in SITES for name in site.once
}


def _first_word(message: str) -> str:
	return message.split(maxsplit=1)[0].lower() if message.strip() else ''


def called(message: str) -> Skill | None:
	"""The skill that a message begins with. Every other message is an ordinary question, or opens a card."""
	return NAMES.get(_first_word(message))


def card_of(message: str) -> Card | None:
	"""The card that this message opens at once. With words that its card cannot be asked, it is an ordinary question."""
	site = SITE_NAMES.get(_first_word(message))
	return site.card if site and (site.answers or len(message.split()) == 1) else None


def for_intake(skill: Skill | None) -> str:
	"""Follows the usual instructions of the intake. Nothing for an ordinary question."""
	if not skill:
		return ''
	# A detail in profile_missing would skip the question in clarification, and the search would not know what it is about.
	return (
		f'\n\nThe student called the skill /{skill.names[0]} (/{skill.names[1]}), which settles what they want. {skill.goal}\n'
		'The words after the name, an attached notice or the conversation say what it is about. If nothing does, ask for that '
		'first: name it in unknowns, ask for it in clarification and leave profile_missing empty. A skill does not change what '
		'is in scope.'
	)


def for_reply(skill: Skill | None, profile: Profile) -> str:
	"""Follows the usual task of the agents that write the reply or look at it, all of them on Gemini. A reader never gets it."""
	if not skill:
		return ''
	note = f'\n\nThe student called the skill /{skill.names[0]} (/{skill.names[1]}). {skill.reply}'
	if not skill.compares:
		return note
	# The free note can hold something private. The intake has already put what matters of it into the goal.
	details = {name: value for name, value in profile.facts().items() if name != 'note'}
	return (
		f'{note}\nstudent_details is what they saved about themselves. It needs no finding. Never search with it.\n'
		f'student_details (JSON)\n{json.dumps(details, ensure_ascii=False)}'
	)
