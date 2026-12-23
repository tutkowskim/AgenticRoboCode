import os
from pathlib import Path
import subprocess
import sys
from download import download

root = Path(__file__).resolve().parents[1]
# Keep server.properties and other application working files project-local.
runtime = root / '.runtime'
jar = download('gui')
subprocess.run(['java', '-jar', str(jar), *sys.argv[1:]], cwd=runtime, check=True)
