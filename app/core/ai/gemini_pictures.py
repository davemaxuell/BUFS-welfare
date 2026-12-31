"""Pictures for Gemini's client. It takes a setting that it does not know for one of a video, and refuses the whole request."""

from dataclasses import replace

from pydantic_ai.messages import BinaryContent, ModelMessage, ModelRequest, UserContent, UserPromptPart


def for_gemini(messages: list[ModelMessage]) -> list[ModelMessage]:
	"""A picture carries the settings of both providers, because either may get it. Only Gemini's own one is left on it here."""
	return [_message(message) for message in messages]


def _message(message: ModelMessage) -> ModelMessage:
	if not isinstance(message, ModelRequest):
		return message
	parts = [
		replace(part, content=[_item(item) for item in part.content])
		if isinstance(part, UserPromptPart) and not isinstance(part.content, str)
		else part
		for part in message.parts
	]
	return replace(message, parts=parts)


def _item(item: UserContent) -> UserContent:
	if not isinstance(item, BinaryContent) or not item.vendor_metadata:
		return item
	own = {key: value for key, value in item.vendor_metadata.items() if key == 'media_resolution'}
	return BinaryContent(item.data, media_type=item.media_type, vendor_metadata=own)
