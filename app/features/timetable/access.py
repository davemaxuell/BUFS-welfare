"""Only sample and student-supplied timetables are available until BUFS grants read access."""

from dataclasses import dataclass
from datetime import time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .demo import example
from .timetable import Meeting, Registration, Season, Section, Slot, Term, Timetable

Source = Literal['pine', 'sea', 'manual']
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=90)]


class Input(BaseModel):
	model_config = ConfigDict(extra='forbid', strict=True, frozen=True)


class Row(Input):
	title: Label
	weekday: int = Field(ge=0, le=6)
	start: str = Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
	room: Label | None = None
	online: bool = False


class Manual(Input):
	year: int = Field(ge=2000, le=2100)
	season: Season
	rows: list[Row] = Field(min_length=1, max_length=48)

	def table(self) -> Timetable:
		term = Term(self.year, self.season)
		registered, meetings = [], []
		for index, row in enumerate(dict.fromkeys(self.rows)):
			# Local rows stand alone. Don't link a typed title to a university section.
			key = Section(term, f'local-{index}', '')
			registered.append(Registration(key, row.title))
			meetings.append(
				Meeting(key, Slot(row.weekday, time.fromisoformat(row.start)), None if row.online else row.room, row.online)
			)
		return Timetable(term, tuple(registered), tuple(meetings))


@dataclass(frozen=True, slots=True, repr=False)
class LocalReader:
	table: Timetable

	async def read_timetable(self) -> Timetable:
		return self.table


def authorize_local(source: Source, manual: Manual | None) -> LocalReader:
	"""An explicit choice to use sample or entered data never signs the student into BUFS."""
	if source == 'manual' and manual is not None:
		return LocalReader(manual.table())
	if source in ('pine', 'sea') and manual is None:
		return LocalReader(example(source))
	raise ValueError('The selection and input do not match.')
