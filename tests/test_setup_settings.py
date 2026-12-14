import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Protocol

import pytest
import setup_settings
from conftest import (
    ROOT,
    json_at,
    without_session_variables,
)
from json_values import JsonObject, JsonValue

HOOKS = ROOT / "hooks"
ENABLED_PLUGINS = {
    "chosen-on@elsewhere": True,
    "chosen-off@elsewhere": False,
}


class ConfigureSettings(Protocol):
    def __call__(
        self, check: bool = True, **extra_environment: str
    ) -> subprocess.CompletedProcess[bytes]: ...


def unshimmed_uv() -> str:
    directories = os.environ["PATH"].split(os.pathsep)
    unshimmed = [
        directory for directory in directories if not directory.endswith("shims")
    ]
    uv = shutil.which("uv", path=os.pathsep.join(unshimmed))
    if uv is None:
        pytest.skip("needs uv")
    return uv


@pytest.fixture(scope="module")
def uv_environment() -> tuple[str, dict[str, str]]:
    uv = unshimmed_uv()
    cache_dir = subprocess.run(
        [uv, "cache", "dir"], capture_output=True, text=True, check=True, timeout=30
    ).stdout.strip()
    environment = {**without_session_variables(os.environ), "UV_CACHE_DIR": cache_dir}
    probe = subprocess.run(
        [
            uv,
            "run",
            "--no-project",
            "--with",
            "tomli-w",
            "python",
            "-c",
            "import tomli_w",
        ],
        env=environment,
        capture_output=True,
        check=False,
        timeout=120,
    )
    if probe.returncode != 0:
        pytest.skip("cannot fetch tomli-w")
    return uv, environment


@pytest.fixture
def configure_settings(
    home: Path, uv_environment: tuple[str, dict[str, str]]
) -> ConfigureSettings:
    uv, environment = uv_environment

    def configure(
        check: bool = True, **extra_environment: str
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [uv, "run", "--script", HOOKS / "setup_settings.py"],
            env={
                **environment,
                "HOME": str(home),
                "PATH": "/usr/bin:/bin",
                **extra_environment,
            },
            capture_output=True,
            check=check,
            timeout=120,
        )

    return configure


def written_setting(home: Path, *keys: str) -> JsonValue:
    settings = json.loads((home / ".claude" / "settings.json").read_text())
    return json_at(settings, *keys)


def write_json(path: Path, value: JsonValue) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def test_second_run_writes_nothing(
    configure_settings: ConfigureSettings, home: Path
) -> None:
    settings_path = home / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text(json.dumps({"enabledPlugins": ENABLED_PLUGINS}))
    configure_settings()
    first_write = settings_path.stat().st_mtime_ns
    configure_settings()
    assert settings_path.stat().st_mtime_ns == first_write
    enabled = json.loads(settings_path.read_text())["enabledPlugins"]
    assert enabled.items() >= ENABLED_PLUGINS.items()


@pytest.mark.parametrize(
    "stored", ["{not json", "[]", json.dumps({"enabledPlugins": [1]})]
)
def test_malformed_settings_fail_the_hook_once_and_stay_untouched(
    configure_settings: ConfigureSettings, home: Path, stored: str
) -> None:
    settings_path = home / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text(stored)
    result = configure_settings(check=False)
    assert result.returncode == 1
    assert result.stderr.count(b"Traceback") == 1
    assert settings_path.read_text() == stored


@pytest.mark.parametrize(
    "settings",
    [
        {"permissions": ["Bash"]},
        {"permissions": {"allow": "Bash"}},
        {"permissions": {"deny": "Bash"}},
        {"permissions": {"additionalDirectories": "/srv"}},
        {"skillOverrides": "x"},
        {"enabledPlugins": 1},
        {"extraKnownMarketplaces": []},
        {"extraKnownMarketplaces": {"misticos": "x"}},
        {"env": ["A=1"]},
    ],
)
def test_malformed_claude_settings_stay_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: JsonObject
) -> None:
    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(setup_settings, "CLAUDE_SETTINGS", settings_path)
    stored = json.dumps(settings)
    settings_path.write_text(stored)
    with pytest.raises(TypeError):
        setup_settings.configure_claude_settings()
    assert settings_path.read_text() == stored


