// Luotsi: records camera frames and IMU samples from the glasses as a dataset
// for mapping and visual-inertial training, in the EuRoC MAV layout that
// ORB-SLAM3, VINS-Fusion, OpenVINS, Kalibr and most SLAM tools read.
//
//   <session>/
//     cam0/video.mov              the glasses' own HEVC stream, not re-encoded
//     cam0/data/<t_ns>.jpg        one JPEG per frame
//     cam0/data.csv               #timestamp [ns],filename
//     imu0/data.csv               #timestamp [ns],w_x,w_y,w_z [rad/s],a_x,a_y,a_z [m/s^2]
//     mag0/data.csv               #timestamp [ns],m_x,m_y,m_z (magnetometer, if the glasses send it)
//     orientation0/data.csv       #timestamp [ns],q_w,q_x,q_y,q_z (fused attitude, if sent)
//     raw/cam0_times.csv          phone receive time, frame presentation time from the SDK
//     raw/imu0_times.csv          phone receive time, the glasses' own IMU timestamp, source
//     phone/steps.csv             phone pedometer: cumulative steps and distance
//     phone/barometer.csv         phone barometer: pressure and relative altitude (floor changes)
//     raw/video_frames.csv        phone receive time and SDK time of each frame given to video.mov
//     meta.json                   device, rates, image size, clock notes
//
// All timestamps in the EuRoC files are the phone's monotonic clock in ns at
// the moment the sample reached the app, so camera and IMU share one clock.
// That includes Bluetooth delay and jitter; the raw files keep the device
// timestamps for offline alignment.

import CoreMedia
import CoreMotion
import Foundation
import MWDATCore
import MWDATMotion
import UIKit

final class DatasetRecorder: @unchecked Sendable {
  static let shared = DatasetRecorder()

  private let lock = NSLock()
  private let queue = DispatchQueue(label: "luotsi.dataset", qos: .utility)
  private var active = false
  private var folder: URL?
  private var camCSV: FileHandle?
  private var camRaw: FileHandle?
  private var imuCSV: FileHandle?
  private var imuRaw: FileHandle?
  private var magCSV: FileHandle?
  private var oriCSV: FileHandle?
  private var frames = 0
  private var imuSamples = 0
  private var started = Date()
  private var imageSize = CGSize.zero
  private var motion: Motion?
  private var motionDrain: Task<Void, Never>?
  /// The session the motion capability is attached to. A capability can be
  /// added once per session; later recordings restart it instead.
  private weak var motionSession: DeviceSession?
  private var imuStatus = "not started"
  private var pendingWrites = 0
  /// Writes the compressed stream as it arrives (passthrough, no re-encode).
  private let rawVideo = VideoRecorder()
  private var videoRaw: FileHandle?
  private var stepsCSV: FileHandle?
  private var baroCSV: FileHandle?
  private let pedometer = CMPedometer()
  private let altimeter = CMAltimeter()
  private var phoneSensors: [String] = []
  private(set) var lastNote = ""

  var isActive: Bool {
    lock.lock()
    defer { lock.unlock() }
    return active
  }

  /// One line for the phone screen: what is being recorded.
  var summary: String {
    lock.lock()
    defer { lock.unlock() }
    guard active else { return lastNote }
    let seconds = Int(Date().timeIntervalSince(started))
    return "REC dataset \(seconds) s · \(frames) frames · \(imuSamples) IMU samples"
  }

  // MARK: - Start and stop

  @MainActor
  func toggle(session: DeviceSession?) {
    if isActive { stop() } else { start(session: session) }
  }

