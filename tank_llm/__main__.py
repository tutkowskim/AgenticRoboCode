"""Start one configured bot from this checkout."""

import argparse
import logging

from .base import StrategyBot
from .config import load_env, load_settings, profiles
from .paths import ROOT


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=profiles())
    args = parser.parse_args()
    load_env(ROOT / ".env")
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    StrategyBot(load_settings(args.name)).start()


if __name__ == "__main__":
    main()
