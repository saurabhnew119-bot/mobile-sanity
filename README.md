# mobile-sanity (`mobsanity`)

> Full guide: [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md) - config template: [integrations/integration.example.yaml](integrations/integration.example.yaml)

Connect a **physical Android or iOS device**, launch your app, **record every third-party
request/response** for the session, and get a **PASS/FAIL sanity verdict**.
Every third-party integration is its own small project under `integrations/<name>/`, so you can
re-run just that folder whenever you need a quick sanity check.

```
mobile-sanity/
  mobsanity.ps1 / mobsanity.sh     launcher (creates .venv + installs deps on first run)
  mobsanity/                       the tool
  integrations/
    payment-gateway/               one folder per third-party integration
      integration.yaml             app ids, hosts to capture, automation steps, sanity rules
      run.ps1 / run.sh             <- re-run ONLY this integration
    kyc-provider/
  sessions/
    payment-gateway/
      20261031-181500_android_R58M.../   one folder per run
        flows.jsonl                every request+response (headers, bodies, timings)
        flows/0001_POST_201_api.razorpay.com_v1_orders.json
        session.har                open in Chrome DevTools / Charles / Proxyman / Postman
        summary.md                 human report with the sanity table
        sanity.json                machine-readable PASS/FAIL
        recorder.log, mitmdump.log, screenshots/
      LATEST.txt                   path + result of the last run
```

## 1. One-time setup

