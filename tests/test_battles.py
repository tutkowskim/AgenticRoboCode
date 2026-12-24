"""Battle deadlines, protocol failures, and lifecycle verification."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tank_llm.artifacts import MatchArtifacts
from tank_llm.battles.cli import main, parse_arguments
from tank_llm.battles.controller import (
    connect_controller,
    play_matches,
    receive,
    wait_for_bots,
)
from tank_llm.battles.processes import BattleProcesses
from tank_llm.battles.reports import collect_report


class ControllerTests(unittest.TestCase):
    def test_receive_uses_remaining_time_and_rejects_expired_deadline(self):
        connection = Mock()
        connection.recv.return_value = '{"type": "BotListUpdate", "bots": []}'
        with patch("tank_llm.battles.controller.time.monotonic", return_value=10):
            self.assertEqual(receive(connection, 10.05)["type"], "BotListUpdate")
            self.assertAlmostEqual(connection.recv.call_args.kwargs["timeout"], 0.05)
            connection.reset_mock()
            with self.assertRaises(TimeoutError):
                receive(connection, 10)
            connection.recv.assert_not_called()

    def test_bot_updates_cannot_extend_join_deadline(self):
        connection = Mock()
        connection.recv.return_value = '{"type": "BotListUpdate", "bots": []}'
        with patch(
            "tank_llm.battles.controller.time.monotonic", side_effect=[0, 1, 16]
        ):
            with self.assertRaises(TimeoutError):
                wait_for_bots(connection, 2)
        self.assertEqual(connection.recv.call_count, 1)

    def test_ticks_cannot_extend_match_deadline(self):
        connection = Mock()
        connection.recv.return_value = '{"type": "TickEventForObserver"}'
        with patch("tank_llm.battles.controller.time.monotonic", side_effect=[0, 1, 3]):
            with self.assertRaises(TimeoutError):
                play_matches(connection, [], matches=1, rounds=1, timeout=2)
        self.assertEqual(connection.recv.call_count, 1)

    def test_handshake_failure_closes_connection(self):
        for failure in (TimeoutError(), ValueError()):
            with self.subTest(failure=type(failure).__name__):
                connection = Mock()
                connection.recv.side_effect = failure
                with patch(
                    "tank_llm.battles.controller.connect", return_value=connection
                ):
                    with self.assertRaises(type(failure)):
                        connect_controller("ws://localhost", Mock())
                connection.close.assert_called_once()

    def test_completed_match_has_requested_rounds_and_ticks(self):
        connection = Mock()
        connection.recv.side_effect = [
            json.dumps({"type": "RoundStartedEvent"}),
            json.dumps({"type": "TickEventForObserver"}),
            json.dumps({"type": "GameEndedEventForObserver", "results": []}),
        ]
        result = play_matches(connection, [], matches=1, rounds=1, timeout=2)
        self.assertEqual(result, [{"match": 1, "ticks": 1, "rounds": 1, "scores": []}])

    def test_incomplete_match_is_rejected(self):
        connection = Mock()
        connection.recv.return_value = json.dumps(
            {"type": "GameEndedEventForObserver", "results": []}
        )
        with self.assertRaises(RuntimeError):
            play_matches(connection, [], matches=1, rounds=1, timeout=2)


class ReportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.output = Path(temporary.name)
        self.archive = MatchArtifacts(
            self.output / "strategies" / "Example" / "match-id"
        )
        self.archive.write_json("request.json", {"match_number": 1})
        self.generation = {
            "sdk_requests": 1,
            "verification": {
                "tool": "validate_strategy",
                "passed": True,
                "checks_run": 5,
            },
        }
        self.archive.write_json("generation.json", self.generation)
        self.attempt = MatchArtifacts(self.archive.directory / "attempts/01")
        self.attempt.write_json("generation.json", self.generation)
        self.runtime = {
            "idle_turns": 1,
            "generated_turns": 1,
            "generation_attempts": 1,
            "activations": 1,
            "status": "active",
        }
        (self.output / "Example.log").write_text(
            "initial request scheduled\ngenerated strategy activated\n",
            encoding="utf-8",
        )
        self.processes = SimpleNamespace(bots=[SimpleNamespace(pid=123)])

    def collect(self):
        return collect_report(self.output, ["Example"], 1, True, [], self.processes)

    def test_report_counts_fresh_round_requests_and_accepts_superseded_workers(self):
        self.runtime.update(
            round_requests=3,
            generation_attempts=3,
            generation_retries=0,
            active_attempt=3,
            superseded_attempts=[1, 2],
        )
        # Round 2 ended before its worker even published the request archive.
        self.archive.write_json("runtime.json", self.runtime)
        MatchArtifacts(self.archive.directory / "attempts/03").write_json(
            "generation.json", self.generation
        )
        report = self.collect()
        self.assertEqual(report["request_counts"]["Example"]["requests"], 3)
        self.runtime["superseded_attempts"] = []
        self.archive.write_json("runtime.json", self.runtime)
        with self.assertRaises(RuntimeError):
            self.collect()

    def test_report_waits_for_bot_runtime_metrics(self):
        def finish_match(_delay):
            self.archive.write_json("runtime.json", self.runtime)

        with patch(
            "tank_llm.battles.reports.time.sleep", side_effect=finish_match
        ) as sleep:
            report = self.collect()
        sleep.assert_called_once()
        self.assertEqual(report["telemetry"]["Example"][0]["runtime"], self.runtime)

    def test_missing_runtime_metrics_time_out(self):
        with patch("tank_llm.battles.reports.time.monotonic", side_effect=[0, 6]):
            with self.assertRaisesRegex(TimeoutError, "Example"):
                self.collect()

    def test_strict_report_rejects_missing_or_invalid_telemetry(self):
        self.archive.write_json("runtime.json", self.runtime)
        for generation in ({"sdk_requests": 2}, {}):
            with self.subTest(generation=generation):
                self.archive.write_json("generation.json", generation)
                with self.assertRaises(RuntimeError):
                    self.collect()

    def test_report_counts_retries_and_accepts_recovered_failures(self):
        self.attempt.write_json(
            "error.json", {"reason": "Unsupported Python syntax: NotIn"}
        )
        second = MatchArtifacts(self.archive.directory / "attempts/02")
        second.write_json("generation.json", self.generation)
        self.runtime.update(generation_attempts=2, failures=1)
        self.archive.write_json("runtime.json", self.runtime)
        report = self.collect()
        self.assertEqual(
            report["request_counts"]["Example"], {"requests": 2, "activations": 1}
        )
        self.assertEqual(len(report["telemetry"]["Example"][0]["attempts"]), 2)

    def test_strict_report_rejects_exhausted_or_over_budget_matches(self):
        for values in (
            {"status": "exhausted"},
            {"generation_attempts": 7},
            {"status": "pending"},
        ):
            with self.subTest(values=values):
                self.archive.write_json("runtime.json", {**self.runtime, **values})
                with self.assertRaises(RuntimeError):
                    self.collect()

    def test_strict_report_requires_tool_verification(self):
        self.archive.write_json("runtime.json", self.runtime)
        for verification in ({}, {"tool": "validate_strategy", "passed": False}):
            with self.subTest(verification=verification):
                self.archive.write_json(
                    "generation.json", {"sdk_requests": 1, "verification": verification}
                )
                with self.assertRaises(RuntimeError):
                    self.collect()

    def test_report_accepts_unlimited_revisions_and_three_digit_attempts(self):
        for number in range(2, 102):
            MatchArtifacts(
                self.archive.directory / "attempts" / f"{number:02d}"
            ).write_json("generation.json", self.generation)
        self.runtime.update(
            generation_attempts=101,
            generation_retries=0,
            revision_requests=100,
            activations=101,
            active_attempt=101,
        )
        self.archive.write_json("runtime.json", self.runtime)
        report = self.collect()
        self.assertEqual(
            report["request_counts"]["Example"], {"requests": 101, "activations": 101}
        )
        attempts = report["telemetry"]["Example"][0]["attempts"]
        self.assertEqual([item["attempt"] for item in attempts], list(range(1, 102)))

    def test_report_uses_active_strategy_when_latest_revision_fails_or_is_pending(self):
        revision = MatchArtifacts(self.archive.directory / "attempts/02")
        revision.write_json("request.json", {"kind": "revision"})
        self.runtime.update(
            generation_attempts=2,
            generation_retries=0,
            revision_requests=1,
            active_attempt=1,
        )
        for pending in (True, False):
            with self.subTest(pending=pending):
                self.runtime["generation_pending"] = pending
                if not pending:
                    error = {"reason": "Failed revision"}
                    revision.write_json("error.json", error)
                    self.archive.write_json("error.json", error)
                self.archive.clear_generation()
                self.archive.write_json("runtime.json", self.runtime)
                report = self.collect()
                self.assertEqual(report["request_counts"]["Example"]["requests"], 2)

    def test_pending_revision_can_outlive_runtime_publication_before_archival(self):
        self.runtime.update(
            generation_attempts=2,
            generation_retries=0,
            revision_requests=1,
            active_attempt=1,
            generation_pending=True,
        )
        self.archive.clear_generation()
        self.archive.write_json("runtime.json", self.runtime)
        report = self.collect()
        self.assertEqual(report["request_counts"]["Example"]["requests"], 2)
        self.runtime["generation_pending"] = False
        self.archive.write_json("runtime.json", self.runtime)
        with self.assertRaises(RuntimeError):
            self.collect()

    def test_exited_process_is_rejected(self):
        server = Mock()
        server.poll.return_value = 1
        with self.assertRaises(RuntimeError):
            BattleProcesses(self.output, server, "ws://localhost").assert_running()


class BattleCommandTests(unittest.TestCase):
    def test_advanced_models_can_be_selected_together(self):
        names = [
            "GPTAstra",
            "GPTSol",
            "ClaudeOpus",
            "GeminiCarbon",
            "DeepSeekFlash",
            "MistralMedium",
            "Qwen35B",
        ]
        self.assertEqual(parse_arguments(["--bots", *names]).bots, names)

    def test_default_comparison_selects_each_model_once(self):
        self.assertEqual(
            parse_arguments([]).bots, ["GPTMini", "ClaudeHaiku", "GeminiFlash"]
        )

    def test_offline_flag_is_not_accepted(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            parse_arguments(["--mock"])
        self.assertEqual(error.exception.code, 2)

    def test_strict_validation_can_be_used_with_configured_providers(self):
        self.assertTrue(parse_arguments(["--strict"]).strict)

    def test_missing_credentials_fail_before_downloading_or_starting_processes(self):
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("tank_llm.battles.cli.load_env"),
            patch("tank_llm.battles.cli.download") as download,
            patch("tank_llm.battles.cli.start_processes") as start,
        ):
            with self.assertRaisesRegex(
                SystemExit, "GPTMini: provider API key is missing"
            ):
                main([])
        download.assert_not_called()
        start.assert_not_called()
