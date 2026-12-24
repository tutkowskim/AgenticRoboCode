"""Configuration is owned by each bot folder; credentials are resolved here."""

import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from tank_llm.__main__ import main
from tank_llm.config import load_env, load_settings, model_source, profiles
from tank_llm.paths import BOT_ROOT
from tank_llm.providers import ModelProvider


class ConfigurationTests(unittest.TestCase):
    def test_each_bot_defines_its_endpoint_key_variable_and_model(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(
                set(profiles()),
                {
                    "GPTMini",
                    "ClaudeHaiku",
                    "GeminiFlash",
                    "GPTAstra",
                    "GPTSol",
                    "ClaudeOpus",
                    "GeminiCarbon",
                    "DeepSeekFlash",
                    "MistralMedium",
                    "Qwen35B",
                },
            )
            for name, config in profiles().items():
                with self.subTest(name=name):
                    self.assertNotIn("style", config)
                    self.assertTrue((BOT_ROOT / name / "agent.json").is_file())
                    self.assertTrue(
                        {"provider_url", "api_key_env", "model"} <= config.keys()
                    )
                    settings = load_settings(name)
                    self.assertEqual(
                        config["provider_url"], "https://openrouter.ai/api/v1"
                    )
                    self.assertEqual(config["api_key_env"], "OPENROUTER_API_KEY")
                    self.assertEqual(settings.provider_url, config["provider_url"])
                    self.assertEqual(settings.model, config["model"])
                    self.assertEqual(settings.api_key, "")
            self.assertEqual(load_settings("GPTMini").route, "openai")
            self.assertEqual(load_settings("ClaudeHaiku").route, "anthropic")
            self.assertNotIn("OpenAIDirect", profiles())

    def test_advanced_models_have_larger_generation_budgets(self):
        expected = {
            "GPTAstra": ("openai/gpt-6.3-astra", "openai"),
            "GPTSol": ("openai/gpt-6.2-sol", "openai"),
            "ClaudeOpus": ("anthropic/claude-opus-5.6", "anthropic"),
            "GeminiCarbon": ("google/gemini-4-carbon", "google-ai-studio"),
            "DeepSeekFlash": ("deepseek/deepseek-v4.1-flash", "deepinfra"),
            "MistralMedium": ("mistralai/mistral-medium-3-5", "mistral"),
            "Qwen35B": ("qwen/qwen4-35b-a3b", "deepinfra"),
        }
        with patch.dict("os.environ", {}, clear=True):
            for name, (model, route) in expected.items():
                with self.subTest(name=name):
                    settings = load_settings(name)
                    self.assertEqual((settings.model, settings.route), (model, route))
                    self.assertEqual(settings.max_tokens, 16000)
                    self.assertEqual(settings.timeout, 120)
            self.assertEqual(load_settings("GPTMini").max_tokens, 3000)
            self.assertEqual(load_settings("GPTMini").timeout, 30)

    def test_generation_budget_overrides_respect_configuration_precedence(self):
        with patch.dict(
            "os.environ",
            {
                "LLM_MAX_TOKENS": "8000",
                "LLM_TIMEOUT": "60",
                "BOT_GPTASTRA_MAX_TOKENS": "24000",
                "BOT_GPTASTRA_TIMEOUT": "180",
            },
            clear=True,
        ):
            astra = load_settings("GPTAstra")
            opus = load_settings("ClaudeOpus")
            self.assertEqual((astra.max_tokens, astra.timeout), (24000, 180))
            self.assertEqual((opus.max_tokens, opus.timeout), (8000, 60))

    def test_credentials_are_resolved_before_constructing_provider(self):
        with patch.dict(
            "os.environ",
            {"OPENROUTER_API_KEY": "private-key"},
            clear=True,
        ):
            for name in profiles():
                with self.subTest(name=name):
                    settings = load_settings(name)
                    provider = model_source(settings)
                    self.assertIsInstance(provider, ModelProvider)
                    self.assertEqual(provider.api_key, "private-key")
                    self.assertEqual(
                        provider.provider_url, "https://openrouter.ai/api/v1"
                    )
                    self.assertNotIn("private-key", repr(settings))
                    self.assertNotIn("private-key", json.dumps(provider.describe()))

    def test_profile_overrides_are_per_bot(self):
        with patch.dict(
            "os.environ",
            {
                "BOT_GPTMINI_MODEL": "custom/model",
                "BOT_GPTMINI_PROVIDER_URL": "https://custom.example/v1",
            },
            clear=True,
        ):
            self.assertEqual(load_settings("GPTMini").model, "custom/model")
            self.assertEqual(
                load_settings("GPTMini").provider_url,
                "https://custom.example/v1",
            )
            self.assertNotEqual(load_settings("ClaudeHaiku").model, "custom/model")
            self.assertIsNone(load_settings("GPTMini").routing_body())

    def test_removed_offline_settings_cannot_replace_the_configured_provider(self):
        with patch.dict(
            "os.environ",
            {
                "OPENROUTER_API_KEY": "test-key",
                "LLM_PROVIDER": "mock",
                "BOT_GPTMINI_PROVIDER": "mock",
                "MOCK_DELAY": "unused",
            },
            clear=True,
        ):
            provider = model_source(load_settings("GPTMini"))
        self.assertIsInstance(provider, ModelProvider)
        self.assertEqual(provider.provider_url, "https://openrouter.ai/api/v1")

    def test_provider_requires_credentials_before_starting(self):
        for key in ("", "   "):
            with (
                self.subTest(key=key),
                patch.dict("os.environ", {"OPENROUTER_API_KEY": key}, clear=True),
            ):
                with self.assertRaisesRegex(
                    ValueError, "GPTMini: provider API key is missing"
                ):
                    model_source(load_settings("GPTMini"))

    def test_bot_command_requires_credentials_before_constructing_bot(self):
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("sys.argv", ["tank_llm", "GPTMini"]),
            patch("tank_llm.__main__.load_env"),
            patch("tank_llm.__main__.StrategyBot") as bot,
            redirect_stderr(StringIO()) as stderr,
        ):
            with self.assertRaises(SystemExit) as error:
                main()
        self.assertEqual(error.exception.code, 2)
        self.assertIn("GPTMini: provider API key is missing", stderr.getvalue())
        bot.assert_not_called()

    def test_provider_url_alias_respects_configuration_precedence(self):
        cases = [
            (
                {
                    "BOT_GPTMINI_BASE_URL": "bot-alias",
                    "LLM_PROVIDER_URL": "global",
                },
                "bot-alias",
            ),
            (
                {
                    "BOT_GPTMINI_PROVIDER_URL": "bot",
                    "BOT_GPTMINI_BASE_URL": "bot-alias",
                },
                "bot",
            ),
            ({"LLM_PROVIDER_URL": "global", "LLM_BASE_URL": "global-alias"}, "global"),
            ({"LLM_BASE_URL": "global-alias"}, "global-alias"),
        ]
        for environment, expected in cases:
            with (
                self.subTest(environment=environment),
                patch.dict("os.environ", environment, clear=True),
            ):
                self.assertEqual(load_settings("GPTMini").provider_url, expected)

    def test_environment_wins_over_dotenv(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text('EXAMPLE_KEY="file-value"\nANOTHER_KEY=other\n')
            with patch.dict(
                "os.environ", {"EXAMPLE_KEY": "environment-value"}, clear=True
            ):
                load_env(path)
                self.assertEqual(os.environ["EXAMPLE_KEY"], "environment-value")
                self.assertEqual(os.environ["ANOTHER_KEY"], "other")
