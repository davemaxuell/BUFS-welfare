"""Builds the web app from its features and starts it. This is the only place where all of them meet.

`uv run python -m app.main --help` lists the options.
"""

import argparse
import asyncio
import contextlib
import logging
import mimetypes
import os
import webbrowser
from collections import deque
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.routing import Mount, Route, WebSocketRoute

from app import config
from app.core.ai.model import deepseek_enabled
from app.core.browser.own_chrome import own_chrome_line
from app.core.browser.viewer import private_display, viewer_page
from app.core.database import connect, write_back
from app.core.developer import DeveloperLogin, Developers, developer_login
from app.core.misuse import Misuse
from app.core.queue import validate_capacity
from app.core.sessions import api as private_api
from app.core.spending import HOSTED_LIMITS, DailyLimits, Spending
from app.core.web_policy import HEALTH_PATH, FreshStatic, ServiceHosts, error_response, health, index
from app.features.academic_calendar import academic, holidays
from app.features.academic_calendar.routes import calendar
from app.features.account.accounts import Accounts
from app.features.account.google import Google, google_client
from app.features.account.routes import (
	FROM_GOOGLE,
	TO_GOOGLE,
	developer_mode,
	forget_me,
	from_google,
	privacy,
	sign_out,
	to_google,
)
from app.features.chat.conversations import Conversations, NotFound
from app.features.chat.routes import (
	answer_image,
	daily_limit,
	delete_conversation,
	delete_conversations,
	edit_conversation,
	events,
	plans,
	recent,
	research,
	snapshot,
	stop,
	submit,
)
from app.features.chat.runs import DEFAULT_QUEUE_SIZE, DEFAULT_WORKERS, Driver, Runs
from app.features.eclass import commands as eclass_commands
from app.features.eclass.bridge import DemoEclass, LiveEclass, OwnChromeEclass
from app.features.library import commands as library_commands
from app.features.library.bridge import DemoLibrary, LiveLibrary, OwnChromeLibrary
from app.features.notices import Matcher
from app.features.notices import background as notice_background
from app.features.notices import keep as keep_notices
from app.features.notices.routes import fitting_notices, notices, update_watch, watches
from app.features.notices.watches import Watches
from app.features.profile.profiles import Profile
from app.features.profile.routes import change_profile, read_profile
from app.features.profile.store import Profiles
from app.features.student_portal import commands as portal_commands
from app.features.student_portal.bridge import LivePortalBridge, OwnChromePortal, PortalBridge
from app.features.student_portal.routes import private_files
from app.features.timetable import commands as timetable_commands
from app.features.timetable.language import GeminiInterpreter, Interpreter
from app.research.limits import RunLimits
from app.research.run import drive
from app.research.skills import offers_roadmap
from app.tools.public_sites import offices, scholarships
from app.tools.public_sites.downloads import Downloads
from app.tools.public_sites.sources import public_bytes

PRIVATE_COMMANDS = private_api.Commands(
	private_api.COMMANDS,
	timetable_commands.COMMANDS,
	portal_commands.COMMANDS,
	eclass_commands.COMMANDS,
	library_commands.COMMANDS,
)


