// Fingertip: answers a spoken or typed request about what the glasses see, then
// points at the thing with quiet pings. Mirrors the web prototype in `src/`.

import MWDATCore
import SwiftUI
import UIKit

@Observable
@MainActor
final class FingertipController {
  static let shared = FingertipController()

  enum Phase { case idle, listening, looking, following, guiding, routing }

  enum Volume: String, CaseIterable, Identifiable {
    case quiet, normal, loud
    var id: String { rawValue }
    var gain: Float {
      switch self {
      case .quiet: return 0.35
      case .normal: return 0.7
      case .loud: return 1.0
      }
    }
  }

  private(set) var phase: Phase = .idle {
    didSet { if phase != oldValue { RemoteLog.send("phase: \(phase)") } }
  }
  private(set) var status = "Ask for something: a door, the exit, a button." {
    didSet { GlassesHUD.shared.show(status) }
  }
  /// The sample app ends the session when backgrounded; Luotsi does not.
  let keepsRunningInBackground = true
  /// Where the target is in the frame right now, for the on-screen marker.
  private(set) var targetBox: Box?
  /// Where the hand being guided is, for the stage view (fractions of the frame).
  private(set) var handPoint: CGPoint?
  /// Full-screen glasses view for a live demo on stage.
  var stageMode = false
  /// After guidance ends, the stage view keeps the box on the drink for a while.
  private var holdTracker: PatchTracker?
  private var holdUntil = Date.distantPast
  /// Luotsi's current line for the stage view, without status noise.
  var stageCaption: String {
    let noise = ["did not catch", "listening", "try again", "say \"hey luotsi\"", "pinch"]
    return transcript.last(where: { !$0.fromUser && !noise.contains(where: $0.text.lowercased().contains) })?.text ?? ""
  }
  /// One short tag for what Luotsi is doing, for the stage view.
  var stageTag: String {
    switch phase {
    case .idle: return wakeActive ? "Listening for Hey Luotsi" : "Ready"
    case .listening: return "Listening"
    case .looking: return "Looking"
    case .following: return "Pointing the way"
    case .guiding: return grabbing ? "Guiding your hand" : "Guiding your finger"
    case .routing: return "Walking the route"
    }
  }
  /// The conversation as the stage view shows it: the last two lines that matter.
  var stageLines: [(fromUser: Bool, text: String)] {
    let noise = ["did not catch", "looking.", "hold still", "listening", "try again", "say \"hey luotsi\""]
    return Array(transcript.filter { l in !noise.contains { l.text.lowercased().contains($0) } }.suffix(2))
  }
  /// One line for debugging on screen: what the model said and how tracking is going.
  private(set) var debug = ""
  /// Keep looking when the target is lost or not yet in view. On by default:
  /// guidance only ends when the task is done or the wearer says "stop".
  var alwaysOn = true
  /// The conversation so far, newest last, for the promo video overlay.
  private(set) var transcript: [(fromUser: Bool, text: String)] = []
  /// Set once the target has looked close (large in view) while following.
  private var wasNear = false
  private var isCheckingArrival = false
  /// After the first pinch, Luotsi keeps the conversation going: when it has
  /// finished speaking it listens again, so the wearer can just keep talking.
  /// Silence, "thanks" or "stop" ends it.
  private var inConversation = false
  private var lastTranscriptChange = Date.distantPast
  /// Listen in the background for "Hey Luotsi" while nothing else is going on.
  var wakeWord: Bool = UserDefaults.standard.bool(forKey: "luotsi.wakeWord") {
    didSet {
      UserDefaults.standard.set(wakeWord, forKey: "luotsi.wakeWord")
      if wakeWord { scheduleWake() } else { stopWake() }
    }
  }
  private var wakeActive = false
  private var wakeToken = 0
  /// The fridge scene at the end of a route: ask for a drink, guide the hand
  /// to the door handle, wait for the door to open, then guide to the drink.
  private enum FridgeStep { case none, askDrink, handle, drink }
  private var fridgeStep = FridgeStep.none
  private var drinkWanted = ""
  /// True when the drinks are behind a fridge door that must be opened first.
  private var drinkBehindDoor = false
  private var drinkTries = 0
  /// "Right drink in hand" must be seen twice in a row before Luotsi says so.
  private var rightInRow = 0
  private var followUpToken = 0
  private var lastArrivalCheck = Date.distantPast
  var volume: Volume = .quiet
  // The laptop's address changes with the network; the build sets the current one.
  var serverAddress: String = "http://10.0.41.94:3210" {
    didSet { UserDefaults.standard.set(serverAddress, forKey: "luotsi.server") }
  }

