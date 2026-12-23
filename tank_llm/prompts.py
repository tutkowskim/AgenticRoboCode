"""Construct the complete, reproducible match-start prompt."""

import json

from .paths import PROMPT_ROOT
from .strategies import INTERFACE


def match_prompt(style: str, game_setup) -> str:
    context = {
        "arena_width": game_setup.arena_width,
        "arena_height": game_setup.arena_height,
        "rounds": game_setup.number_of_rounds,
    }
    play_style = (PROMPT_ROOT / f"{style}.txt").read_text(encoding="utf-8")
    return (
        f"{INTERFACE}\nSTYLE: {style}\n{play_style}\nMatch setup: {json.dumps(context)}"
    )
