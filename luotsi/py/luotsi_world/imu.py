"""Head yaw from the glasses' gyroscope and accelerometer, with no calibration.

The glasses give angular rate and acceleration but, on the pairs we tried, no fused
orientation and no magnetometer. Yaw still falls out without knowing how the sensor sits
in the frame: the accelerometer says where up is in the sensor's own axes, and the part
of the angular rate around that axis is the rate of turning on the floor. Its integral is
the yaw, with an unknown zero and a slow drift. `heading.HeadingTracker` removes both
with the camera fixes.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np


def read_euroc_imu(dataset_dir: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """imu0/data.csv of a EuRoC recording: times (s since the first camera frame), gyro, accel.

    Gyro is rad/s and accel is m/s^2 including gravity, both (n, 3) in sensor axes.
    """
    with warnings.catch_warnings():
        # A recording without IMU samples has only the header line.
        warnings.simplefilter("ignore")
        rows = np.loadtxt(dataset_dir / "imu0" / "data.csv", delimiter=",", skiprows=1, ndmin=2)
    if rows.size == 0:
        return np.zeros(0), np.zeros((0, 3)), np.zeros((0, 3))
    first = (dataset_dir / "cam0" / "data.csv").read_text().splitlines()
    zero = min(int(line.split(",")[0]) for line in first if line and not line.startswith("#"))
    return (rows[:, 0] - zero) / 1e9, rows[:, 1:4], rows[:, 4:7]


def yaw_track(
    times: np.ndarray, gyro: np.ndarray, accel: np.ndarray, gravity_s: float = 1.0
) -> np.ndarray:
    """Yaw at each sample, radians, counter-clockwise seen from above, starting at 0.

    At rest the accelerometer reads the push of the floor, which points up. That reading is
    low-passed over `gravity_s` seconds, carried along with the gyro in between so a fast
    head turn does not smear it, and the angular rate around it is integrated.
    """
    up = accel[0] / np.linalg.norm(accel[0])
    yaw = np.zeros(len(times))
    for index in range(1, len(times)):
        dt = float(times[index] - times[index - 1])
        rate = gyro[index]
        # The sensor turns by `rate`, so a direction fixed in the room turns by -rate in it.
        up = up - np.cross(rate, up) * dt
        measured = accel[index] / max(float(np.linalg.norm(accel[index])), 1e-9)
        blend = min(dt / gravity_s, 1.0)
        up = (1 - blend) * up + blend * measured
        up /= np.linalg.norm(up)
        yaw[index] = yaw[index - 1] + float(rate @ up) * dt
    return yaw


def rotation_vector(rotation: np.ndarray) -> np.ndarray:
    """Axis times angle of a rotation matrix (angles under pi)."""
    angle = float(np.arccos(np.clip((np.trace(rotation) - 1) / 2, -1.0, 1.0)))
    if angle < 1e-8:
        return np.zeros(3)
    axis = np.array(
        [
            rotation[2, 1] - rotation[1, 2],
            rotation[0, 2] - rotation[2, 0],
            rotation[1, 0] - rotation[0, 1],
        ]
    )
    return angle / (2 * np.sin(angle)) * axis


def rotation_from_vector(vector: np.ndarray) -> np.ndarray:
    angle = float(np.linalg.norm(vector))
    if angle < 1e-12:
        return np.eye(3)
    k = vector / angle
    cross = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + np.sin(angle) * cross + (1 - np.cos(angle)) * cross @ cross


def camera_from_imu(
    c2w: np.ndarray, frame_times: np.ndarray, imu_times: np.ndarray, gyro: np.ndarray
) -> tuple[np.ndarray, int]:
    """How the IMU sits against the camera: the rotation from IMU axes to camera axes.

    Nobody calibrated the glasses, but the walk does it. Between two frames the camera
    turned by some rotation (from the reconstruction) and the gyro measured the same turn
    in its own axes. Over a few hundred frame pairs the one rotation that maps the gyro's
    turns onto the camera's is well determined (Kabsch on the rotation vectors).

    The sensor is mounted square to the camera, so an answer within 15 degrees of a quarter
    turn arrangement is snapped to it: that removes the noise of loose time stamps.
    Returns the rotation and the number of frame pairs used.
    """
    camera_turns: list[np.ndarray] = []
    imu_turns: list[np.ndarray] = []
    for index in range(len(frame_times) - 1):
        start, end = float(frame_times[index]), float(frame_times[index + 1])
        if end - start > 1.0:
            continue
        inside = np.flatnonzero((imu_times >= start) & (imu_times < end))
        if len(inside) < 5:
            continue
        turned = np.eye(3)
        for sample in inside.tolist():
            later = (
                imu_times[sample + 1] if sample + 1 < len(imu_times) else imu_times[sample] + 1 / 60
            )
            turned = turned @ rotation_from_vector(gyro[sample] * float(later - imu_times[sample]))
        measured = rotation_vector(turned)
        if np.linalg.norm(measured) < 0.05:
            continue
        camera_turns.append(rotation_vector(c2w[index, :3, :3].T @ c2w[index + 1, :3, :3]))
        imu_turns.append(measured)
    if len(camera_turns) < 20:
        raise ValueError("Too few frame pairs with IMU samples and a turn to calibrate against")
    a, b = np.array(camera_turns), np.array(imu_turns)
    u, _, vt = np.linalg.svd(b.T @ a)
    fitted = vt.T @ np.diag([1.0, 1.0, np.linalg.det(vt.T @ u.T)]) @ u.T
    # The nearest arrangement of axes at right angles: the largest entry of each row.
    square = np.zeros((3, 3))
    for row in range(3):
        column = int(np.argmax(np.abs(fitted[row])))
        square[row, column] = 1.0 if fitted[row, column] > 0 else -1.0
    is_rotation = abs(np.linalg.det(square) - 1.0) < 1e-6
    angle = np.degrees(np.arccos(np.clip((np.trace(square.T @ fitted) - 1) / 2, -1.0, 1.0)))
    return (square if is_rotation and angle < 15.0 else fitted), len(camera_turns)


def up_in_world(
    c2w: np.ndarray,
    frame_times: np.ndarray,
    imu_times: np.ndarray,
    accel: np.ndarray,
    mounting: np.ndarray,
    window_s: float = 0.5,
) -> tuple[np.ndarray, float]:
    """The up direction in the reconstruction's world frame, and its spread in degrees.

    At each frame the accelerometer, averaged over a second, points up in IMU axes;
    `mounting` takes it to camera axes and the frame's pose to the world. The frames vote:
    the mean direction is the answer and the median angle from it says how well they agree.
    """
    votes: list[np.ndarray] = []
    for index, t in enumerate(frame_times):
        near = (imu_times > t - window_s) & (imu_times < t + window_s)
        if int(near.sum()) < 10:
            continue
        push = accel[near].mean(axis=0)
        votes.append(c2w[index, :3, :3] @ (mounting @ (push / np.linalg.norm(push))))
    if len(votes) < 10:
        raise ValueError("Too few frames with IMU samples around them")
    stacked = np.array(votes)
    up = stacked.mean(axis=0)
    up /= np.linalg.norm(up)
    spread = np.degrees(np.arccos(np.clip(stacked @ up, -1.0, 1.0)))
    return up, float(np.median(spread))


def read_walk_imu(frames_dir: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """IMU samples of a walk, in seconds since its first frame: a EuRoC recording's
    imu0/data.csv, or the imu.csv the upload tool sends along with streamed frames."""
    if (frames_dir / "imu0" / "data.csv").exists() and (frames_dir / "cam0" / "data.csv").exists():
        times, gyro, accel = read_euroc_imu(frames_dir)
    elif (frames_dir / "imu.csv").exists():
        rows = np.loadtxt(frames_dir / "imu.csv", delimiter=",", ndmin=2)
        if rows.shape[1] != 7:
            return None
        times, gyro, accel = rows[:, 0], rows[:, 1:4], rows[:, 4:7]
    else:
        return None
    if len(times) < 100:
        return None
    order = np.argsort(times)
    return times[order], gyro[order], accel[order]


def compare_with_camera(dataset_dir: Path, poses_file: Path) -> dict:
    """IMU yaw against the camera heading of a reconstruction of the same recording.

    Says which way the IMU yaw turns (`sign` for HeadingTracker), how closely the two
    agree once the zero is removed, and how fast the IMU yaw drifts away.
    """
    times, gyro, accel = read_euroc_imu(dataset_dir)
    yaw = yaw_track(times, gyro, accel)
    with np.load(poses_file) as saved:
        forward = saved["c2w"][:, :2, 2]
        frame_times = saved["times"]
    camera = np.unwrap(np.arctan2(forward[:, 1], forward[:, 0]))
    at_frames = np.interp(frame_times, times, yaw)
    result: dict = {"frames": len(frame_times), "seconds": round(float(frame_times[-1]), 1)}
    best: tuple[float, float] | None = None
    for sign in (1.0, -1.0):
        # Camera heading = sign * yaw + offset + drift * t, by least squares.
        design = np.column_stack([np.ones_like(frame_times), frame_times])
        fit, *_ = np.linalg.lstsq(design, camera - sign * at_frames, rcond=None)
        rms = float(np.sqrt(np.mean((camera - sign * at_frames - design @ fit) ** 2)))
        if best is None or rms < best[1]:
            best = (sign, rms)
            result.update(
                sign=sign,
                rmsDegrees=round(float(np.degrees(rms)), 1),
                driftDegreesPerMinute=round(float(np.degrees(fit[1]) * 60), 1),
                cameraTurnDegrees=round(float(np.degrees(np.ptp(camera))), 0),
                imuTurnDegrees=round(float(np.degrees(np.ptp(at_frames))), 0),
            )
    return result


if __name__ == "__main__":
    import json
    import sys

    print(json.dumps(compare_with_camera(Path(sys.argv[1]), Path(sys.argv[2])), indent=1))
