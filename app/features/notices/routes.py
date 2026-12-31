"""The notices' addresses."""

from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.web_policy import NO_STORE, owner, require_json

from . import view as view_notices
from .watches import Topic


async def notices(request: Request) -> Response:
	return JSONResponse(view_notices(), headers={'Cache-Control': 'no-store'})


async def fitting_notices(request: Request) -> Response:
	state, who = request.app.state, owner(request)
	with state.spending.by(who):
		labels = await state.matcher.labels(state.profiles.get(who).facts())
	return JSONResponse({'labels': labels}, headers=NO_STORE)


class SeenMatches(BaseModel, strict=True, extra='forbid'):
	versions: list[str] = Field(min_length=1, max_length=500)


async def watches(request: Request) -> Response:
	store = request.app.state.watches
	if request.method == 'POST':
		require_json(request)
		try:
			topic = Topic.model_validate_json(await request.body())
		except ValueError as error:
			raise HTTPException(400, 'Send a topic and a watch period.') from error
		try:
			store.add(owner(request), topic)
		except ValueError as error:
			raise HTTPException(409, 'Already watching this topic or at the watch limit.') from error
	return JSONResponse(store.list_for(owner(request)), headers=NO_STORE)


async def update_watch(request: Request) -> Response:
	require_json(request)
	store = request.app.state.watches
	watch_id = str(request.path_params['watch_id'])
	if request.method == 'DELETE':
		found = store.remove(owner(request), watch_id)
	else:
		try:
			seen = SeenMatches.model_validate_json(await request.body())
		except ValueError as error:
			raise HTTPException(400, 'Send the versions you have read.') from error
		found = store.read(owner(request), watch_id, set(seen.versions))
	if not found:
		raise HTTPException(404)
	return JSONResponse(store.list_for(owner(request)), headers=NO_STORE)
