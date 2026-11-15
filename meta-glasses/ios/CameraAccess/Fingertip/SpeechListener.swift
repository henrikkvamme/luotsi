// Luotsi: turns one spoken request into text, using the glasses' microphone.

import AVFoundation
import Speech

@MainActor
final class SpeechListener {
  private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
  /// The app's single audio engine; its input node is the phone's microphone.
  private var engine: AVAudioEngine { PingPlayer.shared.engine }
  private var task: SFSpeechRecognitionTask?
  private var request: SFSpeechAudioBufferRecognitionRequest?
  private var silence: Task<Void, Never>?
  private var heard = ""
  private var onDone: ((String?) -> Void)?
  private var onPartial: ((String) -> Void)?
  private(set) var isListening = false

  /// Listens until the speaker pauses for a moment, or for 8 seconds at most.
  /// `onDone` gets the text, or nil if nothing was heard or permission is missing.
  func listen(
    firstWordTimeout: Double = 8,
    contextual: [String] = [],
    onPartial: @escaping (String) -> Void, onDone: @escaping (String?) -> Void
  ) async {
    guard !isListening else { return }
    guard await Self.permitted(), let recognizer, recognizer.isAvailable else {
      RemoteLog.send("speech: no permission or recognizer unavailable")
      onDone(nil)
      return
    }

    // Uses the phone's microphone; see PingPlayer.configureSession for why.
    PingPlayer.shared.prepare()

    let request = SFSpeechAudioBufferRecognitionRequest()
    request.shouldReportPartialResults = true
    // On-device recognition is not forced: on a phone set to another language
    // the English model may be missing, and the request then fails at once.
    request.requiresOnDeviceRecognition = false
    request.contextualStrings = contextual
    self.request = request
    self.onDone = onDone
    self.onPartial = onPartial
    heard = ""
    isListening = true

    var input = engine.inputNode
    var format = input.outputFormat(forBus: 0)
    if format.sampleRate == 0 || format.channelCount == 0 {
      // The shared engine started before the microphone was available (before
      // permission, or during a route change). Restart it with the microphone.
      RemoteLog.send("speech: no microphone format, restarting the audio engine")
      engine.stop()
      PingPlayer.configureSession()
      engine.reset()
      input = engine.inputNode
      try? engine.start()
      format = input.outputFormat(forBus: 0)
      if format.sampleRate == 0 { format = input.inputFormat(forBus: 0) }
    }
    guard format.sampleRate > 0, format.channelCount > 0 else {
      RemoteLog.send("speech: microphone has no input format after restart")
      finish()
      return
    }
    input.removeTap(onBus: 0)
    Self.installTap(on: input, format: format, request: request)
    if !engine.isRunning {
      do {
        try engine.start()
      } catch {
        RemoteLog.send("speech: microphone did not start: \(error.localizedDescription)")
        finish()
        return
      }
    }
    let route = AVAudioSession.sharedInstance().currentRoute
    RemoteLog.send(
      "speech: listening at \(Int(format.sampleRate)) Hz, in: \(route.inputs.map(\.portName).joined(separator: ",")), out: \(route.outputs.map(\.portName).joined(separator: ","))")

    task = Self.startTask(recognizer: recognizer, request: request) { [weak self] text, _, failure in
      if let failure { RemoteLog.send("speech: recognizer error: \(failure)") }
      Task { @MainActor [weak self] in
        guard let self, self.isListening else { return }
        if let text, !text.isEmpty {
          self.heard = text
          self.onPartial?(text)
          // Stop only after a clear pause, so a breath mid-sentence does not end it.
          self.restartSilenceTimer(seconds: 2.2)
        }
        if failure != nil { self.finish() }
      }
    }
    restartSilenceTimer(seconds: firstWordTimeout)
  }

  func cancel() {
    heard = ""
    finish()
  }

  private func restartSilenceTimer(seconds: Double) {
    silence?.cancel()
    silence = Task { [weak self] in
      try? await Task.sleep(for: .seconds(seconds))
      guard !Task.isCancelled else { return }
      self?.finish()
    }
  }

  private func finish() {
    guard isListening else { return }
    isListening = false
    silence?.cancel()
    engine.inputNode.removeTap(onBus: 0)  // the engine keeps running for Luotsi's voice
    request?.endAudio()
    task?.cancel()
    task = nil
    request = nil
    let done = onDone
    onDone = nil
    onPartial = nil
    done?(heard.isEmpty ? nil : heard)
  }

  // The system calls these blocks on its own threads. They are created in
  // nonisolated functions so they do not inherit the main actor, which would
  // crash at run time.

  nonisolated private static func installTap(
    on input: AVAudioInputNode, format: AVAudioFormat, request: SFSpeechAudioBufferRecognitionRequest
  ) {
    var loudest: Float = 0
    var reported = false
    let started = Date()
    input.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, when in
      request.append(buffer)
      // Log once how loud the microphone is, to tell silence from mishearing.
      if let data = buffer.floatChannelData?[0] {
        for i in 0..<Int(buffer.frameLength) { loudest = max(loudest, abs(data[i])) }
      }
      if !reported, Date().timeIntervalSince(started) > 3 {
        reported = true
        RemoteLog.send(String(format: "speech: microphone peak %.3f in the first 3 s", loudest))
      }
      PromoRecorder.shared.appendMic(buffer, at: when)  // the wearer's voice in the promo video
    }
  }

  nonisolated private static func startTask(
    recognizer: SFSpeechRecognizer, request: SFSpeechAudioBufferRecognitionRequest,
    handler: @escaping @Sendable (String?, Bool, String?) -> Void
  ) -> SFSpeechRecognitionTask {
    recognizer.recognitionTask(with: request) { result, error in
      let failure = error.map { "\(($0 as NSError).domain) \(($0 as NSError).code): \($0.localizedDescription)" }
      handler(result?.bestTranscription.formattedString, result?.isFinal ?? false, failure)
    }
  }

  nonisolated private static func permitted() async -> Bool {
    let speech = await withCheckedContinuation { continuation in
      SFSpeechRecognizer.requestAuthorization { status in
        continuation.resume(returning: status == .authorized)
      }
    }
    guard speech else { return false }
    return await AVAudioApplication.requestRecordPermission()
  }
}