| Need | Android | iOS |
|---|---|---|
| PC tools | `adb` on PATH (Android platform-tools) | Windows: install **iTunes** or the **Apple Devices** app (provides usbmuxd). macOS: nothing. |
| Phone | Developer options > **USB debugging** ON, accept the prompt | Tap **Trust This Computer**; Settings > Privacy & Security > **Developer Mode** ON |
| HTTPS decryption | `.\mobsanity.ps1 setup-cert --platform android` then finish the install on the phone | Set the Wi-Fi proxy, open **http://mitm.it** in Safari, install profile, enable full trust |
| App build | A debug/QA build whose `network_security_config` trusts user CAs (release builds usually don't) | A debug/QA build without certificate pinning (or pinning disabled for QA) |
| UI automation (optional) | `npm i -g appium && appium driver install uiautomator2`, then run `appium` | Needs an Appium server on a **Mac** with Xcode; point `automation.appium_url` at it |

Python 3.10+ is required. The first `mobsanity.ps1` run creates `.venv` and installs `requirements.txt`.

## 2. Create a project for an integration

```powershell
.\mobsanity.ps1 new payment-gateway `
    --android-package com.monocept.app --ios-bundle com.monocept.app `
    --hosts api.razorpay.com,lumberjack.razorpay.com `
    --must-hit "/v1/orders,/v1/payments" `
    -d "Razorpay checkout from the app"
```

Then edit `integrations/payment-gateway/integration.yaml` (hosts, sanity rules, optional Appium steps).

## 3. Run a quick sanity for one integration

```powershell
.\integrations\payment-gateway\run.ps1                    # auto-picks the single connected device
.\integrations\payment-gateway\run.ps1 --platform ios     # pick platform when both are plugged in
.\integrations\payment-gateway\run.ps1 --device R58M123   # pick a specific device
.\integrations\payment-gateway\run.ps1 --mode appium      # drive the UI with the steps in integration.yaml
.\integrations\payment-gateway\run.ps1 --install          # (re)install the apk/ipa from integration.yaml first
```

What happens:

1. Device is detected (adb for Android, pymobiledevice3 for iOS).
2. mitmproxy starts on `proxy.port` and records only `capture.hosts` (empty list = everything).
3. Android: proxy is set automatically over USB (`adb reverse`, no Wi-Fi needed).
   iOS: the tool prints the PC IP/port to enter in Settings > Wi-Fi > Configure Proxy (manual, Apple limitation).
4. The app is launched. In **manual** mode you tap through the flow and press Enter; in **appium** mode the YAML steps run.
5. Proxy settings are cleared, the session folder is written, sanity rules are evaluated, exit code 0 = PASS, 1 = FAIL.

Other commands:

```powershell
.\mobsanity.ps1 devices                 # what is connected
.\mobsanity.ps1 list                    # all integrations + last result
.\mobsanity.ps1 run-all --platform android
.\mobsanity.ps1 sessions payment-gateway
```

## 4. integration.yaml reference

```yaml
app:
  android: { package: com.x.app, activity: .MainActivity, apk: ./build/app-debug.apk }
  ios:     { bundle_id: com.x.app, ipa: ./build/app.ipa }
capture:
  hosts: [api.vendor.com, "re:.*\\.vendor\\.(com|in)$"]   # substring or re:<regex>; [] = all traffic
  include_body: true
  max_body_bytes: 262144
  mask_headers: [authorization, cookie, set-cookie, x-api-key]
proxy:
  port: 8080
  android_mode: usb              # usb (adb reverse) | wifi (phone -> PC LAN IP)
automation:
  mode: manual                   # manual | appium
  timeout_seconds: 180
  appium_url: http://127.0.0.1:4723
  auto_start_appium: true        # starts `appium` if port 4723 is closed
  vars: { amount: "100" }        # ${vars.amount}; secrets via ${env.NAME}
  steps:                         # default flow
    - wait: 3
    - tap:      { text: "Pay now" }
    - type:     { id: "com.x.app:id/amount", text: "${vars.amount}" }
    - wait_for: { text: "Payment successful", timeout: 60 }
    - screenshot: "done"
  flows:                         # named flows:  run.ps1 --flow checkout
    checkout: [ ... ]
    refund: flows/refund.yaml    # or a separate YAML file with a `steps:` list
sanity:
  must_hit:
    - { method: POST, path: "/v1/orders", status: 2xx }
    - { host: api.vendor.com, path: "^/v1/payments/", status: [200, 201] }
  max_failures: 0                # 4xx/5xx/connection errors allowed
  ignore_failures: ["/analytics"]
  max_latency_ms: 8000
  min_requests: 1
```

## 5. Appium flows (UI automation)

```powershell
appium driver install uiautomator2                 # once (Android). The server itself is auto-started.
.\mobsanity.ps1 inspect payment-gateway --watch    # shows id / accessibility_id / text of everything on screen
.\integrations\payment-gateway\run.ps1 --flow smoke
.\integrations\payment-gateway\run.ps1 --flow checkout
```

Step actions (one per line, locators: `accessibility_id`, `id`, `xpath`, `text`, `class_name`, `predicate`,
`class_chain`, `uiautomator`; add `timeout:` seconds to any locator step):

| Action | Example | Notes |
|---|---|---|
| `wait` | `- wait: 3` | seconds |
| `tap` / `tap_if_present` | `- tap: { text: "Pay now" }` | `tap_if_present` never fails (permission pop-ups) |
| `long_press` | `- long_press: { id: "...", ms: 1200 }` | |
| `tap_xy` | `- tap_xy: { x: 0.5, y: 0.9 }` | fractions of screen, or pixels |
| `type` / `clear` | `- type: { id: "...", text: "${vars.amount}" }` | `clear: false` to append |
| `wait_for` / `wait_for_gone` | `- wait_for: { text: "Success", timeout: 60 }` | |
| `assert_visible` / `assert_text` | `- assert_text: { id: "...", contains: "SUCCESS" }` | or `equals:` |
| `scroll` / `scroll_to` / `swipe` | `- scroll_to: { text: "Net banking", max_swipes: 6 }` | |
| `context` | `- context: webview` / `native` | vendor checkout pages in a WebView (needs `setWebContentsDebuggingEnabled(true)` in the QA build) |
| `back` / `press_key` / `hide_keyboard` | `- press_key: enter` | Android keys: enter, back, home, tab, del, search |
| `screenshot` / `log` | `- screenshot: "after-pay"` | saved to `sessions/.../screenshots/` |
| `activate_app` / `terminate_app` | `- activate_app: com.phonepe.app` | switch to a UPI app and back |

On a failed step the tool saves a screenshot and the page source (`stepN-failed-source.xml`) in the session folder,
records the failure in `summary.md`, and the sanity result becomes FAIL.

## 6. Troubleshooting

- **0 requests captured** - the phone is not using the proxy. Android: check `adb reverse --list`; iOS: Wi-Fi proxy not set or PC firewall blocks the port.
- **`TLS handshake FAILED` in `recorder.log`** - the mitmproxy CA is not trusted by the phone/app, or the app pins certificates. Use a QA build that trusts user CAs.
- **iOS "usbmuxd is not running"** - install iTunes / Apple Devices app on Windows.
- **iOS launch fails on iOS 17+** - the tool uses a userspace tunnel (no admin). Alternatively run `python -m pymobiledevice3 remote tunneld` as admin and set `MOBSANITY_IOS_TUNNEL=tunneld`.
- **Appium on iOS from Windows** - not possible; XCUITest needs macOS. Use manual mode from Windows, or point `appium_url` at a Mac.
