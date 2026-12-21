import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
sys.path.insert(0, str(SERVER))
import mc_client  # noqa: E402
import mission_control_server as srv  # noqa: E402

KEY = "sk-test-secret-123"
SEEN = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        raw = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _go(self, method):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if n else None
        SEEN.append((method, self.path, self.headers.get("Authorization"), body))
        p = self.path.split("?")[0]
        if self.headers.get("Authorization") != "Bearer " + KEY:
            return self._send(401, {"error": "bad token " + str(self.headers.get("Authorization"))})  # echo on purpose
        if method == "POST" and p == "/mission/run":
            return self._send(200, {"run_id": "run-1", "status": "started"})
        if method == "POST" and p == "/mission/train/alpha":
            return self._send(200, {"run_id": "run-2"})
        if method == "POST" and p == "/mission/train/nope":
            return self._send(404, {"error": "unknown train 'nope'"})
        if method == "POST" and p == "/mission/sweep":
            return self._send(200, {"run_id": "run-3"})
        if method == "GET" and p == "/mission/runs":
            return self._send(200, [{"id": "run-1", "phase": "running"}])
        if method == "GET" and p == "/mission/runs/run-1":
            return self._send(200, {"id": "run-1", "phase": "done"})
        if method == "GET" and p == "/mission/trains":
            return self._send(200, [{"name": "alpha", "description": "d", "agents": 3}])
        if method == "GET" and p == "/mission/findings":
            return self._send(200, {"findings": []})
        if method == "GET" and p == "/mission/runs/run-1/why":
            return self._send(200, {"why": "because"})
        if method == "POST" and p == "/mission/runs/run-1/review":
            return self._send(200, {"ok": True})
        if method == "POST" and p == "/mission/runs/run-1/decision":
            return self._send(200, {"ok": True, "decision": body["decision"]})
        if p == "/mission/redirect":
            self.send_response(302)
            self.send_header("Location", "http://localhost:9/steal")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if p == "/mission/created":
            return self._send(202, {"run_id": "run-9"})
        if p == "/mission/empty":
            self.send_response(204)
            self.end_headers()
            return
        if method == "GET" and p == "/mission/runs/run-1/export/markdown":
            return self._send(200, b"# export")
        self._send(404, {"error": "not found"})

    def do_GET(self):
        self._go("GET")

    def do_POST(self):
        self._go("POST")


@pytest.fixture
def fake(monkeypatch):
    SEEN.clear()
    s = HTTPServer(("127.0.0.1", 0), Fake)
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    url = "http://127.0.0.1:%d" % s.server_address[1]
    monkeypatch.setenv("MISSION_CONTROL_URL", url)
    monkeypatch.setenv("MISSION_CONTROL_KEY", KEY)
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_API_URL", raising=False)
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_API_KEY", raising=False)
    yield url
    s.shutdown()


def call(name, args):
    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": name, "arguments": args}})["result"]
    return r, r["content"][0]["text"]


CASES = [
    ("mission_run", {"text": "x", "intelligence": "standard"}, "run-1"),
    ("train_run", {"name": "alpha", "text": "x"}, "run-2"),
    ("sweep_run", {"text": "x", "objective": "o", "context": "c"}, "run-3"),
    ("run_status", {"run_id": "run-1"}, "done"),
    ("runs_list", {}, "running"),
    ("trains_list", {}, "alpha"),
    ("run_findings", {}, "findings"),
    ("run_why", {"run_id": "run-1"}, "because"),
    ("run_review", {"run_id": "run-1", "review": {"a": 1}}, "true"),
    ("run_decision", {"run_id": "run-1", "decision": "approve",
                      "confirmed_by_user": True}, "approve"),
    ("run_export", {"run_id": "run-1", "format": "md"}, "# export"),
]


@pytest.mark.parametrize("name,args,expect", CASES)
def test_every_tool(fake, name, args, expect):
    r, text = call(name, args)
    assert not r.get("isError"), text
    assert expect in text
    assert SEEN[-1][2] == "Bearer " + KEY


def test_request_bodies(fake):
    call("sweep_run", {"text": "x", "objective": "o"})
    assert SEEN[-1][3] == {"text": "x", "objective": "o"}
    call("run_decision", {"run_id": "run-1", "decision": "reject",
                          "confirmed_by_user": True})
    assert SEEN[-1][3] == {"decision": "reject"}


def test_bad_decision_rejected(fake):
    r, text = call("run_decision", {"run_id": "run-1", "decision": "maybe"})
    assert r["isError"]


def test_non_200_and_key_not_leaked(fake, monkeypatch):
    r, text = call("train_run", {"name": "nope", "text": "x"})
    assert r["isError"] and "404" in text
    monkeypatch.setenv("MISSION_CONTROL_KEY", "wrong")
    r, text = call("trains_list", {})
    assert r["isError"] and "401" in text and "wrong" not in text
    assert KEY not in text


def test_key_redacted_when_server_echoes(fake, monkeypatch):
    # server echoes whatever token it was sent in a 401 body
    monkeypatch.setenv("MISSION_CONTROL_KEY", "echo-me-please")
    r, text = call("trains_list", {})
    assert "echo-me-please" not in text


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://x", "javascript:1",
                                 "http://user:pw@127.0.0.1:1", "not a url"])
