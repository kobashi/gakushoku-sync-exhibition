"""Build an offline update kit from the original Git snapshots. Run at repo root."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

RELEASES = [
    ('v3.8.0', '3caa26c'), ('diagnostics', '3f3104b'), ('tracking', '69c28cc'),
    ('angle-reef', 'b5db398'), ('roi', '150297b'), ('zoom', '03ff18d'),
    ('triangulation', 'a43e76f'),
]


def source(ref, filename='sync-server.py'):
    return subprocess.check_output(['git', 'show', ref+':lan-kit/'+filename])


def update(original):
    # Backport only the external watchdog changes. Align the insertion point
    # with older releases that predate the local model preview.
    base = source('a43e76f')
    patched = source('07ef6a0')
    if b'preview = PREVIEW' not in original:
        preview = next(line for line in base.splitlines(True) if b'preview = PREVIEW' in line)
        base, patched = base.replace(preview, b''), patched.replace(preview, b'')
    with tempfile.TemporaryDirectory() as d:
        files = []
        for i, data in enumerate((original, base, patched)):
            path = Path(d)/str(i)
            path.write_bytes(data)
            files.append(str(path))
        return subprocess.check_output(['git', 'merge-file', '-p']+files)


def build(path):
    rows = []
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as kit:
        for filename in ['番犬の設定.command', 'chrome-kiosk-v3-server.zsh', 'chrome-kiosk-v3.zsh']:
            kit.write(filename)
        for file in sorted(Path('watchdog').iterdir()):
            if file.is_file() and file.suffix in ('.py','.sh','.md','.applescript'):
                kit.write(file)
        for label, ref in RELEASES:
            original = source(ref)
            server = source('3229e63') if label == 'v3.8.0' else update(original)
            if label == 'triangulation':
                assert server == source('07ef6a0')
            compile(server, label, 'exec')
            folder = 'server-'+label
            kit.writestr(folder+'/sync-server.py', server)
            kit.writestr(folder+'/control.html', source('3229e63', 'control.html'))
            rows.append('%s %s %s\n' % (sha256(original).hexdigest(), sha256(server).hexdigest(), folder))
        manifest = ''.join(rows)
        if manifest != Path('watchdog/versions.txt').read_text():
            raise ValueError("Review manifest before publishing:\n"+manifest)
        kit.writestr('watchdog/versions.txt', manifest)
        kit.writestr('START-HERE.txt', '台1で bash watchdog/which-server.sh を実行。表示されたフォルダの2ファイルだけを使用します。詳細は watchdog/README.md を参照してください。\n')


if __name__ == '__main__':
    build(sys.argv[1])
