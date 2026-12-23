"""Download checksum-verified official portable JARs."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tank_llm.portable import download

if __name__ == "__main__":
    for kind in sys.argv[1:] or ["gui"]:
        print(download(kind))
