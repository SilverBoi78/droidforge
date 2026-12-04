"""droidforge SDK probe: do the newest Android SDK, Gradle, Kotlin and Compose work on this device?

Runs INSIDE Debian. Start it from Termux with `bash tools/sdk-probe.sh`, which copies the
files it needs into Debian and makes sure ADB is connected.

Run it before raising the versions in scripts/versions.env. For each stack (the newest
versions, and droidforge's current pins) and each kind of app (plain Java, Kotlin + Compose),
it makes a small throwaway project, builds it with the ARM aapt2, and if that works installs
and opens it on this device and checks what the dev kit sees on screen. Then it uninstalls
the test app.

M6 used it to pick the aapt2: Termux's (Android 16 sources) builds everything; Debian's
(Android 14) can't read SDK 36+ (`--aapt2 debian` still tries it).

It changes nothing in your setup:
- the aapt2 to use is passed with -P on the command line, not written to ~/.gradle;
- projects live in ~/droidforge-probe and can be deleted afterwards.
Downloads (Gradle, Android build tools, libraries, SDK packages) go to the usual caches, so the
real upgrade later reuses them. Expect 1–2 GB and 30–90 minutes the first time.
"""

from __future__ import annotations

import argparse
import os
import re
import resource
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import latest_versions as lv  # noqa: E402

HOME = Path.home()
ANDROID_HOME = Path(os.environ.get("ANDROID_HOME", HOME / "android-sdk"))
DEBIAN_AAPT2 = "/usr/bin/aapt2"
TERMUX_AAPT2 = "/data/data/com.termux/files/usr/bin/aapt2"
DEVKIT = HOME / ".local/bin/droidforge-devkit"
WORK = HOME / "droidforge-probe"
REPORT = HOME / "droidforge-sdk-probe.txt"
TEMPLATE = Path(__file__).resolve().parent.parent / "templates/hello-java"  # gradlew + wrapper jar
JAVA_TEXT = "Hello from the Java probe"
COMPOSE_TEXT = "Hello from the Compose probe"


# ---------------------------------------------------------------------------
# Stacks: which versions to try
# ---------------------------------------------------------------------------
@dataclass
class Stack:
    key: str            # "latest", "agp8", "current"
    title: str
    api: int            # compileSdk and targetSdk
    agp: str
    gradle: str
    gradle_sha256: str
    kotlin: str = ""    # empty: no Kotlin (Java only)
    compose_bom: str = ""
    activity_compose: str = ""
    builtin_kotlin: bool = False  # AGP 9+ compiles Kotlin itself
    apps: tuple = ("java", "compose")
    api_minor: int = 0  # Google's minor API levels (37.1, 37.2); new Compose needs them

    @property
    def compile_sdk(self) -> str:
        return f"{self.api}.{self.api_minor}" if self.api_minor else str(self.api)

    def describe(self) -> str:
        parts = [f"compileSdk {self.compile_sdk}, targetSdk {self.api}", f"AGP {self.agp}",
                 f"Gradle {self.gradle}"]
        if self.kotlin:
            parts.append(f"Kotlin {self.kotlin}")
        if self.compose_bom:
            parts.append(f"Compose BOM {self.compose_bom}, activity-compose {self.activity_compose}")
        return ", ".join(parts)


VERSIONS_ENV = Path(__file__).resolve().parent.parent / "scripts/versions.env"


