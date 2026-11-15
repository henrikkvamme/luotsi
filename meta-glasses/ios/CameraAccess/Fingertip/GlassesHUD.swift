// Luotsi: a small screen on the glasses' display with one button. Pinching
// with the Neural Band (or tapping the temple) presses it, which starts
// listening. It also shows the current status as text, for people who see a
// little or do not hear well.

import Foundation
import Observation
import MWDATCore
import MWDATDisplay

@Observable
@MainActor
final class GlassesHUD {
  static let shared = GlassesHUD()

  private var display: Display?
  private var stateToken: (any AnyListenerToken)?
  private var ready = false
  private var shown = ""
  private var pending: String?
  private var lastSend = Date.distantPast
  /// For the debug line in the phone app.
  private(set) var note = "display: not attached" {
    didSet { if note != oldValue { RemoteLog.send(note) } }
  }

  /// Adds the display to a started device session and shows the first screen.
  func attach(to session: DeviceSession) {
    guard display == nil else { return }
    do {
      let display = try session.addDisplay()
      self.display = display
      stateToken = Self.observe(display) { started in
        Task { @MainActor in
          GlassesHUD.shared.ready = started
          GlassesHUD.shared.note = started ? "display: on" : "display: waiting"
          if started {
            GlassesHUD.shared.shown = ""  // force a fresh screen with its handler
            GlassesHUD.shared.startPump()
          }
        }
      }
      display.start()
      note = "display: starting"
    } catch {
      note = "display: \(error.localizedDescription)"
    }
  }

  func detach() {
    pump?.cancel()
    pump = nil
    sending = false
    display = nil
    stateToken = nil
    ready = false
    shown = ""
    note = "display: not attached"
  }

  /// Shows a status line. The newest line is kept and sent by `pump`, one
  /// send at a time, so updates are never lost and never overlap.
  func show(_ status: String) {
    pending = status
    startPump()
  }

  private var pump: Task<Void, Never>?
  private var sending = false
  private var lastSendFailed = false

  /// Sends the newest status when it changed, after a failed send, and every
  /// 10 seconds anyway: a send that times out can leave the glasses showing a
  /// screen whose pinch handler is gone, and resending restores it.
  private func startPump() {
    guard pump == nil else { return }
    pump = Task { @MainActor in
      while !Task.isCancelled {
        let hud = GlassesHUD.shared
        if hud.ready, !hud.sending, let display = hud.display {
          let status = hud.pending ?? "Pinch to speak"
          let stale = Date().timeIntervalSince(hud.lastSend) > 10
          if status != hud.shown || hud.lastSendFailed || stale {
            hud.sending = true
            hud.lastSend = Date()
            let view = Self.screen(status: status) {
              RemoteLog.send("display: tap handler called")
              Task { @MainActor in GlassesHUD.shared.pinched() }
            }
            do {
              try await display.send(view)
              hud.shown = status
              hud.lastSendFailed = false
              if status != hud.shown || !stale { RemoteLog.send("display: sent \"\(status)\"") }
            } catch {
              hud.lastSendFailed = true
              hud.note = "display: \(error.localizedDescription)"
            }
            hud.sending = false
          }
        }
        try? await Task.sleep(for: .milliseconds(400))
      }
    }
  }

  private var lastPinch = Date.distantPast
  private var firstPinchWhileGuiding = Date.distantPast

  /// The Speak button on the glasses was pressed. A pinch can arrive more than
  /// once, so repeats within a moment are ignored, and a pinch never cancels
  /// listening that has already started.
  private func pinched() {
    let now = Date()
    note = "display: pinch received"
    guard now.timeIntervalSince(lastPinch) > 0.6 else { return }
    lastPinch = now
    let controller = FingertipController.shared
    guard controller.phase != .listening else { return }
    // Closing the hand on an object looks like a pinch to the wristband. While
    // a hand is being guided, one pinch is ignored; two in a row interrupt.
    if controller.phase == .guiding {
      let isSecond = now.timeIntervalSince(firstPinchWhileGuiding) < 2.5
      firstPinchWhileGuiding = isSecond ? .distantPast : now
      if !isSecond {
        RemoteLog.send("display: pinch ignored while guiding")
        return
      }
    }
    controller.listen()
  }

  // The SDK calls these blocks on its own threads, so they are built in
  // nonisolated functions and do not inherit the main actor.

  nonisolated private static func observe(
    _ display: Display, onChange: @escaping @Sendable (Bool) -> Void
  ) -> any AnyListenerToken {
    display.statePublisher.listen { state in onChange(state == .started) }
  }

  nonisolated private static func screen(
    status: String, onSpeak: @escaping @Sendable () -> Void
  ) -> FlexBox {
    // Same shape as Meta's DisplayAccess sample: a root column holding one
    // card, and the card is the tappable thing. With a single tappable item,
    // a pinch anywhere selects it, so the wearer does not have to aim.
    FlexBox(direction: .column, spacing: 12) {
      FlexBox(direction: .column, spacing: 8) {
        Text("Luotsi", style: .heading)
        Text(status, style: .body)
        Text("Pinch to speak", style: .meta, color: .secondary)
      }
      .padding(24)
      .background(.card)
      .onTap(onSpeak)
    }
  }
}
