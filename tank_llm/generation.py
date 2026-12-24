"""Background generation job; workers never mutate live bot state."""

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from queue import Queue

import sentry_sdk
from openai import APIStatusError

from .agent_runner import run_agent
from .artifacts import MatchArtifacts
from .providers import ModelSource
from .strategies import StrategyValidationError, load_strategy
from .telemetry import generation_trace, record_usage

MAX_RETRIES = 5
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class GenerationResult:
    method: Callable | None = None
    error: str | None = None
    response: str | None = None


def retry_prompt(prompt: str, error: str, previous_response: str | None) -> str:
    previous = (
        f"\nPrevious generated response:\n{previous_response[:20000]}\n"
        if previous_response is not None
        else ""
    )
    return (
        f"{prompt}\nRETRY: The previous attempt failed: {error}\n{previous}"
        "Call validate_strategy with a corrected complete strategy. Follow the supported Python subset "
        "exactly."
    )


def generate_strategy(
    provider: ModelSource,
    prompt: str,
    agent_arguments: dict,
    archive: MatchArtifacts,
    request_metadata: dict,
    result_queue: Queue,
    publish_latest: Callable | None = None,
) -> None:
    if publish_latest is None:

        def publish_latest(operation, *args):
            operation(*args)

    with generation_trace(request_metadata) as outcome:
        started = time.monotonic()
        attempt = request_metadata["attempt"]
        attempt_archive = MatchArtifacts(
            archive.directory / "attempts" / f"{attempt:02d}"
        )
        response = None
        stage = "request archival"

        def latency_ms() -> float:
            return round((time.monotonic() - started) * 1000, 2)

        try:
            publish_latest(archive.clear_generation)
            publish_latest(archive.save_request, prompt, request_metadata)
            attempt_archive.save_request(prompt, request_metadata)
            stage = "provider request"
            with sentry_sdk.start_span(op="ai.request", name="strategy.request"):
                generation = run_agent(provider, prompt, agent_arguments)
                record_usage(
                    generation.metadata.get("usage", {}),
                    request_metadata.get("model", "unknown"),
                )
            response = generation.content
            stage = "response archival"
            attempt_archive.save_generation(generation, latency_ms())
            publish_latest(archive.save_generation, generation, latency_ms())
            stage = "strategy validation"
            if generation.validation_error is not None:
                raise StrategyValidationError(generation.validation_error)
            with sentry_sdk.start_span(
                op="strategy.validate", name="strategy.validate"
            ):
                method = load_strategy(generation.content)
            stage = "source archival"
            attempt_archive.save_source(generation.content)
            publish_latest(archive.save_source, generation.content)
            LOG.info(
                "%s match %s attempt %s model %s: validated strategy source (%s)\n%s",
                agent_arguments.get("name", "unknown"),
                archive.directory.name,
                attempt,
                request_metadata.get("model", "unknown"),
                attempt_archive.directory / "strategy.py",
                json.loads(generation.content)["source"],
            )
            outcome["status"] = "success"
            result_queue.put(GenerationResult(method=method, response=response))
        except Exception as error:
            # Only our controlled validator messages may include exception details.
            reason = (
                str(error)
                if isinstance(error, StrategyValidationError)
                else f"{type(error).__name__} during {stage}"
            )
            if isinstance(error, APIStatusError) and stage == "provider request":
                reason = (
                    f"{type(error).__name__} (HTTP {error.status_code}) during {stage}"
                )
                if error.status_code == 404:
                    reason += "; check provider URL, model ID, route, and supported request parameters"
            for target in (attempt_archive, archive):
                try:
                    details = {
                        "error_type": type(error).__name__,
                        "reason": reason,
                        "attempt": attempt,
                        "latency_ms": latency_ms(),
                    }
                    if target is archive:
                        publish_latest(target.write_json, "error.json", details)
                    else:
                        target.write_json("error.json", details)
                except OSError:
                    pass
            result_queue.put(GenerationResult(error=reason, response=response))
