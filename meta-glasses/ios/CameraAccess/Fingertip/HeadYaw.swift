// Luotsi: head yaw from the glasses' gyroscope and accelerometer.
//
// A port of `yaw_track` in luotsi/py/luotsi_world/imu.py. The glasses give angular rate and
// acceleration, but on the Ray-Ban Meta Gen 2 no fused orientation and no magnetometer.
// Yaw still falls out with no calibration: the accelerometer says where up is in the
// sensor's own axes, and the part of the angular rate around that axis is the rate of
// turning on the floor. Its integral is the yaw.
//
// The zero is arbitrary and the value drifts slowly. The server removes both: each camera
// fix recalibrates the yaw against the map. Send `yaw` with every frame.

import Foundation
import simd

struct HeadYawIntegrator: Sendable {
  /// Radians, counter-clockwise seen from above is positive. Starts at 0.
  private(set) var yaw: Double = 0

  /// Seconds over which the accelerometer pulls the up direction back. A fast head turn
  /// is carried by the gyro in between, so it does not smear the estimate.
  var gravitySeconds: Double = 1.0

  private var up: SIMD3<Double>?
  private var lastTimestamp: TimeInterval?

  /// Feed every IMU sample in order. `timestamp` in seconds (any clock that only moves
  /// forward, such as the sample's `timestampNs` / 1e9). `gyro` in rad/s and `accel` in
  /// m/s^2 including gravity, both in the sensor's own axes, as the SDK gives them.
  mutating func add(timestamp: TimeInterval, gyro: SIMD3<Double>, accel: SIMD3<Double>) {
    let strength = simd_length(accel)
    guard strength > 1e-6 else { return }
    let measured = accel / strength
    guard let previous = lastTimestamp, var direction = up else {
      // The first sample only says where up is.
      up = measured
      lastTimestamp = timestamp
      return
    }
    let dt = timestamp - previous
    lastTimestamp = timestamp
    // A gap (the stream stalled) or a clock that went back: start the up estimate again.
    guard dt > 0, dt < 0.5 else {
      up = measured
      return
    }
    // The sensor turns by `gyro`, so a direction fixed in the room turns by -gyro in it.
    direction -= simd_cross(gyro, direction) * dt
    let blend = min(dt / gravitySeconds, 1)
    direction = (1 - blend) * direction + blend * measured
    direction = simd_normalize(direction)
    up = direction
    yaw += simd_dot(gyro, direction) * dt
  }

  mutating func reset() {
    yaw = 0
    up = nil
    lastTimestamp = nil
  }
}
