import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tank_llm.portable import download

root = Path(__file__).resolve().parents[1]
# Launch the portable JAR from its dedicated working directory.
runtime = root / ".runtime"
jar = download("gui")
subprocess.run(["java", "-jar", str(jar), *sys.argv[1:]], cwd=runtime, check=True)
