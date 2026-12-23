"""Run headless comparisons from a project checkout."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tank_llm.battles.cli import main

if __name__ == "__main__":
    main()
