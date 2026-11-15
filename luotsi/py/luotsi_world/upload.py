"""From a glasses recording on this machine to a finished map directory, through the service.

The laptop holds the recording and the GPU box holds the models. This sends the sharpest
frame of each 1 / fps window to the service, lets it build the map, and copies the map
directory back, ready for the Luotsi app (`LUOTSI_MAP=<id>`) and for the landmark pass.

    python -m luotsi_world.upload http://chili:8110 <recording> [<recording> ...] --id hall --name "Main hall"
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import httpx
import numpy as np

from luotsi_world.frames import join_recordings, list_frames
from luotsi_world.imu import read_walk_imu

LUOTSI = Path(__file__).resolve().parents[2]


def patiently(send: Callable[[], httpx.Response], tries: int = 6) -> httpx.Response:
    """Send again when the link drops: the tailnet to the GPU box stalls now and then.

    A frame that was stored although its answer was lost is stored twice. The server takes
    that (same time, same image) and the reconstruction is none the worse.
    """
    for attempt in range(tries):
        try:
            response = send()
            response.raise_for_status()
            return response
        except httpx.TransportError:
            if attempt == tries - 1:
                raise
            time.sleep(2.0 * (attempt + 1))
    raise AssertionError("unreachable")


def build_remote(
    recording: Path,
    url: str,
    map_id: str,
    name: str,
    fps: float = 3.0,
    device: str = "Ray-Ban Meta Gen 2",
    log: Callable[[str], None] = print,
) -> dict:
    """Upload the frames, build, and return the finished job. Raises when the build fails."""
    paths, times = list_frames(recording, fps)
    log(f"Sending {len(paths)} frames ({times[-1]:.0f} s of walk) to {url}.")
    with httpx.Client(base_url=url.rstrip("/"), timeout=20.0) as client:
        for number, (path, t) in enumerate(zip(paths, times, strict=True)):
            patiently(
                lambda path=path, t=t: client.post(
                    f"/walks/{map_id}/frames",
                    params={"t": float(t)},
                    content=path.read_bytes(),
                    headers={"Content-Type": "image/jpeg"},
                )
            )
            if number % 50 == 49:
                log(f"  {number + 1} of {len(paths)} frames sent")
        imu = read_walk_imu(recording) if recording.is_dir() else None
        if imu is not None:
            # Gravity for the floor: seconds since the first frame, gyro, accelerometer.
            rows = np.column_stack([imu[0], imu[1], imu[2]])
            text = "\n".join(",".join(f"{value:.6f}" for value in row) for row in rows)
            patiently(
                lambda: client.post(
                    f"/walks/{map_id}/imu", content=text, headers={"Content-Type": "text/csv"}
                )
            )
            log(f"  {len(rows)} IMU samples sent")
        started = client.post(
            f"/walks/{map_id}/finish", params={"name": name, "fps": fps, "device": device}
        )
        started.raise_for_status()
        job_id = started.json()["job"]
        shown = 0
        while True:
            job = patiently(lambda: client.get(f"/jobs/{job_id}")).json()
            for line in job["log"][shown:]:
                log(line)
            shown = len(job["log"])
            if job["state"] in ("done", "failed"):
                break
            time.sleep(3)
    if job["state"] != "done":
        raise RuntimeError(f"The build failed: {job['error']}")
    return job


def download_map(url: str, map_id: str, out_dir: Path) -> Path:
    """Copy map.json, the cloud, the keyframes and the side files of a map from the service."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=url.rstrip("/"), timeout=120.0) as client:
        venue = patiently(lambda: client.get(f"/maps/{map_id}/map.json"))
        (out_dir / "map.json").write_text(json.dumps(venue.json(), separators=(",", ":")))
        wanted = [venue.json()["cloud"]["file"], "cameras.json", "index.npz", "search.npz"]
        wanted += [k["image"] for k in venue.json()["keyframes"] if k["image"]]
        for name in wanted:
            try:
                answer = patiently(lambda name=name: client.get(f"/maps/{map_id}/{name}"))
            except httpx.HTTPStatusError as error:
                if error.response.status_code == 404:
                    continue
                raise
            target = out_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(answer.content)
    return out_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m luotsi_world.upload", description=__doc__)
    parser.add_argument("url")
    parser.add_argument(
        "recording",
        type=Path,
        nargs="+",
        help="a EuRoC recording or a frames directory; several recordings of one venue are joined",
    )
    parser.add_argument("--id", required=True)
    parser.add_argument("--name")
    parser.add_argument("--fps", type=float, default=3.0)
    parser.add_argument("--device", default="Ray-Ban Meta Gen 2")
    parser.add_argument("--out", type=Path, help="default: luotsi/public/maps/<id>")
    args = parser.parse_args(argv)
    source = args.recording[0]
    if len(args.recording) > 1:
        with tempfile.TemporaryDirectory() as joined:
            source = join_recordings(args.recording, Path(joined) / "joined")
            build_remote(source, args.url, args.id, args.name or args.id, args.fps, args.device)
    else:
        build_remote(source, args.url, args.id, args.name or args.id, args.fps, args.device)
    out = download_map(args.url, args.id, args.out or LUOTSI / "public/maps" / args.id)
    print(f"ok {args.id} in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
