package app.lazywarp.cam

import android.Manifest
import android.annotation.SuppressLint
import android.content.pm.PackageManager
import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import android.hardware.camera2.*
import android.media.ImageReader
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.view.Gravity
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import kotlin.math.abs

/**
 * Phone side of LazyWarp: shows the camera, streams small previews, applies the desktop's exposure,
 * locks focus/white balance and takes full-resolution stills on command. Reports any change after the lock.
 */
class CameraActivity : ComponentActivity() {
    private lateinit var link: Link
    private lateinit var status: TextView
    private lateinit var surface: SurfaceView
    private val thread = HandlerThread("cam").apply { start() }
    private val bg = Handler(thread.looper)

    private lateinit var manager: CameraManager
    private lateinit var cameraId: String
    private lateinit var chars: CameraCharacteristics
    private var device: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private lateinit var previewReader: ImageReader
    private lateinit var stillReader: ImageReader

    private var manual: Pair<Long, Int>? = null   // exposure ns, ISO set by the desktop
    private var locked: JSONObject? = null         // values at lock time
    private var lastResult: TotalCaptureResult? = null
    private var reportedChange = false
    private var previewFps = 5
    private var lastPreviewMs = 0L
    private var previewSeq = 0
    private val stillIds = HashMap<Long, String>()  // sensor timestamp -> still id; touched only on the bg handler thread

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        surface = SurfaceView(this)
        status = TextView(this).apply { textSize = 18f; setBackgroundColor(0x99000000.toInt()); setTextColor(-1); setPadding(24, 16, 24, 16) }
        setContentView(FrameLayout(this).apply {
            addView(surface)
            addView(status, FrameLayout.LayoutParams(-2, -2, Gravity.TOP or Gravity.START))
        })
        setStatus("Connecting…")
        manager = getSystemService(CameraManager::class.java)
        cameraId = manager.cameraIdList.first { manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK }
        chars = manager.getCameraCharacteristics(cameraId)
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) requestPermissions(arrayOf(Manifest.permission.CAMERA), 1)
        else start()
    }

    override fun onRequestPermissionsResult(rc: Int, p: Array<out String>, r: IntArray) {
        super.onRequestPermissionsResult(rc, p, r)
        if (r.firstOrNull() == PackageManager.PERMISSION_GRANTED) start() else setStatus("Camera permission is needed")
    }

    private fun setStatus(s: String) = runOnUiThread { status.text = s }

    private fun manualSensor() = chars.get(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES)!!
        .contains(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_MANUAL_SENSOR)

    private fun caps(): JSONObject {
        val iso = chars.get(CameraCharacteristics.SENSOR_INFO_SENSITIVITY_RANGE)
        val exp = chars.get(CameraCharacteristics.SENSOR_INFO_EXPOSURE_TIME_RANGE)
        val still = stillSize()
        return JSONObject().put("manual_sensor", manualSensor())
            .put("iso_min", iso?.lower ?: 100).put("iso_max", iso?.upper ?: 100)
            .put("exp_min_ns", exp?.lower ?: 0).put("exp_max_ns", exp?.upper ?: 0)
            .put("still_w", still.width).put("still_h", still.height)
    }

    private fun stillSize() = chars.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)!!
        .getOutputSizes(ImageFormat.JPEG).maxBy { it.width.toLong() * it.height }

    private fun start() {
        val pairing = Protocol.parsePairing(intent.getStringExtra("pair")!!)
        if (!manualSensor()) setStatus("This phone does not allow manual camera control")
        link = Link(pairing, JSONObject().put("device", android.os.Build.DEVICE).put("model", android.os.Build.MODEL).put("caps", caps()),
            { m -> bg.post { handle(m) } }, { why -> setStatus("Not connected: $why") })
        link.open()
        surface.holder.addCallback(object : SurfaceHolder.Callback {
            override fun surfaceCreated(h: SurfaceHolder) = openCamera()
            override fun surfaceChanged(h: SurfaceHolder, f: Int, w: Int, ht: Int) {}
            override fun surfaceDestroyed(h: SurfaceHolder) {}
        })
    }

    @SuppressLint("MissingPermission")
    private fun openCamera() {
        previewReader = ImageReader.newInstance(640, 480, ImageFormat.YUV_420_888, 2).apply { setOnImageAvailableListener({ onPreview(it) }, bg) }
        val s = stillSize()
        stillReader = ImageReader.newInstance(s.width, s.height, ImageFormat.JPEG, 2).apply { setOnImageAvailableListener({ onStill(it) }, bg) }
        manager.openCamera(cameraId, object : CameraDevice.StateCallback() {
            override fun onOpened(d: CameraDevice) {
                device = d
                @Suppress("DEPRECATION")
                d.createCaptureSession(listOf(surface.holder.surface, previewReader.surface, stillReader.surface), object : CameraCaptureSession.StateCallback() {
                    override fun onConfigured(cs: CameraCaptureSession) { session = cs; repeat() }
                    override fun onConfigureFailed(cs: CameraCaptureSession) = setStatus("Camera setup failed")
                }, bg)
            }
            override fun onDisconnected(d: CameraDevice) { d.close(); report("camera") }
            override fun onError(d: CameraDevice, e: Int) { d.close(); setStatus("Camera error $e") }
        }, bg)
    }

    /** Apply the current manual/lock state to a request. */
    private fun apply(b: CaptureRequest.Builder) {
        val m = manual
        if (m != null) {
            b.set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_OFF)
            b.set(CaptureRequest.SENSOR_EXPOSURE_TIME, m.first)
            b.set(CaptureRequest.SENSOR_SENSITIVITY, m.second)
        }
        val l = locked
        if (l != null) {
            b.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_OFF)
            b.set(CaptureRequest.LENS_FOCUS_DISTANCE, l.getDouble("lens_pos").toFloat())
            b.set(CaptureRequest.CONTROL_AWB_LOCK, true)
        } else {
            b.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
        }
    }

    private val watcher = object : CameraCaptureSession.CaptureCallback() {
        override fun onCaptureCompleted(s: CameraCaptureSession, r: CaptureRequest, result: TotalCaptureResult) {
            lastResult = result
            val l = locked ?: return
            // frames requested before the lock still arrive for a moment; judge only locked requests
            if (r.get(CaptureRequest.CONTROL_AF_MODE) != CaptureRequest.CONTROL_AF_MODE_OFF) return
            fun off(a: Number?, b: Double) = a == null || abs(a.toDouble() - b) > 0.01 * maxOf(abs(b), 1e-6)
            when {
                off(result.get(CaptureResult.SENSOR_EXPOSURE_TIME), l.getLong("exposure_ns").toDouble()) -> report("exposure")
                off(result.get(CaptureResult.SENSOR_SENSITIVITY), l.getInt("iso").toDouble()) -> report("iso")
                off(result.get(CaptureResult.LENS_FOCUS_DISTANCE), l.getDouble("lens_pos")) -> report("focus")
            }
        }
    }

    private val stillWatcher = object : CameraCaptureSession.CaptureCallback() {
        override fun onCaptureStarted(s: CameraCaptureSession, r: CaptureRequest, timestamp: Long, frame: Long) {
            (r.tag as? String)?.let { stillIds[timestamp] = it }
        }
    }

    private fun repeat() {
        val d = device ?: return
        val b = d.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW)
        b.addTarget(surface.holder.surface); b.addTarget(previewReader.surface)
        apply(b)
        session?.setRepeatingRequest(b.build(), watcher, bg)
    }

    private fun report(field: String) {
        if (reportedChange || locked == null) return
        reportedChange = true
        link.send(JSONObject().put("t", "settings_changed").put("field", field))
        setStatus("Camera settings changed ($field) — lock again on the computer")
    }

    private fun handle(m: JSONObject) {
        when (m.getString("t")) {
            "welcome" -> setStatus("Connected. Point the phone at the screen and keep it still.")
            "preview" -> previewFps = m.optInt("fps", 5)
            "set_exposure" -> { manual = m.getLong("exposure_ns") to m.getInt("iso"); repeat() }
            "unlock" -> { locked = null; reportedChange = false; repeat(); setStatus("Unlocked") }
            "lock" -> {
                val r = lastResult ?: return
                val gains = r.get(CaptureResult.COLOR_CORRECTION_GAINS)
                manual = r.get(CaptureResult.SENSOR_EXPOSURE_TIME)!! to r.get(CaptureResult.SENSOR_SENSITIVITY)!!
                locked = JSONObject().put("t", "locked").put("exposure_ns", manual!!.first).put("iso", manual!!.second)
                    .put("lens_pos", (r.get(CaptureResult.LENS_FOCUS_DISTANCE) ?: 0f).toDouble())
                    .put("wb_gains", JSONArray(listOf(gains?.red ?: 1f, gains?.greenEven ?: 1f, gains?.blue ?: 1f)))
                reportedChange = false
                repeat()
                link.send(locked!!)
                setStatus("Locked. Keep the phone still.")
            }
            "capture" -> {
                val d = device ?: return
                val b = d.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE)
                b.addTarget(stillReader.surface)
                apply(b)
                b.set(CaptureRequest.JPEG_QUALITY, 95.toByte())
                b.setTag(m.getString("id"))
                session?.capture(b.build(), stillWatcher, bg)
                setStatus("Capturing — keep the phone still")
            }
        }
    }

    private fun onPreview(r: ImageReader) {
        val img = r.acquireLatestImage() ?: return
        img.use {
            val now = System.currentTimeMillis()
            if (now - lastPreviewMs < 1000 / previewFps) return
            lastPreviewMs = now
            val nv21 = yuvToNv21(it)
            val out = ByteArrayOutputStream()
            YuvImage(nv21, ImageFormat.NV21, it.width, it.height, null).compressToJpeg(Rect(0, 0, it.width, it.height), 70, out)
            link.sendBinary(JSONObject().put("t", "preview").put("seq", ++previewSeq).put("ts_ms", now), out.toByteArray())
        }
    }

    private fun onStill(r: ImageReader) {
        val img = r.acquireNextImage() ?: return
        img.use {
            val buf = it.planes[0].buffer
            val jpeg = ByteArray(buf.remaining()).also { b -> buf.get(b) }
            // match by sensor timestamp so a failed still never shifts the labels of later ones
            val id = stillIds.remove(it.timestamp) ?: return
            link.sendBinary(JSONObject().put("t", "still").put("id", id), jpeg)
        }
    }

    private fun yuvToNv21(img: android.media.Image): ByteArray {
        val w = img.width; val h = img.height
        val out = ByteArray(w * h * 3 / 2)
        val y = img.planes[0]; var o = 0
        for (row in 0 until h) for (col in 0 until w) out[o++] = y.buffer.get(row * y.rowStride + col * y.pixelStride)
        val u = img.planes[1]; val v = img.planes[2]
        for (row in 0 until h / 2) for (col in 0 until w / 2) {
            out[o++] = v.buffer.get(row * v.rowStride + col * v.pixelStride)
            out[o++] = u.buffer.get(row * u.rowStride + col * u.pixelStride)
        }
        return out
    }

    override fun onPause() {
        super.onPause()
        report("background")
    }

    override fun onDestroy() {
        super.onDestroy()
        session?.close(); device?.close(); link.close(); thread.quitSafely()
    }
}
