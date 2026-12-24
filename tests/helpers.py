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


def response(content: str, *, tool_call: bool = True) -> httpx2.Response:
    message = {"role": "assistant", "content": None if tool_call else content}
    if tool_call:
        message["tool_calls"] = [
            {
                "id": "strategy-validation",
                "type": "function",
                "function": {"name": "validate_strategy", "arguments": content},
            }
        ]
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
                    "message": message,
                    "finish_reason": "tool_calls" if tool_call else "stop",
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
    def __init__(self, payload=None):
        self.calls = queue.Queue()
        self.release = threading.Event()
        self.payload = payload

    def __call__(self, request):
        self.calls.put(json.loads(request.content))
        self.release.wait(3)
        if self.payload is not None:
            return response(self.payload)
        return successful_response(request)


class BrokenResponses:
    def __init__(self, payload):
        self.payload = payload

    def __call__(self, request):
        if isinstance(self.payload, Exception):
            raise self.payload
        return response(self.payload)


class SequenceResponses:
    def __init__(self, payloads):
        self.payloads = iter(payloads)
        self.calls = queue.Queue()

    def __call__(self, request):
        self.calls.put(json.loads(request.content))
        payload = next(self.payloads)
        if isinstance(payload, Exception):
            raise payload
        return response(payload)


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

    def bot(self, handler=None, name="GPTMini", **overrides):
        settings = replace(
            load_settings(name),
            **{
                "api_key": f"test-key-{len(self.handlers)}",
                **overrides,
            },
        )
        self.handlers[settings.api_key] = handler or successful_response
        bot = StrategyBot(settings, artifact_root=Path(self.temp.name))
        self.addCleanup(bot.on_game_ended, None)
        return bot

    def finish_attempt(self, bot, observation=OBS):
        result = bot.pending.get(timeout=3)
        bot.pending.put(result)
        return result, bot.choose(observation)
