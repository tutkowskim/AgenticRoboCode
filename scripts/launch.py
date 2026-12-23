from pathlib import Path
import subprocess
import sys
from download import download

root = Path(__file__).resolve().parents[1]
# Launch the portable JAR from its dedicated working directory.
runtime = root / '.runtime'
jar = download('gui')
subprocess.run(['java', '-jar', str(jar), *sys.argv[1:]], cwd=runtime, check=True)
