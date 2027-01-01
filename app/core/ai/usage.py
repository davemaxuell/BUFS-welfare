"""Price individual calls before combining token totals across models or billing windows."""

from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings

from .gemini_pictures import for_gemini
from .model import FLASH, Band, estimate_cost, price_band


class Charges:
	def __init__(self):
		self.bands: dict[Band, dict[str, int]] = {}
		self.fees = 0.0  # of services that charge for each request and not by tokens

	def add(self, band: Band, tokens: dict[str, int]) -> float:
		bucket = self.bands.setdefault(band, {'input': 0, 'cache_read': 0, 'output': 0})
		for key in bucket:
			bucket[key] += tokens.get(key, 0)
		return estimate_cost(tokens, band)

	@property
	def usd(self) -> float:
		return self.fees + sum(estimate_cost(tokens, band) for band, tokens in self.bands.items())


class ChargedModel(WrapperModel):
	"""For background and image agents. Includes retries, even if final validation fails."""

	def __init__(self, model: Model):
		super().__init__(model)
		self.charges = Charges()

	async def request(
		self, messages: list[ModelMessage], model_settings: ModelSettings | None, model_request_parameters: ModelRequestParameters
	) -> ModelResponse:
		band = price_band(self.model_name)
		if self.model_name != FLASH:
			messages = for_gemini(messages)
		response = await super().request(messages, model_settings, model_request_parameters)
		usage = response.usage
		self.charges.add(
			band, {'input': usage.input_tokens, 'cache_read': usage.cache_read_tokens, 'output': usage.output_tokens}
		)
		return response
