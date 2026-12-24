"""Strategy syntax validation and action limits."""

import json

from tank_llm.strategies import StrategyValidationError, actions, load_strategy
from tests.helpers import SOURCE, BotTestCase


class StrategyTests(BotTestCase):
    def test_loader_allows_floor_division(self):
        source = (
            "def decide(self, observation):\n"
            "    return {'speed': observation['value'] // 2}\n"
        )
        method = load_strategy(json.dumps({"version": 1, "source": source}))
        for value, expected in [(7, 3), (-7, -4), (7.5, 3.0)]:
            with self.subTest(value=value):
                self.assertEqual(
                    method(self.bot(), {"value": value})["speed"], expected
                )

    def test_source_and_response_have_no_character_limit(self):
        source = "# " + "x" * 25000 + "\n" + SOURCE
        raw = json.dumps({"version": 1, "source": source})
        method = load_strategy(raw)
        self.assertEqual(method(self.bot(), {})["speed"], 8)

    def test_loader_accepts_strategy_above_former_node_limit(self):
        source = (
            "def decide(self, observation):\n"
            + "    x = 1\n" * 150
            + "    return {'speed': x}\n"
        )
        method = load_strategy(json.dumps({"version": 1, "source": source}))
        self.assertEqual(method(self.bot(), {})["speed"], 1)

    def test_source_and_response_still_require_strings(self):
        for raw, message in (
            (None, "Response must be a JSON string"),
            (123, "Response must be a JSON string"),
            (json.dumps({"version": 1, "source": None}), "Source must be a string"),
            (json.dumps({"version": 1, "source": 123}), "Source must be a string"),
        ):
            with (
                self.subTest(raw=raw),
                self.assertRaisesRegex(StrategyValidationError, message),
            ):
                load_strategy(raw)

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

    def test_validation_diagnostics_identify_rejected_construct(self):
        cases = [
            (
                "def decide(self, observation):\n    return 'x' not in observation",
                "NotIn",
            ),
            (
                "def decide(self, observation):\n    x, y = 1, 2\n    return {}",
                "separate assignments",
            ),
            (
                "def decide(self, observation):\n    x = 1\n    x += 1\n    return {}",
                "AugAssign at line 3",
            ),
        ]
        for source, message in cases:
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(StrategyValidationError, message),
            ):
                load_strategy(json.dumps({"version": 1, "source": source}))
