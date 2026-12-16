"""Tests of the dashboard server's HTTP handling, with a stand-in target. Python standard library only.

The dashboard can inject faults, so it serves on 127.0.0.1. That alone does not stop another web page open in the
same browser: the dashboard's own POST requests are "simple" requests, which a page from any site may also send.
"""
import http.client
import json
import shutil
import socket
import subprocess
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


class RequestCheckRegressionTest(unittest.TestCase):
    """Regression tests of the Host and Origin checks: every way a web page can send a simple POST, the Host values
    DNS rebinding produces, IPv6 and port variants, a real curl without Origin, and --allow-host."""

    BODIES = {
        "application/x-www-form-urlencoded": "cmd=crash+motor-drv",
        # The server parses the body as JSON whatever its type, so a text/plain body from a form or a no-cors fetch
        # carries a real command. Only the Origin check stops it.
        "text/plain": '{"cmd": "crash motor-drv"}',
        "multipart/form-data; boundary=x": '--x\r\nContent-Disposition: form-data; name="cmd"\r\n\r\ncrash motor-drv\r\n--x--\r\n',
    }

    def start(self, bind_name="127.0.0.1", extra=(), family=socket.AF_INET, address="127.0.0.1"):
        self.target = StandInTarget()
        server.Handler.target = self.target
        server.Handler.runner = campaign.Runner(self.target, tempfile.mkdtemp(), tempfile.mkdtemp())
        server.Handler.allowed_hosts = server.allowed_hosts(bind_name, list(extra))
        cls = type("Server", (ThreadingHTTPServer,), {"address_family": family})
        self.httpd = cls((address, 0), server.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def raw(self, request, address="127.0.0.1", family=socket.AF_INET):
        """Sends bytes as they are, so the Host header can be anything, or missing. Returns the status code."""
        with socket.socket(family, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect((address, self.port))
            s.sendall(request.encode())
            reply = b""
            while b"\r\n" not in reply:
                chunk = s.recv(4096)
                if not chunk:
                    break
                reply += chunk
        return int(reply.split(b" ", 2)[1])

    def post(self, path, host, origin=None, ctype="application/json", body='{"cmd": "crash motor-drv"}', **kw):
        headers = f"Host: {host}\r\nContent-Type: {ctype}\r\nContent-Length: {len(body.encode())}\r\n"
        if origin is not None:
            headers += f"Origin: {origin}\r\n"
        return self.raw(f"POST {path} HTTP/1.1\r\n{headers}Connection: close\r\n\r\n{body}", **kw)

    def get(self, path, host, **kw):
        return self.raw(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n", **kw)

    def test_cross_site_simple_posts_are_refused_whatever_the_body_type(self):
        self.start()
        host = f"127.0.0.1:{self.port}"
        origins = (
            "http://evil.example",
            "null",  # sandboxed frames, file: pages, and https pages posting to http under the default referrer policy
            "https://evil.example",
            f"https://127.0.0.1:{self.port}",  # same host and port, other scheme
            f"http://localhost:{self.port}",  # a page opened as localhost is another origin than 127.0.0.1
            f"http://127.0.0.1:{self.port}.evil.example",
            f"http://127.0.0.1:{self.port}/",
            "http://127.0.0.1",
        )
        for path in ("/api/inject", "/api/campaign"):
            for ctype, body in self.BODIES.items():
                for origin in origins:
                    status = self.post(path, host, origin, ctype, body)
                    self.assertEqual(status, 403, (path, ctype, origin))
        self.assertEqual(self.target.sent, [])
        self.assertFalse(server.Handler.runner.status()["running"])

    def test_the_body_type_is_not_what_protects_the_server(self):
        # Without an Origin header (curl) a text/plain JSON body does inject, so the Origin check is the protection.
        self.start()
        self.assertEqual(self.post("/api/inject", f"127.0.0.1:{self.port}", None, "text/plain", self.BODIES["text/plain"]), 200)
        self.assertEqual(self.target.sent, ["crash motor-drv"])

    def test_host_values_from_dns_rebinding_are_refused(self):
        self.start()
        p = self.port
        hosts = (
            f"rebound.example:{p}",
            f"localhost.rebound.example:{p}",
            f"127.0.0.1.nip.io:{p}",
            f"localhost.:{p}",
            f"0.0.0.0:{p}",  # browsers on Linux and macOS route 0.0.0.0 to this machine
            f"[::]:{p}",
            f"[::ffff:127.0.0.1]:{p}",
            f"127.0.0.2:{p}",
        )
        for host in hosts:
            for path in ("/", "/api/snapshot", "/api/campaign", "/stream", "/reports/x.md"):
                self.assertEqual(self.get(path, host), 403, (host, path))
            self.assertEqual(self.post("/api/inject", host, f"http://{host}"), 403, host)
            self.assertEqual(self.post("/api/inject", host, None), 403, host)
        self.assertEqual(self.target.sent, [])

    def test_a_request_without_a_host_header_is_refused(self):
        self.start()
        self.assertEqual(self.raw("GET /api/snapshot HTTP/1.0\r\n\r\n"), 403)
        body = '{"cmd": "crash motor-drv"}'
        self.assertEqual(self.raw(f"POST /api/inject HTTP/1.0\r\nContent-Length: {len(body)}\r\n\r\n{body}"), 403)
        self.assertEqual(self.target.sent, [])

    def test_loopback_name_and_port_variants_that_a_browser_sends_are_accepted(self):
        self.start()
        p = self.port
        self.assertEqual(self.post("/api/inject", f"[::1]:{p}", f"http://[::1]:{p}"), 200)
        # On port 80 a browser leaves the port out of both headers.
        self.assertEqual(self.post("/api/inject", "localhost", "http://localhost"), 200)
        self.assertEqual(self.get("/api/snapshot", f"LOCALHOST:{p}"), 200)
        self.assertEqual(self.post("/api/inject", f"localhost:{p}", f"http://127.0.0.1:{p}"), 403)
        self.assertEqual(self.target.sent, ["crash motor-drv", "crash motor-drv"])

    def test_a_server_bound_to_ipv6_loopback(self):
        if not socket.has_ipv6:
            self.skipTest("no IPv6")
        try:
            self.start(bind_name="::1", family=socket.AF_INET6, address="::1")
        except OSError as e:
            self.skipTest(f"cannot bind ::1: {e}")
        p = self.port
        kw = {"address": "::1", "family": socket.AF_INET6}
        self.assertEqual(self.post("/api/inject", f"[::1]:{p}", f"http://[::1]:{p}", **kw), 200)
        self.assertEqual(self.post("/api/inject", f"[::1]:{p}", "http://evil.example", **kw), 403)
        self.assertEqual(self.get("/api/snapshot", f"rebound.example:{p}", **kw), 403)
        self.assertEqual(self.target.sent, ["crash motor-drv"])

    @unittest.skipUnless(shutil.which("curl"), "curl is not installed")
    def test_tools_dash_sh_style_curl_without_origin_still_works(self):
        self.start()
        for host in ("127.0.0.1", "localhost"):
            for path, body in (("/api/inject", '{"cmd":"crash motor-drv"}'), ("/api/campaign", '{"name":"pump"}')):
                # Same call as tools/dash.sh: curl -s -X POST -d '<json>' http://localhost:8800/<path>
                r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--noproxy", "*", "-X", "POST", "-d", body,
                                    f"http://{host}:{self.port}{path}"], capture_output=True, text=True, timeout=20)
                self.assertEqual(r.stdout, "200", (host, path, r.stderr))
        self.assertEqual(self.target.sent, ["crash motor-drv", "crash motor-drv"])

    def test_allow_host_admits_exactly_the_named_hosts(self):
        self.start(bind_name="0.0.0.0", extra=["lab-pc.local", "LAB-2.example"])
        p = self.port
        self.assertEqual(self.post("/api/inject", f"lab-pc.local:{p}", f"http://lab-pc.local:{p}"), 200)
        self.assertEqual(self.post("/api/inject", f"lab-2.example:{p}", f"http://lab-2.example:{p}"), 200)
        self.assertEqual(self.post("/api/inject", f"lab-pc.local:{p}", "http://evil.example"), 403)
        self.assertEqual(self.get("/api/snapshot", f"other.local:{p}"), 403)
        self.assertEqual(self.get("/api/snapshot", f"lab-pc.local.evil.example:{p}"), 403)
        # A wildcard bind address adds no name: the machine's LAN address needs --allow-host.
        self.assertEqual(self.get("/api/snapshot", f"192.168.1.20:{p}"), 403)
        self.assertEqual(self.target.sent, ["crash motor-drv", "crash motor-drv"])

    def test_allow_host_values_with_a_port_or_ipv6_brackets_are_understood(self):
        hosts = server.allowed_hosts("0.0.0.0", ["lab-pc.local:8800", "[fe80::1]", "[fd00::2]:8800", "Lab-3.Example"])
        for name in ("lab-pc.local", "fe80::1", "fd00::2", "lab-3.example"):
            self.assertIn(name, hosts)
        self.assertEqual(server.allowed_hosts("::1", []), {"localhost", "127.0.0.1", "::1"})

    def test_an_empty_allow_host_does_not_admit_a_missing_host_header(self):
        self.start(extra=["", "  "])
        self.assertNotIn("", server.Handler.allowed_hosts)
        self.assertEqual(self.raw("GET /api/snapshot HTTP/1.0\r\n\r\n"), 403)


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
