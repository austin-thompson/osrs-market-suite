import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

MARKET = Path(__file__).resolve().parent


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_health(client, url: str, server: subprocess.Popen) -> None:
    deadline = time.monotonic() + 10
    while True:
        if server.poll() is not None:
            raise AssertionError("Market exited during startup")
        try:
            with client.open(url + "/health", timeout=2) as response:
                if json.load(response) == {"status": "ok"}:
                    return
        except URLError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


class _MockWikiState:
    def __init__(self):
        self.fail = False
        self.user_agents = []
        self.high = 162300


def _start_mock_wiki(state: _MockWikiState):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state.user_agents.append(self.headers.get("User-Agent", ""))
            if state.fail:
                self.send_response(503)
                self.end_headers()
                return
            if self.path.endswith("/mapping"):
                payload = [{"id": 11840, "name": "Dragon boots", "limit": 70}]
            elif self.path.endswith("/latest"):
                now = int(time.time())
                payload = {
                    "data": {
                        "11840": {
                            "high": state.high,
                            "highTime": now - 60,
                            "low": 157430,
                            "lowTime": now - 1200,
                        }
                    }
                }
            elif self.path.endswith("/24h"):
                payload = {
                    "data": {
                        "11840": {
                            "avgHighPrice": 160000,
                            "highPriceVolume": 400,
                            "avgLowPrice": 155000,
                            "lowPriceVolume": 200,
                        }
                    }
                }
            elif "/timeseries" in self.path:
                payload = {
                    "data": [
                        {
                            "timestamp": 1800000000,
                            "avgHighPrice": 160000,
                            "avgLowPrice": 155000,
                            "highPriceVolume": 10,
                            "lowPriceVolume": 4,
                        },
                        {
                            "timestamp": 1800003600,
                            "avgHighPrice": state.high,
                            "avgLowPrice": 157000,
                            "highPriceVolume": 20,
                            "lowPriceVolume": 8,
                        },
                    ]
                }
            else:
                self.send_response(404)
                self.end_headers()
                return
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/api/v1/osrs"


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

    def test_loopback_offline(self):
        port = _free_port()
        url = f"http://127.0.0.1:{port}"
        client = build_opener(ProxyHandler({}))
        command = [sys.executable, "-m", "app", "--offline", "--port", str(port)]
        with (
            tempfile.TemporaryDirectory() as home,
            subprocess.Popen(
                command, cwd=MARKET, env=dict(os.environ, HOME=home, USERPROFILE=home)
            ) as server,
        ):
            try:
                _wait_health(client, url, server)
                with client.open(url, timeout=2) as response:
                    self.assertEqual(response.headers.get_content_type(), "text/html")
                    self.assertIn(b"OSRS Market", response.read())
                with client.open(url + "/catalogue", timeout=2) as response:
                    payload = json.load(response)
                    self.assertEqual(payload["mode"], "offline")
                    self.assertEqual(len(payload["items"]), 8)
                for method, expected in (("PUT", [11840]), ("GET", [11840]), ("DELETE", [])):
                    path = "/pins" if method == "GET" else "/pins/11840"
                    with client.open(Request(url + path, method=method), timeout=2) as response:
                        self.assertEqual(json.load(response), expected)
                with self.assertRaises(HTTPError) as raised:
                    client.open(Request(url + "/pins/999999", method="PUT"), timeout=2)
                raised.exception.close()
                self.assertEqual(raised.exception.code, 404)
                with client.open(url + "/items/11840/history?interval=1h", timeout=2) as response:
                    history = json.load(response)
                    self.assertEqual(history["mode"], "offline")
                    self.assertEqual(len(history["buckets"]), 36)
                for bad_path, code in (
                    ("/items/11840/history?interval=2m", 400),
                    ("/items/999999/history?interval=1h", 404),
                    ("/items/11840/history?interval=1h&start=10&end=5", 400),
                ):
                    with self.assertRaises(HTTPError) as raised:
                        client.open(url + bad_path, timeout=2)
                    raised.exception.close()
                    self.assertEqual(raised.exception.code, code)
            finally:
                server.terminate()

    def test_loopback_live_refresh_failure_and_recovery(self):
        state = _MockWikiState()
        mock_server, wiki_url = _start_mock_wiki(state)
        port = _free_port()
        url = f"http://127.0.0.1:{port}"
        client = build_opener(ProxyHandler({}))
        command = [
            sys.executable,
            "-m",
            "app",
            "--port",
            str(port),
            "--wiki-base-url",
            wiki_url,
        ]
        try:
            with (
                tempfile.TemporaryDirectory() as home,
                subprocess.Popen(
                    command, cwd=MARKET, env=dict(os.environ, HOME=home, USERPROFILE=home)
                ) as server,
            ):
                try:
                    _wait_health(client, url, server)
                    # Wait briefly for the initial background refresh
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        with client.open(url + "/catalogue", timeout=2) as response:
                            cat = json.load(response)
                        if (
                            cat["items"]
                            and cat["collected"] is not None
                            and cat["daily_collected"] is not None
                        ):
                            break
                        time.sleep(0.1)
                    self.assertEqual(cat["mode"], "live")
                    self.assertEqual(len(cat["items"]), 1)
                    self.assertEqual(cat["items"][0]["id"], 11840)
                    self.assertEqual(cat["items"][0]["buy_limit"], 70)
                    self.assertIsNotNone(cat["items"][0]["metrics"]["margin"])
                    self.assertEqual(cat["items"][0]["daily"]["volume"], 600)
                    self.assertEqual(cat["items"][0]["daily"]["basis"], "high")
                    self.assertTrue(
                        any(ua.startswith("osrs-market-suite/") for ua in state.user_agents)
                    )

                    # Pin Dragon boots
                    with client.open(Request(url + "/pins/11840", method="PUT"), timeout=2) as r:
                        self.assertEqual(json.load(r), [11840])

                    # Simulate Wiki outage and trigger manual refresh
                    state.fail = True
                    with client.open(Request(url + "/refresh", method="POST"), timeout=2) as r:
                        self.assertFalse(json.load(r)["ok"])
                    with client.open(url + "/catalogue", timeout=2) as r:
                        failed_cat = json.load(r)
                    self.assertEqual(failed_cat["collected"], cat["collected"])
                    self.assertIn("503", failed_cat["last_error"])
                    self.assertEqual(failed_cat["items"][0]["high"]["gp"], 162300)
                    with client.open(url + "/pins", timeout=2) as r:
                        self.assertEqual(json.load(r), [11840])

                    # Recover with updated price
                    state.fail = False
                    state.high = 175000
                    with client.open(Request(url + "/refresh", method="POST"), timeout=2) as r:
                        self.assertTrue(json.load(r)["ok"])
                    with client.open(url + "/catalogue", timeout=2) as r:
                        recovered = json.load(r)
                    self.assertIsNone(recovered["last_error"])
                    self.assertEqual(recovered["items"][0]["high"]["gp"], 175000)
                    with client.open(url + "/pins", timeout=2) as r:
                        self.assertEqual(json.load(r), [11840])

                    # Fetch history twice and confirm repeated buckets do not inflate volume
                    with client.open(url + "/items/11840/history?interval=1h", timeout=2) as r:
                        hist1 = json.load(r)
                    with client.open(
                        url + "/items/11840/history?interval=1h&refresh=1", timeout=2
                    ) as r:
                        hist2 = json.load(r)
                    self.assertEqual(len(hist1["buckets"]), 2)
                    self.assertEqual(hist1["total_high_volume"], 30)
                    self.assertEqual(hist2["total_high_volume"], 30)
                    self.assertEqual(hist2["buckets"][-1]["avg_high"], 175000)
                finally:
                    server.terminate()
        finally:
            mock_server.shutdown()
            mock_server.server_close()
