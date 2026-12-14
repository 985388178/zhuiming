"""Exercise batch planning and the source -> candidate lifecycle in disposable storage."""

import io
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import art_batch as batch
import art_runtime as runtime


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def png(size=832, empty=False):
    image = Image.new("RGB", (size, size), "white")
    if not empty:
        ImageDraw.Draw(image).ellipse(
            (size // 4, size // 4, 3 * size // 4, 3 * size // 4), fill="#238361"
        )
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


class BatchTest(TestCase):
    def setUp(self):
        build = batch.BASE / "build/art-tests"
        build.mkdir(exist_ok=True, parents=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=build)))
        self.art = self.root / "art"
        self.local = self.art / "local"
        (self.art / "batches").mkdir(parents=True)
        for name in ("icon-api.json", "batches/sample.json", "batches/herbs.json"):
            shutil.copyfile(batch.ART / name, self.art / name)
        self.args = SimpleNamespace(action="make", batch="herbs", only=None)
        self.cfg = self.art / "batches/herbs.json"
        self.config = load(self.cfg)
        self.item = self.config["items"][0]
        self.model = self.root / "mock.safetensors"
        self.model.write_bytes(b"fixture")
        self.metadata = {"sha256": batch.sha(self.model), "checkpoint": str(self.model)}
        batch.write(self.root / "runtime.json", self.metadata)
        self.enterContext(mock.patch.object(runtime, "KIT", self.root))
        self.enterContext(
            mock.patch.multiple(batch, ART=self.art, LOCAL=self.local, STATE=self.local, KIT=self.root)
        )
        self.enterContext(mock.patch.dict(os.environ, COMFY_ROOT=str(self.root)))
        (self.root / "main.py").write_bytes(b"fixture")
        self.service = self.enterContext(mock.patch.object(batch, "service"))
        self.client = self.service.return_value.__enter__.return_value
        self.client.engine = "mock engine"
        self.client.execute.side_effect = lambda graph, submitted: (submitted("job-1"), png())[1]
        self.audit = self.enterContext(mock.patch.object(batch, "audit"))

    def plan(self):
        batch.write(self.cfg, self.config)
        return batch.plan(self.args)

    def test_no_private_config_needed_for_import(self):
        (self.root / "runtime.json").unlink()
        with self.assertRaisesRegex(FileNotFoundError, "runtime.example.json"):
            self.plan()
        self.service.assert_not_called()

    def test_template_and_injection(self):
        self.args.batch = "sample"
        size, jobs = self.plan()
        self.assertEqual((size, len(jobs)), (128, 3))
        for name, graph, _ in jobs:
            self.assertEqual(graph["1"]["inputs"]["ckpt_name"], self.model.name)
            self.assertNotIn("$", json.dumps(graph))
            self.assertEqual(graph["7"], {"class_type": "PreviewImage", "inputs": {"images": ["6", 0]}})
            self.assertEqual(graph["5"]["inputs"]["positive"], ["2", 0])
            self.assertEqual(graph["5"]["inputs"]["negative"], ["3", 0])
            self.assertEqual(graph["5"]["inputs"]["model"], ["1", 0])
        self.assertEqual(len({folder.name for _, _, folder in jobs}), 3)
        self.args.only = "tide"
        self.assertEqual(self.plan()[1], [jobs[0]])
        self.args.only = "missing"
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.plan()

    def test_invalid_names_and_duplicates(self):
        for name in ("../outside", "nul", "LPT1", "com1", "", "a" * 49, "x/y", "leaf.png", 42):
            with self.subTest(name=name), self.assertRaises(ValueError):
                batch.slug(name)
        self.config["items"].append(dict(self.item))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.plan()

    def test_reject_invalid_settings_before_sampling(self):
        for key, value in [
            ("size", 48),
            ("size", 128.0),
            ("items", []),
            ("items", [self.item] * 33),
            ("matte", "unknown"),
        ]:
            with (
                self.subTest(field=key),
                mock.patch.dict(self.config, {key: value}),
                self.assertRaises(ValueError),
            ):
                self.plan()
        for seed in (True, 1.1, -1, 2**53):
            self.item["seed"] = seed
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                self.plan()
        self.service.assert_not_called()

    def test_cache_key_depends_on_prompt_seed_model_not_matting(self):
        def key():
            return self.plan()[1][0][2]

        initial = key()
        self.config.update(size=64, matte="u2netp")
        self.assertEqual(key(), initial)
        for field, replacement in [("seed", 819), ("subject", "a flower")]:
            with mock.patch.dict(self.item, {field: replacement}):
                self.assertNotEqual(key(), initial)
        self.metadata["sha256"] = "0" * 64
        batch.write(self.root / "runtime.json", self.metadata)
        self.assertNotEqual(key(), initial)

    def test_legacy_cache_reused_when_present(self):
        import hashlib

        self.metadata["legacy_cache_id"] = "old"
        batch.write(self.root / "runtime.json", self.metadata)
        _, graph, default = self.plan()[1][0]
        spec = json.dumps(["old", self.metadata["sha256"], graph], sort_keys=True).encode()
        legacy = default.parent / hashlib.sha256(spec).hexdigest()[:24]
        batch.write(legacy / "record.json", {})
        self.assertNotEqual(default, legacy)
        self.assertEqual(self.plan()[1][0][2], legacy)

    def test_cache_hit_and_source_tamper(self):
        jobs = self.plan()[1]
        source = jobs[0][2]
        batch.generate(jobs)
        self.assertEqual(load(source / "record.json")["prompt_id"], "job-1")
        self.assertEqual(load(source / "workflow.json"), jobs[0][1])
        batch.generate(jobs)
        self.service.assert_called_once()
        (source / "raw.png").write_bytes(b"truncated")
        with self.assertRaisesRegex(RuntimeError, "Corrupt source"):
            batch.generate(jobs)
        self.service.assert_called_once()

    def test_checkpoint_mismatch_never_submits(self):
        self.model.write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "Checkpoint changed"):
            batch.generate(self.plan()[1])
        self.service.assert_not_called()

    def test_failed_generation_preserves_attempt_only(self):
        jobs = self.plan()[1]
        self.client.execute.side_effect = lambda g, submit: (submit("bad-size"), png(64))[1]
        with self.assertRaisesRegex(RuntimeError, "Bad source"):
            batch.generate(jobs)
        folder = jobs[0][2]
        self.assertEqual(load(folder / "attempt.json")["prompt_id"], "bad-size")
        self.assertFalse(batch.cached(folder))
        self.assertFalse((folder / "raw.png").exists())

    def test_partial_failure_and_preview_preserve_last_complete_batch(self):
        self.config["items"].append({"id": "bud", "subject": "flower", "seed": 111})
        size, jobs = self.plan()
        batch.generate(jobs)
        latest = self.local / "herbs/latest.json"
        batch.write(latest, {"run": "previous"})
        batch.finish("herbs", size, jobs[:1])
        self.assertEqual(load(latest)["run"], "previous")
        self.assertEqual(load(latest.with_name("preview.json"))["count"], 1)
        bad = jobs[1][2]
        batch.write(bad / "raw.png", png(empty=True))
        batch.write(bad / "record.json", {"sha256": batch.sha(bad / "raw.png")})
        with self.assertRaisesRegex(RuntimeError, "Partial output"):
            batch.finish("herbs", size, jobs)
        self.assertEqual(load(latest)["run"], "previous")
        reports = [load(p) for p in latest.parent.glob("*/rejected.json")]
        self.assertTrue(any("bud" in report for report in reports))

    def test_failed_import_blocks_publish(self):
        size, jobs = self.plan()
        batch.generate(jobs)
        self.audit.side_effect = RuntimeError("import failed")
        with self.assertRaisesRegex(RuntimeError, "import failed"):
            batch.finish("herbs", size, jobs)
        self.assertFalse((self.local / "herbs/latest.json").exists())

    def test_candidate_provenance_and_tamper_detection(self):
        size, jobs = self.plan()
        batch.generate(jobs)
        batch.finish("herbs", size, jobs)
        group = self.local / "herbs"
        run = group / load(group / "latest.json")["run"]
        item = load(run / "manifest.json")["assets"][0]
        self.assertEqual(item["source"]["license"], "UNVERIFIED")
        self.assertEqual(item["status"], "review_required")
        self.assertTrue(item["verification"]["technical_checks_passed"])
        self.assertIsNone(item["technical"]["matte"]["crop"])  # stale crop key
        self.assertTrue((run / item["source"]["workflow"]).is_file())
        self.args.action = "audit"
        with mock.patch.object(batch, "check"), mock.patch.object(batch, "qpath"):
            batch.run(self.args)
            (run / item["path"]).write_bytes(b"broken")
            with self.assertRaisesRegex(ValueError, "Hash mismatch"):
                batch.run(self.args)
