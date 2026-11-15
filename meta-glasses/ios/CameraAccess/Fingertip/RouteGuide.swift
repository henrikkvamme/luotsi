// Luotsi: teach-and-repeat routes. Walk a route once while Luotsi stores what
// the glasses see every ~0.7 s and where you turned. Later, "guide me to the
// fridge" finds where you are along that walk from the camera and tells you
// each turn just before you reach it. No map, no server: it runs on the phone.

import Foundation
import UIKit
import Vision

struct RouteKeyframe: Codable {
  var t: Double  // seconds since the start of the teach walk
  var heading: Double  // degrees, left positive (from the glasses' gyroscope)
  var turn: String?  // "left" or "right" when a turn starts here
  var hazard: String?  // "door" or "stairs" when the wearer must watch their step here
  var person: Bool?  // someone is expected to cross in front here: wait, then go on
}

struct RouteFile: Codable {
  var name: String
  var created: Date
  var keyframes: [RouteKeyframe]
  var turnsMarkedByHand: Bool
}

@Observable
@MainActor
final class RouteGuide {
  static let shared = RouteGuide()

  enum Mode: Equatable { case idle, teaching, guiding }

  private(set) var mode: Mode = .idle
  private(set) var status = ""
  var routeName: String = UserDefaults.standard.string(forKey: "luotsi.routeName") ?? "fridge" {
    didSet { UserDefaults.standard.set(routeName, forKey: "luotsi.routeName") }
  }

  // Teaching
  private var taught: [RouteKeyframe] = []
  private var taughtPrints: [VNFeaturePrintObservation] = []
  private var manualTurns: [Int: String] = [:]
  private var manualHazards: [Int: String] = [:]
  private var manualPersons: Set<Int> = []
  /// Marks in the order they were made, for undo.
  private var markHistory: [(kind: String, index: Int)] = []
  private var personHoldUntil = Date.distantPast
  private var personHoldStarted = Date.distantPast
  private var waitedPersons: Set<Int> = []
  private var warnedHazards: Set<Int> = []
  private var reassureIndex = 0
  private var teachStart = Date()

  // Guiding
  private var route: RouteFile?
  private var prints: [VNFeaturePrintObservation] = []
  private var position = 0
  private var pendingJump: (index: Int, count: Int)?
  private var announcedSoon: Set<Int> = []
  private var announcedNow: Set<Int> = []
  private var lastReassure = Date.distantPast
  private var onArrive: ((String) -> Void)?
  private var say: ((String) -> Void)?

  private var busy = false
  /// Someone close in front: guidance pauses with "Stop" until they have passed.
  private var personAhead = false
  private var clearCount = 0
  private var lastSample = Date.distantPast
  private let interval = 0.7

  // MARK: - Storage

  private static var folder: URL {
    FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
      .appendingPathComponent("routes", isDirectory: true)
  }

  private static func slug(_ name: String) -> String {
    let lower = name.lowercased().trimmingCharacters(in: .whitespaces)
    return lower.isEmpty ? "route" : lower.replacingOccurrences(of: " ", with: "-")
  }

