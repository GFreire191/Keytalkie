import unittest
from pathlib import Path

import source  # noqa: F401  (finds the app's code)


class Download(unittest.TestCase):
    """Against a small local server, with interruptions and damage."""
    def setUp(self):
        import hashlib, http.server, model, tempfile, threading
        self.m = model; data = self.data = bytes(range(256)) * 20000; self.asked = asked = []; self.cut = [0]; cut = self.cut; self.bad = [False]; bad = self.bad
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(s):
                at = int((s.headers.get("Range") or "bytes=0-")[6:-1]); asked.append(at); body = data[at:]
                if bad[0]: body = b"x" * len(body)
                s.send_response(206 if at else 200); s.send_header("Content-Length", str(len(body))); s.end_headers(); s.wfile.write(body[:cut[0] or None])
            def log_message(s, *a): pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.old = (model.FOLDER, model.SOURCE, model.FILES, model.TOTAL)
        model.FOLDER = Path(tempfile.mkdtemp()); model.SOURCE = f"http://127.0.0.1:{self.srv.server_port}/"; model.FILES = {"onnx/a": (len(data), hashlib.sha256(data).hexdigest())}; model.TOTAL = len(data)
    def tearDown(self): self.srv.shutdown(); self.srv.server_close(); self.m.FOLDER, self.m.SOURCE, self.m.FILES, self.m.TOTAL = self.old
    def test_whole(self):
        seen = []; self.assertFalse(self.m.ready()); self.m.download(lambda d, t: seen.append(d)); self.assertTrue(self.m.ready()); self.assertEqual(seen[-1], len(self.data)); self.assertEqual((self.m.FOLDER/"onnx/a").read_bytes(), self.data)
    def test_cut_then_continued(self):
        self.cut[0] = 2_000_000
        with self.assertRaises(Exception): self.m.download()
        self.assertFalse(self.m.ready()); self.cut[0] = 0; self.m.download(); self.assertTrue(self.m.ready()); self.assertGreater(self.asked[-1], 0); self.assertEqual((self.m.FOLDER/"onnx/a").read_bytes(), self.data)
    def test_damage_is_refused(self):
        self.bad[0] = True
        with self.assertRaises(OSError): self.m.download()
        self.assertFalse(self.m.ready()); self.bad[0] = False; self.m.download(); self.assertTrue(self.m.ready())
    def test_stop(self):
        import threading; e = threading.Event(); e.set()
        with self.assertRaises(self.m.Stopped): self.m.download(stop=e)


if __name__ == "__main__":
    unittest.main()
