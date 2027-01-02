"""The trial image contains only the app. Its checks use a disposable project and no network."""

import inspect
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IMAGE = 'bufs-railway:trial'
REQUIRED = {
	'pyproject.toml',
	'uv.lock',
	'infrastructure/docker/railway/server.Dockerfile',
	'infrastructure/docker/railway/start.sh',
	'app/main.py',
	'app/frontend/index.html',
	'app/frontend/assets/fonts/OFL-Pretendard.txt',
	'app/frontend/assets/fonts/fonts.css',
	'app/frontend/assets/fonts/Pretendard-Regular.subset.woff2',
	'app/frontend/components/sign_in/permission-grant.LICENSE.txt',
	'app/frontend/components/sign_in/permission-grant.css',
	'app/frontend/components/sign_in/permission-grant.js',
	'app/frontend/features/student_portal/student-records.js',
	'app/frontend/styles/SEED.LICENSE.txt',
	'app/features/student_portal/container/policy.json',
	'app/features/timetable/calendars.json',
	'app/research/search/university-websites.json',
	'app/tools/document_reader/node/bridge.mjs',
	'app/tools/document_reader/node/package-lock.json',
	'app/tools/document_reader/node/package.json',
}


@pytest.fixture
def project(tmp_path):
	folder = tmp_path / 'example'
	for item in REQUIRED | {
		'railway.toml',
		'.env',
		'.env.local',
		'data/example.py',
		'data/conversations.sqlite3',
		'output/notes.html',
		'docs/research/private/example.js',
		'third_party/example/.env',
		'other.key',
		'app/.env.local',
		'app/.cache/test.py',
		'app/data/example.py',
		'app/output/test.html',
		'app/frontend/assets/secret.txt',
		'app/frontend/assets/example.pem',
		'app/tools/document_reader/node/node_modules/example/index.js',
		'app/__pycache__/cache.py',
	}:
		path = folder / item
		path.parent.mkdir(parents=True, exist_ok=True)
		path.touch()
	(folder / '.dockerignore').write_bytes((ROOT / '.dockerignore').read_bytes())
	return folder


def test_the_cli_filter_omits_private_files_even_without_the_project_gitignore(project):
	subprocess.run(['git', 'init', '-q'], cwd=project, check=True)
	files = subprocess.check_output(['git', 'ls-files', '--others', f'--exclude-from={ROOT / ".railwayignore"}'], cwd=project)
	# The existing service owns the deployment settings. Uploading the legacy config can override them.
	assert set(files.decode().splitlines()) == REQUIRED | {'.dockerignore'}


def test_the_trial_has_one_replica_and_waits_for_the_disk_and_server():
	config = tomllib.loads((ROOT / 'railway.toml').read_text(encoding='utf-8'))
	assert config['build']['dockerfilePath'] in REQUIRED
	deploy = config['deploy']
	assert deploy['numReplicas'] == 1 and deploy['overlapSeconds'] == 0
	assert deploy['requiredMountPath'] == '/app/data'
	assert deploy['healthcheckPath'] == '/healthz'


@pytest.fixture(scope='module')
def docker():
	if not shutil.which('docker') or subprocess.run(['docker', 'version'], capture_output=True, timeout=20).returncode:
		pytest.skip('Start Docker to check the trial image.')


@pytest.fixture(scope='module')
def trial_image(docker):
	if subprocess.run(['docker', 'image', 'inspect', IMAGE], capture_output=True, timeout=20).returncode:
		pytest.skip(f'Build {IMAGE} as described in docs/how-to/railway.md.')
	return IMAGE


@pytest.mark.docker
def test_docker_build_context_excludes_everything_else(project, tmp_path, docker):
	files = tmp_path / 'included'
	subprocess.run(
		['docker', 'build', '--network=none', '--output', f'type=local,dest={files}', '-f', '-', '.'],
		input=b'FROM scratch\nCOPY . /\n',
		cwd=project,
		check=True,
	)
	assert {path.relative_to(files).as_posix() for path in files.rglob('*') if path.is_file()} == REQUIRED


RUN = ['docker', 'run', '--rm', '--pull=never', '--network=none']
DISK = ['--tmpfs', '/app/data']
DOMAIN = ['-e', 'RAILWAY_PUBLIC_DOMAIN=example.test']
KEY = ['-e', 'GOOGLE_API_KEY=offline-test']


