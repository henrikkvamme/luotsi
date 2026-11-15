"""Command line entry point for CPU/GPU map building and localization."""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from .embed import build_index, load_index, make_embedder, read_rgb
from .localize import Localizer
from .mapdir import load_map, set_places, validate_map
from .pipeline import build_map, get_backend
from .recon.synthetic import make_synthetic_frames

LUOTSI = Path(__file__).resolve().parents[2]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="luotsi-world")
    commands = parser.add_subparsers(dest="command", required=True)
    backend = os.environ.get("LUOTSI_WORLD_BACKEND", "da3")
    embedder = os.environ.get("LUOTSI_WORLD_EMBEDDER", "dinov2")
    search = os.environ.get("LUOTSI_WORLD_SEARCH", "none")
    build = commands.add_parser("build")
    build.add_argument("source", type=Path)
    build.add_argument("--id", required=True)
    build.add_argument("--name")
    build.add_argument("--out", type=Path)
    build.add_argument("--backend", choices=["da3", "synthetic"], default=backend)
    build.add_argument("--embedder", choices=["dinov2", "salad", "tiny", "none"], default=embedder)
    build.add_argument("--fps", type=float, default=3.0)
    build.add_argument("--device", default="unknown")
    build.add_argument("--work", type=Path)
    build.add_argument("--search", choices=["siglip2", "none"], default=search)
    index = commands.add_parser("index")
    index.add_argument("map_dir", type=Path)
    index.add_argument("--embedder", choices=["tiny", "dinov2", "salad"], default=embedder)
    check = commands.add_parser("check")
    check.add_argument("map_dir", type=Path)
    places = commands.add_parser("places")
    places.add_argument("map_dir", type=Path)
    places.add_argument("places_json", type=Path)
    place = commands.add_parser("place", help="add or move one destination by hand")
    place.add_argument("map_dir", type=Path)
    place.add_argument("--id", required=True, help="slug, such as red-bull")
    place.add_argument("--label", required=True)
    place.add_argument("--keyframe", type=int, required=True, help="where a visitor arrives")
    localize = commands.add_parser("localize")
    localize.add_argument("map_dir", type=Path)
    localize.add_argument("images", type=Path, nargs="+")
    serve = commands.add_parser("serve")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8110)
    serve.add_argument("--maps", type=Path, default=LUOTSI / "public/maps")
    serve.add_argument("--work", type=Path, default=Path("work"))
    serve.add_argument("--backend", choices=["da3", "synthetic"], default=backend)
    serve.add_argument("--embedder", choices=["dinov2", "salad", "tiny", "none"], default=embedder)
    serve.add_argument("--luotsi-url", default=os.environ.get("LUOTSI_URL"))
    serve.add_argument("--search", choices=["siglip2", "none"], default=search)
    serve.add_argument(
        "--refine", action="store_true", help="refine each fix to a pose (keeps DA3 on the GPU)"
    )
    serve.add_argument(
        "--people", action="store_true", help="with --refine: say when someone stands in the way"
    )
    spot = commands.add_parser("spot", help="propose places and hazards with a vision model")
    spot.add_argument("map_dir", type=Path)
    spot.add_argument("--stride-m", type=float, default=1.0)
    spot.add_argument("--model")
    spot.add_argument("--dry-run", action="store_true")
    search_index = commands.add_parser("search-index", help="embed keyframe crops for find")
    search_index.add_argument("map_dir", type=Path)
    objects = commands.add_parser("objects", help="detect common things and place them in 3D")
    objects.add_argument("map_dir", type=Path)
    find = commands.add_parser("find", help="where is this thing? free text queries")
    find.add_argument("map_dir", type=Path)
    find.add_argument("queries", nargs="+")
    guide_parser = commands.add_parser("guide", help="the instruction from a keyframe to a place")
    guide_parser.add_argument("map_dir", type=Path)
    guide_parser.add_argument("--at", type=int, required=True, help="keyframe the wearer is at")
    guide_parser.add_argument("--to", required=True, help="place id")
    synthetic = commands.add_parser("synthetic-frames")
    synthetic.add_argument("dir", type=Path)
    synthetic.add_argument("-n", type=int, default=160)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute a subcommand; invalid maps and unavailable optional models exit 1."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "synthetic-frames":
            make_synthetic_frames(args.dir, args.n)
        elif args.command == "build":
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.id):
                raise ValueError("Expected a slug such as main-stage")
            data = build_map(
                args.source,
                args.out or LUOTSI / "public/maps" / args.id,
                args.id,
                args.name or args.id,
                get_backend(args.backend),
                args.work or Path("work") / args.id,
                args.fps,
                args.device,
                None if args.embedder == "none" else make_embedder(args.embedder),
                log=print,
            )
            if args.search != "none":
                from .search import build_search_index, make_search_embedder

                out = args.out or LUOTSI / "public/maps" / args.id
                rows = build_search_index(out, make_search_embedder(args.search))
                print(f"Search index: {rows} crops.")
            print(
                f"ok {data['id']}: {len(data['keyframes'])} keyframes, {data['cloud']['points']} points"
            )
        elif args.command == "index":
            build_index(args.map_dir, make_embedder(args.embedder))
        elif args.command == "check":
            data = load_map(args.map_dir)
            problems = validate_map(data)
            if problems:
                print("\n".join(problems))
                return 1
            print(f"ok {data['id']}")
        elif args.command == "places":
            set_places(args.map_dir, json.loads(args.places_json.read_text()))
        elif args.command == "place":
            venue = load_map(args.map_dir)
            others = [item for item in venue["places"] if item["id"] != args.id]
            added = {
                "id": args.id,
                "label": args.label,
                "keyframe": args.keyframe,
                "hazards": [],
                "signs": [],
            }
            set_places(args.map_dir, [*others, added])
            print(f"ok {args.id} at keyframe {args.keyframe}; {len(others) + 1} places")
        elif args.command == "localize":
            embeddings, name = load_index(args.map_dir)
            localizer = Localizer(load_map(args.map_dir), embeddings, make_embedder(name))
            for image in args.images:
                print(json.dumps(localizer.locate(read_rgb(image), time.time())))
        elif args.command == "spot":
            from .semantics import main as spot_main

            argv_spot = [str(args.map_dir), "--stride-m", str(args.stride_m)]
            argv_spot += ["--model", args.model] if args.model else []
            argv_spot += ["--dry-run"] if args.dry_run else []
            return spot_main(argv_spot)
        elif args.command == "search-index":
            from .search import build_search_index, make_search_embedder

            print(f"{build_search_index(args.map_dir, make_search_embedder('siglip2'))} crops")
        elif args.command == "objects":
            from collections import Counter

            from .objects import OwlDetector, build_inventory

            found = build_inventory(args.map_dir, OwlDetector())
            counts = Counter(item["label"] for item in found)
            print(
                f"{len(found)} objects: "
                + ", ".join(f"{n} {label}" for label, n in counts.most_common())
            )
        elif args.command == "find":
            from .search import VenueSearch, make_search_embedder

            venue_search = VenueSearch(args.map_dir, make_search_embedder("siglip2"))
            for query in args.queries:
                for hit in venue_search.answer(query):
                    print(json.dumps(hit.as_dict()))
        elif args.command == "guide":
            from .guidance import guide

            venue = load_map(args.map_dir)
            place = next((p for p in venue["places"] if p["id"] == args.to), None)
            if place is None:
                raise ValueError(
                    f"No place {args.to}; this map has: {[p['id'] for p in venue['places']]}"
                )
            print(
                json.dumps(guide(venue, args.at, None, place["keyframe"], place["label"]), indent=1)
            )
        elif args.command == "serve":
            import uvicorn

            from .service import create_app

            uvicorn.run(
                create_app(
                    args.maps,
                    args.work,
                    args.backend,
                    args.embedder,
                    args.luotsi_url,
                    args.search,
                    args.refine,
                    args.people,
                ),
                host=args.host,
                port=args.port,
            )
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
