import Foundation

/// Pairing data from the desktop QR code: lazywarp://pair?h=HOST&p=PORT&k=TOKEN
public struct Pairing: Equatable {
    public let host: String, port: Int, token: String
    public init(host: String, port: Int, token: String) { self.host = host; self.port = port; self.token = token }
    public init?(url: String) {
        guard let c = URLComponents(string: url), c.scheme == "lazywarp", let q = c.queryItems,
              let h = q.first(where: { $0.name == "h" })?.value,
              let p = q.first(where: { $0.name == "p" })?.value.flatMap(Int.init),
              let k = q.first(where: { $0.name == "k" })?.value else { return nil }
        self.init(host: h, port: p, token: k)
    }
}

/// Same wire format as lazywarp/phone/protocol.py: u32 big-endian header length | JSON header | payload.
public enum WireFormat {
    public struct Malformed: Error {}

    public static func encodeBinary(header: Data, payload: Data) -> Data {
        var n = UInt32(header.count).bigEndian
        var out = Data(bytes: &n, count: 4)
        out.append(header); out.append(payload)
        return out
    }

    public static func decodeBinary(_ data: Data) throws -> (Data, Data) {
        guard data.count >= 4 else { throw Malformed() }
        let b = [UInt8](data.prefix(4))
        let n = Int(b[0]) << 24 | Int(b[1]) << 16 | Int(b[2]) << 8 | Int(b[3])
        guard data.count >= 4 + n else { throw Malformed() }
        let start = data.startIndex
        return (data.subdata(in: start + 4 ..< start + 4 + n), data.subdata(in: start + 4 + n ..< data.endIndex))
    }
}
