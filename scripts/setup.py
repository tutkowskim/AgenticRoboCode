"""Use an existing Python >=3.10; never downloads a runtime."""
import pathlib
import subprocess
import sys
import venv

ROOT = pathlib.Path(__file__).resolve().parents[1]
if sys.version_info < (3, 10):
    raise SystemExit('Python >=3.10 required. Run this script with an existing compatible Python.')
try:
    subprocess.run(['java', '-version'], check=True)
except (OSError, subprocess.CalledProcessError):
    raise SystemExit('Existing Java >=11 required on PATH; no runtime will be installed.')
venv.create(ROOT / '.venv', with_pip=True)
python = ROOT / '.venv' / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(ROOT / 'requirements.txt')], check=True)
