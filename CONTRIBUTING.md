# Contributing to droidforge

Thanks for helping! droidforge is young, and the most useful help right now is **trying it on
your device** and telling us what happened.

## Reporting a device (it worked, or it didn't)

1. Run `bash doctor.sh` in Termux.
2. Run `bash scripts/termux-setup.sh report`. It removes local IP addresses and device IDs.
3. Open a [device report](https://github.com/SilverBoi78/droidforge/issues/new?template=device_report.yml)
   and paste both outputs.

Reports from phones, and from brands other than Samsung, are especially welcome.

## Reporting a bug

Open a [bug report](https://github.com/SilverBoi78/droidforge/issues/new?template=bug_report.yml).
Say what you did, what you expected, and what happened, and include the doctor's output.
For security problems, see [SECURITY.md](SECURITY.md) instead.

## Working on the code

You don't need an Android device to work on most of droidforge. The tests use a fake device,
a fake `adb`, a fake Gradle and a fake Debian.

```sh
# Setup scripts (bash): syntax, helpers, ADB logic, doctor
bash tests/run-shell-tests.sh
shellcheck -x setup.sh doctor.sh scripts/*.sh tests/run-shell-tests.sh tests/fakes/adb

# Dev kit (Python MCP server)
cd devkit
python3 -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/python -m pytest
```

GitHub Actions runs all three on every push and pull request.

Where things are: [docs/PLAN.md](docs/PLAN.md) explains the design and keeps a log of the
decisions. §5 there maps the repo.

### Ground rules

- **Plain language.** Many users have never done Android development. Every message says what
  happened and what to do next, without jargon. Errors in the dev kit are written for the coding
  agent, so they say exactly what to ask the user.
- **Pinned versions live in one place:** [scripts/versions.env](scripts/versions.env). Don't
  hard-code versions elsewhere. The shell tests check that the templates agree with it. A
  weekly GitHub Actions job (`tools/check_versions.py`) opens an issue labelled `versions` when
  something newer comes out. Upgrade only after `bash tools/sdk-probe.sh` passes on a device;
  the issue lists the steps.
- **Official sources only:** Termux, Debian, Google (`dl.google.com`), Gradle, PyPI, Anthropic.
  Verify checksums where they're published.
- **Never accept the Android SDK license for the user** (no `yes |`).
- **Setup steps must be safe to re-run.** Check first, skip what's done, keep backups of files
  you change.
- **The dev kit stays narrow.** It acts only on the current project's app. No "run any adb
  command" tool.
- **Mark anything not yet tested on a real device** with `TODO(verify-on-device)` and a short
  note on what to check.
- **No secrets or personal data** in commits: no ADB keys, IP addresses, device serials or
  personal paths. Screenshots go in `docs/images/`, scaled down, with metadata removed
  (`magick in.jpg -strip -resize 1600x out.jpg`).

### Pull requests

- Keep each one focused, and explain *why* as well as what.
- Add or update tests. Run the three commands above before pushing.
- If you changed something that only a device can confirm, say what you tested and on which
  device. Or say that it's untested, and leave a `TODO(verify-on-device)` marker.
- Add a line to [CHANGELOG.md](CHANGELOG.md) under "Unreleased".

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
