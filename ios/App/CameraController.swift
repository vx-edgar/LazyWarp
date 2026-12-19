import AVFoundation
import UIKit
import LazyWarpProtocol

/// Applies the desktop's exposure, locks focus and white balance, streams previews and takes stills.
/// After the lock, any change of exposure, ISO or focus is reported once as settings_changed.
final class CameraController: NSObject, ObservableObject, AVCaptureVideoDataOutputSampleBufferDelegate, AVCapturePhotoCaptureDelegate {
    @Published var status = "Scan the QR code shown in LazyWarp on the computer"
    @Published var pairing: Pairing?
    let session = AVCaptureSession()
    private let link = Link()
    private let queue = DispatchQueue(label: "cam")
    private var device: AVCaptureDevice!
    private let photo = AVCapturePhotoOutput()
    private let video = AVCaptureVideoDataOutput()
    private let ciContext = CIContext()
    private var previewFps = 5.0, lastPreview = Date.distantPast, seq = 0
    private var locked: [String: Any]?
    private var reported = false
    private var observers: [NSKeyValueObservation] = []
    private var pendingIds: [Int64: String] = [:]

    func pair(_ url: String) {
        guard let p = Pairing(url: url) else { status = "Not a LazyWarp code"; return }
        configure()
        pairing = p
        link.onMessage = { [weak self] m in self?.queue.async { self?.handle(m) } }
        link.onClosed = { [weak self] why in DispatchQueue.main.async { self?.status = "Not connected: \(why)" } }
        link.open(p, hello: ["device": UIDevice.current.name, "model": UIDevice.current.model, "caps": caps()])
        set("Connecting…")
    }

    private func set(_ s: String) { DispatchQueue.main.async { self.status = s } }

    private func configure() {
        device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back)
        session.beginConfiguration()
        session.sessionPreset = .photo
        if let input = try? AVCaptureDeviceInput(device: device), session.canAddInput(input) { session.addInput(input) }
        if session.canAddOutput(photo) { session.addOutput(photo) }
        // ~12 MP is plenty for decoding; 48 MP stills would cost ~2 GB and minutes of Wi-Fi per projector
        let dims = device.activeFormat.supportedMaxPhotoDimensions.sorted { $0.width * $0.height < $1.width * $1.height }
        photo.maxPhotoDimensions = dims.last { Int($0.width) * Int($0.height) <= 12_600_000 } ?? dims[0]
        video.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarFullRange]
        video.setSampleBufferDelegate(self, queue: queue)
        if session.canAddOutput(video) { session.addOutput(video) }
        session.commitConfiguration()
        queue.async { self.session.startRunning() }
    }

    private func caps() -> [String: Any] {
        let f = device.activeFormat
        let d = photo.maxPhotoDimensions
        return ["manual_sensor": true, "iso_min": f.minISO, "iso_max": f.maxISO,
                "exp_min_ns": Int64(f.minExposureDuration.seconds * 1e9), "exp_max_ns": Int64(f.maxExposureDuration.seconds * 1e9),
                "still_w": d.width, "still_h": d.height]
    }

    private func handle(_ m: [String: Any]) {
        switch m["t"] as? String {
        case "welcome": set("Connected. Point the phone at the screen and keep it still.")
        case "preview": previewFps = m["fps"] as? Double ?? 5
        case "set_exposure":
            let ns = (m["exposure_ns"] as? NSNumber)?.int64Value ?? 16_666_667
            let iso = (m["iso"] as? NSNumber)?.floatValue ?? device.activeFormat.minISO
            try? device.lockForConfiguration()
            device.setExposureModeCustom(duration: CMTime(value: ns, timescale: 1_000_000_000),
                                         iso: min(max(iso, device.activeFormat.minISO), device.activeFormat.maxISO))
            device.unlockForConfiguration()
        case "lock": lock()
        case "unlock":
            locked = nil; observers = []; reported = false
            try? device.lockForConfiguration()
            device.exposureMode = .continuousAutoExposure; device.focusMode = .continuousAutoFocus
            device.whiteBalanceMode = .continuousAutoWhiteBalance
            device.unlockForConfiguration()
            set("Unlocked")
        case "capture":
            guard let id = m["id"] as? String else { return }
            let s = AVCapturePhotoSettings(format: [AVVideoCodecKey: AVVideoCodecType.jpeg, AVVideoCompressionPropertiesKey: [AVVideoQualityKey: 0.95]])
            s.maxPhotoDimensions = photo.maxPhotoDimensions
            pendingIds[s.uniqueID] = id
            photo.capturePhoto(with: s, delegate: self)
            set("Capturing — keep the phone still")
        default: break
        }
    }

    private func lock() {
        try? device.lockForConfiguration()
        device.setExposureModeCustom(duration: device.exposureDuration, iso: device.iso)
        device.setFocusModeLocked(lensPosition: device.lensPosition)
        device.setWhiteBalanceModeLocked(with: device.deviceWhiteBalanceGains)
        device.unlockForConfiguration()
        let g = device.deviceWhiteBalanceGains
        let l: [String: Any] = ["t": "locked", "exposure_ns": Int64(device.exposureDuration.seconds * 1e9), "iso": device.iso,
                                "lens_pos": device.lensPosition, "wb_gains": [g.redGain, g.greenGain, g.blueGain]]
        locked = l; reported = false
        let exp = device.exposureDuration.seconds, iso = device.iso, lens = device.lensPosition
        func off(_ a: Double, _ b: Double) -> Bool { abs(a - b) > 0.01 * max(abs(b), 1e-6) }
        observers = [
            device.observe(\.exposureDuration) { [weak self] d, _ in if off(d.exposureDuration.seconds, exp) { self?.report("exposure") } },
            device.observe(\.iso) { [weak self] d, _ in if off(Double(d.iso), Double(iso)) { self?.report("iso") } },
            device.observe(\.lensPosition) { [weak self] d, _ in if off(Double(d.lensPosition), Double(lens)) { self?.report("focus") } },
        ]
        link.send(l)
        set("Locked. Keep the phone still.")
    }

    func report(_ field: String) {
        guard locked != nil, !reported else { return }
        reported = true
        link.send(["t": "settings_changed", "field": field])
        set("Camera settings changed (\(field)) — lock again on the computer")
    }

    func captureOutput(_ o: AVCaptureOutput, didOutput sb: CMSampleBuffer, from c: AVCaptureConnection) {
        guard Date().timeIntervalSince(lastPreview) >= 1 / previewFps, let px = CMSampleBufferGetImageBuffer(sb) else { return }
        lastPreview = Date()
        let img = CIImage(cvPixelBuffer: px)
        let scaled = img.transformed(by: CGAffineTransform(scaleX: 640 / img.extent.width, y: 640 / img.extent.width))
        guard let jpeg = ciContext.jpegRepresentation(of: scaled, colorSpace: CGColorSpaceCreateDeviceRGB(),
                                                      options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.7]) else { return }
        seq += 1
        link.sendBinary(["t": "preview", "seq": seq, "ts_ms": Int(Date().timeIntervalSince1970 * 1000)], jpeg)
    }

    func photoOutput(_ o: AVCapturePhotoOutput, didFinishProcessingPhoto p: AVCapturePhoto, error: Error?) {
        guard let id = pendingIds.removeValue(forKey: p.resolvedSettings.uniqueID), let data = p.fileDataRepresentation() else { return }
        link.sendBinary(["t": "still", "id": id], data)
    }
}
