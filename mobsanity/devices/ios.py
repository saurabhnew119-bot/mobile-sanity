"""iOS physical device via pymobiledevice3 (works from Windows, macOS, Linux).

Requirements on the PC:
  - Windows: iTunes (or the Apple Devices app) installed, so the Apple Mobile Device Service / usbmuxd runs.
  - macOS: nothing extra. Linux: usbmuxd package.
Requirements on the phone:
  - Trust This Computer accepted
  - Settings > Privacy & Security > Developer Mode = ON (iOS 16+), reboot once
Launching apps on iOS 17+ goes through an in-process userspace tunnel (no admin needed).
Set MOBSANITY_IOS_TUNNEL=tunneld to use an already running `pymobiledevice3 remote tunneld` instead.
"""
import json
import os
import sys
from dataclasses import dataclass

from .base import Device
from ..util import run, info, warn, ok


def pmd3(*args, timeout=120):
    return run([sys.executable, "-m", "pymobiledevice3", "--no-color", *args], timeout=timeout)


def _usbmux_hint(stderr: str) -> str:
    if "usbmuxd" in stderr:
        if sys.platform == "win32":
            return ("usbmuxd is not running. Install iTunes (Microsoft Store or apple.com) or the "
                    "'Apple Devices' app so the Apple Mobile Device Service is available, then plug the iPhone in.")
        return "usbmuxd is not running (Linux: sudo apt install usbmuxd; macOS: it is built in)."
    return stderr.strip()[:300]


def list_ios_devices() -> list:
    r = pmd3("usbmux", "list", "--usb")
    if r.returncode != 0:
        if "No module named" in r.stderr:
            raise RuntimeError("pymobiledevice3 not installed (pip install pymobiledevice3)")
        raise RuntimeError(_usbmux_hint(r.stderr or r.stdout))
    try:
        items = json.loads(r.stdout or "[]")
    except json.JSONDecodeError:
        return []
    devices = []
    for it in items:
        devices.append(IOSDevice(
            udid=it.get("UniqueDeviceID") or it.get("Identifier", ""),
            name=it.get("DeviceName", "iPhone"),
            os_version=str(it.get("ProductVersion", "?")),
            platform="ios",
        ))
    return devices


@dataclass
class IOSDevice(Device):
    def _dev_args(self) -> list:
        """Device-selection args for 'developer ...' commands (iOS 17+ needs a tunnel)."""
        args = ["--udid", self.udid]
        try:
            major = int(str(self.os_version).split(".")[0])
        except ValueError:
            major = 17
        if major >= 17:
            if os.environ.get("MOBSANITY_IOS_TUNNEL", "userspace") == "tunneld":
                args = ["--tunnel", self.udid]
            else:
                args += ["--userspace"]
        return args

    def install(self, artifact: str) -> None:
        info(f"Installing {artifact} ...")
        r = pmd3("apps", "install", artifact, "--udid", self.udid, timeout=900)
        if r.returncode != 0:
            raise RuntimeError(f"IPA install failed: {(r.stderr or r.stdout)[-800:]}")
        ok("IPA installed")

    def is_installed(self, app_id: str) -> bool:
        r = pmd3("apps", "list", "--udid", self.udid)
        return app_id in r.stdout

    def launch(self, app: dict) -> None:
        bundle = app["bundle_id"]
        r = pmd3("developer", "dvt", "launch", bundle, *self._dev_args(), timeout=180)
        if r.returncode != 0:
            err = (r.stderr or r.stdout).strip()
            low = err.lower()
            hint = ""
            if "developerdiskimage" in low or "mount" in low or "ddi" in low:
                hint = ("\n  -> Developer disk image not mounted. Run:\n"
                        f"       python -m pymobiledevice3 mounter auto-mount --udid {self.udid}")
            elif "developer mode" in low or "developermode" in low:
                hint = "\n  -> Enable Settings > Privacy & Security > Developer Mode on the iPhone and reboot."
            elif "tunnel" in low or "rsd" in low:
                hint = ("\n  -> Tunnel problem. Either keep an ADMIN terminal running\n"
                        "       python -m pymobiledevice3 remote tunneld\n"
                        "     and set MOBSANITY_IOS_TUNNEL=tunneld, or retry (userspace tunnel can take ~10s).")
            elif "pair" in low or "trust" in low:
                hint = "\n  -> Unlock the iPhone and tap 'Trust This Computer'."
            raise RuntimeError(f"Could not launch {bundle}: {err[-600:]}{hint}")
        ok(f"Launched {bundle}")

    def stop(self, app: dict) -> None:
        r = pmd3("developer", "dvt", "proclist", *self._dev_args(), timeout=120)
        try:
            procs = json.loads(r.stdout or "[]")
        except json.JSONDecodeError:
            return
        for p in procs:
            if p.get("bundleIdentifier") == app["bundle_id"]:
                pmd3("developer", "dvt", "kill", str(p["pid"]), *self._dev_args(), timeout=60)

    def set_proxy(self, pc_ip: str, port: int, mode: str) -> str:
        # iOS has no public API to set a Wi-Fi proxy from the PC; it is a manual step.
        warn("iOS proxy must be set on the phone (one time per Wi-Fi network):")
        print(f"""
   iPhone: Settings > Wi-Fi > (i) next to your network > Configure Proxy > Manual
           Server: {pc_ip}     Port: {port}     Authentication: Off   -> Save
   The iPhone and this PC must be on the SAME Wi-Fi network (Windows Firewall must allow port {port}).
""")
        return f"Manual Wi-Fi proxy {pc_ip}:{port}"

    def clear_proxy(self, port: int) -> None:
        warn("Remember to switch the iPhone Wi-Fi proxy back to Off when you are done "
             "(Settings > Wi-Fi > (i) > Configure Proxy > Off).")

    def install_ca_cert(self, cert_path: str) -> str:
        return ("iOS: with the proxy active, open Safari on the iPhone and visit  http://mitm.it  > iOS > "
                "Get mitmproxy-ca-cert.pem. Then Settings > General > VPN & Device Management > install the "
                "profile, and Settings > General > About > Certificate Trust Settings > enable full trust for "
                "mitmproxy.")
