// Fingertip: speech and short stereo pings through the glasses' speakers.

import AVFoundation

@MainActor
final class PingPlayer {
  /// One audio engine for the whole app: Luotsi's voice, the pings and the
  /// microphone. Two engines fought over the microphone (silent input, then
  /// "microphone did not start").
  static let shared = PingPlayer()

  let engine = AVAudioEngine()
  private let node = AVAudioPlayerNode()
  private let format = AVAudioFormat(standardFormatWithSampleRate: 44_100, channels: 1)!
  private let speech = AVSpeechSynthesizer()
  /// Speech is synthesized to buffers and played through our own engine, so
  /// it is part of the app's sound: the promo recording captures it, which it
  /// does not when the system speaks it directly.
  private let voice = AVAudioPlayerNode()
  private var buffers: [String: AVAudioPCMBuffer] = [:]

  private init() {
    engine.attach(node)
    engine.connect(node, to: engine.mainMixerNode, format: format)
    engine.attach(voice)
    engine.connect(voice, to: engine.mainMixerNode, format: format)
    Self.configureSession()
    _ = engine.inputNode  // create the input side before the first start
    // Everything Luotsi plays goes into the promo video as it is played.
    Self.installOutputTap(on: engine.mainMixerNode)
    NotificationCenter.default.addObserver(
      forName: .AVAudioEngineConfigurationChange, object: engine, queue: .main
    ) { _ in
      Task { @MainActor in
        // A route change (glasses connecting) stops the engine; start it again.
        if !PingPlayer.shared.engine.isRunning { try? PingPlayer.shared.engine.start() }
        RemoteLog.send("audio: route changed, engine \(PingPlayer.shared.engine.isRunning ? "running" : "stopped")")
      }
    }
  }

  nonisolated private static func installOutputTap(on mixer: AVAudioMixerNode) {
    mixer.installTap(onBus: 0, bufferSize: 2048, format: mixer.outputFormat(forBus: 0)) { buffer, when in
      PromoRecorder.shared.appendApp(buffer, at: when)
    }
  }

  /// One audio setup for the whole app, never switched: sound goes to the
  /// glasses in stereo over A2DP, and speech is recorded with the phone's own
  /// microphone. The glasses' microphone would need the hands-free profile,
  /// which the glasses treat as a phone call and which is mono.
  static func configureSession() {
    let session = AVAudioSession.sharedInstance()
    let wanted: AVAudioSession.CategoryOptions = [.allowBluetoothA2DP, .defaultToSpeaker]
    if session.category != .playAndRecord || session.categoryOptions != wanted {
      try? session.setCategory(.playAndRecord, mode: .default, options: wanted)
    }
    if let mic = session.availableInputs?.first(where: { $0.portType == .builtInMic }) {
      try? session.setPreferredInput(mic)
    }
    try? session.setActive(true)
  }

  func prepare() {
    Self.configureSession()
    if !engine.isRunning { try? engine.start() }
  }

  func say(_ text: String) {
    speech.stopSpeaking(at: .immediate)
    voice.stop()
    prepare()
    let utterance = AVSpeechUtterance(string: text)
    utterance.voice = AVSpeechSynthesisVoice(language: "en-US")
    utterance.rate = 0.52
    guard engine.isRunning else {
      speech.speak(utterance)  // fallback: let the system speak it
      return
    }
    voice.volume = 1
    voice.play()
    Self.synthesize(utterance, with: speech, into: voice, format: format)
  }

  /// Runs on the synthesizer's thread: converts each chunk to our format and
  /// queues it on the voice node, which is safe from any thread.
  nonisolated private static func synthesize(
    _ utterance: AVSpeechUtterance, with speech: AVSpeechSynthesizer,
    into voice: AVAudioPlayerNode, format: AVAudioFormat
  ) {
    var converter: AVAudioConverter?
    speech.write(utterance) { buffer in
      guard let pcm = buffer as? AVAudioPCMBuffer, pcm.frameLength > 0 else { return }
      if converter == nil || converter?.inputFormat != pcm.format {
        converter = AVAudioConverter(from: pcm.format, to: format)
      }
      guard let converter else { return }
      let ratio = format.sampleRate / pcm.format.sampleRate
      let capacity = AVAudioFrameCount(Double(pcm.frameLength) * ratio) + 1024
      guard let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: capacity) else { return }
      var fed = false
      var error: NSError?
      converter.convert(to: out, error: &error) { _, status in
        if fed {
          status.pointee = .noDataNow
          return nil
        }
        fed = true
        status.pointee = .haveData
        return pcm
      }
      if error == nil, out.frameLength > 0 { voice.scheduleBuffer(out, completionHandler: nil) }
    }
  }

  /// One soft ping. `pan` is -1 left to 1 right. Two notes mean straight ahead;
  /// a lower, duller note means the model was unsure.
  func ping(pan: Double, centered: Bool, unsure: Bool, volume: Float, frequency: Double? = nil) {
    prepare()
    guard engine.isRunning else { return }
    node.pan = Float(max(-1, min(1, pan)))
    node.volume = volume
    let base: Double = frequency ?? (unsure ? 440 : 660)
    node.scheduleBuffer(tone(base, twoNotes: centered), at: nil, options: .interrupts)
    if !node.isPlaying { node.play() }
  }

  func stop() {
    node.stop()
    voice.stop()
    speech.stopSpeaking(at: .immediate)
  }

  private func tone(_ frequency: Double, twoNotes: Bool) -> AVAudioPCMBuffer {
    let key = "\(frequency)-\(twoNotes)"
    if let cached = buffers[key] { return cached }
    let rate = format.sampleRate
    let note = Int(rate * 0.12)
    let count = twoNotes ? note * 2 : note
    let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count))!
    buffer.frameLength = AVAudioFrameCount(count)
    let samples = buffer.floatChannelData![0]
    for i in 0..<count {
      let inSecond = i >= note
      let t = Double(inSecond ? i - note : i) / rate
      let f = inSecond ? frequency * 1.5 : frequency
      let envelope = min(1, t / 0.01) * exp(-t * 30)
      samples[i] = Float(sin(2 * .pi * f * t) * envelope)
    }
    buffers[key] = buffer
    return buffer
  }
}
