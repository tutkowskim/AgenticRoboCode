"""Match boundaries, request counts, and instance-level monkey patching."""
from tank_llm.base import StrategyBot
from tank_llm.strategies import fallback

from tests.helpers import BotTestCase, ControlledProvider, EVENT, OBS


class LifecycleTests(BotTestCase):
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
                self.assertEqual(bot.match_number, 2)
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

