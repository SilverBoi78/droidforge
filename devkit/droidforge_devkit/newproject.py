"""Starting a new app: `droidforge-devkit new NAME` and the `new_project` tool.

A new project is a copy of a template (known to build on ARM with the SDK setup.sh
installed): templates/compose-kotlin (Kotlin, Jetpack Compose; the default) or
templates/hello-java (Java, XML layouts). It gets its own name and app id, plus notes for the coding
agent (AGENTS.md, CLAUDE.md) about what this on-device setup can and can't do.
Each app gets its own id, so apps don't replace each other on the device.
"""

from __future__ import annotations

import keyword
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .project import ProjectError, find_project
from .runner import Runner

TEMPLATES = {"java": "hello-java", "compose": "compose-kotlin"}
DEFAULT_TEMPLATE = "compose"  # verified on the Tab S9 (2026-12-04); Java with --java
TEMPLATE_PACKAGE = "com.example.hello"
TEXT_SUFFIXES = {".gradle", ".kts", ".java", ".kt", ".xml", ".properties"}
PACKAGE_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
JAVA_KEYWORDS = set(keyword.kwlist) | {
    "abstract", "boolean", "byte", "case", "catch", "char", "const", "default", "do", "double",
    "enum", "extends", "final", "float", "goto", "implements", "instanceof", "int", "interface",
    "long", "native", "new", "package", "private", "protected", "public", "short", "static",
    "super", "switch", "synchronized", "this", "throw", "throws", "transient", "void", "volatile",
    # Kotlin's hard keywords can't be package names either.
    "as", "fun", "in", "is", "null", "object", "typealias", "typeof", "val", "var", "when",
}

GITIGNORE = """\
build/
.gradle/
.kotlin/
local.properties
.idea/
*.iml
"""

AGENTS_MD = """\
# {label}

An Android app built and tested **on this Android device** with droidforge
(Termux + Debian on ARM64). There's no emulator and no Android Studio: the device
itself is the test phone. App id: `{package}`.

## Build and test

Use droidforge's tools (MCP server `droidforge`):
build → install → launch → screenshot / ui_tree / tap / type_text → logs → fix → repeat.
Test the app like a person would: tap through it and check the screen, not only the build.
Without MCP, the same as commands: `droidforge-devkit build`, `install`, `launch`,
`screenshot shot.png`, `ui`, `tap --text ...`, `type ...`, `logs`.

## Limits of this setup (keep to these unless the user asks otherwise)

- Installed Android SDK: platform 37.2 (Android 17) and build-tools 36.0.0. Keep
  `compileSdk {{ version = release(37) {{ minorApiLevel = 2 }} }}` and `targetSdk = 37` in
  `app/build.gradle.kts`. Other SDK versions aren't installed.
- Keep Android Gradle Plugin 9.5.3 and the Gradle wrapper (9.9.3). Don't regenerate or
  replace the wrapper files.
- AGP 9 has Kotlin built in. Don't add the `org.jetbrains.kotlin.android` plugin. For
  Jetpack Compose, add the `org.jetbrains.kotlin.plugin.compose` plugin (Kotlin 2.5.0) and
  `buildFeatures {{ compose = true }}`. Compose BOM 2026.12.00 with activity-compose 1.13.0
  was tested with this setup.
- `aapt2` is Termux's ARM build, set in `~/.gradle/gradle.properties`. Don't set
  `android.aapt2FromMavenOverride` in this project; Google's own aapt2 only runs on x86.
- Apps targeting Android 15+ are drawn edge to edge, behind the status and navigation bars.
  Keep content clear of them: the template's root layout uses `android:fitsSystemWindows="true"`
  (Compose: `Scaffold` or `Modifier.safeDrawingPadding()`).
- On tablets, Android 16+ ignores orientation locks for apps that target it, so layouts
  must work in any size and orientation, including split screen.
- Libraries (AndroidX, Material Components) are fine. The first build after adding one
  downloads it, which needs internet.
- The first build takes a few minutes; later builds are much faster.
- Keep the app id `{package}` so this app doesn't replace another one on the device.
{template_notes}"""

JAVA_NOTES = """
## Starting point

Java, classic Views (XML layouts), no libraries: one screen, `MainActivity`, with
`res/layout/activity_main.xml`. Change anything you need.
"""

COMPOSE_NOTES = """
## Starting point

Kotlin and Jetpack Compose with Material 3: one screen, `HelloScreen` in
`app/src/main/kotlin/.../MainActivity.kt`, with a light/dark theme (`AppTheme`, using the
wallpaper's colors on Android 12+). Change anything you need.

- Compose libraries come from the BOM in `app/build.gradle.kts` (2026.12.00); add Compose
  libraries without a version. Other AndroidX libraries need their own version.
- `gradle.properties` compiles Kotlin inside Gradle's process
  (`kotlin.compiler.execution.strategy=in-process`) to save memory. Keep it.

## Testing a Compose app with droidforge

- `ui_tree` shows Compose texts, content descriptions and clickable elements, and
  `tap(text=...)` works on them, like with classic Views.
- The root of the screen sets `testTagsAsResourceId = true`, so `Modifier.testTag("name")`
  shows up as `id=name` in `ui_tree`, and `tap(text="name")` finds it. Give buttons and
  fields that have no unique text a test tag; keep that `semantics` modifier on the root of
  every screen (each new `Scaffold` or top-level layout).
- Icons and images need a `contentDescription` to be found (and for accessibility).
- Text fields: tap the field first, then `type_text`.
- Animations (ripples, screen transitions) take a moment. If the screen looks unchanged right
  after a tap, check `ui_tree` again before deciding something is broken.
"""

