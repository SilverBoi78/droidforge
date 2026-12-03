"""The MCP server: exposes the dev kit's actions as tools for a coding agent."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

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

Loop: build → install → launch → screenshot and/or logs → fix the code → repeat.
- `build` returns only the errors (file:line), not the whole Gradle log.
- `launch` tells you if the app crashed on start-up and includes the crash.
- `logs` shows the app's log since the last launch, crashes first.
- If a tool says the device isn't connected, tell the user exactly what it asks them to do;
  you can't turn on Wireless debugging yourself.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
CHANGES_DEVICE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)

ProjectDir = Annotated[
    str | None,
    Field(description="Project folder. Default: the current folder (or the nearest one above it with gradlew)."),
]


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
    ) -> list[Any]:
        """Take a screenshot of the device screen, scaled down to save tokens."""
        text, png = call("screenshot", kit.screenshot, max_size=max_size)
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

    return server


def serve() -> None:
    create_server().run("stdio")
