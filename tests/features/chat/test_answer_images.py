"""Offline visual-answer checks: selection, handoff, ownership, bounded storage and the real chat UI."""

import asyncio
import hashlib
import json
import sqlite3
from contextlib import closing
from functools import partial
from io import BytesIO
from uuid import uuid4

import pytest
from browser_use import ChatGoogle, Tools
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel
from starlette.testclient import TestClient

from app import main
from app.core.database import connect
from app.features.chat import conversations
from app.features.chat.conversations import Conversations, NotFound
from app.features.chat.runs import Runs
from app.features.notices import routes as notices_routes
from app.research import run as research_run
from app.research.agents.goals import Goal
from app.research.agents.progress import ResearchAnswer
from app.research.evidence import answer_images
from app.research.evidence.answer_images import AnswerImages, ImageChoice
from app.research.evidence.reader_log import ReaderLog
from app.research.memory.notes import ResearchMemory, SourceRead
from app.tools import vision_reader
from tests.support.browser_agent import plain_action  # noqa: F401
from tests.support.chat_page import local_chat, submit, wait_for
from tests.support.pictures import Gemini, block, encode, page, poster

SOURCE = 'https://www.bufs.ac.kr/poster.png'
SCHEDULE = 'https://www.bufs.ac.kr/schedule.pdf'
TEXT = 'The exchange program runs for one semester.\n\nApply through the international office.'


def choices(*ids):
	return [dict(read_id=i, caption=f'Poster {i}', after_block=1) for i in ids]


def fixture_assets():
	metadata = PngInfo()
	metadata.add_text('Comment', 'private')
	return [
		encode(poster(720, [('text', 1020)], bg=color), pnginfo=metadata)
		for color in [(255, 208, 22), (165, 213, 244), (218, 215, 213)]
	]


def example(images, assets, *, picks=(2, 1), cited=(1, 2), answer=TEXT):
	memory = ResearchMemory(['Which program?'])
	for i, data in enumerate(assets, 1):
		url = [SOURCE, SCHEDULE, SOURCE][i - 1]
		images.exported(url, hashlib.sha256(data).hexdigest())
		assert images.capture(i, url, data)
		memory.reads.append(SourceRead.model_validate(dict(id=i, kind='image', outcome='read', source_url=url, detail='poster')))
	evidence = [dict(check_id=1, verdict='supported', read_ids=list(cited), basis='Exchange poster')]
	reply = ResearchAnswer.model_validate(dict(answer=answer, images=choices(*picks), evidence=evidence))
	fields = reply.delivery(memory, True, 'en')
	images.selected = images.select(reply.images, memory, fields)
	return {'type': 'done', 'status': 'completed', **fields}


def test_selection_is_optional_and_malformed_choices_never_invalidate_text():
	basic = dict(answer=TEXT, evidence=[])
	assert not ResearchAnswer(**basic).images
	for invalid in (None, 'image', {}, [True, {}, dict(read_id=-1, caption='bad')]):
		assert ResearchAnswer.model_validate({**basic, 'images': invalid}).images == []
	items = [
		dict(read_id=True, caption='bad'),
		dict(read_id=2, caption=' '),
		dict(read_id=4, caption='x', url=SOURCE),
		dict(read_id=3, caption='x' * 161),
		dict(read_id=2, caption='bad', after_block=-2),
		*choices(2),
	]
	assert [v.read_id for v in ResearchAnswer.model_validate({**basic, 'images': items}).images] == [2]


def test_current_verified_reads_only_deduplicated_in_selection_order():
	data = fixture_assets()
	images = AnswerImages()
	result = example(images, data, picks=(3, 88, 2, 2, 1))
	assert result['completion'] == 'complete'
	assert [im.source_url for im in images.selected] == [SCHEDULE, SOURCE]
	for im in images.selected:
		assert im.after_block == 1 and b'private' not in im.full
		assert Image.open(BytesIO(im.full)).size == (720, 1020)
		assert max(Image.open(BytesIO(im.preview)).size) == 800
		assert im.full.startswith(b'\xff\xd8') and im.preview != im.full
	other = AnswerImages()
	assert not other.capture(1, SOURCE, data[0])
	assert not other.select([ImageChoice(read_id=1, caption='Wrong run')], ResearchMemory(['Question']), result)
	example(images, [data[0], data[1], data[0]], picks=(3, 1, 2), cited=(1, 2, 3))
	assert [im.caption for im in images.selected] == ['Poster 3', 'Poster 2']
	example(images, data, picks=())
	assert not images.selected
	example(images, data, cited=(44,))
	assert not images.selected