CLAUDE_MD = """\
@AGENTS.md
"""

README_MD = """\
# {label}

An Android app, made on an Android device with [droidforge](https://github.com/SilverBoi78/droidforge).

```sh
droidforge-devkit build && droidforge-devkit install && droidforge-devkit launch
```
"""


@dataclass
class NewProject:
    path: Path
    label: str
    package: str
    notes: list[str]

    def summary(self) -> str:
        lines = [f'Created "{self.label}" in {self.path} (app id {self.package}).', *self.notes]
        return "\n".join(lines)


def slug_for(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    if not slug:
        raise ProjectError("Give the app a name with at least one letter or digit, e.g. tip-calculator.")
    return slug


def label_for(name: str) -> str:
    """What the home screen shows: "tip-calculator" → "Tip Calculator"; "Mom's Recipes" stays."""
    name = " ".join(name.split())
    if name == slug_for(name):
        return " ".join(w.capitalize() for w in name.split("-"))
    return name[:50]


def package_for(slug: str) -> str:
    part = re.sub(r"[^a-z0-9]", "", slug)
    if not part or part[0].isdigit() or part in JAVA_KEYWORDS:
        part = "app" + part
    return f"com.example.{part}"


def check_package(package: str) -> str:
    package = package.strip()
    if not PACKAGE_RE.match(package) or any(p in JAVA_KEYWORDS for p in package.split(".")):
        raise ProjectError(
            f"{package!r} isn't a valid app id. Use lowercase words separated by dots, "
            "like com.yourname.tipcalculator."
        )
    return package


def android_string(text: str) -> str:
    """Escape text for res/values/strings.xml."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = text.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"')
    return "\\" + text if text[:1] in ("@", "?") else text


def _is_empty(folder: Path) -> bool:
    """No files except hidden ones (.git, .claude, ...)."""
    return not any(not p.name.startswith(".") for p in folder.iterdir())


def target_folder(cwd: Path, slug: str, folder: str | None) -> Path:
    if folder:
        target = Path(folder).expanduser()
        target = target if target.is_absolute() else cwd / target
    else:
        try:
            existing = find_project(cwd)
        except ProjectError:
            existing = None
        if existing:
            raise ProjectError(
                f"You're inside the project {existing}. To start another app, run this from your "
                "home folder (cd ~), or give a folder."
            )
        # An empty folder becomes the project; otherwise a new folder named after the app.
        target = cwd if cwd.is_dir() and _is_empty(cwd) else cwd / slug
    if target.exists() and (not target.is_dir() or not _is_empty(target)):
        raise ProjectError(f"{target} already exists and isn't empty. Pick another name or folder.")
    return target.resolve()


def create(
    templates_dir: Path,
    name: str,
    cwd: Path,
    runner: Runner,
    package: str | None = None,
    folder: str | None = None,
    template: str | None = None,
) -> NewProject:
    kind = (template or DEFAULT_TEMPLATE).strip().lower()
    if kind not in TEMPLATES:
        raise ProjectError(f"Unknown template {template!r}. Use one of: {', '.join(TEMPLATES)}.")
    template_dir = templates_dir / TEMPLATES[kind]
    if not (template_dir / "gradlew").is_file():
        raise ProjectError(
            f"The app template isn't at {template_dir}. Ask the user to run `bash setup.sh` again in Termux."
        )
    slug = slug_for(name)
    label = label_for(name)
    package = check_package(package) if package else package_for(slug)
    target = target_folder(cwd, slug, folder)

    shutil.copytree(template_dir, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("README.md"))

    # Sources live in folders named after the package (src/main/java or src/main/kotlin).
    for lang in ("java", "kotlin"):
        src = target / "app/src/main" / lang
        old_dir = src / TEMPLATE_PACKAGE.replace(".", "/")
        new_dir = src / package.replace(".", "/")
        if old_dir == new_dir or not old_dir.is_dir():
            continue
        new_dir.parent.mkdir(parents=True, exist_ok=True)
        old_dir.rename(new_dir)
        for parent in old_dir.parents:  # remove the now empty com/example/...
            if parent == src or any(parent.iterdir()):
                break
            parent.rmdir()

    for path in target.rglob("*"):
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            text = path.read_text()
            new = text.replace(TEMPLATE_PACKAGE, package)
            if path.name in ("settings.gradle", "settings.gradle.kts"):
                new = re.sub(r'rootProject\.name = ".*"', f'rootProject.name = "{slug}"', new)
            if path.name == "strings.xml":
                new = re.sub(r'<string name="app_name">.*?</string>',
                             f'<string name="app_name">{android_string(label)}</string>', new)
            if new != text:
                path.write_text(new)

    notes_md = COMPOSE_NOTES if kind == "compose" else JAVA_NOTES
    (target / "AGENTS.md").write_text(AGENTS_MD.format(label=label, package=package, template_notes=notes_md))
    (target / "CLAUDE.md").write_text(CLAUDE_MD)
    (target / "README.md").write_text(README_MD.format(label=label))
    (target / ".gitignore").write_text(GITIGNORE)

    notes = []
    if not (target / ".git").exists() and runner(["git", "init", "-q"], timeout=30, cwd=str(target)).ok:
        email = runner(["git", "config", "user.email"], timeout=10, cwd=str(target))
        if email.ok and email.text.strip():
            runner(["git", "add", "-A"], timeout=30, cwd=str(target))
            runner(["git", "commit", "-q", "-m", "New app from the droidforge template"],
                   timeout=30, cwd=str(target))
            notes.append("Saved this starting point in git, so changes can be undone.")
        else:
            notes.append("Started a git repository (nothing saved yet: git has no name/email set).")
    return NewProject(target, label, package, notes)
