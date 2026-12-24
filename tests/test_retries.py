"""A shared per-match retry limit covers generation and execution failures."""

import json

import httpx2

from tests.helpers import (
    EVENT,
    OBS,
    SOURCE,
    BotTestCase,
    ControlledResponses,
    SequenceResponses,
)


def payload(source=SOURCE):
    return json.dumps({"version": 1, "source": source})


class RetryTests(BotTestCase):
    def test_fresh_round_requests_strategy_even_after_failure_retry_exhaustion(self):
        responses = SequenceResponses(["not JSON"] * 6 + [payload()])
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        with self.assertLogs("tank_llm.base", level="WARNING"):
            for _ in range(6):
                self.finish_attempt(bot)
        self.assertEqual(bot.stats["status"], "exhausted")
        bot.on_round_started(None)
        self.assertIsNone(bot.decide)
        self.assertEqual(self.finish_attempt(bot)[1]["speed"], 8)
        self.assertEqual(bot.stats["round_requests"], 2)
        self.assertEqual(bot.stats["generation_attempts"], 7)
        self.assertEqual(bot.stats["generation_retries"], 5)

    def test_provider_404_has_safe_diagnostics_and_bounded_retries(self):
        requests = []

        def fail(request):
            requests.append(request)
            return httpx2.Response(
                404,
                json={"error": {"message": "secret-provider-value", "code": 404}},
            )

        bot = self.bot(fail)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        with self.assertLogs("tank_llm.base", level="WARNING") as logs:
            for _ in range(6):
                result, command = self.finish_attempt(bot)
                self.assertIn("HTTP 404", result.error)
                self.assertIn("supported request parameters", result.error)
                self.assertTrue(all(value == 0 for value in command.values()))
        self.assertEqual(len(requests), 6)
        self.assertEqual(bot.stats["status"], "exhausted")
        self.assertNotIn("secret-provider-value", "\n".join(logs.output))
        for path in bot.archive.directory.rglob("*.json"):
            self.assertNotIn("secret-provider-value", path.read_text())
        archived = json.loads((bot.archive.directory / "error.json").read_text())
        self.assertIn("HTTP 404", archived["reason"])

    def test_validation_failure_retries_with_feedback_and_archives_each_attempt(self):
        invalid = payload(
            "def decide(self, observation):\n    return 'x' not in observation"
        )
        responses = SequenceResponses([invalid, payload()])
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        with self.assertLogs("tank_llm.base", level="WARNING"):
            result, command = self.finish_attempt(bot)
        self.assertIn("NotIn", result.error)
        self.assertTrue(all(value == 0 for value in command.values()))
        self.assertIsNone(bot.decide)
        result, command = self.finish_attempt(bot)
        self.assertIsNone(result.error)
        self.assertEqual(command["speed"], 8)
        self.assertEqual(bot.stats["generation_attempts"], 2)
        self.assertEqual(bot.stats["status"], "active")
        first = responses.calls.get_nowait()
        second = responses.calls.get_nowait()
        self.assertNotIn("RETRY:", json.dumps(first))
        self.assertIn("NotIn", json.dumps(second))
        self.assertIn("Previous generated response", json.dumps(second))
        folder = bot.archive.directory
        error = json.loads((folder / "attempts/01/error.json").read_text())
        self.assertIn("NotIn", error["reason"])
        self.assertTrue((folder / "attempts/02/strategy.py").is_file())
        self.assertFalse((folder / "error.json").exists())
        self.assertEqual(
            json.loads((folder / "response.json").read_text()), json.loads(payload())
        )

    def test_failures_stop_after_five_retries_and_remain_idle(self):
        for failure in (
            RuntimeError("secret-value"),
            "not JSON",
            payload(
                "def decide(self, observation):\n    return 'x' not in observation"
            ),
            payload('def decide(self, observation):\n    return {"speed": 1 / 0}'),
            payload('def decide(self, observation):\n    return {"speed": "invalid"}'),
        ):
            with self.subTest(failure=type(failure).__name__):
                responses = SequenceResponses([failure] * 6)
                bot = self.bot(responses)
                bot.on_game_started(EVENT)
                bot.on_round_started(None)
                with self.assertLogs("tank_llm.base", level="WARNING"):
                    for _ in range(6):
                        _, command = self.finish_attempt(bot)
                        self.assertTrue(all(value == 0 for value in command.values()))
                self.assertEqual(bot.stats["generation_attempts"], 6)
                self.assertEqual(responses.calls.qsize(), 6)
                self.assertEqual(bot.stats["status"], "exhausted")
                self.assertIsNone(bot.decide)
                for _ in range(20):
                    self.assertTrue(
                        all(value == 0 for value in bot.choose(OBS).values())
                    )
                self.assertEqual(responses.calls.qsize(), 6)
                for file in bot.archive.directory.rglob("*.json"):
                    self.assertNotIn("secret-value", file.read_text())
                bot.on_game_ended(None)

    def test_execution_failure_uses_remaining_budget_and_clears_strategy_memory(self):
        invalid = payload(
            'def decide(self, observation):\n    self.strategy_state["bad"] = 1\n'
            '    return {"speed": 1 / 0 if observation["turn"] == 999 else 8}'
        )
        responses = SequenceResponses([invalid, payload()])
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        with self.assertLogs("tank_llm.base", level="WARNING"):
            _, command = self.finish_attempt(bot, {**OBS, "turn": 999})
        self.assertTrue(all(value == 0 for value in command.values()))
        self.assertEqual(bot.strategy_state, {})
        self.assertEqual(bot.stats["generation_attempts"], 2)
        self.assertIn(
            "ZeroDivisionError",
            (bot.archive.directory / "attempts/01/error.json").read_text(),
        )
        _, command = self.finish_attempt(bot)
        self.assertEqual(command["speed"], 8)
        self.assertEqual(bot.strategy_state, {"used": 1})
        responses.calls.get_nowait()
        self.assertIn("ZeroDivisionError", json.dumps(responses.calls.get_nowait()))
        self.assertEqual(bot.stats["activations"], 2)

    def test_new_match_resets_retry_budget(self):
        responses = SequenceResponses(["not JSON"] * 6 + [payload()])
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        with self.assertLogs("tank_llm.base", level="WARNING"):
            for _ in range(6):
                self.finish_attempt(bot)
        first = bot.match_id
        bot.on_game_ended(None)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.assertNotEqual(bot.match_id, first)
        self.assertEqual(bot.stats["generation_attempts"], 1)
        _, command = self.finish_attempt(bot)
        self.assertEqual(command["speed"], 8)
        self.assertEqual(responses.calls.qsize(), 7)

    def test_ended_match_does_not_retry_a_late_failure(self):
        responses = ControlledResponses("not JSON")
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        responses.calls.get(timeout=2)
        old = bot.pending
        bot.on_game_ended(None)
        responses.release.set()
        self.assertIsNotNone(old.get(timeout=3).error)
        self.assertTrue(all(value == 0 for value in bot.choose(OBS).values()))
        self.assertTrue(responses.calls.empty())
        self.assertTrue(bot.pending.empty())

    def test_generation_and_execution_failures_share_one_budget(self):
        responses = SequenceResponses(
            [
                payload(
                    "def decide(self, observation):\n    return 'x' not in observation"
                ),
                payload(
                    'def decide(self, observation):\n    return {"speed": 1 / 0 if observation["turn"] == 999 else 8}'
                ),
                RuntimeError("secret-value"),
                "not JSON",
                payload(
                    'def decide(self, observation):\n    return {"speed": "invalid" if observation["turn"] == 999 else 8}'
                ),
                payload(
                    'def decide(self, observation):\n    return {"speed": 1 / 0 if observation["turn"] == 1000 else 8}'
                ),
            ]
        )
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        with self.assertLogs("tank_llm.base", level="WARNING"):
            for _ in range(5):
                self.finish_attempt(bot, {**OBS, "turn": 999})
        _, command = self.finish_attempt(bot)
        self.assertEqual(command["speed"], 8)
        self.assertEqual(bot.stats["generation_attempts"], 6)
        with self.assertLogs("tank_llm.base", level="WARNING"):
            command = bot.choose({**OBS, "turn": 1000})
        self.assertTrue(all(value == 0 for value in command.values()))
        self.assertEqual(bot.stats["status"], "exhausted")
        self.assertEqual(responses.calls.qsize(), 6)
