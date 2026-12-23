"""SDK execution and the minimal live provider contract."""

import inspect
import json
from types import MethodType
from unittest.mock import patch

from openai import RateLimitError

from tank_llm.agent_runner import run_agent
from tank_llm.providers import ModelProvider
from tank_llm.strategies import load_strategy
from tests.helpers import EVENT, OBS, BotTestCase


class ProviderTests(BotTestCase):
    def test_provider_only_accepts_url_key_and_model(self):
        self.assertEqual(
            list(inspect.signature(ModelProvider).parameters),
            ["provider_url", "api_key", "model"],
        )
        provider = ModelProvider(
            "https://example.test/v1", "private-key", "example-model"
        )
        self.assertNotIn("private-key", repr(provider))
        self.assertNotIn("private-key", json.dumps(provider.describe()))
        self.assertEqual(
            provider.describe(),
            {
                "provider_url": "https://example.test/v1",
                "model": "example-model",
            },
        )

    def test_agents_sdk_provider_and_required_arguments(self):
        bot = self.bot()
        self.assertIsInstance(bot.provider, ModelProvider)
        arguments = bot.agent_arguments()
        self.assertEqual(arguments["name"], "Aggressive")
        self.assertEqual(arguments["tools"], [])
        self.assertEqual(arguments["handoffs"], [])
        self.assertEqual(arguments["model_settings"].retry.max_retries, 0)
        generated = run_agent(bot.provider, "STYLE: aggressive", arguments)
        self.assertEqual(generated.metadata["sdk_requests"], 1)
        json.dumps(generated.metadata)  # all archived metrics must be JSON serializable
        bot.on_game_started(EVENT)
        result = bot.pending.get(timeout=3)
        self.assertIsNone(result[1])
        self.assertIsNotNone(result[0])
        metadata = json.loads((bot.archive.directory / "generation.json").read_text())
        self.assertEqual(metadata["sdk_requests"], 1)
        bot.on_game_ended(None)
        bot.decide = MethodType(load_strategy(generated.content), bot)
        self.assertEqual(bot.choose(OBS)["speed"], 8)

    def test_openrouter_contract_and_no_retry(self):
        import httpx2
        from openai import AsyncOpenAI

        requests = []

        def successful_response(request):
            requests.append(request)
            source = 'def decide(self, observation):\n    return {"speed": 7}'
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
                            "message": {
                                "role": "assistant",
                                "content": json.dumps({"version": 1, "source": source}),
                            },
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

        response_handler = successful_response
        real_client = AsyncOpenAI

        def client(**kwargs):
            self.assertEqual(kwargs["max_retries"], 0)
            return real_client(
                **kwargs,
                http_client=httpx2.AsyncClient(
                    transport=httpx2.MockTransport(response_handler)
                ),
            )

        with (
            patch.dict("os.environ", {"OPENROUTER_API_KEY": "test-key"}),
            patch("tank_llm.providers.compatible.AsyncOpenAI", side_effect=client),
        ):
            generated = run_agent(
                ModelProvider("https://openrouter.ai/api/v1", "test-key", "test/model"),
                "prompt",
                self.bot(route="azure").agent_arguments(),
            )
        self.assertEqual(generated.metadata["sdk_requests"], 1)
        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(
            str(request.url), "https://openrouter.ai/api/v1/chat/completions"
        )
        self.assertEqual(request.headers["authorization"], "Bearer test-key")
        body = json.loads(request.content)
        self.assertEqual(body["model"], "test/model")
        self.assertEqual(body["provider"]["only"], ["azure"])
        self.assertFalse(body["provider"]["allow_fallbacks"])
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertEqual(body["max_tokens"], 3000)
        self.assertFalse(body.get("tools"))
        requests.clear()

        def fail(request):
            requests.append(request)
            return httpx2.Response(429, json={"error": {"message": "rate limited"}})

        response_handler = fail
        with (
            patch.dict("os.environ", {"OPENROUTER_API_KEY": "test-key"}),
            patch("tank_llm.providers.compatible.AsyncOpenAI", side_effect=client),
        ):
            with self.assertRaises(RateLimitError):
                run_agent(
                    ModelProvider(
                        "https://openrouter.ai/api/v1", "test-key", "test/model"
                    ),
                    "prompt",
                    self.bot().agent_arguments(),
                )
        self.assertEqual(len(requests), 1)
