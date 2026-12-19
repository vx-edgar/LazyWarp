// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "LazyWarpProtocol",
    platforms: [.iOS(.v17), .macOS(.v13)],
    products: [.library(name: "LazyWarpProtocol", targets: ["LazyWarpProtocol"])],
    targets: [
        .target(name: "LazyWarpProtocol"),
        .testTarget(name: "LazyWarpProtocolTests", dependencies: ["LazyWarpProtocol"],
                    resources: [.copy("still_x_abc.bin")]),
    ]
)
