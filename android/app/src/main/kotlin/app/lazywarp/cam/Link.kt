package app.lazywarp.cam

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString.Companion.toByteString
import org.json.JSONObject

/** WebSocket to the desktop. Callbacks arrive on OkHttp's thread. */
class Link(private val pairing: Pairing, private val hello: JSONObject, private val onMessage: (JSONObject) -> Unit,
           private val onClosed: (String) -> Unit) : WebSocketListener() {
    private var ws: WebSocket? = null

    fun open() {
        ws = OkHttpClient().newWebSocket(Request.Builder().url("ws://${pairing.host}:${pairing.port}").build(), this)
    }

    fun send(obj: JSONObject) { ws?.send(obj.toString()) }
    fun sendBinary(header: JSONObject, jpeg: ByteArray) { ws?.send(Protocol.encodeBinary(header.toString(), jpeg).toByteString()) }
    fun close() { ws?.close(1000, null) }

    override fun onOpen(webSocket: WebSocket, response: Response) {
        webSocket.send(hello.put("t", "hello").put("token", pairing.token).toString())
    }
    override fun onMessage(webSocket: WebSocket, text: String) {
        val m = JSONObject(text)
        if (m.getString("t") == "refuse") onClosed(m.optString("reason", "refused")) else onMessage(m)
    }
    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = onClosed("connection lost: ${t.message}")
    override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = onClosed("disconnected")
}
