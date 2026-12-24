"""Construct reproducible match context and strategy revision prompts."""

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
        "Other bots will not wait for you to finish thinking. The round continues "
        "while you generate a strategy, and your bot remains idle until a verified "
        "strategy is ready. A quick initial strategy that you later revise is "
        "optimal for this challenge: submit a simple, valid strategy promptly, "
        "then use revise_strategy to improve it during play, respecting the "
        "30-second revision cooldown.\n"
        "Choose your own playing style and strategy for this match. "
        "Evaluate the arena setup and available observations, consider tactical "
        "tradeoffs, and implement the approach you judge most likely to win. "
        "Decide how movement, scanning, aiming, firing, and energy management "
        "should work together, including how tactics adapt as conditions change.\n"
        f"Match setup: {json.dumps(context)}"
    )


def revision_prompt(
    prompt: str, response: str, request: str, observation: dict, state: dict
) -> str:
    return (
        f"{prompt}\nREVISION: The running strategy requests a revision.\n"
        f"Requested improvements:\n{request}\n"
        f"Current strategy response:\n{response}\n"
        f"Current observation: {json.dumps(observation)}\n"
        f"Current strategy memory: {json.dumps(state)}\n"
        "Use this feedback and match context to improve the strategy. "
        "Call validate_strategy with the complete revised strategy. "
        "The replacement starts with empty strategy_state."
    )
