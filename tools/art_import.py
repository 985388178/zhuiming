"""Import a directory of square PNG icons in a fresh, isolated Godot project."""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT.parent / "pc-kit"
EDITOR = KIT / "godot/Godot_v4.7.2-stable_win64_console.exe"
CA = KIT / "git/ucrt64/etc/ssl/certs/ca-bundle.crt"
PROJECT = ROOT / "build/art-import"


def run(stage, *args, expected=""):
    log = PROJECT / f"{stage}.log"
    console = PROJECT / f"{stage}.console.txt"
    with console.open("wb") as output:
        result = subprocess.run(
            [EDITOR, "--headless", "--path", PROJECT, "--log-file", log, *args],
            cwd=PROJECT,
            stdout=output,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
    text = console.read_text(encoding="utf-8", errors="replace")
    if log.exists():
        text += "\n" + log.read_text(encoding="utf-8", errors="replace")
    if (
        result.returncode
        or expected not in text
        or re.search(r"(?m)^\s*(?:SCRIPT ERROR|ERROR|SHADER ERROR):", text)
    ):
        raise RuntimeError(f"{stage} exit={result.returncode}\n{text[-2000:]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("size", type=int)
    args = parser.parse_args()
    source = args.folder.resolve(strict=True)
    if not source.is_dir() or args.size < 1:
        raise ValueError("Expected a PNG folder and a positive size")
    hosted = (
        os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
    )

    def allowed(path):
        resolved = path.resolve()
        if hosted:
            return resolved.is_relative_to(ROOT) or resolved.is_relative_to(KIT)
        return resolved.drive.upper() == "Q:"

    if not all(allowed(p) for p in (source, PROJECT, EDITOR, CA, KIT / "tmp")):
        raise ValueError("Expected Q: paths or the hosted CI workspace")
    if source.is_relative_to(PROJECT.resolve()):
        raise ValueError("Source must be outside build/art-import")
    files = sorted(p for p in source.glob("*.png") if p.is_file())
    if not files:
        raise ValueError(f"No PNG icons in {source}")
    if any(not allowed(p) or p.resolve().is_relative_to(PROJECT.resolve()) for p in files):
        raise ValueError("Icons must be in allowed storage outside build/art-import")

    os.environ.update(
        TMP=str(KIT / "tmp"),
        TEMP=str(KIT / "tmp"),
        HOME=str(KIT / "home"),
        USERPROFILE=str(KIT / "home"),
        APPDATA=str(KIT / "home/AppData/Roaming"),
        LOCALAPPDATA=str(KIT / "home/AppData/Local"),
    )
    (KIT / "tmp").mkdir(exist_ok=True)
    # Never let a previous import or its cached .ctex satisfy the next run.
    marker = PROJECT / ".art-import-generated"
    if PROJECT.resolve() != PROJECT:
        raise RuntimeError(f"Redirected build directory: {PROJECT}")
    if PROJECT.exists() and any(PROJECT.iterdir()):
        if not marker.is_file():
            raise RuntimeError(f"Refusing to replace unmanaged directory {PROJECT}")
        shutil.rmtree(PROJECT)
    (PROJECT / "icons").mkdir(parents=True)
    marker.touch()
    for name in ("project.godot", "check.gd"):
        shutil.copyfile(ROOT / "tools/art_probe" / name, PROJECT / name)
    shutil.copyfile(CA, PROJECT / "probe_ca.crt")
    with (PROJECT / "icons.txt").open("w", encoding="utf-8") as mapping:
        for index, path in enumerate(files):
            shutil.copyfile(path, PROJECT / "icons" / f"{index}.png")
            print(f"icons/{index}.png <- {path.name}", file=mapping)
    run("import", "--import", expected="4.7.2.stable")
    success = f"ART_IMPORT_OK count={len(files)} size={args.size}"
    run(
        "validate",
        "--script",
        "res://check.gd",
        "--",
        str(args.size),
        str(len(files)),
        expected=success,
    )
    print(success)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"ART_IMPORT_FAIL: {error}", file=sys.stderr)
        sys.exit(1)
