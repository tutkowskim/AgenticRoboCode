"""Exercise real SDK envelopes without sending telemetry over the network."""

import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from queue import Queue
from unittest.mock import patch

import sentry_sdk
from sentry_sdk.transport import Transport

from tank_llm import telemetry
from tank_llm.agent_runner import Generation
from tank_llm.artifacts import MatchArtifacts
from tank_llm.generation import generate_strategy
from tests.helpers import SOURCE


class MemoryTransport(Transport):
    def __init__(self, options):
        super().__init__(options)
        self.envelopes = []

    def capture_envelope(self, envelope):
        self.envelopes.append(envelope)


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        scope = sentry_sdk.get_global_scope()
        previous = scope.client
        self.addCleanup(scope.set_client, previous)
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        logger = logging.getLogger("tank_llm")
        previous_level = logger.level
        logger.setLevel(logging.INFO)
        self.addCleanup(logger.setLevel, previous_level)

    def enable(self, rate="1.0"):
        os.environ.update(
            SENTRY_DSN="https://public@example.test/1",
            SENTRY_TRACES_SAMPLE_RATE=rate,
        )
        original = sentry_sdk.init
        with patch.object(
            sentry_sdk,
            "init",
            side_effect=lambda **options: original(
                transport=MemoryTransport, **options
            ),
        ):
            self.assertTrue(telemetry.initialize("test"))
        self.client = sentry_sdk.get_client()
        self.addCleanup(self.client.close)

    def items(self, kind):
        telemetry.flush()
        result = []
        for envelope in self.client.transport.envelopes:
            for item in envelope.items:
                if item.headers["type"] == kind:
                    payload = item.payload.json
                    result.extend(payload.get("items", [payload]))
        return result

    def test_blank_dsn_does_not_initialize(self):
        with patch.object(sentry_sdk, "init") as initialize:
            self.assertFalse(telemetry.initialize("test"))
            initialize.assert_not_called()

    def test_invalid_sampling_is_rejected(self):
        os.environ["SENTRY_DSN"] = "https://public@example.test/1"
        for value in ("nan", "inf", "-1", "1.1", "invalid"):
            with self.subTest(value=value):
                os.environ["SENTRY_TRACES_SAMPLE_RATE"] = value
                with self.assertRaisesRegex(ValueError, "SENTRY_TRACES_SAMPLE_RATE"):
                    telemetry.initialize("test")

    def test_generation_logs_source_with_context_and_excludes_private_payloads(self):
        self.enable()
        content = json.dumps({"version": 1, "source": SOURCE})
        result = Queue()
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "tank_llm.generation.run_agent",
                return_value=Generation(content, {"usage": {"input_tokens": 12}}),
            ):
                generate_strategy(
                    None,
                    "private prompt",
                    {"name": "GPTMini", "api_key": "private key"},
                    MatchArtifacts(Path(directory)),
                    {
                        "attempt": 1,
                        "model": "test/model",
                        "provider_url": "private URL",
                    },
                    result,
                )
            self.assertEqual(
                (Path(directory) / "attempts/01/strategy.py").read_text(), SOURCE
            )
        self.assertIsNotNone(result.get_nowait().method)
        (transaction,) = self.items("transaction")
        self.assertEqual(transaction["contexts"]["trace"]["status"], "ok")
        self.assertEqual(len(transaction["spans"]), 2)
        trace_id = transaction["contexts"]["trace"]["trace_id"]
        metrics = self.items("trace_metric")
        self.assertEqual(len(metrics), 3)
        self.assertTrue(all(metric["trace_id"] == trace_id for metric in metrics))
        log = next(
            log for log in self.items("log") if "generation success" in log["body"]
        )
        self.assertEqual(log["trace_id"], trace_id)
        source_logs = [
            log
            for log in self.items("log")
            if "validated strategy source" in log["body"]
        ]
        self.assertEqual(len(source_logs), 1)
        source_log = source_logs[0]
        self.assertEqual(source_log["trace_id"], trace_id)
        self.assertIn(SOURCE, source_log["body"])
        self.assertIn(
            f"GPTMini match {Path(directory).name} attempt 1 model test/model",
            source_log["body"],
        )
        self.assertIn(
            str(Path(directory) / "attempts/01/strategy.py"), source_log["body"]
        )
        payloads = json.dumps([transaction, metrics, self.items("log")])
        for secret in ("private prompt", "private key", "private URL"):
            self.assertNotIn(secret, payloads)

    def test_failure_is_measured_without_exception_body(self):
        self.enable()
        result = Queue()
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "tank_llm.generation.run_agent",
                side_effect=RuntimeError("private body"),
            ):
                generate_strategy(
                    None,
                    "prompt",
                    {},
                    MatchArtifacts(Path(directory)),
                    {"attempt": 2, "model": "test/model"},
                    result,
                )
        self.assertIn("RuntimeError", result.get_nowait().error)
        (transaction,) = self.items("transaction")
        self.assertEqual(transaction["contexts"]["trace"]["status"], "internal_error")
        metrics = self.items("trace_metric")
        self.assertTrue(
            all(item["attributes"]["status"]["value"] == "failure" for item in metrics)
        )
        self.assertNotIn(
            "private body", json.dumps([transaction, metrics, self.items("log")])
        )

    def test_zero_trace_sampling_keeps_logs_and_metrics_and_filters_provider_logs(self):
        self.enable("0")
        logging.getLogger("openai").error("private provider response")
        with telemetry.generation_trace({"attempt": 1}) as outcome:
            outcome["status"] = "success"
        self.assertFalse(self.items("transaction"))
        self.assertEqual(len(self.items("trace_metric")), 2)
        logs = self.items("log")
        self.assertTrue(any("generation success" in log["body"] for log in logs))
        self.assertNotIn("private provider response", json.dumps(logs))

    def test_match_metrics_include_totals_without_turn_events(self):
        self.enable()
        telemetry.record_match(
            "GPTMini", {"idle_turns": 7, "generated_turns": 22, "status": "active"}
        )
        metrics = {item["name"]: item for item in self.items("trace_metric")}
        self.assertEqual(metrics["bot.matches"]["value"], 1)
        self.assertEqual(metrics["bot.idle_turns"]["value"], 7)
        self.assertEqual(metrics["bot.generated_turns"]["value"], 22)
