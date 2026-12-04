"""The dev kit's actions: device_status, build, install, launch, screenshot, logs,
ui_tree, tap, swipe, type_text, key, stop, uninstall.

Each action returns short text meant for a coding agent. The MCP server
(server.py) and the command line (cli.py) are thin wrappers around this class.

Safety: actions only touch the current project's own app. Taps and typing go to
that app only (or to a permission dialog it opened). There is no "run any adb
command" action.

Phones: the app covers Termux whenever it's in front. When "return to Termux" is on
(automatic on phones), each action brings the app to the front, does its work, and
then brings Termux back, so the person can follow the agent.
"""

from __future__ import annotations

import io
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import gradle, newproject, ui
from .adb import Adb, DeviceError
from .config import Config
from .project import AppInfo, ProjectError, app_info, check_apk_in_project, find_project, human_size, newest_apk
from .runner import Runner, run

LOG_LEVELS = ("V", "D", "I", "W", "E", "F")
MAX_LOG_LINE = 300
MAX_TYPE = 500
PHONE_MAX_DP = 600  # Android's own line between phones and tablets ("smallest width")

# Keys the agent may press (Android key codes). No power, volume or home buttons.
KEYS = {
    "BACK": 4, "ENTER": 66, "DEL": 67, "FORWARD_DEL": 112, "TAB": 61, "ESCAPE": 111, "SPACE": 62,
    "DPAD_UP": 19, "DPAD_DOWN": 20, "DPAD_LEFT": 21, "DPAD_RIGHT": 22, "DPAD_CENTER": 23,
    "MOVE_HOME": 122, "MOVE_END": 123, "PAGE_UP": 92, "PAGE_DOWN": 93, "SEARCH": 84, "MENU": 82,
}
KEY_ALIASES = {"BACKSPACE": "DEL", "DELETE": "FORWARD_DEL", "RETURN": "ENTER", "ESC": "ESCAPE",
               "UP": "DPAD_UP", "DOWN": "DPAD_DOWN", "LEFT": "DPAD_LEFT", "RIGHT": "DPAD_RIGHT"}

# Common `adb install` failures → what to do about them.
INSTALL_HINTS = {
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": "An app with the same package name but a different signature is "
    "installed. It has to be uninstalled first; ask the user before doing that (it deletes the app's data).",
    "INSTALL_FAILED_VERSION_DOWNGRADE": "The installed app has a higher versionCode. Raise versionCode in "
    "app/build.gradle.kts (or app/build.gradle), or ask the user to uninstall the old app.",
    "INSTALL_FAILED_OLDER_SDK": "The app's minSdk is higher than this device's Android version. Lower minSdk.",
    "INSTALL_FAILED_USER_RESTRICTED": "The device blocked installing over ADB. On Xiaomi/Redmi/POCO the user must "
    "turn on Developer options → 'Install via USB'.",
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": "The device is out of storage. Ask the user to free some space.",
    "INSTALL_PARSE_FAILED_NO_CERTIFICATES": "The APK isn't signed. Build a debug APK (assembleDebug).",
}


