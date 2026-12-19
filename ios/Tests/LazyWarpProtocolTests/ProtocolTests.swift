import XCTest
@testable import LazyWarpProtocol

final class ProtocolTests: XCTestCase {
    func fixture() throws -> Data {
        try Data(contentsOf: Bundle.module.url(forResource: "still_x_abc", withExtension: "bin")!)
    }

    func testDecodesPythonFixture() throws {
        let (header, payload) = try WireFormat.decodeBinary(try fixture())
        XCTAssertEqual(String(data: header, encoding: .utf8), #"{"t":"still","id":"x"}"#)
        XCTAssertEqual(payload, Data("abc".utf8))
    }

    func testEncodesLikePython() throws {
        XCTAssertEqual(WireFormat.encodeBinary(header: Data(#"{"t":"still","id":"x"}"#.utf8), payload: Data("abc".utf8)), try fixture())
    }

    func testParsesPairingURL() throws {
        let p = try XCTUnwrap(Pairing(url: "lazywarp://pair?h=192.168.1.5&p=47800&k=abc"))
        XCTAssertEqual(p, Pairing(host: "192.168.1.5", port: 47800, token: "abc"))
    }
}