  /// What has been heard so far while listening.
  private(set) var heard = ""

  private let audio = PingPlayer.shared
  private let listener = SpeechListener()
  private var targetLabel = ""
  /// True when guiding a hand to pick something up rather than a finger to a button.
  private var grabbing = false
  private var flatSurface = false
  /// Set once the hand has reached the object: guidance stops and we wait
  /// to see it in the hand.
  private var reachedAt: Date?
  private var lastCheck = Date.distantPast
  private var isChecking = false
  private var frameCount = 0
  private var handSeenAt = Date()
  private var onTargetSince: Date?
  private var lastWords = ""
  private var lastSpokenAt = Date.distantPast
  private var latest: UIImage?
  private var tracker: PatchTracker?
  private var unsure = false
  private var wanted = ""
  /// Bumped when a request is superseded, so late answers are dropped.
  private var generation = 0
  private var lostSince: Date?
  private var lastPing = Date.distantPast
  private var lastLook = Date.distantPast
  private var isRefreshing = false
  private var failures = 0

  private let lostError = 60.0
  private let lostAfter = 3.0
  private let refreshTracked = 6.0
  private let refreshSearching = 2.5

  // MARK: - Session

  /// Called when the glasses session is up and the camera has been added.
  /// Stream at 720x1280 instead of 360x640, for a mapping walk. Applies the
  /// next time the preview starts.
  var mappingResolution: Bool = UserDefaults.standard.bool(forKey: "luotsi.mappingResolution") {
    didSet { UserDefaults.standard.set(mappingResolution, forKey: "luotsi.mappingResolution") }
  }

  /// The current glasses session, for the dataset recorder's IMU.
  private(set) var session: DeviceSession?

  func sessionStarted(_ session: DeviceSession) {
    self.session = session
    GlassesMotion.shared.attach(to: session)  // heading for routes, IMU for datasets
    audio.prepare()  // an active audio session keeps the app running when locked
    UIApplication.shared.isIdleTimerDisabled = true
    RemoteTrigger.install()
    GlassesHUD.shared.attach(to: session)
    status = "Pinch or press Speak, then ask."
    scheduleWake()
  }

  func sessionEnded() {
    session = nil
    GlassesMotion.shared.detach()
    RouteGuide.shared.stop()
    UIApplication.shared.isIdleTimerDisabled = false
    GlassesHUD.shared.detach()
    generation += 1
    finish(nil)
  }

  // MARK: - Frames

