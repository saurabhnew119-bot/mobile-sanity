# mobile-sanity - Project Guide

This guide is for a teammate who needs to set up, run, or extend `mobsanity`.
Everything here is based on the code in this repo. If the code and this guide disagree, the code wins.

- Config template: [`integrations/integration.example.yaml`](../integrations/integration.example.yaml)
- Short overview: [`README.md`](../README.md)

> **Newer version:** active development continues in the separate **MobileIntegrationSanity** repository
> (same tool, same `mobsanity` package). When this guide was written (December 2026), the Python code,
> launchers, `requirements.txt` and example integrations in both repos were identical. The only differences
> were the README title, a VS Code workspace file (`MobileIntegrationSanity.code-workspace`) and a blank line
> in `.vscode/launch.json` in MobileIntegrationSanity. Expect new features and fixes to land there first.

---

## 1. What it does and who it is for

`mobsanity` is a command line tool for QA and mobile developers.

1. You plug a **physical** Android or iOS device into your PC.
2. The tool starts a local HTTPS proxy (mitmproxy) and points the device at it.
3. It launches your app. You tap through a flow by hand, or Appium taps through it for you.
4. It records every request and response to the third-party hosts you care about.
5. It checks the recording against simple rules (for example "POST /v1/orders must return 2xx").
6. It writes a report and returns **PASS** (exit code 0) or **FAIL** (exit code 1).

Each third-party integration (payment gateway, KYC provider, and so on) is its own small folder
under `integrations/<name>/`. You can re-run just one integration whenever you need a quick sanity check.

It does **not** work with emulators or simulators on purpose. Device detection only lists physical
devices from `adb devices` and `pymobiledevice3 usbmux list --usb`.

---

## 2. Architecture

```mermaid
flowchart TD
    U[Tester] -->|mobsanity.ps1 / mobsanity.sh / integrations/NAME/run.ps1| L[Launcher scripts]
    L -->|creates .venv on first run, then python -m mobsanity| CLI[cli.py<br/>argparse subcommands]

    CLI -->|new| SC[scaffold.py<br/>creates integrations/NAME/]
    CLI -->|load integration.yaml| CFG[config.py<br/>defaults + validation]
    CLI -->|devices / setup-cert| DEV
    CLI -->|run / run-all / inspect| RUN[runner.py<br/>one session]

    CFG --> INT[(integrations/NAME/integration.yaml<br/>flows/*.yaml)]

    RUN --> DEV[devices/<br/>android.py via adb<br/>ios.py via pymobiledevice3]
    RUN --> PX[proxy/proxy_server.py<br/>starts mitmdump]
    PX -->|mitmdump -s| ADD[proxy/recorder_addon.py<br/>filters hosts, masks headers]
    RUN -->|mode appium / --flow / inspect| AF[automation/appium_flow.py<br/>YAML steps]
    AF -->|auto-starts if local and not running| AP[Appium server<br/>uiautomator2 / XCUITest]
    AP --> PH[Physical device + app]
    DEV -->|install, launch, set proxy| PH
    PH -->|HTTP/HTTPS traffic| ADD

    ADD -->|flows.jsonl, flows/*.json, recorder.log| SES[(sessions/NAME/TIMESTAMP_PLATFORM_DEVICE/)]
    RUN --> SAN[sanity.py<br/>evaluate rules]
    SAN --> REP[report.py + har.py]
    REP -->|summary.md, sanity.json, session.har,<br/>device.json, steps.json, LATEST.txt| SES
```

### Components

