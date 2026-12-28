"""Evidence decisions use reader records and the agent's assessment, without any network or model calls."""

import pytest
from pydantic import HttpUrl, ValidationError

from evidence import CheckAssessment
from research_memory import Note, ResearchMemory, SearchAttempt, SourceRead, Verdict
from research_progress import UNCONFIRMED, ResearchAnswer

URL = 'https://example.org/notice'


def read(ident=1, **changes):
	data = dict(id=ident, kind='page', outcome='read', source_url=URL, detail='Notice', check_id=1)
	return SourceRead.model_validate({**data, **changes})


def entry(check=1, verdict: Verdict = 'supported', ids=(1,), basis='The notice gives 19 June as the closing date.'):
	return CheckAssessment(check_id=check, verdict=verdict, read_ids=list(ids), basis=basis)


def deliver(memory, *entries, language='en'):
	reply = ResearchAnswer(evidence=list(entries), answer='Combined reply.')
	return reply.delivery(memory, True, language)


@pytest.mark.parametrize(
	'changes',
	[
		{'outcome': 'empty'},
		{'outcome': 'failed'},
		{'kind': 'document', 'limitation': 'archive_listing'},
		{'kind': 'document', 'outcome': 'partial', 'limitation': 'visual_only'},
		{'kind': 'image', 'outcome': 'partial', 'limitation': 'unreadable'},
	],
)
def test_non_content_reads_cannot_substantiate_a_claim(changes):
	memory = ResearchMemory(['Deadline?'])
	memory.reads.append(read(**changes))
	reply = deliver(memory, entry(basis='Unverified claim'), language='ko')
	assert reply['answer'] == UNCONFIRMED['ko']
	assert reply['completion'] == 'partial' and reply['check_states'] == ['open']
	assert reply['evidence'] == [{'check_id': 1, 'verdict': 'open', 'read_ids': [1], 'issue': 'unverified_source'}]


def test_search_result_and_note_are_never_source_reads():
	memory = ResearchMemory(['Deadline?'])
	memory.searches.append(
		SearchAttempt(id=1, check_id=1, origin='tool', query='dates', source='BUFS', page=1, outcome='results')
	)
	note = Note(check_id=1, kind='finding', content='A date', source_url=HttpUrl(URL), coverage='supported')
	memory.record([note], lambda _: None)
	assert memory.progress()[0]['issue'] == 'unverified_source'
	assert memory.progress()[0]['state'] == 'open'
	for ids in ([], [1], [12]):
		reply = deliver(memory, entry(ids=ids))
		assert reply['answer'] == UNCONFIRMED['en'] and not reply['success']
	assert deliver(ResearchMemory(memory.checks), entry())['completion'] == 'partial'


def test_one_clear_passage_may_support_multiple_checks_in_any_order():
	memory = ResearchMemory(['Deadline?', 'Office?'])
	memory.reads = [read(kind='document', outcome='partial')]
	reply = deliver(memory, entry(2, ids=[1, 1], basis='Scholarship Office, page 1'), entry())
	assert reply['success'] and reply['completion'] == 'complete'
	assert [r['check_id'] for r in reply['evidence']] == [1, 2]
	assert reply['evidence'][1]['read_ids'] == [1]
	assert not memory.notes and reply['answer'] == 'Combined reply.'


def test_invalid_reference_drops_only_unsupported_parts_and_keeps_the_question():
	memory = ResearchMemory(['Deadline?', 'Office?', 'Campus?'])
	memory.reads = [read()]
	reply = deliver(memory, entry(), entry(2, ids=[1, 99], basis='Invented'), entry(3, 'needs_input', [], 'Which campus?'))
	assert reply['check_states'] == ['supported', 'open', 'needs_input']
	assert reply['completion'] == 'clarify' and not reply['success']
	assert 'Combined reply.' not in reply['answer'] and 'Invented' not in str(reply)
	assert '19 June' in reply['answer'] and reply['answer'].endswith('Which campus?')


def test_duplicate_assessment_cannot_replace_an_unanswered_check():
	memory = ResearchMemory(['Term?', 'Office?'])
	memory.reads = [read()]
	reply = deliver(memory, entry(), entry())
	assert reply['check_states'] == ['open', 'open']
	assert not reply['success'] and reply['answer'] == UNCONFIRMED['en']


