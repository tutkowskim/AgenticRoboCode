"""Shared offline model doubles and bot fixtures."""

import json
import queue
import tempfile
import threading
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from agents import ModelResponse, Usage
from openai.types.responses import ResponseOutputMessage, ResponseOutputText

from tank_llm.base import StrategyBot
from tank_llm.config import load_settings
from tank_llm.providers import MockProvider
from tank_llm.providers.mock import MockModel

OBS = {"turn": 1, "hit_wall": False, "target": None}
EVENT = SimpleNamespace(
    game_setup=SimpleNamespace(
        arena_width=800,
        arena_height=600,
        number_of_rounds=2,
    )
)


def response(content: str) -> ModelResponse:
    return ModelResponse(
        output=[
            ResponseOutputMessage(
                id="test",
                type="message",
                role="assistant",
                status="completed",
                content=[
                    ResponseOutputText(type="output_text", text=content, annotations=[])
                ],
            )
        ],
        usage=Usage(requests=1),
        response_id="test",
    )


class ControlledProvider(MockProvider):
    def __init__(self):
        super().__init__(delay=0)
        self.calls = queue.Queue()
        self.release = threading.Event()

    @asynccontextmanager
    async def open_model(self):
        owner = self

        class ControlledModel(MockModel):
            async def get_response(self, system_instructions, input, *args, **kwargs):
                owner.calls.put(input)
                owner.release.wait(3)
                return response(
                    json.dumps(
                        {
                            "version": 1,
                            "source": "def decide(self, observation):\n"
                            '    self.strategy_state["used"] = 1\n'
                            '    return {"speed": 8}',
                        }
                    )
                )

        yield ControlledModel()


class BrokenProvider(MockProvider):
    def __init__(self, payload):
        super().__init__(delay=0)
        self.payload = payload

    @asynccontextmanager
    async def open_model(self):
        payload = self.payload

        class BrokenModel(MockModel):
            async def get_response(self, *args, **kwargs):
                if isinstance(payload, Exception):
                    raise payload
                return response(payload)

        yield BrokenModel()


class BotTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def bot(self, provider=None, name="Aggressive", **overrides):
        settings = replace(load_settings(name), **overrides)
        return StrategyBot(
            settings, provider or MockProvider(delay=0), Path(self.temp.name)
        )