@pytest.mark.docker
@pytest.mark.parametrize(
	'args, expected',
	[([], '/app/data'), (DISK, 'RAILWAY_PUBLIC_DOMAIN'), (DISK + DOMAIN, 'GOOGLE_API_KEY')],
)
def test_bad_configuration_stops_before_starting_the_app(trial_image, args, expected):
	result = subprocess.run([*RUN, *args, trial_image], capture_output=True, text=True, timeout=30)
	assert result.returncode != 0 and expected in result.stderr


def inside_image():
	"""Run as the unprivileged service account. Replace the listener before reading any options."""
	import os
	import subprocess
	import sys
	from pathlib import Path
	from unittest.mock import patch

	from browser_use.browser.local import LocalBrowser
	from playwright.sync_api import sync_playwright
	from pydantic_ai import models
	from starlette.testclient import TestClient

	models.ALLOW_MODEL_REQUESTS = False
	assert os.getuid() == 10001 and os.getenv('HOME') == '/home/staging'
	assert sys.argv[1:3] == ['-m', 'app.main']
	sys.argv = sys.argv[2:]
	sys.path.insert(0, os.getcwd())
	from app import main
	from app.features.student_portal.bridge import OwnChromePortal

	with patch('uvicorn.run') as listener:
		main.main()
	app = listener.call_args.args[0]
	app.state.keepers = ()
	assert listener.call_args.kwargs['host'] == '0.0.0.0'
	assert listener.call_args.kwargs['port'] == 9091
	assert app.state.sample_records and app.state.portal_factory is OwnChromePortal
	assert app.state.workers == 1 and app.state.public_origin == 'https://example.test'
	assert app.state.database == Path('/app/data/conversations.sqlite3')
	assert 'BUFS_STAGING_PASSWORD' not in os.environ
	assert app.state.developer_login.fits('tester', 'fictional-trial-password')
	origin = app.state.public_origin
	with TestClient(app, base_url=origin, headers={'Origin': origin}) as client:
		assert client.get('/healthz', headers={'Host': 'healthcheck.railway.app'}).text == 'ok'
		first = client.get('/')
		assert first.status_code == 200 and 'Secure' in first.headers['set-cookie']
		# Students sign in with their own Chrome, and the switch for developer mode asks for the login.
		assert 'data-own-chrome' in first.text and 'data-developer="off"' in first.text
		assert client.get('/api/conversations').json() == []
		assert client.get('/static/features/student_portal/student-records.js').status_code == 200
		assert client.patch('/api/profile', json={'name': 'Example'}).status_code == 200
		cookies = client.cookies
	assert app.state.database.is_file()
	with TestClient(app, base_url=origin, cookies=cookies) as restarted:
		assert restarted.get('/api/profile').json()['name'] == 'Example'
	subprocess.run(['node', '--input-type=module', '-e', "import 'kordoc'"], cwd='app/tools/document_reader/node', check=True)
	# The reader of the student portal brings no browser along, only this program that speaks with one.
	with sync_playwright() as playwright:
		assert playwright.chromium
	browser = LocalBrowser()
	try:
		assert browser.start(headless=True).startswith('ws://')
	finally:
		browser.stop()


@pytest.mark.docker
@pytest.mark.browser
def test_packaged_server_can_open_a_fresh_database_and_run_its_readers(trial_image):
	# Intercept the startup script's final Python call. Nothing listens and no background job can run.
	script = '#!/app/.venv/bin/python\n' + inspect.getsource(inside_image) + '\ninside_image()\n'
	shell = (
		'set -eu; cat > /tmp/python; chmod 755 /tmp/python; export PATH=/tmp:$PATH; '
		'test "$(command -v python)" = /tmp/python; exec /usr/local/bin/start-staging'
	)
	args = [*RUN, *DISK, *DOMAIN, *KEY, '-e', 'PORT=9091', '-e', 'BUFS_STAGING_PASSWORD=fictional-trial-password']
	args += ['-i', '--entrypoint', 'sh']
	subprocess.run([*args, trial_image, '-c', shell], input=script.encode(), timeout=90, check=True)
