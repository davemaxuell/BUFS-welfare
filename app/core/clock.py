"""The time in Korea."""

from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9), 'KST')  # Korea keeps no daylight saving time


def seoul_now() -> datetime:
	return datetime.now(KST)
