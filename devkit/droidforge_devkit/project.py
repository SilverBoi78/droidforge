"""Finding the Android project, its APK, and the app's package name."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .runner import Runner

SETTINGS_FILES = ("settings.gradle", "settings.gradle.kts")


def human_size(n_bytes: int) -> str:
    if n_bytes >= 1_000_000:
        return f"{n_bytes / 1_000_000:.1f} MB"
    return f"{max(1, round(n_bytes / 1000))} KB"


class ProjectError(Exception):
    """Something about the project the agent can fix (wrong folder, no APK yet, ...)."""


def find_project(start: Path) -> Path:
    """The Gradle project folder: `start` or the nearest parent with gradlew + settings.gradle."""
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / "gradlew").is_file() and any((folder / f).is_file() for f in SETTINGS_FILES):
            return folder
    raise ProjectError(
        f"No Android project found in {start} or the folders above it "
        "(looking for gradlew and settings.gradle). Pass project_dir, start the agent "
        "inside the project folder, or start a new app with `new_project` "
        "(command line: droidforge-devkit new NAME)."
    )


def find_apks(project: Path) -> list[Path]:
    """Built APKs in the project, newest first."""
    apks = [p for p in project.glob("**/build/outputs/apk/**/*.apk") if p.is_file()]
    return sorted(apks, key=lambda p: p.stat().st_mtime, reverse=True)


def newest_apk(project: Path) -> Path:
    apks = find_apks(project)
    if not apks:
        raise ProjectError("No APK found. Call `build` first.")
    debug = [p for p in apks if "debug" in p.name]
    return (debug or apks)[0]


def check_apk_in_project(apk: Path, project: Path) -> Path:
    apk = apk if apk.is_absolute() else project / apk
    apk = apk.resolve()
    if not apk.is_file():
        raise ProjectError(f"{apk} doesn't exist.")
    if project.resolve() not in apk.parents:
        raise ProjectError("For safety, only APKs inside the current project can be installed.")
    return apk


@dataclass
class AppInfo:
    package: str
    activity: str = ""  # full class name of the launcher activity, if known


_BADGING_PACKAGE = re.compile(r"^package: name='([^']+)'", re.M)
_BADGING_ACTIVITY = re.compile(r"^launchable-activity: name='([^']+)'", re.M)
_APPLICATION_ID = re.compile(r"""applicationId\s*(?:=\s*)?["']([A-Za-z0-9_.]+)["']""")
_NAMESPACE = re.compile(r"""namespace\s*(?:=\s*)?["']([A-Za-z0-9_.]+)["']""")


def parse_badging(text: str) -> AppInfo | None:
    m = _BADGING_PACKAGE.search(text)
    if not m:
        return None
    a = _BADGING_ACTIVITY.search(text)
    return AppInfo(m.group(1), a.group(1) if a else "")


def package_from_gradle(project: Path) -> str:
    """applicationId (or namespace) from the app module's build file. Best effort."""
    files = sorted(project.glob("*/build.gradle")) + sorted(project.glob("*/build.gradle.kts"))
    files.sort(key=lambda p: p.parent.name != "app")  # check the usual "app" module first
    for f in files:
        text = f.read_text(errors="replace")
        m = _APPLICATION_ID.search(text) or _NAMESPACE.search(text)
        if m:
            return m.group(1)
    return ""


def app_info(project: Path, runner: Runner, aapt: str = "aapt") -> AppInfo:
    """Package name (and launcher activity) of the project's app.

    Reads the built APK with aapt if there is one; otherwise falls back to the
    Gradle build file.
    """
    apks = find_apks(project)
    if apks:
        r = runner([aapt, "dump", "badging", str(apks[0])], timeout=60)
        info = parse_badging(r.text) if r.ok else None
        if info:
            return info
    package = package_from_gradle(project)
    if package:
        return AppInfo(package)
    raise ProjectError("Couldn't work out the app's package name. Call `build` first.")
