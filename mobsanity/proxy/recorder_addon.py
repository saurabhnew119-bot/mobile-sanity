"""mitmproxy addon: records every request/response of the session to disk.

Loaded by mitmdump with:  mitmdump -s recorder_addon.py
Reads its settings from the JSON file named by env MOBSANITY_CAPTURE.

Output inside the session folder:
  flows.jsonl                               one JSON object per request (append-only, live)
  flows/NNNN_METHOD_STATUS_host_path.json   pretty JSON per request
  recorder.log                              addon log
Shutdown: the runner creates <session_dir>/STOP and the addon shuts mitmproxy down cleanly
(works on Windows where signals are unreliable).
"""
import asyncio
import base64
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from mitmproxy import http, ctx


def _match_host(host: str, patterns: list) -> bool:
    if not patterns:
        return True
    host = host.lower()
    for p in patterns:
        p = str(p).lower()
        if p.startswith("re:"):
            if re.search(p[3:], host):
                return True
        elif host == p or host.endswith("." + p) or p in host:
            return True
    return False


class Recorder:
    def __init__(self):
        cfg_path = os.environ.get("MOBSANITY_CAPTURE")
        if not cfg_path:
            raise RuntimeError("MOBSANITY_CAPTURE env var not set")
        self.cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
        self.session_dir = Path(self.cfg["session_dir"])
        self.flows_dir = self.session_dir / "flows"
        self.flows_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl = open(self.session_dir / "flows.jsonl", "a", encoding="utf-8")
        self.logf = open(self.session_dir / "recorder.log", "a", encoding="utf-8")
        self.stop_file = self.session_dir / "STOP"
        self.hosts = self.cfg.get("hosts") or []
        self.include_body = self.cfg.get("include_body", True)
        self.max_body = int(self.cfg.get("max_body_bytes", 262144))
        self.mask = set(h.lower() for h in self.cfg.get("mask_headers", []))
        self.seq = 0
        self.skipped = 0

    def _log(self, msg: str):
        line = f"{datetime.now().strftime('%H:%M:%S')} {msg}"
        self.logf.write(line + "\n")
        self.logf.flush()
        ctx.log.info(f"[mobsanity] {msg}")

    def load(self, loader):
        self._log(f"recording to {self.session_dir} hosts={self.hosts or 'ALL'}")

    def running(self):
        asyncio.get_event_loop().create_task(self._watch_stop())

    async def _watch_stop(self):
        while True:
            await asyncio.sleep(0.5)
            if self.stop_file.exists():
                self._log(f"STOP requested; recorded {self.seq}, skipped {self.skipped} (host filter)")
                ctx.master.shutdown()
                return

    # ---- helpers -------------------------------------------------------
    def _headers(self, headers) -> dict:
        out = {}
        for k, v in headers.items(multi=True):
            out[k] = "***MASKED***" if k.lower() in self.mask else v
        return out

    def _body(self, msg) -> dict:
        if not self.include_body or msg is None:
            return {"size": 0}
        raw = msg.raw_content or b""
        size = len(raw)
        entry = {"size": size, "mime": (msg.headers.get("content-type") or "")}
        if size == 0:
            return entry
        try:
            content = msg.get_content(strict=False) or b""  # decoded (gzip/br etc.)
        except Exception:
            content = raw
        truncated = len(content) > self.max_body
        content = content[: self.max_body]
        ctype = entry["mime"].lower()
        try:
            text = content.decode("utf-8")
            if "json" in ctype or text.lstrip()[:1] in ("{", "["):
                try:
                    entry["json"] = json.loads(text)
                except json.JSONDecodeError:
                    entry["text"] = text
            else:
                entry["text"] = text
        except UnicodeDecodeError:
            entry["base64"] = base64.b64encode(content).decode("ascii")
        if truncated:
            entry["truncated"] = True
        return entry

    def _record(self, flow: http.HTTPFlow, error=None):
        req = flow.request
        if not _match_host(req.pretty_host, self.hosts):
            self.skipped += 1
            return
        self.seq += 1
        resp = flow.response
        started = req.timestamp_start or time.time()
        if resp is not None and resp.timestamp_end:
            ended = resp.timestamp_end
        elif flow.error is not None:
            ended = flow.error.timestamp
        else:
            ended = time.time()
        path = req.path.split("?", 1)[0]
        rec = {
            "seq": self.seq,
            "time": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(started)),
            "started_iso": datetime.fromtimestamp(started).astimezone().isoformat(timespec="milliseconds"),
            "duration_ms": int((ended - started) * 1000),
            "request": {
                "method": req.method,
                "url": req.pretty_url,
                "scheme": req.scheme,
                "host": req.pretty_host,
                "port": req.port,
                "path": path,
                "query": dict(req.query.items(multi=False)) if req.query else {},
                "http_version": req.http_version,
                "headers": self._headers(req.headers),
                "body": self._body(req),
            },
            "response": None,
            "error": error,
        }
        if resp is not None:
            rec["response"] = {
                "status": resp.status_code,
                "reason": resp.reason,
                "http_version": resp.http_version,
                "headers": self._headers(resp.headers),
                "body": self._body(resp),
            }
        self.jsonl.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.jsonl.flush()
        status = rec["response"]["status"] if rec["response"] else "ERR"
        name = f"{self.seq:04d}_{req.method}_{status}_{req.pretty_host}{path}"
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:120] + ".json"
        (self.flows_dir / name).write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        self._log(f"#{self.seq} {req.method} {status} {req.pretty_url} ({rec['duration_ms']}ms)")

    # ---- mitmproxy hooks -----------------------------------------------
    def response(self, flow: http.HTTPFlow):
        self._record(flow)

    def error(self, flow: http.HTTPFlow):
        if flow.response is None:
            self._record(flow, error=str(flow.error) if flow.error else "connection error")

    def tls_failed_client(self, data):
        # The phone does not trust the mitmproxy CA (or the app pins certs) - make it obvious.
        sni = getattr(data.context.client, "sni", None) or "?"
        self._log(f"TLS handshake FAILED from phone for {sni}: {data.conn.error}. "
                  f"Install/trust the mitmproxy CA on the device (mobsanity setup-cert) or the app pins certificates.")

    def done(self):
        for f in (self.jsonl, self.logf):
            try:
                f.close()
            except Exception:
                pass


addons = [Recorder()]
