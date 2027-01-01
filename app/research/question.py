"""A question as the research gets it."""

import json
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from app.features.profile.profiles import Profile
from app.research.evidence.answer_images import AnswerImages
from app.research.skills import ROADMAP, Skill, called

Language = Literal['ko', 'en']


def skill_of(messages: Iterable[str]) -> Skill | None:
	"""The skill that the first of these messages to call one calls."""
	return next(filter(None, map(called, messages)), None)


def wants_roadmap(messages: Iterable[str]) -> bool:
	return skill_of(messages) is ROADMAP


@dataclass(frozen=True)
class Question:
	"""Keep the actual student message separate from prior, potentially excluded requests."""

	text: str
	language: Language = 'en'
	history: list[dict[str, str]] = field(default_factory=list)
	approved_history: list[dict[str, str]] = field(default_factory=list)
	# Server-only, never included in either model prompt.
	image_transcripts: OrderedDict[str, bytes] | None = field(default=None, compare=False, repr=False)
	# Snapshots of the notices the student attached to this message. Earlier turns carry theirs inside history.
	notices: tuple[dict, ...] = ()
	# The student asked this question again because the earlier answer did not help.
	retry: bool = False
	# This retry is the student's choice to search without the detail that the last turn asked for.
	skipped: bool = False
	# The student chose to wait longer for a fuller answer. Only the research team reads it, so it is in no prompt of this file.
	thorough: bool = False
	# Present for a live chat only. Never serialized in a prompt or an evaluation trace.
	answer_images: AnswerImages | None = field(default=None, compare=False, repr=False)
	# Kept out of prompt(): only intake reads it, and later stages see what intake put in the goal. A skill that compares
	# conditions with it hands it to the agents that write the reply as well.
	profile: Profile = Profile()
	# Do not stop the next turn for another intake question, even after a page reload.
	after_clarification: bool = False
	# Earlier messages that this one replies for or repeats, the newest first. They can hold the name of the skill.
	goes_on_with: tuple[str, ...] = ()
	# The latest roadmap of this chat with its sources. Kept out of prompt(): only the agent that changes it gets it.
	roadmap: dict | None = field(default=None, compare=False, repr=False)

	@property
	def skill(self) -> Skill | None:
		"""The skill that the student called, with this message or with the one that it goes on with."""
		return skill_of((self.text, *self.goes_on_with))

	@property
	def wants_roadmap(self) -> bool:
		return self.skill is ROADMAP

	def prompt(self, *, for_browser: bool = False) -> str:
		history = self.approved_history if for_browser else self.history
		prompt: dict[str, object] = {'history': history}
		if self.notices:
			prompt['background_notices'] = self.notices
		if self.skipped:
			prompt['detail_skipped'] = True
		elif self.retry:
			prompt['retry'] = True
		prompt['latest_user_message'] = self.text
		return json.dumps(prompt, ensure_ascii=False)
