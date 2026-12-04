import os
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from droidforge_devkit import newproject
from droidforge_devkit.config import Config
from droidforge_devkit.kit import DevKit
from droidforge_devkit.project import ProjectError, package_from_gradle
from droidforge_devkit.runner import Result

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"


def no_git(cmd, *, timeout, cwd=None, env=None):
    return Result(127, b"", b"command not found")


def create(cwd, name, **kw):
    return newproject.create(TEMPLATES, name, cwd, no_git, **kw)


@pytest.fixture
def home(tmp_path):
    (tmp_path / "notes.txt").write_text("not empty")
    return tmp_path


def test_new_project_gets_its_own_name_and_id(home):
    p = create(home, "tip-calculator", template="java")
    root = home / "tip-calculator"
    assert p.path == root.resolve() and p.label == "Tip Calculator"
    assert p.package == "com.example.tipcalculator"

    java = root / "app/src/main/java"
    activity = java / "com/example/tipcalculator/MainActivity.java"
    assert activity.read_text().startswith("package com.example.tipcalculator;")
    assert not (java / "com/example/hello").exists()
    gradle = (root / "app/build.gradle.kts").read_text()
    assert 'namespace = "com.example.tipcalculator"' in gradle
    assert 'applicationId = "com.example.tipcalculator"' in gradle
    assert package_from_gradle(root) == "com.example.tipcalculator"
    assert 'rootProject.name = "tip-calculator"' in (root / "settings.gradle.kts").read_text()
    strings = ET.parse(root / "app/src/main/res/values/strings.xml").getroot()
    assert strings.find("string[@name='app_name']").text == "Tip Calculator"

    assert os.access(root / "gradlew", os.X_OK)
    assert (root / "gradle/wrapper/gradle-wrapper.jar").read_bytes() == (
        TEMPLATES / "hello-java/gradle/wrapper/gradle-wrapper.jar").read_bytes()
    agents = (root / "AGENTS.md").read_text()
    assert "com.example.tipcalculator" in agents and "minorApiLevel = 2" in agents
    assert (root / "CLAUDE.md").read_text().strip() == "@AGENTS.md"
    assert "TODO" not in (root / "README.md").read_text()  # the template's own README isn't copied
    assert "build/" in (root / ".gitignore").read_text()
    assert "com.example.hello" not in "".join(
        f.read_text() for f in root.rglob("*") if f.is_file() and f.suffix in newproject.TEXT_SUFFIXES)


def test_empty_folder_becomes_the_project(tmp_path):
    (tmp_path / ".claude").mkdir()  # hidden files don't count
    p = create(tmp_path, "Weather")
    assert p.path == tmp_path.resolve() and (tmp_path / "gradlew").is_file()


def test_names_with_quotes_and_odd_starts(home):
    p = create(home, "Mom's Recipes")
    assert p.package == "com.example.momsrecipes"
    strings = (p.path / "app/src/main/res/values/strings.xml").read_text()
    assert "Mom\\'s Recipes" in strings
    ET.fromstring(strings)  # still valid XML
    assert create(home, "2048").package == "com.example.app2048"
    assert create(home, "new").package == "com.example.appnew"
    with pytest.raises(ProjectError):
        create(home, "!!!")


def test_custom_package_and_folder(home):
    p = create(home, "tip", package="dev.silver.tips", folder="apps/tips")
    assert p.path == (home / "apps/tips").resolve()
    assert (p.path / "app/src/main/kotlin/dev/silver/tips/MainActivity.kt").is_file()
    for bad in ("Tips", "com.example.new", "tips", "com..x", "com.example.tip-calc"):
        with pytest.raises(ProjectError, match="valid app id"):
            create(home, "x", package=bad)


def test_refuses_to_overwrite_or_nest(home):
    create(home, "tip")
    with pytest.raises(ProjectError, match="isn't empty"):
        create(home, "tip")
    with pytest.raises(ProjectError, match="inside the project"):
        create(home / "tip/app", "other")


def test_missing_template(home):
    with pytest.raises(ProjectError, match="setup.sh"):
        newproject.create(home / "nowhere", "tip", home, no_git)


def test_git_saves_the_starting_point(home):
    calls = []

    def git(cmd, *, timeout, cwd=None, env=None):
        calls.append(cmd[:2])
        return Result(0, b"me@example.com\n" if cmd[1:2] == ["config"] else b"")

    p = newproject.create(TEMPLATES, "tip", home, git)
    assert ["git", "commit"] in calls and "Saved this starting point in git" in p.summary()


def test_kit_switches_to_the_new_project(home, runner):
    kit = DevKit(Config(state_dir=home / "state", templates_dir=TEMPLATES, pause=0), runner, cwd=home)
    out = kit.new_project("Tip Calculator")
    assert out.startswith('Created "Tip Calculator"')
    assert kit.project() == (home / "tip-calculator").resolve()


def test_compose_project(home):
    p = create(home, "tip-calculator")  # Compose is the default
    root = p.path
    kotlin = root / "app/src/main/kotlin"
    activity = kotlin / "com/example/tipcalculator/MainActivity.kt"
    assert activity.read_text().startswith("package com.example.tipcalculator\n")
    assert not (kotlin / "com/example/hello").exists()
    assert not (root / "app/src/main/java").exists()
    gradle = (root / "app/build.gradle.kts").read_text()
    assert 'applicationId = "com.example.tipcalculator"' in gradle and "compose = true" in gradle
    assert package_from_gradle(root) == "com.example.tipcalculator"
    assert 'rootProject.name = "tip-calculator"' in (root / "settings.gradle.kts").read_text()
    strings = ET.parse(root / "app/src/main/res/values/strings.xml").getroot()
    assert strings.find("string[@name='app_name']").text == "Tip Calculator"
    assert "testTagsAsResourceId = true" in activity.read_text()
    agents = (root / "AGENTS.md").read_text()
    assert "Jetpack Compose" in agents and "testTag" in agents and "minorApiLevel = 2" in agents
    assert "XML layouts), no libraries" not in agents
    assert "com.example.hello" not in "".join(
        f.read_text() for f in root.rglob("*") if f.is_file() and f.suffix in newproject.TEXT_SUFFIXES)


def test_java_project_notes_have_no_compose_section(home):
    agents = (create(home, "Weather", template="java").path / "AGENTS.md").read_text()
    assert "Testing a Compose app" not in agents and "XML layouts" in agents


def test_unknown_template_and_kotlin_keywords(home):
    with pytest.raises(ProjectError, match="Unknown template"):
        create(home, "x", template="flutter")
    assert create(home, "fun", template="compose").package == "com.example.appfun"
