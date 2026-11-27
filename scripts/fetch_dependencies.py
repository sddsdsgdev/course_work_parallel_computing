"""Fetch pinned, checksum-verified header libraries; no global installation."""
import hashlib
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DEPS = ROOT / '.deps'
FILES = [
    ('crow.zip', 'https://codeload.github.com/CrowCpp/Crow/zip/refs/tags/v1.3.4',
     '5632649df6adc0a4a3fa58f7a70b7374f7f076996a1ab7656139f549dd93bf52'),
    ('asio.zip', 'https://codeload.github.com/chriskohlhoff/asio/zip/refs/tags/asio-1-30-2',
     '948373ed2e838ee1181937380c754e8fe6da8b18022eae922bcdc0cd38d6dbde'),
    ('json.hpp', 'https://raw.githubusercontent.com/nlohmann/json/v3.11.3/single_include/nlohmann/json.hpp',
     '9bea4c8066ef4a1c206b2be5a36302f8926f7fdc6087af5d20b417d0cf103ea6'),
]

def main():
    DEPS.mkdir(exist_ok=True)
    for name, url, checksum in FILES:
        target = DEPS / name
        if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != checksum:
            print(f'Downloading {name} ...')
            with urllib.request.urlopen(url, timeout=120) as response:
                content = response.read()
            if hashlib.sha256(content).hexdigest() != checksum:
                raise RuntimeError(f'Checksum mismatch: {name}')
            target.write_bytes(content)
        if target.suffix == '.zip':
            with zipfile.ZipFile(target) as archive:
                for member in archive.infolist():
                    resolved = (DEPS / member.filename).resolve()
                    if not resolved.is_relative_to(DEPS.resolve()):
                        raise RuntimeError('Unsafe archive path')
                archive.extractall(DEPS)
    (DEPS / 'nlohmann').mkdir(exist_ok=True)
    (DEPS / 'nlohmann' / 'json.hpp').write_bytes((DEPS / 'json.hpp').read_bytes())
    print('Dependencies ready: Crow 1.3.4, Asio 1.30.2, nlohmann/json 3.11.3')

if __name__ == '__main__':
    main()
