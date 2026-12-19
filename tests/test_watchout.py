import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from lazywarp.errors import CalibrationError
from lazywarp.watchout import set_calibration_mode


def _server():
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, json.loads(body)))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def test_posts_enter_and_exit():
    srv, seen = _server()
    port = srv.server_address[1]
    set_calibration_mode("127.0.0.1", port, True)
    set_calibration_mode("127.0.0.1", port, False)
    srv.shutdown()
    assert seen == [("/v0/inputs", {"displaycalibration": 1.0}), ("/v0/inputs", {"displaycalibration": 0.0})]


def test_unreachable_raises():
    srv, _ = _server()
    port = srv.server_address[1]
    srv.shutdown()
    srv.server_close()
    with pytest.raises(CalibrationError, match="WATCHOUT 127.0.0.1"):
        set_calibration_mode("127.0.0.1", port, True, timeout=1)
