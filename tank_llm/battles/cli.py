"""Headless model/provider comparison using the official portable server."""

import argparse
import json
import logging
import uuid

import sentry_sdk

from ..config import load_env, load_settings, model_source, profiles
from ..paths import ROOT
from ..portable import download
from ..telemetry import flush, initialize
from .controller import connect_controller, play_matches, wait_for_bots
from .processes import start_processes
from .reports import collect_report, write_report


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bots",
        nargs="+",
        choices=profiles(),
        default=["GPTMini", "ClaudeHaiku", "GeminiFlash"],
    )
    parser.add_argument("--matches", type=int, default=2)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Require successful strategy generation and activation in every match",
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
    return args


def main(argv=None):
    args = parse_arguments(argv)
    load_env(ROOT / ".env")
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    initialize("battle")
    try:
        with sentry_sdk.start_transaction(name="battle.run", op="battle"):
            _run(args)
    finally:
        flush()


def _run(args):
    try:
        for name in args.bots:
            model_source(load_settings(name))
    except ValueError as error:
        raise SystemExit(str(error)) from None
    jar = download("server")
    output = ROOT / "artifacts" / ("battle-" + uuid.uuid4().hex)
    output.mkdir(parents=True)
    with start_processes(jar, output) as processes:
        with connect_controller(processes.url, processes.server) as connection:
            for name in args.bots:
                processes.start_bot(name)
            bots = wait_for_bots(connection, len(args.bots))
            if list((output / "strategies").glob("*/*/prompt.txt")):
                raise RuntimeError("Prefetch detected")
            results = play_matches(
                connection,
                bots,
                args.matches,
                args.rounds,
                args.match_timeout,
            )
            processes.assert_running()
            report = collect_report(
                output,
                args.bots,
                args.matches,
                args.strict,
                results,
                processes,
            )
            write_report(output, report)
            print(
                json.dumps(
                    {"results": results, "request_counts": report["request_counts"]},
                    indent=2,
                )
            )
            print("Evidence:", output)
            sentry_sdk.metrics.count("battle.completed", 1)
            logging.getLogger(__name__).info(
                "Battle completed (%s matches, %s rounds)", args.matches, args.rounds
            )