| Component | File(s) | What it does |
|---|---|---|
| Launchers | `mobsanity.ps1`, `mobsanity.sh` | Create `.venv` and install `requirements.txt` the first time. Then run `python -m mobsanity` with your arguments. |
| Per-integration launchers | `integrations/<name>/run.ps1`, `run.sh` | Call the main launcher with `run <this folder>` plus your extra flags. |
| CLI | `mobsanity/cli.py` | Defines the subcommands (`devices`, `new`, `list`, `run`, `run-all`, `setup-cert`, `inspect`, `sessions`). |
| Config loader | `mobsanity/config.py` | Reads `integration.yaml`, merges it with built-in defaults, and checks that `app.android` or `app.ios` is set. |
| Scaffold | `mobsanity/scaffold.py` | Creates a new `integrations/<name>/` folder with `integration.yaml`, `run.ps1`, `run.sh`, `README.md`. |
| Runner | `mobsanity/runner.py` | Runs one session: pick device, start proxy, set device proxy, install/launch app, wait (manual) or run steps (Appium), clean up, evaluate, report. Also runs `inspect`. |
| Devices | `mobsanity/devices/android.py`, `ios.py`, `base.py` | Android uses `adb` (install, launch, `adb reverse`, global HTTP proxy, push CA cert). iOS uses `pymobiledevice3` (install, launch, kill). The iOS Wi-Fi proxy is set by hand on the phone. |
| Proxy | `mobsanity/proxy/proxy_server.py` | Starts `mitmdump` on `proxy.listen_host:proxy.port` with the recorder addon. Stops it by writing a `STOP` file. |
| Recorder addon | `mobsanity/proxy/recorder_addon.py` | Runs inside mitmproxy. Records only hosts that match `capture.hosts`. Masks headers in `capture.mask_headers`. Writes `flows.jsonl` and one JSON file per request. Logs TLS handshake failures. |
| Appium flows | `mobsanity/automation/appium_flow.py` | Starts a local Appium server if needed, opens a session, runs the YAML steps, saves screenshots and page source on failure. Also dumps on-screen elements for `inspect`. |
| Sanity rules | `mobsanity/sanity.py` | Checks `must_hit`, failure budget, latency budget, minimum request count, and Appium step results. |
| Reports | `mobsanity/report.py`, `mobsanity/har.py` | Write `summary.md`, `sanity.json`, `device.json`, `steps.json`, `session.har`, and `sessions/<name>/LATEST.txt`. |

---

## 3. Prerequisites

Only what the code really calls.

| Need | Why | Notes |
|---|---|---|
| Python 3.10 or newer | The code uses `str \| None` type syntax. | `python` (Windows) or `python3` (macOS/Linux) must be on PATH for the first launcher run. |
| Python packages | `requirements.txt`: `mitmproxy>=10.0`, `pymobiledevice3>=4.0`, `Appium-Python-Client>=4.0`, `PyYAML>=6.0` | Installed into `.venv` by the launcher. |
| `adb` on PATH | Android device list, install, launch, `adb reverse`, proxy settings, cert push. | Android SDK platform-tools. Not needed for iOS-only use. |
| Android phone | USB debugging ON, prompt accepted. | Debug/QA app build whose `network_security_config` trusts user CAs. |
| iOS: usbmuxd | `pymobiledevice3` talks to the phone through it. | Windows: install iTunes or the Apple Devices app. macOS: built in. Linux: `usbmuxd` package. |
| iPhone | Trust This Computer, Developer Mode ON (iOS 16+). | QA build without certificate pinning. |
| mitmproxy CA on the device | Needed to decrypt HTTPS. | Created in `~/.mitmproxy/` on first proxy start. See `setup-cert` below. |
| Appium (optional) | Only for `--mode appium`, `--flow`, and `inspect`. | `appium` on PATH (Node.js). Android needs the `uiautomator2` driver. iOS (XCUITest) needs an Appium server on a Mac with Xcode. |

---

## 4. Setup (step by step)

1. Clone the repo and open a terminal in the repo root.
2. Run the launcher once. It creates `.venv` and installs the packages.
   ```powershell
   .\mobsanity.ps1 devices        # Windows
   ```
   ```bash
   ./mobsanity.sh devices         # macOS / Linux
   ```
3. Connect the phone.
   - Android: enable USB debugging, plug in, accept the prompt. Check with `adb devices`.
   - iOS: plug in, tap Trust This Computer, turn on Developer Mode.
4. Install the mitmproxy CA on the phone (needed for HTTPS):
   ```powershell
   .\mobsanity.ps1 setup-cert --platform android
   ```
   - Android: the cert is pushed to `/sdcard/Download/mitmproxy-ca-cert.cer` and Security settings open.
     Finish with Install a certificate > CA certificate.
   - iOS: the command prints the steps. Set the Wi-Fi proxy first, open `http://mitm.it` in Safari,
     install the profile, then enable full trust in Certificate Trust Settings.
