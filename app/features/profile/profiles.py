"""What a student saved about themselves. One per browser, with no account behind it."""

from typing import Annotated, Literal, Self, get_args

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

AskableField = Literal[
	'department',
	'second_major',
	'entry_year',
	'expected_graduation',
	'year_of_study',
	'enrollment_status',
	'academic_track',
	'student_group',
	'nationality',
	'visa_type',
	'housing',
	'commute_mode',
	'current_focus',
	'interests',
	'target_countries',
	'languages_spoken',
	'languages_to_learn',
	'language_tests',
]
"""What a model may ask the student for."""
ProfileField = Literal[AskableField, 'note']
"""What a model may see. The name and avatar stay on the page alone."""
AvatarColor = Literal['gold', 'navy', 'forest', 'terracotta', 'rose', 'charcoal']
AvatarIcon = Literal['cap', 'globe', 'book', 'plane', 'rocket', 'chip', 'heart']
AcademicTrack = Literal['teaching', 'early_graduation', 'linked_micro', 'bs_ms']
CommuteMode = Literal['shuttle', 'subway', 'bus', 'car']
Focus = Literal['course_registration', 'scholarships', 'exchange', 'graduation', 'dormitory', 'career_prep']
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
TargetCountries = Annotated[
	tuple[Annotated[str, BeforeValidator(_tidy), Field(max_length=40)], ...], AfterValidator(_once), Field(max_length=5)
]
ExpectedGraduation = Annotated[Annotated[str, Field(pattern=r'^(199\d|20\d\d|2100)-(02|08)$')] | None, BeforeValidator(_tidy)]


class Profile(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True)

	name: _text(30) = None
	avatar_color: AvatarColor | None = None
	avatar_icon: AvatarIcon | None = None
	department: _text(60) = None
	second_major: _text(60) = None
	entry_year: Annotated[int, Field(strict=True, ge=1990, le=2100)] | None = None
	expected_graduation: ExpectedGraduation = None
	year_of_study: Literal['1', '2', '3', '4', 'graduate', 'exchange'] | None = None
	enrollment_status: Literal['enrolled', 'on_leave', 'graduating', 'transfer'] | None = None
	academic_track: Annotated[tuple[AcademicTrack, ...], AfterValidator(_once)] = ()
	student_group: Literal['domestic', 'international'] | None = None
	nationality: _text(40) = None
	visa_type: Literal['D-2', 'D-4', 'D-10', 'F', 'other'] | None = None
	housing: Literal['dormitory', 'off_campus', 'commuting'] | None = None
	commute_mode: CommuteMode | None = None
	current_focus: Annotated[tuple[Focus, ...], AfterValidator(_once)] = ()
	interests: Annotated[tuple[Interest, ...], AfterValidator(_once)] = ()
	target_countries: TargetCountries = ()
	languages_spoken: Languages = ()
	languages_to_learn: Languages = ()
	language_tests: LanguageTests = ()
	note: _text(200) = None

	@model_validator(mode='after')
	def check_conditional_fields(self) -> Self:
		if (self.nationality or self.visa_type) and self.student_group != 'international':
			raise ValueError('Only an international student has a nationality or visa type here.')
		if self.commute_mode and self.housing != 'commuting':
			raise ValueError('Only a commuting student has a commute mode here.')
		return self

	def changed(self, changes: object) -> 'Profile':
		"""This profile with only the named fields replaced. Conditional fields clear when their parent choice changes."""
		if not isinstance(changes, dict):
			raise ValueError('Changes are named fields.')
		profile = self.model_dump() | changes
		if profile['student_group'] != 'international':
			if not changes.get('nationality'):
				profile['nationality'] = None
			if not changes.get('visa_type'):
				profile['visa_type'] = None
		if profile['housing'] != 'commuting' and not changes.get('commute_mode'):
			profile['commute_mode'] = None
		return Profile.model_validate(profile)

	def facts(self) -> dict:
		"""The details that were given, without the name or avatar."""
		return {
			field: value for field, value in self.model_dump(mode='json', include=set(get_args(ProfileField))).items() if value
		}

	def lacks(self, field: AskableField) -> bool:
		"""The field is empty and could be filled in as the profile stands."""
		if getattr(self, field):
			return False
		if field in ('nationality', 'visa_type'):
			return self.student_group == 'international'
		if field == 'commute_mode':
			return self.housing == 'commuting'
		return True
