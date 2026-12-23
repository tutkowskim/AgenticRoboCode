"""Shared Bot API lifecycle, agent policy, and local strategy execution."""

import logging
import queue
import threading
import uuid
from pathlib import Path
from types import MethodType

from agents import ModelRetrySettings, ModelSettings
from robocode_tank_royale.bot_api import Bot, BotInfo

from .artifacts import MatchArtifacts
from .config import BotSettings, model_source
from .generation import generate_strategy
from .observations import ObservationTracker
from .paths import BOT_ROOT
from .prompts import match_prompt
from .providers import ModelSource
from .strategies import INTERFACE, StrategyResponse, actions, fallback

LOG = logging.getLogger(__name__)


class StrategyBot(Bot):
    def __init__(
        self,
        settings: BotSettings,
        provider: ModelSource | None = None,
        artifact_root: Path | None = None,
    ):
        super().__init__(
            BotInfo.from_file(str(BOT_ROOT / settings.name / f"{settings.name}.json"))
        )
        self.settings = settings
        self.name = settings.name
        self.provider = provider if provider is not None else model_source(settings)
        self.artifact_root = Path(artifact_root or settings.artifact_root)
        self.lock = threading.RLock()
        self.match_id = None
        self.match_number = 0
        self.archive = None
        self.stats = {}
        self.pending = queue.Queue()
        self.strategy_state = {}
        self.decide = MethodType(fallback, self)
        self.observations = ObservationTracker()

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
            self.observations.reset()
            prompt = match_prompt(self.settings.style, event.game_setup)
            self.archive = MatchArtifacts(
                self.artifact_root / self.name / self.match_id
            )
            self.stats = {"fallback_turns": 0, "generated_turns": 0, "failures": 0}
            LOG.info("%s match %s: initial request scheduled", self.name, self.match_id)
            threading.Thread(
                target=generate_strategy,
                args=(
                    self.provider,
                    prompt,
                    self.agent_arguments(),
                    self.archive,
                    {
                        "match_number": self.match_number,
                        **self.provider.describe(),
                        "route": self.settings.route,
                    },
                    self.pending,
                ),
                daemon=True,
                name=f"{self.name}-strategy",
            ).start()

    def agent_arguments(self) -> dict:
        """Required SDK arguments stay under the shared base class's control."""
        return {
            "name": self.name,
            "instructions": INTERFACE,
            "output_type": StrategyResponse,
            "tools": [],
            "handoffs": [],
            "model_settings": ModelSettings(
                max_tokens=3000,
                preserve_raw_usage=True,
                timeout=self.settings.timeout,
                retry=ModelRetrySettings(max_retries=0),
                extra_body=self.settings.routing_body(),
            ),
        }

    def on_game_ended(self, event):
        with self.lock:
            if self.archive:
                try:
                    self.archive.write_json("runtime.json", self.stats)
                except OSError:
                    LOG.warning("%s could not save runtime metrics", self.name)
            self.match_id = None
            self.archive = None
            self.pending = queue.Queue()
            self._fallback()

    def on_game_aborted(self, event):
        self.on_game_ended(event)

    def on_round_started(self, event):
        # No requests here; strategy and memory survive rounds, observations do not.
        with self.lock:
            self.observations.reset()

    def on_scanned_bot(self, event):
        self.observations.scanned(event)

    def on_hit_wall(self, event):
        self.observations.wall_turn = event.turn_number

    def on_hit_by_bullet(self, event):
        self.observations.hit_turn = event.turn_number

    def choose(self, observation):
        with self.lock:
            try:
                method, error = self.pending.get_nowait()
            except queue.Empty:
                pass
            else:
                if method:
                    self.decide = MethodType(method, self)
                    self.stats["activation_turn"] = observation.get("turn")
                    self.stats["activation_round"] = observation.get("round")
                    LOG.info(
                        "%s match %s: generated strategy activated",
                        self.name,
                        self.match_id,
                    )
                else:
                    self.stats["failures"] = self.stats.get("failures", 0) + 1
                    LOG.warning(
                        "%s generation failed (%s); using fallback", self.name, error
                    )
            try:
                command = actions(self.decide(observation))
                key = (
                    "fallback_turns"
                    if self.decide.__func__ is fallback
                    else "generated_turns"
                )
                self.stats[key] = self.stats.get(key, 0) + 1
                return command
            except Exception as error:
                self.stats["failures"] = self.stats.get("failures", 0) + 1
                self.stats["fallback_turns"] = self.stats.get("fallback_turns", 0) + 1
                LOG.warning(
                    "%s strategy failed (%s); using fallback",
                    self.name,
                    type(error).__name__,
                )
                self._fallback()
                return actions(self.decide(observation))

    def run(self):
        while self.running:
            command = self.choose(self.observations.snapshot(self))
            self.target_speed = command["speed"]
            self.turn_rate = command["turn"]
            self.gun_turn_rate = command["gun_turn"]
            self.radar_turn_rate = command["radar_turn"]
            if command["fire"] > 0:
                self.set_fire(command["fire"])
            self.go()
