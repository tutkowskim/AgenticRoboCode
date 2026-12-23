"""Headless model/provider comparison using the official portable server."""

import argparse
import json
import time
import uuid

from ..config import load_env, profiles
from ..paths import ROOT
from ..portable import download
from .controller import connect_controller, play_matches, wait_for_bots
from .processes import start_processes
from .reports import collect_report, write_report


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bots",
        nargs="+",
        choices=profiles(),
        default=["GPTMini", "GPTAzure", "ClaudeHaiku", "GeminiFlash"],
    )
    parser.add_argument("--matches", type=int, default=2)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument(
        "--mock", action="store_true", help="Force all selected bots to mock"
    )
    parser.add_argument(
        "--strict", action="store_true", help="Assert mock lifecycle invariants"
    )
    parser.add_argument("--match-timeout", type=int, default=180)
    args = parser.parse_args(argv)
    if (
        args.matches < 1
        or args.rounds < 1
        or args.match_timeout < 1
        or len(args.bots) < 2
        or len(set(args.bots)) != len(args.bots)
    ):
        parser.error(
            "Use positive matches/rounds/timeout and at least two distinct bots"
        )
    if args.strict and not args.mock:
        parser.error("--strict requires --mock")
    return args


def main(argv=None):
    args = parse_arguments(argv)
    load_env(ROOT / ".env")
    jar = download("server")
    output = ROOT / "artifacts" / ("battle-" + uuid.uuid4().hex)
    output.mkdir(parents=True)
    with start_processes(jar, output) as processes:
        with connect_controller(processes.url, processes.server) as connection:
            for name in args.bots:
                processes.start_bot(name, args.mock)
            bots = wait_for_bots(connection, len(args.bots))
            assert not list((output / "strategies").glob("*/*/prompt.txt")), (
                "Prefetch detected"
            )
            results = play_matches(
                connection,
                bots,
                args.matches,
                args.rounds,
                args.match_timeout,
            )
            processes.assert_running()
            # Ended events reach bots asynchronously; allow metrics/logs to flush.
            time.sleep(0.2)
            report = collect_report(
                output,
                args.bots,
                args.matches,
                args.strict,
                results,
                processes,
                args.mock,
            )
            write_report(output, report)
            print(
                json.dumps(
                    {"results": results, "request_counts": report["request_counts"]},
                    indent=2,
                )
            )
            print("Evidence:", output)
