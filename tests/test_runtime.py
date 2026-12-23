import json
from pathlib import Path
import queue
import tempfile
import threading
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import patch

from tank_llm.base import StrategyBot
from tank_llm.providers import MockProvider, OpenRouterProvider
from tank_llm.strategy import actions, fallback, load_strategy

OBS = {'turn': 1, 'hit_wall': False, 'target': None}
EVENT = SimpleNamespace(game_setup=SimpleNamespace(arena_width=800, arena_height=600, number_of_rounds=2))


class ControlledProvider:
    def __init__(self):
        self.calls = queue.Queue()
        self.release = threading.Event()

    def generate(self, prompt):
        self.calls.put(prompt)
        self.release.wait(3)
        return json.dumps({'version': 1, 'source': 'def decide(self, observation):\n    self.strategy_state["used"] = 1\n    return {"speed": 8}'})


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def bot(self, provider=None, name='Aggressive'):
        return StrategyBot(name, name.lower(), provider or MockProvider(), self.temp.name)

    def test_match_requests_not_rounds_or_turns_and_instance_patching(self):
        for name in ['Aggressive', 'Defensive', 'Evasive']:
            with self.subTest(name=name):
                provider = ControlledProvider()
                bot = self.bot(provider, name)
                other = self.bot()
                self.assertTrue(provider.calls.empty())  # no construction prefetch
                bot.on_game_started(EVENT)
                provider.calls.get(timeout=2)
                first_match = bot.match_id
                self.assertEqual(bot.choose(OBS)['speed'], 6)  # pending fallback
                for _ in range(3):
                    bot.on_round_started(None)
                    for _ in range(10):
                        bot.choose(OBS)
                self.assertTrue(provider.calls.empty())
                provider.release.set()
                result = bot.pending.get(timeout=2)
                bot.pending.put(result)
                self.assertEqual(bot.choose(OBS)['speed'], 8)
                self.assertIs(bot.decide.__self__, bot)
                self.assertIs(other.decide.__func__, fallback)
                self.assertNotIn('decide', StrategyBot.__dict__)
                self.assertEqual(bot.strategy_state, {'used': 1})
                bot.on_round_started(None)
                self.assertEqual(bot.strategy_state, {'used': 1})
                bot.on_game_ended(None)
                bot.on_game_started(EVENT)  # same object/process, fresh match
                provider.calls.get(timeout=2)
                self.assertNotEqual(bot.match_id, first_match)
                self.assertEqual(bot.strategy_state, {})
                bot.pending.get(timeout=2)
                self.assertTrue(provider.calls.empty())
                bot.on_game_ended(None)

    def test_stale_result_cannot_patch_new_match(self):
        provider = ControlledProvider()
        bot = self.bot(provider)
        bot.on_game_started(EVENT)
        provider.calls.get(timeout=2)
        old = bot.pending
        bot.on_game_ended(None)
        provider.release.set()
        old.get(timeout=2)
        self.assertTrue(bot.pending.empty())
        self.assertEqual(bot.choose(OBS)['speed'], 6)

    def test_generation_loading_and_execution_failures(self):
        for payload in [RuntimeError('secret-value'), 'not JSON', json.dumps({'version':1,'source':'def decide(self, observation):\n    return {"speed": 1 / 0}'})]:
            class Broken:
                def generate(self, prompt):
                    if isinstance(payload, Exception):
                        raise payload
                    return payload
            bot = self.bot(Broken())
            bot.on_game_started(EVENT)
            result = bot.pending.get(timeout=2)
            bot.pending.put(result)
            self.assertEqual(bot.choose(OBS)['speed'], 6)
            self.assertIs(bot.decide.__func__, fallback)
        for value in [{'speed': float('nan')}, {'fire': 'bad'}, {'unknown': 1}]:
            with self.assertRaises(ValueError):
                actions(value)
        self.assertEqual(actions({'speed': 999})['speed'], 8)

    def test_loader_rejects_bad_interface_and_unsafe_syntax(self):
        for source in ['def run(self):\n    pass', 'def decide(self, observation, extra=1):\n    return {}',
                       'import os', 'def decide(self, observation):\n    while True: pass',
                       'def decide(self, observation):\n    return self.start()',
                       '@print\ndef decide(self, observation):\n    return {}']:
            with self.subTest(source=source), self.assertRaises(ValueError):
                load_strategy(json.dumps({'version':1, 'source':source}))

    def test_profile_overrides_are_per_bot(self):
        from tank_llm.profiles import settings
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(settings('GPTMini')['route'], 'openai')
            self.assertEqual(settings('GPTAzure')['route'], 'azure')
            self.assertEqual(settings('GPTMini')['model'], settings('GPTAzure')['model'])
            with patch.dict('os.environ', {'BOT_GPTMINI_MODEL': 'custom/model', 'LLM_PROVIDER': 'mock'}):
                self.assertEqual(settings('GPTMini')['model'], 'custom/model')
                self.assertNotEqual(settings('GPTAzure')['model'], 'custom/model')
                self.assertEqual(settings('GPTAzure')['provider'], 'mock')

    def test_openrouter_contract_and_no_retry(self):
        response = SimpleNamespace(read=lambda limit: json.dumps({'choices':[{'message':{'content':'strategy'}}]}).encode())
        class Context:
            def __enter__(self): return response
            def __exit__(self, *args): pass
        with patch.dict('os.environ', {'OPENROUTER_API_KEY':'test-key', 'LLM_MODEL':'test/model', 'OPENROUTER_ROUTE':'azure'}), patch('tank_llm.providers.urlopen', return_value=Context()) as send:
            self.assertEqual(OpenRouterProvider().generate('prompt').content, 'strategy')
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, 'https://openrouter.ai/api/v1/chat/completions')
            self.assertEqual(request.get_header('Authorization'), 'Bearer test-key')
            self.assertEqual(json.loads(request.data)['model'], 'test/model')
            self.assertEqual(json.loads(request.data)['provider']['only'], ['azure'])
            self.assertFalse(json.loads(request.data)['provider']['allow_fallbacks'])
            self.assertEqual(send.call_count, 1)
        with patch.dict('os.environ', {'OPENROUTER_API_KEY':'test-key'}), patch('tank_llm.providers.urlopen', side_effect=TimeoutError) as send:
            with self.assertRaises(TimeoutError):
                OpenRouterProvider().generate('prompt')
            self.assertEqual(send.call_count, 1)


if __name__ == '__main__':
    unittest.main()
