// Luotsi: venue navigation. Asks the Luotsi server where the wearer is on the venue map
// and what to say next. The server forwards to the mapping service (luotsi/py).
//
// The loop, about once a second while guiding:
//   1. take the newest frame from the glasses as JPEG
//   2. `WorldClient.localize(jpeg:, yaw: headYaw.yaw, to: "lockers", server:)`
//   3. if `guidance.speak`, say `guidance.say`
//   4. drive the stereo ping from `guidance.relativeBearing` (radians: 0 ahead, positive left;
//      nil on stairs and on arrival: no ping then)
//   5. `fix == nil` means lost: say nothing new, keep sending frames
//
// The API is described in luotsi/py/README.md ("For the phone").

import Foundation

/// Where the wearer is: the matched keyframe of the venue map. Mirrors `Fix` in luotsi/src/domain/venue.ts.
struct WorldFix: Codable, Sendable {
  var mapId: String
  var keyframe: Int
  var similarity: Double
  /// Head heading on the map, radians counter-clockwise from +x, when known.
  var heading: Double?
  var t: Double
}

/// The steadied position on the map. `held` is true when this frame gave no confirmed
/// position and the answer is the last good one.
struct WorldPose: Codable, Sendable {
  var position: [Double]
  var heading: Double
  var held: Bool
  var keyframe: Int
}

/// The turn card for the display. `icon` is one of arrow_up, arrow_left, arrow_right,
/// turn_around, check, reroute.
struct WorldCard: Codable, Sendable {
  var heading: String
  var icon: String
  var image: String?
  var meta: String
}

/// The next instruction towards the chosen place.
struct WorldGuidance: Decodable, Sendable {
  var card: WorldCard
  /// The sentence for this moment. Say it only when `speak` is true.
  var say: String
  /// True when the sentence is new or due again. The server decides, so the voice does
  /// not repeat itself every second.
  var speak: Bool
  var arrived: Bool
  var remainingMetres: Double
  /// Where to walk relative to the head, radians: 0 ahead, positive to the left.
  var relativeBearing: Double?
  var hazards: [String]
  /// True in a stairwell: the instruction is to follow the stairs, and there is no bearing.
  var onStairs: Bool
  /// Metres to someone standing in the way, when the server sees one.
  var blockedMetres: Double?

  private enum CodingKeys: String, CodingKey {
    case card, say, speak, arrived, remainingMetres, relativeBearing, hazards, onStairs, blockedMetres
  }

  init(from decoder: Decoder) throws {
    let values = try decoder.container(keyedBy: CodingKeys.self)
    card = try values.decode(WorldCard.self, forKey: .card)
    say = try values.decode(String.self, forKey: .say)
    speak = try values.decodeIfPresent(Bool.self, forKey: .speak) ?? false
    arrived = try values.decodeIfPresent(Bool.self, forKey: .arrived) ?? false
    remainingMetres = try values.decodeIfPresent(Double.self, forKey: .remainingMetres) ?? 0
    relativeBearing = try values.decodeIfPresent(Double.self, forKey: .relativeBearing)
    hazards = try values.decodeIfPresent([String].self, forKey: .hazards) ?? []
    onStairs = try values.decodeIfPresent(Bool.self, forKey: .onStairs) ?? false
    blockedMetres = try values.decodeIfPresent(Double.self, forKey: .blockedMetres)
  }
}

/// The answer to one frame.
struct WorldAnswer: Decodable, Sendable {
  /// nil when the wearer is lost: nothing on the map matched, or no match was confirmed lately.
  var fix: WorldFix?
  var pose: WorldPose?
  /// nil when no destination was sent, when lost, or when no route exists.
  var guidance: WorldGuidance?
}

/// One place a free-text search found.
struct WorldHit: Decodable, Sendable {
  var query: String
  var score: Double
  /// The keyframe to walk to: pass it as `toKeyframe`.
  var keyframe: Int
  /// "text": printed text matched. "caption": the description matched. "look": the image matched.
  var how: String
  var verified: Bool
  var caption: String
}

struct WorldFound: Decodable, Sendable {
  var query: String
  /// False when nothing in the venue map matches well enough to walk to.
  var found: Bool
  var hits: [WorldHit]
}

