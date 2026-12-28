"""Offline checks for the handoff from a BUFS search to a source and a saved finding."""

import asyncio
import json
import re
from collections.abc import Callable
from contextlib import closing
from email.message import Message
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from uuid import uuid4
from zipfile import ZipFile

import httpx
import pytest
from browser_use import Agent, Browser, Tools
from browser_use.browser.local import find_binary
from PIL import Image, ImageDraw, ImageFont
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

import document_reader as dr
import public_search
import server
import vision_reader
import web_tools as wt
from conversations import Conversations, NotFound, Question
from evaluate_search import CASES
from goals import Goal
from reader_events import JOURNAL, ReaderLog
from research_memory import ResearchMemory, SourceRead
from research_progress import checkpoint
from resources import RunLimits
from runs import Runs
from test_vision_reader import Gemini, block, encode, page, poster

ROUTE = 'Test portal / Work-study / Placement'
NOTICE = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_sch&wr_id=804'
FILE = 'https://www.bufs.ac.kr/bbs/download.php?no=1'


def plain_action(tools: Tools, name: str) -> Callable:
	tool = next(t for t in tools.functions if t.name == name)
	assert not tool.takes_ctx
	return tool.function


def test_relevant_panel_gets_its_own_read_and_can_resolve_a_gap(tmp_path, monkeypatch):
	from research_memory import Note
	from test_evidence import deliver, entry

	mem = ResearchMemory(['When can I collect it?'])
	monkeypatch.setenv('BU_MODEL_CODE', '1')
	monkeypatch.setenv('BU_STATE_DIR', str(tmp_path / '.browser-use'))
	saved = []
	html = '<main><p>General guide</p><details><summary>Collection</summary><p>After noon</p></details></main>'
	with closing(ReaderLog(tmp_path, mem, saved.append)) as log:
		page = wt.parse_page(html, NOTICE, check_id=1)
		log.drain()
		assert len(saved) == 1 and saved[0].panel_count == 1 and saved[0].usable
		first = str(checkpoint(mem, 0, delivery_only=False))
		assert 'p.panel(i' in first and '[[1, 1]]' in first and 'After noon' not in first
		assert 'p.panel(' not in str(checkpoint(mem, 1, delivery_only=False))
		assert 'p.panel(' not in str(checkpoint(mem, 0, delivery_only=True))
		assert mem.progress()[0]['state'] == 'open'
		assert 'After noon' in page.panel(0, check_id=1).text
		log.drain()
		assert len(saved) == 2 and saved[1].source_url == saved[0].source_url
		assert saved[1].title.startswith('Collection') and 'panel 0' in saved[1].detail
		assert 'After noon' not in str(saved)
		assert mem.progress()[0]['state'] == 'open'
		mem.record([Note(check_id=1, kind='finding', content='After noon', read_id=2, coverage='supported')], lambda _: None)
		assert 'p.panel(' not in str(checkpoint(mem, 0, delivery_only=False))
		answer = deliver(mem, entry(ids=(2,), basis='After noon'))
		assert answer['success'] and answer['evidence'][0]['read_ids'] == [2]


def test_automatic_reads_are_separate_from_findings(tmp_path, monkeypatch):
	mem = ResearchMemory(['Notice?', 'Where to apply?'])
	saved = []
	monkeypatch.setenv('BU_MODEL_CODE', '1')
	monkeypatch.setenv('BU_STATE_DIR', str(tmp_path / '.browser-use'))
	archive = BytesIO()
	with ZipFile(archive, 'w') as z:
		z.writestr('route.png', encode(poster(300, [('text', 72)])))
		z.writestr('unreadable.ppt', b'unsupported')

	def download(url, headers):
		assert headers == {'Referer': NOTICE} and url == FILE
		return archive.getvalue()

	def blocked(url, **kwargs):
		raise HTTPError(url, 403, 'private error body', Message(), None)

	with closing(ReaderLog(tmp_path, mem, saved.append)) as log:
		html = f'<title>Notice</title><article><p>private body</p><a href="{FILE}">manual.zip</a></article>'
		wt.fetch_page(lambda *a, **kw: html, NOTICE, check_id=1)
		with pytest.raises(wt.PageError):
			wt.fetch_page(blocked, NOTICE, check_id=2)
		with pytest.raises(dr.DocumentError, match='HTML'):
			dr.fetch_document(lambda *a, **kw: '<html>private error body</html>', FILE, check_id=2)
		bundle = dr.fetch_document(download, FILE, 'manual.zip', referer=NOTICE + '#here', check_id=2)
		assert isinstance(bundle, dr.Archive)
		bundle.open(0)
		log.drain()
		assert saved == mem.reads
		assert [r.outcome for r in saved] == ['read', 'failed', 'failed', 'read', 'partial']
		assert saved[3].limitation == 'archive_listing' and not saved[3].usable
		assert saved[4].limitation == 'visual_only' and not saved[4].usable
		assert saved[1].detail == 'HTTP 403' and saved[2].detail == 'unsupported'
		assert saved[-1].title == 'manual.zip/route.png' and saved[-1].check_id == 2
		assert mem.summary()['without_findings'] == [1, 2]
		assert not mem.notes and not mem.searches
		assert [r['id'] for r in mem.recall(1, reads=True)['reads']] == [1]
		newest = mem.recall(2, reads=True)
		assert [r['id'] for r in newest['reads']] == [5, 4, 3]
		assert [r['id'] for r in mem.recall(2, newest['next_before_id'], reads=True)['reads']] == [2]
		with pytest.raises(ValueError):
			mem.recall(1, searches=True, reads=True)
		with pytest.raises(dr.DocumentError):
			bundle.open(1)
		with pytest.raises(wt.PageError):
			wt.current_page(lambda js: None)
	assert saved[-2].outcome == 'failed' and saved[-2].title == 'manual.zip/unreadable.ppt'
	assert saved[-1].detail == 'browser' and saved[-1].check_id is None
	assert all(mem.recall(i, reads=True)['reads'][0]['id'] == 7 for i in (1, 2))
	assert 'private' not in str(saved)


