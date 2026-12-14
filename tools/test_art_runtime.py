"""Offline tests: no real server, port binding, process launch or private config."""

import os
import sys
from pathlib import Path
from unittest import TestCase, mock
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import art_runtime as rt


class SharedServiceTest(TestCase):
    def setUp(self):
        self.client = rt.Client()
        self.api = self.enterContext(mock.patch.object(self.client, "api"))
        self.launch = self.enterContext(mock.patch.object(rt, "launch_existing"))
        root = Path(__file__).resolve().parent
        env = {"COMFY_SERVER": rt.ENDPOINT, "COMFY_ROOT": str(root), "COMFY_MODELS_Q": str(root)}
        argv = [str(root / "main.py")]
        for flag, var in [
            ("--input-directory", "COMFY_INPUT"),
            ("--output-directory", "COMFY_OUT_Q"),
            ("--temp-directory", "COMFY_TEMP_Q"),
            ("--user-directory", "COMFY_USER_Q"),
            ("--extra-model-paths-config", "COMFY_EXTRA_Q"),
        ]:
            argv.extend([flag, str(root)])
            env[var] = str(root)
        self.enterContext(mock.patch.dict(os.environ, env))
        self.enterContext(
            mock.patch.object(
                rt, "runtime_config", return_value=({}, root / "checkpoints/test.safetensors")
            )
        )
        self.drive_check = self.enterContext(mock.patch.object(rt, "qpath"))
        self.stats = {
            "system": {"argv": argv, "comfyui_version": "test"},
            "devices": [{"type": "cuda"}],
        }
        self.info = {
            "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["test.safetensors"]]}}}
        }

    def test_reuse_without_launch(self):
        self.api.side_effect = [self.stats, self.info]
        self.assertIs(self.client.connect(), self.client)
        self.launch.assert_not_called()
        self.assertEqual(self.drive_check.call_count, 5)

    def test_only_connection_refused_starts_once(self):
        self.api.side_effect = [URLError(ConnectionRefusedError()), self.stats, self.info]
        self.client.connect()
        self.launch.assert_called_once_with()

    def test_timeout_does_not_restart(self):
        self.api.side_effect = URLError(TimeoutError())
        with self.assertRaises(URLError):
            self.client.connect()
        self.launch.assert_not_called()

    def test_wrong_service_or_repeated_flag_rejected(self):
        argv = self.stats["system"]["argv"]
        self.api.return_value = self.stats
        for bad in [["other.py", *argv[1:]], argv + ["--user-directory", "other"], argv[:-2]]:
            with self.subTest(argv=bad), mock.patch.dict(self.stats["system"], argv=bad):
                with self.assertRaises(RuntimeError):
                    self.client.connect()
        self.launch.assert_not_called()
        self.assertTrue(all(c == mock.call("/system_stats") for c in self.api.call_args_list))

    def test_missing_checkpoint_rejected(self):
        self.info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"] = [[]]
        self.api.side_effect = [self.stats, self.info]
        with self.assertRaisesRegex(RuntimeError, "checkpoint"):
            self.client.connect()

    def test_cpu_only_permitted_for_doctor(self):
        self.stats["devices"][0]["type"] = "cpu"
        self.api.side_effect = [self.stats, self.info] * 2
        with self.assertRaisesRegex(RuntimeError, "CUDA"):
            self.client.connect()
        self.assertIs(self.client.connect(require_cuda=False), self.client)

    def test_busy_queue_never_submits(self):
        for k in ("queue_running", "queue_pending"):
            self.api.reset_mock()
            self.api.return_value = {"queue_running": [], "queue_pending": [], k: ["job"]}
            with self.assertRaisesRegex(RuntimeError, "busy"):
                self.client.execute({}, self.fail)
            self.api.assert_called_once_with("/queue")

    def test_success_polls_only_submitted_id_and_encodes_filename(self):
        preview = {"type": "temp", "filename": "leaf #1.png", "subfolder": ""}
        record = {"status": {"status_str": "success"}, "outputs": {"7": {"images": [preview]}}}
        self.api.side_effect = [
            {"queue_running": [], "queue_pending": []},
            {"prompt_id": "own"},
            {"other": record},
            {"own": record},
            b"pixels",
        ]
        submitted = mock.Mock()
        with mock.patch.object(rt.time, "sleep"):
            self.assertEqual(self.client.execute({"7": {}}, submitted), b"pixels")
        submitted.assert_called_once_with("own")
        self.assertEqual(self.api.call_args_list[2:4], [mock.call("/history/own")] * 2)
        self.assertIn("leaf+%231.png", self.api.call_args.args[0])
        self.assertEqual(self.api.call_args.kwargs, {"binary": True})

    def test_failed_history_or_non_preview_never_downloaded(self):
        for status, message in [("error", "failed"), ("success", "preview")]:
            self.api.reset_mock()
            record = {
                "status": {"status_str": status},
                "outputs": {"7": {"images": [{"type": "output"}]}},
            }
            self.api.side_effect = [
                {"queue_running": [], "queue_pending": []},
                {"prompt_id": "one"},
                {"one": record},
            ]
            with self.assertRaisesRegex((RuntimeError, ValueError), message):
                self.client.execute({}, lambda _: None)
            self.assertEqual(self.api.call_count, 3)

    def test_deadline_does_not_resubmit(self):
        self.api.side_effect = [{"queue_running": [], "queue_pending": []}, {"prompt_id": "pending"}]
        with mock.patch.object(rt.time, "monotonic", side_effect=[0, 601]):
            with self.assertRaisesRegex(TimeoutError, "pending"):
                self.client.execute({}, lambda _: None)
        self.assertEqual(self.api.call_count, 2)


class LauncherTest(TestCase):
    def test_occupied_port_never_calls_launcher(self):
        with (
            mock.patch.object(rt, "STARTER", Path(__file__)),
            mock.patch.object(rt, "port_free", return_value=False),
            mock.patch.object(rt.subprocess, "run") as start,
        ):
            with self.assertRaisesRegex(RuntimeError, "occupied"):
                rt.launch_existing()
            start.assert_not_called()

    def test_production_drive_guard_stays_enabled(self):
        with self.assertRaises(RuntimeError):
            rt.qpath("C:/not-persistent")