@pytest.mark.parametrize('verdict', ['conflict', 'mismatch'])
def test_disputed_read_needs_a_resolution_for_this_check_only(verdict):
	memory = ResearchMemory(['Current deadline?', 'Office?'])
	memory.reads = [read()]
	note = Note(check_id=1, kind='finding', source_url=HttpUrl(URL), content='Earlier term', coverage=verdict)
	memory.record([note], lambda _: None)
	assert memory.notes[0].read_id == 1 and memory.progress()[0]['issue'] == verdict
	open_reply = deliver(memory, entry(verdict=verdict), entry(2))
	assert open_reply['completion'] == 'partial' and open_reply['evidence'][0]['verdict'] == verdict
	incorrect = deliver(memory, entry(), entry(2))
	assert incorrect['check_states'] == ['open', 'supported']
	assert incorrect['evidence'][0]['issue'] == 'disputed_source'
	memory.reads.append(read(2, source_url=URL + '/correction'))
	# Adding a second read cannot make the rejected source supporting evidence again.
	mixed = deliver(memory, entry(ids=[1, 2]), entry(2))
	assert mixed['evidence'][0]['issue'] == 'disputed_source'
	assert mixed['check_states'] == ['open', 'supported']
	corrected = deliver(memory, entry(ids=[2], basis='Correction for the requested term.'), entry(2))
	assert corrected['completion'] == 'complete'


def test_note_references_are_atomic_and_must_match_the_inspected_url():
	memory = ResearchMemory(['Office?'])
	memory.reads = [read()]
	note = Note(check_id=1, kind='finding', source_url=HttpUrl(URL), content='Office', coverage='supported')
	with pytest.raises(ValueError, match='read_id'):
		memory.record([note, note.model_copy(update={'read_id': 5})], lambda _: pytest.fail('Invalid batch persisted'))
	with pytest.raises(ValueError, match='read_id'):
		memory.record(
			[Note(check_id=1, kind='finding', content='Other', source_url=HttpUrl(URL + '/other'), read_id=1)], lambda _: None
		)
	assert not memory.notes


def test_read_id_can_supply_the_url_once_for_later_notes():
	memory = ResearchMemory(['Office?'])
	memory.reads = [read()]
	note = Note(check_id=1, kind='finding', read_id=1, content='Office', coverage='supported')
	records = []
	memory.record([note], records.append)
	assert records[0].notes[0].source_url == memory.reads[0].source_url
	assert memory.progress()[0]['state'] == 'supported'
	assert memory.record([note], records.append)['ids'] == [1] and len(records) == 1


def test_shared_notice_url_cannot_silently_select_the_last_poster():
	memory = ResearchMemory(['Deadline?', 'Eligibility?'])
	memory.reads = [
		read(1, kind='image', title='Schedule'),
		read(2, kind='image', title='Requirements'),
		read(3, kind='image', source_url=URL + '/other', title='Older notice'),
	]
	note = Note(check_id=1, kind='finding', source_url=HttpUrl(URL), content='19 June', coverage='supported')
	memory.record([note], lambda _: None)
	assert memory.notes[0].read_id is None
	assert memory.progress()[0]['state'] == 'open'
	assert memory.progress()[0]['candidate_read_ids'] == [1, 2]
	assert deliver(memory, entry(ids=[]), entry(2))['evidence'][0]['issue'] == 'unverified_source'
	assert deliver(memory, entry(ids=[3]), entry(2))['evidence'][0]['issue'] == 'changed_source'
	assert deliver(memory, entry(ids=[1]), entry(2, ids=[2]))['success']
	exact = note.model_copy(update={'read_id': 1})
	other = Note(check_id=2, kind='finding', read_id=2, content='Two terms remaining', coverage='supported')
	memory.record([exact, other], lambda _: None)
	deadline, eligibility = memory.progress()
	assert deadline['read_id'] == 3 and deadline['supporting_read_ids'] == [1]
	assert eligibility['supporting_read_ids'] == [2]
	assert 'supporting_read_ids' not in memory.progress(['open', 'supported'])[0]
	assert deliver(memory, entry(ids=[1]), entry(2, ids=[2], basis=other.content))['success']


def test_delivery_reuses_each_findings_exact_reads_and_rejects_silent_source_changes():
	memory = ResearchMemory(['How and when do I apply?', 'Who can apply?'])
	memory.reads = [
		read(1, kind='image', title='Procedure'),
		read(2, kind='image', title='Dates'),
		read(3, kind='image', title='Eligibility', check_id=2),
		read(4, source_url=URL + '/other'),
	]
	notes = [
		Note(check_id=check, kind='finding', read_id=source, content=detail, coverage='supported')
		for check, source, detail in [(1, 1, 'Online'), (1, 2, '19 June'), (2, 3, 'Two terms remaining')]
	]
	memory.record(notes, lambda _: None)
	eligibility = entry(2, ids=[], basis='Two terms remaining')
	final = deliver(memory, entry(ids=[]), eligibility)
	assert final['success'] and [r['read_ids'] for r in final['evidence']] == [[1, 2], [3]]
	for ids in [[1], [2, 4], [4]]:
		incomplete = deliver(memory, entry(ids=ids, basis='Unsupported date'), eligibility)
		assert incomplete['completion'] == 'partial'
		assert incomplete['evidence'][0]['issue'] == 'changed_source'
		assert 'Two terms remaining' in incomplete['answer'] and 'Unsupported date' not in str(incomplete)
	assert deliver(memory, entry(ids=[2, 1, 4]), eligibility)['success']


