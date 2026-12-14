"""Run the same Windows smoke checks locally and in hosted CI."""
from pathlib import Path
import os
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT.parent / 'pc-kit'
PROJECT = ROOT / 'tools' / 'probe'
BUILD = ROOT / 'build'
LOG = BUILD / 'checks'
WIN = BUILD / 'windows'
EDITOR = KIT / 'godot' / 'Godot_v4.7.2-stable_win64_console.exe'


def run(name, args, expected='', code=0, exe=EDITOR, project=True):
    log = LOG / (name + '.log')
    log.unlink(missing_ok=True)
    cmd = [exe, '--headless', '--log-file', log]
    if project:
        cmd.extend(['--path', PROJECT])
    cmd.extend(args)
    console = LOG / (name + '.console.txt')
    with console.open('wb') as out:
        result = subprocess.run(cmd, cwd=WIN, timeout=120, stdout=out, stderr=subprocess.STDOUT)
    text = console.read_text(encoding='utf-8', errors='replace')
    if log.exists():
        text += '\n' + log.read_text(encoding='utf-8', errors='replace')
    if result.returncode != code or expected not in text or re.search(r'(?m)^\s*(?:SCRIPT ERROR|ERROR|SHADER ERROR):', text):
        print(text[-3500:])
        raise RuntimeError(f'{name}: exit {result.returncode}, expected {code} and {expected!r}')
    print(f'PASS {name} (exit {code}) {expected}', flush=True)


def main():
    if KIT.drive.upper() != 'Q:' and not (os.getenv('GITHUB_ACTIONS') == 'true' and os.getenv('RUNNER_ENVIRONMENT') == 'github-hosted'):
        sys.exit('Run from Q:')
    for path in [LOG, WIN, KIT / 'tmp']:
        path.mkdir(parents=True, exist_ok=True)
    os.environ.update(TEMP=str(KIT / 'tmp'), TMP=str(KIT / 'tmp'))
    run('version', ['--version'], '4.7.2.stable')
    run('import', ['--import'])
    test = ['--script', 'res://test_runner.gd']
    run('negative-control', test + ['--', '--negative'], 'PROBE_TEST_FAIL', 1)
    run('test', test, 'PROBE_TEST_PASS')
    run('scene', ['--fixed-fps', '60', '--quit-after', '300'], 'PROBE_READY editor')
    pack = LOG / 'probe.pck'
    binary = WIN / 'probe.exe'
    for file in [pack, binary, binary.with_suffix('.pck')]:
        file.unlink(missing_ok=True)
    run('export-pack', ['--export-pack', 'Windows Desktop', pack])
    if not pack.stat().st_size:
        raise RuntimeError('Empty data pack')
    run('pack', ['--main-pack', pack, '--quit-after', '300'], 'PROBE_READY editor', project=False)
    run('export-windows', ['--export-release', 'Windows Desktop', binary])
    if not binary.stat().st_size or not binary.with_suffix('.pck').stat().st_size:
        raise RuntimeError('Incomplete Windows export')
    run('release', [], 'PROBE_READY release', exe=binary, project=False)


if __name__ == '__main__':
    main()
