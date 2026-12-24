"""Minimal adapter for OpenAI-compatible model endpoints."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from agents import Model, OpenAIChatCompletionsModel
from openai import AsyncOpenAI


@dataclass(frozen=True)
class ModelProvider:
    """Connect using exactly the URL, resolved credential, and model supplied by a bot."""

    provider_url: str
    api_key: str = field(repr=False)
    model: str

    @asynccontextmanager
    async def open_model(self) -> AsyncIterator[Model]:
        if not self.api_key:
            raise ValueError("Configured provider credential is missing")
        # The bot owns the shared retry budget; client/Runner retries stay disabled.
        async with AsyncOpenAI(
            base_url=self.provider_url, api_key=self.api_key, max_retries=0
        ) as client:
            yield OpenAIChatCompletionsModel(model=self.model, openai_client=client)

    def describe(self) -> dict[str, str]:
        return {"provider_url": self.provider_url, "model": self.model}
