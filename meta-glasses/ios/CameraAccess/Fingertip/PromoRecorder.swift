// Luotsi: records a promo video. The picture is what the glasses see, with the
// conversation in the bottom-right corner and the target marked; the sound is
// what Luotsi says and plays plus the wearer's voice from the phone's
// microphone. Saved to Photos when recording stops.

import AVFoundation
import Photos
import ReplayKit
import UIKit

final class PromoRecorder: @unchecked Sendable {
  static let shared = PromoRecorder()

  private let queue = DispatchQueue(label: "luotsi.promo")
  private let lock = NSLock()
  private var active = false
  private var writer: AVAssetWriter?
  private var video: AVAssetWriterInput?
  private var adaptor: AVAssetWriterInputPixelBufferAdaptor?
  private var appAudio: AVAssetWriterInput?
  private var micAudio: AVAssetWriterInput?
  private var sessionStarted = false
  private var lastVideoTime = CMTime.invalid
  private var url: URL?

  static let size = CGSize(width: 720, height: 1280)

  var isActive: Bool {
    lock.lock()
    defer { lock.unlock() }
    return active
  }

  func toggle() {
    if isActive { stop() } else { start() }
  }

  // MARK: - Start and stop

  private func start() {
    let url = FileManager.default.temporaryDirectory
      .appendingPathComponent("luotsi-\(Int(Date().timeIntervalSince1970)).mov")
    guard let writer = try? AVAssetWriter(outputURL: url, fileType: .mov) else {
      RemoteLog.send("promo: could not create the file")
      return
    }
    let video = AVAssetWriterInput(mediaType: .video, outputSettings: [
      AVVideoCodecKey: AVVideoCodecType.h264,
      AVVideoWidthKey: Int(Self.size.width),
      AVVideoHeightKey: Int(Self.size.height),
      // A high bit rate so the promo video stays sharp after upload.
      AVVideoCompressionPropertiesKey: [
        AVVideoAverageBitRateKey: 10_000_000,
        AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
      ],
    ])
    video.expectsMediaDataInRealTime = true
    let adaptor = AVAssetWriterInputPixelBufferAdaptor(
      assetWriterInput: video,
      sourcePixelBufferAttributes: [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
        kCVPixelBufferWidthKey as String: Int(Self.size.width),
        kCVPixelBufferHeightKey as String: Int(Self.size.height),
      ])
    func audioInput(channels: Int, rate: Double) -> AVAssetWriterInput {
      let input = AVAssetWriterInput(mediaType: .audio, outputSettings: [
        AVFormatIDKey: kAudioFormatMPEG4AAC,
        AVNumberOfChannelsKey: channels,
        AVSampleRateKey: rate,
        AVEncoderBitRateKey: 128_000,
      ])
      input.expectsMediaDataInRealTime = true
      return input
    }
    let appAudio = audioInput(channels: 2, rate: 48_000)
    let micAudio = audioInput(channels: 1, rate: 48_000)
    for input in [video, appAudio, micAudio] where writer.canAdd(input) { writer.add(input) }
    guard writer.startWriting() else {
      RemoteLog.send("promo: writer did not start: \(writer.error?.localizedDescription ?? "?")")
      return
    }

    queue.sync {
      self.writer = writer
      self.video = video
      self.adaptor = adaptor
      self.appAudio = appAudio
      self.micAudio = micAudio
      self.sessionStarted = false
      self.lastVideoTime = .invalid
      self.url = url
    }
    lock.lock()
    active = true
    lock.unlock()

    RemoteLog.send("promo: recording")
  }

  private func stop() {
    lock.lock()
    active = false
    lock.unlock()
    queue.async {
      guard let writer = self.writer, let url = self.url else { return }
      self.video?.markAsFinished()
      self.appAudio?.markAsFinished()
      self.micAudio?.markAsFinished()
      self.writer = nil
      writer.finishWriting {
        guard writer.status == .completed else {
          RemoteLog.send("promo: not saved: \(writer.error?.localizedDescription ?? "?")")
          return
        }
        Task { await PromoRecorder.mixAndSave(url) }
      }
    }
  }

