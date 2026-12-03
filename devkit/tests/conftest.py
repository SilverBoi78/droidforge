"""Test helpers: a fake device (adb), fake aapt and fake Gradle, so the dev kit can be
tested on any computer."""

from __future__ import annotations

import io
import shlex
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from PIL import Image

from droidforge_devkit.adb import UI_DUMP_MARK
from droidforge_devkit.config import Config
from droidforge_devkit.kit import DevKit
from droidforge_devkit.runner import Result

PKG = "com.example.hello"

CRASH_LOG = f"""\
--------- beginning of crash
E/AndroidRuntime( 1234): FATAL EXCEPTION: main
E/AndroidRuntime( 1234): Process: {PKG}, PID: 1234
E/AndroidRuntime( 1234): java.lang.NullPointerException: boom
E/AndroidRuntime( 1234): \tat {PKG}.MainActivity.onCreate(MainActivity.java:12)
E/AndroidRuntime( 4321): FATAL EXCEPTION: main
E/AndroidRuntime( 4321): Process: com.other.app, PID: 4321
E/AndroidRuntime( 4321): java.lang.IllegalStateException: not ours
"""


# What `uiautomator dump` returns: our app on a 1600x2560 portrait screen, plus one element of
# another app that must stay hidden from the agent.
def _node(cls, bounds, text="", rid="", pkg=PKG, **flags):
    attrs = {"clickable": "false", "enabled": "true", "checkable": "false", "checked": "false",
             "scrollable": "false", "focused": "false", **flags}
    extra = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    rid = f"{pkg}:id/{rid}" if rid else ""
    return (f'<node index="0" text="{text}" resource-id="{rid}" class="android.widget.{cls}" '
            f'package="{pkg}" content-desc="" {extra} bounds="{bounds}"')


UI_XML = (
    "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy rotation=\"0\">"
    + _node("FrameLayout", "[0,0][1600,2560]") + ">"
    + _node("LinearLayout", "[0,0][1600,2560]") + ">"
    + _node("TextView", "[400,1000][1200,1100]", "Hello, droidforge!", "greeting") + "/>"
    + _node("EditText", "[200,1200][1400,1350]", "", "amount", clickable="true", focused="true") + "/>"
    + _node("Button", "[600,1400][1000,1550]", "Calculate", "calc", clickable="true") + "/>"
    + _node("Button", "[600,1600][1000,1750]", "Clear", "clear", clickable="true") + "/>"
    + _node("CheckBox", "[600,1800][1000,1900]", "Round up", "round", clickable="true", checkable="true") + "/>"
    + "</node></node>"
    + _node("TextView", "[0,0][100,50]", "secret message", "msg", pkg="com.other.chat") + "/>"
    + "</hierarchy>"
)

TABLET = (1600, 2560, 340)  # Galaxy Tab S9: 753 dp wide
PHONE = (1080, 2400, 420)  # a typical phone: 411 dp wide
TERMUX = "com.termux"