5. (Optional, for Appium) Install Appium and the Android driver:
   ```powershell
   npm i -g appium
   appium driver install uiautomator2
   ```
6. Create or edit an integration (see section 6), then run it (section 5).

---

## 5. How to run

All commands below exist in `mobsanity/cli.py`. On macOS/Linux use `./mobsanity.sh` instead of `.\mobsanity.ps1`.

### Subcommands

| Command | What it does |
|---|---|
| `.\mobsanity.ps1 devices` | List connected physical Android and iOS devices. Exit 1 if none. |
| `.\mobsanity.ps1 list` | List integrations, their app ids, and the last result. |
| `.\mobsanity.ps1 new <name> [options]` | Scaffold `integrations/<name>/`. |
| `.\mobsanity.ps1 run <name or folder> [options]` | Record and sanity-check one integration. |
| `.\mobsanity.ps1 run-all [options]` | Run every integration one after another. Exit 0 only if all pass. |
| `.\mobsanity.ps1 setup-cert [--platform android\|ios] [--device <udid>]` | Find or generate the mitmproxy CA and install/explain it on the device. |
| `.\mobsanity.ps1 inspect <name> [--platform ...] [--device ...] [--watch]` | Open an Appium session and print element ids, accessibility ids and texts (to write steps). |
| `.\mobsanity.ps1 sessions <name>` | List recorded sessions with result and request count. |
| `.\mobsanity.ps1 --version` | Print the version. |

### Flags

`new`:

| Flag | Meaning |
|---|---|
| `--description`, `-d` | Description text. |
| `--android-package` | Android package id. Placeholder `com.example.app` if omitted. |
| `--ios-bundle` | iOS bundle id. Placeholder `com.example.app` if omitted. |
| `--hosts` | Comma-separated hosts to capture. |
| `--must-hit` | Comma-separated path regexes that must return 2xx. |

`run` and `run-all`:

| Flag | Meaning |
|---|---|
| `--platform android\|ios` | Pick the platform when both kinds of device are plugged in. |
| `--device <udid>` | Pick one device by adb serial or iOS UDID. Needed when more than one device matches. |
| `--mode manual\|appium` | Override `automation.mode`. |
| `--duration <seconds>` | Manual mode: stop recording after this many seconds. Default is `automation.timeout_seconds`. |
| `--flow <name>` | Run a named flow from `automation.flows`. Implies `--mode appium`. |
| `--install` | `run` only. (Re)install the apk/ipa from `integration.yaml` first. |
| `--keep-app` | `run` only. Leave the app running after the session. |

### Examples

```powershell
.\integrations\payment-gateway\run.ps1                       # manual mode, single connected device
.\integrations\payment-gateway\run.ps1 --platform ios
.\integrations\payment-gateway\run.ps1 --flow smoke          # Appium flow
.\mobsanity.ps1 inspect payment-gateway --watch              # find locators
.\mobsanity.ps1 run-all --platform android
.\mobsanity.ps1 sessions payment-gateway
```

### What happens in a run

1. The device is picked (`adb` or `pymobiledevice3`).
2. A new folder `sessions/<integration>/<timestamp>_<platform>_<device>[_<flow>]/` is created.
3. `mitmdump` starts on `proxy.port`. The run fails early if the port is already in use.
4. Android: the device proxy is set over USB (`adb reverse`) or to the PC LAN IP (`android_mode: wifi`).
   iOS: the tool prints the PC IP and port. You set the Wi-Fi proxy on the phone by hand.
5. If an apk/ipa is configured, it is installed when `--install` is given or the app is missing.
6. Manual mode: the app is launched. Use it, then press Enter (or wait for the timeout).
   Appium mode: Appium launches the app and runs the steps.
7. The app is stopped (unless `--keep-app`), the device proxy is cleared, and the proxy stops.
   On iOS you must switch the Wi-Fi proxy back to Off yourself.
