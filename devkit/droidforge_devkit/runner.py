"""Running external programs (adb, gradlew, aapt).

Everything goes through a `Runner`, so tests can swap in a fake and the dev kit
can be developed on a computer without an Android device.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass
class Result:
    code: int
    out: bytes = b""
    err: bytes = b""
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.code == 0 and not self.timed_out

    @property
    def text(self) -> str:
        """stdout as text, with Windows-style line endings removed (adb shell adds \\r)."""
        return self.out.decode(errors="replace").replace("\r\n", "\n")

    @property
    def errtext(self) -> str:
        return self.err.decode(errors="replace").replace("\r\n", "\n")

    @property
    def alltext(self) -> str:
        return (self.text + "\n" + self.errtext).strip()


class Runner(Protocol):
    def __call__(
        self,
        cmd: Sequence[str],
        *,
        timeout: float,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Result: ...


def run(
    cmd: Sequence[str],
    *,
    timeout: float,
    cwd: str | None = None,
    env: Mapping[str, str] | None = None,
) -> Result:
    """Run a command and capture its output. Never raises for normal failures."""
    try:
        p = subprocess.run(
            list(cmd),
            capture_output=True,
            timeout=timeout,
            cwd=cwd,
            env=dict(env) if env is not None else None,
            stdin=subprocess.DEVNULL,
        )
        return Result(p.returncode, p.stdout, p.stderr)
    except subprocess.TimeoutExpired as e:
        return Result(-1, e.stdout or b"", e.stderr or b"", timed_out=True)
    except FileNotFoundError:
        return Result(127, b"", f"command not found: {cmd[0]}".encode())
    except PermissionError:
        return Result(126, b"", f"permission denied: {cmd[0]}".encode())
