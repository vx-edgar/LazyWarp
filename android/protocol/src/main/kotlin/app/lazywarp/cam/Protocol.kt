package app.lazywarp.cam

import java.net.URI
import java.net.URLDecoder
import java.nio.ByteBuffer

/** Pairing data from the desktop's QR code: lazywarp://pair?h=HOST&p=PORT&k=TOKEN */
data class Pairing(val host: String, val port: Int, val token: String)

/** Same wire format as lazywarp/phone/protocol.py. Headers are JSON strings. */
object Protocol {
    fun encodeBinary(headerJson: String, payload: ByteArray): ByteArray {
        val h = headerJson.toByteArray(Charsets.UTF_8)
        return ByteBuffer.allocate(4 + h.size + payload.size).putInt(h.size).put(h).put(payload).array()
    }

    fun decodeBinary(data: ByteArray): Pair<String, ByteArray> {
        val n = ByteBuffer.wrap(data, 0, 4).int
        return String(data, 4, n, Charsets.UTF_8) to data.copyOfRange(4 + n, data.size)
    }

    fun parsePairing(url: String): Pairing {
        val q = URI(url).rawQuery.split("&").associate {
            val (k, v) = it.split("=", limit = 2)
            k to URLDecoder.decode(v, "UTF-8")
        }
        return Pairing(q.getValue("h"), q.getValue("p").toInt(), q.getValue("k"))
    }
}