class DevKit:
    def __init__(self, config: Config | None = None, runner: Runner = run, cwd: Path | None = None):
        self.cfg = config or Config.load()
        self.run = runner
        self.adb = Adb(self.cfg, runner)
        self.cwd = cwd or Path.cwd()
        # One on-screen action at a time (the MCP server runs tools in threads).
        self._lock = threading.RLock()
        self._front: AppInfo | None = None  # set while inside in_app()

    # -- helpers -------------------------------------------------------------
    def log(self, action: str, result: str) -> None:
        """Record every action in devkit.log (first line of the result only)."""
        try:
            self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
            first = result.strip().splitlines()[0] if result.strip() else ""
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(self.cfg.state_dir / "devkit.log", "a") as f:
                f.write(f"{stamp} {action}: {first}\n")
        except OSError:
            pass

    # When each app was last launched (device clock) and its process id then, so `logs` can
    # show only what's new, even after Android closed the app in the background.
    # Kept in a file so it survives restarts of the MCP server and works from the CLI.
    def _launch_file(self, pkg: str) -> Path:
        return self.cfg.state_dir / f"last-launch-{pkg}"

    def _save_launch(self, pkg: str, epoch: str, pid: str = "") -> None:
        try:
            self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
            self._launch_file(pkg).write_text(f"{epoch}\n{pid}\n")
        except OSError:
            pass

    def _launch_record(self, pkg: str) -> tuple[str, str]:
        """(epoch, pid) of the last launch; '' for what isn't known."""
        try:
            values = self._launch_file(pkg).read_text().split() + ["", ""]
        except OSError:
            return "", ""
        epoch, pid = values[:2]
        return (epoch if epoch.isdigit() else ""), (pid if pid.isdigit() else "")

    def _launch_time(self, pkg: str) -> str:
        return self._launch_record(pkg)[0]

    # Coordinates are pixels in the last screenshot; this is that screenshot's scale.
    def _scale_file(self) -> Path:
        return self.cfg.state_dir / "screen-scale"

    def _save_scale(self, scale: float) -> None:
        try:
            self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
            self._scale_file().write_text(f"{scale:.6f}\n")
        except OSError:
            pass

    def _scale(self) -> float:
        try:
            value = float(self._scale_file().read_text())
            if 0 < value <= 1:
                return value
        except (OSError, ValueError):
            pass
        info = self.adb.screen_info()  # no screenshot yet: use the default screenshot size
        return min(1.0, self.cfg.screenshot_max / max(info[0], info[1])) if info else 1.0

    def _check_point(self, *values: float | None) -> None:
        if any(v is None for v in values):
            raise ValueError("Give all coordinates (pixels in the last screenshot).")
        info = self.adb.screen_info()
        limit = round(max(info[0], info[1]) * self._scale()) if info else 100_000
        if any(v < 0 or v > limit for v in values):  # type: ignore[operator]
            raise ValueError(f"Coordinates must be between 0 and {limit} (pixels in the last screenshot).")

    # -- phones: bring Termux back after each action ---------------------------
    def _screen(self) -> tuple[str, bool]:
        """(description of the screen, whether Termux should come back after actions)."""
        info = self.adb.screen_info()
        mode = self.cfg.return_to_termux
        if not info:
            return "unknown size", mode == "on"
        w, h, dpi = info
        dp = round(min(w, h) * 160 / dpi)
        kind = "phone" if dp < PHONE_MAX_DP else "tablet"
        back = mode == "on" or (mode == "auto" and kind == "phone")
        return f"{w}x{h} pixels, {dp} dp wide ({kind})", back

    def _back_to_terminal(self) -> bool:
        if not self._screen()[1]:
            return False
        self.adb.bring_to_front(self.cfg.terminal_activity, wait=False)
        return True

    def _component(self, info: AppInfo) -> str:
        component = f"{info.package}/{info.activity}" if info.activity else self.adb.launcher_activity(info.package)
        if not component:
            raise ProjectError(
                f"{info.package} has no launcher activity (an <activity> with the MAIN action and "
                "LAUNCHER category in AndroidManifest.xml)."
            )
        return component

    def _focus_app(self, project_dir: str | None, strict: bool) -> AppInfo:
        info = self.app(self.project(project_dir))
        self.adb.ensure_connected()
        pkg = info.package
        if not self.adb.pidof(pkg):
            raise ProjectError(f"{pkg} isn't running. Call `launch` first.")
        self.adb.bring_to_front(self._component(info))
        time.sleep(0.5 * self.cfg.pause)  # let the switch animation finish
        if strict:
            front = self.adb.resumed_packages()
            if front and not front & ({pkg} | ui.PERMISSION_PACKAGES):
                raise DeviceError(
                    f"Another app is in front of {pkg} ({', '.join(sorted(front))}), so droidforge won't "
                    "tap or type there. Call `launch` to restart your app, or ask the user to close "
                    "what's in front."
                )
        return info

    @contextmanager
    def in_app(self, project_dir: str | None = None, strict: bool = True) -> Iterator[AppInfo]:
        """Bring the project's (running) app to the front for some on-screen actions, and bring
        Termux back afterwards if that's on. Nested calls share one round trip.
        strict: refuse if another app stays in front."""
        with self._lock:
            if self._front is not None:
                yield self._front
                return
            try:
                self._front = self._focus_app(project_dir, strict)
                yield self._front
            finally:
                self._front = None
                self._back_to_terminal()

    def project(self, project_dir: str | None = None) -> Path:
        return find_project(Path(project_dir).expanduser() if project_dir else self.cwd)

    def app(self, project: Path) -> AppInfo:
        return app_info(project, self.run, self.cfg.aapt)

    # -- actions --------------------------------------------------------------
    def new_project(self, name: str, package: str | None = None, folder: str | None = None,
                    template: str | None = None) -> str:
        """Start a new app from one of droidforge's templates. Afterwards the other actions work on it."""
        created = newproject.create(self.cfg.templates_dir, name, self.cwd, self.run, package, folder, template)
        self.cwd = created.path
        return created.summary()

    def device_status(self) -> str:
        serial = self.adb.ensure_connected()
        r = self.adb.raw(
            "shell",
            "getprop ro.product.manufacturer; getprop ro.product.model; "
            "getprop ro.build.version.release; getprop ro.build.version.sdk",
        )
        lines = r.text.strip().splitlines() + [""] * 4
        maker, model, release, sdk = (s.strip() for s in lines[:4])
        screen, back = self._screen()
        setting = f"DROIDFORGE_RETURN_TO_TERMUX={self.cfg.return_to_termux}"
        after = ("Termux comes back to the front; the app stays open in Recents" if back
                 else "the app stays in front")
        return (
            f"Connected to {maker} {model} (Android {release}, API {sdk}) as {serial}.\n"
            f"Screen: {screen}.\n"
            f"After each action: {after} ({setting})."
        )

    def build(self, task: str = "assembleDebug", project_dir: str | None = None) -> str:
        project = self.project(project_dir)
        result = gradle.build(project, self.run, task, log_path=self.cfg.state_dir / "last-build.log")
        return result.summary(project)

    def install(self, apk_path: str | None = None, project_dir: str | None = None) -> str:
        project = self.project(project_dir)
        apk = check_apk_in_project(Path(apk_path), project) if apk_path else newest_apk(project)
        self.adb.ensure_connected()
        started = time.time()
        r = self.adb.raw("install", "-r", str(apk), timeout=300)
        text = r.alltext
        if r.ok and "Success" in text:
            info = self.app(project)
            return (
                f"Installed {info.package} from {apk.relative_to(project)} "
                f"({human_size(apk.stat().st_size)}) in {time.time() - started:.0f}s."
            )
        code = re.search(r"(INSTALL_[A-Z_]+)", text)
        msg = f"Install failed: {code.group(1) if code else text.strip()[-500:]}"
        if code and code.group(1) in INSTALL_HINTS:
            msg += "\n" + INSTALL_HINTS[code.group(1)]
        raise DeviceError(msg)

    def launch(self, restart: bool = True, project_dir: str | None = None) -> str:
        project = self.project(project_dir)
        info = self.app(project)
        self.adb.ensure_connected()
        pkg = info.package
        if not self.adb.is_installed(pkg):
            raise ProjectError(f"{pkg} isn't installed on the device. Call `install` first.")

        component = self._component(info)
        with self._lock:
            try:
                if restart:
                    self.adb.shell("am", "force-stop", pkg)
                epoch = self.adb.device_epoch()
                self._save_launch(pkg, epoch)
                # Launcher-style, so without restart an open app comes back as it was.
                out = self.adb.bring_to_front(component).alltext
                if "Error" in out or "Exception" in out:
                    raise ProjectError(f"Couldn't open {component}:\n{out[-800:]}")
                took = re.search(r"TotalTime:\s*(\d+)", out)
                msg = f"Opened {component}" + (f" in {took.group(1)} ms." if took else ".")

                time.sleep(2 * self.cfg.pause)  # give a crash on start-up a moment to happen
                pid = self.adb.pidof(pkg)
                if pid:
                    self._save_launch(pkg, epoch, pid)
            finally:
                back = self._back_to_terminal()
        if pid:
            msg += f" The app is running (pid {pid})."
            if back:
                msg += " Termux is in front again; the app stays open behind it (Recents)."
            return msg
        crash = self._crash_lines(pkg, limit=30)
        return (
            msg + "\nThe app is NOT running anymore; it probably crashed on start-up."
            + ("\n\nCrash log:\n" + "\n".join(crash) if crash else " Call `logs` for details.")
        )

    def screenshot(self, max_size: int | None = None, project_dir: str | None = None) -> tuple[str, bytes]:
        """Screenshot of the screen. If the project's app is running, it's brought to the front first."""
        self.adb.ensure_connected()
        if self._front is not None:  # already inside in_app()
            return self._capture(max_size)
        try:
            info: AppInfo | None = self.app(self.project(project_dir))
        except ProjectError:
            info = None  # not in a project: just the screen as it is
        if info is None or not self.adb.pidof(info.package):
            text, png = self._capture(max_size)
            return text + (" (Your app isn't running.)" if info else ""), png
        with self.in_app(project_dir, strict=False):
            return self._capture(max_size)

    def _capture(self, max_size: int | None) -> tuple[str, bytes]:
        r = self.adb.raw("exec-out", "screencap", "-p", timeout=30)
        png = r.out
        if not r.ok or not png.startswith(b"\x89PNG"):
            raise DeviceError(f"Taking a screenshot failed: {r.alltext[-300:] or 'no image returned'}")

        from PIL import Image  # imported here so the rest works without Pillow

        img = Image.open(io.BytesIO(png))
        width, height = img.size
        limit = max_size or self.cfg.screenshot_max
        scale = min(1.0, limit / max(width, height))
        if scale < 1.0:
            img = img.resize((round(width * scale), round(height * scale)), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.convert("RGB").save(out, format="PNG", optimize=True)

        self._save_scale(scale)
        text = f"Screenshot {img.width}x{img.height}"
        if scale < 1.0:
            text += f" (scaled down from {width}x{height})"
        text += ". `tap` and `swipe` take coordinates in this image"
        if img.convert("L").getextrema() == (0, 0):
            text += ". The image is completely black: the screen may be off or locked, or the app blocks screenshots"
        return text + ".", out.getvalue()

    def logs(
        self,
        lines: int = 150,
        level: str = "I",
        since_launch: bool = True,
        project_dir: str | None = None,
    ) -> str:
        level = level.upper()[:1]
        if level not in LOG_LEVELS:
            raise ValueError(f"level must be one of {', '.join(LOG_LEVELS)}")
        lines = max(10, min(lines, 1000))
        project = self.project(project_dir)
        pkg = self.app(project).package
        self.adb.ensure_connected()

        since, launch_pid = self._launch_record(pkg) if since_launch else ("", "")
        pid = self.adb.pidof(pkg)
        out: list[str] = []
        if pid:
            out.append(f"App {pkg}: running (pid {pid}).")
        elif launch_pid:
            # Android may have closed it in the background; its log is still there.
            out.append(f"App {pkg}: not running anymore. Showing the log of its process from the last launch.")
            pid = launch_pid
        else:
            out.append(f"App {pkg}: not running.")
        if since_launch and not since:
            out.append("(No launch recorded yet, so showing recent lines.)")

        crash = self._crash_lines(pkg, since=since, limit=60)
        if crash:
            out += ["", "--- Crashes ---", *crash]

        args = ["logcat", "-d", "-v", "brief"]
        if since:
            args += ["-t", f"{since}.000"]
        if pid:
            args += [f"--pid={pid}"]
        args.append(f"*:{level}")
        app_lines = self.adb.shell(*args, timeout=60).text.splitlines()
        if not pid:
            # Without a process we can't filter by pid; keep lines that mention the app.
            app_lines = [ln for ln in app_lines if pkg in ln or "AndroidRuntime" in ln]
        app_lines = [ln[:MAX_LOG_LINE] for ln in app_lines if ln.strip() and not ln.startswith("-----")]
        shown = app_lines[-lines:]
        title = f"--- App log, level {level} and above"
        title += f" (last {len(shown)} of {len(app_lines)} lines) ---" if len(app_lines) > len(shown) else " ---"
        out += ["", title, *(shown or ["(nothing)"])]
        return "\n".join(out)

    def ui_tree(self, project_dir: str | None = None) -> str:
        """The app's on-screen elements (buttons, text, fields) with their positions."""
        with self.in_app(project_dir, strict=False) as info:
            elements = ui.parse(self.adb.ui_dump())
        pkg = info.package
        mine = ui.visible_to_agent(elements, pkg)
        if not mine:
            others = sorted({e.package for e in elements if e.package})
            return (f"None of {pkg}'s elements are on screen (in front: {', '.join(others) or 'nothing readable'}). "
                    "Call `launch` to open your app.")
        lines = ui.describe(mine, self._scale())
        head = (f"{pkg} on screen, {len(lines)} elements. (x, y) is each element's center in "
                "screenshot pixels; `tap` takes the same numbers, or the element's text.")
        if len(mine) < len(elements):
            head += " Other apps' elements are hidden."
        return "\n".join([head, *lines])

    def _crashed(self, pkg: str) -> str:
        """After an input: a warning if the app died because of it."""
        if self.adb.pidof(pkg):
            return ""
        crash = self._crash_lines(pkg, since=self._launch_time(pkg), limit=30)
        return ("\nThe app is NOT running anymore; it probably crashed."
                + ("\n\nCrash log:\n" + "\n".join(crash) if crash else " Call `logs` for details."))

    def _find_one(self, query: str, pkg: str) -> ui.Element:
        elements = ui.visible_to_agent(ui.parse(self.adb.ui_dump()), pkg)
        matches = ui.find(elements, query)
        if not matches:
            raise ValueError(f'Nothing on screen matches "{query}". Call `ui_tree` to see what is there.')
        if len(matches) > 1:
            listed = ui.describe(matches[:10], self._scale())
            raise ValueError(f'{len(matches)} elements match "{query}":\n' + "\n".join(listed)
                             + "\nTap the one you mean by its (x, y).")
        return matches[0]

    def tap(self, x: float | None = None, y: float | None = None, text: str | None = None,
            project_dir: str | None = None) -> str:
        """Tap at (x, y) in screenshot pixels, or on the element whose text/description/id is `text`."""
        if not text and (x is None or y is None):
            raise ValueError("Give x and y (pixels in the last screenshot), or the text of what to tap.")
        with self.in_app(project_dir) as info:
            scale = self._scale()
            if text:
                element = self._find_one(text, info.package)
                sx, sy = element.center
                what = element.label() + " "
            else:
                self._check_point(x, y)
                sx, sy = ui.to_screen(x, scale), ui.to_screen(y, scale)  # type: ignore[arg-type]
                what = ""
            self.adb.shell("input", "tap", str(sx), str(sy))
            time.sleep(0.5 * self.cfg.pause)
            crashed = self._crashed(info.package)
        return f"Tapped {what}at ({ui.to_image(sx, scale)}, {ui.to_image(sy, scale)})." + crashed

    def swipe(self, x1: float | None = None, y1: float | None = None, x2: float | None = None,
              y2: float | None = None, direction: str | None = None, duration_ms: int = 300,
              project_dir: str | None = None) -> str:
        """Swipe between two points (screenshot pixels), or in a direction across the app."""
        duration = max(50, min(int(duration_ms), 5000))
        with self.in_app(project_dir) as info:
            scale = self._scale()
            if direction:
                d = direction.strip().lower()
                if d not in ("up", "down", "left", "right"):
                    raise ValueError("direction must be up, down, left or right.")
                bounds = ui.app_bounds(ui.parse(self.adb.ui_dump()), info.package)
                if not bounds:
                    raise DeviceError(f"Couldn't find {info.package} on screen. Call `launch` first.")
                left, top, right, bottom = bounds
                cx, cy = (left + right) / 2, (top + bottom) / 2
                dx, dy = (right - left) * 0.3, (bottom - top) * 0.3
                start, end = {
                    "up": ((cx, cy + dy), (cx, cy - dy)),
                    "down": ((cx, cy - dy), (cx, cy + dy)),
                    "left": ((cx + dx, cy), (cx - dx, cy)),
                    "right": ((cx - dx, cy), (cx + dx, cy)),
                }[d]
                points = [round(v) for v in (*start, *end)]
            else:
                if None in (x1, y1, x2, y2):
                    raise ValueError("Give x1, y1, x2 and y2 (pixels in the last screenshot), or a direction.")
                self._check_point(x1, y1, x2, y2)
                points = [ui.to_screen(v, scale) for v in (x1, y1, x2, y2)]  # type: ignore[arg-type]
            self.adb.shell("input", "swipe", *map(str, points), str(duration))
            time.sleep((duration / 1000 + 0.5) * self.cfg.pause)
            crashed = self._crashed(info.package)
        a, b, c, d2 = (ui.to_image(v, scale) for v in points)
        return f"Swiped from ({a}, {b}) to ({c}, {d2}) in {duration} ms." + crashed

    def type_text(self, text: str, project_dir: str | None = None) -> str:
        """Type into the focused text field (tap it first). New lines press Enter."""
        if not text:
            raise ValueError("Nothing to type.")
        if len(text) > MAX_TYPE:
            raise ValueError(f"At most {MAX_TYPE} characters at a time.")
        bad = sorted({c for c in text if c != "\n" and not 32 <= ord(c) < 127})
        if bad:
            raise ValueError(
                "type_text can only type plain ASCII letters, digits, spaces and symbols (an Android "
                f"limit), not {''.join(bad)!r}. Use an ASCII test value, or press keys with `key`."
            )
        with self.in_app(project_dir) as info:
            for i, line in enumerate(text.split("\n")):
                if i:
                    self.adb.shell("input", "keyevent", str(KEYS["ENTER"]))
                for chunk in input_text_chunks(line):
                    self.adb.shell("input", "text", chunk)
            time.sleep(0.5 * self.cfg.pause)
            crashed = self._crashed(info.package)
        return f"Typed {len(text)} characters into the focused field." + crashed

    def key(self, name: str, times: int = 1, project_dir: str | None = None) -> str:
        """Press a key: BACK, ENTER, DEL (backspace), TAB, arrows, ... (see KEYS)."""
        key = name.strip().upper().removeprefix("KEYCODE_")
        key = KEY_ALIASES.get(key, key)
        if key not in KEYS:
            raise ValueError(f"Unknown or not allowed key {name!r}. Allowed: {', '.join(KEYS)}.")
        times = max(1, min(int(times), 50))
        with self.in_app(project_dir) as info:
            self.adb.shell("input", "keyevent", *[str(KEYS[key])] * times)
            time.sleep(0.5 * self.cfg.pause)
            crashed = self._crashed(info.package)
        return f"Pressed {key}" + (f" {times} times." if times > 1 else ".") + crashed

    def stop(self, project_dir: str | None = None) -> str:
        pkg = self.app(self.project(project_dir)).package
        self.adb.ensure_connected()
        self.adb.shell("am", "force-stop", pkg)
        return f"Stopped {pkg}."

    def uninstall(self, project_dir: str | None = None) -> str:
        pkg = self.app(self.project(project_dir)).package
        if pkg == self.cfg.terminal_activity.split("/")[0]:
            raise ProjectError(f"Refusing to uninstall {pkg}: that's the terminal the agent runs in.")
        self.adb.ensure_connected()
        if not self.adb.is_installed(pkg):
            return f"{pkg} isn't installed."
        r = self.adb.raw("uninstall", pkg, timeout=120)
        if r.ok and "Success" in r.alltext:
            return f"Uninstalled {pkg}. Its data on the device was deleted."
        raise DeviceError(f"Uninstall failed: {r.alltext.strip()[-300:]}")

    def _crash_lines(self, pkg: str, since: str = "", limit: int = 60) -> list[str]:
        args = ["logcat", "-d", "-b", "crash", "-v", "brief"]
        if since:
            args += ["-t", f"{since}.000"]
        text = self.adb.shell(*args).text
        # Keep only crash reports that belong to our app.
        blocks: list[list[str]] = []
        for line in text.splitlines():
            if not line.strip() or line.startswith("-----"):
                continue
            if "FATAL EXCEPTION" in line or not blocks:
                blocks.append([])
            blocks[-1].append(line[:MAX_LOG_LINE])
        ours = [b for b in blocks if any(pkg in ln for ln in b)]
        return ours[-1][:limit] if ours else []


def input_text_chunks(line: str) -> list[str]:
    """Pieces for `adb shell input text`, which turns "%s" into a space (and older Android
    versions can't type a plain space). Spaces become "%s"; a real "%s" is typed in pieces.
    TODO(verify-on-device): "50% off" and "100%s" come out right."""
    chunks: list[str] = []
    for i, part in enumerate(line.split("%s")):
        if i:
            chunks += ["%", "s"]
        if part:
            chunks.append(part.replace(" ", "%s"))
    return chunks


def describe_error(e: Exception) -> str:
    if isinstance(e, (DeviceError, ProjectError, ValueError, ui.UiError)):
        return str(e)
    return f"{type(e).__name__}: {e}"