def test_document_download_keeps_referrer_local_and_tracks_failures(tmp_path, monkeypatch):
	saved = []
	monkeypatch.setenv('BU_MODEL_CODE', '1')
	monkeypatch.setenv('BU_STATE_DIR', str(tmp_path / '.browser-use'))

	def timeout(url, headers):
		assert headers == {}
		raise TimeoutError('not for the journal')

	with closing(ReaderLog(tmp_path, ResearchMemory(['Manual?']), saved.append)):
		with pytest.raises(TimeoutError):
			dr.fetch_document(timeout, 'https://other.example/download', referer=NOTICE)
		with pytest.raises(wt.PageError):
			dr.fetch_document(timeout, 'https://user:private@www.bufs.ac.kr/secret')
	assert [r.detail for r in saved] == ['TimeoutError', 'blocked']
	assert all(r.check_id == 1 and r.outcome == 'failed' for r in saved)
	assert saved[-1].source_url is None and 'private' not in str(saved)


def test_html_download_can_reopen_a_public_notice_in_one_anonymous_session(tmp_path, monkeypatch):
	monkeypatch.setenv('BU_MODEL_CODE', '1')
	monkeypatch.setenv('BU_STATE_DIR', str(tmp_path / '.browser-use'))
	monkeypatch.delenv('BU_DOMAINS', raising=False)
	visited = []
	saved = []

	def respond(request):
		visited.append(str(request.url))
		if str(request.url) == NOTICE:
			assert 'cookie' not in request.headers
			return httpx.Response(200, headers={'set-cookie': 'notice=opened; Path=/'}, text='<article>Notice</article>')
		assert str(request.url) == FILE and request.headers['cookie'] == 'notice=opened'
		assert request.headers['referer'] == NOTICE
		return httpx.Response(200, content=encode(poster(250, [('text', 72)])))

	client = httpx.Client
	monkeypatch.setattr(httpx, 'Client', partial(client, transport=httpx.MockTransport(respond)))
	with closing(ReaderLog(tmp_path, ResearchMemory(['Manual?']), saved.append)):
		for _ in range(2):
			d = dr.fetch_document(lambda *a, **kw: '<html>Open from the notice</html>', FILE, referer=NOTICE)
			assert isinstance(d, dr.Document) and d.format == 'image'
	assert visited == [NOTICE, FILE, NOTICE, FILE]
	assert [r.outcome for r in saved] == ['failed', 'partial'] * 2
	assert saved[0].detail == 'HTML instead of file'


def test_html_retry_ignores_unrelated_pages_and_stops_at_redirects(tmp_path, monkeypatch):
	monkeypatch.setenv('BU_MODEL_CODE', '1')
	monkeypatch.setenv('BU_STATE_DIR', str(tmp_path / '.browser-use'))
	monkeypatch.delenv('BU_DOMAINS', raising=False)
	visited = []

	def redirect(request):
		visited.append(str(request.url))
		assert str(request.url) == NOTICE
		return httpx.Response(302, headers={'Location': 'https://other.example/'})

	client = httpx.Client
	monkeypatch.setattr(httpx, 'Client', partial(client, transport=httpx.MockTransport(redirect)))
	for ref in ('https://other.example/', None, NOTICE):
		with pytest.raises(dr.DocumentError, match='HTML'):
			dr.fetch_document(lambda *a, **kw: '<html>Error</html>', FILE, referer=ref)
	monkeypatch.setenv('BU_DOMAINS', '{"allowed": ["other.example"]}')
	with pytest.raises(dr.DocumentError, match='HTML'):
		dr.fetch_document(lambda *a, **kw: '<html>Error</html>', FILE, referer=NOTICE)
	assert visited == [NOTICE]


def test_session_download_is_bounded_and_records_the_error(tmp_path, monkeypatch):
	monkeypatch.setenv('BU_MODEL_CODE', '1')
	monkeypatch.setenv('BU_STATE_DIR', str(tmp_path / '.browser-use'))
	monkeypatch.delenv('BU_DOMAINS', raising=False)
	monkeypatch.setattr(dr, 'MAX_BYTES', 128)
	saved = []

	def respond(request):
		if str(request.url) == NOTICE:
			return httpx.Response(200, headers={'set-cookie': 'opened=yes; Path=/'})
		return httpx.Response(200, content=b'x' * 129)

	monkeypatch.setattr(httpx, 'Client', partial(httpx.Client, transport=httpx.MockTransport(respond)))
	with closing(ReaderLog(tmp_path, ResearchMemory(['Manual?']), saved.append)), pytest.raises(dr.DocumentError, match='limit'):
		dr.fetch_document(lambda *a, **kw: '<html>Error</html>', FILE, referer=NOTICE)
	assert [r.detail for r in saved] == ['HTML instead of file', 'limit']


