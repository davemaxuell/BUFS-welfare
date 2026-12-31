"""Compare the dates in a tracked checklist with the published deadlines of the same notices."""

from app.core.clock import seoul_now
from app.features import notices


def _index(items: list[dict]) -> dict[str, dict]:
	# An anchor moves within the same page. A query string can identify a different notice.
	return {item['url'].partition('#')[0]: item for item in items}


def lineup() -> dict[str, dict]:
	"""Read the last public check once for the whole list. A broken feed must not hide a student's progress."""
	try:
		panel = notices.view()
	except (notices.StateUnreadable, OSError):
		return {}
	return _index(panel['items'] + panel.get('standby', []))


def _source(result: dict, step: dict) -> str:
	if 'source' not in step:
		return ''
	return result['sources'][step['source']]['url'].partition('#')[0]


def _distinct_deadline(notice: dict) -> bool:
	day = notice.get('deadline')
	return bool(day) and all(step['day'] != day for step in notice.get('next_steps', []))


def bind(result: dict, attached: list[dict], current: dict[str, dict]) -> dict:
	"""Only follow a primary deadline when the citation and date agree. Never guess from an action's words."""
	originals = _index(attached)
	dates = {}
	for index, step in enumerate(result['application']['steps']):
		if not step.get('due'):
			continue
		url = _source(result, step)
		item = originals.get(url) or current.get(url)
		if not item or not _distinct_deadline(item) or item['deadline'] != step['due']:
			continue
		if step.get('time') and step['time'] != item.get('closes_at'):
			continue
		# An hour that only the notice states belongs to the same deadline. It is not a change to review.
		dates[str(index)] = {'key': item['key'], 'due': step['due'], 'time': item.get('closes_at')}
	return dates


def _stamp(day: str, hour: str | None) -> str:
	return day + 'T' + (hour or '')


def checklist(result: dict, dates: dict, current: dict[str, dict]) -> dict:
	"""Overlay approved dates on a newly decoded answer. Keep the original result and quotations in the chat."""
	application = result['application']
	today = seoul_now().date().isoformat()
	for index, step in enumerate(application['steps']):
		if not step.get('due'):
			continue
		url = step['source_url'] = _source(result, step)
		bound = dates.get(str(index))
		if not bound:
			continue
		step['notice'] = bound['key']
		if (step['due'], step.get('time')) != (bound['due'], bound['time']):
			step.update(due=bound['due'], time=bound['time'], revised=True)
		item = current.get(url)
		if not item or item['key'] != bound['key'] or not _distinct_deadline(item):
			# The list drops a notice the day after its deadline. There is nothing left to confirm then.
			if bound['due'] >= today:
				step['unconfirmed'] = True
			continue
		day, hour = item['deadline'], item.get('closes_at')
		old, new = _stamp(bound['due'], bound['time']), _stamp(day, hour)
		if old != new:
			step['proposal'] = {'due': day, 'time': hour, 'version': f'{old}>{new}'}
	return application
