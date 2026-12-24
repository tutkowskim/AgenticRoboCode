"""Required agent tool for validating and exercising a proposed strategy."""

import json
from types import SimpleNamespace
from typing import Literal

from agents import function_tool

from .contract import actions
from .loader import StrategyValidationError, load_strategy


def verify_strategy(version: int, source: str) -> dict:
    response = {"version": version, "source": source}
    checks_run = 0
    try:
        method = load_strategy(json.dumps(response))
        state = SimpleNamespace(strategy_state={})
        base = {
            "turn": 1,
            "round": 1,
            "x": 400,
            "y": 300,
            "direction": 0,
            "gun_direction": 0,
            "energy": 100,
            "speed": 0,
            "arena_width": 800,
            "arena_height": 600,
            "hit_wall": False,
            "hit_by_bullet": False,
            "target": None,
            "revision_pending": False,
            "revision_cooldown": 0,
        }
        target = {
            "id": 2,
            "x": 600,
            "y": 300,
            "energy": 80,
            "direction": 180,
            "speed": 4,
            "turn": 2,
            "bearing": 30,
            "gun_bearing": -5,
            "distance": 200,
        }
        scenarios = [
            {},
            {"turn": 2, "target": target},
            {
                "turn": 20,
                "x": 20,
                "y": 20,
                "energy": 15,
                "speed": 6,
                "hit_wall": True,
                "hit_by_bullet": True,
                "target": {
                    **target,
                    "gun_bearing": -60,
                    "bearing": -120,
                    "distance": 350,
                },
            },
            {
                "turn": 21,
                "energy": 5,
                "target": {**target, "energy": 0},
                "revision_pending": True,
                "revision_cooldown": 10,
            },
            {"round": 2},
        ]
        for scenario in scenarios:
            checks_run += 1
            actions(method(state, {**base, **scenario}))
    except StrategyValidationError as error:
        reason = str(error)
    except Exception as error:
        reason = f"{type(error).__name__} during verification case {checks_run}"
    else:
        reason = None
    return {
        "response": response,
        "passed": reason is None,
        "reason": reason,
        "checks_run": checks_run,
    }


@function_tool(failure_error_function=None)
def validate_strategy(version: Literal[1], source: str) -> str:
    """Verify the complete strategy before submission. A passing result completes it.

    Checks the restricted Python contract and exercises representative observations
    with and without targets, wall/bullet hits, low energy, and a new round.

    Args:
        version: Strategy interface version, always 1.
        source: The complete def decide(self, observation) Python source to verify.
    """
    return json.dumps(verify_strategy(version, source))
