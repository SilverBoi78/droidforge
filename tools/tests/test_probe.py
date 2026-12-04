"""Offline tests for tools/latest_versions.py and tools/sdk_probe.py (no network, no device)."""

import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import latest_versions as lv  # noqa: E402
import sdk_probe as probe  # noqa: E402


def metadata(*versions):
    return ("<metadata><versioning><versions>" + "".join(f"<version>{v}</version>" for v in versions)
            + "</versions></versioning></metadata>").encode()


def aar(min_compile_sdk):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("META-INF/com/android/build/gradle/aar-metadata.properties",
                   f"aarFormatVersion=1.0\nminCompileSdk={min_compile_sdk}\n")
    return buf.getvalue()


def bom_pom(ui, m3):
    deps = "".join(
        f"<dependency><groupId>{g}</groupId><artifactId>{a}</artifactId><version>{v}</version></dependency>"
        for g, a, v in (("androidx.compose.ui", "ui", ui), ("androidx.compose.material3", "material3", m3)))
    return (f'<project xmlns="http://maven.apache.org/POM/4.0.0"><dependencyManagement><dependencies>'
            f"{deps}</dependencies></dependencyManagement></project>").encode()


SDK_XML = b"""<sdk-repository>
<channel id="channel-0">stable</channel><channel id="channel-1">beta</channel>
<remotePackage path="platforms;android-36"><channelRef ref="channel-0"/></remotePackage>
<remotePackage path="platforms;android-37.2"><channelRef ref="channel-0"/></remotePackage>
<remotePackage path="platforms;android-37.2-beta3"><channelRef ref="channel-0"/></remotePackage>
<remotePackage path="platforms;android-38"><channelRef ref="channel-1"/></remotePackage>
<remotePackage path="platforms;android-36-ext19"><channelRef ref="channel-0"/></remotePackage>
<remotePackage path="platforms;android-CANARY"><channelRef ref="channel-0"/></remotePackage>
<remotePackage path="build-tools;37.0.0"><channelRef ref="channel-0"/></remotePackage>
<remotePackage path="build-tools;37.1.0-rc1"><channelRef ref="channel-0"/></remotePackage>
<remotePackage path="build-tools;36.1.0"><channelRef ref="channel-0"/></remotePackage>
</sdk-repository>"""


def fake_web(pages):
    def get(url):
        if url not in pages:
            raise OSError(f"404 {url}")
        return pages[url]
    return get


G = lv.GOOGLE_MAVEN


def test_newest_skips_previews_and_sorts_numerically():
    vs = ["8.9.1", "8.13.2", "9.0.0-alpha01", "9.5.3", "9.10.0-rc1", "8.5.2"]
    assert lv.newest(vs) == "9.5.3"
    assert lv.newest(vs, "8.") == "8.13.2"
    assert lv.newest(["2.5.0-RC", "2.4.21"]) == "2.4.21"
    assert lv.newest([]) is None


def test_sdk_packages_picks_newest_stable_platform_and_tools():
    out = lv.sdk_packages(fake_web({lv.SDK_REPOSITORY: SDK_XML}))
    assert out == {"api": 37, "platform": "37.2", "build_tools": "37.0.0"}


def test_gradle_current_and_within_major():
    pages = {
        f"{lv.GRADLE_VERSIONS}/current": json.dumps({"version": "9.9.3", "checksum": "abc"}).encode(),
        f"{lv.GRADLE_VERSIONS}/all": json.dumps([
            {"version": "9.9.3"}, {"version": "8.14.8"}, {"version": "8.15-rc-1", "rcFor": "8.15"},
            {"version": "8.14.9", "broken": True}, {"version": "8.13"},
        ]).encode(),
        f"{lv.GRADLE_DIST}/gradle-8.14.8-bin.zip.sha256": b"def\n",
    }
    get = fake_web(pages)
    assert lv.gradle(get) == {"version": "9.9.3", "sha256": "abc"}
    assert lv.gradle(get, "8.") == {"version": "8.14.8", "sha256": "def"}


def test_compose_bom_for_skips_boms_needing_a_newer_sdk():
    pages = {
        f"{G}/androidx/compose/compose-bom/maven-metadata.xml": metadata("2026.06.01", "2026.12.00", "2026.13.00-alpha01"),
        f"{G}/androidx/compose/compose-bom/2026.12.00/compose-bom-2026.12.00.pom": bom_pom("1.13.1", "1.5.0"),
        f"{G}/androidx/compose/compose-bom/2026.06.01/compose-bom-2026.06.01.pom": bom_pom("1.11.3", "1.4.2"),
        # Compose ui is Kotlin Multiplatform: the AAR is published as ui-android
        f"{G}/androidx/compose/ui/ui-android/1.13.1/ui-android-1.13.1.aar": aar(37),
        f"{G}/androidx/compose/ui/ui-android/1.11.3/ui-android-1.11.3.aar": aar(36),
        f"{G}/androidx/compose/material3/material3-android/1.5.0/material3-android-1.5.0.aar": aar(37),
        f"{G}/androidx/compose/material3/material3-android/1.4.2/material3-android-1.4.2.aar": aar(35),
    }
    get = fake_web(pages)
    assert lv.compose_bom_for(37, get) == "2026.12.00"
    assert lv.compose_bom_for(36, get) == "2026.06.01"
    assert lv.compose_bom_for(34, get) is None


