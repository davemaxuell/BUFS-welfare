"""What a student saved about themselves. One per browser, with no account behind it."""

from typing import Annotated, Literal, Self, get_args

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

AskableField = Literal[
	'department',
	'second_major',
	'entry_year',
	'year_of_study',
	'enrollment_status',
	'student_group',
	'nationality',
	'visa_type',
	'housing',
	'interests',
	'languages_spoken',
	'languages_to_learn',
	'language_tests',
]
"""What a model may ask the student for."""
ProfileField = Literal[AskableField, 'note']
"""What a model may see. The name and avatar stay on the page alone."""
AvatarColor = Literal['gold', 'navy', 'forest', 'terracotta', 'rose', 'charcoal']
AvatarIcon = Literal['cap', 'globe', 'book', 'plane', 'rocket', 'chip', 'heart']
Interest = Literal[
	'scholarships',
	'study_abroad',
	'careers',
	'careers_abroad',
	'startups',
	'certificates',
	'contests',
	'volunteering',
	'clubs_and_events',
	'campus_jobs',
	'graduate_school',
	'ai_and_digital',
]


def _tidy(value: object) -> object:
	return ' '.join(value.split()) or None if isinstance(value, str) else value


def _text(limit: int):
	# The limit sits on the inner string so it measures the tidied text and lets a blank one become None.
	return Annotated[Annotated[str, Field(max_length=limit)] | None, BeforeValidator(_tidy)]


def _once(values: tuple) -> tuple:
	return tuple(dict.fromkeys(values))


Languages = Annotated[
	tuple[Annotated[str, BeforeValidator(_tidy), Field(max_length=40)], ...], AfterValidator(_once), Field(max_length=8)
]
LanguageTests = Annotated[
	tuple[Annotated[str, BeforeValidator(_tidy), Field(max_length=40)], ...], AfterValidator(_once), Field(max_length=6)
]


class Profile(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True)

	name: _text(30) = None
	avatar_color: AvatarColor | None = None
	avatar_icon: AvatarIcon | None = None
	department: _text(60) = None
	second_major: _text(60) = None
	entry_year: Annotated[int, Field(strict=True, ge=1990, le=2100)] | None = None
	year_of_study: Literal['1', '2', '3', '4', 'graduate', 'exchange'] | None = None
	enrollment_status: Literal['enrolled', 'on_leave', 'graduating', 'transfer'] | None = None
	student_group: Literal['domestic', 'international'] | None = None
	nationality: _text(40) = None
	visa_type: Literal['D-2', 'D-4', 'D-10', 'F', 'other'] | None = None
	housing: Literal['dormitory', 'off_campus', 'commuting'] | None = None
	interests: Annotated[tuple[Interest, ...], AfterValidator(_once)] = ()
	languages_spoken: Languages = ()
	languages_to_learn: Languages = ()
	language_tests: LanguageTests = ()
	note: _text(200) = None

	@model_validator(mode='after')
	def check_international(self) -> Self:
		if (self.nationality or self.visa_type) and self.student_group != 'international':
			raise ValueError('Only an international student has a nationality or visa type here.')
		return self

	def changed(self, changes: object) -> 'Profile':
		"""This profile with only the named fields replaced. One that stops being an international student's loses nationality and visa."""
		if not isinstance(changes, dict):
			raise ValueError('Changes are named fields.')
		profile = self.model_dump() | changes
		if profile['student_group'] != 'international':
			if not changes.get('nationality'):
				profile['nationality'] = None
			if not changes.get('visa_type'):
				profile['visa_type'] = None
		return Profile.model_validate(profile)

	def facts(self) -> dict:
		"""The details that were given, without the name or avatar."""
		return {
			field: value for field, value in self.model_dump(mode='json', include=set(get_args(ProfileField))).items() if value
		}

	def lacks(self, field: AskableField) -> bool:
		"""The field is empty and could be filled in as the profile stands."""
		return not getattr(self, field) and (field not in ('nationality', 'visa_type') or self.student_group == 'international')
