"""Batch icon generation, content-keyed source cache and offline delivery checks."""

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from art_matte import process, segment
from art_runtime import BASE, KIT, STATE, check, qpath, runtime_config, service, sha
from PIL import Image, ImageDraw

ART = BASE / "art"
LOCAL = ART / "local"
QA = Path("Q:/DSH-Data/.dsh/skills/create-game-assets/scripts")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    if isinstance(data, bytes):
        tmp.write_bytes(data)
    else:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def slug(s):
    if (
        not isinstance(s, str)
        or not re.fullmatch("[a-z][a-z0-9_-]{0,47}", s)
        or re.fullmatch("con|nul|aux|prn|com[0-9]|lpt[0-9]", s)
    ):
        raise ValueError("Invalid batch/item id")
    return s


def plan(args):
    b = slug(args.batch)
    cfg = json.loads((ART / "batches" / f"{b}.json").read_text(encoding="utf-8-sig"))
    size = cfg["size"]
    if (
        type(size) is not int
        or size not in (32, 64, 128, 256, 512)
        or not isinstance(cfg["items"], list)
        or not 1 <= len(cfg["items"]) <= 32
    ):
        raise ValueError("Use 1-32 items with size 32/64/128/256/512")
    if cfg.get("matte", "paper") not in ("paper", "u2netp"):
        raise ValueError("Invalid matte mode")
    META, MODEL = runtime_config()
    out = []
    seen = set()
    for item in cfg["items"]:
        name = slug(item["id"])
        if name in seen:
            raise ValueError("Duplicate id: " + name)
        seen.add(name)
        if args.only and name != args.only:
            continue
        graph = json.loads((ART / "icon-api.json").read_text(encoding="utf-8"))
        if type(item["seed"]) is not int or not 0 <= item["seed"] < 2**53:
            raise ValueError("Invalid seed")
        graph["1"]["inputs"]["ckpt_name"] = MODEL.name
        graph["2"]["inputs"]["text"] = cfg["style"] + ", " + item["subject"]
        graph["3"]["inputs"]["text"] = cfg["negative"]
        graph["5"]["inputs"]["seed"] = item["seed"]

        def cache_id(runtime):
            spec = json.dumps([runtime, META["sha256"], graph], sort_keys=True).encode()
            return hashlib.sha256(spec).hexdigest()[:24]

        key = cache_id("shared-8188-v1")
        if META.get("legacy_cache_id"):
            old = cache_id(META["legacy_cache_id"])
            if (LOCAL / "sources" / old / "record.json").is_file():
                key = old
        out.append((name, graph, LOCAL / "sources" / key))
    if not out:
        raise ValueError("No matching item")
    return size, out


def cached(folder):
    src = folder / "raw.png"
    rec = folder / "record.json"
    if not rec.exists():
        return False
    meta = json.loads(rec.read_text(encoding="utf-8"))
    if not src.exists() or meta["sha256"] != sha(src):
        raise RuntimeError(f"Corrupt source: {folder}; preserve copy and restore from backup")
    return True


def generate(jobs):
    missing = [row for row in jobs if not cached(row[2])]
    if not missing:
        print("CACHE_HIT: no sampling needed")
        return
    META, MODEL = runtime_config()
    if sha(MODEL) != META["sha256"]:
        raise RuntimeError("Checkpoint changed")
    with service() as client:
        for name, graph, folder in missing:
            print("SAMPLING", name, folder.name)
            write(folder / "workflow.json", graph)
            if cached(folder):
                continue
            rec = {
                "id": name,
                "model": MODEL.name,
                "model_sha256": META["sha256"],
                "engine": client.engine,
                "main_sha256": sha(Path(os.environ["COMFY_ROOT"]) / "main.py"),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "seed": graph["5"]["inputs"]["seed"],
            }

            def submitted(key):
                rec["prompt_id"] = key
                write(folder / "attempt.json", rec)

            raw = client.execute(graph, submitted)
            with Image.open(io.BytesIO(raw)) as img:
                if img.format != "PNG" or img.size != (
                    graph["4"]["inputs"]["width"],
                    graph["4"]["inputs"]["height"],
                ):
                    raise RuntimeError("Bad source image")
                img.verify()
            write(folder / "raw.png", raw)
            rec["sha256"] = sha(folder / "raw.png")
            write(folder / "record.json", rec)
            print("SAVED", folder / "raw.png")


