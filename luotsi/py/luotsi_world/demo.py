"""The demo map in one go: recordings in, a map with the two demo places out.

For the Red Bull story the 3D page needs a map of the hall with two places: where the
actor sits (the walk starts there) and the fridge. This sends the recordings to the
service, fetches the map, lets Claude propose places and read the signs, finds the fridge
by free-text search and has Claude confirm it on the keyframes, sets both places, and
sends the result back to the service so live guidance knows them too.

    python -m luotsi_world.demo http://chili:8110 <recording> [<recording> ...] --id hall \\
        --name "Main hall" --find "a fridge with Red Bull cans" --find-id red-bull --find-label "Red Bull"
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import httpx
import numpy as np

from luotsi_world.frames import join_recordings
from luotsi_world.keyframes import quaternion_to_rotation
from luotsi_world.mapdir import load_map, set_places
from luotsi_world.ply import read_ply
from luotsi_world.semantics import (
    DEFAULT_FOCAL,
    ClaudeSpotter,
    annotate,
    lift,
    load_focals,
    nearest_keyframe,
)
from luotsi_world.upload import LUOTSI, build_remote, download_map, patiently


def find_confirmed(url: str, map_dir: Path, query: str, spotter: ClaudeSpotter) -> int | None:
    """The keyframe to stand at for `query`: the service searches, Claude confirms, or None.

    The service has the image-text model and this machine has the Claude credentials, so
    the search runs there and the check here, on the keyframes the search points at.
    """
    venue = load_map(map_dir)
    answer = patiently(
        lambda: httpx.get(
            f"{url.rstrip('/')}/maps/{venue['id']}/find",
            params={"q": query, "top": 5, "verify": "false"},
            timeout=60.0,
        )
    )
    hits = [hit for hit in answer.json()["hits"] if venue["keyframes"][hit["seenFrom"]]["image"]]
    if not hits:
        return None
    keyframes = venue["keyframes"]
    jpegs = [(map_dir / str(keyframes[hit["seenFrom"]]["image"])).read_bytes() for hit in hits]
    checks = spotter.check(query, jpegs)
    if checks is None:
        return None
    positions = np.array([k["position"] for k in keyframes], dtype=np.float64)
    focal = load_focals(map_dir)
    cloud = read_ply(map_dir / venue["cloud"]["file"])[0].astype(np.float64)
    for hit, check in zip(hits, checks, strict=True):
        if not check.present:
            continue
        source = int(hit["seenFrom"])
        where = lift(
            (check.x0, check.y0, check.x1, check.y1),
            positions[source],
            quaternion_to_rotation(np.array(keyframes[source]["rotation"])),
            focal.get(source, DEFAULT_FOCAL),
            cloud,
        )
        return source if where is None else nearest_keyframe(where, positions)
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m luotsi_world.demo", description=__doc__)
    parser.add_argument("url")
    parser.add_argument("recording", type=Path, nargs="+")
    parser.add_argument("--id", required=True)
    parser.add_argument("--name")
    parser.add_argument("--fps", type=float, default=3.0)
    parser.add_argument("--start-id", default="our-table", help="place at the first keyframe")
    parser.add_argument("--start-label", default="Our table")
    parser.add_argument("--find", help="free text for the second place, such as the fridge")
    parser.add_argument("--find-id", default="red-bull")
    parser.add_argument("--find-label", default="Red Bull")
    parser.add_argument(
        "--skip-build", action="store_true", help="the map is on the service already"
    )
    args = parser.parse_args(argv)

    out = LUOTSI / "public/maps" / args.id
    if not args.skip_build:
        with tempfile.TemporaryDirectory() as joined:
            source = (
                join_recordings(args.recording, Path(joined) / "joined")
                if len(args.recording) > 1
                else args.recording[0]
            )
            build_remote(source, args.url, args.id, args.name or args.id, args.fps)
    download_map(args.url, args.id, out)

    spotter = ClaudeSpotter()
    record = annotate(out, spotter)
    print(f"Claude read {record['keyframesRead']} keyframes: {len(record['landmarks'])} landmarks.")

    venue = load_map(out)
    places = [p for p in venue["places"] if p["id"] not in (args.start_id, args.find_id)]
    places.append(
        {"id": args.start_id, "label": args.start_label, "keyframe": 0, "hazards": [], "signs": []}
    )
    if args.find:
        keyframe = find_confirmed(args.url, out, args.find, spotter)
        if keyframe is None:
            print(
                f"NOT FOUND: {args.find!r}. Set it by hand: luotsi-world place {out} --id {args.find_id} ..."
            )
        else:
            places.append(
                {
                    "id": args.find_id,
                    "label": args.find_label,
                    "keyframe": keyframe,
                    "hazards": [],
                    "signs": [],
                }
            )
            print(
                f"{args.find_label}: keyframe {keyframe} ({venue['keyframes'][keyframe]['image']})."
            )
    venue = set_places(out, places)

    # The service keeps its own copy of the map: give it the places too.
    patiently(
        lambda: httpx.put(
            f"{args.url.rstrip('/')}/maps/{args.id}/places", json=venue["places"], timeout=30.0
        )
    )
    patiently(
        lambda: httpx.put(
            f"{args.url.rstrip('/')}/maps/{args.id}/hazards", json=venue["hazards"], timeout=30.0
        )
    )
    record = json.loads((out / "landmarks.json").read_text())
    patiently(
        lambda: httpx.put(
            f"{args.url.rstrip('/')}/maps/{args.id}/landmarks", json=record, timeout=60.0
        )
    )
    print(json.dumps([(p["id"], p["label"], p["keyframe"]) for p in venue["places"]]))
    print(f"ok {args.id} in {out}. Check it: cd luotsi && pnpm j verify map public/maps/{args.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
