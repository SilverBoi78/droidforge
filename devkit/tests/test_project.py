import pytest

from droidforge_devkit.project import (
    ProjectError,
    check_apk_in_project,
    find_project,
    newest_apk,
    package_from_gradle,
    parse_badging,
)


def test_find_project_walks_up(project):
    assert find_project(project / "app/src/main") == project


def test_find_project_explains_when_missing(tmp_path):
    with pytest.raises(ProjectError, match="No Android project"):
        find_project(tmp_path)


def test_newest_apk_needs_a_build(project):
    with pytest.raises(ProjectError, match="build"):
        newest_apk(project)


def test_only_apks_inside_the_project(project, tmp_path):
    outside = tmp_path / "evil.apk"
    outside.write_bytes(b"x")
    with pytest.raises(ProjectError, match="only APKs inside"):
        check_apk_in_project(outside, project)


def test_parse_badging():
    info = parse_badging(
        "package: name='com.example.tip' versionCode='3' versionName='1.2'\n"
        "sdkVersion:'26'\n"
        "launchable-activity: name='com.example.tip.MainActivity'  label='Tip' icon=''\n"
    )
    assert (info.package, info.activity) == ("com.example.tip", "com.example.tip.MainActivity")
    assert parse_badging("ERROR: dump failed") is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("defaultConfig {\n applicationId \"com.a.groovy\"\n}", "com.a.groovy"),
        ('defaultConfig {\n applicationId = "com.b.kts"\n}', "com.b.kts"),
        ("android {\n namespace 'com.c.ns'\n}", "com.c.ns"),
    ],
)
def test_package_from_gradle(project, text, expected):
    (project / "app/build.gradle").write_text(text)
    assert package_from_gradle(project) == expected
