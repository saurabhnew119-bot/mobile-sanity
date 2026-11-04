from .base import Device
from .android import AndroidDevice, list_android_devices
from .ios import IOSDevice, list_ios_devices


def list_all_devices(platform: str | None = None) -> list[Device]:
    devices: list[Device] = []
    if platform in (None, "android"):
        try:
            devices += list_android_devices()
        except Exception as e:  # adb missing etc.
            print(f"  (android) {e}")
    if platform in (None, "ios"):
        try:
            devices += list_ios_devices()
        except Exception as e:
            print(f"  (ios) {e}")
    return devices


def pick_device(platform: str | None, udid: str | None) -> Device:
    devices = list_all_devices(platform)
    if udid:
        devices = [d for d in devices if d.udid == udid]
    if not devices:
        raise RuntimeError(
            "No matching physical device connected. Check USB cable, USB debugging (Android) "
            "or Trust This Computer (iOS). Run: mobsanity devices")
    if len(devices) > 1:
        names = ", ".join(f"{d.platform}:{d.udid}" for d in devices)
        raise RuntimeError(f"Multiple devices found ({names}). Pick one with --device <udid>.")
    return devices[0]
