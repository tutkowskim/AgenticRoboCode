"""SDK execution and the minimal live provider contract."""

import inspect
import json
from types import MethodType
from unittest.mock import patch

from openai import RateLimitError

from tank_llm.agent_runner import run_agent
from tank_llm.config import profiles
from tank_llm.prompts import match_prompt
from tank_llm.providers import ModelProvider
from tank_llm.strategies import load_strategy
from tests.helpers import EVENT, OBS, SOURCE, BotTestCase, response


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
        self.assertEqual(arguments["name"], "GPTMini")
        self.assertEqual(
            [tool.name for tool in arguments["tools"]], ["validate_strategy"]
        )
        self.assertEqual(arguments["handoffs"], [])
        self.assertEqual(arguments["tool_use_behavior"], "stop_on_first_tool")
        self.assertEqual(arguments["model_settings"].tool_choice, "validate_strategy")
        self.assertIsNone(arguments["model_settings"].parallel_tool_calls)
        self.assertEqual(arguments["model_settings"].retry.max_retries, 0)
        generated = run_agent(bot.provider, match_prompt(EVENT.game_setup), arguments)
        self.assertEqual(generated.metadata["sdk_requests"], 1)
        self.assertTrue(generated.metadata["verification"]["passed"])
        self.assertEqual(generated.metadata["verification"]["checks_run"], 5)
        self.assertEqual(bot.strategy_state, {})  # tool checks run on isolated memory
        json.dumps(generated.metadata)  # all archived metrics must be JSON serializable
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        result = bot.pending.get(timeout=3)
        self.assertIsNone(result.error)
        self.assertIsNotNone(result.method)
        metadata = json.loads((bot.archive.directory / "generation.json").read_text())
        self.assertEqual(metadata["sdk_requests"], 1)
        bot.on_game_ended(None)
        bot.decide = MethodType(load_strategy(generated.content), bot)
        self.assertEqual(bot.choose(OBS)["speed"], 8)

    def test_openrouter_contract_and_no_hidden_retries(self):
        import httpx2
        from openai import AsyncOpenAI

        requests = []

        def successful_response(request):
            requests.append(request)
            source = 'def decide(self, observation):\n    return {"speed": 7}'
            return response(json.dumps({"version": 1, "source": source}))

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
        self.assertTrue(body["provider"]["require_parameters"])
        self.assertEqual(
            body["tool_choice"],
            {"type": "function", "function": {"name": "validate_strategy"}},
        )
        self.assertNotIn("parallel_tool_calls", body)
        self.assertEqual(body["tools"][0]["function"]["name"], "validate_strategy")
        self.assertEqual(
            set(body["tools"][0]["function"]["parameters"]["required"]),
            {"version", "source"},
        )
        self.assertTrue(body["tools"][0]["function"]["strict"])
        self.assertEqual(body["max_tokens"], 3000)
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

    def test_bundled_openrouter_requests_use_supported_parameters(self):
        import httpx2

        # Request parameters supported by the configured inference routes.
        # Routing and message-envelope fields are not model parameters.
        supported_parameters = {"max_tokens", "tools", "tool_choice"}
        requests = []

        def route(request):
            body = json.loads(request.content)
            requests.append(body)
            parameters = set(body) - {"model", "messages", "provider"}
            if parameters - supported_parameters:
                return httpx2.Response(
                    404,
                    json={
                        "error": {
                            "message": "No endpoints found that support all required parameters",
                            "code": 404,
                        }
                    },
                )
            return response(json.dumps({"version": 1, "source": SOURCE}))

        with patch.dict("os.environ", {}, clear=True):
            for name in profiles():
                with self.subTest(name=name):
                    bot = self.bot(route, name=name)
                    self.assertEqual(
                        bot.agent_arguments()["model_settings"].timeout,
                        bot.settings.timeout,
                    )
                    generated = run_agent(bot.provider, "prompt", bot.agent_arguments())
                    self.assertTrue(generated.metadata["verification"]["passed"])
                    self.assertEqual(generated.metadata["sdk_requests"], 1)
                    routing = requests[-1]["provider"]
                    self.assertTrue(routing["require_parameters"])
                    self.assertFalse(routing["allow_fallbacks"])
                    self.assertEqual(routing["only"], [bot.settings.route])
                    self.assertEqual(requests[-1]["model"], bot.settings.model)
                    self.assertEqual(
                        requests[-1]["max_tokens"], bot.settings.max_tokens
                    )
        self.assertEqual(len(requests), len(profiles()))

    def test_other_endpoints_keep_parallel_tool_calls_disabled(self):
        requests = []

        def capture(request):
            requests.append(json.loads(request.content))
            return response(json.dumps({"version": 1, "source": SOURCE}))

        bot = self.bot(capture, provider_url="https://example.test/v1")
        generated = run_agent(bot.provider, "prompt", bot.agent_arguments())
        self.assertTrue(generated.metadata["verification"]["passed"])
        self.assertFalse(requests[0]["parallel_tool_calls"])
        self.assertNotIn("provider", requests[0])
