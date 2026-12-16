"""Tests of the dashboard server's HTTP handling, with a stand-in target. Python standard library only.

The dashboard can inject faults, so it serves on 127.0.0.1. That alone does not stop another web page open in the
same browser: the dashboard's own POST requests are "simple" requests, which a page from any site may also send.
"""
import http.client
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dashboard"))
import campaign  # noqa: E402
import server  # noqa: E402


class StandInTarget:
    host = "stand-in"

    def __init__(self):
        self.sent = []

    def send(self, cmd):
        self.sent.append(cmd)
        return {"ok": True, "cmd": cmd}

    def snapshot(self):
        return {"connected": False, "target": self.host, "state": None, "events": [], "history": []}


class DashboardHttpTest(unittest.TestCase):
    def setUp(self):
        self.target = StandInTarget()
        server.Handler.target = self.target
        server.Handler.runner = campaign.Runner(self.target, tempfile.mkdtemp(), tempfile.mkdtemp())
        server.Handler.allowed_hosts = server.allowed_hosts("127.0.0.1", [])
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, data

    def inject(self, headers):
        return self.request("POST", "/api/inject", json.dumps({"cmd": "crash motor-drv"}), headers)

    def test_the_dashboard_page_itself_can_inject(self):
        status, body = self.inject({"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["ok"], True)
        self.assertEqual(self.target.sent, ["crash motor-drv"])

    def test_the_page_opened_as_localhost_can_inject(self):
        status, _ = self.inject({"Host": f"localhost:{self.port}", "Origin": f"http://localhost:{self.port}"})
        self.assertEqual(status, 200)

    def test_a_command_line_client_without_an_origin_can_inject(self):
        # tools/dash.sh uses curl, which sends no Origin header.
        status, _ = self.inject({})
        self.assertEqual(status, 200)
        self.assertEqual(self.target.sent, ["crash motor-drv"])

    def test_another_web_page_cannot_inject(self):
        for origin in ("http://evil.example", "null", f"http://127.0.0.1:{self.port + 1}"):
            status, _ = self.inject({"Origin": origin})
            self.assertEqual(status, 403, origin)
        self.assertEqual(self.target.sent, [])

    def test_another_web_page_cannot_start_a_campaign(self):
        status, _ = self.request("POST", "/api/campaign", json.dumps({"name": "pump"}), {"Origin": "http://evil.example"})
        self.assertEqual(status, 403)
        self.assertFalse(server.Handler.runner.status()["running"])

    def test_a_host_name_the_server_was_not_started_for_is_refused(self):
        # A rebound DNS name points at 127.0.0.1 but keeps its own name in Host, and its page is "same origin".
        rebound = f"rebound.example:{self.port}"
        status, _ = self.inject({"Host": rebound, "Origin": f"http://{rebound}"})
        self.assertEqual(status, 403)
        status, _ = self.request("GET", "/api/snapshot", headers={"Host": rebound})
        self.assertEqual(status, 403)
        self.assertEqual(self.target.sent, [])

    def test_reading_state_from_the_local_page_still_works(self):
        status, body = self.request("GET", "/api/snapshot")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["target"], "stand-in")

    def test_a_report_path_cannot_leave_the_reports_folder(self):
        status, _ = self.request("GET", "/reports/../../dashboard/server.py")
        self.assertEqual(status, 404)


class AllowedHostsTest(unittest.TestCase):
    def test_loopback_names_are_always_allowed(self):
        self.assertEqual(server.allowed_hosts("127.0.0.1", []), {"localhost", "127.0.0.1", "::1"})

    def test_a_specific_bind_address_and_named_hosts_are_added(self):
        hosts = server.allowed_hosts("192.168.1.20", ["Lab-PC.local"])
        self.assertIn("192.168.1.20", hosts)
        self.assertIn("lab-pc.local", hosts)

    def test_a_wildcard_bind_address_is_not_a_host_name(self):
        self.assertNotIn("0.0.0.0", server.allowed_hosts("0.0.0.0", []))
        self.assertNotIn("::", server.allowed_hosts("::", []))


if __name__ == "__main__":
    unittest.main()