8. Sanity rules are evaluated and the report is written. Exit code 0 = PASS, 1 = FAIL.

You can also run and debug from VS Code: `.vscode/launch.json` and `.vscode/tasks.json` contain ready-made entries.

---

## 6. How to add a new integration

1. Scaffold it:
   ```powershell
   .\mobsanity.ps1 new my-vendor --android-package com.example.app --ios-bundle com.example.app `
       --hosts api.vendor.example --must-hit "/v1/orders" -d "Vendor checkout"
   ```
   This creates `integrations/my-vendor/` with `integration.yaml`, `run.ps1`, `run.sh` and `README.md`.
   The command fails if the folder already exists.
2. Open `integrations/my-vendor/integration.yaml`. Use
   [`integrations/integration.example.yaml`](../integrations/integration.example.yaml) as the reference for every key.
3. Set `capture.hosts` to the vendor hosts only. An empty list records **all** traffic from the phone.
4. Write `sanity.must_hit` rules for the endpoints that prove the integration works.
5. Run it once in manual mode: `.\integrations\my-vendor\run.ps1`. Check `summary.md`.
6. (Optional) Add Appium steps. Use `.\mobsanity.ps1 inspect my-vendor --watch` to find locators.
   Put the default flow under `automation.steps`, and named flows under `automation.flows`.
   A long flow can live in its own file, for example `flows/refund.yaml` with a `steps:` list.
7. Keep secrets out of the YAML. Use `${env.NAME}` in steps and set the environment variable on your machine.

Folders whose name starts with `_` are ignored by `list` and `run-all`.

### Appium step actions

One key per step. Locator keys: `accessibility_id`, `id`, `xpath`, `text`, `class_name`, `predicate`,
`class_chain`, `uiautomator`. Add `timeout:` (seconds) to any locator step.

`wait`, `log`, `tap`, `tap_if_present`, `long_press`, `tap_xy`, `type`, `clear`, `wait_for`, `wait_for_gone`,
`assert_visible`, `assert_text`, `back`, `press_key` (Android only), `hide_keyboard`, `scroll`, `scroll_to`,
`swipe`, `context` (`webview` / `native` / exact name), `screenshot`, `activate_app`, `terminate_app`.

Full examples are in the docstring at the top of `mobsanity/automation/appium_flow.py` and in `README.md`.

---

## 7. Configuration reference

There is one config file per integration: `integrations/<name>/integration.yaml`.
The template with every key is [`integrations/integration.example.yaml`](../integrations/integration.example.yaml).
Defaults below come from `DEFAULTS` in `mobsanity/config.py` or from the `.get(..., default)` calls in the code.
"Scaffold" means the value written by `mobsanity new` when there is no code default.

| Setting | Required? | Default | Meaning |
|---|---|---|---|
| `name` | No | folder name | Display name of the integration. |
| `description` | No | `""` | Free text shown in reports. |
| `app.android.package` | Yes, for Android runs | none | Android package id. At least one of `app.android` / `app.ios` must exist. |
| `app.android.activity` | No | launcher activity | Activity to start (`.MainActivity` or `pkg/.Activity`). |
| `app.android.apk` | No | none | Path to an apk (relative to the integration folder). Installed with `--install` or when the app is missing. |
| `app.ios.bundle_id` | Yes, for iOS runs | none | iOS bundle id. |
| `app.ios.ipa` | No | none | Path to an ipa. Same install rules as `apk`. |
| `capture.hosts` | No | `[]` (all traffic) | Hosts to record. Plain value = exact, subdomain or substring match. `re:<regex>` = regex. |
| `capture.include_body` | No | `true` | Record request and response bodies. |
| `capture.max_body_bytes` | No | `262144` | Bodies longer than this are cut and marked `truncated`. |
| `capture.mask_headers` | No | `[authorization, cookie, set-cookie, x-api-key]` | Header names (case-insensitive) replaced with `***MASKED***`. Setting this list replaces the default list. |
| `proxy.port` | No | `8080` | Port mitmdump listens on. Must be free. |
| `proxy.listen_host` | No | `0.0.0.0` | Address mitmdump binds to. |
| `proxy.android_mode` | No | `usb` | `usb` = `adb reverse` (no Wi-Fi). `wifi` = phone points at the PC LAN IP. |
| `automation.mode` | No | `manual` | `manual` or `appium`. Overridden by `--mode` / `--flow`. |
| `automation.timeout_seconds` | No | `180` | Manual mode: auto-stop after this many seconds. |
| `automation.appium_url` | No | `http://127.0.0.1:4723` | Appium server URL. Use a Mac's URL for iOS. |
| `automation.auto_start_appium` | No | `true` | Start `appium` if the URL is local and the port is closed. |
| `automation.implicit_wait` | No | `10` | Default seconds to wait for elements. |
| `automation.settle_seconds` | No | `3` | Seconds to keep recording after the last step. |
| `automation.stop_on_failure` | No | `true` | Stop the flow at the first failed step. |
| `automation.vars` | No | `{}` | Values for `${vars.NAME}` in steps. `${env.NAME}` reads environment variables. |
| `automation.capabilities` | No | `{}` | Extra Appium capabilities. Keys without `:` get the `appium:` prefix. |
| `automation.steps` | Yes, for Appium mode without `--flow` | `[]` | Default step list. |
| `automation.flows` | No | `{}` | Named flows: a step list, or a path to a YAML file with a `steps:` list. |
| `sanity.must_hit` | No | `[]` | Rules with optional `method`, `host` (substring), `path` (regex), `url` (regex), `status` (default `2xx`; number, `Nxx`, or list). |
| `sanity.max_failures` | No | `0` | Allowed 4xx/5xx/connection errors. `null` turns the check off. |
| `sanity.ignore_failures` | No | `[]` | URL regexes whose failures are not counted. |
| `sanity.max_latency_ms` | No | `null` (off); scaffold writes `8000` | Fail if any request is slower than this. |
| `sanity.min_requests` | No | `1` | Fail if fewer requests were captured (catches "proxy not set"). |

