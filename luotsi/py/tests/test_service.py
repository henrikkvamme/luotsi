import threading
from collections.abc import Callable
from pathlib import Path
from typing import ParamSpec, TypeVar
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from luotsi_world import service

P = ParamSpec("P")
R = TypeVar("R")


def notify_completion(function: Callable[P, R], completed: threading.Event) -> Callable[P, R]:
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return function(*args, **kwargs)
        finally:
            completed.set()

    return wrapped


def test_stream_build_places_and_localize(
    frames: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    completed = threading.Event()
    monkeypatch.setattr(service, "build_map", notify_completion(service.build_map, completed))
    forwarded: list[tuple[str, dict]] = []

    class ForwardClient:
        def __init__(self, timeout: float) -> None:
            assert timeout == 2.0

        async def __aenter__(self) -> "ForwardClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def post(self, url: str, json: dict) -> service.httpx.Response:
            forwarded.append((url, json))
            if len(forwarded) > 1:
                raise service.httpx.ConnectError("offline")
            return service.httpx.Response(200, request=service.httpx.Request("POST", url))

    monkeypatch.setattr(service.httpx, "AsyncClient", ForwardClient)
    maps = tmp_path / "maps"
    app = service.create_app(
        maps, tmp_path / "work", "synthetic", "tiny", "http://forward.invalid/"
    )
    with TestClient(app) as client:
        assert client.get("/health").json() == {
            "ok": True,
            "backend": "synthetic",
            "embedder": "tiny",
            "maps": [],
            "busy": False,
        }
        assert client.post("/walks/BAD/frames?t=0", content=b"bad").status_code == 422
        assert client.post("/walks/hall/frames?t=0", content=b"bad").status_code == 422
        assert client.post("/walks/empty/finish").status_code == 422
        for i, path in enumerate(sorted(frames.glob("*.jpg"))[::3]):
            response = client.post(
                f"/walks/hall/frames?t={i / 3}",
                content=path.read_bytes(),
                headers={"content-type": "image/jpeg"},
            )
            assert response.status_code == 200
        response = client.post("/walks/hall/finish?name=Hall")
        assert response.status_code == 202
        job = response.json()["job"]
        assert completed.wait(timeout=15), "Background map build did not finish"
        # The completion callback runs immediately before the worker updates job state.
        for _ in range(100):
            status = client.get(f"/jobs/{job}").json()
            if status["state"] in {"done", "failed"}:
                break
        assert status["state"] == "done", status
        assert status["progress"] == 1 and len(status["log"]) <= 30
        assert any("camera height" in line and "inlier ratio" in line for line in status["log"])
        assert any("crossing edges" in line for line in status["log"])
        assert any("Write: wrote" in line and "points" in line for line in status["log"])
        assert client.get("/maps/hall/cameras.json").json()["keyframes"][0] == {
            "id": 0,
            "fx": 0.75,
            "fy": 1.0,
        }
        data = client.get("/maps/hall/map.json").json()
        assert data["id"] == "hall"
        assert client.get("/maps/hall/cloud.ply").content.startswith(b"ply\n")
        assert client.get("/maps/hall/keyframes/0000.jpg").status_code == 200
        assert client.get("/maps").json()[0]["keyframes"] == len(data["keyframes"])
        places = [{"id": "stage", "label": "Stage", "keyframe": 1, "hazards": [], "signs": []}]
        assert client.put("/maps/hall/places", json=places).json()["places"] == places
        assert (
            client.put("/maps/hall/places", json=[{**places[0], "keyframe": 10000}]).status_code
            == 422
        )
        image = (maps / "hall/keyframes/0000.jpg").read_bytes()
        response = client.post("/localize?map=hall&t=100", content=image).json()
        assert response["fix"]["keyframe"] == 0
        assert response["fix"]["mapId"] == "hall" and response["forwarded"] is True
        assert forwarded[0][0] == "http://forward.invalid/api/live/fix"
        assert forwarded[0][1] == response["fix"]
        assert client.post("/localize?map=hall&t=101", content=image).json()["forwarded"] is False
        assert client.post("/localize/reset?map=hall").json() == {"ok": True}
        assert client.get("/health").json()["busy"] is False
        assert client.get("/jobs/absent").status_code == 404
        assert client.get("/maps/absent/map.json").status_code == 404
        assert client.get("/maps/BAD/map.json").status_code == 422
        assert client.get("/maps/BAD/cloud.ply").status_code == 422
        assert (
            client.post(
                "/maps?id=BAD", files={"video": ("test.avi", b"x", "video/avi")}
            ).status_code
            == 422
        )


def test_job_callbacks_remain_bound_to_their_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build = Mock(return_value=None)
    monkeypatch.setattr(service, "build_map", build)
    app = service.create_app(tmp_path / "maps", tmp_path / "work", "synthetic", "none", None)
    with TestClient(app) as client:
        jobs = [
            client.post(f"/maps?id={map_id}", files={"video": ("walk.avi", b"test")}).json()["job"]
            for map_id in ("first", "second")
        ]
        for _ in range(100):
            states = [client.get(f"/jobs/{job}").json() for job in jobs]
            if all(state["state"] == "done" for state in states):
                break
        assert all(state["state"] == "done" for state in states)
        first_callbacks = build.call_args_list[0].kwargs
        first_callbacks["on_stage"]("retained callback", 0.25)
        first_callbacks["log"]("A retained message for the first job.")
        first = client.get(f"/jobs/{jobs[0]}").json()
        assert first["stage"] == "retained callback" and first["progress"] == 0.25
        assert first["log"][-1] == "A retained message for the first job."
        assert client.get(f"/jobs/{jobs[1]}").json() == states[1]
        for i in range(35):
            first_callbacks["log"](f"Message {i}.")
        assert len(client.get(f"/jobs/{jobs[0]}").json()["log"]) == 30


def test_video_failed_job(tmp_path: Path) -> None:
    app = service.create_app(tmp_path / "maps", tmp_path / "work", "synthetic", "none", None)
    with TestClient(app) as client:
        response = client.post(
            "/maps?id=bad-video", files={"video": ("bad.avi", b"invalid", "video/avi")}
        )
        assert response.status_code == 202
        job = response.json()["job"]
        for _ in range(200):
            status = client.get(f"/jobs/{job}").json()
            if status["state"] == "failed":
                break
        assert status["state"] == "failed"
        assert "Cannot read video" in status["error"]
