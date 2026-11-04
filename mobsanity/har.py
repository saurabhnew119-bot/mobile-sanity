"""Build a HAR 1.2 file from the recorded flows (masked headers stay masked)."""
import json
from pathlib import Path

from . import __version__


def _headers(h: dict) -> list:
    return [{"name": k, "value": str(v)} for k, v in (h or {}).items()]


def _body_text(body: dict):
    if not body:
        return "", None
    if "json" in body:
        return json.dumps(body["json"], ensure_ascii=False), None
    if "text" in body:
        return body["text"], None
    if "base64" in body:
        return body["base64"], "base64"
    return "", None


def write_har(session_dir: Path, flows: list, integration_name: str) -> Path:
    entries = []
    for f in flows:
        req, resp = f["request"], f.get("response")
        req_text, _ = _body_text(req.get("body"))
        entry = {
            "startedDateTime": f.get("started_iso") or f["time"],
            "time": f["duration_ms"],
            "request": {
                "method": req["method"],
                "url": req["url"],
                "httpVersion": req.get("http_version", "HTTP/1.1"),
                "cookies": [],
                "headers": _headers(req.get("headers")),
                "queryString": [{"name": k, "value": str(v)} for k, v in (req.get("query") or {}).items()],
                "headersSize": -1,
                "bodySize": req.get("body", {}).get("size", 0),
            },
            "cache": {},
            "timings": {"send": 0, "wait": f["duration_ms"], "receive": 0},
            "comment": f.get("error") or "",
        }
        if req_text:
            entry["request"]["postData"] = {"mimeType": req.get("body", {}).get("mime", ""), "text": req_text}
        if resp:
            text, enc = _body_text(resp.get("body"))
            content = {"size": resp.get("body", {}).get("size", 0),
                       "mimeType": resp.get("body", {}).get("mime", ""), "text": text}
            if enc:
                content["encoding"] = enc
            entry["response"] = {
                "status": resp["status"],
                "statusText": resp.get("reason") or "",
                "httpVersion": resp.get("http_version", "HTTP/1.1"),
                "cookies": [],
                "headers": _headers(resp.get("headers")),
                "content": content,
                "redirectURL": (resp.get("headers") or {}).get("location", ""),
                "headersSize": -1,
                "bodySize": resp.get("body", {}).get("size", 0),
            }
        else:
            entry["response"] = {"status": 0, "statusText": f.get("error") or "", "httpVersion": "",
                                 "cookies": [], "headers": [], "content": {"size": 0, "mimeType": ""},
                                 "redirectURL": "", "headersSize": -1, "bodySize": 0}
        entries.append(entry)
    har = {"log": {"version": "1.2",
                   "creator": {"name": "mobsanity", "version": __version__},
                   "comment": f"integration={integration_name}",
                   "entries": entries}}
    out = session_dir / "session.har"
    out.write_text(json.dumps(har, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
