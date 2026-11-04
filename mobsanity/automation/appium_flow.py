"""Drive the app through a list of YAML steps using Appium.

Where steps live (integration.yaml):
  automation:
    steps: [...]                       # default flow
    flows:                             # optional named flows, run with:  run <name> --flow checkout
      checkout: [...]
      refund:   flows/refund.yaml      # a flow may also point at a YAML file holding the step list
    vars: { amount: "100", otp: "123456" }     # use as ${vars.amount}; env vars as ${env.TEST_OTP}

Step actions (one key per step; locators: accessibility_id | id | xpath | text | class_name |
predicate | class_chain | uiautomator; add timeout: <sec> to any locator step):
  - wait: 3
  - tap:            { text: "Pay Now" }
  - tap_if_present: { text: "Allow", timeout: 3 }        # does not fail when missing
  - long_press:     { id: "com.app:id/card", ms: 1200 }
  - tap_xy:         { x: 0.5, y: 0.9 }                   # fractions of the screen, or pixels when > 1
  - type:           { id: "com.app:id/amount", text: "${vars.amount}", clear: true }
  - clear:          { id: "com.app:id/amount" }
  - wait_for:       { text: "Payment successful", timeout: 60 }
  - wait_for_gone:  { text: "Loading", timeout: 30 }
  - assert_visible: { accessibility_id: "Order ID" }
  - assert_text:    { id: "com.app:id/status", contains: "SUCCESS" }   # or equals:
  - scroll:         { direction: down, times: 1 }        # down | up
  - scroll_to:      { text: "Net banking", max_swipes: 6 }
  - swipe:          { from: [0.9, 0.5], to: [0.1, 0.5], ms: 400 }
  - back: true
  - press_key:      enter                                # Android: enter | back | home | tab | <keycode int>
  - hide_keyboard: true
  - context:        webview                              # webview | native | exact context name (payment pages)
  - screenshot:     "after-payment"
  - activate_app:   com.google.android.apps.nbu.paisa.user
  - terminate_app:  com.google.android.apps.nbu.paisa.user
  - log:            "reached checkout"

Android runs through the local Appium server (uiautomator2 driver); it is auto-started if not running.
iOS (XCUITest) needs an Appium server on a Mac with Xcode - point automation.appium_url at it.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from ..util import info, ok, warn, port_open, wait_for_port

LOCATORS = {
    "accessibility_id": "ACCESSIBILITY_ID",
    "id": "ID",
    "xpath": "XPATH",
    "class_name": "CLASS_NAME",
    "predicate": "IOS_PREDICATE",
    "class_chain": "IOS_CLASS_CHAIN",
    "uiautomator": "ANDROID_UIAUTOMATOR",
}
ANDROID_KEYS = {"enter": 66, "back": 4, "home": 3, "tab": 61, "del": 67, "search": 84, "space": 62}
_VAR = re.compile(r"\$\{(vars|env)\.([A-Za-z0-9_]+)\}")


def substitute(value, variables: dict):
    """Replace ${vars.x} / ${env.X} inside strings, recursively through dicts/lists."""
    if isinstance(value, str):
        def repl(m):
            src, key = m.group(1), m.group(2)
            if src == "env":
                v = os.environ.get(key)
            else:
                v = variables.get(key)
            if v is None:
                raise KeyError(f"Undefined {src}.{key} used in step '{value}'")
            return str(v)
        return _VAR.sub(repl, value)
    if isinstance(value, dict):
        return {k: substitute(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, variables) for v in value]
    return value


def resolve_steps(automation: dict, flow_name: str | None, base_dir: Path) -> tuple[str, list]:
    """Pick the step list: --flow <name> from automation.flows, else automation.steps."""
    import yaml
    flows = automation.get("flows") or {}
    if flow_name:
        if flow_name not in flows:
            raise ValueError(f"Flow '{flow_name}' not defined. Available: {', '.join(flows) or '(none)'}")
        steps = flows[flow_name]
    else:
        steps = automation.get("steps") or []
        flow_name = "default"
    if isinstance(steps, str):  # path to a yaml file with the step list
        p = (base_dir / steps) if not Path(steps).is_absolute() else Path(steps)
        if not p.exists():
            raise FileNotFoundError(f"Flow file not found: {p}")
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or []
        steps = data.get("steps", data) if isinstance(data, dict) else data
    if not isinstance(steps, list):
        raise ValueError(f"Flow '{flow_name}' must be a list of steps")
    return flow_name, steps


def _locator(spec: dict):
    from appium.webdriver.common.appiumby import AppiumBy
    for key, by_name in LOCATORS.items():
        if key in spec:
            return getattr(AppiumBy, by_name), str(spec[key])
    if "text" in spec:
        t = str(spec["text"]).replace('"', '\\"')
        return AppiumBy.XPATH, (f'//*[@text="{t}" or @label="{t}" or @name="{t}" or @content-desc="{t}" '
                                f'or @value="{t}"]')
    raise ValueError(f"Step has no locator (accessibility_id/id/xpath/text/...): {spec}")


# ---------------------------------------------------------------------------
# Appium server auto-start
# ---------------------------------------------------------------------------
class AppiumServer:
    def __init__(self, url: str, session_dir: Path):
        self.url = url
        self.session_dir = session_dir
        self.proc = None
        self.log = None

    def ensure(self):
        u = urlparse(self.url)
        host, port = u.hostname or "127.0.0.1", u.port or 4723
        if host not in ("127.0.0.1", "localhost"):
            return  # remote server (e.g. a Mac) - nothing to start
        if port_open(host, port):
            info(f"Appium server already running on {host}:{port}")
            return
        exe = shutil.which("appium") or shutil.which("appium.cmd")
        if not exe:
            raise RuntimeError("Appium server not running and 'appium' not found on PATH. "
                               "Install: npm i -g appium && appium driver install uiautomator2")
        self.log = open(self.session_dir / "appium.log", "w", encoding="utf-8")
        info(f"Starting Appium server on port {port} ...")
        cmd = [exe, "--address", host, "--port", str(port), "--relaxed-security", "--log-timestamp"]
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT,
                                     shell=(sys.platform == "win32" and exe.lower().endswith(".cmd")))
        if not wait_for_port(host, port, timeout=40):
            self.stop()
            raise RuntimeError(f"Appium did not start on {host}:{port}. See {self.session_dir / 'appium.log'}")
        ok("Appium server up")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    self.proc.terminate()
                self.proc.wait(timeout=10)
            except Exception:
                self.proc.kill()
        if self.log:
            self.log.close()
        self.proc = None


# ---------------------------------------------------------------------------
# Flow runner
# ---------------------------------------------------------------------------
class AppiumFlow:
    def __init__(self, device, app: dict, automation: dict, session_dir: Path, steps: list | None = None):
        self.device = device
        self.app = app
        self.automation = automation
        self.session_dir = session_dir
        self.steps = steps if steps is not None else (automation.get("steps") or [])
        self.vars = dict(automation.get("vars") or {})
        self.driver = None
        self.server = None
        self.shots = 0
        self.native_context = "NATIVE_APP"

    # ---- session ---------------------------------------------------------
    def start(self):
        from appium import webdriver
        url = self.automation.get("appium_url", "http://127.0.0.1:4723")
        if self.automation.get("auto_start_appium", True):
            self.server = AppiumServer(url, self.session_dir)
            self.server.ensure()
        if self.device.platform == "android":
            from appium.options.android import UiAutomator2Options
            opts = UiAutomator2Options()
            opts.udid = self.device.udid
            opts.app_package = self.app["package"]
            if self.app.get("activity"):
                opts.app_activity = self.app["activity"]
            opts.no_reset = True
            opts.set_capability("appium:autoGrantPermissions", True)
            opts.set_capability("appium:newCommandTimeout", 300)
            opts.set_capability("appium:chromedriverAutodownload", True)  # for `context: webview`
            opts.set_capability("appium:ensureWebviewsHavePages", True)
        else:
            from appium.options.ios import XCUITestOptions
            opts = XCUITestOptions()
            opts.udid = self.device.udid
            opts.bundle_id = self.app["bundle_id"]
            opts.no_reset = True
            opts.set_capability("appium:newCommandTimeout", 300)
            if url.startswith("http://127.0.0.1") or url.startswith("http://localhost"):
                warn("iOS automation through a local Appium server only works on macOS with Xcode. "
                     "Set automation.appium_url to your Mac's Appium server if this fails.")
        for k, v in (self.automation.get("capabilities") or {}).items():
            opts.set_capability(k if ":" in k else f"appium:{k}", v)
        info(f"Connecting to Appium at {url} ...")
        self.driver = webdriver.Remote(url, options=opts)
        self.driver.implicitly_wait(int(self.automation.get("implicit_wait", 10)))
        ok("Appium session started; app launched")

    def stop(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
        if self.server:
            self.server.stop()

    # ---- steps -------------------------------------------------------------
    def run_steps(self) -> list:
        results = []
        total = len(self.steps)
        for i, step in enumerate(self.steps, 1):
            if not isinstance(step, dict) or len(step) != 1:
                raise ValueError(f"Step {i} must be a single-key mapping like '- tap: {{text: Pay}}', got: {step}")
            (action, raw_arg), = step.items()
            t0 = time.time()
            status, detail = "ok", ""
            try:
                arg = substitute(raw_arg, self.vars)
                self.do(action, arg)
                info(f"step {i}/{total} {action} ok")
            except Exception as e:
                status, detail = "failed", f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"
                warn(f"step {i}/{total} {action} FAILED: {detail[:300]}")
                self._screenshot(f"step{i}-failed")
                try:
                    (self.session_dir / f"step{i}-failed-source.xml").write_text(
                        self.driver.page_source, encoding="utf-8")
                except Exception:
                    pass
            results.append({"step": i, "action": action, "arg": raw_arg, "status": status,
                            "detail": detail, "ms": int((time.time() - t0) * 1000)})
            if status != "ok" and self.automation.get("stop_on_failure", True):
                break
        return results

    def do(self, action: str, arg):
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.common.exceptions import NoSuchElementException, TimeoutException
        d = self.driver

        def find(spec, timeout=None):
            by, val = _locator(spec)
            t = float(spec.get("timeout", timeout or self.automation.get("implicit_wait", 10)))
            return WebDriverWait(d, t).until(EC.presence_of_element_located((by, val)))

        if action == "wait":
            time.sleep(float(arg))
        elif action == "log":
            info(f"  {arg}")
        elif action == "tap":
            find(arg).click()
        elif action == "tap_if_present":
            try:
                find(arg, timeout=arg.get("timeout", 3)).click()
            except (NoSuchElementException, TimeoutException):
                info("  (not present, skipped)")
        elif action == "long_press":
            el = find(arg)
            self._long_press(el, int(arg.get("ms", 1000)))
        elif action == "tap_xy":
            x, y = self._xy(arg["x"], arg["y"])
            d.tap([(x, y)], int(arg.get("ms", 100)))
        elif action == "type":
            el = find(arg)
            if arg.get("clear", True):
                el.clear()
            el.send_keys(str(arg["text"]))
        elif action == "clear":
            find(arg).clear()
        elif action == "wait_for":
            find(arg, timeout=arg.get("timeout", 30))
        elif action == "wait_for_gone":
            by, val = _locator(arg)
            WebDriverWait(d, float(arg.get("timeout", 30))).until_not(
                EC.presence_of_element_located((by, val)))
        elif action == "assert_visible":
            if not find(arg).is_displayed():
                raise AssertionError(f"Element not visible: {arg}")
        elif action == "assert_text":
            el = find(arg)
            actual = (el.text or el.get_attribute("value") or el.get_attribute("label") or "")
            if "equals" in arg and actual.strip() != str(arg["equals"]).strip():
                raise AssertionError(f"Text '{actual}' != '{arg['equals']}'")
            if "contains" in arg and str(arg["contains"]) not in actual:
                raise AssertionError(f"Text '{actual}' does not contain '{arg['contains']}'")
        elif action == "back":
            d.back()
        elif action == "press_key":
            if self.device.platform != "android":
                raise ValueError("press_key is Android only")
            code = ANDROID_KEYS.get(str(arg).lower()) if not str(arg).isdigit() else int(arg)
            if code is None:
                raise ValueError(f"Unknown key '{arg}'. Use {list(ANDROID_KEYS)} or a keycode number")
            d.press_keycode(code)
        elif action == "hide_keyboard":
            try:
                d.hide_keyboard()
            except Exception:
                pass
        elif action == "scroll":
            self._scroll(arg.get("direction", "down"), int(arg.get("times", 1)))
        elif action == "scroll_to":
            self._scroll_to(arg, int(arg.get("max_swipes", 6)))
        elif action == "swipe":
            x1, y1 = self._xy(*arg["from"])
            x2, y2 = self._xy(*arg["to"])
            d.swipe(x1, y1, x2, y2, int(arg.get("ms", 400)))
        elif action == "context":
            self._switch_context(str(arg))
        elif action == "screenshot":
            self._screenshot(str(arg))
        elif action == "activate_app":
            d.activate_app(str(arg))
        elif action == "terminate_app":
            d.terminate_app(str(arg))
        else:
            raise ValueError(f"Unknown step action '{action}'")

    # ---- helpers -------------------------------------------------------------
    def _xy(self, x, y):
        size = self.driver.get_window_size()
        fx = float(x)
        fy = float(y)
        px = int(fx * size["width"]) if fx <= 1 else int(fx)
        py = int(fy * size["height"]) if fy <= 1 else int(fy)
        return px, py

    def _long_press(self, el, ms: int):
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.actions import interaction
        from selenium.webdriver.common.actions.action_builder import ActionBuilder
        from selenium.webdriver.common.actions.pointer_input import PointerInput
        actions = ActionChains(self.driver)
        actions.w3c_actions = ActionBuilder(self.driver, mouse=PointerInput(interaction.POINTER_TOUCH, "touch"))
        actions.w3c_actions.pointer_action.move_to(el).pointer_down().pause(ms / 1000.0).release()
        actions.perform()

    def _scroll(self, direction: str, times: int):
        size = self.driver.get_window_size()
        w, h = size["width"], size["height"]
        x = w // 2
        y1, y2 = (int(h * 0.75), int(h * 0.25)) if direction == "down" else (int(h * 0.25), int(h * 0.75))
        for _ in range(times):
            self.driver.swipe(x, y1, x, y2, 600)
            time.sleep(0.5)

    def _scroll_to(self, spec: dict, max_swipes: int):
        from selenium.common.exceptions import NoSuchElementException
        by, val = _locator(spec)
        self.driver.implicitly_wait(1)
        try:
            for _ in range(max_swipes + 1):
                try:
                    el = self.driver.find_element(by, val)
                    if el.is_displayed():
                        return el
                except NoSuchElementException:
                    pass
                self._scroll(spec.get("direction", "down"), 1)
            raise NoSuchElementException(f"Not found after {max_swipes} swipes: {spec}")
        finally:
            self.driver.implicitly_wait(int(self.automation.get("implicit_wait", 10)))

    def _switch_context(self, target: str):
        d = self.driver
        deadline = time.time() + 20
        while True:
            contexts = list(d.contexts)
            if target.lower() == "native":
                d.switch_to.context(self.native_context)
                return
            if target.lower() == "webview":
                web = [c for c in contexts if "WEBVIEW" in c.upper() or c.upper().startswith("CHROMIUM")]
                if web:
                    d.switch_to.context(web[-1])
                    info(f"  switched to {web[-1]} (available: {contexts})")
                    return
            elif target in contexts:
                d.switch_to.context(target)
                return
            if time.time() > deadline:
                raise RuntimeError(f"Context '{target}' not available. Contexts: {contexts}. "
                                   f"Android webviews need setWebContentsDebuggingEnabled(true) in the app build.")
            time.sleep(1)

    def _screenshot(self, label: str):
        if not self.driver:
            return
        self.shots += 1
        d = self.session_dir / "screenshots"
        d.mkdir(exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", label)[:50]
        try:
            self.driver.save_screenshot(str(d / f"{self.shots:02d}_{safe}.png"))
        except Exception:
            pass

    # ---- inspector -----------------------------------------------------------
    def dump_elements(self, out_file: Path | None = None) -> list:
        """List the interactable elements on the current screen (to write locators)."""
        import xml.etree.ElementTree as ET
        src = self.driver.page_source
        if out_file:
            out_file.write_text(src, encoding="utf-8")
        rows = []
        for el in ET.fromstring(src).iter():
            a = el.attrib
            text = a.get("text") or a.get("label") or a.get("value") or ""
            desc = a.get("content-desc") or a.get("name") or ""
            rid = a.get("resource-id") or ""
            if not (text or desc or rid):
                continue
            rows.append({
                "class": (a.get("class") or el.tag).split(".")[-1],
                "id": rid, "accessibility_id": desc, "text": text,
                "clickable": a.get("clickable", a.get("enabled", "")),
                "bounds": a.get("bounds", ""),
            })
        return rows
