"""Q: game art command entry point. Run from art.cmd."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from art_runtime import check, job_lock, service


def doctor(cpu=True):
    from io import BytesIO

    from PIL import Image

    check(deep=True)
    graph = {
        "1": {
            "class_type": "EmptyImage",
            "inputs": {"width": 64, "height": 32, "batch_size": 1, "color": 0x336699},
        },
        "7": {"class_type": "PreviewImage", "inputs": {"images": ["1", 0]}},
    }
    with service(cpu=cpu) as client:
        data = client.execute(graph, lambda k: print("Smoke", k))
        with Image.open(BytesIO(data)) as image:
            if image.size != (64, 32) or image.convert("RGB").getextrema() != (
                (51, 51),
                (102, 102),
                (153, 153),
            ):
                raise ValueError("Bad preview")
    print("ART_DOCTOR_OK")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["doctor", "verify", "make", "finish", "audit"])
    p.add_argument("batch", nargs="?", default="sample")
    p.add_argument("--only")
    a = p.parse_args()
    with job_lock():
        if a.action == "doctor":
            doctor()
            return
        if a.action == "verify":
            doctor(cpu=False)
            a.action = "audit"
        from art_batch import run

        run(a)


if __name__ == "__main__":
    main()