def test_min_compile_sdk_falls_back_to_plain_artifact():
    get = fake_web({f"{G}/androidx/activity/activity-compose/1.13.0/activity-compose-1.13.0.aar": aar(36)})
    assert lv.min_compile_sdk("androidx.activity", "activity-compose", "1.13.0", get) == 36


LATEST = probe.Stack("latest", "Newest", 37, "9.5.3", "9.9.3", "abc", "2.5.0", "2026.12.00", "1.13.0",
                     builtin_kotlin=True, api_minor=2)
AGP8 = probe.Stack("agp8", "Fallback", 36, "8.13.2", "8.14.8", "def", "2.5.0", "2026.06.01", "1.13.0")


@pytest.fixture
def template(tmp_path, monkeypatch):
    t = tmp_path / "template"
    (t / "gradle/wrapper").mkdir(parents=True)
    (t / "gradlew").write_text("#!/bin/sh\n")
    (t / "gradle/wrapper/gradle-wrapper.jar").write_bytes(b"jar")
    monkeypatch.setattr(probe, "TEMPLATE", t)
    return t


def test_compose_project_on_agp9_uses_builtin_kotlin(tmp_path, template):
    root = tmp_path / "p"
    probe.write_project(root, LATEST, "compose", "com.droidforge.probe.latest.compose.debian")
    root_build = (root / "build.gradle.kts").read_text()
    app = (root / "app/build.gradle.kts").read_text()
    assert 'version "9.5.3"' in root_build
    assert "org.jetbrains.kotlin.android" not in root_build + app  # AGP 9 compiles Kotlin itself
    assert 'id("org.jetbrains.kotlin.plugin.compose") version "2.5.0"' in root_build
    # Minor API level (37.2): new Compose needs it; targetSdk stays a whole number.
    assert "version = release(37) {\n            minorApiLevel = 2\n        }" in app
    assert "targetSdk = 37" in app
    assert 'platform("androidx.compose:compose-bom:2026.12.00")' in app
    assert "buildFeatures { compose = true }" in app
    src = root / "app/src/main/kotlin/com/droidforge/probe/latest/compose/debian/MainActivity.kt"
    assert probe.COMPOSE_TEXT in src.read_text()
    wrapper = (root / "gradle/wrapper/gradle-wrapper.properties").read_text()
    assert "gradle-9.9.3-bin.zip" in wrapper and "distributionSha256Sum=abc" in wrapper
    assert (root / "gradlew").stat().st_mode & 0o100


def test_compose_project_on_agp8_applies_kotlin_plugin(tmp_path, template):
    root = tmp_path / "p"
    probe.write_project(root, AGP8, "compose", "com.droidforge.probe.agp8.compose.debian")
    app = (root / "app/build.gradle.kts").read_text()
    assert 'id("org.jetbrains.kotlin.android")' in app
    assert "compileSdk = 36" in app
    assert "JvmTarget.JVM_17" in app


def test_java_project_has_no_kotlin(tmp_path, template):
    root = tmp_path / "p"
    probe.write_project(root, LATEST, "java", "com.droidforge.probe.latest.java.debian")
    assert "kotlin" not in (root / "build.gradle.kts").read_text()
    assert "dependencies" not in (root / "app/build.gradle.kts").read_text()
    src = root / "app/src/main/java/com/droidforge/probe/latest/java/debian/MainActivity.java"
    assert probe.JAVA_TEXT in src.read_text()


def test_first_error_prefers_what_went_wrong():
    log = "Downloading...\nFAILURE: Build failed\n* What went wrong:\nExecution failed for task ':app:processDebugResources'.\n> AAPT2 aapt2-9.5.3 Daemon #0: Unexpected error\n\n* Try:\n"
    err = probe.first_error(log)
    assert err.startswith("Execution failed for task ':app:processDebugResources'.")
    assert "AAPT2" in err
    assert probe.first_error("e: /p/A.kt:3:1 Unresolved reference 'x'\nBUILD FAILED") .startswith("e: /p/A.kt")


