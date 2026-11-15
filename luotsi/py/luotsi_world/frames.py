"""Frame sampling; timestamps are seconds from the recording start."""

from pathlib import Path

import cv2
import numpy as np


def resize(image: np.ndarray, max_side: int) -> np.ndarray:
    """Shrink an image without changing its aspect ratio."""
    h, w = image.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    return cv2.resize(image, (max(1, round(w * scale)), max(1, round(h * scale))))


def extract_frames(
    video: Path, out_dir: Path, fps: float = 3.0, max_side: int = 960
) -> tuple[list[Path], np.ndarray]:
    """Keep the sharpest decoded frame per 1/fps-second window."""
    if fps <= 0 or max_side <= 0:
        raise ValueError("fps and max_side must be positive")
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video))
    paths: list[Path] = []
    times: list[float] = []
    best: tuple[float, float, np.ndarray] | None = None
    window = -1
    rate = cap.get(cv2.CAP_PROP_FPS)
    if not cap.isOpened() or not np.isfinite(rate) or rate <= 0:
        cap.release()
        raise ValueError(f"Cannot read video or its frame rate: {video}")

    def save() -> None:
        if best is not None:
            path = out_dir / f"{len(paths):06d}.jpg"
            if not cv2.imwrite(
                str(path), resize(best[2], max_side), [cv2.IMWRITE_JPEG_QUALITY, 92]
            ):
                raise ValueError(f"Cannot write {path}")
            paths.append(path)
            times.append(best[1])

    try:
        index = 0
        last_time = -1.0
        first_time: float | None = None
        while True:
            ok, image = cap.read()
            if not ok:
                break
            timestamp = float(cap.get(cv2.CAP_PROP_POS_MSEC)) / 1000
            if first_time is None:
                first_time = timestamp if np.isfinite(timestamp) else 0.0
            t = timestamp - first_time
            if not np.isfinite(t) or t <= last_time:
                t = max(index / rate, last_time + 1 / rate)
            last_time = t
            index += 1
            current = int(np.floor(t * fps + 1e-9))
            if current != window:
                save()
                best = None
                window = current
            grey = cv2.cvtColor(resize(image, 320), cv2.COLOR_BGR2GRAY)
            score = float(cv2.Laplacian(grey, cv2.CV_64F).var())
            if best is None or score > best[0]:
                best = (score, t, image)
        save()
    finally:
        cap.release()
    if not paths:
        raise ValueError(f"No frames in {video}")
    return paths, np.asarray(times, dtype=np.float64)


def sharpness(path: Path) -> float:
    """Variance of the Laplacian on a 320 px grey copy: higher is sharper."""
    grey = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if grey is None:
        return 0.0
    return float(cv2.Laplacian(resize(grey, 320), cv2.CV_64F).var())


def thin(paths: list[Path], times: np.ndarray, fps: float) -> tuple[list[Path], np.ndarray]:
    """Keep the sharpest frame of each 1 / fps window. Glasses frames blur on each head turn."""
    if len(paths) < 2 or (times[-1] - times[0]) / (len(paths) - 1) >= 0.75 / fps:
        return paths, times
    window = np.floor((times - times[0]) * fps).astype(int)
    keep: list[int] = []
    for value in np.unique(window):
        members = np.flatnonzero(window == value)
        keep.append(int(members[np.argmax([sharpness(paths[index]) for index in members])]))
    return [paths[index] for index in keep], times[keep]


def list_euroc(dataset_dir: Path) -> tuple[list[Path], np.ndarray]:
    """Frames of a EuRoC (ASL) recording: cam0/data.csv with `timestamp [ns],filename` rows.

    This is what the Luotsi iOS app records from the glasses. Times are seconds since the
    first frame; `imu.read_euroc_imu` uses the same zero.
    """
    rows = [
        line.split(",")
        for line in (dataset_dir / "cam0" / "data.csv").read_text().splitlines()
        if line and not line.startswith("#")
    ]
    if not rows:
        raise ValueError(f"No frames listed in {dataset_dir}/cam0/data.csv")
    rows.sort(key=lambda row: int(row[0]))
    stamps = np.array([int(row[0]) for row in rows], dtype=np.int64)
    paths = [dataset_dir / "cam0" / "data" / row[1].strip() for row in rows]
    return paths, (stamps - stamps[0]) / 1e9


def join_recordings(recordings: list[Path], out_dir: Path) -> Path:
    """Several EuRoC recordings of one venue as one: links to the frames, one merged data.csv.

    The recordings share the phone's monotonic clock, so sorting by timestamp puts the
    walks one after the other, with the real gap between them.
    """
    data = out_dir / "cam0" / "data"
    data.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[int, str]] = []
    for recording in recordings:
        for line in (recording / "cam0" / "data.csv").read_text().splitlines():
            if not line or line.startswith("#"):
                continue
            stamp, name = line.split(",")[:2]
            link = data / name.strip()
            if not link.exists():
                link.symlink_to((recording / "cam0" / "data" / name.strip()).resolve())
            rows.append((int(stamp), name.strip()))
    lines = ["#timestamp [ns],filename", *(f"{stamp},{name}" for stamp, name in sorted(rows))]
    (out_dir / "cam0" / "data.csv").write_text("\n".join(lines) + "\n")
    # The IMU samples too: same clock, so the files simply follow each other.
    samples: list[str] = []
    for recording in recordings:
        source = recording / "imu0" / "data.csv"
        if source.exists():
            samples += [
                line
                for line in source.read_text().splitlines()
                if line and not line.startswith("#")
            ]
    if samples:
        (out_dir / "imu0").mkdir(exist_ok=True)
        samples.sort(key=lambda line: int(line.split(",")[0]))
        (out_dir / "imu0" / "data.csv").write_text(
            "#timestamp [ns],gyro,accel\n" + "\n".join(samples) + "\n"
        )
    return out_dir


def list_frames(frames_dir: Path, fps: float) -> tuple[list[Path], np.ndarray]:
    """List images in name order, with supplied or index/fps times in seconds.

    A EuRoC recording (a directory with cam0/data.csv) is read with its own timestamps and
    thinned to the sharpest frame per 1 / fps window.
    """
    if fps <= 0:
        raise ValueError("fps must be positive")
    if (frames_dir / "cam0" / "data.csv").exists():
        return thin(*list_euroc(frames_dir), fps)
    paths = sorted(
        p
        for p in frames_dir.iterdir()
        if p.suffix.lower() in {".jpg", ".jpeg", ".png"} and p.is_file()
    )
    if not paths:
        raise ValueError(f"No images in {frames_dir}")
    timing = frames_dir / "times.txt"
    times = np.asarray(
        [float(s) for s in timing.read_text().splitlines()]
        if timing.exists()
        else np.arange(len(paths)) / fps,
        dtype=np.float64,
    )
    if times.shape != (len(paths),) or not np.isfinite(times).all() or np.any(np.diff(times) < 0):
        raise ValueError("times.txt must contain one finite, chronological time per image")
    return paths, times
