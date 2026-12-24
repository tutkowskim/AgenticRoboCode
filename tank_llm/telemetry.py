"""Opt-in Sentry telemetry containing operational metadata only."""

import logging
import math
import os
import time
from contextlib import contextmanager

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration

LOG = logging.getLogger(__name__)


def _application_log(log, hint):
    # SDK/provider logs can contain request bodies and authorization details.
    if log.get("attributes", {}).get("logger.name", "").startswith("tank_llm."):
        return log
    return None


def initialize(component: str) -> bool:
    """Call after load_env; a blank DSN leaves Sentry disabled."""
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        rate = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "1.0"))
        if not math.isfinite(rate) or not 0 <= rate <= 1:
            raise ValueError
    except ValueError:
        raise ValueError("SENTRY_TRACES_SAMPLE_RATE must be between 0 and 1") from None
    sentry_sdk.init(
        dsn=dsn,
        environment=os.getenv("SENTRY_ENVIRONMENT", "development"),
        release=os.getenv("SENTRY_RELEASE") or None,
        traces_sample_rate=rate,
        enable_logs=True,
        send_default_pii=False,
        include_local_variables=False,
        default_integrations=False,
        auto_enabling_integrations=False,
        integrations=[LoggingIntegration(level=None, event_level=None)],
        before_send_log=_application_log,
        trace_propagation_targets=[],
    )
    sentry_sdk.set_tag("component", component)
    LOG.info("Sentry telemetry enabled for %s", component)
    return True


def flush() -> None:
    """Deliver buffered telemetry on normal process exit."""
    if sentry_sdk.is_initialized():
        sentry_sdk.flush(timeout=2)


@contextmanager
def generation_trace(metadata):
    """One independent transaction per worker attempt, including retries."""
    attributes = {key: metadata[key] for key in ("model", "route") if key in metadata}
    started = time.monotonic()
    with sentry_sdk.start_transaction(
        name="strategy.generate", op="strategy.generation"
    ) as transaction:
        for key, value in attributes.items():
            transaction.set_tag(key, value)
        transaction.set_data("attempt", metadata["attempt"])
        outcome = {"status": "failure"}
        try:
            yield outcome
        finally:
            attributes["status"] = outcome["status"]
            transaction.set_status(
                "ok" if outcome["status"] == "success" else "internal_error"
            )
            sentry_sdk.metrics.count(
                "strategy.generation.attempts", 1, attributes=attributes
            )
            sentry_sdk.metrics.distribution(
                "strategy.generation.duration",
                time.monotonic() - started,
                unit="second",
                attributes=attributes,
            )
            LOG.info(
                "Strategy generation %s (attempt %s)",
                outcome["status"],
                metadata["attempt"],
            )


def record_usage(usage: dict, model: str) -> None:
    for kind in ("input_tokens", "output_tokens", "total_tokens"):
        value = usage.get(kind)
        if isinstance(value, (int, float)) and value >= 0:
            sentry_sdk.metrics.distribution(
                "strategy.generation." + kind, value, attributes={"model": model}
            )


def record_match(name: str, stats: dict) -> None:
    attributes = {"bot": name, "status": stats.get("status", "pending")}
    sentry_sdk.metrics.count("bot.matches", 1, attributes=attributes)
    for key in (
        "idle_turns",
        "generated_turns",
        "failures",
        "generation_attempts",
        "generation_retries",
        "revision_requests",
        "round_requests",
        "activations",
    ):
        sentry_sdk.metrics.count("bot." + key, stats.get(key, 0), attributes=attributes)
