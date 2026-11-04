import os
import re
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INTEGRATIONS_DIR = ROOT / "integrations"
SESSIONS_DIR = ROOT / "sessions"


def log(msg: str, level: str = "INFO") -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {level:<5} {msg}", flush=True)


def info(msg): log(msg, "INFO")
def warn(msg): log(msg, "WARN")
def error(msg): log(msg, "ERROR")
def ok(msg): log(msg, "OK")


def run(cmd, check=False, capture=True, timeout=120, env=None, cwd=None):
    """Run a command (list form), return CompletedProcess. Never raises unless check=True."""
    try:
        return subprocess.run(
            cmd, check=check, text=True, timeout=timeout, cwd=cwd,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
            env=env or os.environ.copy(),
        )
    except FileNotFoundError:
        raise RuntimeError(f"Command not found: {cmd[0]}. Is it installed and on PATH?")


def which(name: str) -> str | None:
    return shutil.which(name)


def venv_bin(name: str) -> str:
    """Locate an executable installed alongside the current Python (the venv Scripts/bin dir)."""
    d = Path(sys.executable).parent
    for cand in (d / name, d / f"{name}.exe"):
        if cand.exists():
            return str(cand)
    found = which(name)
    if found:
        return found
    raise RuntimeError(f"'{name}' not found next to {sys.executable} or on PATH. "
                       f"Run: pip install -r requirements.txt")


def lan_ip() -> str:
    """Best-effort LAN IP of this machine (what the phone must point its proxy at)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def port_open(host: str, port: int, timeout=0.5) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return s.connect_ex((host, port)) == 0


def wait_for_port(host: str, port: int, timeout=20) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if port_open(host, port):
            return True
        time.sleep(0.3)
    return False


def slug(text: str, maxlen=60) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")
    return text[:maxlen] or "x"


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def mitm_ca_cert() -> Path | None:
    """Path to mitmproxy's CA certificate (created on first mitmdump start)."""
    for p in (Path.home() / ".mitmproxy" / "mitmproxy-ca-cert.cer",
              Path.home() / ".mitmproxy" / "mitmproxy-ca-cert.pem"):
        if p.exists():
            return p
    return None