@pytest.mark.parametrize(
    "settings",
    [
        {"permissions": None},
        {"permissions": {"allow": None}},
        {"permissions": {"deny": None}},
        {"permissions": {"additionalDirectories": None}},
        {"skillOverrides": None},
        {"enabledPlugins": None},
        {"extraKnownMarketplaces": None},
        {"env": None},
    ],
)
def test_null_claude_settings_count_as_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: JsonObject
) -> None:
    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(setup_settings, "CLAUDE_SETTINGS", settings_path)
    settings_path.write_text(json.dumps(settings))
    setup_settings.configure_claude_settings()
    written = json.loads(settings_path.read_text())
    assert written["permissions"]["allow"] == list(setup_settings.ALLOWED_TOOLS)
    assert written["permissions"]["deny"] == list(setup_settings.DENIED_TOOLS)
    assert written["permissions"]["additionalDirectories"] == list(
        setup_settings.ADDITIONAL_DIRECTORIES
    )


def test_own_additional_directories_are_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(setup_settings, "CLAUDE_SETTINGS", settings_path)
    settings_path.write_text(
        json.dumps({"permissions": {"additionalDirectories": ["/srv"]}})
    )
    setup_settings.configure_claude_settings()
    written = json.loads(settings_path.read_text())
    assert written["permissions"]["additionalDirectories"] == [
        "/srv",
        *setup_settings.ADDITIONAL_DIRECTORIES,
    ]


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({}, {"source": setup_settings.OWN_MARKETPLACE_SOURCE, "autoUpdate": True}),
        (
            {"misticos": {"source": {"source": "directory", "path": "/src"}}},
            {"source": {"source": "directory", "path": "/src"}, "autoUpdate": True},
        ),
        (
            {
                "misticos": {
                    "source": setup_settings.OWN_MARKETPLACE_SOURCE,
                    "autoUpdate": False,
                }
            },
            {"source": setup_settings.OWN_MARKETPLACE_SOURCE, "autoUpdate": False},
        ),
    ],
)
def test_own_marketplace_auto_updates_unless_turned_off(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: JsonObject,
    expected: JsonObject,
) -> None:
    other = {"source": {"source": "github", "repo": "example/plugins"}}
    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(setup_settings, "CLAUDE_SETTINGS", settings_path)
    settings_path.write_text(
        json.dumps({"extraKnownMarketplaces": {**settings, "elsewhere": other}})
    )
    setup_settings.configure_claude_settings()
    marketplaces = json.loads(settings_path.read_text())["extraKnownMarketplaces"]
    assert marketplaces == {"misticos": expected, "elsewhere": other}


def test_fixed_settings_are_applied(
    configure_settings: ConfigureSettings, home: Path
) -> None:
    configure_settings()
    assert written_setting(home, "attribution") is False
    assert written_setting(home, "includeGitInstructions") is False
    assert written_setting(home, "autoMemoryEnabled") is False
    assert written_setting(home, "feedbackDrafts") == "off"
    assert written_setting(home, "awaySummaryEnabled") is False
    assert written_setting(home, "enableArtifact") is False
    permissions = written_setting(home, "permissions")
    assert isinstance(permissions, dict)
    assert permissions["blockReadsOutsideWorkingDirectories"] is False
    assert permissions["blockWritesOutsideWorkingDirectories"] is False


def test_cloud_sessions_get_the_auto_mode_rules(
    configure_settings: ConfigureSettings, home: Path
) -> None:
    write_json(
        home / ".claude" / "settings.json",
        {"autoMode": {"allow": ["Old"], "classifyAllShell": True}},
    )
    configure_settings(CLAUDE_CODE_REMOTE="true")
    assert written_setting(home, "autoMode") == {
        **setup_settings.CLOUD_AUTO_MODE,
        "classifyAllShell": True,
    }


def test_local_sessions_keep_their_auto_mode_rules(
    configure_settings: ConfigureSettings, home: Path
) -> None:
    write_json(home / ".claude" / "settings.json", {"autoMode": {"allow": ["Own"]}})
    configure_settings()
    assert written_setting(home, "autoMode") == {"allow": ["Own"]}