@pytest.mark.asyncio
async def test_crop_and_screenshot_stay_private_cached_whole_reads_receive_fresh_ids(tmp_path):
	from collections import OrderedDict

	cache = OrderedDict()
	model = Gemini(page(block(text='Important dates')))
	data = fixture_assets()[0]
	digest = hashlib.sha256(data).hexdigest()
	(tmp_path / 'poster.png').write_bytes(data)
	for turn in range(2):
		tools, images = Tools(), AnswerImages()
		memory = ResearchMemory(['When?'])
		reader = vision_reader.VisionReader(tmp_path / f'cache-{turn}', model.model, transcripts=cache)
		workspace = tmp_path / f'journal-{turn}'
		with closing(ReaderLog(workspace, memory, lambda _: None, images)) as log:
			vision_reader.register_tools(tools, reader, tmp_path, observe=log.image, capture=images.capture)
			read = plain_action(tools, 'read_image')
			if not turn:
				# The agent's label and a URL alone are insufficient for a local screenshot.
				assert 'Available for display' not in await read('poster.png', SOURCE, 'screenshot')
			images.exported(SOURCE, digest)
			if not turn:
				assert 'Available for display' not in await read('poster.png', SOURCE, 'region', region=[0, 0, 140, 200])
			full = await read('poster.png', SOURCE, 'poster')
			assert full.startswith(f'read_id={1 if turn else 3}\nAvailable for display.')
			if turn:
				assert 'reused transcript' in memory.reads[0].detail
				assert not images.select([ImageChoice(read_id=1, caption='ok')], memory, {'completion': 'clarify'})
				assert not images.select(
					[ImageChoice(read_id=1, caption='ok')],
					memory,
					{'completion': 'partial', 'evidence': [dict(verdict='conflict', read_ids=[1])]},
				)
		images.take_selected()
		assert not images.capture(1, SOURCE, data)
	assert len(model.calls) == 2


@pytest.mark.parametrize(
	'url',
	[
		'http://127.0.0.1/image.png',
		'http://localhost/i',
		'http://[::1]/i',
		'https://10.1.2.3/f',
		'file:///foo.png',
		'https://a:b@bufs.ac.kr/file',
		'https://host.internal/f',
		'data:text/plain,test',
	],
)
def test_private_sources_cannot_be_staged(url):
	images = AnswerImages()
	data = b'private'
	images.exported(url, hashlib.sha256(data).hexdigest())
	assert not images.capture(1, url, data)


def test_requires_document_and_matching_export_tampering_or_failure_keeps_text(tmp_path, monkeypatch):
	from reader_events import worker_event

	monkeypatch.setenv('BU_MODEL_CODE', '1')
	monkeypatch.setenv('BU_STATE_DIR', str(tmp_path / '.browser-use'))
	images = AnswerImages()
	data = fixture_assets()[0]
	digest = hashlib.sha256(data).hexdigest()
	memory = ResearchMemory(['Date?'])
	with closing(ReaderLog(tmp_path, memory, lambda _: None, images)) as log:
		worker_event('visual', None, SOURCE, '', 'read', digest)
		log.drain()
		assert not images.capture(1, SOURCE, data)
		worker_event('document', 1, SOURCE, 'poster', 'partial', '1 visual', limitation='visual_only')
		worker_event('visual', None, SOURCE, '', 'read', digest)
		log.drain()
		assert len(memory.reads) == 1 and not images.capture(2, SOURCE, data + b'edit')
		assert not images.capture(2, SCHEDULE, data)
		assert images.capture(2, SOURCE, data)
		with monkeypatch.context() as patch:
			patch.setattr(answer_images, 'MAX_STAGED_BYTES', 1)
			bounded = AnswerImages()
			bounded.exported(SOURCE, digest)
			assert not bounded.capture(1, SOURCE, data)
	bad = AnswerImages()
	result = example(bad, [b'bad image', data])
	assert result['answer'] == TEXT and [im.source_url for im in bad.selected] == [SCHEDULE]


