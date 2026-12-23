"""Background generation job; workers never mutate live bot state."""

import time
from queue import Queue

from .agent_runner import run_agent
from .artifacts import MatchArtifacts
from .providers import ModelSource
from .strategies import load_strategy


def generate_strategy(
    provider: ModelSource,
    prompt: str,
    agent_arguments: dict,
    archive: MatchArtifacts,
    request_metadata: dict,
    result_queue: Queue,
) -> None:
    started = time.monotonic()

    def latency_ms() -> float:
        return round((time.monotonic() - started) * 1000, 2)

    try:
        archive.save_request(prompt, request_metadata)
        generation = run_agent(provider, prompt, agent_arguments)
        archive.save_generation(generation, latency_ms())
        method = load_strategy(generation.content)
        archive.save_source(generation.content)
        result_queue.put((method, None))
    except Exception as error:
        # Do not expose exception bodies or client credentials in archives or logs.
        try:
            archive.write_json(
                "error.json",
                {
                    "error_type": type(error).__name__,
                    "latency_ms": latency_ms(),
                },
            )
        except OSError:
            pass
        result_queue.put((None, type(error).__name__))