  /// The file has two sound tracks, Luotsi and the phone microphone. Photos
  /// and most players play only one of them, and the hall noise on the
  /// microphone covered Luotsi's voice. This mixes them into one track with
  /// Luotsi on top, then saves to Photos.
  private static func mixAndSave(_ url: URL) async {
    let asset = AVURLAsset(url: url)
    let composition = AVMutableComposition()
    let mix = AVMutableAudioMix()
    var params: [AVMutableAudioMixInputParameters] = []
    do {
      for track in try await asset.loadTracks(withMediaType: .video) {
        let range = try await track.load(.timeRange)
        let target = composition.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid)
        try target?.insertTimeRange(range, of: track, at: range.start)
      }
      // Track order matches the writer: Luotsi's sound first, then the wearer's voice.
      for (index, track) in try await asset.loadTracks(withMediaType: .audio).enumerated() {
        let range = try await track.load(.timeRange)
        guard range.duration > .zero,
          let target = composition.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid)
        else { continue }
        try target.insertTimeRange(range, of: track, at: range.start)
        let p = AVMutableAudioMixInputParameters(track: target)
        p.setVolume(index == 0 ? 1.0 : 0.8, at: .zero)
        params.append(p)
      }
    } catch {
      RemoteLog.send("promo: mix failed, saving unmixed: \(error.localizedDescription)")
      save(url)
      return
    }
    mix.inputParameters = params
    let out = url.deletingPathExtension().appendingPathExtension("mixed.mov")
    try? FileManager.default.removeItem(at: out)
    guard let export = AVAssetExportSession(asset: composition, presetName: AVAssetExportPresetHighestQuality) else {
      save(url)
      return
    }
    export.audioMix = mix
    do {
      try await export.export(to: out, as: .mov)
      save(out)
    } catch {
      RemoteLog.send("promo: mix failed, saving unmixed: \(error.localizedDescription)")
      save(url)
    }
  }

  private static func save(_ url: URL) {
        PHPhotoLibrary.requestAuthorization(for: .addOnly) { status in
          guard status == .authorized || status == .limited else {
            RemoteLog.send("promo: no permission to save to Photos")
            return
          }
          PHPhotoLibrary.shared().performChanges({
            PHAssetChangeRequest.creationRequestForAssetFromVideo(atFileURL: url)
          }) { ok, error in
            RemoteLog.send(ok ? "promo: saved to Photos" : "promo: save failed: \(error?.localizedDescription ?? "?")")
          }
        }
  }

  // MARK: - Samples

  /// Luotsi's voice and pings, from a tap on the app's audio engine output.
  func appendApp(_ pcm: AVAudioPCMBuffer, at when: AVAudioTime) {
    // Output taps do not always carry a host time; then use "now".
    let host = when.isHostTimeValid ? when.hostTime : mach_absolute_time()
    guard isActive, let sample = Self.sampleBuffer(pcm, hostTime: host) else { return }
    queue.async { self.appendAudio(sample, mic: false) }
  }

  /// The wearer's voice, from the speech listener's microphone tap. Called on
  /// the audio thread while Luotsi is listening.
  func appendMic(_ pcm: AVAudioPCMBuffer, at when: AVAudioTime) {
    // Output taps do not always carry a host time; then use "now".
    let host = when.isHostTimeValid ? when.hostTime : mach_absolute_time()
    guard isActive, let sample = Self.sampleBuffer(pcm, hostTime: host) else { return }
    queue.async { self.appendAudio(sample, mic: true) }
  }

  nonisolated private static func sampleBuffer(_ pcm: AVAudioPCMBuffer, hostTime: UInt64) -> CMSampleBuffer? {
    var format: CMAudioFormatDescription?
    guard CMAudioFormatDescriptionCreate(
      allocator: nil, asbd: pcm.format.streamDescription, layoutSize: 0, layout: nil,
      magicCookieSize: 0, magicCookie: nil, extensions: nil, formatDescriptionOut: &format) == noErr,
      let format
    else { return nil }
    var timing = CMSampleTimingInfo(
      duration: CMTime(value: 1, timescale: CMTimeScale(pcm.format.sampleRate)),
      presentationTimeStamp: CMClockMakeHostTimeFromSystemUnits(hostTime),
      decodeTimeStamp: .invalid)
    var sample: CMSampleBuffer?
    guard CMSampleBufferCreate(
      allocator: nil, dataBuffer: nil, dataReady: false, makeDataReadyCallback: nil, refcon: nil,
      formatDescription: format, sampleCount: CMItemCount(pcm.frameLength),
      sampleTimingEntryCount: 1, sampleTimingArray: &timing, sampleSizeEntryCount: 0,
      sampleSizeArray: nil, sampleBufferOut: &sample) == noErr,
      let sample,
      CMSampleBufferSetDataBufferFromAudioBufferList(
        sample, blockBufferAllocator: nil, blockBufferMemoryAllocator: nil, flags: 0,
        bufferList: pcm.audioBufferList) == noErr
    else { return nil }
    return sample
  }

  private func appendAudio(_ buffer: CMSampleBuffer, mic: Bool) {
    guard sessionStarted, let input = mic ? micAudio : appAudio, input.isReadyForMoreMediaData else { return }
    input.append(buffer)
  }

  /// Draws one frame: the glasses picture, the target box and the conversation.
  /// Called on the main thread with each glasses frame.
  @MainActor
  func append(_ image: UIImage, transcript: [(fromUser: Bool, text: String)], target: Box?, quietFor: Double) {
    guard let pool = adaptor?.pixelBufferPool else { return }
    var pixelBuffer: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, pool, &pixelBuffer)
    guard let pixelBuffer else { return }
    CVPixelBufferLockBaseAddress(pixelBuffer, [])
    if let context = CGContext(
      data: CVPixelBufferGetBaseAddress(pixelBuffer),
      width: Int(Self.size.width), height: Int(Self.size.height), bitsPerComponent: 8,
      bytesPerRow: CVPixelBufferGetBytesPerRow(pixelBuffer),
      space: CGColorSpaceCreateDeviceRGB(),
      bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)
    {
      context.translateBy(x: 0, y: Self.size.height)
      context.scaleBy(x: 1, y: -1)
      UIGraphicsPushContext(context)
      Self.draw(image, transcript: Self.forVideo(transcript, quietFor: quietFor), target: target)
      UIGraphicsPopContext()
    }
    CVPixelBufferUnlockBaseAddress(pixelBuffer, [])

    let time = CMClockGetTime(CMClockGetHostTimeClock())
    queue.async {
      guard let writer = self.writer, let video = self.video, let adaptor = self.adaptor else { return }
      if !self.sessionStarted {
        writer.startSession(atSourceTime: time)
        self.sessionStarted = true
      }
      guard video.isReadyForMoreMediaData, !self.lastVideoTime.isValid || time > self.lastVideoTime else { return }
      if adaptor.append(pixelBuffer, withPresentationTime: time) { self.lastVideoTime = time }
    }
  }

  @MainActor
  /// What the video shows of the conversation: the last two lines that matter,
  /// and nothing once it has been quiet for five seconds.
  private static func forVideo(_ all: [(fromUser: Bool, text: String)], quietFor: Double) -> [(fromUser: Bool, text: String)] {
    guard quietFor < 5 else { return [] }
    let noise = ["did not catch", "didn't catch", "looking.", "hold still", "listening", "try again", "not reach the server",
      "connection dropped", "no picture", "could not read"]
    let kept = all.filter { line in !noise.contains { line.text.lowercased().contains($0) } }
    return Array(kept.suffix(2))
  }

  private static func draw(_ image: UIImage, transcript: [(fromUser: Bool, text: String)], target: Box?) {
    let canvas = CGRect(origin: .zero, size: size)
    UIColor.black.setFill()
    UIRectFill(canvas)

    // The glasses picture, filling the frame.
    let scale = max(size.width / image.size.width, size.height / image.size.height)
    let shown = CGSize(width: image.size.width * scale, height: image.size.height * scale)
    let origin = CGPoint(x: (size.width - shown.width) / 2, y: (size.height - shown.height) / 2)
    UIGraphicsGetCurrentContext()?.interpolationQuality = .high  // smoother upscaling of the glasses picture
    image.draw(in: CGRect(origin: origin, size: shown))

    // The thing Luotsi is guiding to.
    if let target {
      let rect = CGRect(
        x: origin.x + target.x * shown.width, y: origin.y + target.y * shown.height,
        width: target.w * shown.width, height: target.h * shown.height)
      let path = UIBezierPath(roundedRect: rect, cornerRadius: 10)
      path.lineWidth = 5
      UIColor(red: 0.35, green: 0.95, blue: 0.55, alpha: 1).setStroke()
      path.stroke()
    }

    // Top-left badge.
    let badge = CGRect(x: 28, y: 44, width: 196, height: 56)
    UIColor(white: 0, alpha: 0.55).setFill()
    UIBezierPath(roundedRect: badge, cornerRadius: 28).fill()
    UIColor(red: 1, green: 0.27, blue: 0.27, alpha: 1).setFill()
    UIBezierPath(ovalIn: CGRect(x: badge.minX + 22, y: badge.midY - 8, width: 16, height: 16)).fill()
    ("Luotsi" as NSString).draw(
      at: CGPoint(x: badge.minX + 52, y: badge.minY + 12),
      withAttributes: [.font: UIFont.systemFont(ofSize: 28, weight: .bold), .foregroundColor: UIColor.white])

    // Conversation, bottom right: the last few lines, newest at the bottom.
    let width: CGFloat = 400
    let right = size.width - 28
    var bottom = size.height - 48
    for line in transcript.reversed() {
      let speaker = line.fromUser ? "You" : "Luotsi"
      let body = NSAttributedString(string: line.text, attributes: [
        .font: UIFont.systemFont(ofSize: 20, weight: .medium), .foregroundColor: UIColor.white,
      ])
      let textBox = body.boundingRect(
        with: CGSize(width: width - 40, height: 400), options: [.usesLineFragmentOrigin], context: nil)
      let height = ceil(textBox.height) + 58
      let bubble = CGRect(x: right - width, y: bottom - height, width: width, height: height)
      (line.fromUser
        ? UIColor(red: 0.16, green: 0.42, blue: 0.95, alpha: 0.85)
        : UIColor(white: 0.08, alpha: 0.72)).setFill()
      UIBezierPath(roundedRect: bubble, cornerRadius: 22).fill()
      (speaker as NSString).draw(
        at: CGPoint(x: bubble.minX + 20, y: bubble.minY + 12),
        withAttributes: [
          .font: UIFont.systemFont(ofSize: 18, weight: .semibold),
          .foregroundColor: UIColor(white: 1, alpha: 0.75),
        ])
      body.draw(with: CGRect(x: bubble.minX + 20, y: bubble.minY + 40, width: width - 40, height: textBox.height + 4),
        options: [.usesLineFragmentOrigin], context: nil)
      bottom = bubble.minY - 12
      if bottom < size.height * 0.45 { break }
    }
  }
}
