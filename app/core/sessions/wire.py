"""The base of every command that a sign-in card sends."""

from pydantic import BaseModel, ConfigDict


class Input(BaseModel):
	model_config = ConfigDict(extra='forbid', strict=True, frozen=True)