  /// Called for every preview frame from the glasses (about 24 a second).
  func frame(_ image: UIImage) {
    latest = image
    frameCount += 1
    if PromoRecorder.shared.isActive {
      PromoRecorder.shared.append(
        image, transcript: transcript, target: targetBox,
        quietFor: Date().timeIntervalSince(lastTranscriptChange))
    }
    if RouteGuide.shared.mode != .idle { RouteGuide.shared.frame(image) }
    // Keep the box on the target for the audience after guidance has ended.
    if phase != .guiding, var hold = holdTracker {
      if Date() < holdUntil, let gray = GrayFrame(image: image), hold.update(frame: gray) < lostError {
        holdTracker = hold
        targetBox = hold.box
      } else {
        holdTracker = nil
        if phase == .idle { targetBox = nil }
      }
    }
    if phase == .guiding {
      guideFinger(image)
      return
    }
    guard phase == .following else { return }
    let now = Date()

    if var current = tracker, let gray = GrayFrame(image: image) {
      let error = current.update(frame: gray)
      tracker = current
      debug = String(format: "tracking, error %.0f", error)
      if error > lostError {
        // Keep pinging at the last known place for a moment rather than going silent.
        if let box = targetBox { pingIfDue(for: box, now: now) }
        if lostSince == nil { lostSince = now }
        if let since = lostSince, now.timeIntervalSince(since) > lostAfter {
          tracker = nil
          targetBox = nil
          // It was right in front and is now gone from view: they went through it.
          if wasNear {
            finish(arrivedLine())
            return
          }
          if !alwaysOn {
            finish("I lost it. Ask again when you want it.")
            return
          }
          status = "Looking for: \(wanted)"
        }
      } else {
        lostSince = nil
        targetBox = current.box
        pingIfDue(for: current.box, now: now)
        if current.box.w > 0.4 || current.box.h > 0.75 { wasNear = true }
      }
    }

    // Close to it: ask every few seconds whether they have arrived or gone through.
    if wasNear, !isCheckingArrival, now.timeIntervalSince(lastArrivalCheck) > 3 {
      Task { await checkArrival() }
    }

    if alwaysOn, !isRefreshing {
      let wait = tracker == nil ? refreshSearching : refreshTracked
      if now.timeIntervalSince(lastLook) > wait { Task { await refresh() } }
    } else if !alwaysOn, tracker == nil {
      finish(nil)
    }
  }

  private func pingIfDue(for box: Box, now: Date) {
    let offset = (box.x + box.w / 2 - 0.5) * 2
    let size = min(1, max(box.w, box.h) / 0.6)
    let interval = 1.4 - 0.9 * size
    guard now.timeIntervalSince(lastPing) > interval else { return }
    lastPing = now
    // Wide centre zone, so the wearer does not hunt left and right.
    audio.ping(pan: offset * 1.5, centered: abs(offset) < 0.2, unsure: unsure, volume: volume.gain)
  }

  // MARK: - Finger guidance

  /// Guides the fingertip onto the tracked button: short spoken directions,
  /// and ticks that get faster and higher as the finger gets closer.
  private func guideFinger(_ image: UIImage) {
    guard var current = tracker, let gray = GrayFrame(image: image) else { return }
    let now = Date()

    // Picking something up: look every couple of seconds to see whether it is
    // in the hand yet. This is what ends the guidance, because the hand hides
    // the object from the tracker as it closes on it.
    if grabbing, !isChecking, now.timeIntervalSince(lastCheck) > (reachedAt == nil ? 3.0 : 1.5) {
      Task { await checkHold() }
    }
    if let reached = reachedAt {
      debug = "waiting to see it in your hand"
      // If it is still not in the hand after a while, go back to giving
      // directions. Guidance only ends when the task is done or on "stop".
      if now.timeIntervalSince(reached) > 7 {
        reachedAt = nil
        lastWords = ""
      }
      return
    }

    let error = current.update(frame: gray)
    tracker = current
    targetBox = current.box
    if error > lostError {
      if lostSince == nil { lostSince = now }
      if let since = lostSince, now.timeIntervalSince(since) > lostAfter {
        announce("I lost the panel. Hold still, reading it again.")
        ask(wanted)
        return
      }
    } else {
      lostSince = nil
    }

    guard frameCount % 2 == 0 else { return }  // hand detection at about 7 a second
    let seen = grabbing ? FingerGuide.hand(in: image) : nil
    let point = grabbing ? seen?.grasp : FingerGuide.indexTip(in: image)
    guard let finger = point else {
      onTargetSince = nil
      debug = String(format: "no hand, tracking error %.0f", error)
      if now.timeIntervalSince(handSeenAt) > 2.5, now.timeIntervalSince(lastSpokenAt) > 4 {
        lastSpokenAt = now
        announce("Hold your hand up in front of you.")
      }
      return
    }
    handSeenAt = now
    handPoint = finger
    var step = FingerGuide.step(
      finger: finger, target: current.box, aspect: Double(gray.width) / Double(gray.height),
      flat: flatSurface)
    // Picking up: the hand has arrived as soon as any fingertip is at the
    // object. Without this, fingers that reach past the object made the
    // guidance say "back" while the object was already in front of the palm.
    if let seen, FingerGuide.touches(seen.tips, current.box) {
      step = FingerGuide.Step(onTarget: true, words: "There.", proximity: 1, side: 0)
    }
    // The hand covers the target as it arrives, which looks like a lost target
    // to the tracker. Near the target, trust the last position instead.
    if step.proximity > 0.8 { lostSince = nil }
    debug = String(format: "finger %.2f,%.2f  %@", finger.x, finger.y, step.words)

    if step.onTarget {
      if onTargetSince == nil { onTargetSince = now }
      if let since = onTargetSince, now.timeIntervalSince(since) > 0.4 {
        if grabbing {
          reachedAt = now
          lastCheck = now
          announce("There. Grab it and lift it up in front of you.")
        } else if fridgeStep == .handle {
          openFridgeThenDrink()
        } else {
          finish("There. Press. That is \(targetLabel).")
        }
      }
      return
    }
    onTargetSince = nil

    let interval = 0.7 - 0.55 * step.proximity
    if now.timeIntervalSince(lastPing) > interval {
      lastPing = now
      let pitch = 330 + 80 * (step.proximity * 8).rounded()
      audio.ping(pan: step.side, centered: false, unsure: false, volume: volume.gain, frequency: pitch)
    }
    let gap = now.timeIntervalSince(lastSpokenAt)
    if gap > 0.9, step.words != lastWords || gap > 2.5 {
      lastWords = step.words
      lastSpokenAt = now
      announce(step.words)
      RemoteLog.send(String(
        format: "guide: \"%@\" hand %.2f,%.2f box x %.2f-%.2f y %.2f-%.2f flat %@",
        step.words, finger.x, finger.y, current.box.x, current.box.x + current.box.w,
        current.box.y, current.box.y + current.box.h, flatSurface ? "yes" : "no"))
    }
  }

