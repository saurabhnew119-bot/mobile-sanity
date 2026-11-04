"""Android physical device via adb."""
import re
from dataclasses import dataclass

from .base import Device
from ..util import run, info, warn, ok


def adb(*args, serial: str | None = None, timeout=120):
    cmd = ["adb"]
    if serial:
        cmd += ["-s", serial]
    cmd += list(args)
    return run(cmd, timeout=timeout)


def list_android_devices() -> list["AndroidDevice"]:
    out = adb("devices", "-l").stdout
    devices = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        if "unauthorized" in line:
            warn(f"Android device unauthorized - accept the USB debugging prompt on the phone: {line}")
            continue
        parts = line.split()
        if len(parts) < 2 or parts[1] != "device":
            continue
        serial = parts[0]
        model = next((p.split(":", 1)[1] for p in parts if p.startswith("model:")), "android")
        ver = adb("shell", "getprop", "ro.build.version.release", serial=serial).stdout.strip()
        devices.append(AndroidDevice(udid=serial, name=model, os_version=ver, platform="android"))
    return devices


@dataclass
class AndroidDevice(Device):
    def _sh(self, *args, timeout=120):
        return adb("shell", *args, serial=self.udid, timeout=timeout)

    def install(self, artifact: str) -> None:
        info(f"Installing {artifact} ...")
        r = adb("install", "-r", "-g", artifact, serial=self.udid, timeout=600)
        if r.returncode != 0 or "Success" not in (r.stdout + r.stderr):
            raise RuntimeError(f"adb install failed: {r.stdout}\n{r.stderr}")
        ok("APK installed")

    def is_installed(self, app_id: str) -> bool:
        r = self._sh("pm", "path", app_id)
        return "package:" in r.stdout

    def launch(self, app: dict) -> None:
        pkg = app["package"]
        activity = app.get("activity")
        if activity:
            comp = activity if "/" in activity else f"{pkg}/{activity}"
            r = self._sh("am", "start", "-W", "-n", comp)
        else:
            r = self._sh("monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1")
        if r.returncode != 0 or "Error" in r.stdout or "No activities found" in r.stdout:
            raise RuntimeError(f"Could not launch {pkg}: {r.stdout} {r.stderr}")
        ok(f"Launched {pkg}")

    def stop(self, app: dict) -> None:
        self._sh("am", "force-stop", app["package"])

    def set_proxy(self, pc_ip: str, port: int, mode: str) -> str:
        if mode == "usb":
            # Device-side 127.0.0.1:port is tunnelled over USB to the PC - no Wi-Fi needed.
            r = adb("reverse", f"tcp:{port}", f"tcp:{port}", serial=self.udid)
            if r.returncode != 0:
                raise RuntimeError(f"adb reverse failed: {r.stderr}")
            self._sh("settings", "put", "global", "http_proxy", f"127.0.0.1:{port}")
            return f"USB mode: device proxy 127.0.0.1:{port} -> adb reverse -> PC:{port}"
        self._sh("settings", "put", "global", "http_proxy", f"{pc_ip}:{port}")
        return f"Wi-Fi mode: device proxy {pc_ip}:{port} (phone and PC must be on the same network)"

    def clear_proxy(self, port: int) -> None:
        self._sh("settings", "put", "global", "http_proxy", ":0")
        adb("reverse", "--remove", f"tcp:{port}", serial=self.udid)

    def install_ca_cert(self, cert_path: str) -> str:
        dest = "/sdcard/Download/mitmproxy-ca-cert.cer"
        r = adb("push", cert_path, dest, serial=self.udid)
        if r.returncode != 0:
            raise RuntimeError(f"adb push failed: {r.stderr}")
        # Open security settings so the user can finish: Install a certificate > CA certificate.
        self._sh("am", "start", "-a", "android.settings.SECURITY_SETTINGS")
        return (f"Pushed CA cert to {dest}. On the phone: Settings > Security > Encryption & credentials > "
                f"Install a certificate > CA certificate > pick Download/mitmproxy-ca-cert.cer.\n"
                f"NOTE: Android 7+ apps only trust user CAs if the app's network_security_config allows it "
                f"(debug/QA builds normally do).")

    def current_focus(self) -> str:
        r = self._sh("dumpsys", "window")
        m = re.search(r"mCurrentFocus=.*?\s(\S+)/(\S+)\}", r.stdout)
        return f"{m.group(1)}/{m.group(2)}" if m else ""
