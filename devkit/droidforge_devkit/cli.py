"""Command line for the dev kit.

  droidforge-devkit                 run the MCP server (this is what the agent starts)
  droidforge-devkit check           check that everything the dev kit needs works
  droidforge-devkit new NAME        start a new app (in a new folder named after it)
  droidforge-devkit status|build|install|launch|logs|screenshot|ui|tap|swipe|type|key|stop|uninstall
                                    the same actions as the MCP tools, for people and
                                    agents without MCP support

Coordinates (tap, swipe) are pixels in the last screenshot.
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
    n = sub.add_parser("new", help="start a new app from droidforge's template")
    n.add_argument("name", nargs="+", help="the app's name, e.g. tip-calculator or \"Tip Calculator\"")
    n.add_argument("--package", help="app id, e.g. com.yourname.tipcalculator (default: from the name)")
    n.add_argument("--folder", help="where to create it (default: a new folder named after the app)")
    kind = n.add_mutually_exclusive_group()
    kind.add_argument("--compose", dest="template", action="store_const", const="compose",
                      help="Kotlin + Jetpack Compose (the default)")
    kind.add_argument("--java", dest="template", action="store_const", const="java",
                      help="Java with classic XML layouts instead of Compose")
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
    sub.add_parser("ui", help="list the app's on-screen elements")
    t = sub.add_parser("tap", help="tap X Y, or tap --text TEXT")
    t.add_argument("xy", nargs="*", type=float, metavar="X Y")
    t.add_argument("--text")
    sw = sub.add_parser("swipe", help="swipe up|down|left|right, or swipe X1 Y1 X2 Y2")
    sw.add_argument("where", nargs="+")
    sw.add_argument("--duration", type=int, default=300, help="milliseconds")
    ty = sub.add_parser("type", help="type text into the focused field")
    ty.add_argument("text")
    k = sub.add_parser("key", help="press a key (BACK, ENTER, DEL, ...)")
    k.add_argument("name")
    k.add_argument("times", nargs="?", type=int, default=1)
    sub.add_parser("stop", help="force-stop the app")
    u = sub.add_parser("uninstall", help="uninstall the app (deletes its data)")
    u.add_argument("--yes", action="store_true", help="don't ask")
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
        if args.command == "new":
            print(kit.new_project(" ".join(args.name), args.package, args.folder, args.template))
            print(f"\nNext:\n  cd {kit.cwd} && claude\nThen describe the app you want.")
            return 0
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
        elif args.command == "ui":
            print(kit.ui_tree(pd))
        elif args.command == "tap":
            if args.text:
                print(kit.tap(text=args.text, project_dir=pd))
            elif len(args.xy) == 2:
                print(kit.tap(args.xy[0], args.xy[1], project_dir=pd))
            else:
                parser.error("tap needs X Y, or --text TEXT")
        elif args.command == "swipe":
            if len(args.where) == 1:
                print(kit.swipe(direction=args.where[0], duration_ms=args.duration, project_dir=pd))
            elif len(args.where) == 4:
                try:
                    x1, y1, x2, y2 = (float(v) for v in args.where)
                except ValueError:
                    parser.error("swipe needs a direction, or four numbers")
                print(kit.swipe(x1, y1, x2, y2, duration_ms=args.duration, project_dir=pd))
            else:
                parser.error("swipe needs a direction (up, down, left, right), or X1 Y1 X2 Y2")
        elif args.command == "type":
            print(kit.type_text(args.text, pd))
        elif args.command == "key":
            print(kit.key(args.name, args.times, pd))
        elif args.command == "stop":
            print(kit.stop(pd))
        elif args.command == "uninstall":
            if not args.yes:
                answer = input("This deletes the app and its data from the device. Type yes to go on: ")
                if answer.strip().lower() != "yes":
                    print("Not uninstalled.")
                    return 1
            print(kit.uninstall(pd))
    except Exception as e:
        print(f"Error: {describe_error(e)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