def test_worker_journal_does_not_accept_notes_or_incomplete_events(tmp_path):
	mem = ResearchMemory(['Manual?'])
	saved = []
	with closing(ReaderLog(tmp_path, mem, saved.append)) as log:
		path = tmp_path / '.browser-use' / JOURNAL
		with path.open('ab') as stream:
			stream.write(b'invalid\n{"kind":"finding"}\n{"kind":"document","outcome":"fake"}\n')
			stream.write(b'{"id":99,"kind":"page","detail":"network",')
		log.drain()
		assert not saved
		with path.open('ab') as stream:
			stream.write(b'"outcome":"failed"}\n')
		log.drain()
	assert len(saved) == 1 and saved[0].id == 1
	assert mem.summary()['without_findings'] == [1] and not mem.notes


@pytest.mark.asyncio
async def test_search_and_image_actions_share_slots_and_report_partial_reads(tmp_path, monkeypatch):
	tools = Tools()
	mem = ResearchMemory(['Check the route.'])
	slots = asyncio.Semaphore(3)
	active = 0
	peak = 0
	ready = asyncio.Event()
	image_started = asyncio.Event()
	model = Gemini(page(block(text='Unclear', legibility='partial', doubt='Last word')))
	reader = vision_reader.VisionReader(tmp_path / 'cache', model.model)
	(tmp_path / 'poster.png').write_bytes(encode(poster(400, [('text', 180)])))

	async def overlap():
		nonlocal active, peak
		active += 1
		peak = max(peak, active)
		if active == 3:
			ready.set()
		await ready.wait()
		await asyncio.sleep(0)
		active -= 1

	async def search(*args):
		await image_started.wait()
		await overlap()
		return []

	original_read = reader.read

	async def read(*args):
		image_started.set()
		await overlap()
		return await original_read(*args)

	monkeypatch.setattr(reader, 'read', read)
	monkeypatch.setattr(public_search, 'search_bufs', search)
	monkeypatch.setattr(public_search, 'credentials', lambda: None)
	public_search.register_search_tools(tools, mem, lambda event: None, slots=slots)
	with override_allow_model_requests(False), closing(ReaderLog(tmp_path, mem, lambda event: None)) as log:
		vision_reader.register_tools(tools, reader, tmp_path, slots=slots, observe=log.image, check=mem.check)
		search_action = plain_action(tools, 'search_public')
		image = partial(plain_action(tools, 'read_image'), source_url=NOTICE, label='poster')
		with pytest.raises(ValueError, match='check number'):
			await image(path='poster.png', check_id=2)
		await image(path='missing.png', check_id=1)
		async with asyncio.timeout(10):
			await asyncio.gather(image(path='poster.png', check_id=1), *(search_action(1, q) for q in ('a', 'b', 'c')))
	assert peak == 3 and len(mem.searches) == 3
	assert [r.outcome for r in mem.reads] == ['failed', 'partial']
	assert mem.reads[1].usable
	assert len(model.calls) == 1 and not mem.notes


@pytest.mark.asyncio
async def test_followup_reuses_the_transcript_but_creates_new_read_ids_and_citations(tmp_path):
	model = Gemini(page(block(text='Verified dates on this poster')))
	poster_bytes = encode(poster(400, [('text', 180)]))

	async def lookup(store, owner, message, parent=None):
		receipt = store.submit(owner, message, parent, 'Dates?', 4)
		store.start(receipt.run_id)
		question = store.question(owner, receipt, 'Dates?', 'en')
		assert 'Verified dates' not in question.prompt() + question.prompt(for_browser=True) + repr(question)
		workspace = tmp_path / receipt.run_id
		workspace.mkdir()
		(workspace / 'notice.png').write_bytes(poster_bytes)
		reader = vision_reader.VisionReader(workspace / 'cache', model.model, transcripts=question.image_transcripts)
		memory = ResearchMemory(['Dates?'])
		tools = Tools()
		with closing(ReaderLog(workspace, memory, lambda _: None)) as log:
			if parent:
				log.image(1, NOTICE, 'Unrelated', 'failed', 'missing')
			vision_reader.register_tools(tools, reader, workspace, observe=log.image)
			text = await plain_action(tools, 'read_image')('notice.png', f'https://example.org/{message}', message, check_id=1)
		assert text.startswith(f'read_id={2 if parent else 1}\n')
		assert f'https://example.org/{message}' in text and 'Verified dates' in text
		assert memory.notes == [] and memory.progress()[0]['state'] == 'open'
		store.finish(receipt.run_id, {'type': 'done', 'answer': 'See notice.'})
		return reader.cost_usd, memory.reads[-1].detail

	with override_allow_model_requests(False), closing(Conversations(tmp_path / 'chat.db')) as store:
		cost, _ = await lookup(store, 'owner', 'first')
		assert cost > 0 and len(model.calls) == 1
		cost, detail = await lookup(store, 'owner', 'second', 'first')
		assert cost == 0 and len(model.calls) == 1 and 'reused transcript' in detail
		await lookup(store, 'owner', 'unrelated')
		await lookup(store, 'other', 'first')
		assert len(model.calls) == 3
	with override_allow_model_requests(False), closing(Conversations(tmp_path / 'chat.db')) as store:
		await lookup(store, 'owner', 'after-restart', 'second')
		assert len(model.calls) == 4