def test_store_eviction_restart_stop_and_write_failure(tmp_path, monkeypatch):
	db = tmp_path / 'chat.db'
	images = AnswerImages()
	result = example(images, fixture_assets())
	monkeypatch.setattr(conversations, 'IMAGE_STORE_BYTES', sum(len(i.preview) + len(i.full) for i in images.selected))
	with closing(Conversations(connect(db))) as store:

		def start(name):
			receipt = store.submit('owner', name, None, 'test', 10)
			store.start(receipt.run_id)
			return receipt.run_id

		one = start('one')
		assert store.finish(one, result, images.selected)
		assert store.image('owner', one, 1, preview=True) == images.selected[0].preview
		with pytest.raises(NotFound):
			store.image('outsider', one, 1, preview=False)
		two = start('two')
		assert store.finish(two, result, images.selected)
		assert 'images' not in store.snapshot('owner', 'one')['turns'][0]['result']
		assert store.snapshot('owner', 'one')['turns'][0]['result']['answer'] == TEXT
		three = start('three')
		assert store.finish(three, {'type': 'stopped'})
		assert not store.finish(three, result, images.selected)

		def fail(*_):
			raise sqlite3.OperationalError('write error')

		monkeypatch.setattr(store, '_save_images', fail)
		assert store.finish(start('four'), result, images.selected)
	with closing(Conversations(connect(db))) as store:
		assert store.image('owner', two, 1, preview=False) == images.selected[0].full
		assert store.db.execute('SELECT COUNT(*) FROM answer_images').fetchone()[0] == 2
		assert store.snapshot('owner', 'four')['turns'][0]['result']['answer'] == TEXT
		assert 'images' not in store.snapshot('owner', 'four')['turns'][0]['result']


def test_very_tall_poster_previews_its_sharp_top_and_keeps_the_full_view():
	tall = Image.new('RGB', (300, 3000), 'blue')
	tall.paste('red', (0, 0, 300, 700))
	images = AnswerImages()
	example(images, [encode(tall)], picks=(1,), cited=(1,))
	[chosen] = images.selected
	preview = Image.open(BytesIO(chosen.preview))
	assert preview.size == (300, 600)
	red, _, blue = preview.getpixel((150, 590))
	assert red > 200 and blue < 60
	assert Image.open(BytesIO(chosen.full)).size == (chosen.width, chosen.height) == (300, 3000)


async def scripted(question, steps, emit):
	return example(question.answer_images, fixture_assets())


def test_http_metadata_only_and_private_image_routes(tmp_path):
	app = main.build_app(database=tmp_path / 'test.db', driver=scripted)
	app.state.keepers = ()
	with TestClient(app, base_url='http://localhost') as client:
		client.get('/')
		receipt = client.post('/api/messages', json={'task': 'program', 'message_id': str(uuid4())}).json()
		run = '/api/runs/' + receipt['run_id']
		result = json.loads(client.get(run + '/events').text.splitlines()[-1])
		snapshot = client.get('/api/messages/' + receipt['message_id']).json()
		assert result == snapshot['turns'][0]['result']
		assert len(result['images']) == 2 and 'evidence' not in result and 'read_id' not in str(result)
		url = run + '/images/1'
		preview = client.get(url + '?size=preview')
		assert preview.is_success and preview.headers['content-type'] == 'image/jpeg'
		assert preview.headers['cache-control'] == 'no-store' and preview.content != client.get(url).content
		assert client.get(run + '/images/3').status_code == 404
		client.cookies.clear()
		assert client.get(url).status_code == 401
		client.get('/')
		assert client.get(url + '?size=preview').status_code == 404


