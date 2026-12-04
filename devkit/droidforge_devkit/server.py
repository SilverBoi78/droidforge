"""The MCP server: exposes the dev kit's actions as tools for a coding agent."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__
from .kit import DevKit, describe_error

INSTRUCTIONS = """\
Tools for building and testing an Android app on the Android device you are running on
(there is no emulator: the device is the test device). They work on the Gradle project in
the current folder.

No project yet? `new_project` starts one from droidforge's templates (known to build here),
with its own app id: Kotlin with Jetpack Compose (the default), or Java with XML layouts
(template="java"). Read its AGENTS.md: it lists the limits of this on-device setup.

Loop: build → install → launch → screenshot and/or logs → fix the code → repeat.
- `build` returns only the errors (file:line), not the whole Gradle log.
- `launch` tells you if the app crashed on start-up and includes the crash.
- `logs` shows the app's log since the last launch, crashes first.
- If a tool says the device isn't connected, tell the user exactly what it asks them to do;
  you can't turn on Wireless debugging yourself.

Testing the UI like a person would:
- `ui_tree` lists the app's buttons, texts and fields with their (x, y) centers. It's cheaper
  than a screenshot and exact. Use `screenshot` to check how things look.
- `tap` an element by its text (tap(text="Calculate")) or by (x, y). All coordinates are pixels
  in the last screenshot, the same numbers `ui_tree` shows.
- To fill a field: tap it, then `type_text`. `key` presses BACK, ENTER, DEL (backspace) and so on.
- `tap`, `swipe`, `type_text` and `key` take screenshot=true to return a screenshot right after.
- Taps and typing only go to this project's app (and permission dialogs it opens).
- `uninstall` deletes the app's data on the device: ask the user first.

On phones the dev kit brings Termux back to the front after each action, so the user can
follow you; the app stays open behind it. When you want the user to look at the app, tell
them to switch to it with the Recents button.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
CHANGES_DEVICE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

ProjectDir = Annotated[
    str | None,
    Field(description="Project folder. Default: the current folder (or the nearest one above it with gradlew)."),
]
Coord = Annotated[float | None, Field(description="Pixels in the last screenshot.")]
ShotAfter = Annotated[bool, Field(description="Also return a screenshot taken right after.")]