  @MainActor
  private func start(session: DeviceSession?) {
    let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
    let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    let folder = docs.appendingPathComponent("datasets/luotsi-\(stamp)", isDirectory: true)
    let fm = FileManager.default
    for sub in ["cam0/data", "imu0", "mag0", "orientation0", "raw", "phone"] {
      try? fm.createDirectory(at: folder.appendingPathComponent(sub), withIntermediateDirectories: true)
    }
    func open(_ path: String, header: String) -> FileHandle? {
      let url = folder.appendingPathComponent(path)
      fm.createFile(atPath: url.path, contents: Data((header + "\n").utf8))
      let handle = try? FileHandle(forWritingTo: url)
      _ = try? handle?.seekToEnd()
      return handle
    }
    lock.lock()
    self.folder = folder
    camCSV = open("cam0/data.csv", header: "#timestamp [ns],filename")
    camRaw = open("raw/cam0_times.csv", header: "#phone_receive [ns],sdk_presentation [ns],filename")
    imuCSV = open(
      "imu0/data.csv",
      header: "#timestamp [ns],w_RS_S_x [rad s^-1],w_RS_S_y [rad s^-1],w_RS_S_z [rad s^-1],"
        + "a_RS_S_x [m s^-2],a_RS_S_y [m s^-2],a_RS_S_z [m s^-2]")
    imuRaw = open("raw/imu0_times.csv", header: "#phone_receive [ns],glasses_timestamp [ns],source")
    videoRaw = open("raw/video_frames.csv", header: "#phone_receive [ns],sdk_presentation [ns]")
    stepsCSV = open("phone/steps.csv", header: "#timestamp [ns],steps_since_start,distance_since_start [m],cadence [steps/s]")
    baroCSV = open("phone/barometer.csv", header: "#timestamp [ns],pressure [kPa],relative_altitude [m]")
    magCSV = open("mag0/data.csv", header: "#timestamp [ns],m_x,m_y,m_z")
    oriCSV = open("orientation0/data.csv", header: "#timestamp [ns],q_w,q_x,q_y,q_z")
    frames = 0
    imuSamples = 0
    imageSize = .zero
    started = Date()
    active = true
    lock.unlock()
    startPhoneSensors()
    // No audio: the glasses microphone would switch them to call mode.
    rawVideo.prepareToStart(includeAudio: false, onGlassesAudioUnavailable: {})

    // The IMU stream is shared with the route guide and runs for the whole session.
    if let session { GlassesMotion.shared.attach(to: session) } else { note("no glasses session: video only") }
    RemoteLog.send("dataset: recording to \(folder.lastPathComponent)")
  }

  @MainActor
  private func stop() {
    lock.lock()
    active = false
    let folder = self.folder
    let summary = "\(frames) frames, \(imuSamples) IMU samples, \(Int(Date().timeIntervalSince(started))) s"
    let size = imageSize
    let duration = Date().timeIntervalSince(started)
    lock.unlock()

    pedometer.stopUpdates()
    altimeter.stopRelativeAltitudeUpdates()
    let phone = phoneSensors
    // Stopped, not removed: the next recording in this session restarts it.
    let imuStatus = GlassesMotion.shared.status

    Task.detached(priority: .utility) {
      // The video file first, so meta.json can say whether it was saved.
      var videoNote = "not recorded"
      if case .completed(let url) = await self.rawVideo.stopRecording(), let folder {
        let target = folder.appendingPathComponent("cam0/video.mov")
        try? FileManager.default.removeItem(at: target)
        do {
          try FileManager.default.moveItem(at: url, to: target)
          videoNote = "cam0/video.mov"
        } catch {
          videoNote = "could not be moved: \(error.localizedDescription)"
        }
      }
      self.queue.async {
        for handle in [
          self.camCSV, self.camRaw, self.imuCSV, self.imuRaw, self.magCSV, self.oriCSV, self.videoRaw,
          self.stepsCSV, self.baroCSV,
        ] {
          try? handle?.close()
        }
        guard let folder else { return }
        let meta: [String: Any] = [
          "format": "EuRoC MAV (ASL) layout",
          "source": "Meta AI glasses via Wearables Device Access Toolkit, recorded by Luotsi",
          "recorded_at": ISO8601DateFormatter().string(from: Date()),
          "duration_s": duration,
          "camera": [
            "frames": self.frames, "width": Int(size.width), "height": Int(size.height),
            "requested_fps": 15, "encoding": "JPEG quality 0.9, decoded from the glasses' HEVC stream",
          ],
          "video": [
            "file": videoNote,
            "encoding": "HEVC as sent by the glasses, not re-encoded; starts at the first keyframe; timestamps start at 0",
            "frame_times": "raw/video_frames.csv",
          ],
          "imu": [
            "samples": self.imuSamples, "requested_rate_hz": 60, "status": imuStatus,
            "note": "imu0 holds glasses samples only; raw/imu0_times.csv lists every sample with its source",
          ],
          "phone_sensors": [
            "recorded": phone,
            "note": "From the iPhone, not the glasses. Steps help bridge gaps between camera fixes; the barometer shows floor changes (about 3 to 4 m per floor).",
          ],
          "clock": "EuRoC files use the phone's monotonic clock (ns) at receipt; raw/ keeps SDK and glasses timestamps.",
          "calibration": "none: intrinsics and camera-IMU extrinsics must be estimated (e.g. Kalibr)",
        ]
        if let data = try? JSONSerialization.data(withJSONObject: meta, options: [.prettyPrinted, .sortedKeys]) {
          try? data.write(to: folder.appendingPathComponent("meta.json"))
        }
        RemoteLog.send("dataset: saved \(folder.lastPathComponent): \(summary), video \(videoNote)")
        self.note("saved \(folder.lastPathComponent): \(summary)")
      }
    }
  }

