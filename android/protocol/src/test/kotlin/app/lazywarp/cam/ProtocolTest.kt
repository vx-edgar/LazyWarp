package app.lazywarp.cam

import java.io.File
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals

class ProtocolTest {
    private val fixture = File(System.getProperty("fixtures"), "still_x_abc.bin").readBytes()

    @Test fun decodesPythonFixture() {
        val (header, payload) = Protocol.decodeBinary(fixture)
        assertEquals("""{"t":"still","id":"x"}""", header)
        assertContentEquals("abc".toByteArray(), payload)
    }

    @Test fun encodesLikePython() {
        assertContentEquals(fixture, Protocol.encodeBinary("""{"t":"still","id":"x"}""", "abc".toByteArray()))
    }

    @Test fun parsesPairingUrl() {
        assertEquals(Pairing("192.168.1.5", 47800, "abc"), Protocol.parsePairing("lazywarp://pair?h=192.168.1.5&p=47800&k=abc"))
    }
}
