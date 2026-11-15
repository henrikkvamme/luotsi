// Fingertip: asks the team's server (which calls Claude) what is in one frame.

import UIKit

/// A rectangle as fractions of the frame, 0 to 1.
struct Box: Codable, Sendable {
  var x: Double
  var y: Double
  var w: Double
  var h: Double
}

/// The server's answer for one frame and one request. Mirrors `src/lib/panel.ts`.
struct LookReading: Codable, Sendable {
  struct Control: Codable, Sendable {
    var label: String
    var box: Box
  }

  var intent: String
  var controls: [Control]
  var targetIndex: Double?
  var surface: String?
  var confidence: String
  var spoken: String

  /// The control to guide the user to, if there is a usable one.
  var target: Control? {
    guard let raw = targetIndex, raw >= 0, raw == raw.rounded() else { return nil }
    let index = Int(raw)
    guard index < controls.count else { return nil }
    var control = controls[index]
    let x = min(max(control.box.x, 0), 1)
    let y = min(max(control.box.y, 0), 1)
    control.box = Box(x: x, y: y, w: min(max(control.box.w, 0), 1 - x), h: min(max(control.box.h, 0), 1 - y))
    return control.box.w > 0 && control.box.h > 0 ? control : nil
  }
}

/// Whether the wearer now holds the thing they asked for.
struct HoldCheck: Codable, Sendable {
  var holding: String
  var spoken: String
}

enum LookError: LocalizedError {
  case message(String)

  var errorDescription: String? {
    switch self {
    case .message(let text): return text
    }
  }
}

enum LookClient {
  /// Sends one JPEG and the request. The frame is not stored on either side.
  static func look(
    jpeg: Data, request: String, history: [(fromUser: Bool, text: String)] = [], server: URL
  ) async throws -> LookReading {
    try await post(
      "api/look",
      body: [
        "image": jpeg.base64EncodedString(), "request": request,
        "history": history.map { ["fromUser": $0.fromUser, "text": String($0.text.prefix(400))] },
      ],
      server: server)
  }

  /// Asks whether the hand in the frame holds the thing that was asked for.
  /// `mode` "hold": is it in the hand. "arrive": has the wearer reached or gone through it.
  static func check(
    jpeg: Data, request: String, label: String, mode: String = "hold", server: URL
  ) async throws -> HoldCheck {
    try await post(
      "api/check",
      body: ["image": jpeg.base64EncodedString(), "request": request, "label": label, "mode": mode],
      server: server)
  }

  private static func post<Answer: Decodable>(
    _ path: String, body: [String: Any], server: URL
  ) async throws -> Answer {
    var urlRequest = URLRequest(url: server.appendingPathComponent(path))
    urlRequest.httpMethod = "POST"
    urlRequest.timeoutInterval = 35
    urlRequest.setValue("application/json", forHTTPHeaderField: "content-type")
    urlRequest.httpBody = try JSONSerialization.data(withJSONObject: body)

    let data: Data
    let response: URLResponse
    do {
      (data, response) = try await URLSession.shared.data(for: urlRequest)
    } catch {
      throw LookError.message("I cannot reach the server. Check that the phone and the laptop are on the same network.")
    }
    guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
      let body = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
      throw LookError.message(body?["message"] as? String ?? "Could not read the view. Try again.")
    }
    do {
      return try JSONDecoder().decode(Answer.self, from: data)
    } catch {
      throw LookError.message("The server sent an answer I could not read.")
    }
  }
}
