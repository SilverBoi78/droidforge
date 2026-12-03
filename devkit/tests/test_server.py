"""End-to-end through the real MCP protocol (in memory), with the fake device."""

import anyio

from mcp.client import Client

from droidforge_devkit.server import create_server


def _run(coro_fn):
    return anyio.run(coro_fn)


def test_tools_and_a_full_loop(kit):
    server = create_server(kit)

    async def main():
        async with Client(server) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            assert tools == {"device_status", "build", "install", "launch", "screenshot", "logs"}

            r = await client.call_tool("build", {})
            assert not r.is_error and r.content[0].text.startswith("BUILD SUCCESSFUL")
            r = await client.call_tool("install", {})
            assert not r.is_error
            r = await client.call_tool("launch", {})
            assert "running" in r.content[0].text

            r = await client.call_tool("screenshot", {"max_size": 512})
            kinds = [c.type for c in r.content]
            assert kinds == ["text", "image"]
            assert r.content[1].mime_type == "image/png"

    _run(main)
    log = (kit.cfg.state_dir / "devkit.log").read_text()
    for action in ("build: BUILD SUCCESSFUL", "install: Installed", "launch: Opened", "screenshot: Screenshot"):
        assert action in log


def test_errors_come_back_as_readable_tool_errors(kit, device):
    device.devices = {}
    server = create_server(kit)

    async def main():
        async with Client(server) as client:
            r = await client.call_tool("device_status", {})
            assert r.is_error
            assert "Wireless debugging" in r.content[0].text

    _run(main)