  /// Asks the model whether the hand now holds the thing that was asked for.
  private func checkHold() async {
    guard let image = latest, let jpeg = image.jpegData(compressionQuality: 0.8),
      let server = URL(string: serverAddress)
    else { return }
    isChecking = true
    let mine = generation
    let result = try? await LookClient.check(
      jpeg: jpeg, request: wanted, label: targetLabel, server: server)
    isChecking = false
    lastCheck = Date()
    guard mine == generation, phase == .guiding, let result else { return }
    if result.holding != "right" { rightInRow = 0 }
    switch result.holding {
    case "right":
      rightInRow += 1
      if rightInRow < 2 {
        lastCheck = Date().addingTimeInterval(-1.0)  // look again soon to confirm
        RemoteLog.send("drink: right once, confirming")
        return
      }
      let drinking = fridgeStep == .drink
      fridgeStep = .none
      let line = result.spoken.isEmpty ? "You have the right one in your hand." : result.spoken
      finish(drinking ? "You have the right drink in your hand." : line)
    case "wrong":
      // Say what went wrong, then start the guidance again from a fresh look.
      announce(result.spoken)
      reachedAt = nil
      lastSpokenAt = Date().addingTimeInterval(2)
    default:
      break
    }
  }

  /// Listens again once Luotsi has finished saying `spoken`.
  private func scheduleFollowUp(after spoken: String) {
    guard inConversation else { return }
    followUpToken += 1
    let token = followUpToken
    let words = Double(spoken.split(separator: " ").count)
    let wait = 0.8 + words * 0.36
    Task {
      try? await Task.sleep(for: .seconds(wait))
      guard token == followUpToken, inConversation, phase == .idle else { return }
      listen(followUp: true)
    }
  }

  private func arrivedLine() -> String {
    let label = targetLabel.lowercased()
    let isOpening = ["door", "exit", "opening", "entrance", "gate"].contains { label.contains($0) }
    return isOpening ? "You went through the \(targetLabel). Well done." : "You reached the \(targetLabel). Well done."
  }

