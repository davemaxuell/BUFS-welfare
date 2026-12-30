"""A question as the research gets it."""

import json
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Literal

from app.core.personal_data import PRIVATE
from app.features.profile.profiles import Profile
from app.research.evidence.answer_images import AnswerImages

Language = Literal['ko', 'en']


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
	# Present for a live chat only. Never serialized in a prompt or an evaluation trace.
	answer_images: AnswerImages | None = field(default=None, compare=False, repr=False)
	# Kept out of prompt(): only intake reads it, and later stages see what intake put in the goal.
	profile: Profile = Profile()
	# Only a standalone question explicitly submitted as public can go to a second provider.
	public_only: bool = False

	def as_public(self) -> 'Question':
		"""Discard the profile even when a link or identifier requires the Google path."""
		if self.history or self.approved_history or self.retry:
			raise ValueError('A public-only question starts a new chat.')
		identifying = '://' in self.text or '@' in self.text or any(pattern.search(self.text) for pattern, _ in PRIVATE)
		return replace(self, profile=Profile(), public_only=not identifying)

	def prompt(self, *, for_browser: bool = False) -> str:
		history = self.approved_history if for_browser else self.history
		prompt: dict[str, object] = {'history': history}
		if self.notices:
			prompt['background_notices'] = self.notices
		if self.retry:
			prompt['retry'] = True
		prompt['latest_user_message'] = self.text
		return json.dumps(prompt, ensure_ascii=False)
