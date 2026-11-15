// Luotsi: records a demo video of the phone screen with sound: what Luotsi
// says, the pings, and what the wearer says into the phone's microphone.

import ReplayKit
import UIKit

@Observable
@MainActor
final class DemoRecorder: NSObject, RPPreviewViewControllerDelegate {
  static let shared = DemoRecorder()
  private(set) var isRecording = false
  private(set) var message = ""

  func toggle() {
    let recorder = RPScreenRecorder.shared()
    if isRecording {
      recorder.stopRecording { preview, error in
        Task { @MainActor in
          DemoRecorder.shared.isRecording = false
          if let error {
            DemoRecorder.shared.message = error.localizedDescription
          } else if let preview {
            DemoRecorder.shared.present(preview)
          }
        }
      }
    } else {
      recorder.isMicrophoneEnabled = true
      recorder.startRecording { error in
        Task { @MainActor in
          DemoRecorder.shared.isRecording = error == nil
          DemoRecorder.shared.message = error?.localizedDescription ?? ""
          RemoteLog.send("record: \(error?.localizedDescription ?? "started")")
        }
      }
    }
  }

  /// Shows the system sheet where the video can be saved to Photos or shared.
  private func present(_ preview: RPPreviewViewController) {
    preview.previewControllerDelegate = self
    let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
    var top = scene?.keyWindow?.rootViewController
    while let next = top?.presentedViewController { top = next }
    top?.present(preview, animated: true)
  }

  nonisolated func previewControllerDidFinish(_ previewController: RPPreviewViewController) {
    Task { @MainActor in previewController.dismiss(animated: true) }
  }
}
