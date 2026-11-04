"""Evaluate recorded flows against integration.yaml -> sanity rules. Produces PASS/FAIL."""
import json
import re
from pathlib import Path


def load_flows(session_dir: Path) -> list:
    f = session_dir / "flows.jsonl"
    if not f.exists():
        return []
    flows = []
    with open(f, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                flows.append(json.loads(line))
    return flows


def _status_matches(status, rule) -> bool:
    if rule is None:
        return True
    if status is None:
        return False
    rules = rule if isinstance(rule, list) else [rule]
    for r in rules:
        r = str(r).lower()
        if r.endswith("xx") and len(r) == 3:
            if str(status)[0] == r[0]:
                return True
        elif r.isdigit() and int(r) == status:
            return True
    return False


def _flow_matches(flow: dict, rule: dict) -> bool:
    req = flow["request"]
    if rule.get("method") and req["method"].upper() != str(rule["method"]).upper():
        return False
    if rule.get("host") and str(rule["host"]).lower() not in req["host"].lower():
        return False
    if rule.get("path") and not re.search(str(rule["path"]), req["path"]):
        return False
    if rule.get("url") and not re.search(str(rule["url"]), req["url"]):
        return False
    return True


def evaluate(flows: list, sanity: dict, step_results=None) -> dict:
    checks = []

    # 1. Required endpoints
    for rule in sanity.get("must_hit") or []:
        matches = [f for f in flows if _flow_matches(f, rule)]
        want_status = rule.get("status", "2xx")
        good = [f for f in matches
                if f.get("response") and _status_matches(f["response"]["status"], want_status)]
        label = " ".join(str(x) for x in [rule.get("method", "ANY"), rule.get("host", ""),
                                          rule.get("path") or rule.get("url", "")] if x)
        if not matches:
            checks.append({"check": f"must_hit {label}", "passed": False,
                           "detail": "endpoint was never called"})
        elif not good:
            seen = sorted({str(f["response"]["status"]) if f.get("response") else "ERR" for f in matches})
            checks.append({"check": f"must_hit {label}", "passed": False,
                           "detail": f"called {len(matches)}x but status {seen} != {want_status}"})
        else:
            checks.append({"check": f"must_hit {label}", "passed": True,
                           "detail": f"{len(good)}/{len(matches)} call(s) returned {want_status}"})

    # 2. Failure budget across captured traffic
    max_fail = sanity.get("max_failures")
    if max_fail is not None:
        failed = [f for f in flows if f.get("error") or (f.get("response") and f["response"]["status"] >= 400)]
        ignore = sanity.get("ignore_failures") or []  # url regexes allowed to fail
        failed = [f for f in failed if not any(re.search(p, f["request"]["url"]) for p in ignore)]
        detail = "; ".join(f"{f['request']['method']} {f['request']['url']} -> "
                           f"{f['response']['status'] if f.get('response') else f.get('error')}"
                           for f in failed[:5])
        checks.append({"check": f"failures <= {max_fail}", "passed": len(failed) <= int(max_fail),
                       "detail": f"{len(failed)} failed request(s). {detail}".strip()})

    # 3. Latency budget
    max_lat = sanity.get("max_latency_ms")
    if max_lat:
        slow = [f for f in flows if f["duration_ms"] > int(max_lat)]
        detail = "; ".join(f"{f['request']['method']} {f['request']['path']} {f['duration_ms']}ms" for f in slow[:5])
        checks.append({"check": f"latency <= {max_lat}ms", "passed": not slow,
                       "detail": f"{len(slow)} slow request(s). {detail}".strip()})

    # 4. Minimum traffic (catches 'proxy not configured' runs)
    min_flows = int(sanity.get("min_requests", 1))
    checks.append({"check": f"captured >= {min_flows} request(s)", "passed": len(flows) >= min_flows,
                   "detail": f"{len(flows)} captured" + ("" if flows else
                             " - is the device proxy / CA cert set up? See mitmdump.log")})

    # 5. Automation steps
    if step_results:
        failed_steps = [s for s in step_results if s["status"] != "ok"]
        checks.append({"check": "automation steps", "passed": not failed_steps,
                       "detail": f"{len(step_results) - len(failed_steps)}/{len(step_results)} steps ok"
                                 + (f"; first failure: {failed_steps[0]['detail'][:200]}" if failed_steps else "")})

    passed = all(c["passed"] for c in checks)
    return {"result": "PASS" if passed else "FAIL", "checks": checks, "total_requests": len(flows)}