def png(width: int, height: int, color=(200, 100, 50)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


@dataclass
class FakeDevice:
    devices: dict[str, str] = field(default_factory=dict)  # serial → state
    connectable: set[str] = field(default_factory=set)  # ports where connect works
    mdns: str = ""  # lines for `adb mdns services`
    installed: bool = False
    crashes_on_start: bool = False
    running: bool = False
    install_output: str = "Performing Streamed Install\nSuccess\n"
    screen: bytes = field(default_factory=lambda: png(2560, 1600))
    crash_log: str = ""
    app_log: str = f"I/MainActivity( 1234): hello from {PKG}\nW/System( 999): unrelated system line\n"
    calls: list[list[str]] = field(default_factory=list)
    screen_size: tuple[int, int, int] = TABLET
    front: set[str] = field(default_factory=lambda: {TERMUX})  # packages on screen
    stuck_front: set[str] | None = None  # something that stays in front of our app
    ui_xml: str = UI_XML
    crash_on_input: bool = False
    inputs: list[list[str]] = field(default_factory=list)  # `input ...` commands

    def started(self) -> list[str]:
        """Components passed to `am start`, in order."""
        out = []
        for c in self.calls:
            if c[0] == "shell" and c[1].startswith("am start"):
                argv = shlex.split(c[1])
                out.append(argv[argv.index("-n") + 1])
        return out

    def adb(self, args: list[str]) -> Result:
        if args[:1] == ["-s"]:
            args = args[2:]
        self.calls.append(args)
        cmd = args[0]
        if cmd == "devices":
            body = "".join(f"{s}\t{st}\n" for s, st in self.devices.items())
            return Result(0, f"List of devices attached\n{body}\n".encode())
        if cmd == "connect":
            port = args[1].rsplit(":", 1)[1]
            if port in self.connectable:
                self.devices[args[1]] = "device"
                return Result(0, f"connected to {args[1]}\n".encode())
            return Result(1, f"failed to connect to {args[1]}\n".encode())
        if cmd == "disconnect":
            self.devices.pop(args[1], None)
            return Result(0, b"disconnected\n")
        if cmd == "mdns":
            return Result(0, ("List of discovered mdns services\n" + self.mdns).encode())
        if cmd == "uninstall":
            self.installed = self.running = False
            return Result(0, b"Success\n")
        if cmd == "install":
            ok = "Success" in self.install_output
            self.installed = self.installed or ok
            return Result(0 if ok else 1, self.install_output.encode())
        if cmd == "exec-out":
            return Result(0, self.screen)
        if cmd == "shell":
            return self.shell(shlex.split(args[1]) if len(args) == 2 else args[1:], args[1])
        return Result(1, b"", f"fake adb: unknown {args}".encode())

    def shell(self, argv: list[str], raw: str) -> Result:
        if raw.startswith("getprop ro.product.manufacturer"):
            return Result(0, b"samsung\r\nSM-X710\r\n16\r\n36\r\n")
        if raw == "wm size; wm density":
            w, h, dpi = self.screen_size
            return Result(0, f"Physical size: {w}x{h}\r\nPhysical density: {dpi}\r\n".encode())
        if raw.startswith("dumpsys activity activities"):
            body = "".join(f"  ResumedActivity: ActivityRecord{{1a2b u0 {p}/.Main t7}}\n" for p in sorted(self.front))
            return Result(0, body.encode())
        if raw.startswith("rm -f /data/local/tmp/droidforge-ui.xml; uiautomator dump"):
            return Result(0, f"UI hierchary dumped to: /data/local/tmp/droidforge-ui.xml\n{UI_DUMP_MARK}\n{self.ui_xml}".encode())
        name = argv[0]
        if name == "input":
            self.inputs.append(argv[1:])
            if self.crash_on_input:
                self.running = False
                self.crash_log = CRASH_LOG
            return Result(0)
        if name == "date":
            return Result(0, b"1764700000\r\n")
        if name == "pm":
            return Result(0, f"package:/data/app/{PKG}/base.apk\n".encode() if self.installed else b"")
        if name == "am" and argv[1] == "force-stop":
            self.running = False
            return Result(0)
        if name == "am" and argv[1] == "start":
            component = argv[argv.index("-n") + 1]
            if component.startswith(TERMUX + "/"):
                self.front = {TERMUX}
                return Result(0, b"Starting: Intent { cmp=com.termux/.app.TermuxActivity }\n")
            if not self.running:
                self.running = not self.crashes_on_start
                if self.crashes_on_start:
                    self.crash_log = CRASH_LOG
            self.front = set(self.stuck_front) if self.stuck_front else {PKG}
            return Result(0, f"Starting: Intent {{ cmp={component} }}\nStatus: ok\nTotalTime: 412\n".encode())
        if name == "pidof":
            return Result(0, b"1234\n" if self.running else b"", b"")
        if name == "logcat" and "-b" in argv:
            return Result(0, self.crash_log.encode())
        if name == "logcat":
            return Result(0, ("--------- beginning of main\n" + self.app_log).encode())
        if name == "cmd":
            return Result(0, f"priority=0 preferredOrder=0\n{PKG}/.MainActivity\n".encode())
        return Result(1, b"", f"fake shell: unknown {argv}".encode())


@dataclass
class FakeRunner:
    device: FakeDevice
    gradle_output: str = "BUILD SUCCESSFUL in 20s\n"
    gradle_code: int = 0
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, cmd, *, timeout, cwd=None, env=None) -> Result:
        cmd = list(cmd)
        self.calls.append(cmd)
        if cmd[0] == "adb":
            return self.device.adb(cmd[1:])
        if cmd[0] == "aapt":
            return Result(
                0,
                f"package: name='{PKG}' versionCode='1' versionName='1.0'\n"
                f"launchable-activity: name='{PKG}.MainActivity'  label='Hello' icon=''\n".encode(),
            )
        if cmd[0].endswith("gradlew") or cmd[:1] == ["sh"]:
            if self.gradle_code == 0:
                apk = Path(cwd) / "app/build/outputs/apk/debug/app-debug.apk"
                apk.parent.mkdir(parents=True, exist_ok=True)
                apk.write_bytes(b"PK fake apk")
            return Result(self.gradle_code, self.gradle_output.encode())
        return Result(127, b"", b"command not found")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "my-app"
    (root / "app/src/main").mkdir(parents=True)
    (root / "gradlew").write_text("#!/bin/sh\n")
    (root / "gradlew").chmod(0o755)
    (root / "settings.gradle").write_text("include ':app'\n")
    (root / "app/build.gradle").write_text(f"android {{\n  namespace '{PKG}'\n}}\n")
    return root


@pytest.fixture
def device() -> FakeDevice:
    return FakeDevice(devices={"localhost:37865": "device"})


@pytest.fixture
def runner(device: FakeDevice) -> FakeRunner:
    return FakeRunner(device)


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(state_dir=tmp_path / "state", termux_repo="/data/data/com.termux/files/home/droidforge", pause=0)


@pytest.fixture
def kit(config: Config, runner: FakeRunner, project: Path) -> DevKit:
    return DevKit(config, runner, cwd=project / "app/src/main")
