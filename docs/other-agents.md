# Using droidforge with other coding agents

droidforge's dev kit is a standard [MCP](https://modelcontextprotocol.io) server, so any coding
agent that supports MCP can use its tools (build, install, launch, screenshot, logs, tap, type…).
The server is one command inside Debian, with no arguments:

```
/root/.local/bin/droidforge-devkit
```

`setup.sh` installs it and registers it with Claude Code. For other agents, register it yourself
once, inside Debian, as shown below.

> Only Claude Code has been tested with droidforge so far. The steps below come from each
> agent's own documentation (checked December 2026). Whether each agent installs and runs
> inside Debian on ARM is up to that agent. If you try one, please share how it went.

Projects made with `droidforge-devkit new` include `AGENTS.md`: notes for the agent about how
to build and test, and what this setup can't do (keep the installed SDK and Gradle versions). Most
agents read it on their own. Make sure yours does, or builds tend to break when the agent
"upgrades" versions that aren't installed here.

## Codex (OpenAI)

```sh
codex mcp add droidforge -- /root/.local/bin/droidforge-devkit
```

This writes to `~/.codex/config.toml`. Codex reads `AGENTS.md`.

## Gemini CLI (Google)

```sh
gemini mcp add -s user droidforge /root/.local/bin/droidforge-devkit
```

Without `-s user` it's only added to the current project. Or add it by hand to
`~/.gemini/settings.json`:

```json
{
  "mcpServers": {
    "droidforge": { "command": "/root/.local/bin/droidforge-devkit" }
  }
}
```

Gemini CLI reads `GEMINI.md`, not `AGENTS.md`, by default. To make it read `AGENTS.md`, add this
to the same file:

```json
{
  "context": { "fileName": ["AGENTS.md", "GEMINI.md"] }
}
```

## opencode

```sh
opencode mcp add droidforge --global -- /root/.local/bin/droidforge-devkit
```

Or by hand, in `~/.config/opencode/opencode.json` (for every project):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "droidforge": {
        "type": "local",
        "command": ["/root/.local/bin/droidforge-devkit"]
      }
    }
  }
}
```

opencode reads `AGENTS.md`.

## Any other agent

Look for "MCP servers" in its settings. Add a **local** (also called **stdio**) server named
`droidforge`, with the command `/root/.local/bin/droidforge-devkit` and no arguments. Many
agents also read a `.mcp.json` file in the project folder:

```json
{
  "mcpServers": {
    "droidforge": { "command": "/root/.local/bin/droidforge-devkit" }
  }
}
```

## Without MCP

Every tool is also a command, so an agent that can only run shell commands can still do the
whole loop:

```sh
droidforge-devkit build
droidforge-devkit install
droidforge-devkit launch
droidforge-devkit screenshot shot.png   # then look at shot.png
droidforge-devkit ui                    # what's on screen, with positions
droidforge-devkit tap --text Calculate
droidforge-devkit type "12.50"
droidforge-devkit logs
```

The `AGENTS.md` in new projects lists these commands too.

## Safety

The dev kit only acts on the current project's own app, and it has no "run any command on the
device" tool. But an agent that can run shell commands in Debian can also run `adb` itself. If
you let any agent run on its own, keep Wireless debugging off when you're not developing.