@pytest.mark.browser
def test_real_browser_agent_chooses_a_pair_in_one_answer(local_chrome, monkeypatch, tmp_path):  # noqa: F811
	"""Actual worker, reader, vision tool, finish schema and chat persistence. No external service or model."""
	goal = Goal(objective='Exchange details', checks=['Program and schedule?'], constraints=[], unknowns=[], plan=[])
	vision = Gemini(page(block(text='Exchange guide')))
	actions = []
	workspace = []

	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		if not info.function_tools and info.output_tools and not any(t.name == 'finish' for t in info.output_tools):
			return vision._respond(messages, info)
		turn = len(actions)
		actions.append(turn)
		if turn == 0:
			code = """from PIL import Image, ImageDraw
import document_reader as dr, io, json
files=[]
for i in range(3):
    im=Image.new('RGB',(300,440),('gold','skyblue','plum')[i])
    ImageDraw.Draw(im).text((10,20),'Exchange '+str(i),fill='black')
    buf=io.BytesIO()
    im.save(buf,format='PNG')
    doc=dr.read_document(buf.getvalue(), f'https://www.bufs.ac.kr/program-{i}.png', check_id=1)
    v=doc.visuals[0]
    files.append(dict(path=v.save(),source_url=v.source_url,label=v.label,check_id=1))
print('FILES'+json.dumps(files)+'END')"""
			return ModelResponse(parts=[ToolCallPart('python', dict(code=code, check_updates=[]))])
		results = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
		if turn == 1:
			output = next(p.content for p in results if p.tool_name == 'python')
			files = json.loads(''.join(output).split('FILES')[1].split('END')[0])
			return ModelResponse(parts=[ToolCallPart('read_image', dict(**args, check_updates=[])) for args in files])
		assert turn == 2
		results = [str(p.content) for p in results if p.tool_name == 'read_image']
		assert len(results) == 3 and all('Available for display.' in r for r in results)
		assert 'images' in str(next(t for t in info.output_tools if t.name == 'finish').parameters_json_schema)
		evidence = [dict(check_id=1, verdict='supported', read_ids=[4, 5, 6], basis='Dates on the program materials')]
		reply = dict(answer=TEXT, evidence=evidence, images=choices(6, 4))
		return ModelResponse(parts=[ToolCallPart('finish', dict(result=reply, success=True))])

	agent = research_run.Agent

	def track_workspace(**kwargs):
		workspace.append(kwargs['workspace'])
		return agent(**kwargs)

	monkeypatch.setattr(research_run, 'Agent', track_workspace)
	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	db = tmp_path / 'program.db'

	async def run():
		runs = Runs(Conversations(connect(db)), partial(research_run.drive, scope_check=False))
		receipt = runs.submit('student', 'message', None, 'Tell me about exchange.', 6)
		try:
			await asyncio.wait_for(runs.queue.jobs[receipt.run_id], timeout=120)
			return receipt.run_id
		finally:
			await runs.close()
			runs.store.close()

	with override_allow_model_requests(False):
		run_id = asyncio.run(run())
	with closing(Conversations(connect(db))) as store:
		turn = store.snapshot('student', 'message')['turns'][0]
		assert turn['result'].get('answer') == TEXT, (turn['result'], turn['steps'][-3:])
		assert len(workspace) == 1 and not workspace[0].exists()
		assert len(actions) == 3 and len(vision.calls) == 3
		assert [im['caption'] for im in turn['result']['images']] == ['Poster 6', 'Poster 4']
		reads = store.research('student', run_id)['reads']
		assert [im['source_url'] for im in turn['result']['images']] == [reads[i]['source_url'] for i in (5, 3)]
		assert store.image('student', run_id, 1, preview=False).startswith(b'\xff\xd8')


