## What and why

## How it was tested

- [ ] `bash tests/run-shell-tests.sh`
- [ ] `shellcheck -x setup.sh doctor.sh scripts/*.sh tests/run-shell-tests.sh tests/fakes/adb`
- [ ] `cd devkit && .venv/bin/python -m pytest`
- [ ] On a device (which one?), or marked `TODO(verify-on-device)`
- [ ] CHANGELOG.md updated