  /// Names of the saved routes.
  static func savedNames() -> [String] {
    let names = (try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? []
    return names.filter { FileManager.default.fileExists(atPath: folder.appendingPathComponent("\($0)/route.json").path) }
  }

  /// The saved route a spoken request asks for, if any: "guide me to the fridge".
  static func routeAsked(in text: String) -> String? {
    let lower = text.lowercased()
    let names = savedNames()
    let verbs = ["guide", "take me", "go to", "get to", "navigate", "way to", "lead me", "bring me", "walk me"]
    if verbs.contains(where: { lower.contains($0) }),
      let named = names.first(where: { lower.contains($0.replacingOccurrences(of: "-", with: " ")) })
    {
      return named
    }
    // "Find me an energy drink": a drink request starts the route that ends at the drinks.
    guard wantsDrink(lower) else { return nil }
    let drinkWords = ["drink", "cooler", "fridge", "can", "soda", "bar", "kitchen"]
    return names.first(where: { name in drinkWords.contains { name.contains($0) } })
      ?? (names.count == 1 ? names[0] : nil)
  }

  /// True for requests such as "find me an energy drink" or "get me a soda".
  static func wantsDrink(_ lower: String) -> Bool {
    let asks = ["find", "get me", "bring", "fetch", "i want", "i'd like", "i would like", "grab", "take me", "guide"]
    let drinks = ["drink", "energy", "soda", "cola", "coke", "can", "beer", "water", "juice", "red bull", "hell", "pepsi"]
    return asks.contains { lower.contains($0) } && drinks.contains { lower.contains($0) }
  }

  // MARK: - Teaching

  func startTeaching() {
    taught = []
    taughtPrints = []
    manualTurns = [:]
    manualHazards = [:]
    manualPersons = []
    markHistory = []
    teachStart = Date()
    mode = .teaching
    status = "Teaching \"\(routeName)\". Walk the route at a normal pace, head forward."
  }

  func markTurn(_ direction: String) {
    guard mode == .teaching else { return }
    let index = max(0, taught.count - 1)
    manualTurns[index] = direction
    markHistory.append(("turn", index))
    status = "Marked a \(direction) turn at step \(index)."
  }

  func markHazard(_ kind: String) {
    guard mode == .teaching else { return }
    let index = max(0, taught.count - 1)
    manualHazards[index] = kind
    markHistory.append(("hazard", index))
    status = "Marked \(kind) at step \(index)."
  }

  func markPerson() {
    guard mode == .teaching else { return }
    let index = max(0, taught.count - 1)
    manualPersons.insert(index)
    markHistory.append(("person", index))
    status = "Marked: a person crosses at step \(index)."
  }

  func undoMark() {
    guard mode == .teaching, let last = markHistory.popLast() else { return }
    switch last.kind {
    case "turn": manualTurns[last.index] = nil
    case "hazard": manualHazards[last.index] = nil
    default: manualPersons.remove(last.index)
    }
    status = "Removed the \(last.kind) mark at step \(last.index)."
  }

  func finishTeaching() {
    guard mode == .teaching else { return }
    mode = .idle
    guard taught.count >= 5 else {
      status = "Too short to save. Walk for longer."
      return
    }
    var keyframes = taught
    let byHand = !manualTurns.isEmpty
    if byHand {
      for (i, d) in manualTurns where i < keyframes.count { keyframes[i].turn = d }
    } else {
      for (i, d) in Self.detectTurns(keyframes) { keyframes[i].turn = d }
    }
    for (i, kind) in manualHazards where i < keyframes.count { keyframes[i].hazard = kind }
    for i in manualPersons where i < keyframes.count { keyframes[i].person = true }
    let file = RouteFile(name: routeName, created: Date(), keyframes: keyframes, turnsMarkedByHand: byHand)
    let dir = Self.folder.appendingPathComponent(Self.slug(routeName), isDirectory: true)
    do {
      try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
      let encoder = JSONEncoder()
      encoder.outputFormatting = [.prettyPrinted]
      encoder.dateEncodingStrategy = .iso8601
      try encoder.encode(file).write(to: dir.appendingPathComponent("route.json"))
      let data = try NSKeyedArchiver.archivedData(withRootObject: taughtPrints, requiringSecureCoding: true)
      try data.write(to: dir.appendingPathComponent("prints.bin"))
      let turns = keyframes.compactMap(\.turn)
      let hazards = keyframes.compactMap(\.hazard)
      let persons = keyframes.filter { $0.person == true }.count
      status = "Saved \"\(routeName)\": \(keyframes.count) steps, \(Int(keyframes.last?.t ?? 0)) s, turns: "
        + (turns.isEmpty ? "none" : turns.joined(separator: ", "))
        + (hazards.isEmpty ? "" : "; \(hazards.joined(separator: ", "))")
        + (persons == 0 ? "" : "; \(persons) person crossing")
      RemoteLog.send("route: \(status)")
    } catch {
      status = "Could not save: \(error.localizedDescription)"
    }
  }

  /// Turns from the gyroscope heading: a change of more than 55 degrees within
  /// about 3 seconds, one turn per 4 seconds.
  private static func detectTurns(_ k: [RouteKeyframe]) -> [Int: String] {
    var found: [Int: String] = [:]
    let w = 2
    var i = w
    while i < k.count - w {
      let delta = k[i + w].heading - k[i - w].heading
      if abs(delta) > 55 {
        // The centre of the change.
        var best = i
        var bestRate = 0.0
        for j in max(1, i - w)...min(k.count - 2, i + w) {
          let r = abs(k[j + 1].heading - k[j - 1].heading)
          if r > bestRate { bestRate = r; best = j }
        }
        found[best] = delta > 0 ? "left" : "right"
        i = best + 6
      } else {
        i += 1
      }
    }
    return found
  }

  // MARK: - Guiding

  /// Starts guidance on a saved route. `say` speaks; `onArrive` is called at the end.
  func startGuiding(_ name: String, say: @escaping (String) -> Void, onArrive: @escaping (String) -> Void) -> Bool {
    let dir = Self.folder.appendingPathComponent(Self.slug(name), isDirectory: true)
    guard
      let json = try? Data(contentsOf: dir.appendingPathComponent("route.json")),
      let bin = try? Data(contentsOf: dir.appendingPathComponent("prints.bin"))
    else { return false }
    let decoder = JSONDecoder()
    decoder.dateDecodingStrategy = .iso8601
    guard
      let file = try? decoder.decode(RouteFile.self, from: json),
      // The array form of this call rejects the prints' nested time ranges; listing the classes works.
      let loaded = (try? NSKeyedUnarchiver.unarchivedObject(
        ofClasses: [NSArray.self, VNFeaturePrintObservation.self], from: bin)) as? [VNFeaturePrintObservation],
      loaded.count == file.keyframes.count
    else {
      RemoteLog.send("route: could not load \(name)")
      return false
    }
    route = file
    prints = loaded
    position = 0
    pendingJump = nil
    announcedSoon = []
    announcedNow = []
    warnedHazards = []
    personAhead = false
    clearCount = 0
    waitedPersons = []
    reassureIndex = 0
    lastReassure = Date()
    self.say = say
    self.onArrive = onArrive
    mode = .guiding
    status = "Guiding to \(file.name): step 0 of \(file.keyframes.count)"
    return true
  }

  func stop() {
    mode = .idle
    route = nil
    prints = []
    status = ""
  }

  // MARK: - Frames

  /// Called with each glasses frame. Samples about every 0.7 s.
  func frame(_ image: UIImage) {
    guard mode != .idle, !busy, Date().timeIntervalSince(lastSample) >= interval else { return }
    lastSample = Date()
    busy = true
    let heading = GlassesMotion.shared.headingDegrees
    let guiding = mode == .guiding
    Task.detached(priority: .userInitiated) {
      let print = Self.featurePrint(image)
      let person = guiding ? Self.personInPath(image) : false
      await MainActor.run {
        RouteGuide.shared.busy = false
        guard let print else { return }
        if guiding, RouteGuide.shared.checkPerson(person) { return }
        RouteGuide.shared.handle(print, heading: heading)
      }
    }
  }

  private func handle(_ print: VNFeaturePrintObservation, heading: Double) {
    switch mode {
    case .teaching:
      taught.append(RouteKeyframe(t: Date().timeIntervalSince(teachStart), heading: heading, turn: nil))
      taughtPrints.append(print)
      status = String(format: "Teaching \"%@\": %d steps, heading %+.0f°", routeName, taught.count, heading)
    case .guiding:
      locate(print)
    case .idle:
      break
    }
  }

  /// Finds the best match near the current position. Moves forward freely,
  /// back only a little, and needs two frames in a row for a big jump.
  private func locate(_ print: VNFeaturePrintObservation) {
    guard let route else { return }
    let n = prints.count
    let lo = max(0, position - 2)
    let hi = min(n - 1, position + 10)
    var best = position
    var bestDistance = Float.greatestFiniteMagnitude
    for i in lo...hi {
      var d: Float = 0
      if (try? print.computeDistance(&d, to: prints[i])) != nil, d < bestDistance {
        bestDistance = d
        best = i
      }
    }
    if best - position > 3 {
      if let p = pendingJump, abs(p.index - best) <= 2 {
        position = best
        pendingJump = nil
      } else {
        pendingJump = (best, 1)
      }
    } else if best >= position - 1 {
      position = max(position, best)
      pendingJump = nil
    }
    status = String(format: "Guiding to %@: step %d of %d (match %.2f)", route.name, position, n, bestDistance)
    RemoteLog.send(String(format: "route: at %d/%d best %d d %.3f", position, n, best, bestDistance))
    announce(route)
  }

  private func announce(_ route: RouteFile) {
    let n = route.keyframes.count
    // Arrival: within the last two steps.
    if position >= n - 2 {
      let name = route.name
      stop()
      onArrive?(name)
      return
    }
    // A door or threshold just ahead.
    if let spot = route.keyframes.indices.first(where: {
      $0 >= position && $0 - position <= 3 && route.keyframes[$0].hazard != nil
    }), !warnedHazards.contains(spot) {
      warnedHazards.insert(spot)
      say?(route.keyframes[spot].hazard == "stairs"
        ? "Stairs ahead. Slow down and watch your step."
        : "Door ahead. Watch your step at the threshold.")
      lastReassure = Date()
      return
    }
    // The next turn ahead of the current position.
    if let next = route.keyframes.indices.first(where: { $0 >= position && route.keyframes[$0].turn != nil }),
      let direction = route.keyframes[next].turn
    {
      let ahead = next - position
      if ahead <= 1, !announcedNow.contains(next) {
        announcedNow.insert(next)
        announcedSoon.insert(next)
        say?("Turn \(direction) now.")
        lastReassure = Date()
        return
      }
      if ahead <= 4, !announcedSoon.contains(next) {
        announcedSoon.insert(next)
        say?("In a few steps, turn \(direction).")
        lastReassure = Date()
        return
      }
    }
    // Regular reassurance between instructions, so silence never means "lost".
    if Date().timeIntervalSince(lastReassure) > 5 {
      lastReassure = Date()
      let left = n - position
      let lines = [
        "Keep walking straight.",
        "You're on track. Keep going.",
        left < 12 ? "Almost there." : "Straight ahead.",
      ]
      say?(lines[reassureIndex % lines.count])
      reassureIndex += 1
    }
  }

  /// Says "Stop" when someone is close in front, "Go on" once they have passed.
  /// Returns true while guidance should stay paused.
  private func checkPerson(_ inPath: Bool) -> Bool {
    let now = Date()
    // A crossing marked while teaching: wait here even if the camera misses the person.
    if !personAhead, let route,
      let spot = route.keyframes.indices.first(where: {
        $0 >= position && $0 - position <= 1 && route.keyframes[$0].person == true
      }), !waitedPersons.contains(spot)
    {
      waitedPersons.insert(spot)
      startWait(holdFor: 2.5, reason: "marked crossing at \(spot)")
      return true
    }
    if !personAhead {
      guard inPath else { return false }
      startWait(holdFor: 0, reason: "person ahead")
      return true
    }
    // Waiting: go on once nobody is in the way for about 1.4 s and the marked
    // wait is over. Never wait more than 10 s for someone standing still.
    clearCount = inPath ? 0 : clearCount + 1
    let waitedTooLong = now.timeIntervalSince(personHoldStarted) > 10
    if (clearCount >= 2 && now >= personHoldUntil) || waitedTooLong {
      personAhead = false
      lastReassure = now
      say?("Clear. Go on.")
      RemoteLog.send("route: clear, go on")
      return false
    }
    return true
  }

  private func startWait(holdFor seconds: Double, reason: String) {
    personAhead = true
    clearCount = 0
    personHoldStarted = Date()
    personHoldUntil = Date().addingTimeInterval(seconds)
    lastReassure = Date()
    say?("Wait.")
    RemoteLog.send("route: \(reason), wait")
  }

  /// A person taking up a large part of the view, near the middle: close and in the way.
  nonisolated private static func personInPath(_ image: UIImage) -> Bool {
    guard let cg = image.cgImage else { return false }
    let request = VNDetectHumanRectanglesRequest()
    request.upperBodyOnly = false
    try? VNImageRequestHandler(cgImage: cg, orientation: .up).perform([request])
    return (request.results ?? []).contains { h in
      let box = h.boundingBox
      return h.confidence > 0.5 && box.height > 0.45 && box.midX > 0.2 && box.midX < 0.8
    }
  }

  nonisolated private static func featurePrint(_ image: UIImage) -> VNFeaturePrintObservation? {
    guard let cg = image.cgImage else { return nil }
    let request = VNGenerateImageFeaturePrintRequest()
    try? VNImageRequestHandler(cgImage: cg, orientation: .up).perform([request])
    return request.results?.first
  }
}
