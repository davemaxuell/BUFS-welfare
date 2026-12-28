"""Private grants, revocation and idempotency. No browser or persistent database."""

import asyncio
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.sessions import connections
from app.core.sessions.connections import Busy, Conflict, Expired, Sessions
from app.features.timetable.access import Manual, Row, authorize_local
from app.features.timetable.commands import read_table
from app.features.timetable.timetable import resolve


def connect(store, owner='browser', source='pine', manual=None):
	waiting = store.start(owner, source)
	return store.confirm(owner, waiting.proof, lambda source: authorize_local(source, manual)).proof


def sample(source):
	return authorize_local(source, None)


async def room(lookup):
	return {'room': resolve(await read_table(lookup)).classes[0].room}, 'next'


@pytest.mark.asyncio
async def test_waiting_never_starts_a_read_and_confirmation_is_single_use():
	store = Sessions()
	waiting = store.start('browser', 'pine')
	proof = waiting.proof
	with pytest.raises(Expired):
		await store.execute('browser', proof, str(uuid4()), b'next', room)
	assert not waiting.jobs and waiting.reader is None
	with pytest.raises(Expired):
		store.confirm('other', proof, sample)
	verified = store.confirm('browser', proof, sample)
	assert verified.proof != proof
	with pytest.raises(Expired):
		store.confirm('browser', proof, sample)
	with pytest.raises(Conflict):
		store.confirm('browser', verified.proof, sample)
	with pytest.raises(Expired):
		await store.execute('other', verified.proof, 'a', b'x', room)


@pytest.mark.asyncio
async def test_shared_message_ids_are_scoped_to_each_browser_during_concurrent_reads():
	store = Sessions()
	owners = [str(i) for i in range(16)]
	proofs = {
		owner: connect(
			store,
			owner,
			'manual',
			Manual(
				year=2026,
				season='fall',
				rows=[
					Row(title='Same course', weekday=1, start='10:00', room=f'Room {owner}'),
				],
			),
		)
		for owner in owners
	}

	async def ask(owner):
		with pytest.raises(Expired):
			await store.execute(owner, proofs[owners[int(owner) - 1]], 'same', b'next', room)
		return await store.execute(owner, proofs[owner], 'same', b'next', room)

	results = await asyncio.gather(*map(ask, owners))
	assert [reply['result']['room'] for reply in results] == [f'Room {owner}' for owner in owners]
	for key in ('conversation_id', 'run_id'):
		assert len({reply[key] for reply in results}) == len(owners)


@pytest.mark.asyncio
async def test_direct_control_replaces_slow_question_even_if_cancellation_is_ignored():
	store = Sessions()
	proof = connect(store)
	started, release = asyncio.Event(), asyncio.Event()

	async def slow(lookup):
		started.set()
		try:
			await release.wait()
		except asyncio.CancelledError:
			await release.wait()
		return {'action': 'tomorrow'}, 'tomorrow'

	task = asyncio.create_task(store.execute('browser', proof, 'slow', b'text', slow))
	await started.wait()
	with pytest.raises(Busy):
		await store.execute('browser', proof, 'fast', b'next', room, replaces='other')
	answer = await store.execute('browser', proof, 'fast', b'next', room, replaces='slow')
	assert answer['result']['room'] == 'B204'
	release.set()
	with pytest.raises(Conflict):
		await task
	with pytest.raises(Conflict):
		await store.execute('browser', proof, 'slow', b'text', slow)
	assert store.check('browser', proof).context == 'next'


