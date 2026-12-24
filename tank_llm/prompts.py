"""Construct the complete, reproducible match-start prompt."""

import json

from .strategies import INTERFACE


def match_prompt(game_setup) -> str:
    context = {
        "arena_width": game_setup.arena_width,
        "arena_height": game_setup.arena_height,
        "rounds": game_setup.number_of_rounds,
    }
    return (
        f"{INTERFACE}\n"
        "Choose your own playing style and strategy for this match. "
        "Evaluate the arena setup and available observations, consider tactical "
        "tradeoffs, and implement the approach you judge most likely to win. "
        "Decide how movement, scanning, aiming, firing, and energy management "
        "should work together, including how tactics adapt as conditions change.\n"
        f"Match setup: {json.dumps(context)}"
    )
