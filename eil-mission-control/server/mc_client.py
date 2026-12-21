"""Stdlib HTTP client for the Mission Control API. Never exposes the key."""
import ipaddress
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

FALLBACK_URL = "http://127.0.0.1:8080"
TIMEOUT = 30
MAX_BYTES = 10_000_000
EXPORT_FORMATS = ("json", "csv", "markdown")
_ID_RE = re.compile(r"^[A-Za-z0-9._:-]+$")


class McError(Exception):
    """Error with a message that is safe to show (never contains the key)."""


def _env(*names):
    for n in names:
        v = os.environ.get(n, "").strip()
        if v:
            return v
    return ""


def resolve_config():
    # The plugin host exports userConfig values as CLAUDE_PLUGIN_OPTION_<KEY>.
    url = _env("CLAUDE_PLUGIN_OPTION_API_URL", "MISSION_CONTROL_URL") or FALLBACK_URL
    key = _env("CLAUDE_PLUGIN_OPTION_API_KEY", "MISSION_CONTROL_KEY")
    return url, key


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """Mission Control needs no redirects; following one could carry the key away."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise McError("server answered with a redirect (HTTP %d); refusing to follow" % code)


_OPENER = urllib.request.build_opener(_RefuseRedirects)


def _is_loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _redact(text, key):
    text = str(text)
    return text.replace(key, "[redacted]") if key else text


class Client:
    def __init__(self, url=None, key=None, timeout=TIMEOUT):
        if url is None and key is None:
            url, key = resolve_config()
        self.key = key or ""
        self.timeout = timeout
        p = urllib.parse.urlparse(url or FALLBACK_URL)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise McError("api_url must be an http(s) URL")
        if p.username or p.password:
            raise McError("api_url must not contain credentials")
        if self.key and p.scheme == "http" and not _is_loopback(p.hostname):
            raise McError("refusing to send the API key over plain http to a non-local "
                          "host; use https")
        self.base = (url or FALLBACK_URL).rstrip("/")

    def request(self, method, path, body=None, query=None):
        url = self.base + path
        if query:
            q = {k: v for k, v in query.items() if v is not None}
            if q:
                url += "?" + urllib.parse.urlencode(q)
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with _OPENER.open(req, timeout=self.timeout) as r:
                raw = r.read(MAX_BYTES).decode("utf-8", "replace")
                status = r.status
        except McError:
            raise
        except urllib.error.HTTPError as e:
            detail = _redact(e.read().decode("utf-8", "replace")[:500], self.key)
            raise McError("HTTP %d from %s %s: %s" % (e.code, method, path, detail))
        except (urllib.error.URLError, OSError, ValueError) as e:
            reason = _redact(getattr(e, "reason", e), self.key)
            raise McError("request failed for %s %s: %s" % (method, path, reason))
        if not 200 <= status < 300:
            raise McError("unexpected HTTP %d from %s %s" % (status, method, path))
        if status == 204 or not raw.strip():
            return {}
        try:
            return json.loads(raw)
        except ValueError:
            return raw  # export formats may be plain text

    @staticmethod
    def _id(run_id):
        run_id = str(run_id or "")
        if not _ID_RE.match(run_id) or set(run_id) == {"."}:
            raise McError("invalid id: %r" % run_id[:80])
        return urllib.parse.quote(run_id, safe="")

    def mission_run(self, text, intelligence=None):
        body = {"text": text}
        if intelligence:
            body["intelligence"] = intelligence
        return self.request("POST", "/mission/run", body)

    def train_run(self, name, text):
        return self.request("POST", "/mission/train/" + self._id(name), {"text": text})

    def sweep_run(self, text, objective=None, context=None):
        body = {"text": text}
        if objective:
            body["objective"] = objective
        if context:
            body["context"] = context
        return self.request("POST", "/mission/sweep", body)

    def run_status(self, run_id):
        return self.request("GET", "/mission/runs/" + self._id(run_id))

    def runs_list(self, active_only=False):
        return self.request("GET", "/mission/runs",
                            query={"active_only": "true"} if active_only else None)

    def trains_list(self):
        return self.request("GET", "/mission/trains")

    def run_findings(self):
        return self.request("GET", "/mission/findings")

    def run_why(self, run_id):
        return self.request("GET", "/mission/runs/%s/why" % self._id(run_id))

    def run_review(self, run_id, review):
        return self.request("POST", "/mission/runs/%s/review" % self._id(run_id), review)

    def run_decision(self, run_id, decision):
        if decision not in ("approve", "reject"):
            raise McError("decision must be approve or reject")
        return self.request("POST", "/mission/runs/%s/decision" % self._id(run_id),
                            {"decision": decision})

    def run_export(self, run_id, fmt):
        fmt = {"md": "markdown"}.get(fmt, fmt)
        if fmt not in EXPORT_FORMATS:
            raise McError("format must be one of: " + ", ".join(EXPORT_FORMATS))
        return self.request("GET", "/mission/runs/%s/export/%s"
                            % (self._id(run_id), self._id(fmt)))
