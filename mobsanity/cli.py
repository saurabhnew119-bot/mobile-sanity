"""mobsanity command line.

  mobsanity devices                          list connected Android/iOS devices
  mobsanity new <name> [...]                 scaffold integrations/<name>/
  mobsanity list                             list integrations and their last result
  mobsanity run <name|folder> [...]          record + sanity-check one integration (--flow <name> for Appium flows)
  mobsanity inspect <name> [--watch]         list element ids/texts on screen to write Appium steps
  mobsanity run-all [--platform ...]         run every integration one after another
  mobsanity setup-cert --platform android    push/explain the mitmproxy CA cert for HTTPS decryption
  mobsanity sessions <name>                  list recorded sessions for an integration
"""
import argparse
import sys
from pathlib import Path

from . import __version__
from .config import load_integration, list_integrations
from .util import SESSIONS_DIR, INTEGRATIONS_DIR, mitm_ca_cert, venv_bin, info, warn, ok, error, run


def cmd_devices(args):
    from .devices import list_all_devices
    devices = list_all_devices()
    if not devices:
        print("No physical devices found.")
        print("  Android: enable USB debugging, plug in, accept the prompt.   check: adb devices")
        print("  iOS    : plug in, tap Trust This Computer.                  check: python -m pymobiledevice3 usbmux list")
        return 1
    print(f"{'PLATFORM':<9} {'NAME':<24} {'OS':<8} UDID")
    for d in devices:
        print(f"{d.platform:<9} {d.name:<24} {d.os_version:<8} {d.udid}")
    return 0


def cmd_new(args):
    from .scaffold import create_integration
    hosts = [h.strip() for h in (args.hosts or "").split(",") if h.strip()]
    must_hit = [p.strip() for p in (args.must_hit or "").split(",") if p.strip()]
    folder = create_integration(args.name, args.description or "", args.android_package,
                                args.ios_bundle, hosts, must_hit)
    print()
    print(f"Next: edit {folder / 'integration.yaml'} then run  {folder / 'run.ps1'}")
    return 0


def _latest(folder_name: str) -> str:
    f = SESSIONS_DIR / folder_name / "LATEST.txt"
    if not f.exists():
        return "never run"
    lines = f.read_text(encoding="utf-8").splitlines()
    return f"{lines[1] if len(lines) > 1 else '?'}  ({Path(lines[0]).name})"


def cmd_list(args):
    items = list_integrations()
    if not items:
        print(f"No integrations yet. Create one:  mobsanity new payment-gateway --android-package com.x.app --hosts api.vendor.com")
        return 0
    print(f"{'INTEGRATION':<28} {'ANDROID':<30} {'IOS':<30} LAST RESULT")
    for p in items:
        try:
            integ = load_integration(str(p))
            a = integ.android().get("package", "-")
            i = integ.ios().get("bundle_id", "-")
        except Exception as e:
            a, i = f"config error: {e}"[:30], ""
        print(f"{p.name:<28} {a:<30} {i:<30} {_latest(p.name)}")
    return 0


def cmd_run(args):
    from .runner import run_session
    integ = load_integration(args.integration)
    return run_session(integ, args.platform, args.device, args.install, args.mode, args.duration,
                       args.keep_app, args.flow)


def cmd_inspect(args):
    from .runner import inspect_screen
    integ = load_integration(args.integration)
    return inspect_screen(integ, args.platform, args.device, args.watch)


def cmd_run_all(args):
    from .runner import run_session
    results = []
    for p in list_integrations():
        integ = load_integration(str(p))
        print("\n" + "#" * 72 + f"\n#  {integ.name}\n" + "#" * 72)
        try:
            code = run_session(integ, args.platform, args.device, False, args.mode, args.duration, False, args.flow)
        except Exception as e:
            error(str(e))
            code = 1
        results.append((integ.name, "PASS" if code == 0 else "FAIL"))
    print("\nSUMMARY")
    for name, res in results:
        print(f"  {res}  {name}")
    return 0 if all(r == "PASS" for _, r in results) else 1


