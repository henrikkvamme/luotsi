# /// script
# requires-python = ">=3.11"
# dependencies = ["fal-client>=0.5"]
# ///
"""Run one fal.ai generation job from a JSON file in prompts/.

Job file: {"endpoint": "...", "seconds": 8, "usd_per_second": 0.235, "args": {...}}
A string value in args that starts with "@" is a local path (relative to demo-video/): it is uploaded first.
The result video goes to gen/<job name>.mp4. Each run adds a line to gen/ledger.jsonl.

Run: FAL_KEY=$(op read 'op://Agents/ljk2dv62iimrcsb7lsylihj3f4/credential') uv run scripts/fal_gen.py prompts/<job>.json
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

import fal_client

root = Path(__file__).resolve().parent.parent


def resolve(value):
    if isinstance(value, str) and value.startswith("@"):
        return fal_client.upload_file(str(root / value[1:]))
    if isinstance(value, list):
        return [resolve(item) for item in value]
    if isinstance(value, dict):
        return {key: resolve(item) for key, item in value.items()}
    return value


def video_url(result):
    video = result.get("video") or (result.get("videos") or [None])[0]
    return video["url"] if isinstance(video, dict) else video


def main():
    job_path = Path(sys.argv[1])
    job = json.loads(job_path.read_text())
    name = job_path.stem
    started = time.time()
    handle = fal_client.submit(job["endpoint"], arguments=resolve(job["args"]))
    print(name, "request", handle.request_id, flush=True)
    entry = {
        "endpoint": job["endpoint"],
        "job": name,
        "request": handle.request_id,
        "usd": round(job["seconds"] * job["usd_per_second"], 2),
    }

    try:
        result = handle.get()
        out = root / "gen" / f"{name}.mp4"
        urllib.request.urlretrieve(video_url(result), out)
        entry |= {"file": str(out.relative_to(root)), "ok": True}
    except Exception as error:  # noqa: BLE001
        entry |= {"error": str(error)[:600], "ok": False, "usd": 0}

    entry["wall_seconds"] = round(time.time() - started)

    with (root / "gen" / "ledger.jsonl").open("a") as ledger:
        ledger.write(json.dumps(entry) + "\n")

    print(json.dumps(entry), flush=True)


main()
