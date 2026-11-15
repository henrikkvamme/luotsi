// Luotsi: sends short text events to the laptop's log, so problems on the
// glasses can be diagnosed without reading the phone screen.

import Foundation

enum RemoteLog {
  nonisolated static func send(_ text: String) {
    let address = UserDefaults.standard.string(forKey: "luotsi.server") ?? "http://10.0.41.94:3210"
    guard let url = URL(string: address)?.appendingPathComponent("api/log") else { return }
    var request = URLRequest(url: url)
    request.httpMethod = "POST"
    request.httpBody = Data(text.utf8)
    request.timeoutInterval = 5
    URLSession.shared.dataTask(with: request).resume()
  }
}