@pytest.mark.asyncio
async def test_parallel_image_results_carry_their_own_saved_ids(tmp_path, monkeypatch):
	memory = ResearchMemory(['Schedule?'])
	tools = Tools()
	model = Gemini(page(block(text='Dates')))
	reader = vision_reader.VisionReader(tmp_path / 'cache', model.model)
	(tmp_path / 'poster.png').write_bytes(encode(poster(400, [('text', 180)])))
	original_read = reader.read
	second_saved = asyncio.Event()

	async def read(image, source, region):
		if source.label == 'first':
			await second_saved.wait()
		return await original_read(image, source, region)

	monkeypatch.setattr(reader, 'read', read)
	with override_allow_model_requests(False), closing(ReaderLog(tmp_path, memory, lambda _: second_saved.set())) as log:
		vision_reader.register_tools(tools, reader, tmp_path, observe=log.image)
		action = plain_action(tools, 'read_image')
		image = partial(action, path='poster.png', source_url=NOTICE, check_id=1)
		async with asyncio.timeout(10):
			first, second = await asyncio.gather(image(label='first'), image(label='second'))
	assert [r.title for r in memory.reads] == ['second', 'first']
	assert first.startswith('read_id=2\n') and 'label="first"' in first
	assert second.startswith('read_id=1\n') and 'label="second"' in second
	assert len(model.calls) == 1


@pytest.mark.asyncio
async def test_a_fully_unreadable_image_does_not_count_as_content(tmp_path):
	memory = ResearchMemory(['Deadline?'])
	tools = Tools()
	model = Gemini(page(block(text='', legibility='unreadable', doubt='Blurred')))
	reader = vision_reader.VisionReader(tmp_path / 'cache', model.model)
	(tmp_path / 'poster.png').write_bytes(encode(poster(400, [('text', 180)])))
	with override_allow_model_requests(False), closing(ReaderLog(tmp_path, memory, lambda _: None)) as log:
		vision_reader.register_tools(tools, reader, tmp_path, observe=log.image)
		action = plain_action(tools, 'read_image')
		result = await action(path='poster.png', source_url=NOTICE, label='poster', check_id=1)
		assert not result.startswith('read_id=')
	assert len(memory.reads) == 1
	assert memory.reads[0].limitation == 'unreadable' and not memory.reads[0].usable


@pytest.fixture
def notice():
	"""The only application instructions are inside the scanned attachment."""
	poster = Image.new('RGB', (800, 600), 'white')
	ImageDraw.Draw(poster).text((20, 40), ROUTE, fill='black', font=ImageFont.load_default(size=30))
	pdf = BytesIO()
	poster.save(pdf, 'PDF')
	html = '<title>집중근로</title><article><h1>희망근로지 신청</h1><a href="/download.php?no=1">신청 매뉴얼.pdf</a></article>'

	class Site(BaseHTTPRequestHandler):
		def do_GET(self):
			if self.path == '/notice':
				content, mime = html.encode(), 'text/html; charset=utf-8'
			elif self.path == '/panels':
				content = (Path(__file__).parent / 'web_tools/fixtures/panels.html').read_bytes()
				mime = 'text/html; charset=utf-8'
			elif self.path == '/download.php?no=1':
				content, mime = pdf.getvalue(), 'application/pdf'
			else:
				self.send_error(404)
				return
			self.send_response(200)
			self.send_header('Content-Type', mime)
			self.send_header('Content-Length', str(len(content)))
			self.end_headers()
			self.wfile.write(content)

		def log_message(self, format, *args):
			pass

	with ThreadingHTTPServer(('127.0.0.1', 0), Site) as site:
		thread = Thread(target=site.serve_forever, daemon=True)
		thread.start()
		try:
			yield f'http://127.0.0.1:{site.server_port}/notice'
		finally:
			site.shutdown()
			thread.join()


@pytest.fixture
def local_chrome(tmp_path, monkeypatch):
	try:
		find_binary()
	except RuntimeError as exc:
		pytest.skip(str(exc))
	for key in ('BH_CONFIG_DIR', 'BROWSER_USE_CONFIG_DIR'):
		monkeypatch.setenv(key, str(tmp_path / 'local'))
	monkeypatch.setenv('BH_AUTH_PATH', str(tmp_path / 'no-auth.json'))
	monkeypatch.setenv('BROWSER_USE_AUTO_LOGIN', '0')
	monkeypatch.setenv('ANONYMIZED_TELEMETRY', 'false')
	monkeypatch.setenv('BH_TAB_MARKER', '0')
	monkeypatch.setenv('BU_NAME', f'bufs-test-{uuid4().hex[:8]}')
	monkeypatch.delenv('PYTHONPATH', raising=False)
	monkeypatch.setattr(public_search, 'credentials', lambda: None)

	# Exercise the production browser configuration, including its window visibility.
	def background(engine, **options):
		assert options.get('headless') is True
		return Browser(engine, **options)

	monkeypatch.setattr(server, 'Browser', background)
	# These local sites are private addresses, which only the browser agent may open.
	monkeypatch.setattr(server, '_research', server._browse)


