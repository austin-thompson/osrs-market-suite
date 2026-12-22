import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

MARKET = Path(__file__).resolve().parent


class StartupTests(unittest.TestCase):
    def test_invalid_port(self):
        result = subprocess.run(
            [sys.executable, "-m", "app", "--port", "65536"],
            cwd=MARKET,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("1..65535", result.stderr)

    def test_loopback(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        client = build_opener(ProxyHandler({}))
        command = [sys.executable, "-m", "app", "--port", str(port)]
        with (
            tempfile.TemporaryDirectory() as home,
            subprocess.Popen(
                command, cwd=MARKET, env=dict(os.environ, HOME=home, USERPROFILE=home)
            ) as server,
        ):
            try:
                deadline = time.monotonic() + 10
                while True:
                    self.assertIsNone(server.poll(), "Market exited during startup")
                    try:
                        with client.open(url + "/health", timeout=2) as response:
                            self.assertEqual(json.load(response), {"status": "ok"})
                        break
                    except URLError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.1)
                with client.open(url, timeout=2) as response:
                    self.assertEqual(response.headers.get_content_type(), "text/html")
                    self.assertIn(b"OSRS Market", response.read())
                with client.open(url + "/catalogue", timeout=2) as response:
                    self.assertEqual(len(json.load(response)["items"]), 8)
                for method, expected in (("PUT", [11840]), ("GET", [11840]), ("DELETE", [])):
                    path = "/pins" if method == "GET" else "/pins/11840"
                    with client.open(Request(url + path, method=method), timeout=2) as response:
                        self.assertEqual(json.load(response), expected)
                with self.assertRaises(HTTPError) as raised:
                    client.open(Request(url + "/pins/999999", method="PUT"), timeout=2)
                raised.exception.close()
                self.assertEqual(raised.exception.code, 404)
            finally:
                server.terminate()
