"""Strategy validation and fallback behavior."""

import json

from tank_llm.strategies import actions, fallback, load_strategy
from tests.helpers import EVENT, OBS, BotTestCase, BrokenResponses


class StrategyTests(BotTestCase):
    def test_generation_loading_and_execution_failures(self):
        for payload in [
            RuntimeError("secret-value"),
            "not JSON",
            json.dumps(
                {
                    "version": 1,
                    "source": 'def decide(self, observation):\n    return {"speed": 1 / 0}',
                }
            ),
        ]:
            with self.subTest(payload=type(payload).__name__):
                bot = self.bot(BrokenResponses(payload))
                bot.on_game_started(EVENT)
                result = bot.pending.get(timeout=3)
                bot.pending.put(result)
                self.assertEqual(bot.choose(OBS)["speed"], 6)
                self.assertIs(bot.decide.__func__, fallback)

    def test_actions_are_validated_and_clamped(self):
        for value in [{"speed": float("nan")}, {"fire": "bad"}, {"unknown": 1}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                actions(value)
        self.assertEqual(actions({"speed": 999})["speed"], 8)

    def test_loader_rejects_bad_interface_and_unsafe_syntax(self):
        for source in [
            "def run(self):\n    pass",
            "def decide(self, observation, extra=1):\n    return {}",
            "import os",
            "def decide(self, observation):\n    while True: pass",
            "def decide(self, observation):\n    return self.start()",
            "@print\ndef decide(self, observation):\n    return {}",
        ]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                load_strategy(json.dumps({"version": 1, "source": source}))
