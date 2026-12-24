"""Start one configured bot from this checkout."""

import argparse
import logging

from .base import StrategyBot
from .config import load_env, load_settings, model_source, profiles
from .paths import ROOT
from .telemetry import flush, initialize


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=profiles())
    args = parser.parse_args()
    load_env(ROOT / ".env")
    try:
        settings = load_settings(args.name)
        provider = model_source(settings)
    except ValueError as error:
        parser.error(str(error))
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    initialize("bot")
    try:
        StrategyBot(settings, provider=provider).start()
    finally:
        flush()


if __name__ == "__main__":
    main()
