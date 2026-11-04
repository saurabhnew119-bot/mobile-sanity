"""Create a new per-integration project folder: integrations/<name>/."""
from pathlib import Path

from .util import INTEGRATIONS_DIR, slug, ok

YAML_TEMPLATE = '''# {name} - third-party integration sanity project
# Re-run just this integration:  .\\run.ps1   (Windows)   or   ./run.sh   (macOS/Linux)
# Options: --platform android|ios  --device <udid>  --mode manual|appium  --install  --duration 120

name: {name}
description: "{description}"

app:
  android:
    package: {android_package}
    # activity: .MainActivity          # optional; default = launcher activity
    # apk: ./build/app-debug.apk        # optional; installed with --install or when app is missing
  ios:
    bundle_id: {ios_bundle}
    # ipa: ./build/app.ipa

capture:
  # Only record traffic to these hosts (substring match, or "re:<regex>"). Empty list = record everything.
  hosts:
{hosts_yaml}
  include_body: true
  max_body_bytes: 262144
  mask_headers: [authorization, cookie, set-cookie, x-api-key]

proxy:
  port: 8080
  listen_host: 0.0.0.0
  android_mode: usb            # usb = adb reverse (no Wi-Fi needed) | wifi = device points at PC LAN IP

automation:
  mode: manual                 # manual = you tap through the flow, Enter to stop | appium = run steps below
  timeout_seconds: 180         # manual mode: auto-stop after this many seconds
  appium_url: http://127.0.0.1:4723
  auto_start_appium: true      # start `appium` automatically if it is not running (Android)
  implicit_wait: 10
  settle_seconds: 3
  stop_on_failure: true
  vars: {{}}                     # e.g. amount: "100"  -> use as ${{vars.amount}}; secrets via ${{env.NAME}}
  steps:                       # default Appium flow (run.ps1 --mode appium). Find locators: mobsanity inspect {name} --watch
    - wait: 3
    - tap_if_present: {{ text: "Allow", timeout: 3 }}
    - screenshot: "home"
    # - tap:      {{ text: "Continue" }}
    # - type:     {{ id: "{android_package}:id/amount", text: "${{vars.amount}}" }}
    # - context:  webview        # for vendor pages rendered in a WebView
    # - wait_for: {{ text: "Success", timeout: 60 }}
  flows: {{}}                    # named flows: run.ps1 --flow <name>   e.g.  smoke: [ ... ]  or  refund: flows/refund.yaml

sanity:
  must_hit:                    # endpoints that MUST be called with the given status (default 2xx)
{must_hit_yaml}
  max_failures: 0              # allowed 4xx/5xx/connection errors across captured hosts
  # ignore_failures: ["/analytics", "/log"]
  max_latency_ms: 8000
  min_requests: 1
'''

RUN_PS1 = r'''# Quick sanity for this integration only. Usage: .\run.ps1 [--platform android|ios] [--device <udid>] [--mode appium]
$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "..\..\mobsanity.ps1") run $PSScriptRoot @args
exit $LASTEXITCODE
'''

RUN_SH = '''#!/usr/bin/env bash
# Quick sanity for this integration only. Usage: ./run.sh [--platform android|ios] [--device <udid>] [--mode appium]
DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$DIR/../../mobsanity.sh" run "$DIR" "$@"
'''

README = '''# {name}

{description}

| What | Where |
|---|---|
| Config (app ids, hosts, steps, sanity rules) | `integration.yaml` |
| Run sanity (Windows) | `.\\run.ps1` |
| Run sanity (macOS/Linux) | `./run.sh` |
| Recorded sessions | `../../sessions/{name}/<timestamp>_<platform>_<device>/` |
| Last result | `../../sessions/{name}/LATEST.txt` |

Each session folder contains `flows.jsonl`, `flows/*.json` (one per request/response),
`session.har`, `summary.md` and `sanity.json`.
'''


def create_integration(name: str, description: str, android_package: str | None,
                       ios_bundle: str | None, hosts: list, must_hit: list) -> Path:
    folder_name = slug(name.lower().replace(" ", "-"))
    folder = INTEGRATIONS_DIR / folder_name
    if folder.exists():
        raise FileExistsError(f"Integration folder already exists: {folder}")
    folder.mkdir(parents=True)

    hosts_yaml = "\n".join(f"    - {h}" for h in hosts) if hosts else "    []"
    if must_hit:
        must_hit_yaml = "\n".join(f"    - {{ path: \"{p}\", status: 2xx }}" for p in must_hit)
    else:
        must_hit_yaml = ('    []\n    # - { method: POST, path: "/v1/orders", status: 2xx }\n'
                         '    # - { host: api.example.com, path: "^/v1/payments/", status: [200, 201] }')
    yaml_text = YAML_TEMPLATE.format(
        name=folder_name,
        description=description or f"{name} third-party integration",
        android_package=android_package or "com.example.app",
        ios_bundle=ios_bundle or "com.example.app",
        hosts_yaml=hosts_yaml,
        must_hit_yaml=must_hit_yaml,
    )
    (folder / "integration.yaml").write_text(yaml_text, encoding="utf-8")
    (folder / "run.ps1").write_text(RUN_PS1, encoding="utf-8")
    (folder / "run.sh").write_text(RUN_SH, encoding="utf-8", newline="\n")
    (folder / "README.md").write_text(README.format(name=folder_name,
                                                    description=description or ""), encoding="utf-8")
    try:
        (folder / "run.sh").chmod(0o755)
    except Exception:
        pass
    ok(f"Created {folder}")
    return folder
