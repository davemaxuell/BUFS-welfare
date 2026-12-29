"""The profile's address."""

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.web_policy import NO_STORE, owner, require_json


async def read_profile(request: Request) -> Response:
	profile = request.app.state.profiles.get(owner(request))
	return JSONResponse(profile.model_dump(), headers=NO_STORE)


async def change_profile(request: Request) -> Response:
	require_json(request)
	profiles = request.app.state.profiles
	try:
		changes = await request.json()
		who = owner(request)
		profile = profiles.get(who).changed(changes)
	except ValueError as error:
		# A validation error quotes what was sent, so its text stays here.
		raise HTTPException(400, 'That profile could not be saved. Check each field.') from error
	profiles.save(who, profile)
	return JSONResponse(profile.model_dump(), headers=NO_STORE)
