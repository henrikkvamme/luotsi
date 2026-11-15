"""Yaw from a simulated tilted IMU on a turning head."""

import numpy as np
import pytest

from luotsi_world.imu import yaw_track


def rotation(axis: np.ndarray, angle: float) -> np.ndarray:
    axis = axis / np.linalg.norm(axis)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * k @ k


def simulate(mount: np.ndarray, yaw: np.ndarray, times: np.ndarray, bias: float = 0.0):
    """Sensor readings for a head that only turns on the floor. `mount` is sensor-to-head."""
    up_world = np.array([0.0, 0.0, 1.0])
    rate = np.gradient(yaw, times)
    gyro = np.array([mount.T @ (up_world * r) for r in rate]) + bias
    # Up is the turning axis, so it stays fixed in the head and in the sensor.
    accel = np.tile(mount.T @ (9.81 * up_world), (len(times), 1))
    return gyro, accel


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_yaw_does_not_depend_on_how_the_sensor_is_mounted(seed: int):
    rng = np.random.default_rng(seed)
    mount = rotation(rng.normal(size=3), rng.uniform(0, np.pi))
    times = np.arange(0, 14, 1 / 60)
    truth = 1.2 * np.sin(times * 0.9) + 0.1 * times
    gyro, accel = simulate(mount, truth, times)
    accel += rng.normal(0, 0.3, accel.shape)
    assert np.abs(yaw_track(times, gyro, accel) - (truth - truth[0])).max() < 0.05


def test_gyro_bias_shows_as_slow_drift_only():
    times = np.arange(0, 10, 1 / 60)
    truth = np.zeros_like(times)
    gyro, accel = simulate(np.eye(3), truth, times, bias=0.01)
    drift = yaw_track(times, gyro, accel)[-1]
    assert 0.05 < abs(drift) < 0.15


def test_mounting_and_up_are_recovered_from_a_simulated_walk():
    from luotsi_world.imu import camera_from_imu, rotation_from_vector, up_in_world

    rng = np.random.default_rng(3)
    # The IMU sits a quarter turn off the camera, as in the glasses.
    mounting = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    world_up = np.array([0.2, -0.9, 0.1])
    world_up /= np.linalg.norm(world_up)
    imu_times = np.arange(0, 40, 1 / 60)
    rates = np.cumsum(rng.normal(0, 0.05, (len(imu_times), 3)), axis=0)
    rates -= rates.mean(axis=0)
    poses = [rotation(rng.normal(size=3), 0.7)]
    for rate in rates[:-1]:
        # `rate` is the camera's turn in camera axes; the gyro sees it in its own.
        poses.append(poses[-1] @ rotation_from_vector(rate / 60))
    gyro = rates @ mounting
    accel = np.array([9.81 * (mounting.T @ pose.T @ world_up) for pose in poses])
    accel += rng.normal(0, 0.2, accel.shape)
    frames = np.arange(0, len(imu_times), 20)
    c2w = np.tile(np.eye(4), (len(frames), 1, 1))
    c2w[:, :3, :3] = np.array(poses)[frames]
    found, pairs = camera_from_imu(c2w, imu_times[frames], imu_times, gyro)
    assert pairs > 50
    assert np.allclose(found, mounting)
    up, spread = up_in_world(c2w, imu_times[frames], imu_times, accel, found)
    assert np.degrees(np.arccos(np.clip(up @ world_up, -1, 1))) < 2.0
    assert spread < 10.0