def test_bad_url_rejected(monkeypatch, url):
    monkeypatch.setenv("MISSION_CONTROL_URL", url)
    r, text = call("trains_list", {})
    assert r["isError"]


def test_unreachable(monkeypatch):
    monkeypatch.setenv("MISSION_CONTROL_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("MISSION_CONTROL_KEY", KEY)
    r, text = call("trains_list", {})
    assert r["isError"] and KEY not in text


def test_plugin_option_env_wins(fake, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_API_URL", fake)
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_API_KEY", KEY)
    monkeypatch.setenv("MISSION_CONTROL_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("MISSION_CONTROL_KEY", "other")
    r, text = call("trains_list", {})
    assert not r.get("isError")


def test_bad_run_id(fake):
    r, text = call("run_status", {"run_id": "../x"})
    assert r["isError"]


def test_missing_argument(fake):
    r, text = call("mission_run", {})
    assert r["isError"] and "missing" in text


def test_stdio(fake):
    import os
    env = dict(os.environ, MISSION_CONTROL_URL=fake, MISSION_CONTROL_KEY=KEY)
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "trains_list", "arguments": {}}},
    ]
    p = subprocess.run([sys.executable, str(SERVER / "mission_control_server.py")],
                       input="\n".join(json.dumps(m) for m in msgs) + "\n",
                       capture_output=True, text=True, env=env, timeout=30)
    out = [json.loads(line) for line in p.stdout.splitlines()]
    assert [o["id"] for o in out] == [1, 2, 3]
    assert out[0]["result"]["serverInfo"]["name"] == "mission-control"
    names = {t["name"] for t in out[1]["result"]["tools"]}
    assert names == {c[0] for c in CASES}
    assert "alpha" in out[2]["result"]["content"][0]["text"]
    assert KEY not in p.stdout + p.stderr


def test_decision_description_warns():
    d = next(t for t in srv.TOOLS if t["name"] == "run_decision")["description"]
    assert "explicit yes" in d and "Irreversible" in d


def test_cli(fake):
    import os
    env = dict(os.environ, MISSION_CONTROL_URL=fake, MISSION_CONTROL_KEY=KEY)
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "mission-control"),
                        "list-trains"], capture_output=True, text=True, env=env)
    assert p.returncode == 0 and "alpha" in p.stdout


def test_decision_needs_confirmation(fake):
    n = len(SEEN)
    for args in ({"run_id": "run-1", "decision": "approve"},
                 {"run_id": "run-1", "decision": "approve", "confirmed_by_user": "true"},
                 {"run_id": "run-1", "decision": "approve", "confirmed_by_user": False}):
        r, text = call("run_decision", args)
        assert r["isError"] and "confirm" in text
    assert len(SEEN) == n  # nothing reached the server


def test_redirect_not_followed(fake):
    c = mc_client.Client()
    with pytest.raises(mc_client.McError) as e:
        c.request("GET", "/mission/redirect")
    assert "redirect" in str(e.value) and KEY not in str(e.value)


def test_2xx_accepted(fake):
    c = mc_client.Client()
    assert c.request("POST", "/mission/created", {})["run_id"] == "run-9"
    assert c.request("GET", "/mission/empty") == {}


def test_key_not_sent_in_clear_to_remote():
    with pytest.raises(mc_client.McError):
        mc_client.Client("http://example.com:8080", "k")
    mc_client.Client("https://example.com", "k")
    mc_client.Client("http://[::1]:8080", "k")
    mc_client.Client("http://example.com:8080", "")


def test_bad_ids_and_formats(fake):
    for bad in ("", ".", "..", "a/b", "a b", "%2e%2e"):
        r, text = call("run_status", {"run_id": bad})
        assert r["isError"]
    r, text = call("run_export", {"run_id": "run-1", "format": "pdf"})
    assert r["isError"] and "format" in text


def test_malformed_jsonrpc_never_crashes():
    assert srv.handle([])["error"]["code"] == -32600
    assert srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": []})["error"]["code"] == -32602
    assert srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": ["x"]}})["error"]["code"] == -32602
    assert srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "runs_list", "arguments": [1]}})["error"]
    assert srv.handle({"jsonrpc": "2.0", "id": 5, "result": {}}) is None
    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "1999-01-01"}})
    assert r["result"]["protocolVersion"] == srv.DEFAULT_PROTOCOL
    lines = '[]\nnot json\n{"jsonrpc":"2.0","id":2,"method":"ping"}\n'
    p = subprocess.run([sys.executable, str(ROOT / "server" / "mission_control_server.py")],
                       input=lines, capture_output=True, text=True, timeout=20)
    out = [json.loads(x) for x in p.stdout.splitlines()]
    assert [o.get("error", {}).get("code") for o in out] == [-32600, -32700, None]
    assert out[2]["result"] == {}


def test_annotations():
    a = {t["name"]: t["annotations"] for t in srv.TOOLS}
    assert a["run_status"]["readOnlyHint"] and not a["mission_run"]["readOnlyHint"]
    assert a["run_decision"]["destructiveHint"]