  /// Asks the model whether the wearer has reached or gone through the target.
  private func checkArrival() async {
    guard let image = latest, let jpeg = image.jpegData(compressionQuality: 0.8),
      let server = URL(string: serverAddress)
    else { return }
    isCheckingArrival = true
    let mine = generation
    let result = try? await LookClient.check(
      jpeg: jpeg, request: wanted, label: targetLabel, mode: "arrive", server: server)
    isCheckingArrival = false
    lastArrivalCheck = Date()
    guard mine == generation, phase == .following, let result else { return }
    if result.holding == "right" {
      finish(result.spoken.isEmpty ? arrivedLine() : result.spoken)
    } else if result.holding == "wrong" {
      announce(result.spoken)
    }
  }

  // MARK: - Requests

  /// Listens for one spoken request through the glasses' microphone, then asks it.
  func listen(followUp: Bool = false) {
    stopWake()
    guard phase != .listening else {
      listener.cancel()
      return
    }
    inConversation = true
    followUpToken += 1
    generation += 1
    tracker = nil
    targetBox = nil
    audio.stop()
    heard = ""
    phase = .listening
    status = "Listening…"
    // A short double note tells the wearer when to start speaking.
    audio.ping(pan: 0, centered: true, unsure: false, volume: volume.gain, frequency: 880)
    Task {
      await listener.listen(
        firstWordTimeout: followUp ? 6 : 8,
        onPartial: { [weak self] text in self?.heard = text },
        onDone: { [weak self] text in
          guard let self, self.phase == .listening else { return }
          self.heard = ""
          guard let text else {
            if followUp {
              self.endConversation()
            } else {
              self.finish("I did not catch that. Try again.")
            }
            return
          }
          let lower = text.lowercased()
          let enders = ["stop", "thank", "that's all", "that is all", "bye", "never mind", "nevermind"]
          if enders.contains(where: { lower.contains($0) }) {
            self.inConversation = false
            self.remember(text, fromUser: true)
            self.finish(lower.contains("stop") ? "Stopped." : "You're welcome. Pinch when you need me.")
          } else {
            self.ask(text)
          }
        })
    }
  }

  func ask(_ text: String) {
    let request = text.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !request.isEmpty else { return }
    if let route = RouteGuide.routeAsked(in: request) {
      fridgeStep = .none
      startRoute(route, asked: request)
      return
    }
    // At the fridge: the answer to "what would you like to drink" starts with the handle.
    if fridgeStep == .askDrink, !drinkBehindDoor {
      drinkWanted = request
      fridgeStep = .drink
      remember(request, fromUser: true)
      drinkTries = 0
      rightInRow = 0
      lookFor(
        "Pick up \(request) from the table in front of me.", remembering: false,
        intro: "Show me your hand.")
      return
    }
    if fridgeStep == .askDrink {
      drinkWanted = request
      fridgeStep = .handle
      remember(request, fromUser: true)
      lookFor(
        "Guide my hand to the handle of the fridge door, on the left side of the door.",
        remembering: false, intro: "Good choice. First, let's open the fridge. Hold still.")
      return
    }
    lookFor(request, remembering: true)
  }

  /// The fridge door handle has been reached: ask the wearer to open the door,
  /// give them time, then guide the hand to the drink they asked for.
  private func openFridgeThenDrink() {
    fridgeStep = .drink
    drinkTries = 0
    let wasInConversation = inConversation
    inConversation = false  // no listening while the door opens
    finish("That is the handle. Pull the door open, then hold still.")
    let token = generation
    Task {
      try? await Task.sleep(for: .seconds(6))
      guard token == generation, phase == .idle else { return }
      inConversation = wasInConversation
      lookFor(
        "Pick up \(drinkWanted) from inside the open fridge.", remembering: false,
        intro: "Now let's find your drink. Hold still.")
    }
  }

