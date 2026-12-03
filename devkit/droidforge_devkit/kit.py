"""The dev kit's actions: device_status, build, install, launch, screenshot, logs.

Each action returns short text meant for a coding agent. The MCP server
(server.py) and the command line (cli.py) are thin wrappers around this class.

Safety: actions only touch the current project's own app. There is no
"run any adb command" action.
"""

from __future__ import annotations

import io
import re
import time
from datetime import datetime
from pathlib import Path

from . import gradle
from .adb import Adb, DeviceError
from .config import Config
from .project import AppInfo, ProjectError, app_info, check_apk_in_project, find_project, newest_apk
from .runner import Runner, run

LOG_LEVELS = ("V", "D", "I", "W", "E", "F")
MAX_LOG_LINE = 300

# Common `adb install` failures → what to do about them.
INSTALL_HINTS = {
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": "An app with the same package name but a different signature is "
    "installed. It has to be uninstalled first; ask the user before doing that (it deletes the app's data).",
    "INSTALL_FAILED_VERSION_DOWNGRADE": "The installed app has a higher versionCode. Raise versionCode in "
    "app/build.gradle, or ask the user to uninstall the old app.",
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

    # When each app was last launched (device clock), so `logs` can show only what's new.
    # Kept in a file so it survives restarts of the MCP server and works from the CLI.
    def _launch_file(self, pkg: str) -> Path:
        return self.cfg.state_dir / f"last-launch-{pkg}"

    def _save_launch_time(self, pkg: str, epoch: str) -> None:
        try:
            self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
            self._launch_file(pkg).write_text(epoch + "\n")
        except OSError:
            pass

    def _launch_time(self, pkg: str) -> str:
        try:
            value = self._launch_file(pkg).read_text().strip()
        except OSError:
            return ""
        return value if value.isdigit() else ""

    def project(self, project_dir: str | None = None) -> Path:
        return find_project(Path(project_dir).expanduser() if project_dir else self.cwd)

    def app(self, project: Path) -> AppInfo:
        return app_info(project, self.run, self.cfg.aapt)

    # -- actions --------------------------------------------------------------
    def device_status(self) -> str:
        serial = self.adb.ensure_connected()
        r = self.adb.raw(
            "shell",
            "getprop ro.product.manufacturer; getprop ro.product.model; "
            "getprop ro.build.version.release; getprop ro.build.version.sdk; wm size",
        )
        lines = r.text.strip().splitlines() + [""] * 5
        maker, model, release, sdk = (s.strip() for s in lines[:4])
        size = next((ln.split(":", 1)[1].strip() for ln in lines if "size:" in ln), "unknown")
        return (
            f"Connected to {maker} {model} (Android {release}, API {sdk}) as {serial}.\n"
            f"Screen: {size} pixels."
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
                f"({apk.stat().st_size / 1_000_000:.1f} MB) in {time.time() - started:.0f}s."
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

        component = f"{pkg}/{info.activity}" if info.activity else self.adb.launcher_activity(pkg)
        if not component:
            raise ProjectError(
                f"{pkg} has no launcher activity (an <activity> with the MAIN action and LAUNCHER "
                "category in AndroidManifest.xml)."
            )
        if restart:
            self.adb.shell("am", "force-stop", pkg)
        self._save_launch_time(pkg, self.adb.device_epoch())

        r = self.adb.shell("am", "start", "-W", "-n", component, timeout=60)
        out = r.alltext
        if "Error" in out or "Exception" in out:
            raise ProjectError(f"Couldn't open {component}:\n{out[-800:]}")
        took = re.search(r"TotalTime:\s*(\d+)", out)
        msg = f"Opened {component}" + (f" in {took.group(1)} ms." if took else ".")

        time.sleep(2 * self.cfg.pause)  # give a crash on start-up a moment to happen
        pid = self.adb.pidof(pkg)
        if pid:
            return msg + f" The app is running (pid {pid})."
        crash = self._crash_lines(pkg, limit=30)
        return (
            msg + "\nThe app is NOT running anymore; it probably crashed on start-up."
            + ("\n\nCrash log:\n" + "\n".join(crash) if crash else " Call `logs` for details.")
        )

    def screenshot(self, max_size: int | None = None) -> tuple[str, bytes]:
        self.adb.ensure_connected()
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

        text = f"Screenshot {img.width}x{img.height}"
        if scale < 1.0:
            text += f" (scaled down from {width}x{height}; multiply by {1 / scale:.3f} for screen coordinates)"
        if img.convert("L").getextrema() == (0, 0):
            text += ". The image is completely black: the screen may be off or locked, or the app blocks screenshots."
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

        since = self._launch_time(pkg) if since_launch else ""
        pid = self.adb.pidof(pkg)
        out: list[str] = []
        out.append(f"App {pkg}: " + (f"running (pid {pid})." if pid else "not running."))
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


def describe_error(e: Exception) -> str:
    if isinstance(e, (DeviceError, ProjectError, ValueError)):
        return str(e)
    return f"{type(e).__name__}: {e}"
