// Luotsi: a clean full-screen view for a live stage demo, in the team's
// design (luotsi/src/features/venue/overlay.tsx and styles.css): black and
// paper white, the dotted chevron mark, dark gradients at top and bottom, one
// centred line of what Luotsi says, small mono tags and a live dot.
// Mirror the phone to the projector (QuickTime over USB, or AirPlay).
//
// Written in UIKit, not SwiftUI: inside this app the SwiftUI version ran out
// of main-thread stack while laying out its text and crashed on open.
//
// Tap anywhere: talk to Luotsi. Long-press (1 s): leave the stage view.

import UIKit

private enum Brand {
  static let ink = UIColor(red: 0.02, green: 0.02, blue: 0.02, alpha: 1)
  static let paper = UIColor(red: 0.96, green: 0.96, blue: 0.95, alpha: 1)
  static let tint = UIColor(red: 0.94, green: 0.73, blue: 0.65, alpha: 1)  // #f0b9a6
  static let target = UIColor(red: 0.37, green: 0.96, blue: 0.56, alpha: 1)  // the green box

  /// The mark from luotsi/src/components/brand.tsx: 20 points in a chevron.
  static func mark(height: CGFloat) -> UIImage {
    let points: [(CGFloat, CGFloat, CGFloat)] = [
      (32, 9.5, 4.5), (23, 18.5, 4), (32, 18.5, 4), (41, 18.5, 4), (23, 27.5, 3.5), (32, 27.5, 3.5),
      (41, 27.5, 3.5), (14, 36.5, 3), (23, 36.5, 3), (32, 36.5, 3), (41, 36.5, 3), (50, 36.5, 3),
      (14, 45.5, 2.5), (23, 45.5, 2.5), (41, 45.5, 2.5), (50, 45.5, 2.5), (5, 54.5, 2), (14, 54.5, 2),
      (50, 54.5, 2), (59, 54.5, 2),
    ]
    let scale = height / 54
    let size = CGSize(width: 60 * scale, height: height)
    return UIGraphicsImageRenderer(size: size).image { _ in
      paper.setFill()
      for (x, y, r) in points {
        UIBezierPath(ovalIn: CGRect(
          x: (x - 2 - r) * scale, y: (y - 4 - r) * scale, width: 2 * r * scale, height: 2 * r * scale)).fill()
      }
    }
  }

  static func tagText(_ text: String) -> NSAttributedString {
    NSAttributedString(string: text.uppercased(), attributes: [
      .font: UIFont.monospacedSystemFont(ofSize: 11, weight: .regular),
      .kern: 3,
      .foregroundColor: UIColor(white: 1, alpha: 0.55),
    ])
  }
}

final class StageViewController: UIViewController {
  private let viewModel: CameraViewModel
  private let picture = UIImageView()
  private let box = CAShapeLayer()
  private let hand = UIView()
  private let topShade = CAGradientLayer()
  private let bottomShade = CAGradientLayer()
  private let markView = UIImageView(image: Brand.mark(height: 17))
  private let wordmark = UILabel()
  private let liveDot = UIView()
  private let liveTag = UILabel()
  private let caption = UILabel()
  private let stateTag = UILabel()
  private var timer: Timer?
  private var lastCaption = ""
  private var captionShownAt = Date.distantPast
  private var captionFading = false

  init(viewModel: CameraViewModel) {
    self.viewModel = viewModel
    super.init(nibName: nil, bundle: nil)
    modalPresentationStyle = .fullScreen
  }

  required init?(coder: NSCoder) { fatalError("not used") }

  override var prefersStatusBarHidden: Bool { true }