def cmd_setup_cert(args):
    cert = mitm_ca_cert()
    if not cert:
        info("Generating mitmproxy CA (first start) ...")
        import subprocess, time, signal
        p = subprocess.Popen([venv_bin("mitmdump"), "--listen-port", "18999"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(4)
        p.terminate()
        cert = mitm_ca_cert()
        if not cert:
            error("Could not generate the mitmproxy CA. Run 'mitmdump' once manually.")
            return 1
    ok(f"mitmproxy CA cert: {cert}")
    from .devices import pick_device
    try:
        device = pick_device(args.platform, args.device)
    except RuntimeError as e:
        warn(str(e))
        print(f"Copy {cert} to the phone manually and install it as a CA certificate.")
        return 1
    print()
    print(device.install_ca_cert(str(cert)))
    return 0


def cmd_sessions(args):
    integ = load_integration(args.integration)
    d = SESSIONS_DIR / integ.path.name
    if not d.exists():
        print("No sessions recorded yet.")
        return 0
    import json
    print(f"{'SESSION':<48} {'RESULT':<6} {'REQS':<5} SUMMARY")
    for s in sorted(p for p in d.iterdir() if p.is_dir()):
        res, n = "?", "?"
        sj = s / "sanity.json"
        if sj.exists():
            data = json.loads(sj.read_text(encoding="utf-8"))
            res, n = data.get("result", "?"), data.get("total_requests", "?")
        print(f"{s.name:<48} {res:<6} {n:<5} {s / 'summary.md'}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="mobsanity", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"mobsanity {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("devices", help="list connected devices").set_defaults(fn=cmd_devices)
    sub.add_parser("list", help="list integrations").set_defaults(fn=cmd_list)

    n = sub.add_parser("new", help="scaffold a new integration project")
    n.add_argument("name")
    n.add_argument("--description", "-d")
    n.add_argument("--android-package", help="e.g. com.monocept.app")
    n.add_argument("--ios-bundle", help="e.g. com.monocept.app")
    n.add_argument("--hosts", help="comma-separated hosts to capture, e.g. api.razorpay.com,lumberjack.razorpay.com")
    n.add_argument("--must-hit", help="comma-separated path regexes that must return 2xx")
    n.set_defaults(fn=cmd_new)

    def add_run_args(sp, with_integration=True):
        if with_integration:
            sp.add_argument("integration", help="integration name or folder path")
        sp.add_argument("--platform", choices=["android", "ios"])
        sp.add_argument("--device", help="udid / adb serial")
        sp.add_argument("--mode", choices=["manual", "appium"], help="override automation.mode")
        sp.add_argument("--duration", type=int, help="manual mode: seconds to record before auto-stop")
        sp.add_argument("--flow", help="named Appium flow from automation.flows (implies --mode appium)")

    r = sub.add_parser("run", help="record and sanity-check one integration")
    add_run_args(r)
    r.add_argument("--install", action="store_true", help="(re)install the apk/ipa from integration.yaml first")
    r.add_argument("--keep-app", action="store_true", help="leave the app running after the session")
    r.set_defaults(fn=cmd_run)

    ra = sub.add_parser("run-all", help="run every integration sequentially")
    add_run_args(ra, with_integration=False)
    ra.set_defaults(fn=cmd_run_all)

    c = sub.add_parser("setup-cert", help="install the mitmproxy CA on the device (needed for HTTPS)")
    c.add_argument("--platform", choices=["android", "ios"])
    c.add_argument("--device")
    c.set_defaults(fn=cmd_setup_cert)

    i = sub.add_parser("inspect", help="show element ids/texts on the phone screen to write Appium steps")
    i.add_argument("integration")
    i.add_argument("--platform", choices=["android", "ios"])
    i.add_argument("--device")
    i.add_argument("--watch", action="store_true", help="dump again each time you press Enter")
    i.set_defaults(fn=cmd_inspect)

    s = sub.add_parser("sessions", help="list recorded sessions for an integration")
    s.add_argument("integration")
    s.set_defaults(fn=cmd_sessions)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130
    except Exception as e:
        error(str(e))
        return 1
