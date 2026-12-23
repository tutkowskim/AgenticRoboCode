"""Download official pinned portable artifacts, verifying release SHA-256 digests."""
import hashlib
from pathlib import Path
import sys
from urllib.request import urlopen

VERSION = '1.7.0'
DIGESTS = {
    'gui': 'cd459834a12764d32df3dddb803cf87719ceb341b96061e8c355822f5def54cd',
    'server': 'f281d598afcf379aee70302edd0105f26fa1eccdef0cfc998d07a8f4175dcbdf',
}
ROOT = Path(__file__).resolve().parents[1] / '.runtime'

def download(kind):
    name = f'robocode-tankroyale-{kind}-{VERSION}.jar'
    target = ROOT / name
    ROOT.mkdir(exist_ok=True)
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == DIGESTS[kind]:
        return target
    url = f'https://github.com/robocode-dev/tank-royale/releases/download/v{VERSION}/{name}'
    with urlopen(url, timeout=120) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != DIGESTS[kind]:
        raise RuntimeError('Official artifact checksum mismatch')
    temporary = target.with_suffix('.part')
    temporary.write_bytes(data)
    temporary.replace(target)
    return target

if __name__ == '__main__':
    for kind in sys.argv[1:] or ['gui']:
        print(download(kind))
