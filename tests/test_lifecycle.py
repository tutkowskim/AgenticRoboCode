"""Match boundaries, request counts, and instance-level monkey patching."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

from tank_llm.base import StrategyBot
from tank_llm.config import profiles
from tank_llm.strategies import INTERFACE
from tests.helpers import EVENT, OBS, BotTestCase, ControlledResponses


class LifecycleTests(BotTestCase):
    def test_idle_turn_clears_all_commands_including_fire(self):
        bot = SimpleNamespace(
            running=True,
            observations=SimpleNamespace(snapshot=lambda _: OBS),
            choose=lambda _: {
                "speed": 0,
                "turn": 0,
                "gun_turn": 0,
                "radar_turn": 0,
                "fire": 0,
            },
            target_speed=8,
            turn_rate=10,
            gun_turn_rate=20,
            radar_turn_rate=45,
            set_fire=Mock(),
        )
        bot.go = lambda: setattr(bot, "running", False)
        StrategyBot.run(bot)
        self.assertEqual(
            (bot.target_speed, bot.turn_rate, bot.gun_turn_rate, bot.radar_turn_rate),
            (0, 0, 0, 0),
        )
        bot.set_fire.assert_called_once_with(0)

    def test_match_requests_not_rounds_or_turns_and_instance_patching(self):
        for name in profiles():
            with self.subTest(name=name):
                responses = ControlledResponses()
                bot = self.bot(responses, name)
                other = self.bot()
                self.assertTrue(responses.calls.empty())  # no construction prefetch
                bot.on_game_started(EVENT)
                request = responses.calls.get(timeout=2)
                prompt = next(
                    message["content"]
                    for message in request["messages"]
                    if message["role"] == "user"
                )
                self.assertIn("Choose your own playing style and strategy", prompt)
                self.assertIn(INTERFACE, prompt)
                self.assertIn(
                    json.dumps({"arena_width": 800, "arena_height": 600, "rounds": 2}),
                    prompt,
                )
                self.assertNotIn("STYLE:", prompt)
                for style in ("aggressive", "balanced", "defensive", "evasive"):
                    self.assertNotIn(style, prompt.lower())
                self.assertEqual(
                    (bot.archive.directory / "prompt.txt").read_text(), prompt
                )
                first_match = bot.match_id
                self.assertTrue(all(value == 0 for value in bot.choose(OBS).values()))
                for _ in range(3):
                    bot.on_round_started(None)
                    for _ in range(10):
                        bot.choose(OBS)
                self.assertTrue(responses.calls.empty())
                responses.release.set()
                result = bot.pending.get(timeout=2)
                bot.pending.put(result)
                self.assertEqual(bot.choose(OBS)["speed"], 8)
                self.assertIs(bot.decide.__self__, bot)
                self.assertIsNone(other.decide)
                self.assertNotIn("decide", StrategyBot.__dict__)
                self.assertEqual(bot.strategy_state, {"used": 1})
                bot.on_round_started(None)
                self.assertEqual(bot.strategy_state, {"used": 1})
                bot.on_game_ended(None)
                bot.on_game_started(EVENT)  # same object/process, fresh match
                responses.calls.get(timeout=2)
                self.assertNotEqual(bot.match_id, first_match)
                self.assertEqual(bot.match_number, 2)
                self.assertEqual(bot.strategy_state, {})
                bot.pending.get(timeout=2)
                self.assertTrue(responses.calls.empty())
                bot.on_game_ended(None)

    def test_stale_result_cannot_patch_new_match(self):
        responses = ControlledResponses()
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        responses.calls.get(timeout=2)
        old = bot.pending
        bot.on_game_ended(None)
        responses.release.set()
        old.get(timeout=2)
        self.assertTrue(bot.pending.empty())
        self.assertTrue(all(value == 0 for value in bot.choose(OBS).values()))
        self.assertTrue(responses.calls.empty())
