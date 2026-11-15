"""Walk a recording through the live service and write down what the wearer would hear.

The nearest thing to a person walking with the glasses that needs no person: the frames
of a recorded walk go to `/localize` at the pace they were recorded, with a destination,
and every answer is kept. The summary says how often the service knew where the wearer
was, how long it took, whether the distance to go shrank, and how often the instruction
changed, because an instruction that flips every second is worse than none.

    python -m luotsi_world.replay <recording> http://chili:8110 --map venue --to staff-lift
"""

from __future__ import annotations

import argparse
import itertools
import json
import time
from pathlib import Path

import httpx
import numpy as np

from luotsi_world.frames import list_euroc
from luotsi_world.imu import read_euroc_imu, yaw_track


def replay(
    recording: Path,
    url: str,
    map_id: str,
    to: str | None = None,
    to_keyframe: int | None = None,
    every_s: float = 1.0,
    realtime: bool = False,
    send_yaw: bool = False,
) -> list[dict]:
    """Post one frame per `every_s` of the recording. Returns one row per frame sent."""
    paths, times = list_euroc(recording)
    yaw_at = None
    if send_yaw:
        # What the phone would send: head yaw from the glasses' gyro and accelerometer.
        imu_t, gyro, accel = read_euroc_imu(recording)
        yaw = yaw_track(imu_t, gyro, accel)
        yaw_at = lambda t: float(np.interp(t, imu_t, yaw))  # noqa: E731
    picked = [0]
    for index in range(1, len(paths)):
        if times[index] - times[picked[-1]] >= every_s:
            picked.append(index)
    params: dict[str, str | int | float] = {"map": map_id}
    if to is not None:
        params["to"] = to
    if to_keyframe is not None:
        params["to_keyframe"] = to_keyframe
    base = time.time()
    rows: list[dict] = []
    with httpx.Client(base_url=url.rstrip("/"), timeout=30.0) as client:
        client.post("/localize/reset", params={"map": map_id}).raise_for_status()
        for index in picked:
            if realtime:
                time.sleep(max(0.0, base + float(times[index]) - time.time()))
            start = time.perf_counter()
            response = client.post(
                "/localize",
                params={
                    **params,
                    "t": base + float(times[index]),
                    **({"yaw": yaw_at(float(times[index]))} if yaw_at else {}),
                },
                content=paths[index].read_bytes(),
                headers={"Content-Type": "image/jpeg"},
            )
            response.raise_for_status()
            answer = response.json()
            guidance = answer.get("guidance") or {}
            pose = answer.get("pose") or {}
            rows.append(
                {
                    "t": round(float(times[index]), 1),
                    "seconds": round(time.perf_counter() - start, 2),
                    "keyframe": (answer.get("fix") or {}).get("keyframe"),
                    "held": pose.get("held"),
                    "position": pose.get("position"),
                    "frame": paths[index].name,
                    "camera": answer.get("camera"),
                    "blocked": answer.get("blockedMetres"),
                    "people": answer.get("people"),
                    "heading": (answer.get("fix") or {}).get("heading"),
                    "cameraHeading": pose.get("heading"),
                    "icon": (guidance.get("card") or {}).get("icon"),
                    "say": guidance.get("say"),
                    "speak": guidance.get("speak"),
                    "remaining": guidance.get("remainingMetres"),
                    "bearing": guidance.get("relativeBearing"),
                    "arrived": guidance.get("arrived"),
                }
            )
    return rows


def summarise(rows: list[dict]) -> dict:
    """What the walk was like for the wearer."""
    located = [row for row in rows if row["keyframe"] is not None]
    guided = [row for row in rows if row["icon"] is not None]
    icons = [row["icon"] for row in guided]
    changes = sum(1 for a, b in itertools.pairwise(icons) if a != b)
    # A flip is an instruction that lasted one frame: A, B, A.
    flips = sum(
        1 for a, b, c in zip(icons, icons[1:], icons[2:], strict=False) if a == c and a != b
    )
    remaining = [row["remaining"] for row in guided if row["remaining"] is not None]
    grew = sum(1 for a, b in itertools.pairwise(remaining) if b > a + 1.0)
    jumps = [
        float(np.linalg.norm(np.array(b["position"]) - np.array(a["position"])))
        for a, b in itertools.pairwise(located)
        if a["position"] and b["position"]
    ]
    seconds = [row["seconds"] for row in rows]
    arrived = next((row["t"] for row in guided if row["arrived"]), None)
    minutes = max((rows[-1]["t"] - rows[0]["t"]) / 60.0, 1e-6) if rows else 1.0
    return {
        "frames": len(rows),
        "located": round(len(located) / max(len(rows), 1), 3),
        "held": sum(1 for row in located if row["held"]),
        "medianSeconds": round(float(np.median(seconds)), 2) if seconds else None,
        "p90Seconds": round(float(np.percentile(seconds, 90)), 2) if seconds else None,
        "instructionChangesPerMinute": round(changes / minutes, 1),
        "spokenPerMinute": round(sum(1 for row in guided if row["speak"]) / minutes, 1),
        "oneFrameFlips": flips,
        "distanceGrewByOverAMetre": grew,
        "largestStepMetres": round(max(jumps), 1) if jumps else None,
        "startMetres": remaining[0] if remaining else None,
        "endMetres": remaining[-1] if remaining else None,
        "arrivedAtSeconds": arrived,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m luotsi_world.replay", description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("url")
    parser.add_argument("--map", required=True)
    parser.add_argument("--to")
    parser.add_argument("--to-keyframe", type=int)
    parser.add_argument("--every", type=float, default=1.0)
    parser.add_argument("--realtime", action="store_true")
    parser.add_argument("--yaw", action="store_true", help="send head yaw from the recording's IMU")
    parser.add_argument("--out", type=Path, help="write every row as JSON here")
    parser.add_argument(
        "--track",
        type=Path,
        help="write the confirmed camera poses here: [{t, frame, position, rotation}], floor frame",
    )
    args = parser.parse_args(argv)
    rows = replay(
        args.recording,
        args.url,
        args.map,
        args.to,
        args.to_keyframe,
        args.every,
        args.realtime,
        args.yaw,
    )
    for row in rows:
        where = "lost" if row["keyframe"] is None else f"kf {row['keyframe']:3}"
        hold = " held" if row["held"] else ""
        voice = ">>" if row["speak"] else "  "
        print(f"{row['t']:6.1f} s  {where}{hold:5} {voice} {row['say'] or ''}")
    print(json.dumps(summarise(rows), indent=1))
    if args.out:
        args.out.write_text(json.dumps(rows, indent=1))
    if args.track:
        track = [
            {"t": row["t"], "frame": row["frame"], **row["camera"]} for row in rows if row["camera"]
        ]
        args.track.write_text(json.dumps(track, indent=1))
        print(f"{len(track)} camera poses in {args.track}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