  /// The phone's pedometer and barometer, in the same clock as the rest.
  /// Their handlers run on background threads, so they are set up in a
  /// nonisolated function and do not inherit the main actor (which crashes).
  nonisolated private func startPhoneSensors() {
    var started: [String] = []
    if CMPedometer.isStepCountingAvailable() {
      started.append("steps")
      pedometer.startUpdates(from: Date()) { [weak self] data, _ in
        guard let self, let data else { return }
        let t = Self.nowNs()
        let line = "\(t),\(data.numberOfSteps),\(data.distance?.doubleValue ?? -1),\(data.currentCadence?.doubleValue ?? -1)\n"
        self.queue.async { self.stepsCSV?.write(Data(line.utf8)) }
      }
    }
    if CMAltimeter.isRelativeAltitudeAvailable() {
      started.append("barometer")
      altimeter.startRelativeAltitudeUpdates(to: OperationQueue()) { [weak self] data, _ in
        guard let self, let data else { return }
        let t = Self.nowNs()
        let line = "\(t),\(data.pressure.doubleValue),\(data.relativeAltitude.doubleValue)\n"
        self.queue.async { self.baroCSV?.write(Data(line.utf8)) }
      }
    }
    lock.lock()
    phoneSensors = started
    lock.unlock()
  }

  private func note(_ text: String) {
    lock.lock()
    lastNote = text
    lock.unlock()
  }

  // MARK: - IMU

  /// Called by GlassesMotion with every sample; kept only while recording.
  func imu(_ sample: MotionSample) {
    let receive = Self.nowNs()
    lock.lock()
    guard active else {
      lock.unlock()
      return
    }
    imuSamples += 1
    let imu = imuCSV, raw = imuRaw, mag = magCSV, ori = oriCSV
    lock.unlock()
    let source: String
    switch sample.source {
    case .glasses: source = "glasses"
    case .neuralBand: source = "neural_band"
    default: source = "unknown"
    }
    queue.async {
      raw?.write(Data("\(receive),\(sample.timestampNs),\(source)\n".utf8))
      // The wristband has its own IMU; keep it out of the head-motion files.
      guard source != "neural_band" else { return }
      if let g = sample.gyroscope, let a = sample.accelerometer {
        imu?.write(Data("\(receive),\(g.x),\(g.y),\(g.z),\(a.x),\(a.y),\(a.z)\n".utf8))
      }
      if let m = sample.magnetometer {
        mag?.write(Data("\(receive),\(m.x),\(m.y),\(m.z)\n".utf8))
      }
      if let q = sample.orientation {
        ori?.write(Data("\(receive),\(q.w),\(q.x),\(q.y),\(q.z)\n".utf8))
      }
    }
  }

  // MARK: - Camera

  /// Called from the camera stream with each compressed frame, before decoding.
  func rawFrame(_ sampleBuffer: CMSampleBuffer) {
    guard isActive else { return }
    rawVideo.appendVideoFrame(sampleBuffer)
    let receive = Self.nowNs()
    let pts = CMSampleBufferGetPresentationTimeStamp(sampleBuffer)
    let ptsNs = pts.isValid ? Int64(CMTimeGetSeconds(pts) * 1e9) : -1
    lock.lock()
    let handle = videoRaw
    lock.unlock()
    queue.async { handle?.write(Data("\(receive),\(ptsNs)\n".utf8)) }
  }

  /// Called from the camera stream for every decoded frame, off the main thread.
  func frame(_ image: UIImage, sampleBuffer: CMSampleBuffer) {
    let receive = Self.nowNs()
    let pts = CMSampleBufferGetPresentationTimeStamp(sampleBuffer)
    let ptsNs = pts.isValid ? Int64(CMTimeGetSeconds(pts) * 1e9) : -1
    lock.lock()
    guard active, let folder, pendingWrites < 30 else {
      lock.unlock()
      return
    }
    frames += 1
    pendingWrites += 1
    if imageSize == .zero { imageSize = CGSize(width: image.size.width * image.scale, height: image.size.height * image.scale) }
    let cam = camCSV, raw = camRaw
    lock.unlock()
    queue.async {
      let name = "\(receive).jpg"
      if let data = image.jpegData(compressionQuality: 0.9) {
        try? data.write(to: folder.appendingPathComponent("cam0/data/\(name)"))
        cam?.write(Data("\(receive),\(name)\n".utf8))
        raw?.write(Data("\(receive),\(ptsNs),\(name)\n".utf8))
      }
      self.lock.lock()
      self.pendingWrites -= 1
      self.lock.unlock()
    }
  }

  private static func nowNs() -> Int64 {
    Int64(clock_gettime_nsec_np(CLOCK_UPTIME_RAW))
  }
}
