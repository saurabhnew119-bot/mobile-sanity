"""Start/stop mitmdump with the recorder addon for one session."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from ..util import venv_bin, wait_for_port, port_open, info, ok, warn

ADDON = Path(__file__).resolve().parent / "recorder_addon.py"


class ProxyServer:
    def __init__(self, session_dir: Path, port: int, listen_host: str, capture: dict):
        self.session_dir = session_dir
        self.port = port
        self.listen_host = listen_host
        self.capture = capture
        self.proc = None
        self.log_file = None

    def start(self):
        if port_open("127.0.0.1", self.port):
            raise RuntimeError(f"Port {self.port} is already in use (another mitmdump/Charles/Fiddler?). "
                               f"Stop it or change proxy.port in integration.yaml.")
        cfg = dict(self.capture)
        cfg["session_dir"] = str(self.session_dir)
        cfg_path = self.session_dir / "capture.json"
        cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        stop_file = self.session_dir / "STOP"
        if stop_file.exists():
            stop_file.unlink()

        cmd = [
            venv_bin("mitmdump"),
            "--listen-host", self.listen_host,
            "--listen-port", str(self.port),
            "--set", "ssl_insecure=true",
            "--set", "flow_detail=0",
            "-s", str(ADDON),
        ]
        env = os.environ.copy()
        env["MOBSANITY_CAPTURE"] = str(cfg_path)
        env["PYTHONUNBUFFERED"] = "1"
        self.log_file = open(self.session_dir / "mitmdump.log", "w", encoding="utf-8")
        info(f"Starting proxy on {self.listen_host}:{self.port} ...")
        self.proc = subprocess.Popen(cmd, stdout=self.log_file, stderr=subprocess.STDOUT, env=env)
        if not wait_for_port("127.0.0.1", self.port, timeout=25):
            self.stop()
            log = (self.session_dir / "mitmdump.log").read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"mitmdump did not start on port {self.port}. Log:\n{log[-2000:]}")
        ok(f"Proxy listening on port {self.port} (log: {self.session_dir / 'mitmdump.log'})")

    def stop(self):
        if not self.proc:
            return
        if self.proc.poll() is None:
            # Ask the addon to shut mitmproxy down cleanly (cross-platform, no signals needed).
            (self.session_dir / "STOP").write_text("stop", encoding="utf-8")
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                warn("Proxy did not stop on request; terminating it.")
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
        if self.log_file:
            self.log_file.close()
        self.proc = None
        try:
            (self.session_dir / "STOP").unlink()
        except OSError:
            pass
        time.sleep(0.2)

    def flow_count(self) -> int:
        f = self.session_dir / "flows.jsonl"
        if not f.exists():
            return 0
        with open(f, "r", encoding="utf-8") as fh:
            return sum(1 for _ in fh)