def build_app(
	*,
	public_origin: str | None = None,
	developer: DeveloperLogin | None = None,
	portal_demo: bool = False,
	sample_records: bool = False,
	own_chrome: bool = False,
	database: Path = config.DATA / 'conversations.sqlite3',
	driver: Driver | None = None,
	private_interpreter: Interpreter | None = None,
	scope_check: bool = True,
	limits: RunLimits = RunLimits(),
	daily_limits: DailyLimits = DailyLimits(),
	contact: str | None = None,
	google: Google | None = None,
	workers: int = DEFAULT_WORKERS,
	queue_size: int = DEFAULT_QUEUE_SIZE,
) -> Starlette:
	validate_capacity(workers, queue_size)
	hosts = ['127.0.0.1', 'localhost']
	if public_origin is not None:
		site = urlsplit(public_origin)
		if (
			site.scheme != 'https'
			or not site.hostname
			or site.username is not None
			or site.password is not None
			or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789.-' for c in site.hostname)
			or (not site.port and ':' in site.netloc)
			or public_origin != f'https://{site.netloc}'
		):
			raise ValueError('Use an exact HTTPS origin, for example https://assistant.example.edu')
		hosts = [site.hostname]
		public_origin = f'https://{site.hostname}' + (f':{site.port}' if site.port not in (None, 443) else '')
	# Windows takes these from the registry, where .js and .css are often text/plain, which a browser will not run or apply.
	mimetypes.add_type('text/css', '.css')
	mimetypes.add_type('text/javascript', '.js')
	mimetypes.add_type('image/svg+xml', '.svg')
	app = Starlette(
		routes=[
			Route(HEALTH_PATH, health),
			Route('/', index),
			Route('/t/{message_id:uuid}', index),
			Route('/privacy', privacy),
			Route(TO_GOOGLE, to_google),
			Route(FROM_GOOGLE, from_google),
			Route('/api/messages', submit, methods=['POST']),
			Route('/api/portal', private_api.private_chat, methods=['POST']),
			Route('/portal/sign-in', viewer_page),
			WebSocketRoute('/api/portal/display', private_display),
			WebSocketRoute('/api/portal/files', private_files),
			WebSocketRoute('/api/portal/own-chrome', own_chrome_line),
			Route('/api/messages/{message_id:uuid}', snapshot),
			Route('/api/daily-limit', daily_limit),
			Route('/api/conversations', recent),
			Route('/api/conversations', delete_conversations, methods=['DELETE']),
			Route('/api/conversations/{conversation_id:uuid}', edit_conversation, methods=['PATCH']),
			Route('/api/conversations/{conversation_id:uuid}', delete_conversation, methods=['DELETE']),
			Route('/api/runs/{run_id:uuid}/research', research),
			Route('/api/runs/{run_id:uuid}/images/{slot:int}', answer_image),
			Route('/api/runs/{run_id:uuid}/events', events),
			Route('/api/runs/{run_id:uuid}/stop', stop, methods=['POST']),
			Route('/api/plans', plans),
			Route('/api/plans/{run_id:uuid}', plans, methods=['PATCH']),
			Route('/api/notices', notices),
			Route('/api/notices/mine', fitting_notices),
			Route('/api/notices/watches', watches, methods=['GET', 'POST']),
			Route('/api/notices/watches/{watch_id:uuid}', update_watch, methods=['PATCH', 'DELETE']),
			Route('/api/calendar', calendar),
			Route('/api/profile', read_profile),
			Route('/api/profile', change_profile, methods=['PATCH']),
			Route('/api/me', forget_me, methods=['DELETE']),
			Route('/api/me/sign-in', sign_out, methods=['DELETE']),
			Route('/api/me/developer', developer_mode, methods=['POST', 'DELETE']),
			Mount('/static', FreshStatic(directory=config.FRONTEND)),
		],
		middleware=[Middleware(ServiceHosts, allowed_hosts=hosts, www_redirect=False)],
		exception_handlers={NotFound: error_response, HTTPException: error_response},
		lifespan=lifespan,
	)
	# The client cannot switch transports. Only a server-side test option enables fixtures.
	app.state.sample_records = sample_records
	app.state.own_chrome = own_chrome
	# What the page may offer only if this server has the key for it.
	app.state.offers = ('roadmap',) if offers_roadmap() else ()
	real_portal = PortalBridge if portal_demo else LivePortalBridge
	app.state.portal_factory = OwnChromePortal if own_chrome else None if sample_records else real_portal
	demo = portal_demo or sample_records
	app.state.eclass_factory = OwnChromeEclass if own_chrome else DemoEclass if demo else LiveEclass
	app.state.library_factory = OwnChromeLibrary if own_chrome else DemoLibrary if demo else LiveLibrary
	app.state.private_commands = PRIVATE_COMMANDS
	app.state.public_origin = public_origin
	app.state.deepseek = deepseek_enabled()
	app.state.database = database
	app.state.private_interpreter = GeminiInterpreter() if private_interpreter is None else private_interpreter
	app.state.downloads = Downloads()
	app.state.driver = (
		partial(drive, scope_check=scope_check, limits=limits, downloads=app.state.downloads) if driver is None else driver
	)
	app.state.scope_check = scope_check
	app.state.daily_limits = daily_limits
	app.state.contact = contact
	# Without one a hosted server has no developer mode, and on the owner's own computer nobody is asked.
	app.state.developer_login = developer
	# None is a server without accounts, where every browser is a student of its own.
	app.state.google = google
	# Browsers under whose cookie everything was deleted. The mark has to outlive only what is already on its way.
	app.state.forgotten = deque(maxlen=1000)
	app.state.workers = workers
	app.state.queue_size = queue_size
	lists = config.DATA / 'public_sites'
	# The first two and the last make paid requests and all use the network, so tests put () here.
	app.state.keepers = (
		keep_notices,
		academic.keep,
		holidays.keep,
		partial(offices.keep, lists / 'offices.json'),
		partial(scholarships.keep, public_bytes, lists / 'scholarships.json'),
		lambda: app.state.watches.keep(),
	)
	app.state.notice_background = notice_background
	app.state.matcher = Matcher()
	return app


