// Luotsi: lets at most one camera frame wait for or run the guidance code.

import Foundation

final class FrameGate: @unchecked Sendable {
  static let shared = FrameGate()
  private let lock = NSLock()
  private var busy = false

  /// True if the caller may process this frame; false means drop it.
  func tryEnter() -> Bool {
    lock.lock()
    defer { lock.unlock() }
    if busy { return false }
    busy = true
    return true
  }

  func leave() {
    lock.lock()
    busy = false
    lock.unlock()
  }
}
