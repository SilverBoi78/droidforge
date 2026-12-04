"""Compare droidforge's pinned versions (scripts/versions.env) with the newest stable releases.

    python3 tools/check_versions.py                  # print a report
    python3 tools/check_versions.py --markdown F.md  # also write it as Markdown (the GitHub issue)

Exit code: 0 = droidforge is current, 10 = something newer exists, 1 = couldn't check.

GitHub Actions runs it every week (.github/workflows/versions.yml) and keeps one issue up to
date. Nothing is upgraded automatically: a new SDK or Android Gradle Plugin can need a newer
ARM aapt2 than Termux has, so every bump is tried on a device first (tools/sdk-probe.sh).
Standard library only.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import latest_versions as lv  # noqa: E402

VERSIONS_ENV = Path(__file__).resolve().parent.parent / "scripts/versions.env"
MARKER = "<!-- droidforge-version-check -->"


@dataclass
class Row:
    name: str
    pinned: str
    newest: str | None  # None: couldn't look it up

    @property
    def newer(self) -> bool:
        return bool(self.newest) and lv.vkey(self.newest) > lv.vkey(self.pinned)


def pinned_platform(env: dict[str, str]) -> str:
    minor = int(env.get("COMPILE_SDK_MINOR") or 0)
    return f"{env['COMPILE_SDK']}.{minor}" if minor else env["COMPILE_SDK"]


def compare(env: dict[str, str], get: lv.Fetch = lv.fetch) -> list[Row]:
    def safe(f):
        try:
            return f()
        except Exception as e:  # one failed lookup shouldn't hide the others
            print(f"  (lookup failed: {e})", file=sys.stderr)
            return None

    sdk = safe(lambda: lv.sdk_packages(get)) or {}
    agp = safe(lambda: lv.agp(get))
    gradle = safe(lambda: lv.gradle(get))
    boms = safe(lambda: lv.compose_boms(get)) or []
    activity = safe(lambda: lv.newest(lv.maven_versions(lv.GOOGLE_MAVEN, "androidx.activity",
                                                         "activity-compose", get)))
    tools = safe(lambda: lv.agp_default_build_tools(agp, get)) if agp else None
    return [
        Row("Android SDK platform", pinned_platform(env), sdk.get("platform")),
        Row("Android Gradle Plugin", env["ANDROID_GRADLE_PLUGIN_VERSION"], agp),
        Row("Gradle", env["GRADLE_VERSION"], gradle["version"] if gradle else None),
        Row("Build tools (the newest AGP's default)", env["BUILD_TOOLS_VERSION"], tools),
        Row("Kotlin", env["KOTLIN_VERSION"], safe(lambda: lv.kotlin(get))),
        Row("Compose BOM", env["COMPOSE_BOM_VERSION"], boms[0] if boms else None),
        Row("activity-compose", env["ACTIVITY_COMPOSE_VERSION"], activity),
    ]


def text_report(rows: list[Row]) -> str:
    width = max(len(r.name) for r in rows)
    lines = [f"{'':{width}}  {'droidforge':12} newest"]
    for r in rows:
        mark = "  <- newer" if r.newer else ("  (couldn't check)" if not r.newest else "")
        lines.append(f"{r.name:{width}}  {r.pinned:12} {r.newest or '?'}{mark}")
    return "\n".join(lines)


def markdown_report(rows: list[Row], today: str) -> str:
    repo = os.environ.get("GITHUB_REPOSITORY")  # set in GitHub Actions
    link = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/blob/HEAD/scripts/versions.env"
            if repo else "scripts/versions.env")
    out = [MARKER, f"Newer stable versions than droidforge's pins in "
           f"[`scripts/versions.env`]({link}). Checked {today}.", "",
           "| | droidforge | Newest stable |", "|---|---|---|"]
    for r in rows:
        newest = f"**{r.newest}** ⬆️" if r.newer else (r.newest or "couldn't check")
        out.append(f"| {r.name} | {r.pinned} | {newest} |")
    out += ["", "### How to upgrade", "",
            "Nothing upgrades by itself. A new SDK or Android Gradle Plugin can need a newer ARM "
            "`aapt2` than Termux has, so try it on a device first.", "",
            "1. On an ARM64 device with droidforge, in Termux: `bash tools/sdk-probe.sh`. It builds "
            "Java and Compose apps with the newest versions and with droidforge's pins, and opens them.",
            "2. If the newest stack passes, update `scripts/versions.env`, both templates and the "
            "agent notes in `devkit/droidforge_devkit/newproject.py`. `bash tests/run-shell-tests.sh` "
            "lists every place that disagrees with `versions.env`.",
            "3. For a new Gradle, make the wrapper files with that Gradle (`gradle wrapper "
            "--gradle-version X --gradle-distribution-sha256-sum ...`) and copy them into both templates.",
            "4. For a new AGP, check its default build tools (the table above) and update "
            "`SDK_PACKAGES`.",
            "5. On the device: `bash setup.sh`, `bash doctor.sh`, then build a new app of each kind.",
            "", "This issue is updated every week and closed when droidforge catches up."]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--markdown", metavar="FILE", help="also write the report as Markdown")
    ap.add_argument("--versions-env", default=str(VERSIONS_ENV), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    rows = compare(lv.read_env(Path(args.versions_env)))
    print(text_report(rows))
    if args.markdown:
        Path(args.markdown).write_text(markdown_report(rows, time.strftime("%Y-%m-%d")))
    if all(r.newest is None for r in rows):
        print("Couldn't look up any versions. Check the internet connection.", file=sys.stderr)
        return 1
    return 10 if any(r.newer for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