@contextlib.asynccontextmanager
async def lifespan(app: Starlette):
	with contextlib.closing(connect(app.state.database)) as db:
		app.state.profiles = Profiles(db)
		app.state.accounts = Accounts(db, endless=app.state.google is None)
		app.state.developers = Developers(db, app.state.developer_login)
		app.state.misuse = Misuse(db, blocks=app.state.scope_check, developers=app.state.developers)
		app.state.spending = Spending(db, app.state.daily_limits, app.state.misuse, app.state.developers)
		app.state.watches = Watches(db, app.state.spending)
		app.state.runs = Runs(
			Conversations(db),
			app.state.driver,
			spending=app.state.spending,
			workers=app.state.workers,
			queue_size=app.state.queue_size,
		)

		def sign_in(before: str | None, browser: str, account: str):
			"""This browser belongs to the account from now on. `before` is the hash that it had until now. What was saved under that
			hash, on a server that had no accounts yet, moves into the account."""
			if before:
				app.state.private_sessions.clear(before)
				app.state.runs.store.hand_over(before, account)
				app.state.profiles.hand_over(before, account)
				app.state.watches.hand_over(before, account)
				app.state.misuse.hand_over(before, account)
				app.state.developers.hand_over(before, account)
				app.state.accounts.sign_out(before)
			app.state.accounts.sign_in(browser, account)

		async def forget(browser: str, owner: str):
			"""What each feature has saved about a student. The amount of the day and its roadmaps stay, because they also count for
			everybody. The refusals stay for their day, or an account could lift its block by deleting everything."""
			browsers = {browser, *app.state.accounts.browsers(owner)}
			# The browsers are unknown from the first moment. Otherwise a question from another tab, or one that still waits for the
			# page of a notice, could be saved after all, and nobody could reach it any more.
			app.state.forgotten.extend(browsers)
			try:
				for one in browsers:
					app.state.private_sessions.clear(one)
				# Before the wait for a running question. The student can sign in on another device and save a new profile meanwhile.
				app.state.profiles.save(owner, Profile())
				app.state.watches.forget(owner)
				app.state.developers.turn_off(owner)
				await app.state.runs.delete_all(owner)
				app.state.accounts.sign_out(*browsers)
				write_back(db)
			except BaseException:
				# What is left can be deleted only with the same cookies.
				for one in browsers:
					app.state.forgotten.remove(one)
				raise

		app.state.sign_in = sign_in
		app.state.forget = forget
		for name in ('notices', 'calendar'):
			log = logging.getLogger(name)
			log.setLevel(logging.INFO)
			if not log.handlers:
				handler = logging.StreamHandler()
				handler.setFormatter(logging.Formatter('%(asctime)s %(name)s: %(message)s', '%H:%M'))
				log.addHandler(handler)
		tasks = [asyncio.create_task(keep()) for keep in app.state.keepers]
		try:
			async with private_api.lifespan(app):
				yield
		finally:
			for task in tasks:
				task.cancel()
			await asyncio.gather(*tasks, return_exceptions=True)
			await app.state.runs.close()
			await app.state.downloads.close()


class DevelopmentServer(uvicorn.Server):
	"""Open the web UI once the development listener is ready."""

	async def startup(self, sockets=None):
		await super().startup(sockets=sockets)
		if self.started:
			port = self.servers[0].sockets[0].getsockname()[1]
			webbrowser.open(f'http://127.0.0.1:{port}/')