def test_work_study_with_real_browser_and_scripted_model(tmp_path, monkeypatch, notice, local_chrome):
	goal = Goal(
		objective='Find the work-study application route.', checks=['Check the manual.'], constraints=[], unknowns=[], plan=[]
	)
	vision = Gemini(page(block(text=ROUTE)))
	visual = {}
	workspaces = []
	turns = []

	async def search(query, table, number):
		assert (query, table, number) == ('집중근로', 'notice_sch', 1)
		return [public_search.Hit('집중근로', notice, '희망근로지 신청')]

	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		if not info.function_tools and info.output_tools:
			response = vision._respond(messages, info)
			response.usage = RequestUsage(input_tokens=100, output_tokens=12)
			return response
		turn = len(turns)
		snapshots = [
			p.content
			for m in messages
			for p in m.parts
			if isinstance(p, UserPromptPart) and isinstance(p.content, str) and p.content.startswith('Research progress')
		]
		assert len(snapshots) == (1 if turn else 0)
		progress = {}
		if turn:
			progress = json.loads(snapshots[0].split('\n', 1)[1])[0]
			assert progress['state'] == ('supported' if turn == 4 else 'open')
			assert progress['search'] == 'results'
			if turn >= 2:
				assert progress['read'] == ('document visual_only' if turn == 2 else 'image read')
				assert progress['read_id'] == turn
		results = {p.tool_name: p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)}
		turns.append(results)
		if turn == 0:
			calls = [ToolCallPart('search_public', dict(check_id=1, query='집중근로', source='장학공지'))]
		elif turn == 1:
			assert isinstance(results['search_public'], dict)
			url = results['search_public']['links'][0]['url']
			# Loopback is intentionally excluded by fetch_document. Use the worker's bytes interface here.
			code = f"""import web_tools as wt, document_reader as dr, json
goto_url({url!r})
wait_for_load()
p = wt.current_page(js, check_id=1)
f = next(link for link in p.links if link.file)
d = dr.read_document(http_get(f.url), f.url, f.text, check_id=1)
v = d.visuals[0]
print('READY'+json.dumps(dict(path=v.save(),source_url=v.source_url,label=v.label,check_id=1))+'END')"""
			calls = [ToolCallPart('python', {'code': code})]
		elif turn == 2:
			output = results['python']
			assert isinstance(output, (str, list))
			match = re.search('READY(.*?)END', ''.join(output))
			assert match, results['python']
			visual.update(json.loads(match[1]))
			calls = [ToolCallPart('read_image', visual)]
		elif turn == 3:
			assert ROUTE in str(results['read_image'])
			assert 'read_id=3' in str(results['read_image'])
			note = dict(
				check_id=1,
				kind='finding',
				content=ROUTE,
				source_url=visual['source_url'],
				read_id=3,
				location=visual['label'],
				coverage='supported',
			)
			calls = [
				ToolCallPart('record_research', {'notes': [note]}),
				ToolCallPart('recall_research', {'check_id': 1, 'reads': True}),
				ToolCallPart('read_image', visual),
			]
		else:
			assert isinstance(results['record_research'], dict) and isinstance(results['recall_research'], dict)
			assert turn == 4 and results['record_research']['without_findings'] == []
			assert [r['kind'] for r in results['recall_research']['reads']] == ['image', 'document', 'page']
			# The last activity was read 4. Reuse the exact finding from read 3 on the forced last turn.
			assert progress['supporting_read_ids'] == [3]
			assessment = dict(check_id=1, verdict='supported', read_ids=[], basis='Scanned application guide, page 1.')
			calls = [ToolCallPart('finish', {'result': {'answer': ROUTE, 'evidence': [assessment]}, 'success': True})]
		return ModelResponse(parts=calls)

	def local_agent(**kwargs):
		workspaces.append(kwargs['workspace'])
		assert kwargs['judge'] is False
		return Agent(**kwargs)

	monkeypatch.setattr(public_search, 'search_bufs', search)
	monkeypatch.setattr(server.ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	monkeypatch.setattr(server, 'Agent', local_agent)

	async def run(store):
		jobs = Runs(store, partial(server.drive, scope_check=False))
		q = CASES['work']
		receipt = jobs.submit('owner', 'question', None, q.text, 5, q.language)
		try:
			await asyncio.wait_for(jobs.jobs[receipt.run_id], timeout=120)
		finally:
			await jobs.close()
		return receipt.run_id

	with override_allow_model_requests(False):
		run_id = asyncio.run(run(Conversations(tmp_path / 'test.db')))
	with closing(Conversations(tmp_path / 'test.db')) as store:
		turn = store.snapshot('owner', 'question')['turns'][0]
		result = turn['result']
		assert result.get('success'), (result, turns[-1:] or turn['steps'][-2:])
		assert result['steps'] == 5 and not result['scope_checked']
		assert result['answer'] == ROUTE and result['completion'] == 'complete'
		assert result['vision_tokens'] == {'input': 100, 'output': 12, 'cache_read': 0}
		assert result['tokens']['input'] > 100
		assert len(vision.calls) == 1 and vision.calls[0].images
		assert len(workspaces) == 1 and not workspaces[0].exists()
		assert 'reads' not in turn
		with pytest.raises(NotFound):
			store.research('someone else', run_id)
		report = store.research('owner', run_id)
		assert report['completion'] == 'complete'
		assert report['progress'] == [
			{
				'id': 1,
				'state': 'supported',
				'finding': 1,
				'read': 'image read',
				'read_id': 4,
				'search': 'results',
				'supporting_read_ids': [3],
			}
		]
		assert 'evidence' not in result
		assert report['evidence'][0]['read_ids'] == [3]
		assert report['reads'][1]['limitation'] == 'visual_only'
		assert report['searches'][0]['hit_count'] == 1
		assert [r['kind'] for r in report['reads']] == ['page', 'document', 'image', 'image']
		assert [r['outcome'] for r in report['reads']] == ['read', 'partial', 'read', 'read']
		assert ROUTE not in str(report['reads'])
		assert report['notes'][0]['content'] == ROUTE
		assert report['notes'][0]['source_url'] == notice.replace('/notice', '/download.php?no=1')


def test_goal_retry_then_lazy_panel_in_one_real_browser(local_chrome, monkeypatch, notice):
	"""Local Chrome and the real worker, with a scripted student follow-up and no external requests."""
	question = Question('What if it is cloudy?', history=[{'role': 'user', 'text': 'Night sessions?'}])
	goal = Goal(objective='Check the weather policy', checks=[question.text], constraints=[], unknowns=[], plan=[])
	prompts, actions, events = [], [], []
	url = notice.replace('/notice', '/panels')

	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			prompts.append(messages[0].parts[0].content)
			if len(prompts) == 1:
				raise httpx.ReadTimeout('simulated transport timeout')
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		current = str(messages[-1].parts)
		if not actions:
			code = f'import web_tools as wt\ngoto_url({url!r})\nwait_for_load()\np=wt.current_page(js,check_id=1)\nprint(p)'
			call = ToolCallPart('python', {'code': code, 'check_updates': []})
		elif len(actions) == 1:
			assert 'Weather changes' in current and 'panel count' in current and '17:00' not in current
			code = 'print(p.panel(2, js=js, check_id=1))'
			call = ToolCallPart('python', {'code': code, 'check_updates': []})
		else:
			assert len(actions) == 2 and '17:00' in current
			evidence = dict(check_id=1, verdict='supported', read_ids=[2], basis='Weather changes panel')
			result = {'answer': 'Check the sky at 17:00.', 'evidence': [evidence]}
			call = ToolCallPart('finish', {'result': result, 'success': True})
		actions.append(call.tool_name)
		return ModelResponse(parts=[call])

	monkeypatch.setattr(server.ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	with override_allow_model_requests(False):
		result = asyncio.run(server.drive(question, 3, events.append, scope_check=False))
	assert prompts == [question.prompt()] * 2 and result['goal_failures'] == ['timeout']
	assert actions == ['python', 'python', 'finish']
	assert result['success'] and result['evidence'][0]['read_ids'] == [2]
	reads = [event for event in events if isinstance(event, SourceRead)]
	assert len(reads) == 2 and reads[0].panel_count == 5 and reads[1].title.startswith('Weather changes')


@pytest.mark.asyncio
async def test_two_metered_browsers_keep_receipts_sources_and_stops_separate(local_chrome, monkeypatch, tmp_path):
	"""Two real workers, local HTML and a deterministic provider. One stops, the other reserves delivery."""
	calls = {'alpha': [], 'beta': []}
	both_running = asyncio.Barrier(2)

	def provider(self):
		name = ''

		async def respond(messages, info):
			nonlocal name
			usage = RequestUsage(input_tokens=80, cache_read_tokens=20, output_tokens=20)
			if info.model_request_parameters.output_mode == 'native':
				name = json.loads(messages[-1].parts[-1].content)['latest_user_message']
				goal = Goal(objective=name, checks=['Fare?'], constraints=[], unknowns=[], plan=[])
				return ModelResponse(parts=[TextPart(goal.model_dump_json())], usage=usage)
			turn = len(calls[name])
			if turn == 0:
				await asyncio.wait_for(both_running.wait(), 45)
				code = f"""import web_tools as wt
print(wt.parse_page('<article>{name} fare</article>', 'https://example.org/{name}', check_id=1).text)"""
				call = ToolCallPart('python', {'code': code, 'check_updates': []})
			elif turn == 1:
				assert name + ' fare' in str(messages[-1].parts)
				item = dict(check_id=1, read_id=1, coverage='supported', content=name + ' fare')
				call = ToolCallPart('python', {'code': 'print("additional lookup")', 'check_updates': [item]})
				if name == 'alpha':
					usage = RequestUsage(input_tokens=310, output_tokens=10)
			else:
				assert name == 'beta' and turn == 2
				assert not info.function_tools and 'Deliver now' in str(messages[-1].parts)
				evidence = [dict(check_id=1, verdict='supported', read_ids=[], basis='beta fare')]
				call = ToolCallPart('finish', {'result': {'answer': 'beta fare', 'evidence': evidence}, 'success': True})
			calls[name].append(call.tool_name)
			return ModelResponse(parts=[call], usage=usage)

		return FunctionModel(respond)

	monkeypatch.setattr(server.ChatGoogle, 'pydantic_model', provider)
	store = Conversations(tmp_path / 'concurrent.db')
	driver = partial(server.drive, scope_check=False, limits=RunLimits(max_tokens=500))
	runs = Runs(store, driver, workers=2)
	try:
		with override_allow_model_requests(False):
			jobs = {name: runs.submit(name, 'message', None, name, 8) for name in calls}
			await asyncio.wait_for(asyncio.gather(*list(runs.jobs.values())), 100)
		for name, receipt in jobs.items():
			turn = store.snapshot(name, 'message')['turns'][0]
			report = store.research(name, receipt.run_id)
			other = 'beta' if name == 'alpha' else 'alpha'
			assert other not in json.dumps([turn, report])
			assert report['reads'][0]['source_url'] == 'https://example.org/' + name
			assert report['evidence'][0]['read_ids'] == [1]
			assert report['usage']['stages']['goal']['requests'] == 1
			assert report['usage']['stages']['research']['requests'] == len(calls[name])
			result = turn['result']
			assert name + ' fare' in result['answer'] and result['steps'] == len(calls[name])
			if name == 'alpha':
				assert result['completion'] == 'partial' and result['limit_reason'] == 'tokens'
				assert result['tokens'] == {'input': 470, 'cache_read': 40, 'output': 50}
				assert 'additional lookup' not in str(turn['steps'])
				assert calls[name] == ['python', 'python']
			else:
				assert result['completion'] == 'complete' and 'limit_reason' not in result
				assert result['tokens'] == {'input': 320, 'cache_read': 80, 'output': 80}
				assert calls[name] == ['python', 'python', 'finish']
	finally:
		await runs.close()


def test_a_following_lookup_saves_the_first_answer_without_a_note_turn(local_chrome, monkeypatch):
	question = Question('What does the shuttle cost and which ID can I show? Give me a table with links.')
	goal = Goal(objective=question.text, checks=['Fare?', 'ID?'], constraints=[], unknowns=[], plan=[])
	answer = (
		'| Shuttle | Details |\n| --- | --- |\n'
		'| Fare | [Free](https://example.org/rules/0) |\n'
		'| ID | [Mobile ID accepted](https://example.org/rules/1) |'
	)
	turns = []
	events = []

	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		turn = len(turns)
		if turn < 2:
			tool = next(t for t in info.function_tools if t.name == 'python')
			assert 'check_updates' in tool.parameters_json_schema['required']
			updates = []
			if turn:
				assert 'Fare is free' in str(messages[-1].parts)
				updates.append(dict(check_id=1, read_id=1, coverage='supported', content='Fare is free'))
			fact = 'Mobile ID accepted' if turn else 'Fare is free'
			code = f"""import web_tools as wt
p=wt.parse_page('<article><p>{fact}</p></article>', 'https://example.org/rules/{turn}', check_id={turn + 1})
print(p.text)"""
			call = ToolCallPart('python', {'code': code, 'check_updates': updates})
		else:
			assert turn == 2
			assert 'Mobile ID accepted' in str(messages[-1].parts)
			# The same research agent receives the writing guidance and delivers both answers in one call.
			assert server.BROWSER_INSTRUCTIONS in info.instructions
			finish = next(t for t in info.output_tools if t.name == 'finish')
			assert server.ResearchAnswer.model_fields['answer'].description in str(finish.parameters_json_schema)
			rows = json.loads(messages[-1].parts[-1].content.split('\n', 1)[1])
			assert rows[0]['state'] == 'supported' and rows[0]['supporting_read_ids'] == [1]
			assert rows[1]['state'] == 'open' and rows[1]['read_id'] == 2
			history = [p for m in messages for p in m.parts if isinstance(p, ToolCallPart)]
			assert history[1].args_as_dict()['check_updates'][0]['read_id'] == 1
			evidence = [
				dict(check_id=1, verdict='supported', read_ids=[], basis='Free'),
				dict(check_id=2, verdict='supported', read_ids=[2], basis='Mobile ID accepted'),
			]
			call = ToolCallPart('finish', {'result': {'answer': answer, 'evidence': evidence}, 'success': True})
		turns.append(call.tool_name)
		return ModelResponse(parts=[call])

	monkeypatch.setattr(server.ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	with override_allow_model_requests(False):
		reply = asyncio.run(server.drive(question, 3, events.append, scope_check=False))
	assert turns == ['python', 'python', 'finish']
	assert reply['steps'] == 3 and reply['completion'] == 'complete'
	assert reply['answer'] == answer
	assert [e['read_ids'] for e in reply['evidence']] == [[1], [2]]
	assert [type(e).__name__ for e in events if not isinstance(e, str)] == ['Goal', 'SourceRead', 'ResearchBatch', 'SourceRead']


@pytest.mark.parametrize('simple', [True, False], ids=['direct-link', 'unsuitable-manual'])
def test_browser_uses_progress_in_the_next_existing_turn(local_chrome, monkeypatch, simple):
	question = Question('Give me the notice link.' if simple else 'Find the student manual.')
	goal = Goal(objective=question.text, checks=[question.text], constraints=[], unknowns=[], plan=[])
	answer = NOTICE if simple else 'The published manual is for universities. I could not verify a student version.'
	calls = []

	async def search(query, table, number):
		assert not simple and query == 'Student guide'
		return []

	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		turn = len(calls)
		progress = {}
		if turn:
			snapshot = messages[-1].parts[-1]
			assert isinstance(snapshot, UserPromptPart) and isinstance(snapshot.content, str)
			assert snapshot.content.startswith('Research progress')
			progress = json.loads(snapshot.content.split('\n', 1)[1])[0]
		if turn == 0:
			code = f"""import web_tools as wt
p=wt.parse_page('<article><p>Attachment for universities only</p></article>', {NOTICE!r}, check_id=1)
print(p.title,p.url,p.text)"""
			action = ToolCallPart('python', {'code': code})
		elif simple:
			assert progress['read'] == 'page read'
			assessment = dict(check_id=1, verdict='supported', read_ids=[progress['read_id']], basis='Notice URL')
			action = ToolCallPart('finish', {'result': {'answer': answer, 'evidence': [assessment]}, 'success': True})
		elif turn == 1:
			note = dict(check_id=1, kind='finding', content='For universities only', source_url=NOTICE, coverage='mismatch')
			action = ToolCallPart('record_research', {'notes': [note]})
		elif turn == 2:
			assert progress['state'] == 'open' and progress['finding'] == 1
			assert progress['issue'] == 'mismatch'
			action = ToolCallPart('search_public', {'check_id': 1, 'query': 'Student guide'})
		else:
			assert progress['search'] == 'empty' and progress['state'] == 'open'
			# Even an incorrect success flag must not hide the acknowledged gap.
			assessment = dict(check_id=1, verdict='mismatch', read_ids=[1], basis='For universities only')
			action = ToolCallPart('finish', {'result': {'answer': answer, 'evidence': [assessment]}, 'success': True})
		calls.append(action.tool_name)
		return ModelResponse(parts=[action])

	monkeypatch.setattr(public_search, 'search_bufs', search)
	monkeypatch.setattr(server.ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	with override_allow_model_requests(False):
		result = asyncio.run(server.drive(question, 6, lambda event: None, scope_check=False))
	assert result['type'] == 'done' and result['answer'] == answer
	assert result['success'] == simple and result['completion'] == ('complete' if simple else 'partial')
	assert calls == (['python', 'finish'] if simple else ['python', 'record_research', 'search_public', 'finish'])


@pytest.mark.parametrize('steps', [3, 5])
def test_source_change_is_repaired_inside_the_browser_budget(local_chrome, monkeypatch, steps):
	goal = Goal(objective='Find the deadline', checks=['Deadline?'], constraints=[], unknowns=[], plan=[])
	calls = []

	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		current = str(messages[-1].parts)
		if not calls:
			code = f"""import web_tools as wt
for title, day in [('This term', '19 June'), ('Past term', '10 May')]:
    page = wt.parse_page(f'<title>{{title}}</title><p>Deadline {{day}}</p>', {NOTICE!r} + day[:2], check_id=1)
    print(page.text)"""
			call = ToolCallPart('python', {'code': code})
		elif len(calls) == 1:
			assert 'Recent reads' in current and 'This term' in current and 'Past term' in current
			note = dict(check_id=1, kind='finding', read_id=1, content='19 June', coverage='supported')
			call = ToolCallPart('record_research', {'notes': [note]})
		else:
			assert 'supporting_read_ids' in current
			repair = len(calls) == 3
			if repair:
				assert 'changed_source' in current
			elif steps == 3:
				assert 'Deliver now' in current
			else:
				assert 'Finish now' in current
			fact = '19 June' if repair else '10 May'
			row = dict(check_id=1, verdict='supported', read_ids=[] if repair else [2], basis=fact)
			call = ToolCallPart('finish', {'result': {'answer': fact, 'evidence': [row]}, 'success': True})
		calls.append(call.tool_name)
		return ModelResponse(parts=[call])

	monkeypatch.setattr(server.ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	with override_allow_model_requests(False):
		reply = asyncio.run(server.drive(Question('When is the deadline?'), steps, lambda _: None, scope_check=False))
	assert calls == ['python', 'record_research', 'finish'] + (['finish'] if steps == 5 else []), reply
	assert '10 May' not in reply['answer']
	if steps == 5:
		assert reply['answer'] == '19 June' and reply['completion'] == 'complete'
		assert reply['evidence'][0]['read_ids'] == [1]
	else:
		assert reply['completion'] == 'partial' and reply['evidence'][0]['issue'] == 'changed_source'


@pytest.mark.parametrize('steps,actions', [(1, ['finish']), (3, ['finish', 'python', 'finish']), (6, ['finish', 'finish'])])
def test_premature_delivery_can_recover_once_inside_the_budget(local_chrome, monkeypatch, steps, actions):
	goal = Goal(objective='Find the corrected notice', checks=['Deadline?'], constraints=[], unknowns=[], plan=[])
	calls = []

	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		if len(calls) == 1:
			assert 'unknown_read' in str(messages[-1].parts)
		action = actions[len(calls)]
		if action == 'python':
			code = f"""import web_tools as wt
p=wt.parse_page('<article><p>Corrected closing date is 19 June.</p></article>', {NOTICE!r}, check_id=1)
print(p.text)"""
			call = ToolCallPart('python', {'code': code})
		else:
			fact = '19 June' if 'python' in calls else 'Unsupported guess'
			assessment = dict(check_id=1, verdict='supported', read_ids=[1], basis=fact)
			call = ToolCallPart('finish', {'result': {'answer': fact, 'evidence': [assessment]}, 'success': True})
		calls.append(action)
		return ModelResponse(parts=[call])

	monkeypatch.setattr(server.ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	with override_allow_model_requests(False):
		reply = asyncio.run(server.drive(Question('When does it close?'), steps, lambda _: None, scope_check=False))
	assert calls == actions and reply['type'] == 'done', reply
	assert 'Unsupported guess' not in str(reply)
	if 'python' in actions:
		assert reply['answer'] == '19 June' and reply['completion'] == 'complete'
	else:
		assert reply['completion'] == 'partial' and reply['evidence'][0]['issue'] == 'unknown_read'