def review_board(files, path):
    cols = min(4, len(files))
    rows = (len(files) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 208, rows * 370), "#172335")
    draw = ImageDraw.Draw(sheet)
    for i, file in enumerate(files):
        x = (i % cols) * 208
        y = (i // cols) * 370
        with Image.open(file) as image:
            icon = image.convert("RGBA")
        if icon.width > 128:
            icon = icon.resize((128, 128), Image.Resampling.LANCZOS)
        for dy, bg in [(0, "#172335"), (152, "#eee8db")]:
            draw.rectangle((x, y + dy, x + 207, y + dy + 151), fill=bg)
            sheet.paste(icon, (x + 104 - icon.width // 2, y + dy + 76 - icon.height // 2), icon)
        thumb = icon.resize((56, 56), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (x + 14, y + 309), thumb)
        draw.text((x + 76, y + 330), file.stem.upper()[:16], fill="#f2d499", font_size=13)
    sheet.save(path)


def audit(folder, size):
    files = sorted((folder / "icons").glob("*.png"))
    if not files:
        raise ValueError("No icons to inspect")
    py = [sys.executable, "-I", "-B"]
    with (folder / "raster-qa.json").open("wb") as out:
        subprocess.run(
            py
            + [
                QA / "asset_report.py",
                *files,
                "--expect-size",
                f"{size}x{size}",
                "--require-alpha",
                "--json",
            ],
            check=True,
            stdout=out,
            timeout=90,
        )
    subprocess.run(
        py
        + [
            QA / "build_preview_sheet.py",
            *files,
            "--out",
            folder / "sheet.png",
            "--columns",
            str(min(4, len(files))),
            "--cell-size",
            str(size),
        ],
        check=True,
        timeout=90,
    )
    review_board(files, folder / "review.png")
    subprocess.run(
        py + [BASE / "tools/art_import.py", folder / "icons", str(size)], check=True, timeout=300
    )
    (folder / "godot.log").write_bytes((BASE / "build/art-import/validate.log").read_bytes())


def finish(batch, size, jobs):
    META, _ = runtime_config()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    run = LOCAL / batch / stamp
    (run / "icons").mkdir(parents=True)
    records = []
    errors = {}
    settings = json.loads((ART / "batches" / f"{batch}.json").read_text(encoding="utf-8-sig"))
    mode = settings.get("matte", "paper")
    if mode not in ["paper", "u2netp"]:
        raise ValueError("Invalid matte mode")
    if mode == "u2netp":
        (run / "mattes").mkdir()
        if sha(KIT / "u2netp.onnx") != META["files"]["u2netp.onnx"]:
            raise RuntimeError("Matte model mismatch")
    for name, graph, folder in jobs:
        if not cached(folder):
            raise ValueError(f"No raw source for {name}; use make")
        rec = json.loads((folder / "record.json").read_text(encoding="utf-8"))
        dst = run / "icons" / f"{name}.png"
        try:
            source = folder / "raw.png"
            item = next(i for i in settings["items"] if i["id"] == name)
            trim = item.get("floor_y") if item.get("floor_for") == folder.name else None
            if trim is not None:
                if mode != "u2netp":
                    raise ValueError("floor_y requires u2netp")
                with Image.open(source) as raw:
                    cropped = raw.convert("RGB")
                if type(trim) is not int or not cropped.height * 0.5 < trim < cropped.height:
                    raise ValueError("Invalid floor_y")
                cropped.paste("white", (0, trim, cropped.width, cropped.height))
                source = run / "mattes" / (name + "-paper.png")
                cropped.save(source)
            crop = item.get("crop") if item.get("crop_for") == folder.name else None
            if crop is not None:
                if (
                    trim is not None
                    or not isinstance(crop, list)
                    or len(crop) != 4
                    or not all(type(v) is int for v in crop)
                ):
                    raise ValueError("Invalid crop or conflicting floor_y")
                left, top, right, bottom = crop
                with Image.open(source) as raw:
                    if not (0 <= left < right <= raw.width and 0 <= top < bottom <= raw.height):
                        raise ValueError("Crop outside source")
                    (run / "crops").mkdir(exist_ok=True)
                    source = run / "crops" / dst.name
                    raw.crop(crop).save(source)
            if mode == "u2netp":
                mask = run / "mattes" / dst.name
                segment(source, mask, KIT / "u2netp.onnx")
                source = mask
            qc = process(source, dst, size)
            qc["crop"] = crop
            qc["floor_y"] = trim
            qc["mode"] = mode
        except ValueError as exc:
            errors[name] = {"reason": str(exc), "source": folder.name}
            print("QC_REJECTED", name, exc)
            continue
        records.append(
            {
                "id": name,
                "role": "inventory-icon",
                "path": "icons/" + dst.name,
                "sha256": sha(dst),
                "status": "review_required",
                "technical": {
                    "dimensions": f"{size}x{size}",
                    "alpha": True,
                    "anchor": "center",
                    "frames": 1,
                    "filtering": "linear",
                    "collision": "none",
                    "matte": qc,
                },
                "source": {
                    **rec,
                    "kind": "ai-generated",
                    "license": "UNVERIFIED",
                    "commercial_use": "pending",
                    "workflow": f"../../sources/{folder.name}/workflow.json",
                    "edits": mode + ", crop, center, Lanczos RGBA",
                    "matte_sha256": META["files"]["u2netp.onnx"] if mode == "u2netp" else None,
                },
                "verification": {
                    "technical_checks_passed": False,
                    "approved_by": None,
                    "native_scale_reviewed": False,
                    "godot_import": False,
                },
            }
        )
    write(run / "rejected.json", errors)
    if not records:
        raise RuntimeError("No acceptable icons; inspect " + str(run / "rejected.json"))
    audit(run, size)
    for record in records:
        record["verification"].update(technical_checks_passed=True, godot_import=True)
    write(
        run / "manifest.json",
        {"schema_version": 1, "batch": batch, "size": size, "assets": records, "complete": not errors},
    )
    with (run / "LICENSE.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "filename", "source", "model_sha256", "seed", "license", "approval"])
        for a in records:
            w.writerow(
                [
                    a["id"],
                    a["path"],
                    "ComfyUI / AI",
                    META["sha256"],
                    a["source"]["seed"],
                    "UNVERIFIED",
                    "review_required",
                ]
            )
    if errors:
        raise RuntimeError("Partial output only; see " + str(run / "rejected.json"))
    ref = (
        "latest.json"
        if len(jobs)
        == len(json.loads((ART / "batches" / f"{batch}.json").read_text(encoding="utf-8-sig"))["items"])
        else "preview.json"
    )
    write(run.parent / ref, {"run": stamp, "count": len(records)})
    print("BATCH_OK", len(records), run)


def run(args):
    check()
    qpath(LOCAL)
    STATE.mkdir(parents=True, exist_ok=True)
    size, jobs = plan(args)
    if args.action == "audit":
        group = LOCAL / args.batch
        folder = group / json.loads((group / "latest.json").read_text())["run"]
        if folder.resolve().parent != group.resolve():
            raise ValueError("Invalid batch directory")
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if not manifest["complete"] or manifest["size"] != size:
            raise ValueError("Missing or stale full batch")
        names = {a["id"] + ".png" for a in manifest["assets"]}
        if {x.name for x in (folder / "icons").glob("*.png")} != names or names != {
            name + ".png" for name, _, _ in jobs
        }:
            raise ValueError("Asset inventory mismatch")
        for a in manifest["assets"]:
            if a["path"] != "icons/" + a["id"] + ".png" or sha(folder / a["path"]) != a["sha256"]:
                raise ValueError("Hash mismatch: " + a["id"])
            _, graph, source = next(row for row in jobs if row[0] == a["id"])
            if (
                not cached(source)
                or sha(source / "raw.png") != a["source"]["sha256"]
                or json.loads((source / "workflow.json").read_text(encoding="utf-8")) != graph
            ):
                raise ValueError("Missing or stale source: " + a["id"])
        audit(folder, manifest["size"])
        print("AUDIT_OK", folder)
        return
    if args.action == "make":
        generate(jobs)
    finish(args.batch, size, jobs)
