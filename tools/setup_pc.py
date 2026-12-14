"""Install pinned portable Windows tools. No registry, PATH or user-profile edits."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import uuid
import urllib.request
import zipfile

VERSION = '4.7.2'
TAG = VERSION + '-stable'
BASE = f'https://github.com/godotengine/godot-builds/releases/download/{TAG}/Godot_v{TAG}'
EDITOR = (BASE + '_win64.exe.zip', '731980f9608d61333e5baf54a2ef17210acc7a538446c0cb9969f002aca1e953')
TEMPLATES = (BASE + '_export_templates.tpz', 'f298490b8d44d934be425a5a65a51bf15f422428b229a06a6e11d9ffea248011')
GIT = ('https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip',
       'e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28')


def install(root, package, target, files=None):
    dest = root / target
    url, expected = package
    marker = dest / '.archive-sha256'
    if marker.exists() and marker.read_text().strip() == expected:
        print(f'Already installed: {dest}', flush=True)
        return
    if dest.exists():
        raise FileExistsError(f'Refusing to replace existing tools: {dest}')
    print('Downloading', url.split('/')[-1], flush=True)
    work = root / 'tmp' / uuid.uuid4().hex
    work.mkdir()
    try:
        archive = Path(work) / 'package.zip'
        stage = Path(work) / 'stage'
        stage.mkdir()
        sha = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=90) as response, archive.open('wb') as out:
            while block := response.read(1024 * 1024):
                sha.update(block)
                out.write(block)
        if sha.hexdigest() != expected:
            raise ValueError(f'Checksum mismatch for {target}; not extracted')
        with zipfile.ZipFile(archive) as z:
            if files:
                for name in files:
                    with z.open('templates/' + name) as src, (stage / name).open('wb') as out:
                        shutil.copyfileobj(src, out)
            else:
                z.extractall(stage)
        if target == 'godot':
            (stage / '_sc_').touch()  # Self-contained editor data, including templates.
        (stage / marker.name).write_text(expected + '\n')
        dest.parent.mkdir(parents=True, exist_ok=True)
        stage.rename(dest)
        print('SHA256 OK:', dest, flush=True)
    finally:
        shutil.rmtree(work)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--git', action='store_true', help='Also install MinGit')
    p.add_argument('--editor-only', action='store_true', help='Skip export templates for import tests')
    opts = p.parse_args()
    root = Path(__file__).resolve().parents[2] / 'pc-kit'
    hosted = os.getenv('GITHUB_ACTIONS') == 'true' and os.getenv('RUNNER_ENVIRONMENT') == 'github-hosted'
    if root.drive.upper() != 'Q:' and not hosted:
        raise SystemExit('Q: workspace required')
    (root / 'tmp').mkdir(parents=True, exist_ok=True)
    if opts.git:
        install(root, GIT, 'git')
    install(root, EDITOR, 'godot')
    if not opts.editor_only:
        install(root, TEMPLATES, f'godot/editor_data/export_templates/{VERSION}.stable',
                ['version.txt', 'windows_debug_x86_64.exe', 'windows_release_x86_64.exe'])
    (root / 'godot/editor_data').mkdir(exist_ok=True)

    ca = root / 'git/ucrt64/etc/ssl/certs/ca-bundle.crt'
    if ca.is_file():
        import ssl
        ssl.create_default_context(cafile=str(ca))
        settings = root / 'godot/editor_data/editor_settings-4.7.tres'
        key = 'network/tls/editor_tls_certificates = '
        value = key + '"' + ca.as_posix() + '"'
        if not settings.exists():
            settings.write_text('[gd_resource type="EditorSettings" format=3]\n\n[resource]\n' + value + '\n', encoding='utf-8')
        else:
            data = settings.read_text(encoding='utf-8')
            if key + '""' in data:
                settings.write_text(data.replace(key + '""', value), encoding='utf-8')
        shutil.copyfile(ca, Path(__file__).parent / 'probe' / 'probe_ca.crt')
    else:
        raise FileNotFoundError('Run setup with --git for portable CA bundle')


if __name__ == '__main__':
    main()
