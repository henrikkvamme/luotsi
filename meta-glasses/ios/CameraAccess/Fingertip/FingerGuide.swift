// Luotsi: finds the index fingertip and says which way to move it.
// Port of `src/lib/guidance.ts`.

import UIKit
import Vision

enum FingerGuide {
  /// The index fingertip as fractions of the frame (origin top-left), or nil.
  static func indexTip(in image: UIImage) -> CGPoint? {
    guard let cg = image.cgImage else { return nil }
    let request = VNDetectHumanHandPoseRequest()
    request.maximumHandCount = 1
    try? VNImageRequestHandler(cgImage: cg, orientation: .up).perform([request])
    guard
      let hand = request.results?.first,
      let tip = try? hand.recognizedPoint(.indexTip),
      tip.confidence > 0.3
    else { return nil }
    return CGPoint(x: tip.location.x, y: 1 - tip.location.y)
  }

  /// Where the hand would close on something: between thumb tip and index
  /// tip. Falls back to the index tip. Fractions of the frame, origin top-left.
  static func graspPoint(in image: UIImage) -> CGPoint? {
    guard let cg = image.cgImage else { return nil }
    let request = VNDetectHumanHandPoseRequest()
    request.maximumHandCount = 1
    try? VNImageRequestHandler(cgImage: cg, orientation: .up).perform([request])
    guard
      let hand = request.results?.first,
      let index = try? hand.recognizedPoint(.indexTip),
      index.confidence > 0.3
    else { return nil }
    if let thumb = try? hand.recognizedPoint(.thumbTip), thumb.confidence > 0.3 {
      return CGPoint(
        x: (index.location.x + thumb.location.x) / 2,
        y: 1 - (index.location.y + thumb.location.y) / 2)
    }
    return CGPoint(x: index.location.x, y: 1 - index.location.y)
  }

  /// The grasp point plus the fingertips, for deciding when the hand has
  /// arrived at an object. Fractions of the frame, origin top-left.
  static func hand(in image: UIImage) -> (grasp: CGPoint, tips: [CGPoint])? {
    guard let cg = image.cgImage else { return nil }
    let request = VNDetectHumanHandPoseRequest()
    request.maximumHandCount = 1
    try? VNImageRequestHandler(cgImage: cg, orientation: .up).perform([request])
    guard let hand = request.results?.first else { return nil }
    var tips: [CGPoint] = []
    for joint in [VNHumanHandPoseObservation.JointName.indexTip, .thumbTip, .middleTip] {
      if let p = try? hand.recognizedPoint(joint), p.confidence > 0.3 {
        tips.append(CGPoint(x: p.location.x, y: 1 - p.location.y))
      }
    }
    guard let first = tips.first else { return nil }
    let grasp = tips.count >= 2
      ? CGPoint(x: (tips[0].x + tips[1].x) / 2, y: (tips[0].y + tips[1].y) / 2)
      : first
    return (grasp, tips + [grasp])
  }

  /// True if any of the points lies inside the box grown by `margin` of its size.
  static func touches(_ points: [CGPoint], _ box: Box, margin: Double = 0.25) -> Bool {
    let mx = box.w * margin
    let my = box.h * margin
    return points.contains {
      $0.x >= box.x - mx && $0.x <= box.x + box.w + mx
        && $0.y >= box.y - my && $0.y <= box.y + box.h + my
    }
  }

  struct Step {
    var onTarget: Bool
    /// What to say: "Left", "A little up and right", "There. Press."
    var words: String
    /// 0 far away, 1 at the target.
    var proximity: Double
    /// -1 target is to the left of the finger, 1 to the right.
    var side: Double
  }

  /// `flat`: the target lies on a table seen from above, so higher in the
  /// image means further away and the words are "forward" and "back".
  static func step(finger: CGPoint, target: Box, aspect: Double, flat: Bool = false) -> Step {
    let inside =
      finger.x >= target.x && finger.x <= target.x + target.w
      && finger.y >= target.y && finger.y <= target.y + target.h
    if inside { return Step(onTarget: true, words: "There. Press.", proximity: 1, side: 0) }

    let dx = (target.x + target.w / 2 - finger.x) * aspect
    let dy = target.y + target.h / 2 - finger.y
    let horizontal = dx > 0 ? "right" : "left"
    let vertical = dy > 0 ? (flat ? "back" : "down") : (flat ? "forward" : "up")
    let ax = abs(dx)
    let ay = abs(dy)
    let main = ax >= ay ? horizontal : vertical
    let minor = ax >= ay ? vertical : horizontal
    let diagonal = min(ax, ay) / max(ax, ay, 0.0001) > 0.5
    let direction = diagonal ? "\(main) and \(minor)" : main

    let distance = (dx * dx + dy * dy).squareRoot()
    let close = distance < max(target.w * aspect, target.h) * 1.5
    let words = close ? "A little \(direction)" : direction.prefix(1).uppercased() + direction.dropFirst()
    return Step(
      onTarget: false, words: words, proximity: max(0, 1 - distance),
      side: max(-1, min(1, dx * 3)))
  }
}
