"""Build existing-installation updates. Run from repo root with an output directory."""
import hashlib
from pathlib import Path
import subprocess
import sys
import zipfile

VERSION = "3.9.0-rc.23"
WATCH = ['番犬の設定.command', 'chrome-kiosk-v3-server.zsh', 'chrome-kiosk-v3.zsh']
WATCH += ['watchdog/'+f for f in ('README.md', 'guard.py', 'install.sh', 'setup_guard.py',
                                   'menu.applescript', 'menu.py', 'reload.applescript')]
SERVER = ['sync-server.py', 'index.html', 'control.html', 'aquarium.html',
          'aquarium-control.html', 'remote.css', 'remote.js', 'selector.html',
          'README.md', 'AQUARIUM.md', 'aquarium-debug.html', 'aquarium-debug.pdf']


def build(output):
    output.mkdir(exist_ok=True, parents=True)
    head = subprocess.check_output(['git','ls-files','lan-kit/head']).decode().splitlines()
    files = {f: Path(f) for f in WATCH}
    files['はじめに.txt'] = Path('docs/release-3.9.md')
    for prefix in ('watchdog','exhibition-update'):
        if prefix == 'exhibition-update':
            files['tools/panel-check.sh'] = Path('tools/panel-check.sh')
            for path in ['lan-kit/'+n for n in SERVER] + head:
                files[path.replace('lan-kit/','server-update/')] = Path(path)
        path = output/(prefix+'-'+VERSION+'.zip')
        with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as kit:
            for name, src in files.items():
                if name.endswith(('.json','.log','.tmp','.pyc')) or not src.is_file():
                    raise ValueError(name)
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = (0o100755 if name.endswith('.command') else 0o100644) << 16
                kit.writestr(info,src.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(path) as kit:
            assert not kit.testzip()
            assert kit.getinfo(WATCH[0]).external_attr >> 16 & 0o111
            if prefix == 'exhibition-update':
                assert VERSION.encode() in kit.read('server-update/selector.html')
                for item in ('head/yunet.onnx','head/ort/ort-wasm-simd.wasm','head/zoom.js','head/room.js','head/marker.js','head/marker-180mm.pdf'):
                    assert kit.getinfo('server-update/'+item).file_size
        print(hashlib.sha256(path.read_bytes()).hexdigest(),path.name)


if __name__ == '__main__':
    build(Path(sys.argv[1]))
