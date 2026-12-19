package app.lazywarp.cam

import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import androidx.activity.ComponentActivity

/** Scans the desktop's pairing QR code, then opens the camera screen. */
class PairActivity : ComponentActivity() {
    private val scan = registerForActivityResult(ScanContract()) { r ->
        val text = r.contents
        if (text == null || !text.startsWith("lazywarp://pair")) {
            Toast.makeText(this, "Scan the QR code shown in LazyWarp on the computer", Toast.LENGTH_LONG).show()
            finish(); return@registerForActivityResult
        }
        startActivity(Intent(this, CameraActivity::class.java).putExtra("pair", text))
        finish()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setPrompt("Scan the LazyWarp QR code").setBeepEnabled(false))
    }
}
