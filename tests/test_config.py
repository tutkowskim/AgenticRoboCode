"""Configuration is owned by each bot folder; credentials are resolved here."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tank_llm.config import load_env, load_settings, model_source, profiles
from tank_llm.paths import BOT_ROOT
from tank_llm.providers import ModelProvider


class ConfigurationTests(unittest.TestCase):
    def test_each_bot_defines_its_endpoint_key_variable_and_model(self):
        with patch.dict("os.environ", {}, clear=True):
            for name, config in profiles().items():
                with self.subTest(name=name):
                    self.assertTrue((BOT_ROOT / name / "agent.json").is_file())
                    self.assertTrue(
                        {"provider_url", "api_key_env", "model"} <= config.keys()
                    )
                    settings = load_settings(name)
                    self.assertEqual(settings.provider_url, config["provider_url"])
                    self.assertEqual(settings.model, config["model"])
                    self.assertEqual(settings.api_key, "")
            self.assertEqual(load_settings("GPTMini").route, "openai")
            self.assertEqual(load_settings("GPTAzure").route, "azure")
            self.assertEqual(
                load_settings("OpenAIDirect").provider_url, "https://api.openai.com/v1"
            )

    def test_credentials_are_resolved_before_constructing_provider(self):
        with patch.dict(
            "os.environ",
            {"OPENROUTER_API_KEY": "private-key", "OPENAI_API_KEY": "direct-key"},
            clear=True,
        ):
            settings = load_settings("GPTMini")
            provider = model_source(settings)
            self.assertIsInstance(provider, ModelProvider)
            self.assertEqual(provider.api_key, "private-key")
            direct = model_source(load_settings("OpenAIDirect"))
            self.assertEqual(direct.api_key, "direct-key")
            self.assertEqual(direct.provider_url, "https://api.openai.com/v1")
            self.assertNotIn("private-key", repr(settings))
            self.assertNotIn("private-key", json.dumps(provider.describe()))

    def test_profile_overrides_are_per_bot(self):
        with patch.dict(
            "os.environ",
            {
                "BOT_GPTMINI_MODEL": "custom/model",
                "BOT_GPTMINI_PROVIDER_URL": "https://custom.example/v1",
                "LLM_PROVIDER": "mock",
            },
            clear=True,
        ):
            self.assertEqual(load_settings("GPTMini").model, "custom/model")
            self.assertEqual(
                load_settings("GPTMini").provider_url, "https://custom.example/v1"
            )
            self.assertNotEqual(load_settings("GPTAzure").model, "custom/model")
            self.assertTrue(load_settings("GPTAzure").mock)
            self.assertIsNone(load_settings("GPTMini").routing_body())

    def test_provider_url_alias_respects_configuration_precedence(self):
        cases = [
            (
                {"BOT_GPTMINI_BASE_URL": "bot-alias", "LLM_PROVIDER_URL": "global"},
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
