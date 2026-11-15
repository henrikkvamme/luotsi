// Luotsi: one IMU stream from the glasses for the whole session, shared by the
// dataset recorder and the route guide. The SDK allows the motion capability
// to be added once per session, so it is attached once and kept running.

import Foundation
import MWDATCore
import MWDATMotion
import simd

final class GlassesMotion: @unchecked Sendable {
  static let shared = GlassesMotion()

  private let lock = NSLock()
  private var motion: Motion?
  private var drain: Task<Void, Never>?
  private weak var session: DeviceSession?
  private var up = SIMD3<Float>(-1, 0, 0)  // low-passed gravity direction, starts at the Gen 2 rest reading
  private var lastTimestampNs: Int64 = 0
  private var heading: Double = 0  // radians, counter-clockwise (left) positive
  private(set) var status = "not attached"

  /// Integrated turn around the vertical axis since the session started, in
  /// degrees. Left turns add, right turns subtract.
  var headingDegrees: Double {
    lock.lock()
    defer { lock.unlock() }
    return heading * 180 / .pi
  }

  var isRunning: Bool {
    lock.lock()
    defer { lock.unlock() }
    return motion != nil
  }

  @MainActor
  func attach(to session: DeviceSession) {
    lock.lock()
    let same = motion != nil && self.session === session
    lock.unlock()
    if same {
      motion?.start()
      return
    }
    drain?.cancel()
    let attached: Motion?
    do {
      attached = try session.addMotion(configuration: MotionConfiguration(samplingRate: .hz60))
    } catch {
      setStatus("would not attach: \(error.localizedDescription)")
      return
    }
    guard let attached else {
      setStatus("these glasses report no IMU")
      return
    }
    lock.lock()
    motion = attached
    self.session = session
    heading = 0
    lastTimestampNs = 0
    lock.unlock()
    drain = Self.drain(attached, into: self)
    attached.start()
    setStatus("running at 60 Hz")
  }

  func detach() {
    lock.lock()
    motion?.stop()
    motion = nil
    session = nil
    lock.unlock()
    drain?.cancel()
    drain = nil
    setStatus("not attached")
  }

  private func setStatus(_ text: String) {
    lock.lock()
    status = text
    lock.unlock()
    RemoteLog.send("imu: \(text)")
  }

  nonisolated private static func drain(_ motion: Motion, into hub: GlassesMotion) -> Task<Void, Never> {
    Task.detached(priority: .userInitiated) {
      for await sample in motion.samples {
        hub.receive(sample)
      }
    }
  }

  private func receive(_ sample: MotionSample) {
    DatasetRecorder.shared.imu(sample)
    guard sample.source != .neuralBand else { return }
    lock.lock()
    defer { lock.unlock() }
    if let a = sample.accelerometer {
      // At rest the accelerometer reads +g along "up".
      let v = SIMD3<Float>(a.x, a.y, a.z)
      let n = simd_length(v)
      if n > 5, n < 15 { up = simd_normalize(up * 0.98 + (v / n) * 0.02) }
    }
    if let g = sample.gyroscope, lastTimestampNs > 0 {
      let dt = Double(sample.timestampNs - lastTimestampNs) / 1e9
      if dt > 0, dt < 0.2 {
        // Rotation about "up": positive is counter-clockwise seen from above, a left turn.
        let rate = Double(simd_dot(SIMD3<Float>(g.x, g.y, g.z), up))
        heading += rate * dt
      }
    }
    lastTimestampNs = sample.timestampNs
  }
}
