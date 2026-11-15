// Fingertip: keeps a target located from frame to frame. Port of `src/lib/tracker.ts`.

import UIKit

/// A small greyscale image, one byte per pixel.
struct GrayFrame: Sendable {
  var data: [UInt8]
  var width: Int
  var height: Int

  /// Scales a frame down to `width` pixels wide and converts it to greyscale.
  init?(image: UIImage, width: Int = 160) {
    guard let cg = image.cgImage, cg.width > 0 else { return nil }
    let height = max(1, width * cg.height / cg.width)
    var pixels = [UInt8](repeating: 0, count: width * height)
    let drawn = pixels.withUnsafeMutableBytes { buffer -> Bool in
      guard
        let context = CGContext(
          data: buffer.baseAddress, width: width, height: height, bitsPerComponent: 8,
          bytesPerRow: width, space: CGColorSpaceCreateDeviceGray(),
          bitmapInfo: CGImageAlphaInfo.none.rawValue)
      else { return false }
      context.interpolationQuality = .low
      context.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))
      return true
    }
    guard drawn else { return nil }
    self.data = pixels
    self.width = width
    self.height = height
  }
}

/// Plain template matching. Copes with sideways and up/down movement, not with
/// leaning in or tilting; a rising error means the target should be read again.
struct PatchTracker {
  private var template: [UInt8]
  private let tw: Int
  private let th: Int
  private var px: Int
  private var py: Int
  private(set) var box: Box

  init(frame: GrayFrame, box: Box) {
    tw = max(4, min(frame.width, Int((box.w * Double(frame.width)).rounded())))
    th = max(4, min(frame.height, Int((box.h * Double(frame.height)).rounded())))
    px = min(max(0, Int((box.x * Double(frame.width)).rounded())), frame.width - tw)
    py = min(max(0, Int((box.y * Double(frame.height)).rounded())), frame.height - th)
    template = [UInt8](repeating: 0, count: tw * th)
    for y in 0..<th {
      for x in 0..<tw {
        template[y * tw + x] = frame.data[(py + y) * frame.width + px + x]
      }
    }
    self.box = box
  }

  /// Moves the box to the best match in a new frame. Returns the mean absolute
  /// pixel difference of that match: 0 identical, 255 worst.
  ///
  /// Cost is kept flat: at most about 24 x 24 template pixels are compared,
  /// and a wide search first steps 3 pixels at a time, then refines.
  mutating func update(frame: GrayFrame, radius: Int = 12) -> Double {
    let sx = max(1, tw / 24)
    let sy = max(1, th / 24)
    let x0 = max(0, px - radius)
    let x1 = min(frame.width - tw, px + radius)
    let y0 = max(0, py - radius)
    let y1 = min(frame.height - th, py + radius)
    guard x0 <= x1, y0 <= y1 else { return 255 }

    var best = Int.max
    var bx = px
    var by = py
    var samples = 0
    frame.data.withUnsafeBufferPointer { pixels in
      template.withUnsafeBufferPointer { patch in
        func cost(_ cx: Int, _ cy: Int, _ limit: Int) -> Int {
          var sum = 0
          var y = 0
          while y < th && sum < limit {
            let row = (cy + y) * frame.width + cx
            let trow = y * tw
            var x = 0
            while x < tw {
              sum &+= abs(Int(pixels[row + x]) &- Int(patch[trow + x]))
              x &+= sx
            }
            y &+= sy
          }
          return sum
        }
        let step = radius > 12 ? 3 : 1
        var cy = y0
        while cy <= y1 {
          var cx = x0
          while cx <= x1 {
            let c = cost(cx, cy, best)
            if c < best { best = c; bx = cx; by = cy }
            cx &+= step
          }
          cy &+= step
        }
        if step > 1 {
          let (cx0, cy0) = (bx, by)
          for cy in max(y0, cy0 - 2)...min(y1, cy0 + 2) {
            for cx in max(x0, cx0 - 2)...min(x1, cx0 + 2) {
              let c = cost(cx, cy, best)
              if c < best { best = c; bx = cx; by = cy }
            }
          }
        }
        samples = ((th + sy - 1) / sy) * ((tw + sx - 1) / sx)
      }
    }

    px = bx
    py = by
    box = Box(
      x: Double(bx) / Double(frame.width), y: Double(by) / Double(frame.height),
      w: Double(tw) / Double(frame.width), h: Double(th) / Double(frame.height))
    return Double(best) / Double(max(1, samples))
  }
}