def test_explicit_correction_keeps_the_new_source_and_cannot_bypass_read_validation():
	memory = ResearchMemory(['Deadline?'])
	memory.reads = [read(), read(2, source_url=URL + '/correction'), read(3, outcome='failed')]
	memory.record([Note(check_id=1, kind='finding', read_id=1, content='19 June', coverage='supported')], lambda _: None)
	why = 'A correction dated 15 June supersedes the original notice.'
	for ids in [[], [3], [42]]:
		bad = entry(ids=ids).model_copy(update={'replacement_reason': why})
		assert not deliver(memory, bad)['success']
	correction = entry(ids=[2], basis='23 June').model_copy(update={'replacement_reason': why})
	result = deliver(memory, correction)
	assert result['success'] and result['evidence'][0]['replacement_reason'] == why
	assert why not in result['answer']
	final = memory.progress(result['check_states'], result['evidence'])
	assert final[0]['supporting_read_ids'] == [2]
	assert memory.notes[0].read_id == 1


def test_reopening_a_check_retires_its_saved_support():
	memory = ResearchMemory(['Deadline?'])
	memory.reads = [read(), read(2, source_url=URL + '/correction')]
	for coverage in ('supported', 'conflict'):
		memory.record([Note(check_id=1, kind='finding', read_id=1, content='Earlier notice', coverage=coverage)], lambda _: None)
	assert not deliver(memory, entry(ids=[]))['success']
	assert deliver(memory, entry(ids=[2]))['success']


def test_reconfirming_both_parts_after_reopening_restores_both_reads_once():
	memory = ResearchMemory(['How and when?'])
	memory.reads = [read(), read(2, source_url=URL + '/dates')]
	findings = [
		Note(check_id=1, kind='finding', read_id=i, content=fact, coverage='supported')
		for i, fact in [(1, 'Online'), (2, '19 June')]
	]
	assert memory.record(findings, lambda _: None)['ids'] == [1, 2]
	memory.record([Note(check_id=1, kind='failed', content='Recheck dates', coverage='open')], lambda _: None)
	assert memory.record(findings, lambda _: None)['ids'] == [4, 5]
	assert memory.record(findings, lambda _: pytest.fail('A retry duplicated the findings'))['ids'] == [4, 5]
	assert deliver(memory, entry(ids=[]))['evidence'][0]['read_ids'] == [1, 2]


def test_ambiguous_image_does_not_replace_prior_support_or_block_explicit_reconfirmation():
	memory = ResearchMemory(['What is the deadline?'])
	memory.reads = [read(1, kind='image'), read(2, kind='image')]
	exact = Note(check_id=1, kind='finding', read_id=1, content='19 June', coverage='supported')
	unsure = Note(check_id=1, kind='finding', source_url=HttpUrl(URL), content='19 June', coverage='supported')
	memory.record([exact, unsure], lambda _: None)
	assert memory.progress()[0]['state'] == 'open'
	assert not deliver(memory, entry(ids=[]))['success']
	assert deliver(memory, entry(ids=[2]))['evidence'][0]['issue'] == 'changed_source'
	assert memory.record([exact, exact], lambda _: None)['ids'] == [3, 3]
	assert memory.progress()[0]['state'] == 'supported'
	assert deliver(memory, entry(ids=[]))['evidence'][0]['read_ids'] == [1]


def test_a_rejected_manual_cannot_be_reused_via_another_page_of_the_same_file():
	memory = ResearchMemory(['Student guide?'])
	memory.reads = [
		read(1, kind='document', outcome='partial'),
		read(2, kind='image', source_url=URL + '#page=1'),
		read(3, kind='image', check_id=None),
	]
	note = Note(check_id=1, kind='finding', read_id=3, content='A guide for universities', coverage='mismatch')
	memory.record([note], lambda _: None)
	for ids in ([3], [1, 2], [1, 2, 3]):
		reply = deliver(memory, entry(ids=ids))
		assert reply['evidence'][0]['issue'] == 'disputed_source' and not reply['success']
	memory.reads.append(read(4, kind='image', source_url=URL + '#page=4'))
	revised = Note(
		check_id=1, kind='finding', read_id=4, content='A separate student appendix starts on page 4.', coverage='supported'
	)
	memory.record([revised], lambda _: None)
	assert deliver(memory, entry(ids=[4], basis=revised.content))['success']


@pytest.mark.parametrize('invalid', [{'read_ids': [True]}, {'check_id': 0}, {'basis': '  '}, {'verdict': 'guess'}, {'url': URL}])
def test_assessment_schema_rejects_ambiguous_or_invented_fields(invalid):
	with pytest.raises(ValidationError):
		CheckAssessment.model_validate({**entry().model_dump(), **invalid})