def read_versions_env(path: Path = VERSIONS_ENV) -> dict[str, str]:
    """KEY="value" lines of scripts/versions.env (it's plain shell)."""
    out = {}
    for line in path.read_text().splitlines():
        m = re.match(r'^([A-Z][A-Z0-9_]*)=(?:"([^"]*)"|(\S*))', line)
        if m:
            out[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    return out


def pinned_stack(env: dict[str, str]) -> Stack:
    """What droidforge installs today, from versions.env."""
    agp = env["ANDROID_GRADLE_PLUGIN_VERSION"]
    compose = all(env.get(k) for k in ("KOTLIN_VERSION", "COMPOSE_BOM_VERSION", "ACTIVITY_COMPOSE_VERSION"))
    return Stack(
        "current", f"droidforge's pins (API {env['TARGET_SDK']})", int(env["TARGET_SDK"]), agp,
        env["GRADLE_VERSION"], env["GRADLE_DIST_SHA256"],
        env.get("KOTLIN_VERSION", ""), env.get("COMPOSE_BOM_VERSION", ""), env.get("ACTIVITY_COMPOSE_VERSION", ""),
        builtin_kotlin=lv.vkey(agp) >= (9,), apps=("java", "compose") if compose else ("java",),
        api_minor=int(env.get("COMPILE_SDK_MINOR") or 0))


def resolve_stacks(wanted: list[str], say=print) -> list[Stack]:
    """Look up versions online. `latest` = newest of everything; `agp8` = newest AGP 8 with
    API 36 (the old fallback); `current` = droidforge's pins from scripts/versions.env."""
    stacks = []
    kotlin = lv.kotlin()
    if "latest" in wanted:
        say("Looking up the newest versions...")
        sdk = lv.sdk_packages()
        agp = lv.agp()
        g = lv.gradle()
        boms = lv.compose_boms()
        stacks.append(Stack(
            "latest", f"Newest (API {sdk['api']})", sdk["api"], agp, g["version"], g["sha256"],
            kotlin, boms[0], lv.newest(lv.maven_versions(lv.GOOGLE_MAVEN, "androidx.activity",
                                                         "activity-compose")),
            builtin_kotlin=lv.vkey(agp) >= (9,),
            api_minor=int(sdk["platform"].split(".")[1]) if "." in sdk["platform"] else 0))
    if "agp8" in wanted:
        say("Looking up the newest AGP 8 versions for API 36 (this downloads a few library files)...")
        agp = lv.agp(prefix="8.")
        g = lv.gradle(prefix="8.")
        stacks.append(Stack(
            "agp8", "Fallback (API 36, AGP 8)", 36, agp, g["version"], g["sha256"],
            kotlin, lv.compose_bom_for(36) or "", lv.activity_compose_for(36) or ""))
    if "current" in wanted:
        stacks.append(pinned_stack(read_versions_env()))
    return stacks


# ---------------------------------------------------------------------------
# Throwaway projects
# ---------------------------------------------------------------------------
def package_for(stack: Stack, app: str, aapt: str) -> str:
    return f"com.droidforge.probe.{stack.key}.{app}.{aapt}"


def write_project(root: Path, stack: Stack, app: str, package: str) -> None:
    if root.exists():
        shutil.rmtree(root)
    (root / "gradle/wrapper").mkdir(parents=True)
    shutil.copy2(TEMPLATE / "gradlew", root / "gradlew")
    shutil.copy2(TEMPLATE / "gradle/wrapper/gradle-wrapper.jar", root / "gradle/wrapper/gradle-wrapper.jar")
    (root / "gradle/wrapper/gradle-wrapper.properties").write_text(
        f"distributionUrl=https\\://services.gradle.org/distributions/gradle-{stack.gradle}-bin.zip\n"
        f"distributionSha256Sum={stack.gradle_sha256}\n"
        "distributionBase=GRADLE_USER_HOME\ndistributionPath=wrapper/dists\n"
        "zipStoreBase=GRADLE_USER_HOME\nzipStorePath=wrapper/dists\n")
    (root / "gradle.properties").write_text(
        "android.useAndroidX=true\n"
        "kotlin.jvm.target.validation.mode=warning\n")
    (root / "settings.gradle.kts").write_text(f"""\
pluginManagement {{
    repositories {{ google(); mavenCentral(); gradlePluginPortal() }}
}}
dependencyResolutionManagement {{
    repositories {{ google(); mavenCentral() }}
}}
rootProject.name = "probe-{stack.key}-{app}"
include(":app")
""")
    compose = app == "compose"
    plugins = [f'id("com.android.application") version "{stack.agp}" apply false']
    if compose:
        if not stack.builtin_kotlin:
            plugins.append(f'id("org.jetbrains.kotlin.android") version "{stack.kotlin}" apply false')
        plugins.append(f'id("org.jetbrains.kotlin.plugin.compose") version "{stack.kotlin}" apply false')
    (root / "build.gradle.kts").write_text("plugins {\n" + "".join(f"    {p}\n" for p in plugins) + "}\n")

    app_plugins = ['id("com.android.application")']
    if compose:
        if not stack.builtin_kotlin:
            app_plugins.append('id("org.jetbrains.kotlin.android")')
        app_plugins.append('id("org.jetbrains.kotlin.plugin.compose")')
    kotlin_block = ""
    if compose and not stack.builtin_kotlin:
        kotlin_block = ("\nkotlin {\n    compilerOptions {\n"
                        "        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)\n    }\n}\n")
    deps = ""
    if compose:
        deps = f"""
dependencies {{
    implementation(platform("androidx.compose:compose-bom:{stack.compose_bom}"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:{stack.activity_compose}")
}}
"""
    if stack.api_minor:  # AGP 8.13+ DSL for minor API levels
        compile_sdk = (f"    compileSdk {{\n        version = release({stack.api}) {{\n"
                       f"            minorApiLevel = {stack.api_minor}\n        }}\n    }}")
    else:
        compile_sdk = f"    compileSdk = {stack.api}"
    (root / "app").mkdir()
    (root / "app/build.gradle.kts").write_text(f"""\
plugins {{
{"".join(f"    {p}{chr(10)}" for p in app_plugins)}}}

android {{
    namespace = "{package}"
{compile_sdk}
    defaultConfig {{
        applicationId = "{package}"
        minSdk = 26
        targetSdk = {stack.api}
        versionCode = 1
        versionName = "1.0"
    }}
    compileOptions {{
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }}{chr(10) + "    buildFeatures { compose = true }" if compose else ""}
}}
{kotlin_block}{deps}""")

    main = root / "app/src/main"
    src = main / ("kotlin" if compose else "java") / package.replace(".", "/")
    src.mkdir(parents=True)
    label = f"Probe {stack.key} {app}"
    (main / "AndroidManifest.xml").write_text(f"""\
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application android:label="{label}" android:theme="@android:style/Theme.Material.Light.NoActionBar">
        <activity android:name=".MainActivity" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
""")
    if compose:
        (src / "MainActivity.kt").write_text(f"""\
package {package}

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

class MainActivity : ComponentActivity() {{
    override fun onCreate(savedInstanceState: Bundle?) {{
        super.onCreate(savedInstanceState)
        setContent {{
            MaterialTheme {{
                Surface(Modifier.fillMaxSize()) {{
                    var taps by remember {{ mutableIntStateOf(0) }}
                    Column(Modifier.padding(32.dp)) {{
                        Text("{COMPOSE_TEXT}", style = MaterialTheme.typography.headlineSmall)
                        Button(onClick = {{ taps++ }}) {{ Text("Tapped $taps times") }}
                    }}
                }}
            }}
        }}
    }}
}}
""")
    else:
        (src / "MainActivity.java").write_text(f"""\
package {package};

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

public class MainActivity extends Activity {{
    @Override
    protected void onCreate(Bundle savedInstanceState) {{
        super.onCreate(savedInstanceState);
        TextView text = new TextView(this);
        text.setText("{JAVA_TEXT}");
        text.setTextSize(24);
        text.setPadding(48, 48, 48, 48);
        setContentView(text);
    }}
}}
""")
    (root / "gradlew").chmod(0o755)


# ---------------------------------------------------------------------------
# Building and trying the app
# ---------------------------------------------------------------------------
@dataclass
class Result:
    aapt: str
    stack: Stack
    app: str
    built: bool = False
    seconds: float = 0
    max_mb: int = 0
    error: str = ""
    ran: str = ""       # "", "opens", "crashes", "skipped: ..."
    screen: str = ""    # what ui_tree saw
    notes: list = field(default_factory=list)


ERROR_LINES = re.compile(
    r"(^e: |error:|^> |What went wrong|FAILURE:|Exception|licen[cs]e|not found|unsupported|"
    r"Unknown option|AAPT|requires|Could not)", re.I)


def first_error(log: str, limit: int = 6) -> str:
    """The most telling lines of a failed build."""
    lines = log.splitlines()
    out = []
    for i, line in enumerate(lines):
        if "What went wrong" in line:
            out = [ln.strip() for ln in lines[i + 1:i + 1 + limit] if ln.strip()]
            break
    if not out:
        out = [ln.strip() for ln in lines if ERROR_LINES.search(ln)][:limit]
    return "\n".join(out)[:900] or (lines[-1] if lines else "no output")


def run(cmd, cwd=None, timeout=None, env=None) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, timeout=timeout, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired as e:
        out = e.stdout if isinstance(e.stdout, str) else (e.stdout or b"").decode(errors="replace")
        return 124, out + f"\n(timed out after {timeout} s)"
    except OSError as e:
        return 127, str(e)


def build(root: Path, aapt2: str, log: Path, timeout: int) -> tuple[bool, float, int, str]:
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    start = time.monotonic()
    code, out = run(["./gradlew", "--no-daemon", "--console=plain", "--stacktrace",
                     f"-Pandroid.aapt2FromMavenOverride={aapt2}",
                     "-Pkotlin.compiler.execution.strategy=in-process",
                     "assembleDebug"], cwd=root, timeout=timeout,
                    env={**os.environ, "ANDROID_HOME": str(ANDROID_HOME)})
    seconds = time.monotonic() - start
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    log.write_text(out)
    apk = root / "app/build/outputs/apk/debug/app-debug.apk"
    ok = code == 0 and apk.is_file()
    return ok, seconds, max(peak, before) // 1024, "" if ok else first_error(out)


def try_on_device(root: Path, expect: str) -> tuple[str, str, list]:
    """Install, open, read the screen, uninstall. Returns (ran, screen, notes)."""
    notes = []
    if not DEVKIT.exists():
        return "skipped: dev kit not installed", "", notes
    dk = [str(DEVKIT), "-C", str(root)]
    code, out = run(dk + ["install"], timeout=300)
    if code != 0 or not out.startswith("Installed"):
        return "install failed: " + out.strip()[-300:], "", notes
    code, out = run(dk + ["launch"], timeout=120)
    if "The app is running" not in out:
        ran = "crashes on start: " + out.strip()[-500:]
    else:
        ran = "opens"
    screen = ""
    if ran == "opens":
        time.sleep(2)
        code, ui = run(dk + ["ui"], timeout=120)
        if expect in ui:
            screen = "ui_tree sees the text"
            if "Tapped 0 times" in ui:
                code, tap = run(dk + ["tap", "--text", "Tapped 0 times"], timeout=60)
                code, ui2 = run(dk + ["ui"], timeout=120)
                screen += ("; tap by text works" if "Tapped 1 times" in ui2
                           else "; tap didn't change the button: " + tap.strip()[-200:])
        else:
            screen = "ui_tree doesn't show the text: " + ui.strip()[-300:]
    code, out = run(dk + ["uninstall", "--yes"], timeout=120)
    if code != 0:
        notes.append("uninstall failed: " + out.strip()[-200:])
    return ran, screen, notes


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def human_time(s: float) -> str:
    return f"{int(s // 60)}m{int(s % 60):02d}s"


def report(results: list[Result], stacks: list[Stack], env: list[str], aapts: dict) -> str:
    out = ["droidforge SDK probe", time.strftime("%Y-%m-%d %H:%M"), ""]
    out += env + [""]
    out.append("aapt2 tried:")
    for name, (path, version) in aapts.items():
        out.append(f"  {name}: {path}  {version}")
    out.append("")
    out.append("Stacks:")
    for s in stacks:
        out.append(f"  {s.key}: {s.title}: {s.describe()}")
    out.append("")
    out.append("Results:")
    for r in results:
        mark = "✓" if r.built and r.ran in ("opens", "") else ("~" if r.built else "✗")
        line = f"  {mark} {r.aapt:7} {r.stack.key:8} {r.app:8}"
        if r.built:
            line += f" built in {human_time(r.seconds)}, peak ~{r.max_mb} MB"
            line += f"; {r.ran or 'not run'}"
            if r.screen:
                line += f"; {r.screen}"
        else:
            line += f" FAILED after {human_time(r.seconds)}"
        out.append(line)
        if r.error:
            out += ["      " + ln for ln in r.error.splitlines()]
        out += ["      note: " + n for n in r.notes]
    out.append("")
    out.append(f"Full build logs: {WORK}/logs")
    return "\n".join(out) + "\n"


def environment() -> list[str]:
    lines = []
    try:
        lines.append("Debian " + Path("/etc/debian_version").read_text().strip())
    except OSError:
        pass
    code, out = run(["java", "-version"], timeout=60)
    lines.append((out.splitlines() or ["java: ?"])[0])
    try:
        mem = int(re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text()).group(1))
        lines.append(f"RAM {mem / 1048576:.1f} GB")
    except (OSError, AttributeError):
        pass
    free = shutil.disk_usage(HOME).free
    lines.append(f"Free storage {free / 1e9:.1f} GB")
    return lines