@pytest.mark.asyncio
async def test_replayed_concurrent_messages_get_one_answer_and_id():
	store = Sessions()
	proof = connect(store)
	started = asyncio.Event()
	release = asyncio.Event()
	reads = []

	async def delayed(lookup):
		started.set()
		await release.wait()
		reads.append(1)
		return await room(lookup)

	async def submit():
		return await store.execute('browser', proof, 'one', b'next', delayed)

	first = asyncio.create_task(submit())
	await started.wait()
	second = asyncio.create_task(submit())
	await asyncio.sleep(0)
	with pytest.raises(Busy):
		await store.execute('browser', proof, 'two', b'other', delayed)
	with pytest.raises(Conflict):
		await store.execute('browser', proof, 'one', b'new', delayed)
	release.set()
	answer = await first
	assert answer == await second == await submit()
	assert reads == [1] and answer['result'] == {'room': 'B204'}
	again = await store.execute('browser', proof, 'two', b'tomorrow', room)
	assert again['run_id'] != answer['run_id']
	assert again['conversation_id'] == answer['conversation_id']


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['disconnect', 'change', 'expired'])
async def test_even_a_late_answer_that_ignores_cancellation_is_blocked(reason):
	now = [0]
	store = Sessions(clock=lambda: now[0])
	proof = connect(store)
	session = store.check('browser', proof)
	started, release = asyncio.Event(), asyncio.Event()

	async def slow(lookup):
		answer = await room(lookup)
		started.set()
		try:
			await release.wait()
		except asyncio.CancelledError:
			pass
		return answer

	task = asyncio.create_task(store.execute('browser', proof, 'id', b'x', slow))
	await started.wait()
	if reason == 'disconnect':
		store.clear('browser')
	elif reason == 'expired':
		now[0] = session.deadline
	else:
		new = connect(store, source='sea')
		assert (await store.execute('browser', new, 'id', b'x', room))['result'] == {'room': 'D301'}
	release.set()
	with pytest.raises(Expired):
		await task
	assert session.reader is None and not session.jobs and session.context is None
	with pytest.raises(Expired):
		await store.execute('browser', proof, 'id', b'x', room)


def test_idle_pending_and_confirmed_sessions_are_reaped():
	now = [0]
	store = Sessions(clock=lambda: now[0])
	first = connect(store)
	second = store.start('b', 'sea')
	now[0] = second.deadline
	store.reap()
	assert list(store.active) == ['browser']
	now[0] = store.check('browser', first).deadline
	store.reap()
	assert not store.active


@pytest.mark.asyncio
async def test_active_turns_cannot_extend_the_absolute_limit_and_status_never_refreshes_it():
	now = [0]
	store = Sessions(clock=lambda: now[0])
	proof = connect(store)
	for n in range(1, 8):
		now[0] = n * 480
		await store.execute('browser', proof, str(n), b'next', room)
	now[0] = connections.MAX_SECONDS - 1
	assert store.check('browser', proof).deadline == connections.MAX_SECONDS
	now[0] += 1
	with pytest.raises(Expired):
		await store.execute('browser', proof, '7', b'next', room)
	assert not store.active


@pytest.mark.asyncio
async def test_bounded_memory_preserves_an_existing_owner_and_transport_retries(monkeypatch):
	monkeypatch.setattr(connections, 'MAX_CONNECTIONS', 1)
	monkeypatch.setattr(connections, 'MAX_TURNS', 1)
	store = Sessions()
	proof = connect(store)
	with pytest.raises(Busy):
		connect(store, owner='second')
	receipt = await store.execute('browser', proof, '1', b'next', room)
	assert await store.execute('browser', proof, '1', b'next', room) == receipt
	with pytest.raises(Expired):
		await store.execute('browser', proof, '2', b'next', room)
	assert not store.active
	assert connect(store, owner='second')


@pytest.mark.asyncio
async def test_student_entered_timetable_is_distinct_from_demo():
	store = Sessions()
	manual = Manual(year=2026, season='fall', rows=[Row(title='My course', weekday=4, start='09:00', room='Test room')])
	with pytest.raises(ValueError):
		connect(store, source='manual')
	with pytest.raises(ValueError):
		connect(store, manual=manual)
	proof = connect(store, source='manual', manual=manual)
	answer = await store.execute('browser', proof, 'message', b'next', room)
	assert answer['result']['room'] == 'Test room'
	assert 'Test room' not in repr(store.check('browser', proof))


@pytest.mark.parametrize(
	'patch',
	[
		{'title': '  '},
		{'weekday': -1},
		{'weekday': 7},
		{'weekday': True},
		{'start': '24:01'},
		{'start': '10:60'},
		{'room': 'X' * 91},
		{'online': 'true'},
		{'student_id': 'not-allowed'},
	],
)
def test_invalid_manual_input_is_not_coerced(patch):
	with pytest.raises(ValidationError):
		Row.model_validate({'title': 'Course', 'start': '10:20', 'weekday': 0, **patch})
