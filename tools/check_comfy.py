"""Local no-model ComfyUI smoke test. No persistent workflow or model changes."""
from io import BytesIO
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import urlopen

from PIL import Image

BASE = 'http://127.0.0.1:8188'


def api(path, data=None):
    body = None if data is None else json.dumps(data).encode()
    from urllib.request import Request
    with urlopen(Request(BASE + path, data=body, headers={'Content-Type': 'application/json'}), timeout=10) as r:
        return json.load(r)


def main():
    dest = Path(__file__).resolve().parents[1] / 'build' / 'checks'
    args = api('/system_stats')['system']['argv']
    for flag in ['--temp-directory', '--output-directory', '--user-directory']:
        if flag not in args or Path(args[args.index(flag) + 1]).resolve().drive.upper() != 'Q:':
            raise RuntimeError('Q: required for ' + flag)
    if dest.drive.upper() != 'Q:':
        raise RuntimeError('Q: workspace required')
    queue = api('/queue')
    if queue['queue_running'] or queue['queue_pending']:
        raise RuntimeError('Queue busy. Retry when idle.')
    graph = {
        '1': {'class_type': 'EmptyImage', 'inputs': {'batch_size': 1, 'width': 64, 'height': 32, 'color': 0x336699}},
        '2': {'class_type': 'PreviewImage', 'inputs': {'images': ['1', 0]}},
    }
    key = api('/prompt', {'prompt': graph})['prompt_id']
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        record = api('/history/' + key).get(key)
        if record:
            if record['status']['status_str'] != 'success':
                raise RuntimeError('ComfyUI workflow failed: ' + key)
            info = record['outputs']['2']['images'][0]
            if info['type'] != 'temp':
                raise RuntimeError('Expected temporary preview')
            with urlopen(BASE + '/view?' + urlencode(info), timeout=10) as response:
                raw = response.read(1024 * 1024)
            with Image.open(BytesIO(raw)) as image:
                if image.format != 'PNG' or image.size != (64, 32) or image.convert('RGB').getextrema() != ((51,51),(102,102),(153,153)):
                    raise RuntimeError('Incorrect preview format, dimensions or pixel values')
            dest.mkdir(parents=True, exist_ok=True)
            (dest / 'comfy-probe.png').write_bytes(raw)
            print('COMFY_OK: 64x32 PNG #336699, model-free, job', key)
            return
        time.sleep(0.5)
    raise TimeoutError('Check ComfyUI history for ' + key)


if __name__ == '__main__':
    main()
