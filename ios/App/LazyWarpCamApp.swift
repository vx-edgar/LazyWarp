import SwiftUI
import LazyWarpProtocol

@main
struct LazyWarpCamApp: App {
    @StateObject private var camera = CameraController()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            ZStack(alignment: .topLeading) {
                CameraPreview(session: camera.session).ignoresSafeArea()
                if camera.pairing == nil {
                    QRScanner { url in camera.pair(url) }.ignoresSafeArea()
                }
                Text(camera.status)
                    .padding(12).background(.black.opacity(0.6)).foregroundStyle(.white).padding()
            }
            .onAppear { UIApplication.shared.isIdleTimerDisabled = true }
            .onChange(of: phase) { _, p in if p != .active { camera.report("background") } }
        }
    }
}
