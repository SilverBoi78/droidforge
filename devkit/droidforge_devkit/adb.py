"""Talking to the device through adb.

The device is the one we run on, reached over Wireless debugging at
localhost:<port>. The port changes after a reboot, so before each action we
make sure we're connected, trying in order:
  1. a device that is already connected
  2. the last port that worked (Termux's `termux-setup.sh adb` also writes it here)
  3. ports advertised over mDNS
"""

from __future__ import annotations

import re
import shlex
import time

from .config import Config
from .runner import Result, Runner, run

PORT_FILE = "adb_connect_port"


class DeviceError(Exception):
    """A problem the agent can't fix by changing code; the message says what to do."""


def parse_devices(text: str) -> dict[str, str]:
    """`adb devices` output → {serial: state}."""
    devices: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and not line.startswith("List of devices"):
            devices[parts[0]] = parts[1]
    return devices


def parse_mdns_ports(text: str, service: str) -> list[str]:
    """Ports for `service` in `adb mdns services` output, in order, without duplicates."""
    ports: list[str] = []
    for line in text.splitlines():
        if service not in line:
            continue
        m = re.search(r":(\d+)\s*$", line)
        if m and m.group(1) not in ports:
            ports.append(m.group(1))
    return ports


class Adb:
    def __init__(self, config: Config, runner: Runner = run):
        self.cfg = config
        self._run = runner
        self.serial: str | None = None

    # -- low level -----------------------------------------------------------
    def raw(self, *args: str, timeout: float = 30, with_serial: bool = True) -> Result:
        cmd = [self.cfg.adb]
        if with_serial and self.serial:
            cmd += ["-s", self.serial]
        cmd += list(args)
        return self._run(cmd, timeout=timeout, env=self.cfg.adb_env())

    def shell(self, *args: str, timeout: float = 30) -> Result:
        """Run a command on the device. Arguments are quoted for the device's shell."""
        return self.raw("shell", " ".join(shlex.quote(a) for a in args), timeout=timeout)

    def devices(self) -> dict[str, str]:
        r = self.raw("devices", timeout=20, with_serial=False)
        if r.code == 127:
            raise DeviceError(
                f"The adb program ({self.cfg.adb}) wasn't found inside Debian. "
                "Ask the user to run `bash setup.sh` again in Termux."
            )
        return parse_devices(r.text)

    # -- connecting ------------------------------------------------------------
    def _port_file(self):
        return self.cfg.state_dir / PORT_FILE

    def _saved_port(self) -> str | None:
        try:
            port = self._port_file().read_text().strip()
        except OSError:
            return None
        return port if port.isdigit() else None

    def _save_port(self, port: str) -> None:
        try:
            self.cfg.state_dir.mkdir(parents=True, exist_ok=True)
            self._port_file().write_text(port + "\n")
        except OSError:
            pass

    def _try_port(self, port: str) -> bool:
        serial = f"localhost:{port}"
        self.raw("connect", serial, timeout=15, with_serial=False)
        for _ in range(3):
            if self.devices().get(serial) == "device":
                self.serial = serial
                self._save_port(port)
                return True
            time.sleep(self.cfg.pause)
        return False

    def ensure_connected(self) -> str:
        """Return the serial of a connected device, connecting if needed."""
        devices = self.devices()
        if self.serial and devices.get(self.serial) == "device":
            return self.serial

        ready = [s for s, state in devices.items() if state == "device"]
        if ready:
            local = [s for s in ready if s.startswith(("localhost:", "127.0.0.1:"))]
            self.serial = (local or ready)[0]
            return self.serial

        if any(state == "unauthorized" for state in devices.values()):
            raise DeviceError(
                "The device hasn't allowed this ADB connection yet. Ask the user to look for an "
                "'Allow debugging?' prompt on the screen and tap Allow."
            )
        for serial, state in devices.items():
            if state == "offline":
                self.raw("disconnect", serial, timeout=10, with_serial=False)

        candidates: list[str] = []
        saved = self._saved_port()
        if saved:
            candidates.append(saved)
        mdns = self.raw("mdns", "services", timeout=15, with_serial=False)
        for port in parse_mdns_ports(mdns.text, "_adb-tls-connect._tcp"):
            if port not in candidates:
                candidates.append(port)
        for port in candidates:
            if self._try_port(port):
                return self.serial  # type: ignore[return-value]

        raise DeviceError("The device isn't connected over ADB. " + self.cfg.reconnect_hint())

    # -- helpers used by the tools ---------------------------------------------
    def device_epoch(self) -> str:
        """The device clock as seconds since 1970 (for `logcat -t`)."""
        r = self.shell("date", "+%s")
        value = r.text.strip()
        return value if value.isdigit() else ""

    def pidof(self, package: str) -> str:
        r = self.shell("pidof", package)
        pid = r.text.strip().split()
        return pid[0] if pid and pid[0].isdigit() else ""

    def is_installed(self, package: str) -> bool:
        return "package:" in self.shell("pm", "path", package).text

    def launcher_activity(self, package: str) -> str:
        """The component (pkg/activity) that the launcher would open, or ''."""
        r = self.shell(
            "cmd", "package", "resolve-activity", "--brief",
            "-c", "android.intent.category.LAUNCHER", package,
        )
        lines = [ln.strip() for ln in r.text.splitlines() if "/" in ln]
        return lines[-1] if lines else ""

    def bring_to_front(self, component: str, wait: bool = True) -> Result:
        """Open `component` the way the launcher does. If the app is already running, this
        brings its task to the front as it was (same screen, same state); it doesn't restart it.
        Works for the app on the Tab S9 (Android 17).
        TODO(verify-on-device): the same for Termux (com.termux/.app.TermuxActivity), phone mode."""
        args = ["am", "start"] + (["-W"] if wait else []) + [
            "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", "-n", component,
        ]
        return self.shell(*args, timeout=60)

    def resumed_packages(self) -> set[str]:
        """Packages of the activities on screen right now (two in split screen).
        Empty if Android's output couldn't be read.
        TODO(verify-on-device): the line format on Android 11–17 (see RESUMED_RE). If it doesn't
        match, this is empty and the "another app in front" check is skipped without a word."""
        r = self.raw("shell", "dumpsys activity activities | grep ResumedActivity", timeout=30)
        return set(RESUMED_RE.findall(r.text))

    def screen_info(self) -> tuple[int, int, int] | None:
        """(width, height, dpi) of the screen as apps see it, or None.
        Uses the "Override" values when the user changed display size/zoom."""
        text = self.raw("shell", "wm size; wm density", timeout=20).text
        size = re.findall(r"(Physical|Override) size:\s*(\d+)x(\d+)", text)
        dpi = re.findall(r"(Physical|Override) density:\s*(\d+)", text)
        if not size or not dpi:
            return None
        _, w, h = size[-1]
        return int(w), int(h), int(dpi[-1][1])

    def ui_dump(self) -> str:
        """The XML of what's on screen (`uiautomator dump`).
        TODO(verify-on-device): `--compressed` and the dump's speed on the Tab S9."""
        r = self.raw("shell", UI_DUMP_SCRIPT, timeout=60)
        before, _, xml = r.text.partition(UI_DUMP_MARK)
        xml = xml.strip()
        if "<hierarchy" in xml:
            return xml
        detail = before.strip()[-300:] or r.errtext.strip()[-300:] or "no output"
        msg = f"Couldn't read the screen's elements: {detail}"
        if "idle" in detail:
            msg += ("\nThe screen never stops moving (an animation?), so Android can't read it. "
                    "Use `screenshot` instead.")
        raise DeviceError(msg)


RESUMED_RE = re.compile(r"ResumedActivity[:=]\s*ActivityRecord\{\S+ \S+ ([\w.]+)/")
UI_DUMP_PATH = "/data/local/tmp/droidforge-ui.xml"
UI_DUMP_MARK = "===droidforge-ui==="
UI_DUMP_SCRIPT = (
    f"rm -f {UI_DUMP_PATH}; uiautomator dump --compressed {UI_DUMP_PATH} 2>&1; "
    f"echo {UI_DUMP_MARK}; cat {UI_DUMP_PATH} 2>/dev/null; rm -f {UI_DUMP_PATH}"
)
