"""HTTP response fixtures exercising the production provider without network access."""

import json
import queue
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx2
from openai import AsyncOpenAI

from tank_llm.base import StrategyBot
from tank_llm.config import load_settings

OBS = {"turn": 1, "hit_wall": False, "target": None}
EVENT = SimpleNamespace(
    game_setup=SimpleNamespace(
        arena_width=800,
        arena_height=600,
        number_of_rounds=2,
    )
)


SOURCE = (
    "def decide(self, observation):\n"
    '    self.strategy_state["used"] = 1\n'
    '    return {"speed": 8}'
)


def response(content: str) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "test",
            "object": "chat.completion",
            "created": 0,
            "model": "test/model",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 10,
                "total_tokens": 20,
            },
        },
    )


def successful_response(request):
    return response(json.dumps({"version": 1, "source": SOURCE}))


class ControlledResponses:
    def __init__(self):
        self.calls = queue.Queue()
        self.release = threading.Event()

    def __call__(self, request):
        self.calls.put(json.loads(request.content))
        self.release.wait(3)
        return successful_response(request)


class BrokenResponses:
    def __init__(self, payload):
        self.payload = payload

    def __call__(self, request):
        if isinstance(self.payload, Exception):
            raise self.payload
        return response(self.payload)


class BotTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.handlers = {}

        def handle(request):
            key = request.headers["authorization"].removeprefix("Bearer ")
            return self.handlers[key](request)

        def client(**kwargs):
            return AsyncOpenAI(
                **kwargs,
                http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handle)),
            )

        patcher = patch("tank_llm.providers.compatible.AsyncOpenAI", side_effect=client)
        patcher.start()
        self.addCleanup(patcher.stop)

    def bot(self, handler=None, name="Aggressive", **overrides):
        settings = replace(
            load_settings(name),
            **{
                "api_key": f"test-key-{len(self.handlers)}",
                **overrides,
            },
        )
        self.handlers[settings.api_key] = handler or successful_response
        return StrategyBot(settings, artifact_root=Path(self.temp.name))