### Environment variables

| Variable | Required? | Default | Meaning |
|---|---|---|---|
| `MOBSANITY_IOS_TUNNEL` | No | `userspace` | iOS 17+ only. Set to `tunneld` to use a running `python -m pymobiledevice3 remote tunneld` (admin) instead of the built-in userspace tunnel. |
| any name used as `${env.NAME}` | Only if a step uses it | none | Secret or per-machine values for Appium steps. A missing variable fails the step. |

`MOBSANITY_CAPTURE` is set internally by the proxy for the recorder addon. Do not set it yourself.

---

## 8. Project layout

```
mobile-sanity/
  mobsanity.ps1 / mobsanity.sh      launchers (create .venv on first run)
  requirements.txt                  Python dependencies
  mobsanity/                        the tool
    cli.py  config.py  runner.py  scaffold.py  sanity.py  report.py  har.py  util.py
    devices/     android.py  ios.py  base.py
    proxy/       proxy_server.py  recorder_addon.py
    automation/  appium_flow.py
  integrations/
    integration.example.yaml        commented config template (not an integration itself)
    payment-gateway/                example integration (with flows/refund.yaml)
    kyc-provider/                   example integration
  docs/PROJECT_GUIDE.md             this guide
  .vscode/                          VS Code launch/tasks/settings
  sessions/                         recorded runs (git-ignored, created at run time)
  .venv/                            virtual env (git-ignored, created by the launcher)
```

---

## 9. Data, storage and security

**Where data goes**

- Every run writes to `sessions/<integration>/<timestamp>_<platform>_<device>[_<flow>]/`:
  `flows.jsonl`, `flows/*.json`, `session.har`, `summary.md`, `sanity.json`, `device.json`, `steps.json`,
  `capture.json`, `recorder.log`, `mitmdump.log`, `appium.log`, `screenshots/`, and `stepN-failed-source.xml` on failures.
- `inspect` writes to `sessions/<integration>/_inspect/`.
- `sessions/<integration>/LATEST.txt` holds the path and result of the last run.
- The mitmproxy CA (including its private key) lives in `~/.mitmproxy/` in your home folder, not in the repo.