@pytest.mark.browser
def test_gallery_live_reopen_navigation_and_missing_preview(chrome, tmp_path, monkeypatch):  # noqa: F811
	tab, _ = chrome
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	ready = """document.querySelectorAll('.visual-open img').length===2 &&
		[...document.querySelectorAll('.visual-open img')].every(img=>img.naturalWidth>0) &&
		!document.querySelector('.answer[aria-busy]')"""
	with local_chat(tmp_path / 'gallery.sqlite3', scripted) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js("document.querySelector('[data-lang=en]').click()")
			wait_for(tab, "document.documentElement.lang === 'en'")
			submit(tab, 'What is the exchange program?')
			wait_for(tab, ready)
			thread = tab.js('location.href')
			assert tab.js("[...document.querySelector('.answer-body').children].map(n=>n.tagName)") == ['P', 'DIV', 'P']
			assert tab.js("[...document.querySelectorAll('figcaption a')].map(a=>a.href)") == [SCHEDULE, SOURCE]
			assert tab.js(
				"[...document.images].filter(i=>i.closest('figure')).every(i=>i.src.startsWith(location.origin+'/api/runs/'))"
			)
			tab.js("document.querySelector('.visual-open').click()")
			wait_for(tab, "document.querySelector('.visual-stage img')?.naturalHeight===1020")
			assert tab.js("document.querySelector('dialog:modal .visual-counter').textContent") == '1 / 2'
			tab.send('Input.dispatchKeyEvent', type='keyDown', key='ArrowRight', code='ArrowRight', windowsVirtualKeyCode=39)
			assert tab.js("document.querySelector('.visual-stage img').alt") == 'Poster 1'
			tab.js("document.querySelector('.visual-stage img').click()")
			assert tab.js("!!document.querySelector('.visual-stage[data-zoom]')")
			wait_for(tab, "document.querySelector('.visual-viewer').getAnimations().length === 0")
			# The preview stays in place until its exit has played, just like the other dialogs.
			tab.js("""document.querySelector('.visual-viewer').addEventListener('close', event => {
				window.previewDuringExit = event.target.checkVisibility();
			}, {once: true})""")
			tab.send('Input.dispatchKeyEvent', type='keyDown', key='Escape', code='Escape', windowsVirtualKeyCode=27)
			wait_for(tab, "!document.querySelector('.visual-viewer')")
			assert tab.js('window.previewDuringExit')
			for width in (320, 390, 800):
				tab.send('Emulation.setDeviceMetricsOverride', width=width, height=760, deviceScaleFactor=1, mobile=False)
				assert tab.js('document.documentElement.scrollWidth<=innerWidth')
				# A picture keeps its own proportions, with no box around it, and leaves most of the screen to the answer.
				assert tab.js("""[...document.querySelectorAll('.visual-open')].every(open => {
					const box = open.getBoundingClientRect(), image = open.querySelector('img');
					return Math.abs(box.width / box.height - image.naturalWidth / image.naturalHeight) < .03 && box.height <= innerHeight / 3;
				})""")
			tab.goto(base)
			tab.goto(thread, ready)
			tab.js("document.querySelector('[data-lang=ko]').click()")
			# The previous English gallery is still loaded until the language view transition repaints the card.
			wait_for(tab, "document.documentElement.lang === 'ko' && " + ready)
			assert tab.js("document.querySelector('.visual-open').ariaLabel").startswith('이미지 크게 보기')
			tab.js("document.querySelectorAll('.visual-open')[1].click()")
			wait_for(tab, "document.querySelector('.visual-stage img')?.naturalWidth>0")
			assert tab.js("document.querySelector('.visual-viewer').scrollWidth<=innerWidth")
			tab.js("document.querySelector('.visual-toolbar button:last-child').click()")
			wait_for(tab, "!document.querySelector('.visual-viewer')")
			tab.js("document.querySelector('.visual-open img').src='/api/missing'")
			wait_for(tab, "document.querySelectorAll('.visual-open').length===1")
			assert tab.js(
				"document.querySelectorAll('.answer-body p').length===2 && document.querySelectorAll('figcaption a').length===2"
			)
			# Different positions still form one viewer in reading order. A caption is never HTML.
			assert tab.js("""(() => {
				const turn=state.turns[0], [a,b]=turn.result.raw.images;
				const body=AnswerView.render('First\\n\\nSecond', {
					labels: WORDS.en.answerView, icon, runId: turn.runId, images:[
						{...a,after_block:2}, {...b,caption:'<em>Literal</em>',after_block:1},
						{...b,source_url:'file:///private'}, {...b,slot:'../bad'}
					]});
				document.querySelector('.answer-body').replaceWith(body);
				body.querySelector('.visual-open').click();
				return body.querySelectorAll('figure').length===2 && !body.querySelector('em') &&
					body.children[1].querySelector('img').alt==='<em>Literal</em>' &&
					body.children[3].querySelector('img').alt===a.caption &&
					document.querySelector('.visual-counter').textContent==='1 / 2';
			})()""")
			tab.js("document.querySelector('.visual-toolbar button:last-child').click()")
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
