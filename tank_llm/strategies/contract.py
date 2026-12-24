"""Model-facing response schema, action limits, and validation."""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict


class StrategyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    source: str


INTERFACE = """You must call validate_strategy with {"version": 1, "source": "..."}
before claiming the strategy is complete. Only a passing tool result completes
the strategy. Do not submit a plain-text final response or skip verification.
source defines exactly one undecorated Python method: def decide(self, observation).
It returns a dict with numeric actions: speed [-8,8], turn [-10,10],
gun_turn [-20,20], radar_turn [-45,45], fire [0,3] (0 means no shot).
The returned dict may also include "revise_strategy": a nonempty string asking
the LLM to revise this strategy, with your reason and requested improvements.
Choose when revision is useful based on observations and private memory.
Revisions are unlimited, but accepted at most once every 30 real seconds and
only when no generation is pending. The first revision has no cooldown.
The current strategy keeps running while the replacement is generated and
verified. A replacement starts with empty strategy_state. Requests made during
the cooldown or pending generation are ignored; normal actions still apply.
Positive rotation is counterclockwise, angles are degrees, 0 points east.
observation is a dict: turn, round, x, y, direction, gun_direction, energy,
speed, arena_width, arena_height, hit_wall, hit_by_bullet, target.
observation also includes revision_pending (bool) and revision_cooldown (seconds
until another revision is allowed, 0 when ready).
target is None or a dict: id, x, y, energy, direction, speed, turn, bearing,
gun_bearing, distance. Bearings are signed relative angles [-180,180].
Observations describe the latest completed turn; targets may be stale.
Use self.strategy_state (a dict reset at each ROUND and replacement) for private memory.
Allowed Python: local assignment, dict literals, subscripts, if/else, return,
boolean operations, comparisons == != < <= > >= is is not, and + - * / %,
conditional expressions, and abs/min/max calls with positional arguments.
Do not use in/not in, //, +=/-=, tuples, lists, or unpacking assignments.
Use state.get("key", default) instead of membership tests, x = x + 1 instead
of x += 1, and one variable per assignment instead of x, y = ... .
Only attribute access: self.strategy_state and .get on dicts. No imports,
loops, comprehensions, recursion, annotations, decorators, exception handling,
or other calls. No access to the Bot API, I/O, credentials, or game loop.
The engine clamps action ranges, so avoid redundant clamping.
No exponentiation. Use numeric state only.
Example: def decide(self, observation):\n    return {"speed": 6, "turn": 3, "radar_turn": 45}
"""


LIMITS = {
    "speed": (-8, 8),
    "turn": (-10, 10),
    "gun_turn": (-20, 20),
    "radar_turn": (-45, 45),
    "fire": (0, 3),
}


def actions(value):
    if not isinstance(value, dict) or set(value) - (
        LIMITS.keys() | {"revise_strategy"}
    ):
        raise ValueError("Invalid actions")
    if "revise_strategy" in value and (
        not isinstance(value["revise_strategy"], str)
        or not value["revise_strategy"].strip()
    ):
        raise ValueError("revise_strategy must be a nonempty string")
    result = {}
    for key, (low, high) in LIMITS.items():
        number = value.get(key, 0)
        if type(number) not in (int, float) or not math.isfinite(number):
            raise ValueError("Actions must be finite numbers")
        result[key] = max(low, min(high, number))
    return result