def main():
	parser = argparse.ArgumentParser(prog='python -m app.main', description='BUFS Student Assistant web server')
	parser.add_argument('--port', type=int, default=os.getenv('PORT', '7861'))
	parser.add_argument('--public-origin', default=os.getenv('BUFS_PUBLIC_ORIGIN'), help='External HTTPS origin behind a proxy.')
	parser.add_argument(
		'--portal-demo',
		action='store_true',
		default=os.getenv('BUFS_PORTAL_DEMO') == '1',
		help='Offer the fictional student portal for web handoff testing. Gemini requests still use paid tokens.',
	)
	parser.add_argument(
		'--sample-records',
		action='store_true',
		help='Use fictional records on all private cards without a sign-in browser. Gemini requests still use paid tokens.',
	)
	parser.add_argument(
		'--own-chrome',
		action='store_true',
		help='Students sign in to e-Class and the library in their own Chrome, with the extension in app/extension. Needs no Docker.',
	)
	parser.add_argument('--open', action='store_true', help='Open the development site in your default browser.')
	parser.add_argument('--no-scope-check', action='store_true', help='Local development: request only the research goal.')
	parser.add_argument(
		'--max-seconds', type=float, default=RunLimits().max_seconds, help='Active seconds per message (default 210).'
	)
	parser.add_argument('--max-tokens', type=int, help='Input plus output threshold per message.')
	parser.add_argument('--max-usd', type=float, help='Estimated USD threshold per message, checked between model requests.')
	parser.add_argument(
		'--daily-usd-per-student',
		type=float,
		default=os.getenv('BUFS_DAILY_USD_PER_STUDENT') or None,
		help='Estimated USD a day for one student (with a public origin 1, else no limit).',
	)
	parser.add_argument(
		'--daily-usd',
		type=float,
		default=os.getenv('BUFS_DAILY_USD') or None,
		help='Estimated USD a day for all students together (with a public origin 5, else no limit).',
	)
	parser.add_argument(
		'--daily-roadmaps-per-student',
		type=int,
		default=os.getenv('BUFS_DAILY_ROADMAPS_PER_STUDENT') or None,
		help='New roadmaps a day for one student (with a public origin 1, else no limit).',
	)
	parser.add_argument(
		'--daily-usd-roadmaps',
		type=float,
		default=os.getenv('BUFS_DAILY_USD_ROADMAPS') or None,
		help='Estimated USD a day for all new roadmaps together (with a public origin 2.5, else no limit).',
	)
	parser.add_argument('--workers', type=int, default=DEFAULT_WORKERS, help='Concurrent chat browser slots in this process.')
	parser.add_argument('--queue-size', type=int, default=DEFAULT_QUEUE_SIZE, help='Maximum waiting messages.')
	args = parser.parse_args()
	try:
		limits = RunLimits(max_seconds=args.max_seconds, max_tokens=args.max_tokens, max_usd=args.max_usd)
		usual = HOSTED_LIMITS if args.public_origin else DailyLimits()
		chosen = {
			'student': args.daily_usd_per_student,
			'everyone': args.daily_usd,
			'large_each': args.daily_roadmaps_per_student,
			'large_usd': args.daily_usd_roadmaps,
		}
		daily_limits = DailyLimits(**usual.model_dump() | {name: limit for name, limit in chosen.items() if limit is not None})
		app = build_app(
			public_origin=args.public_origin,
			developer=developer_login(os.environ.pop('BUFS_STAGING_USERNAME', ''), os.environ.pop('BUFS_STAGING_PASSWORD', '')),
			portal_demo=args.portal_demo,
			sample_records=args.sample_records,
			own_chrome=args.own_chrome,
			scope_check=not args.no_scope_check,
			limits=limits,
			daily_limits=daily_limits,
			contact=os.getenv('BUFS_CONTACT') or None,
			google=google_client(os.environ.pop('GOOGLE_CLIENT_ID', ''), os.environ.pop('GOOGLE_CLIENT_SECRET', '')),
			workers=args.workers,
			queue_size=args.queue_size,
		)
	except ValueError as error:
		parser.error(str(error))
	if args.open and not args.public_origin:
		DevelopmentServer(uvicorn.Config(app, host='127.0.0.1', port=args.port, access_log=False)).run()
	else:
		uvicorn.run(app, host='0.0.0.0' if args.public_origin else '127.0.0.1', port=args.port, access_log=False)


if __name__ == '__main__':
	main()
