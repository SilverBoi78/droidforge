"""Look up the newest stable versions of what droidforge's Android projects are built with.

Used by tools/sdk_probe.py (to try the newest of everything on a device) and by
tools/check_versions.py (to notice when droidforge's pins fall behind).

Only official sources: Google's Maven and SDK repository, Gradle, and Maven Central.
Standard library only, so it runs with Debian's plain python3.

    python3 tools/latest_versions.py          # prints JSON
"""

from __future__ import annotations

import io
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Callable

GOOGLE_MAVEN = "https://dl.google.com/dl/android/maven2"
MAVEN_CENTRAL = "https://repo1.maven.org/maven2"
SDK_REPOSITORY = "https://dl.google.com/android/repository/repository2-3.xml"
GRADLE_VERSIONS = "https://services.gradle.org/versions"
GRADLE_DIST = "https://services.gradle.org/distributions"

STABLE = re.compile(r"^\d+(\.\d+)+$")  # 9.5.3, 2026.11.01; not 9.6.0-alpha01, 2.5.0-RC

Fetch = Callable[[str], bytes]


def fetch(url: str, timeout: float = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "droidforge-version-check"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def vkey(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", version))


def newest(versions, prefix: str = "") -> str | None:
    """Newest stable version, optionally only those starting with `prefix` (e.g. "8.")."""
    ok = [v for v in versions if STABLE.match(v) and v.startswith(prefix)]
    return max(ok, key=vkey) if ok else None


def maven_versions(repo: str, group: str, artifact: str, get: Fetch = fetch) -> list[str]:
    url = f"{repo}/{group.replace('.', '/')}/{artifact}/maven-metadata.xml"
    root = ET.fromstring(get(url))
    return [v.text for v in root.iter("version") if v.text]


def agp(get: Fetch = fetch, prefix: str = "") -> str | None:
    return newest(maven_versions(GOOGLE_MAVEN, "com.android.tools.build", "gradle", get), prefix)


def kotlin(get: Fetch = fetch) -> str | None:
    return newest(maven_versions(MAVEN_CENTRAL, "org.jetbrains.kotlin", "kotlin-gradle-plugin", get))


def compose_boms(get: Fetch = fetch) -> list[str]:
    """Stable Compose BOM versions, newest first."""
    vs = [v for v in maven_versions(GOOGLE_MAVEN, "androidx.compose", "compose-bom", get) if STABLE.match(v)]
    return sorted(vs, key=vkey, reverse=True)


def gradle(get: Fetch = fetch, prefix: str = "") -> dict | None:
    """{"version", "sha256"} of the newest stable Gradle (optionally within a major, e.g. "8.")."""
    if not prefix:
        cur = json.loads(get(f"{GRADLE_VERSIONS}/current"))
        return {"version": cur["version"], "sha256": cur["checksum"]}
    allv = json.loads(get(f"{GRADLE_VERSIONS}/all"))
    good = [v["version"] for v in allv
            if not (v.get("snapshot") or v.get("nightly") or v.get("broken") or v.get("rcFor")
                    or v.get("milestoneFor")) and STABLE.match(v["version"])]
    version = newest(good, prefix)
    if not version:
        return None
    return {"version": version, "sha256": gradle_sha256(version, get)}


def gradle_sha256(version: str, get: Fetch = fetch) -> str:
    return get(f"{GRADLE_DIST}/gradle-{version}-bin.zip.sha256").decode().strip()


_PLATFORM = re.compile(r"^platforms;android-(\d+)(?:\.(\d+))?$")
_BUILD_TOOLS = re.compile(r"^build-tools;(\d+\.\d+\.\d+)$")


def sdk_packages(get: Fetch = fetch) -> dict:
    """Newest stable SDK platform (API level, e.g. 37 and "37.2") and build-tools version."""
    root = ET.fromstring(get(SDK_REPOSITORY))
    stable_channels = {c.get("id") for c in root.iter("channel") if (c.text or "") == "stable"}
    best, best_label, tools = None, None, []
    for p in root.iter("remotePackage"):
        path = p.get("path") or ""
        ch = p.find("channelRef")
        if ch is not None and ch.get("ref") not in stable_channels:
            continue
        m = _PLATFORM.match(path)
        if m:
            key = (int(m.group(1)), int(m.group(2) or 0))
            if best is None or key > best:
                best, best_label = key, path.split("-", 1)[1]
        m = _BUILD_TOOLS.match(path)
        if m:
            tools.append(m.group(1))
    return {"api": best[0] if best else None, "platform": best_label,
            "build_tools": newest(tools)}


def bom_libraries(bom: str, get: Fetch = fetch) -> dict[str, str]:
    """"group:artifact" → version, from a Compose BOM's pom."""
    url = f"{GOOGLE_MAVEN}/androidx/compose/compose-bom/{bom}/compose-bom-{bom}.pom"
    root = ET.fromstring(get(url))
    ns = {"m": "http://maven.apache.org/POM/4.0.0"}
    out = {}
    for d in root.iterfind(".//m:dependencyManagement/m:dependencies/m:dependency", ns):
        g, a, v = (d.findtext(f"m:{t}", namespaces=ns) for t in ("groupId", "artifactId", "version"))
        if g and a and v:
            out[f"{g}:{a}"] = v
    return out


def min_compile_sdk(group: str, artifact: str, version: str, get: Fetch = fetch) -> int | None:
    """The compileSdk an Android library (AAR) requires, from its aar-metadata.properties."""
    base = f"{GOOGLE_MAVEN}/{group.replace('.', '/')}"
    for art in (f"{artifact}-android", artifact):  # Kotlin Multiplatform libraries publish "-android"
        try:
            data = get(f"{base}/{art}/{version}/{art}-{version}.aar")
        except Exception:
            continue
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            try:
                props = z.read("META-INF/com/android/build/gradle/aar-metadata.properties").decode()
            except KeyError:
                return None
        m = re.search(r"^minCompileSdk=(\d+)", props, re.M)
        return int(m.group(1)) if m else None
    return None


def agp_default_build_tools(agp_version: str, get: Fetch = fetch) -> str | None:
    """The build-tools version an AGP release uses when a project doesn't set buildToolsVersion
    (DEFAULT_BUILD_TOOLS_REVISION in com/android/builder/core/ToolsRevisionUtils)."""
    url = f"{GOOGLE_MAVEN}/com/android/tools/build/builder/{agp_version}/builder-{agp_version}.jar"
    with zipfile.ZipFile(io.BytesIO(get(url))) as z:
        try:
            data = z.read("com/android/builder/core/ToolsRevisionUtils.class")
        except KeyError:
            return None
    versions = re.findall(rb"(?<![\d.])(\d+\.\d+\.\d+)(?![\d.])", data)
    return max((v.decode() for v in versions), key=vkey) if versions else None


def read_env(path: Path) -> dict[str, str]:
    """KEY="value" lines of a shell env file such as scripts/versions.env."""
    out = {}
    for line in path.read_text().splitlines():
        m = re.match(r'^([A-Z][A-Z0-9_]*)=(?:"([^"]*)"|(\S*))', line)
        if m:
            out[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    return out


def newest_fitting(candidates: list[str], fits: Callable[[str], bool], limit: int = 15) -> str | None:
    """First (newest) candidate that fits; looks at most at `limit` of them."""
    for v in candidates[:limit]:
        if fits(v):
            return v
    return None


def compose_bom_for(api: int, get: Fetch = fetch) -> str | None:
    """Newest Compose BOM whose libraries (ui, material3) build with compileSdk `api`."""
    def fits(bom: str) -> bool:
        libs = bom_libraries(bom, get)
        for key in ("androidx.compose.ui:ui", "androidx.compose.material3:material3"):
            if key in libs:
                g, a = key.split(":")
                need = min_compile_sdk(g, a, libs[key], get)
                if need and need > api:
                    return False
        return True
    return newest_fitting(compose_boms(get), fits)


def activity_compose_for(api: int, get: Fetch = fetch) -> str | None:
    versions = sorted((v for v in maven_versions(GOOGLE_MAVEN, "androidx.activity", "activity-compose", get)
                       if STABLE.match(v)), key=vkey, reverse=True)

    def fits(v: str) -> bool:
        need = min_compile_sdk("androidx.activity", "activity-compose", v, get)
        return not need or need <= api
    return newest_fitting(versions, fits)


def latest(get: Fetch = fetch) -> dict:
    """Everything newest, in one dict (what check_versions.py compares against)."""
    boms = compose_boms(get)
    return {
        "agp": agp(get),
        "gradle": gradle(get),
        "kotlin": kotlin(get),
        "compose_bom": boms[0] if boms else None,
        "activity_compose": newest(maven_versions(GOOGLE_MAVEN, "androidx.activity", "activity-compose", get)),
        "sdk": sdk_packages(get),
    }


if __name__ == "__main__":
    json.dump(latest(), sys.stdout, indent=2)
    print()
