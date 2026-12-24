"""Collect archived strategy telemetry and write comparison results."""

import csv
import json
import time
from pathlib import Path

from ..generation import MAX_RETRIES


def read_metrics(folder: Path) -> dict:
    metrics = {}
    for kind in ("request", "generation", "runtime", "error"):
        path = folder / f"{kind}.json"
        try:
            content = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            # A pending retry may replace the latest attempt after the match ends.
            continue
        metrics[kind] = json.loads(content)
    return metrics


def telemetry(output: Path, name: str) -> list[dict]:
    matches = []
    for folder in sorted((output / "strategies" / name).glob("*")):
        item = {"match_id": folder.name, **read_metrics(folder)}
        item["attempts"] = [
            {"attempt": int(path.name), **read_metrics(path)}
            for path in sorted(
                (
                    path
                    for path in (folder / "attempts").glob("*")
                    if path.is_dir() and path.name.isdecimal()
                ),
                key=lambda path: int(path.name),
            )
        ]
        item["match"] = item.get("request", {}).get("match_number")
        matches.append(item)
    return sorted(matches, key=lambda item: item["match"] or 0)


def successful_match(item: dict) -> bool:
    runtime = item.get("runtime", {})
    attempts = item.get("attempts", [])
    count = runtime.get("generation_attempts", 0)
    revisions = runtime.get("revision_requests", 0)
    rounds = runtime.get("round_requests", 1)
    retries = runtime.get("generation_retries", count - rounds - revisions)
    active_attempt = runtime.get("active_attempt", count)
    archived_attempts = [attempt["attempt"] for attempt in attempts]
    expected_attempts = list(range(1, count + 1))
    superseded = set(runtime.get("superseded_attempts", []))
    unfinished = superseded | ({count} if runtime.get("generation_pending") else set())
    expected_attempts = [
        number
        for number in expected_attempts
        if number not in unfinished or number in archived_attempts
    ]
    active_generation = (
        next(
            (
                attempt.get("generation", {})
                for attempt in attempts
                if attempt["attempt"] == active_attempt
            ),
            {},
        )
        if "active_attempt" in runtime
        else item.get("generation", {})
    )
    return (
        count >= 1
        and revisions >= 0
        and 0 <= retries <= MAX_RETRIES
        and rounds >= 1
        and count == rounds + revisions + retries
        and 1 <= active_attempt <= count
        and runtime.get("status") == "active"
        and 1 <= runtime.get("activations", 0) <= count
        and runtime.get("generated_turns", 0) > 0
        and active_generation.get("sdk_requests") == 1
        and active_generation.get("verification", {}).get("passed") is True
        and active_generation.get("verification", {}).get("tool") == "validate_strategy"
        and archived_attempts == expected_attempts
        and all(
            attempt.get("generation", {}).get("sdk_requests") == 1
            or ("generation" not in attempt and "error" in attempt)
            or (attempt["attempt"] in unfinished and "generation" not in attempt)
            for attempt in attempts
        )
    )


def wait_for_runtime(output: Path, names: list[str], match_count: int, timeout=5):
    """Wait for bot end callbacks to publish metrics after the observer ends."""
    deadline = time.monotonic() + timeout
    while True:
        pending = [
            name
            for name in names
            if len(list((output / "strategies" / name).glob("*/runtime.json")))
            < match_count
        ]
        if not pending:
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(
                f"Missing runtime metrics for {', '.join(pending)}; inspect {output}"
            )
        time.sleep(min(0.05, remaining))


def collect_report(output, names, match_count, strict, results, processes):
    wait_for_runtime(output, names, match_count)
    counts, measurements = {}, {}
    for name in names:
        log = (output / f"{name}.log").read_text(encoding="utf-8")
        if "Traceback" in log:
            raise RuntimeError(
                f"{name} raised an exception; inspect {output / (name + '.log')}"
            )
        matches = telemetry(output, name)
        counts[name] = {
            "requests": sum(
                item.get("runtime", {}).get("generation_attempts", 0)
                for item in matches
            ),
            "activations": sum(
                item.get("runtime", {}).get("activations", 0) for item in matches
            ),
        }
        if strict:
            if len(matches) != match_count or not all(
                successful_match(item) for item in matches
            ):
                raise RuntimeError(
                    f"{name} failed strict lifecycle validation; inspect {output}"
                )
        measurements[name] = matches
    return {
        "results": results,
        "bot_pids": [process.pid for process in processes.bots],
        "request_counts": counts,
        "processes_reused": True,
        "telemetry": measurements,
    }


def write_report(output: Path, report: dict) -> None:
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    fields = ["match", "name", "rank", "totalScore", "firstPlaces", "bulletDamage"]
    with (output / "scores.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for result in report["results"]:
            for score in result["scores"]:
                writer.writerow(
                    {
                        "match": result["match"],
                        **{key: score.get(key) for key in fields if key != "match"},
                    }
                )
