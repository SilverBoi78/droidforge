"""Settings for the dev kit.

Read from (later wins):
  1. built-in defaults
  2. ~/.config/droidforge/devkit.env  (KEY=VALUE lines; lets you switch the ADB
     setup on a device without touching the agent's MCP config)
  3. environment variables

Settings:
  DROIDFORGE_ADB               adb program to run (default: adb)
  DROIDFORGE_ADB_SERVER_PORT   port of the adb server the dev kit uses (default: 5038).
                               Termux's own adb server uses 5037. A separate port keeps two
                               adb versions from shutting down each other's server.
                               Set it to 5037 to share Termux's server instead.
  DROIDFORGE_AAPT              aapt program, for reading package names from APKs (default: aapt)
  DROIDFORGE_SCREENSHOT_MAX    longest side of screenshots in pixels (default: 1024)
  DROIDFORGE_STATE_DIR         where logs and the last ADB port are kept
                               (default: ~/.local/state/droidforge)
  DROIDFORGE_TERMUX_REPO       where droidforge is cloned in Termux, for help messages
  DROIDFORGE_RETURN_TO_TERMUX  auto, on or off (default: auto). When on, Termux is brought back
                               to the front after each action, so on a phone the person sees
                               the agent again; the app stays open in Recents. auto = on for
                               phones (screen narrower than 600 dp), off for tablets.
  DROIDFORGE_TERMINAL_ACTIVITY the app brought back when that is on
                               (default: com.termux/.app.TermuxActivity)
  DROIDFORGE_TEMPLATES         app templates for `new` (default: /opt/droidforge/templates,
                               copied there by setup.sh)
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# Written by setup.sh when it copies droidforge into Debian.
TERMUX_REPO_FILE = Path("/opt/droidforge/termux-repo-path")


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip("\"'")
    return values


@dataclass
class Config:
    adb: str = "adb"
    adb_server_port: str = "5038"
    aapt: str = "aapt"
    screenshot_max: int = 1024
    state_dir: Path = Path.home() / ".local/state/droidforge"
    termux_repo: str = ""
    return_to_termux: str = "auto"
    terminal_activity: str = "com.termux/.app.TermuxActivity"
    templates_dir: Path = Path("/opt/droidforge/templates")
    # Seconds to wait between ADB checks; tests set this to 0.
    pause: float = 1.0

    @classmethod
    def load(cls, environ: Mapping[str, str] | None = None) -> Config:
        environ = os.environ if environ is None else environ
        home = Path(environ.get("HOME") or Path.home())
        values = _read_env_file(home / ".config/droidforge/devkit.env")
        values.update({k: v for k, v in environ.items() if k.startswith("DROIDFORGE_")})

        state = values.get("DROIDFORGE_STATE_DIR") or str(
            Path(environ.get("XDG_STATE_HOME") or home / ".local/state") / "droidforge"
        )
        termux_repo = values.get("DROIDFORGE_TERMUX_REPO", "")
        if not termux_repo:
            try:
                termux_repo = TERMUX_REPO_FILE.read_text().strip()
            except OSError:
                pass
        try:
            shot = int(values.get("DROIDFORGE_SCREENSHOT_MAX", "1024"))
        except ValueError:
            shot = 1024
        mode = values.get("DROIDFORGE_RETURN_TO_TERMUX", "auto").lower()
        return cls(
            adb=values.get("DROIDFORGE_ADB", "adb"),
            adb_server_port=values.get("DROIDFORGE_ADB_SERVER_PORT", "5038"),
            aapt=values.get("DROIDFORGE_AAPT", "aapt"),
            screenshot_max=max(256, shot),
            state_dir=Path(state),
            termux_repo=termux_repo,
            return_to_termux=mode if mode in ("auto", "on", "off") else "auto",
            terminal_activity=values.get("DROIDFORGE_TERMINAL_ACTIVITY") or "com.termux/.app.TermuxActivity",
            templates_dir=Path(values.get("DROIDFORGE_TEMPLATES") or "/opt/droidforge/templates"),
        )

    def adb_env(self) -> dict[str, str]:
        env = dict(os.environ)
        if self.adb_server_port:
            env["ANDROID_ADB_SERVER_PORT"] = self.adb_server_port
        return env

    def reconnect_hint(self) -> str:
        """What the user has to do in Termux to (re)connect ADB."""
        if self.termux_repo:
            cmd = f"bash {self.termux_repo}/scripts/termux-setup.sh adb"
        else:
            cmd = "bash scripts/termux-setup.sh adb  (inside the droidforge folder)"
        return (
            "Ask the user to: (1) connect to Wi-Fi, (2) turn on Settings → Developer options → "
            f"Wireless debugging, (3) run this in Termux: {cmd}. Then try again."
        )
