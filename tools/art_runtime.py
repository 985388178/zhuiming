"""Client for the existing Q:\\AI launcher and shared ComfyUI image service."""

import contextlib
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib import error, parse, request

BASE = Path(__file__).resolve().parents[1]
KIT = BASE.parent / "pc-kit/art"
STATE = BASE / "art/local"
ENDPOINT = "http://127.0.0.1:8188"
STARTER = Path("Q:/AI/start_project.ps1")


def runtime_config():
    """Read local, untracked settings only when processing a real batch."""
    path = KIT / "runtime.json"
    if not path.is_file():
        raise FileNotFoundError(f"Missing {path}; see art/runtime.example.json")
    meta = json.loads(path.read_text(encoding="utf-8-sig"))
    return meta, Path(meta["checkpoint"])


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def qpath(p):
    if Path(p).resolve().drive.upper() != "Q:":
        raise RuntimeError(f"Expected Q: storage: {p}")


def check(deep=False):
    if not os.getenv("COMFY_PY") or not Path(sys.executable).samefile(os.environ["COMFY_PY"]):
        raise RuntimeError("Use art.cmd with Q:/AI/paths.ps1")
    META, MODEL = runtime_config()
    for p in (BASE, KIT, STATE, MODEL, os.environ["TEMP"], os.environ["HF_HOME"], KIT / "u2netp.onnx"):
        qpath(p)
    if not deep:
        return
    import numpy
    import onnxruntime
    import PIL

    for p in (
        KIT.parent / "godot/Godot_v4.7.2-stable_win64_console.exe",
        KIT.parent / "git/ucrt64/etc/ssl/certs/ca-bundle.crt",
        Path("Q:/DSH-Data/.dsh/skills/create-game-assets/scripts/asset_report.py"),
        Path("Q:/DSH-Data/.dsh/skills/create-game-assets/scripts/build_preview_sheet.py"),
    ):
        qpath(p)
        if not p.is_file():
            raise FileNotFoundError(p)
    if sha(MODEL) != META["sha256"] or sha(KIT / "u2netp.onnx") != META["files"]["u2netp.onnx"]:
        raise RuntimeError("Checkpoint or matte hash mismatch; check Q: storage")
    print(
        "RUNTIME_OK",
        sys.executable,
        "Pillow",
        PIL.__version__,
        "numpy",
        numpy.__version__,
        "ORT",
        onnxruntime.__version__,
    )


@contextlib.contextmanager
def job_lock():
    import msvcrt

    qpath(STATE)
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "batch.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Another art job is active; retry when it exits") from exc
        yield


def port_free():
    # The existing launcher can replace unresponsive listeners. Never call it on an occupied port.
    with socket.socket() as s:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(("127.0.0.1", 8188))
        except OSError:
            return False
        return True


def launch_existing():
    if not STARTER.is_file() or not port_free():
        raise RuntimeError(
            "8188 is occupied or the shared launcher is missing. No process was stopped."
        )
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    print("START_SHARED", STARTER)
    subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", STARTER],
        cwd=STARTER.parent,
        timeout=640,
        check=True,
    )


class Client:
    def __init__(self):
        self.http = request.build_opener(request.ProxyHandler({}))

    def api(self, path, payload=None, binary=False):
        data = json.dumps(payload).encode() if payload is not None else None
        req = request.Request(ENDPOINT + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with self.http.open(req, timeout=20) as r:
                return r.read() if binary else json.load(r)
        except error.HTTPError as exc:
            raise RuntimeError(f"{path}: {exc.code}: {exc.read(800)!r}") from exc

    def connect(self, require_cuda=True):
        if os.environ.get("COMFY_SERVER") != ENDPOINT:
            raise RuntimeError("Unexpected image endpoint. Check Q:/AI/paths.ps1")
        try:
            stats = self.api("/system_stats")
        except error.URLError as exc:
            if not isinstance(exc.reason, ConnectionRefusedError):
                raise
            launch_existing()
            stats = self.api("/system_stats")
        system = stats["system"]
        argv = system["argv"]
        if (
            not argv
            or Path(argv[0]).resolve() != (Path(os.environ["COMFY_ROOT"]) / "main.py").resolve()
        ):
            raise RuntimeError("Unexpected service on 8188; refusing to submit")
        for flag, var in [
            ("--input-directory", "COMFY_INPUT"),
            ("--output-directory", "COMFY_OUT_Q"),
            ("--user-directory", "COMFY_USER_Q"),
            ("--temp-directory", "COMFY_TEMP_Q"),
            ("--extra-model-paths-config", "COMFY_EXTRA_Q"),
        ]:
            if argv.count(flag) != 1 or argv.index(flag) + 1 >= len(argv):
                raise RuntimeError("Missing or repeated " + flag)
            path = Path(argv[argv.index(flag) + 1]).resolve()
            qpath(path)
            if path != Path(os.environ[var]).resolve() or not path.exists():
                raise RuntimeError("Incorrect or missing " + flag)
        _, MODEL = runtime_config()
        if MODEL.resolve().parent != (Path(os.environ["COMFY_MODELS_Q"]) / "checkpoints").resolve():
            raise RuntimeError("Wrong checkpoint directory")
        info = self.api("/object_info/CheckpointLoaderSimple")
        names = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        if MODEL.name not in names:
            raise RuntimeError("Q: checkpoint not listed by 8188")
        device = stats["devices"][0]["type"]
        if require_cuda and device != "cuda":
            raise RuntimeError("Shared ComfyUI is not in CUDA mode")
        self.version = system["comfyui_version"]
        self.engine = f"ComfyUI {self.version} / cloud preinstall / shared 8188"
        print("SHARED_COMFY_OK", ENDPOINT, self.version, device, "Q: data")
        return self

    def execute(self, graph, submitted):
        queue = self.api("/queue")
        if queue["queue_running"] or queue["queue_pending"]:
            raise RuntimeError("Shared queue busy; retry later. Existing jobs left untouched.")
        key = self.api("/prompt", {"prompt": graph})["prompt_id"]
        submitted(key)
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            item = self.api("/history/" + key).get(key)
            if item:
                if item["status"]["status_str"] != "success":
                    raise RuntimeError("ComfyUI failed; check 8188 history: " + key)
                image = item["outputs"]["7"]["images"][0]
                if image["type"] != "temp":
                    raise ValueError("Expected a preview image")
                return self.api("/view?" + parse.urlencode(image), binary=True)
            time.sleep(1)
        raise TimeoutError("Check 8188 history before retrying: " + key)


@contextlib.contextmanager
def service(cpu=False):
    check()
    # A shared service is never stopped, interrupted or unloaded by this client.
    yield Client().connect(require_cuda=not cpu)
