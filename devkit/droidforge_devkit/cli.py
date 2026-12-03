"""Command line for the dev kit.

  droidforge-devkit                 run the MCP server (this is what the agent starts)
  droidforge-devkit check           check that everything the dev kit needs works
  droidforge-devkit status|build|install|launch|logs|screenshot
                                    the same actions as the MCP tools, for people and
                                    agents without MCP support
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import Config
from .kit import DevKit, describe_error
from .runner import run


def _check(kit: DevKit) -> int:
    cfg = kit.cfg
    problems = 0

    def line(ok: bool | None, text: str) -> None:
        nonlocal problems
        mark = {True: "✓", False: "✗", None: "·"}[ok]
        problems += ok is False
        print(f"  {mark} {text}")

    print(f"droidforge dev kit {__version__}")
    line(None, f"adb: {cfg.adb}, adb server port {cfg.adb_server_port or 'default'}")
    r = run([cfg.adb, "version"], timeout=20, env=cfg.adb_env())
    line(r.ok, (r.text.splitlines() or ["adb didn't run: " + r.errtext.strip()])[0])
    try:
        line(True, kit.device_status().replace("\n", " "))
    except Exception as e:
        line(False, describe_error(e))
    r = run([cfg.aapt, "version"], timeout=20)
    line(r.ok, f"aapt: {(r.alltext.splitlines() or ['missing'])[0]}")
    sdk = Path.home() / "android-sdk"
    line(sdk.is_dir(), f"Android SDK: {sdk}")
    try:
        line(True, f"Project: {kit.project()}")
    except Exception:
        line(None, f"Project: none in {kit.cwd} (fine, if you're not in a project folder)")
    line(None, f"Logs: {cfg.state_dir}")
    print("All good." if not problems else f"{problems} problem(s) found.")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="droidforge-devkit", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-C", "--project-dir", help="project folder (default: current folder)")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="run the MCP server on stdin/stdout (default)")
    sub.add_parser("check", help="check adb, the device connection, aapt and the SDK")
    sub.add_parser("status", help="device status")
    b = sub.add_parser("build", help="build the app")
    b.add_argument("task", nargs="?", default="assembleDebug")
    i = sub.add_parser("install", help="install the newest APK")
    i.add_argument("apk", nargs="?")
    la = sub.add_parser("launch", help="open the app")
    la.add_argument("--no-restart", action="store_true")
    lo = sub.add_parser("logs", help="show the app's log")
    lo.add_argument("-n", "--lines", type=int, default=150)
    lo.add_argument("-l", "--level", default="I")
    lo.add_argument("--all", action="store_true", help="not only since the last launch")
    s = sub.add_parser("screenshot", help="save a screenshot")
    s.add_argument("output", nargs="?", default="screenshot.png")
    s.add_argument("--max-size", type=int)
    args = parser.parse_args(argv)

    if args.command in (None, "serve"):
        from .server import serve

        serve()
        return 0

    kit = DevKit(Config.load())
    pd = args.project_dir
    try:
        if args.command == "check":
            return _check(kit)
        if args.command == "status":
            print(kit.device_status())
        elif args.command == "build":
            text = kit.build(args.task, pd)
            print(text)
            return 0 if text.startswith("BUILD SUCCESSFUL") else 1
        elif args.command == "install":
            print(kit.install(args.apk, pd))
        elif args.command == "launch":
            print(kit.launch(not args.no_restart, pd))
        elif args.command == "logs":
            print(kit.logs(args.lines, args.level, not args.all, pd))
        elif args.command == "screenshot":
            text, png = kit.screenshot(args.max_size)
            Path(args.output).write_bytes(png)
            print(f"{text} Saved to {args.output}")
    except Exception as e:
        print(f"Error: {describe_error(e)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
