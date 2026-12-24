"""Shared Bot API lifecycle, agent policy, and local strategy execution."""

import logging
import queue
import threading
import time
import uuid
from pathlib import Path
from types import MethodType

from agents import ModelRetrySettings, ModelSettings
from robocode_tank_royale.bot_api import Bot, BotInfo

from .artifacts import MatchArtifacts
from .config import BotSettings, model_source
from .generation import MAX_RETRIES, generate_strategy, retry_prompt
from .observations import ObservationTracker
from .paths import BOT_ROOT
from .prompts import match_prompt, revision_prompt
from .providers import ModelSource
from .strategies import INTERFACE, actions
from .strategies.verification import validate_strategy
from .telemetry import record_match

LOG = logging.getLogger(__name__)
REVISION_INTERVAL_SECONDS = 30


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
        self.round_index = 0
        self.match_prompt = ""
        self.archive = None
        self.stats = {}
        self.pending = queue.Queue()
        self.generation_pending = False
        self.prompt = ""
        self.generation_prompt = ""
        self.active_response = None
        self.last_revision_at = None
        self.strategy_state = {}
        self.decide = None
        self.observations = ObservationTracker()

    def _clear_strategy(self):
        self.decide = None
        self.strategy_state = {}
        self.active_response = None
        self.stats.pop("active_attempt", None)

    def _schedule_generation(self, error=None, response=None, *, prompt=None):
        """Called under the lock; only failure retries consume the match budget."""
        if self.match_id is None or self.generation_pending:
            return False
        if error is not None:
            if self.stats["generation_retries"] >= MAX_RETRIES:
                self.stats["status"] = "active" if self.decide else "exhausted"
                LOG.warning(
                    "%s match %s: retry limit reached (%s retries)",
                    self.name,
                    self.match_id,
                    MAX_RETRIES,
                )
                return False
            self.stats["generation_retries"] += 1
        if prompt is not None:
            self.generation_prompt = prompt
        attempt = self.stats["generation_attempts"] + 1
        self.stats["generation_attempts"] = attempt
        self.stats["status"] = "active" if self.decide else "pending"
        self.generation_pending = True
        request_prompt = (
            retry_prompt(self.generation_prompt, error, response)
            if error is not None
            else self.generation_prompt
        )
        kind = "retry" if error is not None else "revision" if prompt else "round"
        if kind == "round":
            LOG.info(
                "%s match %s round %s: initial request scheduled",
                self.name,
                self.match_id,
                self.round_index,
            )
        elif error is not None:
            LOG.info(
                "%s match %s: retry %s/%s scheduled (%s)",
                self.name,
                self.match_id,
                self.stats["generation_retries"],
                MAX_RETRIES,
                error,
            )
        else:
            LOG.info("%s match %s: revision scheduled", self.name, self.match_id)
        result_queue = self.pending

        def publish_latest(operation, *args):
            # Serialize publication with round changes so stale workers only
            # write their own attempt archives.
            with self.lock:
                if self.pending is result_queue and self.match_id is not None:
                    operation(*args)

        threading.Thread(
            target=generate_strategy,
            args=(
                self.provider,
                request_prompt,
                self.agent_arguments(),
                self.archive,
                {
                    "match_number": self.match_number,
                    "round": self.round_index,
                    "attempt": attempt,
                    "kind": kind,
                    **self.provider.describe(),
                    "route": self.settings.route,
                },
                result_queue,
                publish_latest,
            ),
            daemon=True,
            name=f"{self.name}-strategy-{attempt}",
        ).start()
        return True

    def _revision_cooldown(self):
        if self.last_revision_at is None:
            return 0
        return max(
            0, REVISION_INTERVAL_SECONDS - (time.monotonic() - self.last_revision_at)
        )

    def _request_revision(self, request, observation):
        if (
            self.match_id is None
            or self.generation_pending
            or self._revision_cooldown() > 0
        ):
            return
        prompt = revision_prompt(
            self.prompt, self.active_response, request, observation, self.strategy_state
        )
        if self._schedule_generation(prompt=prompt):
            self.last_revision_at = time.monotonic()
            self.stats["revision_requests"] += 1

    def _idle(self):
        if self.match_id is not None:
            self.stats["idle_turns"] += 1
        return actions({})

    def on_game_started(self, event):
        # Called once by the API per game (match), before round 1, including reuse.
        with self.lock:
            self.match_id = uuid.uuid4().hex
            self.match_number += 1
            self.round_index = 0
            self.pending = queue.Queue()
            self.generation_pending = False
            self.last_revision_at = None
            self._clear_strategy()
            self.observations.reset()
            self.match_prompt = match_prompt(event.game_setup)
            self.prompt = ""
            self.generation_prompt = ""
            self.archive = MatchArtifacts(
                self.artifact_root / self.name / self.match_id
            )
            self.stats = {
                "idle_turns": 0,
                "generated_turns": 0,
                "failures": 0,
                "generation_attempts": 0,
                "generation_retries": 0,
                "revision_requests": 0,
                "round_requests": 0,
                "superseded_attempts": [],
                "activations": 0,
            }

    def agent_arguments(self) -> dict:
        """Required SDK arguments stay under the shared base class's control."""
        routing = self.settings.routing_body()
        return {
            "name": self.name,
            "instructions": INTERFACE,
            "output_type": str,
            "tools": [validate_strategy],
            "handoffs": [],
            "tool_use_behavior": "stop_on_first_tool",
            "model_settings": ModelSettings(
                max_tokens=self.settings.max_tokens,
                preserve_raw_usage=True,
                timeout=self.settings.timeout,
                retry=ModelRetrySettings(max_retries=0),
                tool_choice="validate_strategy",
                # OpenRouter's strict parameter filter rejects this field even
                # when false. The runner still requires exactly one tool call.
                parallel_tool_calls=None if routing is not None else False,
                extra_body=routing,
            ),
        }

    def on_game_ended(self, event):
        with self.lock:
            if self.archive:
                self.stats["generation_pending"] = self.generation_pending
                record_match(self.name, self.stats)
                try:
                    self.archive.write_json("runtime.json", self.stats)
                except OSError:
                    LOG.warning("%s could not save runtime metrics", self.name)
            self.match_id = None
            self.archive = None
            self.pending = queue.Queue()
            self.generation_pending = False
            self.last_revision_at = None
            self.prompt = ""
            self.match_prompt = ""
            self.generation_prompt = ""
            self._clear_strategy()

    def on_game_aborted(self, event):
        self.on_game_ended(event)

    def on_round_started(self, event):
        with self.lock:
            if self.match_id is None:
                return
            if self.generation_pending:
                self.stats["superseded_attempts"].append(
                    self.stats["generation_attempts"]
                )
            self.pending = queue.Queue()
            self.generation_pending = False
            self._clear_strategy()
            self.observations.reset()
            self.round_index = getattr(event, "round_number", self.round_index + 1)
            self.prompt = f"{self.match_prompt}\nCurrent round: {self.round_index}. Start with a fresh strategy; generation time counts toward this round."
            self.generation_prompt = self.prompt
            self.stats["round_requests"] += 1
            self._schedule_generation()

    def on_scanned_bot(self, event):
        self.observations.scanned(event)

    def on_hit_wall(self, event):
        self.observations.wall_turn = event.turn_number

    def on_hit_by_bullet(self, event):
        self.observations.hit_turn = event.turn_number

    def choose(self, observation):
        with self.lock:
            try:
                result = self.pending.get_nowait()
            except queue.Empty:
                pass
            else:
                self.generation_pending = False
                if result.method is not None:
                    self.strategy_state = {}
                    self.decide = MethodType(result.method, self)
                    self.active_response = result.response
                    self.stats["status"] = "active"
                    self.stats["active_attempt"] = self.stats["generation_attempts"]
                    self.stats["activations"] += 1
                    self.stats["activation_turn"] = observation.get("turn")
                    self.stats["activation_round"] = observation.get("round")
                    LOG.info(
                        "%s match %s: generated strategy activated",
                        self.name,
                        self.match_id,
                    )
                else:
                    self.stats["failures"] = self.stats.get("failures", 0) + 1
                    LOG.warning("%s generation failed (%s)", self.name, result.error)
                    self._schedule_generation(result.error, result.response)
            if self.decide is None:
                return self._idle()
            observation = {
                **observation,
                "revision_pending": self.generation_pending,
                "revision_cooldown": self._revision_cooldown(),
            }
            try:
                decision = self.decide(observation)
                command = actions(decision)
                if decision.get("revise_strategy") is not None:
                    self._request_revision(decision["revise_strategy"], observation)
                self.stats["generated_turns"] = self.stats.get("generated_turns", 0) + 1
                return command
            except Exception as error:
                self.stats["failures"] = self.stats.get("failures", 0) + 1
                reason = f"{type(error).__name__} during strategy execution or action validation"
                LOG.warning(
                    "%s strategy failed (%s)",
                    self.name,
                    reason,
                )
                if self.archive is not None:
                    attempt = self.stats["active_attempt"]
                    details = {
                        "error_type": type(error).__name__,
                        "reason": reason,
                        "attempt": attempt,
                    }
                    try:
                        MatchArtifacts(
                            self.archive.directory / "attempts" / f"{attempt:02d}"
                        ).write_json("error.json", details)
                        if not self.generation_pending:
                            self.archive.write_json("error.json", details)
                    except OSError:
                        LOG.warning("%s could not save strategy error", self.name)
                response = self.active_response
                self._clear_strategy()
                if self.generation_pending:
                    self.stats["status"] = "pending"
                self._schedule_generation(reason, response)
                return self._idle()

    def run(self):
        while self.running:
            command = self.choose(self.observations.snapshot(self))
            self.target_speed = command["speed"]
            self.turn_rate = command["turn"]
            self.gun_turn_rate = command["gun_turn"]
            self.radar_turn_rate = command["radar_turn"]
            self.set_fire(command["fire"])
            self.go()