  /// In the drink scene a miss is not the end: look again a few times, so the
  /// wearer is never left after "hold still".
  private func retryDrink(_ reason: String) -> Bool {
    guard fridgeStep == .drink, drinkTries < 4 else { return false }
    drinkTries += 1
    RemoteLog.send("drink: retry \(drinkTries): \(reason)")
    let token = generation
    phase = .idle
    Task {
      try? await Task.sleep(for: .seconds(1.5))
      guard token == generation else { return }
      lookFor(
        "Pick up \(drinkWanted) from the table in front of me.", remembering: false,
        intro: drinkTries == 1 ? "I can't see it yet. Look down at the table." : "Still looking. Turn your head slowly.")
    }
    return true
  }

  private func lookFor(_ request: String, remembering: Bool, intro: String = "Looking. Hold still.") {
    audio.prepare()
    generation += 1
    let mine = generation
    wanted = request
    tracker = nil
    targetBox = nil
    wasNear = false
    targetLabel = request
    if remembering { remember(request, fromUser: true) }
    phase = .looking
    holdTracker = nil
    targetBox = nil
    announce(intro)
    // Let the intro finish before the answer is spoken over it.
    let introEnds = Date().addingTimeInterval(0.5 + Double(intro.split(separator: " ").count) * 0.36)

    Task {
      let result = await look(request)
      let wait = introEnds.timeIntervalSinceNow
      if wait > 0 { try? await Task.sleep(for: .seconds(wait)) }
      guard mine == generation else { return }
      switch result {
      case .failure(let error):
        if retryDrink(error.localizedDescription) { return }
        finish(error.localizedDescription)
      case .success(let (reading, seen)):
        if reading.intent == "answer" {
          finish(reading.spoken.isEmpty ? "I have no answer for that." : reading.spoken)
          return
        }
        let found = place(reading, seen: seen)
        if reading.intent == "press" || reading.intent == "reach" {
          // The fridge handle is guided like a button: finger to it, no "in hand" check.
          grabbing = reading.intent == "reach" && self.fridgeStep != .handle
          flatSurface = reading.surface == "flat"
          guard found, let target = reading.target else {
            if retryDrink(reading.spoken) { return }
            finish(reading.spoken.isEmpty ? "I could not find that within reach." : reading.spoken)
            return
          }
          targetLabel = target.label
          reachedAt = nil
          lastCheck = Date()
          handSeenAt = Date()
          onTargetSince = nil
          lastWords = ""
          // Picking something up: ask for the hand first, so guidance can start.
          if fridgeStep == .drink {
            // Straight into directions: no sentence between "show me your hand" and "left".
            rightInRow = 0
            lastWords = ""
            lastSpokenAt = Date()
            phase = .guiding
            return
          } else {
            announce(grabbing ? "\(reading.spoken) Show me your hand so I can guide it." : reading.spoken)
          }
          lastSpokenAt = Date().addingTimeInterval(grabbing ? 3.5 : 1.5)  // let the sentence finish first
          phase = .guiding
          return
        }
        if !found, !alwaysOn {
          finish(reading.spoken.isEmpty ? "I cannot find that from here. Turn slowly and ask again." : reading.spoken)
          return
        }
        announce(found ? reading.spoken : "\(reading.spoken) I will keep looking and ping when I find it.")
        failures = 0
        lastLook = Date()
        phase = .following
      }
    }
  }

