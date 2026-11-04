"""Load and validate integrations/<name>/integration.yaml."""
from dataclasses import dataclass, field
from pathlib import Path
import yaml

from .util import INTEGRATIONS_DIR

DEFAULTS = {
    "capture": {
        "hosts": [],
        "include_body": True,
        "max_body_bytes": 262144,
        "mask_headers": ["authorization", "cookie", "set-cookie", "x-api-key"],
    },
    "proxy": {"port": 8080, "listen_host": "0.0.0.0", "android_mode": "usb"},
    "automation": {
        "mode": "manual",
        "appium_url": "http://127.0.0.1:4723",
        "timeout_seconds": 180,
        "steps": [],
    },
    "sanity": {"must_hit": [], "max_failures": 0, "max_latency_ms": None},
}


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


@dataclass
class Integration:
    name: str
    path: Path
    description: str
    app: dict
    capture: dict
    proxy: dict
    automation: dict
    sanity: dict
    raw: dict = field(repr=False, default_factory=dict)

    def android(self) -> dict:
        return self.app.get("android") or {}

    def ios(self) -> dict:
        return self.app.get("ios") or {}


def resolve_integration(name_or_path: str) -> Path:
    p = Path(name_or_path)
    if p.is_dir() and (p / "integration.yaml").exists():
        return p.resolve()
    if p.is_file() and p.name == "integration.yaml":
        return p.resolve().parent
    cand = INTEGRATIONS_DIR / name_or_path
    if (cand / "integration.yaml").exists():
        return cand.resolve()
    raise FileNotFoundError(
        f"No integration '{name_or_path}'. Expected {cand / 'integration.yaml'} "
        f"or a folder path containing integration.yaml.")


def load_integration(name_or_path: str) -> Integration:
    folder = resolve_integration(name_or_path)
    with open(folder / "integration.yaml", "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    merged = _merge(DEFAULTS, raw)
    merged["capture"]["mask_headers"] = [h.lower() for h in merged["capture"]["mask_headers"]]
    app = merged.get("app") or {}
    if not (app.get("android") or app.get("ios")):
        raise ValueError(f"{folder / 'integration.yaml'}: 'app.android' or 'app.ios' must be set.")
    return Integration(
        name=merged.get("name") or folder.name,
        path=folder,
        description=merged.get("description", ""),
        app=app,
        capture=merged["capture"],
        proxy=merged["proxy"],
        automation=merged["automation"],
        sanity=merged["sanity"],
        raw=raw,
    )


def list_integrations() -> list[Path]:
    if not INTEGRATIONS_DIR.exists():
        return []
    return sorted(p for p in INTEGRATIONS_DIR.iterdir()
                  if p.is_dir() and not p.name.startswith("_") and (p / "integration.yaml").exists())
