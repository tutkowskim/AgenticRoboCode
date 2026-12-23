"""Collect archived strategy telemetry and write comparison results."""

import csv
import json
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


def collect_report(output, names, match_count, strict, results, processes, mock):
    counts, measurements = {}, {}
    for name in names:
        log = (output / f"{name}.log").read_text(encoding="utf-8")
        counts[name] = {
            "requests": log.count("initial request scheduled"),
            "activations": log.count("generated strategy activated"),
        }
        assert "Traceback" not in log, log
        matches = telemetry(output, name)
        if strict:
            assert counts[name] == {
                "requests": match_count,
                "activations": match_count,
            }, log
            assert "strategy failed" not in log and "generation failed" not in log, log
            assert len(matches) == match_count
            assert all(item["generation"]["sdk_requests"] == 1 for item in matches)
            assert all(
                item["runtime"]["fallback_turns"] > 0
                and item["runtime"]["generated_turns"] > 0
                for item in matches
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