  /// Walks a taught route: turns are announced just before each one, and at
  /// the end Luotsi asks what to pick up and hands over to hand guidance.
  func startRoute(_ name: String, asked: String) {
    audio.prepare()
    generation += 1
    remember(asked, fromUser: true)
    // "Find me an energy drink": the drink is known, so no question at the end.
    let lower = asked.lowercased()
    let preset = RouteGuide.wantsDrink(lower) ? Self.drinkPhrase(from: asked) : ""
    tracker = nil
    targetBox = nil
    let started = RouteGuide.shared.startGuiding(
      name,
      say: { [weak self] line in self?.announce(line) },
      onArrive: { [weak self] place in
        guard let self else { return }
        self.inConversation = true
        // Every route ends at the drinks: in a fridge, a cooler, or out on a table.
        self.drinkBehindDoor = place.lowercased().contains("fridge")
        if !preset.isEmpty, !self.drinkBehindDoor {
          self.fridgeStep = .drink
          self.drinkWanted = preset
          self.drinkTries = 0
          self.lookFor(
            "Pick up \(preset) from the shelves in front of me.", remembering: false,
            intro: "You're at the \(place). Let me find \(preset). Bring your hand in front of you.")
          return
        }
        self.fridgeStep = .askDrink
        self.finish(
          self.drinkBehindDoor
            ? "You are at the fridge. What would you like to drink?"
            : "We are at the drinks. What would you like to drink?")
      })
    guard started else {
      finish("I have no route to \(name) yet. Teach it first.")
      return
    }
    phase = .routing
    announce(
      preset.isEmpty
        ? "Guiding you to the \(name). Walk forward; I will tell you each turn."
        : "Okay, let's get you \(preset). Walk forward; I will tell you each turn.")
  }

  // MARK: - "Hey Luotsi"

  /// Starts background listening for the wake phrase once Luotsi is idle and quiet.
  private func scheduleWake() {
    guard wakeWord, session != nil else { return }
    wakeToken += 1
    let token = wakeToken
    Task {
      try? await Task.sleep(for: .seconds(2.5))  // let Luotsi finish speaking first
      guard token == wakeToken, wakeWord, phase == .idle, !wakeActive, !inConversation else { return }
      wakeActive = true
      status = "Say \"Hey Luotsi\" when you need me."
      await listener.listen(
        firstWordTimeout: 50,
        contextual: ["Hey Luotsi", "Luotsi", "Hey Lotsi"],
        onPartial: { _ in },
        onDone: { [weak self] text in
          guard let self, self.wakeActive else { return }
          self.wakeActive = false
          guard let text, let command = Self.afterWakeWord(text) else {
            self.scheduleWake()  // no wake word: keep waiting
            return
          }
          RemoteLog.send("wake: \"\(text)\"")
          if command.split(separator: " ").count >= 2 {
            self.inConversation = true
            self.ask(command)
          } else {
            self.listen()  // "Hey Luotsi" alone: ask what they need
          }
        })
    }
  }

  private func stopWake() {
    wakeToken += 1
    guard wakeActive else { return }
    wakeActive = false
    listener.cancel()
  }

