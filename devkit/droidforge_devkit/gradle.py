"""Running Gradle and turning its long output into a short summary for the agent."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .project import find_apks
from .runner import Runner

MAX_ERRORS = 25
MAX_WHAT_WENT_WRONG = 15

# file:line: error: message   (javac)
_JAVAC = re.compile(r"^(?P<file>/\S+?\.java):(?P<line>\d+): error: (?P<msg>.+)$")
# e: file:///path/File.kt:12:5 message   (Kotlin; also without file://)
_KOTLIN = re.compile(r"^e: (?:file://)?(?P<file>/\S+?\.kts?):(?P<line>\d+):(?P<col>\d+) (?P<msg>.+)$")
# ERROR: /path/res/layout/x.xml:12: AAPT: error: message   (resources)
_AAPT = re.compile(r"^(?:ERROR:\s*)?(?P<file>/\S+?\.xml):(?P<line>\d+): (?:AAPT: )?error: (?P<msg>.+)$")
# Extra javac detail lines worth keeping ("symbol:   method foo()")
_JAVAC_DETAIL = re.compile(r"^\s+(symbol|location|required|found|reason):\s*(.+)$")
_TASK_NAME = re.compile(r"^[A-Za-z0-9:_-]+$")


@dataclass
class BuildResult:
    ok: bool
    task: str
    seconds: float
    errors: list[str] = field(default_factory=list)
    what_went_wrong: list[str] = field(default_factory=list)
    apk: Path | None = None
    timed_out: bool = False
    log_path: Path | None = None

    def summary(self, project: Path) -> str:
        if self.ok:
            lines = [f"BUILD SUCCESSFUL in {self.seconds:.0f}s ({self.task})"]
            if self.apk:
                size = self.apk.stat().st_size / 1_000_000
                lines.append(f"APK: {_rel(self.apk, project)} ({size:.1f} MB)")
            return "\n".join(lines)

        head = "BUILD TIMED OUT" if self.timed_out else "BUILD FAILED"
        lines = [f"{head} after {self.seconds:.0f}s ({self.task})"]
        if self.errors:
            shown = self.errors[:MAX_ERRORS]
            lines += ["", f"{len(self.errors)} error(s):", *shown]
            if len(self.errors) > len(shown):
                lines.append(f"... and {len(self.errors) - len(shown)} more")
        if self.what_went_wrong:
            lines += ["", "What went wrong:", *self.what_went_wrong]
        if not self.errors and not self.what_went_wrong:
            lines += ["", "No error lines were recognized."]
        if self.log_path:
            lines += ["", f"Full log: {self.log_path}"]
        return "\n".join(lines)


def _rel(path: Path | str, project: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(project.resolve()))
    except ValueError:
        return str(path)


def parse_errors(output: str, project: Path) -> tuple[list[str], list[str]]:
    """Return (compiler/resource errors as 'file:line: message', 'What went wrong' lines)."""
    lines = output.splitlines()
    errors: list[str] = []
    for i, line in enumerate(lines):
        m = _JAVAC.match(line) or _KOTLIN.match(line) or _AAPT.match(line)
        if not m:
            continue
        msg = m.group("msg").strip()
        if _JAVAC.match(line):
            details = []
            for nxt in lines[i + 1 : i + 6]:
                d = _JAVAC_DETAIL.match(nxt)
                if d:
                    details.append(f"{d.group(1)}: {d.group(2).strip()}")
            if details:
                msg += " (" + "; ".join(details) + ")"
        entry = f"{_rel(m.group('file'), project)}:{m.group('line')}: {msg}"
        if entry not in errors:
            errors.append(entry)

    wrong: list[str] = []
    collecting = False
    for line in lines:
        if line.startswith("* What went wrong:"):
            collecting = True
            if wrong:
                wrong.append("")
            continue
        if collecting:
            if line.startswith(("* Try:", "* Exception is:", "* Get more help", "BUILD FAILED")):
                collecting = False
                continue
            if line.strip() and len(wrong) < MAX_WHAT_WENT_WRONG:
                wrong.append(line.rstrip().replace(str(project.resolve()) + "/", ""))
    return errors, wrong


def gradle_env(project: Path) -> dict[str, str]:
    env = dict(os.environ)
    if "ANDROID_HOME" not in env and not (project / "local.properties").exists():
        sdk = Path.home() / "android-sdk"
        if sdk.is_dir():
            env["ANDROID_HOME"] = str(sdk)
    return env


def build(
    project: Path,
    runner: Runner,
    task: str = "assembleDebug",
    timeout: float = 1800,
    log_path: Path | None = None,
) -> BuildResult:
    if not _TASK_NAME.match(task):
        raise ValueError(f"Not a Gradle task name: {task!r}")
    gradlew = project / "gradlew"
    cmd = [str(gradlew)] if os.access(gradlew, os.X_OK) else ["sh", str(gradlew)]
    cmd += ["--console=plain", task]

    started = time.time()
    r = runner(cmd, timeout=timeout, cwd=str(project), env=gradle_env(project))
    seconds = time.time() - started
    output = r.text + "\n" + r.errtext

    if log_path is not None:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(output)
        except OSError:
            log_path = None

    if r.ok:
        # Prefer an APK written by this build; if Gradle had nothing to do ("UP-TO-DATE"),
        # the newest existing one is still current.
        apks = find_apks(project)
        pick = [p for p in apks if p.stat().st_mtime >= started - 1] or apks
        apk = next((p for p in pick if "debug" in p.name), pick[0] if pick else None)
        return BuildResult(True, task, seconds, apk=apk, log_path=log_path)

    errors, wrong = parse_errors(output, project)
    if r.code == 127:
        wrong = [f"Couldn't run {gradlew}."]
    return BuildResult(
        False, task, seconds, errors, wrong, timed_out=r.timed_out, log_path=log_path
    )
