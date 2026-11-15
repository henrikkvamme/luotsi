"""API-only mapping worker and live JPEG localization service."""

import json
import queue
import re
import threading
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import Annotated

import cv2
import httpx
import numpy as np
from fastapi import Body, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

from .announce import Announcer
from .embed import load_index, make_embedder
from .guidance import guide
from .heading import HeadingTracker
from .levels import Levels, assign_levels
from .localize import Localizer
from .mapdir import load_map, set_hazards, set_places
from .objects import OwlDetector, load_objects, nearest_objects
from .obstacle import nearest_person_ahead, person_distances
from .pipeline import build_map, get_backend
from .reach import describe
from .recon.base import Backend
from .recon.da3_streaming import Da3StreamingBackend
from .refine import Pose, PoseRefiner
from .search import (
    FOUND_SCORE,
    TextImageEmbedder,
    VenueSearch,
    build_search_index,
    make_search_embedder,
)
from .semantics import ClaudeSpotter, annotate
from .track import PoseFilter
from .types import Job, JobState, VenueMap

PERSON_SCORE = 0.18
"""OWLv2 score for "person" on the glasses' frames. In the dim hall people scored 0.2 to
0.29, so the usual 0.3 saw nobody."""

THING_SCORE = 0.3
"""OWLv2 score for the thing to reach. On a hall table real cans scored 0.31 to 0.66, and a
fire extinguisher that was not there 0.22: under 0.3 the detector finds what it is asked for."""

HAND_SCORE = 0.15
"""The wearer's own hand scores low when it reaches into the frame (0.18 to 0.34), and a
missed hand costs more than a wrong one: the answer then falls back to the middle of the view."""

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _slug(value: str) -> str:
    if not SLUG.fullmatch(value):
        raise HTTPException(422, "Expected a slug such as main-stage")
    return value


