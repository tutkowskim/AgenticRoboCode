"""Strategy-requested revisions keep playing and use a real-time cooldown."""

import json
from unittest.mock import patch

from tank_llm.strategies.verification import verify_strategy
from tests.helpers import (
    EVENT,
    OBS,
    SOURCE,
    BotTestCase,
    ControlledResponses,
    SequenceResponses,
    response,
)

REQUEST = "Avoid the walls and improve aiming against moving targets."
REVISER = f'''def decide(self, observation):
    self.strategy_state["ticks"] = self.strategy_state.get("ticks", 0) + 1
    self.strategy_state["cooldown"] = observation["revision_cooldown"]
    self.strategy_state["pending"] = observation["revision_pending"]
    if observation["turn"] >= 100:
        return {{"speed": 6, "revise_strategy": "{REQUEST}"}}
    return {{"speed": 6}}
'''


def payload(source):
    return json.dumps({"version": 1, "source": source})


def user_prompt(request):
    return next(
        message["content"]
        for message in request["messages"]
        if message["role"] == "user"
    )


class RevisionTests(BotTestCase):
    def setUp(self):
        super().setUp()
        timer = patch("tank_llm.base.time")
        self.clock = timer.start()
        self.addCleanup(timer.stop)
        self.clock.monotonic.return_value = 1000

    def test_required_tool_validates_revision_messages_without_requesting_models(self):
        source = f'''def decide(self, observation):
    return {{"speed": 6, "revise_strategy": "{REQUEST}"}}
'''
        self.assertTrue(verify_strategy(1, source)["passed"])
        for invalid in (None, 3, "", "   ", {}):
            with self.subTest(invalid=invalid):
                source = (
                    "def decide(self, observation):\n"
                    f"    return {{'revise_strategy': {invalid!r}}}"
                )
                checked = verify_strategy(1, source)
                self.assertFalse(checked["passed"])
                self.assertIn("ValueError", checked["reason"])

    def test_revision_includes_context_and_keeps_playing_until_verified_activation(
        self,
    ):
        source = "# " + "x" * 25000 + "\n" + REVISER
        waiting = ControlledResponses(payload(SOURCE))
        handlers = iter([lambda _: response(payload(source)), waiting])
        bot = self.bot(lambda request: next(handlers)(request))
        self.addCleanup(waiting.release.set)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        command = bot.choose({**OBS, "turn": 100, "energy": 15})
        request = waiting.calls.get(timeout=2)
        prompt = user_prompt(request)
        self.assertEqual(command["speed"], 6)
        self.assertNotIn("revise_strategy", command)
        self.assertIn("REVISION:", prompt)
        self.assertIn(REQUEST, prompt)
        self.assertIn(bot.active_response, prompt)
        self.assertIn('"energy": 15', prompt)
        self.assertIn('"ticks": 2', prompt)
        self.assertEqual(bot.stats["active_attempt"], 1)
        self.assertEqual(bot.stats["status"], "active")
        self.assertTrue(bot.generation_pending)

        self.clock.monotonic.return_value += 60
        for _ in range(5):
            self.assertEqual(bot.choose({**OBS, "turn": 101})["speed"], 6)
        self.assertTrue(bot.strategy_state["pending"])
        self.assertTrue(waiting.calls.empty())
        self.assertEqual(bot.stats["generation_attempts"], 2)

        waiting.release.set()
        _, command = self.finish_attempt(bot)
        self.assertEqual(command["speed"], 8)
        self.assertEqual(bot.strategy_state, {"used": 1})
        self.assertEqual(bot.stats["activations"], 2)
        self.assertEqual(bot.stats["active_attempt"], 2)
        self.assertEqual(bot.stats["revision_requests"], 1)
        self.assertEqual(bot.stats["generation_retries"], 0)
        metadata = json.loads(
            (bot.archive.directory / "attempts/02/request.json").read_text()
        )
        self.assertEqual(metadata["kind"], "revision")

    def test_cooldown_allows_revision_at_10_seconds(self):
        responses = SequenceResponses([payload(REVISER)] * 3)
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        bot.choose({**OBS, "turn": 100})
        self.finish_attempt(bot)

        initial_prompt = user_prompt(responses.calls.get_nowait())
        self.assertIn("once every 10 real seconds", initial_prompt)
        self.assertIn("10-second revision cooldown", initial_prompt)

        self.clock.monotonic.return_value = 1009.999
        self.assertEqual(bot.choose({**OBS, "turn": 200})["speed"], 6)
        self.assertAlmostEqual(bot.strategy_state["cooldown"], 0.001)
        self.assertEqual(bot.stats["revision_requests"], 1)
        self.assertEqual(bot.stats["generation_attempts"], 2)

        self.clock.monotonic.return_value = 1010
        bot.choose({**OBS, "turn": 201})
        self.finish_attempt(bot)
        self.assertEqual(bot.stats["revision_requests"], 2)
        self.assertEqual(bot.stats["generation_attempts"], 3)
        self.assertEqual(responses.calls.qsize(), 2)

    def test_fresh_round_bypasses_revision_cooldown_without_resetting_it(self):
        responses = SequenceResponses([payload(REVISER)] * 4)
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        bot.choose({**OBS, "turn": 100})
        self.finish_attempt(bot)
        bot.on_round_started(None)
        self.assertIsNone(bot.decide)
        self.assertEqual(bot.strategy_state, {})
        self.finish_attempt(bot)
        bot.choose({**OBS, "turn": 100})
        self.assertEqual(bot.stats["generation_attempts"], 3)
        self.assertEqual(bot.stats["revision_requests"], 1)
        self.assertEqual(bot.strategy_state["cooldown"], 10)
        self.clock.monotonic.return_value += 10
        bot.choose({**OBS, "turn": 100})
        self.finish_attempt(bot)
        self.assertEqual(bot.stats["revision_requests"], 2)

    def test_revisions_continue_beyond_the_old_attempt_limit(self):
        responses = SequenceResponses([payload(REVISER)] * 11)
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        for _ in range(10):
            bot.choose({**OBS, "turn": 100})
            self.finish_attempt(bot)
            self.clock.monotonic.return_value += 10
        self.assertEqual(bot.stats["generation_attempts"], 11)
        self.assertEqual(bot.stats["revision_requests"], 10)
        self.assertEqual(bot.stats["generation_retries"], 0)
        self.assertEqual(bot.stats["status"], "active")
        self.assertEqual(responses.calls.qsize(), 11)

    def test_failed_revision_retries_keep_feedback_and_the_running_strategy(self):
        responses = SequenceResponses(
            [
                payload(REVISER),
                payload(
                    "def decide(self, observation):\n    return 'x' not in observation"
                ),
                payload(SOURCE),
            ]
        )
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        bot.choose({**OBS, "turn": 100})
        with self.assertLogs("tank_llm.base", level="WARNING"):
            _, command = self.finish_attempt(bot)
        self.assertEqual(command["speed"], 6)
        self.assertEqual(bot.stats["active_attempt"], 1)
        self.assertEqual(bot.stats["status"], "active")
        self.assertEqual(bot.stats["generation_retries"], 1)
        self.assertEqual(bot.stats["revision_requests"], 1)
        _, command = self.finish_attempt(bot)
        self.assertEqual(command["speed"], 8)
        responses.calls.get_nowait()
        responses.calls.get_nowait()
        retry = user_prompt(responses.calls.get_nowait())
        self.assertIn("REVISION:", retry)
        self.assertIn(REQUEST, retry)
        self.assertIn("RETRY:", retry)
        self.assertIn("Previous generated response", retry)

    def test_exhausted_failure_retries_do_not_limit_future_revisions(self):
        responses = SequenceResponses(
            [payload(REVISER)] + ["not JSON"] * 6 + [payload(SOURCE)]
        )
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        bot.choose({**OBS, "turn": 100})
        with self.assertLogs("tank_llm.base", level="WARNING"):
            for _ in range(6):
                _, command = self.finish_attempt(bot)
                self.assertEqual(command["speed"], 6)
        self.assertFalse(bot.generation_pending)
        self.assertEqual(bot.stats["generation_attempts"], 7)
        self.assertEqual(bot.stats["generation_retries"], 5)
        self.assertEqual(bot.stats["status"], "active")

        self.clock.monotonic.return_value += 10
        bot.choose({**OBS, "turn": 200})
        _, command = self.finish_attempt(bot)
        self.assertEqual(command["speed"], 8)
        self.assertEqual(bot.stats["generation_attempts"], 8)
        self.assertEqual(bot.stats["revision_requests"], 2)
        self.assertEqual(bot.stats["generation_retries"], 5)
        self.assertEqual(bot.stats["idle_turns"], 0)

    def test_runtime_failure_during_revision_is_archived_against_active_source(self):
        source = REVISER.replace(
            '    if observation["turn"] >= 100:',
            '    if observation["turn"] == 999:\n'
            '        return {"speed": 1 / 0}\n'
            '    if observation["turn"] >= 100:',
        )
        waiting = ControlledResponses("not JSON")
        handlers = iter(
            [
                lambda _: response(payload(source)),
                waiting,
                lambda _: response(payload(SOURCE)),
            ]
        )
        bot = self.bot(lambda request: next(handlers)(request))
        self.addCleanup(waiting.release.set)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        bot.choose({**OBS, "turn": 100})
        waiting.calls.get(timeout=2)
        with self.assertLogs("tank_llm.base", level="WARNING"):
            command = bot.choose({**OBS, "turn": 999})
        self.assertTrue(all(value == 0 for value in command.values()))
        self.assertEqual(bot.stats["status"], "pending")
        self.assertEqual(bot.stats["generation_attempts"], 2)
        self.assertIn(
            "ZeroDivisionError",
            (bot.archive.directory / "attempts/01/error.json").read_text(),
        )
        self.assertFalse((bot.archive.directory / "attempts/02/error.json").exists())
        waiting.release.set()
        with self.assertLogs("tank_llm.base", level="WARNING"):
            self.finish_attempt(bot)
        _, command = self.finish_attempt(bot)
        self.assertEqual(command["speed"], 8)
        self.assertEqual(bot.stats["generation_attempts"], 3)

    def test_new_match_resets_revision_cooldown_and_counters(self):
        responses = SequenceResponses([payload(REVISER)] * 4)
        bot = self.bot(responses)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        bot.choose({**OBS, "turn": 100})
        self.finish_attempt(bot)
        folder = bot.archive.directory
        bot.on_game_ended(None)
        runtime = json.loads((folder / "runtime.json").read_text())
        self.assertEqual(runtime["active_attempt"], 2)
        self.assertEqual(runtime["revision_requests"], 1)
        bot.on_game_started(EVENT)
        bot.on_round_started(None)
        self.finish_attempt(bot)
        self.assertEqual(bot.stats["revision_requests"], 0)
        self.assertIsNone(bot.last_revision_at)
        bot.choose({**OBS, "turn": 100})
        self.finish_attempt(bot)
        self.assertEqual(bot.stats["revision_requests"], 1)
        self.assertEqual(responses.calls.qsize(), 4)
