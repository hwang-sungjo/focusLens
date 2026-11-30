import base64
import json
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
from uuid import uuid4

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_ai_web import create_server


class BridgeShutdownTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "uses the native Windows pipe and OpenCV loader")
    def test_windows_camera_import_finishes_while_parent_pipe_is_open(self):
        probe = dedent("""
            import sys
            import threading
            from pathlib import Path
            from local_ai_web import stop_on_parent_exit

            stopping = threading.Event()
            watcher = threading.Thread(target=stop_on_parent_exit, args=(stopping,))
            watcher.start()
            assert not stopping.wait(0.2)
            import cv2
            import numpy as np
            assert cv2.countNonZero(np.ones((2, 2), dtype=np.uint8)) == 4
            Path(sys.argv[1]).touch()
            assert stopping.wait(10), "watcher missed EOF"
            watcher.join(2)
            assert not watcher.is_alive()
        """)
        with TemporaryDirectory() as directory:
            imported = Path(directory) / "imported"
            with subprocess.Popen([sys.executable, "-B", "-c", probe, str(imported)],
                                  cwd=Path(__file__).resolve().parents[1], stdin=subprocess.PIPE) as child:
                try:
                    deadline = time.monotonic() + 30
                    while not imported.exists():
                        self.assertIsNone(child.poll(), "camera import probe exited before readiness")
                        if time.monotonic() >= deadline:
                            self.fail("camera import blocked while the parent pipe was open")
                        time.sleep(0.05)
                    child.stdin.close()
                    self.assertEqual(child.wait(timeout=5), 0)
                finally:
                    if child.poll() is None:
                        child.kill()

    def test_parent_pipe_eof_stops_the_running_bridge(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        script = Path(__file__).resolve().parents[1] / "local_ai_web.py"
        with subprocess.Popen([sys.executable, "-B", str(script), "--port", str(port),
                               "--stop-on-stdin-close"], stdin=subprocess.PIPE) as child:
            try:
                deadline = time.monotonic() + 15
                with httpx.Client(trust_env=False, timeout=1) as client:
                    while True:
                        self.assertIsNone(child.poll(), "bridge exited before the parent closed its pipe")
                        try:
                            response = client.get(f"http://127.0.0.1:{port}/status",
                                                  headers={"Origin": "http://localhost:5173"})
                            self.assertEqual(response.status_code, 401)
                            self.assertEqual(response.json()["error"], "authentication_required")
                            break
                        except httpx.ConnectError:
                            if time.monotonic() >= deadline:
                                self.fail("bridge did not start")
                            time.sleep(0.1)
                child.stdin.close()
                self.assertEqual(child.wait(timeout=5), 0)
            finally:
                if child.poll() is None:
                    child.kill()


class Manager:
    def __init__(self):
        self.calls = []
        self.closed = False

    def handle(self, user, token, action, session_id):
        self.calls.append((user, action, session_id))
        return {"phase": "idle"}

    def preview(self, user):
        return None

    def close(self):
        self.closed = True


class BrowserControlTests(unittest.TestCase):
    def setUp(self):
        self.actor = str(uuid4())
        body = base64.urlsafe_b64encode(json.dumps({"sub": self.actor}).encode()).decode().rstrip("=")
        self.token = "test." + body + ".test"
        self.origin = "http://localhost:5173"
        self.manager = Manager()
        self.server = create_server("127.0.0.1", 0, "http://127.0.0.1:3000", self.origin, self.manager)
        self.server.auth_client.close()
        self.auth_status = 200

        def check(request):
            self.assertEqual(request.url.path, "/api/users/me/privacy")
            self.assertTrue(request.headers["Authorization"] == "Bearer " + self.token)
            return httpx.Response(self.auth_status, json={"success": self.auth_status == 200})

        self.server.auth_client = httpx.Client(transport=httpx.MockTransport(check))
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.server.server_port}",
                                   headers={"Origin": self.origin, "Authorization": "Bearer " + self.token},
                                   timeout=3, trust_env=False)
        self.addCleanup(self.client.close)

    def test_preflight_and_valid_control_are_scoped_to_the_browser_origin(self):
        response = self.client.options("/status", headers={"Access-Control-Request-Method": "GET"})
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.headers["access-control-allow-origin"], self.origin)
        self.assertNotIn("access-control-allow-credentials", response.headers)
        self.assertEqual(self.client.get("/status").json()["data"]["phase"], "idle")
        self.assertEqual(self.manager.calls, [(self.actor, "status", None)])
        preview = self.client.get("/preview")
        self.assertEqual(preview.status_code, 204)
        self.assertEqual(preview.headers["cache-control"], "no-store")

    def test_wrong_origin_or_host_cannot_start_a_camera(self):
        for header in [{"Origin": "http://localhost:5174"}, {"Host": "example.test"}]:
            response = self.client.post("/start", json={}, headers=header)
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.manager.calls, [])

    def test_token_rejection_and_backend_outage_are_distinct(self):
        for upstream_status, expected in [(401, 401), (503, 503)]:
            self.auth_status = upstream_status
            self.assertEqual(self.client.get("/status").status_code, expected)
        self.assertEqual(self.manager.calls, [])

    def test_mutating_an_existing_session_requires_an_explicit_uuid(self):
        self.assertEqual(self.client.post("/finish", json={}).status_code, 400)
        session = str(uuid4())
        self.assertEqual(self.client.post("/finish", json={"session_id": session}).status_code, 200)
        self.assertEqual(self.manager.calls, [(self.actor, "finish", session)])


if __name__ == "__main__":
    unittest.main()
