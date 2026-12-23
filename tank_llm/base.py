import json
import logging
import math
import os
from pathlib import Path
import queue
import threading
import time
from types import MethodType
import uuid

from agents import ModelRetrySettings, ModelSettings
from robocode_tank_royale.bot_api import Bot, BotInfo
from .providers import Generation, create_provider
from .strategy import INTERFACE, StrategyResponse, actions, fallback, load_strategy

ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger(__name__)


class StrategyBot(Bot):
    def __init__(self, name, style, provider=None, artifact_root=None):
        super().__init__(BotInfo.from_file(str(ROOT / 'bots' / name / f'{name}.json')))
        self.name = name
        self.style = style
        self.provider = provider if provider is not None else create_provider()
        self.artifact_root = Path(artifact_root or os.getenv('LLM_ARTIFACT_DIR', str(ROOT / 'artifacts')))
        self.lock = threading.RLock()
        self.match_id = None
        self.match_number = 0
        self.match_dir = None
        self.stats = {}
        self.pending = queue.Queue()
        self.strategy_state = {}
        self.decide = MethodType(fallback, self)
        self.target = None
        self.wall_turn = self.hit_turn = -100

    def _fallback(self):
        self.decide = MethodType(fallback, self)
        self.strategy_state = {}

    def on_game_started(self, event):
        # Called once by the API per game (match), before round 1, including reuse.
        with self.lock:
            self.match_id = uuid.uuid4().hex
            self.match_number += 1
            self.pending = queue.Queue()
            self._fallback()
            self.target = None
            self.wall_turn = self.hit_turn = -100
            prompt = (INTERFACE + f'\nSTYLE: {self.style}\n' +
                      (ROOT / 'prompts' / f'{self.style}.txt').read_text() +
                      '\nMatch setup: ' + json.dumps({
                          'arena_width': event.game_setup.arena_width,
                          'arena_height': event.game_setup.arena_height,
                          'rounds': event.game_setup.number_of_rounds}))
            destination = self.artifact_root / self.name / self.match_id
            self.match_dir = destination
            self.stats = {'fallback_turns': 0, 'generated_turns': 0, 'failures': 0}
            LOG.info('%s match %s: initial request scheduled', self.name, self.match_id)
            threading.Thread(target=self._generate, args=(prompt, destination, self.pending, self.match_number),
                             daemon=True, name=f'{self.name}-strategy').start()

    def agent_arguments(self):
        # Shared required arguments: profiles can select providers/models, not the contract.
        return {'name': self.name, 'instructions': INTERFACE,
                'output_type': StrategyResponse, 'tools': [], 'handoffs': [],
                'model_settings': ModelSettings(max_tokens=3000, preserve_raw_usage=True,
                    timeout=float(os.getenv('LLM_TIMEOUT', '30')),
                    retry=ModelRetrySettings(max_retries=0))}

    def _generate(self, prompt, destination, result_queue, match_number):
        # Worker never mutates live bot state. Old matches have their own queues.
        started = time.monotonic()
        try:
            destination.mkdir(parents=True, exist_ok=True)
            (destination / 'prompt.txt').write_text(prompt)
            (destination / 'request.json').write_text(json.dumps({
                'match_number': match_number,
                'provider': getattr(self.provider, 'provider', type(self.provider).__name__),
                'model': getattr(self.provider, 'model', 'mock'),
                'route': getattr(self.provider, 'route', '')}))
            generated = self.provider.generate(prompt, agent_arguments=self.agent_arguments())
            raw = generated.content if isinstance(generated, Generation) else generated
            metadata = generated.metadata if isinstance(generated, Generation) else {}
            metadata['latency_ms'] = round((time.monotonic() - started) * 1000, 2)
            (destination / 'generation.json').write_text(json.dumps(metadata, indent=2))
            (destination / 'response.json').write_text(raw)
            method = load_strategy(raw)
            (destination / 'strategy.py').write_text(json.loads(raw)['source'])
            result_queue.put((method, None))
        except Exception as error:
            # Error bodies and exception text may include provider details; log type only.
            try:
                (destination / 'error.json').write_text(json.dumps({'error_type': type(error).__name__, 'latency_ms': round((time.monotonic() - started) * 1000, 2)}))
            except OSError:
                pass
            result_queue.put((None, type(error).__name__))

    def on_game_ended(self, event):
        with self.lock:
            if self.match_dir:
                try:
                    self.match_dir.mkdir(parents=True, exist_ok=True)
                    (self.match_dir / 'runtime.json').write_text(json.dumps(self.stats, indent=2))
                except OSError:
                    LOG.warning('%s could not save runtime metrics', self.name)
            self.match_id = None
            self.match_dir = None
            self.pending = queue.Queue()
            self._fallback()

    def on_game_aborted(self, event):
        self.on_game_ended(event)

    def on_round_started(self, event):
        # No requests here; strategy and memory survive rounds, observations do not.
        with self.lock:
            self.target = None
            self.wall_turn = self.hit_turn = -100

    def on_scanned_bot(self, event):
        self.target = {'id': event.scanned_bot_id, 'x': event.x, 'y': event.y,
                       'energy': event.energy, 'direction': event.direction,
                       'speed': event.speed, 'turn': event.turn_number}

    def on_hit_wall(self, event):
        self.wall_turn = event.turn_number

    def on_hit_by_bullet(self, event):
        self.hit_turn = event.turn_number

    def observation(self):
        target = dict(self.target) if self.target else None
        if target:
            angle = math.degrees(math.atan2(target['y'] - self.y, target['x'] - self.x))
            target.update(bearing=self.calc_bearing(angle), gun_bearing=self.calc_gun_bearing(angle),
                          distance=math.hypot(target['x'] - self.x, target['y'] - self.y))
        return {key: getattr(self, key) for key in (
            'turn_number', 'round_number', 'x', 'y', 'direction', 'gun_direction',
            'energy', 'speed', 'arena_width', 'arena_height')} | {
                'turn': self.turn_number, 'round': self.round_number, 'target': target,
                'hit_wall': self.turn_number - self.wall_turn <= 12,
                'hit_by_bullet': self.turn_number - self.hit_turn <= 12}

    def choose(self, observation):
        with self.lock:
            try:
                method, error = self.pending.get_nowait()
            except queue.Empty:
                pass
            else:
                if method:
                    self.decide = MethodType(method, self)
                    self.stats['activation_turn'] = observation.get('turn')
                    self.stats['activation_round'] = observation.get('round')
                    LOG.info('%s match %s: generated strategy activated', self.name, self.match_id)
                else:
                    self.stats['failures'] = self.stats.get('failures', 0) + 1
                    LOG.warning('%s generation failed (%s); using fallback', self.name, error)
            try:
                command = actions(self.decide(observation))
                key = 'fallback_turns' if self.decide.__func__ is fallback else 'generated_turns'
                self.stats[key] = self.stats.get(key, 0) + 1
                return command
            except Exception as error:
                self.stats['failures'] = self.stats.get('failures', 0) + 1
                self.stats['fallback_turns'] = self.stats.get('fallback_turns', 0) + 1
                LOG.warning('%s strategy failed (%s); using fallback', self.name, type(error).__name__)
                self._fallback()
                return actions(self.decide(observation))

    def run(self):
        while self.running:
            command = self.choose(self.observation())
            self.target_speed = command['speed']
            self.turn_rate = command['turn']
            self.gun_turn_rate = command['gun_turn']
            self.radar_turn_rate = command['radar_turn']
            if command['fire'] > 0:
                self.set_fire(command['fire'])
            self.go()
