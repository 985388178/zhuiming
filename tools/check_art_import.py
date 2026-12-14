"""Exercise a real Godot import and one deliberately wrong-size negative control."""

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from art_matte import process

TOOLS = Path(__file__).resolve().parent


def main():
    output = TOOLS.parent / "build/art-tests"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        folder = Path(tmp)
        icons = folder / "icons"
        icons.mkdir()
        for name, shape in [("one", "ellipse"), ("two", "rectangle")]:
            im = Image.new("RGB", (144, 128), "white")
            getattr(ImageDraw.Draw(im), shape)((24, 16, 108, 112), fill="#288570")
            im.save(folder / "source.png")
            process(folder / "source.png", icons / f"{name}.png", size=64)
        cmd = [sys.executable, "-I", "-B", TOOLS / "art_import.py", icons]
        failure = subprocess.run([*cmd, "32"], capture_output=True, timeout=240)
        if failure.returncode != 1 or b"Expected 32x32, got 64x64" not in failure.stderr:
            raise RuntimeError(
                f"Unexpected negative control: {failure.returncode}, {failure.stderr[-1400:]!r}"
            )
        print("Negative control: wrong size rejected by Godot", flush=True)
        subprocess.run([*cmd, "64"], check=True, timeout=240)


if __name__ == "__main__":
    main()