  override func viewDidLoad() {
    super.viewDidLoad()
    view.backgroundColor = Brand.ink

    picture.contentMode = .scaleAspectFill
    picture.clipsToBounds = true
    view.addSubview(picture)

    box.strokeColor = Brand.target.cgColor
    box.fillColor = UIColor.clear.cgColor
    box.lineWidth = 4
    box.isHidden = true
    view.layer.addSublayer(box)

    hand.frame = CGRect(x: 0, y: 0, width: 30, height: 30)
    hand.layer.cornerRadius = 15
    hand.layer.borderWidth = 2
    hand.layer.borderColor = Brand.paper.withAlphaComponent(0.9).cgColor
    let core = UIView(frame: CGRect(x: 8, y: 8, width: 14, height: 14))
    core.backgroundColor = Brand.tint
    core.layer.cornerRadius = 7
    hand.addSubview(core)
    hand.isHidden = true
    view.addSubview(hand)

    topShade.colors = [UIColor(white: 0, alpha: 0.6).cgColor, UIColor.clear.cgColor]
    bottomShade.colors = [UIColor.clear.cgColor, UIColor(white: 0, alpha: 0.25).cgColor, UIColor(white: 0, alpha: 0.7).cgColor]
    view.layer.addSublayer(topShade)
    view.layer.addSublayer(bottomShade)

    wordmark.attributedText = NSAttributedString(string: "Luotsi", attributes: [
      .font: UIFont.systemFont(ofSize: 21, weight: .medium), .kern: -0.9, .foregroundColor: Brand.paper,
    ])
    liveDot.backgroundColor = Brand.tint
    liveDot.layer.cornerRadius = 3
    liveTag.attributedText = Brand.tagText("Live")

    caption.numberOfLines = 0
    caption.textAlignment = .center
    caption.layer.shadowColor = UIColor.black.cgColor
    caption.layer.shadowOpacity = 0.75
    caption.layer.shadowRadius = 12
    caption.layer.shadowOffset = CGSize(width: 0, height: 1)
    stateTag.textAlignment = .center

    for v in [markView, wordmark, liveDot, liveTag, caption, stateTag] as [UIView] { view.addSubview(v) }

    view.addGestureRecognizer(UITapGestureRecognizer(target: self, action: #selector(tapped)))
    let long = UILongPressGestureRecognizer(target: self, action: #selector(pressed(_:)))
    long.minimumPressDuration = 1
    view.addGestureRecognizer(long)
  }

  override func viewDidAppear(_ animated: Bool) {
    super.viewDidAppear(animated)
    UIApplication.shared.isIdleTimerDisabled = true
    timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 20, repeats: true) { [weak self] _ in
      MainActor.assumeIsolated { self?.refresh() }
    }
  }

  override func viewWillDisappear(_ animated: Bool) {
    super.viewWillDisappear(animated)
    timer?.invalidate()
    timer = nil
  }

  override func viewDidLayoutSubviews() {
    super.viewDidLayoutSubviews()
    let b = view.bounds
    picture.frame = b
    topShade.frame = CGRect(x: 0, y: 0, width: b.width, height: 130)
    bottomShade.frame = CGRect(x: 0, y: b.height * 0.66, width: b.width, height: b.height * 0.34)
    let top = max(view.safeAreaInsets.top, 20) + 14
    markView.frame.origin = CGPoint(x: 22, y: top + 3)
    wordmark.sizeToFit()
    wordmark.frame.origin = CGPoint(x: markView.frame.maxX + 7, y: top - 2)
    liveTag.sizeToFit()
    liveTag.frame.origin = CGPoint(x: b.width - 22 - liveTag.bounds.width, y: top + 2)
    liveDot.frame = CGRect(x: liveTag.frame.minX - 14, y: liveTag.frame.midY - 3, width: 6, height: 6)
    layoutCaption()
  }

  private func layoutCaption() {
    let b = view.bounds
    stateTag.sizeToFit()
    let bottom = b.height - max(view.safeAreaInsets.bottom, 20) - 24
    stateTag.frame = CGRect(x: 24, y: bottom - stateTag.bounds.height, width: b.width - 48, height: stateTag.bounds.height)
    let width = min(340, b.width - 48)
    let size = caption.sizeThatFits(CGSize(width: width, height: 400))
    caption.frame = CGRect(x: (b.width - width) / 2, y: stateTag.frame.minY - 14 - size.height, width: width, height: size.height)
  }

  private func refresh() {
    let controller = FingertipController.shared
    if let image = viewModel.currentVideoFrame, picture.image !== image { picture.image = image }

    // Where the picture is drawn: aspect fill, centred.
    let b = view.bounds
    let imageSize = picture.image?.size ?? CGSize(width: 9, height: 16)
    let aspect = imageSize.width / max(1, imageSize.height)
    let scale = max(b.width / aspect, b.height)
    let shown = CGSize(width: scale * aspect, height: scale)
    let origin = CGPoint(x: (b.width - shown.width) / 2, y: (b.height - shown.height) / 2)

    CATransaction.begin()
    CATransaction.setDisableActions(true)
    if let t = controller.targetBox {
      let rect = CGRect(
        x: origin.x + t.x * shown.width, y: origin.y + t.y * shown.height, width: t.w * shown.width,
        height: t.h * shown.height)
      box.path = UIBezierPath(roundedRect: rect, cornerRadius: 10).cgPath
      box.isHidden = false
    } else {
      box.isHidden = true
    }
    CATransaction.commit()

    if let p = controller.handPoint {
      hand.center = CGPoint(x: origin.x + p.x * shown.width, y: origin.y + p.y * shown.height)
      hand.isHidden = false
    } else {
      hand.isHidden = true
    }

    let text = controller.stageCaption
    if text != lastCaption {
      lastCaption = text
      caption.attributedText = NSAttributedString(string: text, attributes: [
        .font: UIFont.systemFont(ofSize: 23, weight: .regular), .kern: -0.7, .foregroundColor: Brand.paper,
      ])
      caption.alpha = 0
      captionShownAt = Date()
      captionFading = false
      if !text.isEmpty { UIView.animate(withDuration: 0.5) { self.caption.alpha = 1 } }
    }
    // A line stays for 4 s (longer lines a little longer), then fades away.
    let hold = 4 + Double(text.split(separator: " ").count) * 0.15
    if !captionFading, !text.isEmpty, Date().timeIntervalSince(captionShownAt) > hold {
      captionFading = true
      UIView.animate(withDuration: 0.8) { self.caption.alpha = 0 }
    }
    stateTag.attributedText = Brand.tagText(controller.stageTag)
    liveDot.alpha = 0.4 + 0.6 * CGFloat((sin(CACurrentMediaTime() * 4) + 1) / 2)
    layoutCaption()
  }

  @objc private func tapped() { FingertipController.shared.listen() }

  @objc private func pressed(_ g: UILongPressGestureRecognizer) {
    if g.state == .began { FingertipController.shared.stageMode = false }
  }
}

/// Presents the stage view full screen from UIKit, outside the camera view's
/// SwiftUI hierarchy.
@MainActor
enum StagePresenter {
  private static weak var shown: UIViewController?

  static func show(viewModel: CameraViewModel) {
    guard shown == nil else { return }
    let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
    var top = scene?.keyWindow?.rootViewController
    while let next = top?.presentedViewController { top = next }
    guard let top else { return }
    let stage = StageViewController(viewModel: viewModel)
    shown = stage
    DispatchQueue.main.async { top.present(stage, animated: false) }
  }

  static func hide() {
    shown?.dismiss(animated: false)
    shown = nil
  }
}
