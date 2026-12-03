import os
import time

import pytest

from droidforge_devkit import gradle

JAVAC_FAIL = """\
> Task :app:compileDebugJavaWithJavac FAILED
{root}/app/src/main/java/com/example/hello/MainActivity.java:12: error: cannot find symbol
        greet();
        ^
  symbol:   method greet()
  location: class MainActivity
{root}/app/src/main/java/com/example/hello/MainActivity.java:15: error: ';' expected
        int x = 1
                 ^
2 errors

FAILURE: Build failed with an exception.

* What went wrong:
Execution failed for task ':app:compileDebugJavaWithJavac'.
> Compilation failed; see the compiler error output for details.

* Try:
> Run with --info option to get more log output.

BUILD FAILED in 9s
"""

KOTLIN_AND_AAPT_FAIL = """\
e: file://{root}/app/src/main/java/com/example/hello/Main.kt:7:5 Unresolved reference: foo
ERROR: {root}/app/src/main/res/layout/activity_main.xml:12: AAPT: error: attribute android:textSizee not found.
e: file://{root}/app/src/main/java/com/example/hello/Main.kt:7:5 Unresolved reference: foo
* What went wrong:
Execution failed for task ':app:processDebugResources'.
> A failure occurred while executing com.android.build.gradle.internal.res.LinkApplicationAndroidResourcesTask$TaskAction
   > Android resource linking failed
* Exception is:
org.gradle.api.tasks.TaskExecutionException: ...
"""


def test_parse_javac_errors_with_details(project):
    errors, wrong = gradle.parse_errors(JAVAC_FAIL.format(root=project), project)
    assert errors == [
        "app/src/main/java/com/example/hello/MainActivity.java:12: cannot find symbol "
        "(symbol: method greet(); location: class MainActivity)",
        "app/src/main/java/com/example/hello/MainActivity.java:15: ';' expected",
    ]
    assert wrong == [
        "Execution failed for task ':app:compileDebugJavaWithJavac'.",
        "> Compilation failed; see the compiler error output for details.",
    ]


def test_parse_kotlin_and_resource_errors_deduplicated(project):
    errors, wrong = gradle.parse_errors(KOTLIN_AND_AAPT_FAIL.format(root=project), project)
    assert errors == [
        "app/src/main/java/com/example/hello/Main.kt:7: Unresolved reference: foo",
        "app/src/main/res/layout/activity_main.xml:12: attribute android:textSizee not found.",
    ]
    assert wrong[-1].strip() == "> Android resource linking failed"
    assert not any("TaskExecutionException" in w for w in wrong)


def test_build_success_reports_apk(project, runner, tmp_path):
    result = gradle.build(project, runner, log_path=tmp_path / "last.log")
    assert result.ok
    assert result.apk.name == "app-debug.apk"
    summary = result.summary(project)
    assert summary.startswith("BUILD SUCCESSFUL")
    assert "APK: app/build/outputs/apk/debug/app-debug.apk" in summary
    assert runner.calls[-1][1:] == ["--console=plain", "assembleDebug"]


def test_build_up_to_date_still_finds_apk(project, runner):
    gradle.build(project, runner)
    apk = project / "app/build/outputs/apk/debug/app-debug.apk"
    old = time.time() - 3600
    os.utime(apk, (old, old))
    runner.gradle_code = 0

    def no_write(cmd, *, timeout, cwd=None, env=None):  # Gradle had nothing to do
        from droidforge_devkit.runner import Result

        return Result(0, b"BUILD SUCCESSFUL in 1s\n")

    assert gradle.build(project, no_write).apk == apk


def test_build_failure_summary_is_short_and_saves_full_log(project, runner, tmp_path):
    runner.gradle_code = 1
    runner.gradle_output = JAVAC_FAIL.format(root=project) + "noise line\n" * 5000
    log = tmp_path / "last-build.log"
    summary = gradle.build(project, runner, log_path=log).summary(project)
    assert summary.startswith("BUILD FAILED")
    assert "2 error(s):" in summary
    assert "MainActivity.java:12" in summary
    assert len(summary.splitlines()) < 20
    assert f"Full log: {log}" in summary
    assert "noise line" in log.read_text()


def test_rejects_odd_task_names(project, runner):
    with pytest.raises(ValueError):
        gradle.build(project, runner, task="assembleDebug; rm -rf /")