def _decode(raw: bytes) -> np.ndarray:
    if not raw:
        raise HTTPException(422, "Expected JPEG image")
    image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(422, "Invalid image")
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def create_app(
    maps_dir: Path,
    work_dir: Path,
    backend_name: str,
    embedder_name: str,
    luotsi_url: str | None,
    search_name: str = "none",
    refine: bool = False,
    people: bool = False,
) -> FastAPI:
    """Create one serial build queue; live Fix timestamps are Unix seconds."""
    maps_dir, work_dir = Path(maps_dir), Path(work_dir)
    maps_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    jobs: dict[str, Job] = {}
    tasks: queue.Queue[tuple[str, Path, float, str, str] | None] = queue.Queue()
    lock = threading.RLock()
    walks_lock = threading.Lock()
    localizers: dict[str, Localizer] = {}
    headings: dict[str, HeadingTracker] = {}
    tracks: dict[str, PoseFilter] = {}
    voices: dict[str, tuple[int, Announcer]] = {}
    storeys: dict[str, Levels] = {}
    searches: dict[str, VenueSearch] = {}
    search_embedders: list[TextImageEmbedder] = []

    refiners: list[PoseRefiner] = []

    def refiner() -> PoseRefiner:
        with lock:
            if not refiners:
                refiners.append(PoseRefiner())
            return refiners[0]

    detectors: list[OwlDetector] = []

    def detector() -> OwlDetector:
        with lock:
            if not detectors:
                detectors.append(OwlDetector(threshold=PERSON_SCORE))
            return detectors[0]

    def build_backend() -> Backend:
        backend = get_backend(backend_name)
        if refine and isinstance(backend, Da3StreamingBackend):
            backend.shared_model = lambda: refiner().model
        return backend

    verifiers: list[ClaudeSpotter | None] = []

    def verifier() -> ClaudeSpotter | None:
        # None when this host has no Anthropic credentials: search then answers unverified.
        with lock:
            if not verifiers:
                try:
                    verifiers.append(ClaudeSpotter())
                except Exception:
                    verifiers.append(None)
            return verifiers[0]

    def search_embedder() -> TextImageEmbedder:
        # One model for every map, loaded on first use: it takes a few seconds and GPU memory.
        with lock:
            if not search_embedders:
                search_embedders.append(make_search_embedder(search_name))
            return search_embedders[0]

    def append_log(job: str, line: str) -> None:
        with lock:
            jobs[job]["log"] = (jobs[job]["log"] + [line])[-30:]

    def update(
        job: str,
        *,
        state: JobState | None = None,
        stage: str | None = None,
        progress: float | None = None,
        error: str | None = None,
    ) -> None:
        with lock:
            if state is not None:
                jobs[job]["state"] = state
            if stage is not None:
                jobs[job]["stage"] = stage
            if progress is not None:
                jobs[job]["progress"] = progress
            if error is not None:
                jobs[job]["error"] = error
            if error or state:
                append_log(job, error or state or "")

    def update_stage(job: str, stage: str, fraction: float) -> None:
        update(job, stage=stage, progress=fraction)

    def worker() -> None:
        while True:
            task = tasks.get()
            try:
                if task is None:
                    return
                job, source, fps, device, name = task
                update(job, state="running", stage="frames")
                try:
                    map_id = jobs[job]["mapId"]
                    build_map(
                        source,
                        maps_dir / map_id,
                        map_id,
                        name,
                        build_backend(),
                        work_dir / "jobs" / job,
                        fps,
                        device,
                        None if embedder_name == "none" else make_embedder(embedder_name),
                        on_stage=partial(update_stage, job),
                        log=partial(append_log, job),
                    )
                    if search_name != "none":
                        update(job, stage="search")
                        rows = build_search_index(maps_dir / map_id, search_embedder())
                        append_log(job, f"Search index: {rows} crops.")
                    with lock:
                        localizers.pop(map_id, None)
                        headings.pop(map_id, None)
                        tracks.pop(map_id, None)
                        searches.pop(map_id, None)
                    update(job, state="done", progress=1.0)
                except Exception as error:
                    update(job, state="failed", error=f"{type(error).__name__}: {error}")
            finally:
                tasks.task_done()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        thread = threading.Thread(target=worker, name="luotsi-build", daemon=True)
        thread.start()
        try:
            yield
        finally:
            tasks.put(None)
            thread.join()

    app = FastAPI(lifespan=lifespan)

    @app.middleware("http")
    async def validate_static_slug(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        parts = request.url.path.split("/")
        if len(parts) > 2 and parts[1] == "maps" and parts[2] and not SLUG.fullmatch(parts[2]):
            return JSONResponse(
                status_code=422, content={"detail": "Expected a slug such as main-stage"}
            )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
    )

    def map_ids() -> list[str]:
        return sorted(
            p.name
            for p in maps_dir.iterdir()
            if p.is_dir() and SLUG.fullmatch(p.name) and (p / "map.json").is_file()
        )

    def enqueue(map_id: str, source: Path, fps: float, device: str, name: str, job: str) -> dict:
        with lock:
            jobs[job] = {
                "id": job,
                "mapId": map_id,
                "state": "queued",
                "stage": "queued",
                "progress": 0.0,
                "error": None,
                "log": ["queued"],
            }
        tasks.put((job, source, fps, device, name))
        return {"job": job}

    def require_map(map_id: str) -> Path:
        path = maps_dir / _slug(map_id)
        if not (path / "map.json").is_file():
            raise HTTPException(404, "Map not found")
        return path

    @app.get("/health")
    def health() -> dict:
        with lock:
            busy = any(job["state"] in {"queued", "running"} for job in jobs.values())
        return {
            "ok": True,
            "backend": backend_name,
            "embedder": embedder_name,
            "maps": map_ids(),
            "busy": busy,
        }

    @app.post("/maps", status_code=202)
    async def upload_map(
        id: str,
        video: Annotated[UploadFile, File()],
        name: str = "",
        fps: float = Query(3.0, gt=0, allow_inf_nan=False),
        device: str = "unknown",
    ) -> dict:
        map_id = _slug(id)
        job = uuid.uuid4().hex
        destination = work_dir / "jobs" / job / "video"
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            with destination.open("wb") as stream:
                while chunk := await video.read(1024 * 1024):
                    stream.write(chunk)
        finally:
            await video.close()
        return enqueue(map_id, destination, fps, device, name or map_id, job)

    @app.post("/walks/{id}/frames")
    async def upload_frame(
        id: str, request: Request, t: float = Query(..., ge=0, allow_inf_nan=False)
    ) -> dict:
        walk = work_dir / "walks" / _slug(id)
        raw = await request.body()
        _decode(raw)
        with walks_lock:
            walk.mkdir(parents=True, exist_ok=True)
            timing = walk / "times.txt"
            times = timing.read_text().splitlines() if timing.exists() else []
            if times and t < float(times[-1]):
                raise HTTPException(422, "Frame times must be chronological")
            index = len(times)
            (walk / f"{index:06d}.jpg").write_bytes(raw)
            with timing.open("a") as stream:
                stream.write(f"{t}\n")
        return {"frame": index}

    @app.post("/walks/{id}/imu")
    async def upload_imu(id: str, request: Request) -> dict:
        """IMU samples of a streamed walk, as CSV rows: seconds since the first frame, gyro
        x y z (rad/s), accelerometer x y z (m/s^2). They level the floor of the map."""
        walk = work_dir / "walks" / _slug(id)
        text = (await request.body()).decode("utf-8", errors="replace")
        rows = [line for line in text.splitlines() if line.strip()]
        if any(len(line.split(",")) != 7 for line in rows[:50]):
            raise HTTPException(422, "Expected 7 comma-separated numbers per line")
        with walks_lock:
            walk.mkdir(parents=True, exist_ok=True)
            (walk / "imu.csv").write_text("\n".join(rows) + "\n")
        return {"samples": len(rows)}

    @app.post("/walks/{id}/finish", status_code=202)
    def finish_walk(
        id: str, name: str = "", fps: float = Query(3.0, gt=0, le=30), device: str = "phone"
    ) -> dict:
        map_id = _slug(id)
        job = uuid.uuid4().hex
        source = work_dir / "jobs" / job / "frames"
        with walks_lock:
            walk = work_dir / "walks" / map_id
            if not walk.exists() or len(list(walk.glob("*.jpg"))) < 2:
                raise HTTPException(422, "A walk needs at least two frames")
            source.parent.mkdir(parents=True, exist_ok=True)
            walk.rename(source)
        return enqueue(map_id, source, fps, device, name or map_id, job)

    @app.get("/jobs/{job}", response_model=None)
    def job_status(job: str) -> Job:
        with lock:
            if job not in jobs:
                raise HTTPException(404, "Job not found")
            return {**jobs[job], "log": list(jobs[job]["log"])}

    @app.get("/maps")
    def maps() -> list[dict]:
        return [
            {"id": id, "keyframes": len(data["keyframes"]), "places": len(data["places"])}
            for id in map_ids()
            for data in [load_map(maps_dir / id)]
        ]

    @app.get("/maps/{id}/map.json", response_model=None)
    def map_json(id: str) -> VenueMap:
        return load_map(require_map(id))

    @app.put("/maps/{id}/places")
    def places(id: str, body: Annotated[list[dict], Body()]) -> dict:
        path = require_map(id)
        try:
            with lock:
                localizers.pop(id, None)
                return set_places(path, body)
        except ValueError as error:
            raise HTTPException(422, str(error).splitlines()) from error

    @app.post("/maps/{id}/spot")
    def spot(id: str, stride_m: float = 1.0, model: str | None = None) -> dict:
        """Read the keyframes with a vision model and propose places and hazards."""
        path = require_map(id)
        try:
            record = annotate(path, ClaudeSpotter(model), stride_m=stride_m)
        except (OSError, ValueError, RuntimeError) as error:
            raise HTTPException(422, str(error).splitlines()) from error
        return {
            "keyframesRead": record["keyframesRead"],
            "landmarks": len(record["landmarks"]),
            "places": load_map(path)["places"],
        }

    @app.get("/maps/{id}/find")
    def find(id: str, q: str, top: int = Query(3, ge=1, le=10), verify: bool = True) -> dict:
        """Where in the venue is `q`? Free text: "a fire extinguisher", "Valio", "the red sofa".

        Printed text and captions from the landmark pass are matched first, then the images.
        With `verify` a vision model checks the image hits and tightens their boxes; without
        credentials for it on this host the hits come back unverified.
        """
        path = require_map(id)
        if search_name == "none" or not (path / "search.npz").exists():
            raise HTTPException(409, "This map has no search index")
        try:
            with lock:
                if id not in searches:
                    searches[id] = VenueSearch(path, search_embedder())
                search = searches[id]
            hits = search.answer(q, top, verifier() if verify else None)
        except (OSError, ValueError, RuntimeError) as error:
            raise HTTPException(422, str(error)) from error
        found = bool(hits) and (
            hits[0].how != "look" or hits[0].verified or hits[0].score >= FOUND_SCORE
        )
        return {"query": q, "found": found, "hits": [hit.as_dict() for hit in hits]}

    @app.get("/maps/{id}/objects")
    def objects(
        id: str,
        label: str | None = None,
        near_keyframe: int | None = Query(None, ge=0),
        top: int = Query(5, ge=1, le=50),
    ) -> dict:
        """The inventory: things with a `label`, nearest to the wearer's keyframe first."""
        path = require_map(id)
        keyframes = load_map(path)["keyframes"]
        if near_keyframe is not None and near_keyframe >= len(keyframes):
            raise HTTPException(422, "near_keyframe is outside the map")
        near = None if near_keyframe is None else keyframes[near_keyframe]["position"]
        return {"objects": nearest_objects(load_objects(path), label, near, top)}

    @app.post("/detect")
    async def detect(
        request: Request,
        labels: str = "person",
        threshold: float = Query(0.2, ge=0.02, le=0.95),
    ) -> dict:
        """Open-vocabulary detection on one live frame: `labels` is a comma-separated list.

        "Is the can in view, and where?" for the last metre: boxes are fractions of the frame.
        """
        image = _decode(await request.body())
        wanted = [label.strip() for label in labels.split(",") if label.strip()]
        try:
            with lock:
                finder = detector()
                finder.threshold, kept = threshold, finder.threshold
                try:
                    found = finder.detect(image, wanted)
                finally:
                    finder.threshold = kept
        except (OSError, ValueError, RuntimeError) as error:
            raise HTTPException(422, str(error)) from error
        return {
            "detections": [
                {"label": d.label, "score": round(d.score, 3), "box": [round(v, 3) for v in d.box]}
                for d in sorted(found, key=lambda item: -item.score)
            ]
        }

    @app.put("/maps/{id}/hazards")
    def hazards(id: str, body: Annotated[list[dict], Body()]) -> dict:
        """Set the hazard marks: [{keyframe, hazard}]. Stair marks make guidance say
        "Follow the stairs" there and keep routes from cutting across flights."""
        path = require_map(id)
        try:
            with lock:
                data = set_hazards(path, body)
                localizers.pop(id, None)
        except ValueError as error:
            raise HTTPException(422, str(error).splitlines()) from error
        return {"hazards": len(data["hazards"])}

    @app.put("/maps/{id}/landmarks")
    def landmarks(id: str, body: Annotated[dict, Body()]) -> dict:
        """The landmark pass's record (captions, printed text, landmarks) from where it ran.

        The pass needs Claude credentials, which the GPU box may not have; the text search
        here reads this file.
        """
        path = require_map(id)
        if not isinstance(body.get("frames"), list) or not isinstance(body.get("landmarks"), list):
            raise HTTPException(422, "Expected the landmarks.json of the landmark pass")
        with lock:
            (path / "landmarks.json").write_text(json.dumps(body))
            searches.pop(id, None)
            localizers.pop(id, None)
            storeys.pop(id, None)
        return {"frames": len(body["frames"]), "landmarks": len(body["landmarks"])}

    @app.post("/reach")
    async def reach(
        request: Request,
        label: str,
        threshold: float = Query(THING_SCORE, ge=0.02, le=0.95),
    ) -> dict:
        """The last half metre: where `label` is in this frame, for the hand when it is in view.

        Answers with a sentence ("Move your hand a little left."), the boxes, and dx, dy:
        how far right and how far down the thing is from the hand, or from the middle of
        the view when no hand is seen. Use a plain word for the thing ("can", not a brand).
        """
        image = _decode(await request.body())
        wanted = label.strip()
        if not wanted:
            raise HTTPException(422, "Expected a label")
        try:
            with lock:
                finder = detector()
                finder.threshold, kept = min(threshold, HAND_SCORE), finder.threshold
                try:
                    found = finder.detect(image, [wanted, "hand"])
                finally:
                    finder.threshold = kept
        except (OSError, ValueError, RuntimeError) as error:
            raise HTTPException(422, str(error)) from error
        things = sorted(
            (d for d in found if d.label == wanted and d.score >= threshold), key=lambda d: -d.score
        )
        hands = sorted((d for d in found if d.label == "hand"), key=lambda d: -d.score)
        answer = dict(
            describe(wanted, things[0].box if things else None, hands[0].box if hands else None)
        )
        answer["score"] = round(things[0].score, 3) if things else None
        return answer

    @app.post("/localize")
    async def localize(
        request: Request,
        map: str,
        t: float = Query(..., allow_inf_nan=False),
        yaw: float | None = Query(None, allow_inf_nan=False),
        to: str | None = None,
        to_keyframe: int | None = Query(None, ge=0),
    ) -> dict:
        """One live frame in, a Fix out.

        `yaw` is the head yaw from the glasses' IMU in radians: with it the Fix carries the
        head heading, steadied over the camera fixes. `to` (a place id) or `to_keyframe`
        (from /find) adds the next instruction to the answer.
        """
        path = require_map(map)
        image = _decode(await request.body())
        spoken: dict | None = None
        pose: Pose | None = None
        tracked: dict | None = None
        camera: dict | None = None
        blocked: float | None = None
        persons: list[dict] = []
        try:
            with lock:
                if map not in localizers:
                    embeddings, embedder = load_index(path)
                    localizers[map] = Localizer(load_map(path), embeddings, make_embedder(embedder))
                localizer = localizers[map]
                venue = localizer.map
                fix = localizer.locate(image, t)
                if fix is not None and refine:
                    # Where the wearer stands and where the head points, not just which
                    # keyframe looks alike. A match the map does not confirm is dropped and
                    # the next most similar places get the same test.
                    refiner().last_depth = None
                    tries = [(fix["keyframe"], fix["similarity"])]
                    tries += localizer.alternates(fix["keyframe"])
                    for candidate, similarity in tries:
                        pose = refiner().refine(venue, path, candidate, image)
                        if pose is not None:
                            localizer.accept(pose.keyframe)
                            fix["similarity"] = float(np.clip(similarity, 0, 1))
                            camera = {"position": pose.position, "rotation": pose.rotation}
                            break
                    depth = refiner().last_depth
                    if people and depth is not None:
                        seen = detector().detect(image, ["person"])
                        persons = person_distances(seen, depth)
                        blocked = nearest_person_ahead(seen, depth)
                    steady = tracks.setdefault(map, PoseFilter()).update(
                        None if pose is None else pose.position,
                        None if pose is None else pose.heading,
                        t,
                    )
                    if steady is None:
                        # Nothing confirmed now or lately: say lost instead of guessing.
                        fix = None
                    else:
                        positions = np.array([k["position"] for k in venue["keyframes"]])
                        nearest = int(
                            np.argmin(np.linalg.norm(positions - np.array(steady.position), axis=1))
                        )
                        fix["keyframe"] = nearest
                        fix["heading"] = steady.heading
                        tracked = {**asdict(steady), "keyframe": nearest}
                if fix is not None and yaw is not None:
                    tracker = headings.setdefault(map, HeadingTracker())
                    if not refine:
                        tracker.observe(yaw, venue["keyframes"][fix["keyframe"]]["heading"])
                    elif pose is not None:
                        tracker.observe(yaw, pose.heading)
                    fix["heading"] = tracker.heading(yaw) or fix["heading"]
                if fix is not None and (to is not None or to_keyframe is not None):
                    place = next((p for p in venue["places"] if p["id"] == to), None)
                    if to is not None and place is None:
                        raise HTTPException(404, f"No place {to} on this map")
                    goal = place["keyframe"] if place is not None else to_keyframe
                    if goal is None or goal >= len(venue["keyframes"]):
                        raise HTTPException(422, "to_keyframe is outside the map")
                    label = place["label"] if place is not None else "your destination"
                    if map not in storeys:
                        storeys[map] = assign_levels([k["position"][2] for k in venue["keyframes"]])
                    raw = guide(
                        venue, fix["keyframe"], fix["heading"], goal, label, levels=storeys[map]
                    )
                    if raw is not None:
                        raw = {**raw, "blockedMetres": blocked}
                        # One voice per map and goal: what to say now, and whether to say it.
                        voice = voices.get(map)
                        if voice is None or voice[0] != goal:
                            voice = voices[map] = (goal, Announcer())
                        spoken = voice[1].update(raw, t)
        except (OSError, ValueError, RuntimeError) as error:
            raise HTTPException(422, str(error)) from error
        forwarded = False
        if fix is not None and luotsi_url:
            try:
                async with httpx.AsyncClient(timeout=2.0) as client:
                    response = await client.post(luotsi_url.rstrip("/") + "/api/live/fix", json=fix)
                    response.raise_for_status()
                forwarded = True
            except httpx.HTTPError:
                pass
        return {
            "fix": fix,
            "pose": tracked,
            "camera": camera,
            "blockedMetres": blocked,
            "people": persons,
            "guidance": spoken,
            "forwarded": forwarded,
        }

    @app.post("/localize/reset")
    def reset(map: str) -> dict:
        require_map(map)
        with lock:
            if map in localizers:
                localizers[map].reset()
            headings.pop(map, None)
            tracks.pop(map, None)
            voices.pop(map, None)
        return {"ok": True}

    app.mount("/maps", StaticFiles(directory=str(maps_dir)), name="map-files")
    return app
