import Foundation
import LazyWarpProtocol

/// WebSocket to the desktop LazyWarp app.
final class Link {
    private var task: URLSessionWebSocketTask?
    var onMessage: ([String: Any]) -> Void = { _ in }
    var onClosed: (String) -> Void = { _ in }

    func open(_ p: Pairing, hello: [String: Any]) {
        task = URLSession.shared.webSocketTask(with: URL(string: "ws://\(p.host):\(p.port)")!)
        task?.maximumMessageSize = 64 << 20
        task?.resume()
        var h = hello
        h["t"] = "hello"; h["token"] = p.token
        send(h)
        receive()
    }

    func send(_ obj: [String: Any]) {
        guard let d = try? JSONSerialization.data(withJSONObject: obj), let s = String(data: d, encoding: .utf8) else { return }
        task?.send(.string(s)) { _ in }
    }

    func sendBinary(_ header: [String: Any], _ payload: Data) {
        guard let h = try? JSONSerialization.data(withJSONObject: header) else { return }
        task?.send(.data(WireFormat.encodeBinary(header: h, payload: payload))) { _ in }
    }

    private func receive() {
        task?.receive { [weak self] result in
            guard let self else { return }
            switch result {
            case .failure(let e): self.onClosed("connection lost: \(e.localizedDescription)")
            case .success(.string(let s)):
                if let d = s.data(using: .utf8), let m = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] {
                    if m["t"] as? String == "refuse" { self.onClosed(m["reason"] as? String ?? "refused"); return }
                    self.onMessage(m)
                }
                self.receive()
            default: self.receive()
            }
        }
    }
}