/// The last half metre: where the thing is, for the hand when it is in view.
struct WorldReach: Decodable, Sendable {
  /// False when the thing is not in this frame.
  var found: Bool
  /// "Move your hand a little left." or "The can is left and a little down."
  var say: String
  /// The thing's box: x0, y0, x1, y1 as fractions of the frame.
  var box: [Double]?
  /// The hand's box, when a hand is in view.
  var hand: [Double]?
  /// How far right and how far down the thing is from the hand (or from the middle of
  /// the view), -1 to 1. For a tone or a haptic cue.
  var dx: Double?
  var dy: Double?
  /// True when the hand is on the thing.
  var onTarget: Bool
}

enum WorldError: LocalizedError {
  case unreachable
  /// The server answered with an error. `code` is its `error` field, such as "no_world".
  case server(status: Int, code: String?, message: String?)
  case unreadable

  var errorDescription: String? {
    switch self {
    case .unreachable:
      return "I cannot reach the server. Check that the phone and the laptop are on the same network."
    case .server(_, let code, let message):
      if code == "no_world" { return "Venue navigation is not set up on the server." }
      return message ?? "The venue service did not answer. Try again."
    case .unreadable:
      return "The server sent an answer I could not read."
    }
  }
}

enum WorldClient {
  /// Sends one JPEG frame. `t` is Unix time in seconds. `yaw` is the head yaw from
  /// `HeadYawIntegrator`, radians. `to` is a place id from the venue map; for something
  /// that is not a place, call `find` and pass the hit's keyframe as `toKeyframe`.
  static func localize(
    jpeg: Data, t: TimeInterval = Date().timeIntervalSince1970, yaw: Double? = nil,
    to: String? = nil, toKeyframe: Int? = nil, server: URL
  ) async throws -> WorldAnswer {
    var items = [URLQueryItem(name: "t", value: String(t))]
    if let yaw { items.append(URLQueryItem(name: "yaw", value: String(yaw))) }
    if let to { items.append(URLQueryItem(name: "to", value: to)) }
    if let toKeyframe { items.append(URLQueryItem(name: "to_keyframe", value: String(toKeyframe))) }
    var request = try request("api/world/localize", items: items, server: server)
    request.httpMethod = "POST"
    request.setValue("image/jpeg", forHTTPHeaderField: "content-type")
    request.httpBody = jpeg
    return try await send(request)
  }

  /// Hand guidance at the destination. `label` is a plain word for the thing: "can", "handle".
  static func reach(jpeg: Data, label: String, server: URL) async throws -> WorldReach {
    var request = try request(
      "api/world/reach", items: [URLQueryItem(name: "label", value: label)], server: server)
    request.httpMethod = "POST"
    request.setValue("image/jpeg", forHTTPHeaderField: "content-type")
    request.httpBody = jpeg
    return try await send(request)
  }

  /// Where in the venue is this? Free text: "the lockers", "Hype Yoga", "a fire extinguisher".
  static func find(query: String, top: Int = 3, server: URL) async throws -> WorldFound {
    let items = [URLQueryItem(name: "q", value: query), URLQueryItem(name: "top", value: String(top))]
    return try await send(try request("api/world/find", items: items, server: server))
  }

  private static func request(_ path: String, items: [URLQueryItem], server: URL) throws -> URLRequest {
    guard var parts = URLComponents(url: server.appendingPathComponent(path), resolvingAgainstBaseURL: false)
    else { throw WorldError.unreachable }
    parts.queryItems = items
    guard let url = parts.url else { throw WorldError.unreachable }
    var request = URLRequest(url: url)
    request.timeoutInterval = 8
    return request
  }

  private static func send<Answer: Decodable>(_ request: URLRequest) async throws -> Answer {
    let data: Data
    let response: URLResponse
    do {
      (data, response) = try await URLSession.shared.data(for: request)
    } catch {
      throw WorldError.unreachable
    }
    guard let http = response as? HTTPURLResponse else { throw WorldError.unreachable }
    guard http.statusCode == 200 else {
      let body = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
      throw WorldError.server(
        status: http.statusCode, code: body?["error"] as? String, message: body?["message"] as? String)
    }
    do {
      return try JSONDecoder().decode(Answer.self, from: data)
    } catch {
      throw WorldError.unreadable
    }
  }
}
