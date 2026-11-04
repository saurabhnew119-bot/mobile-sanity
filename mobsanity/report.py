"""Write summary.md + sanity.json for a session and maintain sessions/<integration>/LATEST.txt."""
import json
from pathlib import Path


def write_report(session_dir: Path, integration, device_meta: dict, flows: list,
                 sanity: dict, step_results, notes: list) -> Path:
    from .har import write_har
    write_har(session_dir, flows, integration.name)
    (session_dir / "sanity.json").write_text(json.dumps(sanity, indent=2), encoding="utf-8")
    (session_dir / "device.json").write_text(json.dumps(device_meta, indent=2), encoding="utf-8")
    if step_results is not None:
        (session_dir / "steps.json").write_text(json.dumps(step_results, indent=2, default=str), encoding="utf-8")

    L = []
    L.append(f"# {integration.name} - session report")
    L.append("")
    L.append(f"**Result: {sanity['result']}**  ")
    L.append(f"Session: `{session_dir}`  ")
    L.append(f"Device: {device_meta.get('platform')} {device_meta.get('name')} "
             f"(OS {device_meta.get('os_version')}, id `{device_meta.get('udid')}`)  ")
    L.append(f"Requests captured: {len(flows)}  ")
    if integration.description:
        L.append(f"Integration: {integration.description}  ")
    L.append("")
    L.append("## Sanity checks")
    L.append("")
    L.append("| Check | Status | Detail |")
    L.append("|---|---|---|")
    for c in sanity["checks"]:
        L.append(f"| {c['check']} | {'PASS' if c['passed'] else 'FAIL'} | {c['detail'].replace('|', '/')} |")
    L.append("")
    if step_results is not None:
        L.append("## Automation steps")
        L.append("")
        L.append("| # | Action | Target | Status | ms |")
        L.append("|---|---|---|---|---|")
        for s in step_results:
            arg = s["arg"] if isinstance(s["arg"], str) else json.dumps(s["arg"], ensure_ascii=False)
            L.append(f"| {s['step']} | {s['action']} | `{arg[:60].replace('|', '/')}` | {s['status']} | {s['ms']} |")
        L.append("")
    L.append("## Requests")
    L.append("")
    L.append("| # | Time | Method | Host | Path | Status | ms | File |")
    L.append("|---|---|---|---|---|---|---|---|")
    flows_dir = session_dir / "flows"
    files = sorted(flows_dir.glob("*.json")) if flows_dir.exists() else []
    file_by_seq = {int(f.name[:4]): f.name for f in files if f.name[:4].isdigit()}
    for f in flows:
        r = f["request"]
        status = f["response"]["status"] if f.get("response") else f"ERR {f.get('error') or ''}"[:30]
        L.append(f"| {f['seq']} | {f['time'][11:]} | {r['method']} | {r['host']} | "
                 f"`{r['path'][:60]}` | {status} | {f['duration_ms']} | "
                 f"`flows/{file_by_seq.get(f['seq'], '')}` |")
    L.append("")
    if notes:
        L.append("## Notes")
        L.append("")
        for n in notes:
            L.append(f"- {n}")
        L.append("")
    L.append("## Files")
    L.append("")
    L.append("- `flows.jsonl` - all requests/responses, one JSON per line (headers, bodies, timings)")
    L.append("- `flows/` - one pretty JSON per request")
    L.append("- `session.har` - HAR export (open in Chrome DevTools, Charles, Proxyman, Postman)")
    L.append("- `mitmdump.log` - proxy log (TLS errors show up here if the CA cert is not trusted on the phone)")
    L.append("- `screenshots/` - Appium screenshots (automation mode)")
    L.append("")
    L.append(f"Re-run this integration: `integrations/{integration.path.name}/run.ps1` "
             f"(Windows) or `run.sh` (macOS/Linux)")
    out = session_dir / "summary.md"
    out.write_text("\n".join(L), encoding="utf-8")

    (session_dir.parent / "LATEST.txt").write_text(f"{session_dir}\n{sanity['result']}\n", encoding="utf-8")
    return out
