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
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from fastapi import HTTPException

import app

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


class RouteTests(unittest.TestCase):
    def test_storage_error(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "DATABASE", Path(folder)):
            with self.assertRaises(HTTPException) as raised:
                app.watchlist(11840, True)
            self.assertEqual(raised.exception.status_code, 503)

    def test_offline_refresh_endpoint_rejected(self):
        with patch.object(app, "OFFLINE", True):
            with self.assertRaises(HTTPException) as raised:
                app.refresh_now()
            self.assertEqual(raised.exception.status_code, 409)

    def test_app_alert_routes_offline(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder) / "market.sqlite3"),
            patch.object(app, "OFFLINE", True),
        ):
            # Dragon boots high=162300 (Recent), low=157430 (Stale)
            hi = app.add_alert(
                app.AlertCreate(item_id=11840, side="high", direction="above", threshold_gp=160000)
            )
            self.assertTrue(hi["triggered"])
            self.assertEqual(hi["status"], "Triggered")

            lo = app.add_alert(
                app.AlertCreate(item_id=11840, side="low", direction="below", threshold_gp=200000)
            )
            self.assertFalse(lo["triggered"])
            self.assertEqual(lo["status"], "Paused")
            self.assertEqual(lo["reason"], "Stale")

            res = app.get_alerts()
            self.assertEqual(len(res["alerts"]), 2)
            self.assertEqual(res["triggered_count"], 1)

            with self.assertRaises(HTTPException) as unknown:
                app.add_alert(
                    app.AlertCreate(item_id=999999, side="high", direction="above", threshold_gp=10)
                )
            self.assertEqual(unknown.exception.status_code, 404)

            with self.assertRaises(HTTPException) as bad_gp:
                app.add_alert(
                    app.AlertCreate(item_id=11840, side="high", direction="above", threshold_gp=0)
                )
            self.assertEqual(bad_gp.exception.status_code, 400)

            self.assertEqual(app.remove_alert(hi["id"]), {"deleted": hi["id"]})
            with self.assertRaises(HTTPException) as missing:
                app.remove_alert(hi["id"])
            self.assertEqual(missing.exception.status_code, 404)

    def test_app_event_routes_offline(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder) / "market.sqlite3"),
            patch.object(app, "OFFLINE", True),
        ):
            ev = app.add_event(
                app.EventCreate(
                    title="Poll 82",
                    source_url="https://secure.runescape.com/m=news/poll-82",
                    stage="poll",
                    published_at=1800000000,
                    item_ids=[11840],
                )
            )
            listed = app.item_events(11840)
            self.assertEqual(len(listed["events"]), 1)
            self.assertEqual(listed["events"][0]["title"], "Poll 82")

            with self.assertRaises(HTTPException) as bad_url:
                app.add_event(
                    app.EventCreate(
                        title="Bad",
                        source_url="https://evil.example/post",
                        stage="poll",
                        published_at=1800000000,
                        item_ids=[11840],
                    )
                )
            self.assertEqual(bad_url.exception.status_code, 400)

            with self.assertRaises(HTTPException) as unknown:
                app.add_event(
                    app.EventCreate(
                        title="Unknown",
                        source_url="https://oldschool.runescape.com/news/test",
                        stage="release",
                        published_at=1800000000,
                        item_ids=[999999],
                    )
                )
            self.assertEqual(unknown.exception.status_code, 404)

            self.assertEqual(
                app.unlink_event(ev["id"], 11840), {"unlinked": 11840, "event_id": ev["id"]}
            )
            self.assertEqual(app.remove_event(ev["id"]), {"deleted": ev["id"]})

    def test_live_known_item_storage_errors_return_503(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder)),
            patch.object(app, "OFFLINE", False),
        ):
            for call in (
                lambda: app.item_history(11840),
                lambda: app.change(11840, SimpleNamespace(method="PUT")),
                lambda: app.add_alert(
                    app.AlertCreate(item_id=11840, side="high", direction="above", threshold_gp=100)
                ),
                lambda: app.add_event(
                    app.EventCreate(
                        title="Poll 82",
                        source_url="https://oldschool.runescape.com/news/poll-82",
                        stage="poll",
                        published_at=1800000000,
                        item_ids=[11840],
                    )
                ),
            ):
                with self.assertRaises(HTTPException) as raised:
                    call()
                self.assertEqual(raised.exception.status_code, 503)

    def test_add_event_loads_known_ids_once(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder) / "market.sqlite3"),
            patch.object(app, "OFFLINE", False),
            patch.object(app.wiki, "known_item_ids", return_value={4151, 11840}) as mock_known,
        ):
            ev = app.add_event(
                app.EventCreate(
                    title="Rebalance",
                    source_url="https://oldschool.runescape.com/news/rebalance",
                    stage="update",
                    published_at=1800000000,
                    item_ids=[4151, 11840],
                )
            )
            self.assertEqual(ev["item_ids"], [4151, 11840])
            mock_known.assert_called_once()

    def test_fetch_updates_offline_imports_and_respects_hide(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder) / "market.sqlite3"),
            patch.object(app, "OFFLINE", True),
        ):
            res = app.fetch_updates(12926)
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "offline")
            self.assertEqual(res["imported"], 2)
            events = app.item_events(12926)["events"]
            self.assertEqual(len(events), 2)

            # Hiding one update prevents re-import on subsequent fetch
            app.unlink_event(events[0]["id"], 12926)
            res2 = app.fetch_updates(12926)
            self.assertEqual(res2["imported"], 0)
            self.assertEqual(res2["skipped_dismissed"], 1)
            self.assertEqual(len(app.item_events(12926)["events"]), 1)

            with self.assertRaises(HTTPException) as raised:
                app.fetch_updates(999999)
            self.assertEqual(raised.exception.status_code, 404)

            # Switching to live mode against the same DB hides Simulated offline updates
            with patch.object(app, "OFFLINE", False):
                self.assertEqual(app.item_events(12926)["events"], [])

    def test_add_alert_uses_single_item_lookup_in_live_mode(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder) / "market.sqlite3"),
            patch.object(app, "OFFLINE", False),
            patch.object(app.wiki, "known_item_ids", return_value={11840}),
            patch.object(
                app.wiki,
                "load_live_item",
                return_value={
                    "id": 11840,
                    "name": "Dragon boots",
                    "high": {"gp": 162300, "status": "Recent"},
                    "low": {"gp": 157430, "status": "Stale"},
                },
            ) as mock_item,
            patch.object(app.wiki, "load_live_catalogue") as mock_catalogue,
        ):
            res = app.add_alert(
                app.AlertCreate(item_id=11840, side="high", direction="above", threshold_gp=160000)
            )
            self.assertTrue(res["triggered"])
            mock_item.assert_called_once_with(app.DATABASE, 11840)
            mock_catalogue.assert_not_called()

    def test_refresh_loop_survives_storage_error_and_retries(self):
        import sqlite3
        from unittest.mock import Mock

        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        with (
            patch.object(
                app,
                "_refresh_once",
                side_effect=[sqlite3.OperationalError("database is locked"), {"ok": True}],
            ) as mock_refresh,
            patch.object(app.logger, "exception") as mock_log,
        ):
            app._refresh_loop(stop)
        self.assertEqual(mock_refresh.call_count, 2)
        self.assertEqual(stop.wait.call_count, 2)
        mock_log.assert_called_once()

    def test_get_alerts_empty_and_targeted_live_lookup(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(app, "DATABASE", Path(folder) / "market.sqlite3"),
            patch.object(app, "OFFLINE", False),
            patch.object(app.wiki, "load_live_catalogue") as mock_catalogue,
            patch.object(app.wiki, "load_live_items") as mock_items,
        ):
            empty = app.get_alerts()
            self.assertEqual(empty, {"alerts": [], "triggered_count": 0})
            mock_catalogue.assert_not_called()
            mock_items.assert_not_called()

            app.store.create_alert(app.DATABASE, 11840, "high", "above", 160000, 1800000000)
            mock_items.return_value = [
                {
                    "id": 11840,
                    "name": "Dragon boots",
                    "high": {"gp": 162300, "status": "Recent"},
                    "low": {"gp": 157430, "status": "Stale"},
                }
            ]
            res = app.get_alerts()
            self.assertEqual(res["triggered_count"], 1)
            self.assertEqual(len(res["alerts"]), 1)
            mock_items.assert_called_once_with(app.DATABASE, {11840})
            mock_catalogue.assert_not_called()