def aapt2_version(path: str) -> tuple[bool, str]:
    code, out = run([path, "version"], timeout=60)
    text = " ".join(out.split())[:200]
    return code == 0, text


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stacks", default="latest,current",
                    help="comma-separated: latest, current, agp8 (default: latest,current)")
    ap.add_argument("--aapt2", default="termux", help="comma-separated: termux, debian (default: termux)")
    ap.add_argument("--apps", default="java,compose", help="comma-separated: java, compose")
    ap.add_argument("--no-device", action="store_true", help="only build; don't install and open")
    ap.add_argument("--timeout", type=int, default=60, help="minutes per build (default 60)")
    ap.add_argument("--dry-run", action="store_true", help="look up versions and write projects, don't build")
    args = ap.parse_args(argv)

    print("droidforge SDK probe. Nothing in your setup is changed. Ctrl+C stops it.\n")
    env = environment()
    for line in env:
        print("  " + line)
    if shutil.disk_usage(HOME).free < 4e9:
        print("\n! Less than 4 GB free. The probe downloads 1–2 GB; it may run out of space.")

    aapts = {}
    for name in args.aapt2.split(","):
        path = {"debian": DEBIAN_AAPT2, "termux": TERMUX_AAPT2}.get(name.strip())
        if not path:
            print(f"Unknown aapt2 '{name}'. Use debian or termux.")
            return 2
        ok, version = aapt2_version(path)
        if ok:
            aapts[name.strip()] = (path, version)
            print(f"  aapt2 ({name}): {version}")
        else:
            print(f"  aapt2 ({name}): not usable here ({version or 'missing'}). Skipping it.")
    if not aapts:
        print("No aapt2 to try.")
        return 1

    try:
        stacks = resolve_stacks([s.strip() for s in args.stacks.split(",")])
    except Exception as e:  # network
        print(f"Couldn't look up versions: {e}\nCheck the internet connection and try again.")
        return 1
    print()
    for s in stacks:
        print(f"  {s.key}: {s.describe()}")
    print()

    apps = [a.strip() for a in args.apps.split(",")]
    (WORK / "logs").mkdir(parents=True, exist_ok=True)
    results: list[Result] = []
    jobs = [(a, s, app) for s in stacks for app in s.apps if app in apps for a in aapts]
    for n, (aname, stack, app) in enumerate(jobs, 1):
        pkg = package_for(stack, app, aname)
        root = WORK / f"{stack.key}-{app}-{aname}"
        write_project(root, stack, app, pkg)
        r = Result(aname, stack, app)
        results.append(r)
        print(f"[{n}/{len(jobs)}] aapt2={aname}, {stack.key}, {app}: building"
              f"{' (first build downloads a lot)' if n == 1 else ''}...", flush=True)
        if args.dry_run:
            r.error = "dry run: not built"
            continue
        r.built, r.seconds, r.max_mb, r.error = build(
            root, aapts[aname][0], WORK / "logs" / f"{root.name}.log", args.timeout * 60)
        if r.built:
            print(f"    built in {human_time(r.seconds)}")
            if not args.no_device:
                r.ran, r.screen, r.notes = try_on_device(root, COMPOSE_TEXT if app == "compose" else JAVA_TEXT)
                print(f"    on the device: {r.ran}{'; ' + r.screen if r.screen else ''}")
        else:
            print(f"    failed: {r.error.splitlines()[0] if r.error else '?'}")
            if re.search(r"licen[cs]e", r.error, re.I) and "not been accepted" in r.error:
                r.notes.append("Google asks for a license. Inside Debian run: sdkmanager --licenses "
                               "(read it and answer yourself), then run the probe again.")

    text = report(results, stacks, env, aapts)
    REPORT.write_text(text)
    print("\n" + text)
    print(f"Saved to {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
