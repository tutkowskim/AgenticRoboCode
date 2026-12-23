"""Collect archived strategy telemetry and write comparison results."""

import csv
import json
import time
from pathlib import Path


def telemetry(output: Path, name: str) -> list[dict]:
    matches = []
    for folder in sorted((output / "strategies" / name).glob("*")):
        item = {"match_id": folder.name}
        for kind in ("request", "generation", "runtime", "error"):
            path = folder / f"{kind}.json"
            if path.exists():
                item[kind] = json.loads(path.read_text(encoding="utf-8"))
        item["match"] = item.get("request", {}).get("match_number")
        matches.append(item)
    return sorted(matches, key=lambda item: item["match"] or 0)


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


def collect_report(output, names, match_count, strict, results, processes, mock):
    wait_for_runtime(output, names, match_count)
    counts, measurements = {}, {}
    for name in names:
        log = (output / f"{name}.log").read_text(encoding="utf-8")
        counts[name] = {
            "requests": log.count("initial request scheduled"),
            "activations": log.count("generated strategy activated"),
        }
        if "Traceback" in log:
            raise RuntimeError(
                f"{name} raised an exception; inspect {output / (name + '.log')}"
            )
        matches = telemetry(output, name)
        if strict:
            if (
                counts[name] != {"requests": match_count, "activations": match_count}
                or "strategy failed" in log
                or "generation failed" in log
                or len(matches) != match_count
                or any(
                    item.get("generation", {}).get("sdk_requests") != 1
                    or item.get("runtime", {}).get("fallback_turns", 0) <= 0
                    or item.get("runtime", {}).get("generated_turns", 0) <= 0
                    for item in matches
                )
            ):
                raise RuntimeError(
                    f"{name} failed strict lifecycle validation; inspect {output}"
                )
        measurements[name] = matches
    return {
        "results": results,
        "bot_pids": [process.pid for process in processes.bots],
        "request_counts": counts,
        "mock": mock,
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
