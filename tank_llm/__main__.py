import logging
import os
from pathlib import Path
import sys

from .base import ROOT, StrategyBot
from .profiles import settings
from .providers import create_provider


def load_env(path):
    # Literal KEY=value format; never executes shell content. Environment wins.
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#'):
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main():
    load_env(ROOT / '.env')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    name = sys.argv[1]
    config = settings(name)
    provider = create_provider(config['provider'], config['model'], config['route'], config['base_url'], config['api_key_env'])
    StrategyBot(name, config['style'], provider).start()


if __name__ == '__main__':
    main()