**Treat recorded traffic as sensitive**

- Recordings can contain personal data (names, phone numbers, ID numbers, addresses), payment data,
  session ids, OTPs and API tokens.
- Only the headers listed in `capture.mask_headers` are masked. **Bodies, URLs and query strings are stored
  as-is.** Screenshots and page-source XML can also show personal data.
- `sessions/` is in `.gitignore`. **Never commit recorded sessions, HAR files, screenshots or logs.**
  Do not paste them into tickets or chats without removing personal data and tokens first.
- Delete old session folders when you no longer need them.

**Other notes**

- Do not put real secrets in `integration.yaml`. It is committed. Use `${env.NAME}` for secrets.
  Only use public sandbox/test values in `automation.vars`.
- `mitmdump` listens on `0.0.0.0` by default, so other machines on your network can reach the proxy while
  a run is active. Use a trusted network, or set `proxy.listen_host` to `127.0.0.1` when you use `android_mode: usb`.
- The proxy runs with `ssl_insecure=true` (it does not verify upstream server certificates). Use it for testing only.
- A locally auto-started Appium server runs with `--relaxed-security`.
- Remove the mitmproxy CA from the phone when you are done testing.
- `*.apk` and `*.ipa` are git-ignored. Keep app builds out of the repo.

---

## 10. Troubleshooting

| Problem | What to check |
|---|---|
| `No physical devices found` | Android: `adb devices` (accept the USB debugging prompt). iOS: `python -m pymobiledevice3 usbmux list`. |
| `Multiple devices found` | Add `--device <udid>` or `--platform`. |
| `Port 8080 is already in use` | Stop the other proxy (Charles, Fiddler, another mitmdump) or change `proxy.port`. |
| 0 requests captured | The phone is not using the proxy. Android: `adb reverse --list`. iOS: Wi-Fi proxy not set, or the PC firewall blocks the port. Also check `capture.hosts`. |
| `TLS handshake FAILED` in `recorder.log` | The phone does not trust the mitmproxy CA, or the app pins certificates. Run `setup-cert` and use a QA build that trusts user CAs. |
| `mitmproxy CA cert not found yet` warning | Run `.\mobsanity.ps1 setup-cert --platform <platform>`. |
| iOS `usbmuxd is not running` | Install iTunes or the Apple Devices app (Windows), or `usbmuxd` (Linux). |
| iOS launch fails on iOS 17+ | Retry (the userspace tunnel can take about 10s), or run `python -m pymobiledevice3 remote tunneld` as admin and set `MOBSANITY_IOS_TUNNEL=tunneld`. If the message mentions the developer disk image, run `python -m pymobiledevice3 mounter auto-mount --udid <udid>`. |
| `Appium server not running and 'appium' not found on PATH` | Install Appium (`npm i -g appium`) and the `uiautomator2` driver. |
| Appium on iOS from Windows | Not possible. XCUITest needs macOS. Use manual mode, or set `automation.appium_url` to a Mac. |
| `Context 'webview' not available` | The Android QA build needs `setWebContentsDebuggingEnabled(true)`. |
| `Undefined env.NAME used in step` | Set that environment variable before running. |
| `automation.steps is empty` | Add steps, use `--flow <name>`, or run with `--mode manual`. |
| A failed Appium step | Look at `screenshots/` and `stepN-failed-source.xml` in the session folder. |
| Phone has no internet after a crash | Android: `adb shell settings put global http_proxy :0`. iOS: set the Wi-Fi proxy to Off. |

---

## 11. How to update

1. Pull the latest code: `git pull`.
2. The launcher only installs packages when `.venv` is missing. After `requirements.txt` changes, update the venv:
   ```powershell
   .\.venv\Scripts\python -m pip install -r requirements.txt      # Windows
   ```
   ```bash
   ./.venv/bin/python -m pip install -r requirements.txt          # macOS / Linux
   ```
   Or delete `.venv` and run the launcher again.
3. Compare your `integration.yaml` files with `integrations/integration.example.yaml` for new keys.
4. Update the Appium driver when needed: `appium driver update uiautomator2`.
