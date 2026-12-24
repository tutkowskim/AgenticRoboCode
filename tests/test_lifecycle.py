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

    def test_each_round_starts_empty_and_requests_without_match_prefetch(self):
        for name in profiles():
            with self.subTest(name=name):
                responses = ControlledResponses()
                bot = self.bot(responses, name)
                other = self.bot()
                bot.on_game_started(EVENT)
                self.assertTrue(responses.calls.empty())
                self.assertEqual(bot.stats["generation_attempts"], 0)
                for round_number in (1, 2):
                    responses.release.clear()
                    bot.on_round_started(SimpleNamespace(round_number=round_number))
                    request = responses.calls.get(timeout=2)
                    prompt = next(
                        message["content"]
                        for message in request["messages"]
                        if message["role"] == "user"
                    )
                    self.assertIn(INTERFACE, prompt)
                    self.assertIn("Choose your own playing style and strategy", prompt)
                    self.assertIn(f"Current round: {round_number}", prompt)
                    self.assertIn(
                        json.dumps(
                            {"arena_width": 800, "arena_height": 600, "rounds": 2}
                        ),
                        prompt,
                    )
                    self.assertIsNone(bot.decide)
                    self.assertIsNone(bot.active_response)
                    self.assertEqual(bot.strategy_state, {})
                    for _ in range(10):
                        self.assertTrue(
                            all(value == 0 for value in bot.choose(OBS).values())
                        )
                    self.assertTrue(responses.calls.empty())
                    responses.release.set()
                    self.assertEqual(self.finish_attempt(bot)[1]["speed"], 8)
                    self.assertIs(bot.decide.__self__, bot)
                    self.assertIsNone(other.decide)
                    self.assertEqual(bot.strategy_state, {"used": 1})
                self.assertEqual(bot.stats["round_requests"], 2)
                self.assertEqual(bot.stats["generation_attempts"], 2)
                self.assertEqual(bot.stats["generation_retries"], 0)
                self.assertNotIn("decide", StrategyBot.__dict__)

    def test_stale_round_result_cannot_activate_or_overwrite_current_archive(self):
        from tests.helpers import SOURCE, response

        waiting = ControlledResponses("not JSON")
        handlers = iter(
            [waiting, lambda _: response(json.dumps({"version": 1, "source": SOURCE}))]
        )
        bot = self.bot(lambda request: next(handlers)(request))
        self.addCleanup(waiting.release.set)
        bot.on_game_started(EVENT)
        bot.on_round_started(SimpleNamespace(round_number=1))
        waiting.calls.get(timeout=2)
        old = bot.pending
        bot.on_round_started(SimpleNamespace(round_number=2))
        self.finish_attempt(bot)
        folder = bot.archive.directory
        prompt = (folder / "prompt.txt").read_text()
        generation = (folder / "generation.json").read_text()
        waiting.release.set()
        self.assertIsNotNone(old.get(timeout=3).error)
        self.assertTrue(bot.pending.empty())
        self.assertEqual(bot.choose(OBS)["speed"], 8)
        self.assertEqual((folder / "prompt.txt").read_text(), prompt)
        self.assertEqual((folder / "generation.json").read_text(), generation)
        self.assertFalse((folder / "error.json").exists())
        self.assertTrue((folder / "attempts/01/error.json").exists())
        self.assertEqual(bot.stats["active_attempt"], 2)
        self.assertEqual(bot.stats["superseded_attempts"], [1])
        self.assertEqual(bot.stats["failures"], 0)

    def test_stale_result_cannot_patch_new_match(self):
        responses = ControlledResponses()
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        responses.calls.get(timeout=2)
        old = bot.pending
        bot.on_game_ended(None)
        responses.release.set()
        old.get(timeout=2)
        bot.on_game_started(EVENT)
        self.assertTrue(bot.pending.empty())
        self.assertTrue(all(value == 0 for value in bot.choose(OBS).values()))
        self.assertTrue(responses.calls.empty())
