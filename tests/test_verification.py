"""The agent must use the verification tool before completing a strategy."""

import json

from tank_llm.agent_runner import run_agent
from tank_llm.strategies.verification import verify_strategy
from tests.helpers import SOURCE, BotTestCase, response


class VerificationTests(BotTestCase):
    def test_large_strategy_passes_the_required_sdk_tool(self):
        source = "# " + "x" * 25000 + "\n" + SOURCE
        content = json.dumps({"version": 1, "source": source})
        bot = self.bot(lambda _: response(content))
        generated = run_agent(bot.provider, "Create a strategy", bot.agent_arguments())
        self.assertIsNone(generated.validation_error)
        self.assertEqual(json.loads(generated.content)["source"], source)
        self.assertTrue(generated.metadata["verification"]["passed"])
        self.assertEqual(generated.metadata["verification"]["checks_run"], 5)

    def test_multiple_tool_calls_cannot_complete_a_strategy(self):
        import httpx2

        content = json.dumps({"version": 1, "source": SOURCE})

        def multiple_calls(_):
            payload = response(content).json()
            calls = payload["choices"][0]["message"]["tool_calls"]
            calls.append({**calls[0], "id": "second-validation"})
            return httpx2.Response(200, json=payload)

        bot = self.bot(multiple_calls)
        generated = run_agent(bot.provider, "Create a strategy", bot.agent_arguments())
        self.assertIsNotNone(generated.validation_error)
        self.assertFalse(generated.metadata["verification"]["passed"])
        self.assertEqual(generated.metadata["sdk_requests"], 1)

    def test_plain_completion_cannot_bypass_required_tool(self):
        content = json.dumps({"version": 1, "source": SOURCE})
        bot = self.bot(lambda _: response(content, tool_call=False))
        generated = run_agent(bot.provider, "Create a strategy", bot.agent_arguments())
        self.assertIn("Call validate_strategy", generated.validation_error)
        self.assertFalse(generated.metadata["verification"]["passed"])
        self.assertEqual(generated.metadata["verification"]["checks_run"], 0)
        self.assertEqual(generated.metadata["sdk_requests"], 1)

    def test_tool_rejects_runtime_and_action_errors_before_completion(self):
        for source in (
            'def decide(self, observation):\n    return {"speed": 1 / 0}',
            'def decide(self, observation):\n    return {"speed": "bad"}',
        ):
            with self.subTest(source=source):
                content = json.dumps({"version": 1, "source": source})
                bot = self.bot(lambda _, content=content: response(content))
                generated = run_agent(
                    bot.provider, "Create a strategy", bot.agent_arguments()
                )
                self.assertIn("verification case 1", generated.validation_error)
                self.assertFalse(generated.metadata["verification"]["passed"])
                self.assertEqual(json.loads(generated.content)["source"], source)
                self.assertEqual(generated.metadata["sdk_requests"], 1)

    def test_tool_checks_target_hits_low_energy_and_next_round(self):
        source = """def decide(self, observation):
    target = observation["target"]
    if observation["round"] == 2:
        return {"speed": 1 / 0}
    if target:
        return {"speed": target["speed"], "fire": 1 if observation["energy"] > 10 else 0}
    return {"speed": 0}
"""
        checked = verify_strategy(1, source)
        self.assertFalse(checked["passed"])
        self.assertEqual(checked["checks_run"], 5)
        self.assertIn("ZeroDivisionError", checked["reason"])

    def test_only_the_tool_verified_source_is_returned(self):
        content = json.dumps({"version": 1, "source": SOURCE})

        def with_unverified_message(_):
            payload = response(content).json()
            payload["choices"][0]["message"]["content"] = json.dumps(
                {
                    "version": 1,
                    "source": 'def decide(self, observation):\n    return {"speed": 1 / 0}',
                }
            )
            import httpx2

            return httpx2.Response(200, json=payload)

        bot = self.bot(with_unverified_message)
        generated = run_agent(bot.provider, "Create a strategy", bot.agent_arguments())
        self.assertIsNone(generated.validation_error)
        self.assertEqual(json.loads(generated.content)["source"], SOURCE)
        self.assertTrue(generated.metadata["verification"]["passed"])