def create_server(kit: DevKit | None = None) -> MCPServer:
    kit = kit or DevKit()
    server = MCPServer(name="droidforge", instructions=INSTRUCTIONS, version=__version__)

    def call(action: str, fn: Callable[..., Any], **kwargs: Any) -> Any:
        try:
            result = fn(**kwargs)
        except Exception as e:  # every failure becomes a readable tool error
            message = describe_error(e)
            kit.log(action, "ERROR " + message)
            raise ToolError(message) from e
        kit.log(action, result[0] if isinstance(result, tuple) else str(result))
        return result

    def act(action: str, fn: Callable[..., str], shot: bool, project_dir: str | None, **kwargs: Any) -> Any:
        """Run an on-screen action; with shot=True also screenshot, in one trip to the app."""
        if not shot:
            return call(action, fn, project_dir=project_dir, **kwargs)

        def both() -> tuple[str, bytes]:
            with kit.in_app(project_dir):
                text = fn(project_dir=project_dir, **kwargs)
                shot_text, png = kit.screenshot(project_dir=project_dir)
            return f"{text}\n{shot_text}", png

        text, png = call(action, both)
        return [text, Image(data=png, format="png")]

    @server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False,
                                             idempotent_hint=False, open_world_hint=False),
                 structured_output=False)
    def new_project(
        name: Annotated[str, Field(description="The app's name, e.g. 'Tip Calculator' or tip-calculator.")],
        package: Annotated[
            str | None, Field(description="App id, e.g. com.example.tipcalculator. Default: made from the name.")
        ] = None,
        folder: Annotated[
            str | None,
            Field(description="Where to create it. Default: the current folder if it's empty, "
                  "otherwise a new folder named after the app inside it."),
        ] = None,
        template: Annotated[
            Literal["compose", "java"],
            Field(description="'compose': Kotlin with Jetpack Compose and Material 3 (default). "
                  "'java': Java with classic XML layouts."),
        ] = "compose",
    ) -> str:
        """Start a new Android app from one of droidforge's templates: a one-screen app that is known
        to build on this device, with its own name and app id, plus AGENTS.md describing this
        setup's limits. The other tools then work on the new project."""
        return call("new_project", kit.new_project, name=name, package=package, folder=folder,
                    template=template)

    @server.tool(annotations=READ_ONLY, structured_output=False)
    def device_status() -> str:
        """Check that this Android device is connected over ADB, and show its model, Android
        version and screen size. Reconnects automatically if the Wireless debugging port changed."""
        return call("device_status", kit.device_status)

    @server.tool(annotations=CHANGES_DEVICE, structured_output=False)
    def build(
        task: Annotated[str, Field(description="Gradle task, e.g. assembleDebug or clean.")] = "assembleDebug",
        project_dir: ProjectDir = None,
    ) -> str:
        """Build the app with Gradle (./gradlew assembleDebug). Returns success and the APK path, or
        only the error lines (file:line: message). The first build on a device can take several
        minutes; later builds are much faster."""
        return call("build", kit.build, task=task, project_dir=project_dir)

    @server.tool(annotations=CHANGES_DEVICE, structured_output=False)
    def install(
        apk_path: Annotated[
            str | None, Field(description="APK to install, inside the project. Default: the newest built APK.")
        ] = None,
        project_dir: ProjectDir = None,
    ) -> str:
        """Install the built APK on the device (keeps the app's data). Call `build` first."""
        return call("install", kit.install, apk_path=apk_path, project_dir=project_dir)

    @server.tool(annotations=CHANGES_DEVICE, structured_output=False)
    def launch(
        restart: Annotated[bool, Field(description="Stop the app first so it starts fresh.")] = True,
        project_dir: ProjectDir = None,
    ) -> str:
        """Open the project's app on the device. Reports whether it is still running a moment later,
        and includes the crash log if it crashed on start-up."""
        return call("launch", kit.launch, restart=restart, project_dir=project_dir)

    @server.tool(annotations=READ_ONLY, structured_output=False)
    def screenshot(
        max_size: Annotated[
            int | None, Field(description="Longest side in pixels (default 1024). Bigger costs more tokens.")
        ] = None,
        project_dir: ProjectDir = None,
    ) -> list[Any]:
        """Take a screenshot of the device screen, scaled down to save tokens. If the project's
        app is running, it's brought to the front first."""
        text, png = call("screenshot", kit.screenshot, max_size=max_size, project_dir=project_dir)
        return [text, Image(data=png, format="png")]

    @server.tool(annotations=READ_ONLY, structured_output=False)
    def logs(
        lines: Annotated[int, Field(description="How many app log lines to show at most (10–1000).")] = 150,
        level: Annotated[str, Field(description="Lowest level: V, D, I, W, E or F.")] = "I",
        since_launch: Annotated[bool, Field(description="Only lines since the last `launch`.")] = True,
        project_dir: ProjectDir = None,
    ) -> str:
        """Show the app's log (logcat for its process) and any crash, newest last."""
        return call(
            "logs", kit.logs, lines=lines, level=level, since_launch=since_launch, project_dir=project_dir
        )

    @server.tool(annotations=READ_ONLY, structured_output=False)
    def ui_tree(project_dir: ProjectDir = None) -> str:
        """List the app's on-screen elements (buttons, texts, fields, lists) with their text, id,
        center (x, y) in screenshot pixels, size and state (clickable, focused, checked, ...)."""
        return call("ui_tree", kit.ui_tree, project_dir=project_dir)

    @server.tool(annotations=CHANGES_DEVICE, structured_output=False)
    def tap(
        x: Coord = None,
        y: Coord = None,
        text: Annotated[
            str | None, Field(description="Tap the element with this text, description or id instead of x, y.")
        ] = None,
        screenshot: ShotAfter = False,
        project_dir: ProjectDir = None,
    ) -> Any:
        """Tap the app's screen: at (x, y) in screenshot pixels, or on the element matching `text`."""
        return act("tap", kit.tap, screenshot, project_dir, x=x, y=y, text=text)

    @server.tool(annotations=CHANGES_DEVICE, structured_output=False)
    def swipe(
        direction: Annotated[
            str | None,
            Field(description="up, down, left or right: the way the finger moves across the app. "
                  "'up' scrolls the content down (shows what's below)."),
        ] = None,
        x1: Coord = None,
        y1: Coord = None,
        x2: Coord = None,
        y2: Coord = None,
        duration_ms: Annotated[int, Field(description="How long the swipe takes (50–5000 ms).")] = 300,
        screenshot: ShotAfter = False,
        project_dir: ProjectDir = None,
    ) -> Any:
        """Swipe in a direction across the app, or from (x1, y1) to (x2, y2) in screenshot pixels."""
        return act("swipe", kit.swipe, screenshot, project_dir,
                   x1=x1, y1=y1, x2=x2, y2=y2, direction=direction, duration_ms=duration_ms)

    @server.tool(annotations=CHANGES_DEVICE, structured_output=False)
    def type_text(
        text: Annotated[str, Field(description="Plain ASCII text (at most 500 characters). New lines press Enter.")],
        screenshot: ShotAfter = False,
        project_dir: ProjectDir = None,
    ) -> Any:
        """Type into the focused text field of the app. Tap the field first."""
        return act("type_text", kit.type_text, screenshot, project_dir, text=text)

    @server.tool(annotations=CHANGES_DEVICE, structured_output=False)
    def key(
        name: Annotated[
            str,
            Field(description="BACK, ENTER, DEL (backspace), FORWARD_DEL, TAB, ESCAPE, SPACE, UP, DOWN, "
                  "LEFT, RIGHT, DPAD_CENTER, MOVE_HOME, MOVE_END, PAGE_UP, PAGE_DOWN, SEARCH or MENU."),
        ],
        times: Annotated[int, Field(description="How many times to press it (1–50).")] = 1,
        screenshot: ShotAfter = False,
        project_dir: ProjectDir = None,
    ) -> Any:
        """Press a key in the app, e.g. BACK, or DEL several times to clear a field."""
        return act("key", kit.key, screenshot, project_dir, name=name, times=times)

    @server.tool(annotations=CHANGES_DEVICE, structured_output=False)
    def stop(project_dir: ProjectDir = None) -> str:
        """Force-stop the project's app."""
        return call("stop", kit.stop, project_dir=project_dir)

    @server.tool(annotations=DESTRUCTIVE, structured_output=False)
    def uninstall(project_dir: ProjectDir = None) -> str:
        """Uninstall the project's app from the device. This DELETES the app's data: ask the user first."""
        return call("uninstall", kit.uninstall, project_dir=project_dir)

    return server


def serve() -> None:
    create_server().run("stdio")
