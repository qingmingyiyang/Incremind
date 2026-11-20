from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading


@contextmanager
def disconnect_after_first_batch():
    observations = []

    class Bridge(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_POST(self):
            self.forward()

        def do_GET(self):
            self.forward()

        def forward(self):
            body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
            connection = HTTPConnection('127.0.0.1', 8141, timeout=30)
            try:
                connection.request(self.command, self.path, body, dict(self.headers))
                response = connection.getresponse()
                result = response.read()
                if self.path.endswith('/reports') and body:
                    payload = json.loads(body)
                    uses = payload.get('uses', [])
                    if uses:
                        observations.append({'uses': uses, 'ack': json.loads(result)})
                        # 第一批真实回执后关闭独立转发端口，下一批发生真实连接失败。
                        self.server.shutdown()
                        self.server.socket.close()
                self.send_response_only(response.status)
                for key, value in response.getheaders():
                    if key.lower() not in {'connection', 'transfer-encoding', 'content-length'}:
                        self.send_header(key, value)
                self.send_header('Content-Length', str(len(result)))
                self.send_header('Connection', 'close')
                self.end_headers()
                self.wfile.write(result)
            finally:
                connection.close()

    bridge = ThreadingHTTPServer(('127.0.0.1', 8142), Bridge)
    thread = threading.Thread(target=bridge.serve_forever, daemon=True)
    thread.start()
    try:
        yield observations
    finally:
        bridge.shutdown()
        bridge.server_close()
        thread.join(10)
        assert not thread.is_alive()
