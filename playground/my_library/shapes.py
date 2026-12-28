"""What may leave the private library container. Checked on both sides. Only these fields, and never a name, number or barcode."""

from datetime import date
from typing import Annotated, Generic, TypeVar

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Count = Annotated[int, Field(ge=0, le=100_000)]
# A time of one booking day. Hours after midnight go on as 24:00, 25:00 and so on.
Clock = Annotated[str, StringConstraints(pattern=r'^([0-3][0-9]|4[0-8]):[0-5]0$')]


class Fact(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True, strict=True)


class Loan(Fact):
	"""One borrowed book. A field is None when the library left it out or wrote it in a way nobody expected."""

	title: Text | None
	due: date | None
	charged: date | None
	extend: bool | None
	extended: Count | None
	waiting: Count | None


class Hold(Fact):
	title: Text | None
	state: Text | None
	# The last day the book waits on the pickup shelf.
	until: date | None
	order: Count | None


class Block(Fact):
	reason: Text | None
	first: date | None
	last: date | None


Row = TypeVar('Row', bound=Fact)


class Listed(Fact, Generic[Row]):
	# False when the library counts more or fewer than these rows, or when a row could not be read.
	whole: bool
	rows: tuple[Row, ...]


class Shelf(Fact):
	"""One reading. A list that could not be read is None, because an empty one would say that nothing is due."""

	taken: AwareDatetime
	loans: Listed[Loan] | None
	holds: Listed[Hold] | None
	blocks: Listed[Block] | None


class Stretch(Fact):
	first: Clock
	last: Clock


class Room(Fact):
	id: Annotated[int, Field(ge=1, le=1_000_000)]
	name: Text
	floor: Text | None
	least: Count | None
	most: Count | None
	# False when the library takes no booking for this room. why is then its own reason.
	open: bool
	why: Text | None
	free: tuple[Stretch, ...]


class Booking(Fact):
	room: Text
	day: date | None
	first: Clock | None
	last: Clock | None
	state: Text | None


class Missed(Fact):
	count: Count
	limit: Count | None


class Rooms(Fact):
	"""One day of the study rooms, with the student's own bookings. mine or missed is None when it could not be read."""

	taken: AwareDatetime
	day: date
	days: tuple[date, ...]
	whole: bool
	rows: tuple[Room, ...]
	mine: Listed[Booking] | None
	missed: Missed | None
