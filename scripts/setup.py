"""Use an existing Python >=3.10; never downloads a runtime."""

import pathlib
import re
import subprocess
import sys
import venv

ROOT = pathlib.Path(__file__).resolve().parents[1]
if sys.version_info < (3, 10):
    raise SystemExit(
        "Python >=3.10 required. Run this script with an existing compatible Python."
    )
try:
    result = subprocess.run(
        ["java", "-version"], check=True, capture_output=True, text=True
    )
    version_text = result.stderr + result.stdout
    print(version_text, end="")
    match = re.search(r'version "(\d+)(?:\.(\d+))?', version_text)
    major = (
        int(match[2]) if match and match[1] == "1" else int(match[1]) if match else 0
    )
    if major < 11:
        raise SystemExit("Existing Java >=11 required; no runtime will be installed.")
except (OSError, subprocess.CalledProcessError):
    raise SystemExit(
        "Existing Java >=11 required on PATH; no runtime will be installed."
    )
python = (
    ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
)
if not python.exists():
    venv.create(ROOT / ".venv", with_pip=True)
subprocess.run(
    [
        str(python),
        "-c",
        'import sys; assert sys.version_info >= (3, 10), "Project venv requires Python >=3.10"',
    ],
    check=True,
)
subprocess.run(
    [
        str(python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-cache-dir",
        "-r",
        str(ROOT / "requirements.lock.txt"),
    ],
    check=True,
)
print(
    "All included bots use OpenRouter. Set OPENROUTER_API_KEY in .env before launching bots."
)
