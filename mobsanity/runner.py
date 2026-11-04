"""Orchestrates one recording session for one integration on one physical device."""
import threading
import time
from pathlib import Path

from .config import Integration
from .devices import pick_device
from .proxy.proxy_server import ProxyServer
from .sanity import load_flows, evaluate
from .report import write_report
from .util import SESSIONS_DIR, lan_ip, timestamp, slug, info, warn, ok, error, mitm_ca_cert


def _wait_manual(proxy: ProxyServer, timeout: int):
    """Let the tester use the app by hand. Stops on Enter or after timeout seconds."""
    stop = threading.Event()

    def reader():
        try:
            input()
        except EOFError:
            return
        stop.set()

    threading.Thread(target=reader, daemon=True).start()
    print()
    print("  >>> Use the app on the phone now. Press ENTER here when the flow is complete.")
    print(f"  >>> Recording auto-stops after {timeout}s.")
    print()
    start = time.time()
    last = -1
    while not stop.is_set() and time.time() - start < timeout:
        n = proxy.flow_count()
        if n != last:
            info(f"captured {n} request(s) ...")
            last = n
        stop.wait(2)
    if not stop.is_set():
        warn("Timeout reached, stopping recording.")


def run_session(integ: Integration, platform: str | None, udid: str | None, install: bool,
                mode: str | None, duration: int | None, keep_app: bool, flow_name: str | None = None) -> int:
    device = pick_device(platform, udid)
    platform = device.platform
    app = integ.android() if platform == "android" else integ.ios()
    if not app:
        raise RuntimeError(f"integration.yaml has no app.{platform} section, but a {platform} device was picked.")

    mode = mode or integ.automation.get("mode", "manual")
    if flow_name and mode != "appium":
        mode = "appium"  # asking for a flow implies automation
    steps = None
    if mode == "appium":
        from .automation.appium_flow import resolve_steps
        flow_name, steps = resolve_steps(integ.automation, flow_name, integ.path)
        if not steps:
            raise RuntimeError("automation.steps is empty - add steps to integration.yaml or use --mode manual")

    tag = f"{timestamp()}_{platform}_{slug(device.udid, 24)}" + (f"_{slug(flow_name)}" if flow_name and flow_name != "default" else "")
    session_dir = SESSIONS_DIR / integ.path.name / tag
    session_dir.mkdir(parents=True, exist_ok=False)
    duration = duration or int(integ.automation.get("timeout_seconds", 180))
    port = int(integ.proxy.get("port", 8080))
    android_mode = integ.proxy.get("android_mode", "usb")
    pc_ip = lan_ip()
    notes = []

    print()
    info(f"Integration : {integ.name}  ({integ.path})")
    info(f"Device      : {platform} {device.name} OS {device.os_version} [{device.udid}]")
    info(f"Session dir : {session_dir}")
    info(f"Mode        : {mode}" + (f" flow={flow_name} ({len(steps)} steps)" if steps else "")
         + f"  | capture hosts: {integ.capture.get('hosts') or 'ALL'}")
    print()

    proxy = ProxyServer(session_dir, port, integ.proxy.get("listen_host", "0.0.0.0"), integ.capture)
    flow = None
    step_results = None
    exit_code = 1
    try:
        proxy.start()
        if not mitm_ca_cert():
            warn("mitmproxy CA cert not found yet - HTTPS bodies cannot be decrypted until the phone trusts it. "
                 "Run:  mobsanity setup-cert --platform " + platform)
        notes.append(device.set_proxy(pc_ip, port, android_mode))

        # Install if requested
        artifact = app.get("apk") if platform == "android" else app.get("ipa")
        app_id = app.get("package") if platform == "android" else app.get("bundle_id")
        if artifact:
            artifact_path = (integ.path / artifact).resolve() if not Path(artifact).is_absolute() else Path(artifact)
            if install or not device.is_installed(app_id):
                if not artifact_path.exists():
                    raise RuntimeError(f"App artifact not found: {artifact_path}")
                device.install(str(artifact_path))
        elif not device.is_installed(app_id):
            raise RuntimeError(f"{app_id} is not installed on the device and no apk/ipa is configured.")

        if mode == "appium":
            from .automation.appium_flow import AppiumFlow
            flow = AppiumFlow(device, app, integ.automation, session_dir, steps)
            flow.start()  # Appium launches the app
            step_results = flow.run_steps()
            settle = int(integ.automation.get("settle_seconds", 3))
            info(f"Steps done, waiting {settle}s for trailing requests ...")
            time.sleep(settle)
            notes.append(f"Appium flow '{flow_name}': {sum(1 for s in step_results if s['status'] == 'ok')}"
                         f"/{len(steps)} steps ok")
        else:
            device.launch(app)
            if platform == "ios":
                info("Waiting for the first proxied request from the iPhone (checks the Wi-Fi proxy is set) ...")
            _wait_manual(proxy, duration)
        exit_code = 0
    except KeyboardInterrupt:
        warn("Interrupted by user - finishing up the session.")
    except Exception as e:
        error(str(e))
        notes.append(f"Run error: {e}")
    finally:
        if flow:
            flow.stop()
        if not keep_app:
            try:
                device.stop(app)
            except Exception:
                pass
        try:
            device.clear_proxy(port)
        except Exception as e:
            warn(f"Could not clear device proxy: {e}")
        proxy.stop()

    flows = load_flows(session_dir)
    sanity = evaluate(flows, integ.sanity, step_results)
    summary = write_report(session_dir, integ, device.meta(), flows, sanity, step_results, notes)

    print()
    print("=" * 72)
    print(f"  {integ.name}  ->  {sanity['result']}   ({len(flows)} requests captured)")
    print("=" * 72)
    for c in sanity["checks"]:
        mark = "PASS" if c["passed"] else "FAIL"
        print(f"  [{mark}] {c['check']}: {c['detail'][:110]}")
    print()
    print(f"  Report : {summary}")
    print(f"  HAR    : {session_dir / 'session.har'}")
    print()
    if sanity["result"] != "PASS":
        exit_code = 1
    return exit_code


def inspect_screen(integ: Integration, platform: str | None, udid: str | None, watch: bool) -> int:
    """Open an Appium session on the app and print the elements on screen (for writing locators)."""
    from .automation.appium_flow import AppiumFlow
    device = pick_device(platform, udid)
    app = integ.android() if device.platform == "android" else integ.ios()
    out_dir = SESSIONS_DIR / integ.path.name / "_inspect"
    out_dir.mkdir(parents=True, exist_ok=True)
    flow = AppiumFlow(device, app, integ.automation, out_dir, steps=[])
    flow.start()
    try:
        n = 0
        while True:
            n += 1
            xml = out_dir / f"screen{n:02d}.xml"
            rows = flow.dump_elements(xml)
            flow._screenshot(f"screen{n:02d}")
            print()
            print(f"{'CLASS':<16} {'id':<42} {'accessibility_id':<28} {'text':<28} bounds")
            for r in rows:
                print(f"{r['class'][:16]:<16} {r['id'][-42:]:<42} {r['accessibility_id'][:28]:<28} "
                      f"{r['text'][:28]:<28} {r['bounds']}")
            print(f"\n{len(rows)} element(s). Page source: {xml}   screenshot: {out_dir / 'screenshots'}")
            print("Use in steps as:  - tap: { id: \"<id>\" }  |  { accessibility_id: \"...\" }  |  { text: \"...\" }")
            if not watch:
                return 0
            ans = input("\nNavigate on the phone, then press ENTER to dump again (q + ENTER to quit): ").strip().lower()
            if ans == "q":
                return 0
    finally:
        flow.stop()
