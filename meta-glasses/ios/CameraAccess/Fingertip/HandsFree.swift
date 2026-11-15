// Luotsi: ways to start listening without touching the phone screen.

import AppIntents
import MediaPlayer

/// Lets the iPhone's Action Button, a Shortcut or Siri start listening, also
/// when the phone is locked and in a pocket.
struct SpeakToLuotsi: AppIntent {
  static let title: LocalizedStringResource = "Speak to Luotsi"
  static let description = IntentDescription("Luotsi listens for one request through your glasses.")
  static let openAppWhenRun = false
  static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

  @MainActor
  func perform() async throws -> some IntentResult {
    FingertipController.shared.listen()
    return .result()
  }
}

struct LuotsiShortcuts: AppShortcutsProvider {
  static var appShortcuts: [AppShortcut] {
    AppShortcut(
      intent: SpeakToLuotsi(),
      phrases: ["Speak to \(.applicationName)", "Ask \(.applicationName)"],
      shortTitle: "Speak to Luotsi",
      systemImageName: "mic.fill")
  }
}

enum RemoteTrigger {
  /// Treats a play/pause press from a Bluetooth headset (for example a tap on
  /// the glasses' temple, if the glasses send one) as "start listening".
  nonisolated static func install() {
    let center = MPRemoteCommandCenter.shared()
    for command in [center.togglePlayPauseCommand, center.playCommand, center.pauseCommand] {
      command.isEnabled = true
      command.addTarget { _ in
        Task { @MainActor in FingertipController.shared.listen() }
        return .success
      }
    }
    MPNowPlayingInfoCenter.default().nowPlayingInfo = [MPMediaItemPropertyTitle: "Luotsi"]
  }
}