  /// The words after the wake phrase, or nil if the text has no wake phrase.
  /// English recognition hears "Luotsi" in several ways.
  static func afterWakeWord(_ text: String) -> String? {
    let lower = text.lowercased()
    let names = ["luotsi", "lotsi", "lutsi", "lotsy", "lotsie", "lot see", "lots he", "lucy", "lootsie", "lutsy", "loki"]
    for name in names {
      guard let range = lower.range(of: name) else { continue }
      let before = lower[..<range.lowerBound]
      guard name == "luotsi" || before.contains("hey") || before.contains("hi") || before.contains("ok") else { continue }
      return String(lower[range.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines.union(.punctuationCharacters))
    }
    return nil
  }

  /// "Hey Luotsi, find me an energy drink" -> "an energy drink".
  static func drinkPhrase(from text: String) -> String {
    var t = text.trimmingCharacters(in: .whitespacesAndNewlines.union(.punctuationCharacters))
    for prefix in ["hey luotsi", "luotsi", "please", "can you", "could you", "find me", "get me", "bring me", "fetch me",
      "find", "get", "bring", "fetch", "grab me", "grab", "i want", "i'd like", "i would like"]
    {
      while t.lowercased().hasPrefix(prefix) {
        t = String(t.dropFirst(prefix.count)).trimmingCharacters(in: .whitespacesAndNewlines.union(.punctuationCharacters))
      }
    }
    return t.isEmpty ? "a drink" : t
  }

  /// Plays one ping in each ear, to check that sound reaches the glasses.
  func testPing() {
    audio.prepare()
    audio.ping(pan: -1, centered: false, unsure: false, volume: volume.gain)
    Task {
      try? await Task.sleep(for: .milliseconds(500))
      audio.ping(pan: 1, centered: true, unsure: false, volume: volume.gain)
    }
  }

  /// Ends the conversation quietly after a follow-up with no answer.
  private func endConversation() {
    inConversation = false
    phase = .idle
    status = "Pinch to talk to Luotsi."
    audio.ping(pan: 0, centered: false, unsure: true, volume: volume.gain * 0.6, frequency: 330)
    scheduleWake()
  }

  func stop() {
    fridgeStep = .none
    RouteGuide.shared.stop()
    inConversation = false
    listener.cancel()
    generation += 1
    finish("Stopped.")
  }

  private func refresh() async {
    isRefreshing = true
    let mine = generation
    let result = await look(wanted)
    isRefreshing = false
    lastLook = Date()
    guard mine == generation, phase == .following else { return }
    switch result {
    case .failure(let error):
      failures += 1
      if failures >= 3 { finish("\(error.localizedDescription) I have stopped following.") }
    case .success(let (reading, seen)):
      failures = 0
      let hadTarget = tracker != nil
      if place(reading, seen: seen), !hadTarget { status = reading.spoken }  // on screen only: no talk while walking
    }
  }

  /// Puts a tracker on the frame the model saw and catches it up to now.
  private func place(_ reading: LookReading, seen: GrayFrame) -> Bool {
    guard let target = reading.target else {
      debug = "model: \(reading.intent), \(reading.controls.count) found, no target"
      return false
    }
    guard let image = latest, let now = GrayFrame(image: image) else { return false }
    var candidate = PatchTracker(frame: seen, box: target.box)
    let error = candidate.update(frame: now, radius: 40)
    if error > lostError {
      // The view changed too much while the model was looking. Assume the target
      // is still roughly where it was seen and follow it from the current frame.
      candidate = PatchTracker(frame: now, box: target.box)
    }
    debug = String(format: "found %@ (%@), catch-up error %.0f", target.label, reading.confidence, error)
    targetLabel = target.label
    tracker = candidate
    targetBox = candidate.box
    unsure = reading.confidence == "unsure"
    lostSince = nil
    return true
  }

  private func look(_ request: String) async -> Result<(LookReading, GrayFrame), Error> {
    guard let image = latest, let gray = GrayFrame(image: image),
      let jpeg = image.jpegData(compressionQuality: 0.8)
    else {
      return .failure(LookError.message("No picture from the glasses yet. Start the preview first."))
    }
    guard let server = URL(string: serverAddress) else {
      return .failure(LookError.message("The server address is not valid."))
    }
    do {
      return .success((try await LookClient.look(
        jpeg: jpeg, request: request, history: history(), server: server), gray))
    } catch {
      return .failure(error)
    }
  }

  private func finish(_ message: String?) {
    phase = .idle
    handPoint = nil
    defer { scheduleWake() }
    reachedAt = nil
    wasNear = false
    defer { if message != nil { scheduleFollowUp(after: message ?? "") } }
    if let tracker, targetBox != nil {
      holdTracker = tracker
      holdUntil = Date().addingTimeInterval(8)
    } else {
      targetBox = nil
    }
    tracker = nil
    lostSince = nil
    if let message { announce(message) }
  }

  private func announce(_ text: String) {
    status = text
    audio.say(text)
    remember(text, fromUser: false)
  }

  /// The recent conversation for the model, without the current request and
  /// without short guidance words such as "Left" or "Listening…".
  private func history() -> [(fromUser: Bool, text: String)] {
    let lines = transcript.dropLast().filter { line in
      line.fromUser || (line.text.split(separator: " ").count > 3 && !line.text.hasPrefix("Looking."))
    }
    return Array(lines.suffix(8))
  }

  private func remember(_ text: String, fromUser: Bool) {
    if let last = transcript.last, last.fromUser == fromUser, last.text == text { return }
    transcript.append((fromUser, text))
    lastTranscriptChange = Date()
    if transcript.count > 8 { transcript.removeFirst(transcript.count - 8) }
  }
}