def test_report_marks_results():
    ok = probe.Result("debian", LATEST, "compose", built=True, seconds=125, max_mb=900, ran="opens",
                      screen="ui_tree sees the text")
    bad = probe.Result("termux", AGP8, "java", built=False, seconds=3, error="aapt2: not found")
    text = probe.report([ok, bad], [LATEST, AGP8], ["Debian 13"], {"debian": ("/usr/bin/aapt2", "2.19")})
    assert "✓ debian  latest   compose  built in 2m05s, peak ~900 MB; opens; ui_tree sees the text" in text
    assert "✗ termux  agp8     java     FAILED" in text
    assert "aapt2: not found" in text


def test_pinned_stack_comes_from_versions_env():
    env = probe.read_versions_env()  # the real scripts/versions.env
    stack = probe.pinned_stack(env)
    assert stack.key == "current" and stack.api == int(env["TARGET_SDK"])
    assert stack.agp == env["ANDROID_GRADLE_PLUGIN_VERSION"] and stack.gradle == env["GRADLE_VERSION"]
    assert stack.gradle_sha256 == env["GRADLE_DIST_SHA256"]
    assert stack.compile_sdk == f"{env['COMPILE_SDK']}.{env['COMPILE_SDK_MINOR']}"
    assert env["SDK_PACKAGES"].startswith("platforms;android-")  # quoted values keep their spaces


def test_pinned_stack_adds_compose_when_pinned(tmp_path):
    f = tmp_path / "versions.env"
    f.write_text('# comment\nTARGET_SDK=37\nCOMPILE_SDK_MINOR=2\nANDROID_GRADLE_PLUGIN_VERSION="9.5.3"\n'
                 'GRADLE_VERSION="9.9.3"\nGRADLE_DIST_SHA256="abc"\nKOTLIN_VERSION="2.5.0"\n'
                 'COMPOSE_BOM_VERSION="2026.12.00"\nACTIVITY_COMPOSE_VERSION="1.13.0"\n')
    stack = probe.pinned_stack(probe.read_versions_env(f))
    assert stack.apps == ("java", "compose") and stack.builtin_kotlin and stack.compose_bom == "2026.12.00"


# --- check_versions.py --------------------------------------------------------
import check_versions as cv  # noqa: E402


def builder_jar(*versions):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("com/android/builder/core/ToolsRevisionUtils.class",
                   b"\xca\xfe" + b"".join(b"\x01\x00\x06" + v.encode() for v in versions) + b"x1.2")
    return buf.getvalue()


def test_agp_default_build_tools_reads_builder_jar():
    get = fake_web({f"{G}/com/android/tools/build/builder/9.5.3/builder-9.5.3.jar": builder_jar("36.0.0")})
    assert lv.agp_default_build_tools("9.5.3", get) == "36.0.0"


def web_with(agp="9.5.3", gradle="9.9.3", bom="2026.12.00", kotlin="2.5.0", activity="1.13.0", platform="37.2"):
    sdk = SDK_XML.replace(b"android-37.2\"", f"android-{platform}\"".encode())
    return fake_web({
        lv.SDK_REPOSITORY: sdk,
        f"{G}/com/android/tools/build/gradle/maven-metadata.xml": metadata("8.13.2", agp, "9.9.0-alpha01"),
        f"{G}/com/android/tools/build/builder/{agp}/builder-{agp}.jar": builder_jar("36.0.0"),
        f"{lv.GRADLE_VERSIONS}/current": json.dumps({"version": gradle, "checksum": "x"}).encode(),
        f"{G}/androidx/compose/compose-bom/maven-metadata.xml": metadata("2026.06.01", bom),
        f"{G}/androidx/activity/activity-compose/maven-metadata.xml": metadata(activity),
        f"{lv.MAVEN_CENTRAL}/org/jetbrains/kotlin/kotlin-gradle-plugin/maven-metadata.xml": metadata(kotlin),
    })


def test_check_versions_current_and_newer():
    env = lv.read_env(cv.VERSIONS_ENV)  # the real pins
    assert not any(r.newer for r in cv.compare(env, web_with()))  # today's pins = today's newest
    rows = {r.name: r for r in cv.compare(env, web_with(agp="9.6.0", platform="38"))}
    assert rows["Android Gradle Plugin"].newer and rows["Android SDK platform"].newer
    assert rows["Android SDK platform"].newest == "38" and not rows["Gradle"].newer
    md = cv.markdown_report(list(rows.values()), "2027-01-04")
    assert md.startswith(cv.MARKER) and "| Android Gradle Plugin | 9.5.3 | **9.6.0** ⬆️ |" in md
    assert "| Gradle | 9.9.3 | 9.9.3 |" in md and "tools/sdk-probe.sh" in md


def test_check_versions_survives_a_failed_lookup(tmp_path):
    env = lv.read_env(cv.VERSIONS_ENV)
    rows = cv.compare(env, fake_web({}))  # everything 404s
    assert all(r.newest is None and not r.newer for r in rows)
    assert "couldn't check" in cv.markdown_report(rows, "2027-01-04")
