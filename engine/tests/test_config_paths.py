"""Where the engine finds the AI tools, and when it is a test copy (first-run design §6).

conftest's autouse fixture replaces `config.find_program` so no test finds the real tools; these
tests import the real one before that happens, and only ever point it at fake files.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tearsheet import config
from tearsheet.config import find_program as real_find_program


@pytest.fixture(autouse=True)
def no_tearsheet_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith("TEARSHEET_"):
            monkeypatch.delenv(name)


def program(folder: Path, name: str, *, runs: bool = True) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755 if runs else 0o644)
    return path


def test_a_set_path_that_is_there_is_used_over_the_path(tmp_path, monkeypatch):
    chosen = program(tmp_path / "test-tools", "claude")
    program(tmp_path / "on-path", "claude")
    monkeypatch.setenv(config.PATH_ENV, str(tmp_path / "on-path"))
    monkeypatch.setenv(config.CLAUDE_BIN_ENV, str(chosen))
    assert real_find_program("claude") == chosen


def test_a_set_path_that_isnt_there_is_not_found_with_no_look_on_the_path(tmp_path, monkeypatch):
    program(tmp_path / "on-path", "claude")
    program(tmp_path / "on-path", "codex")
    monkeypatch.setenv(config.PATH_ENV, str(tmp_path / "on-path"))
    monkeypatch.setenv(config.CLAUDE_BIN_ENV, str(tmp_path / "test-tools" / "claude"))
    monkeypatch.setenv(config.CODEX_BIN_ENV, str(tmp_path / "test-tools" / "codex"))
    assert real_find_program("claude") is None
    assert real_find_program("codex") is None


def test_a_set_path_that_cant_run_is_not_found(tmp_path, monkeypatch):
    monkeypatch.setenv(config.PATH_ENV, str(tmp_path / "on-path"))
    program(tmp_path / "on-path", "codex")
    stuck = program(tmp_path / "test-tools", "codex", runs=False)
    monkeypatch.setenv(config.CODEX_BIN_ENV, str(stuck))
    assert real_find_program("codex") is None
    # A folder at the path isn't a program either.
    monkeypatch.setenv(config.CODEX_BIN_ENV, str(tmp_path / "test-tools"))
    assert real_find_program("codex") is None


def test_with_no_path_set_each_tool_is_looked_up_on_the_path(tmp_path, monkeypatch):
    found = program(tmp_path / "on-path", "codex")
    monkeypatch.setenv(config.PATH_ENV, str(tmp_path / "on-path"))
    assert real_find_program("codex") == found
    assert real_find_program("claude") is None  # not on that PATH
    # Each tool's own variable decides only for that tool.
    monkeypatch.setenv(config.CLAUDE_BIN_ENV, str(tmp_path / "missing" / "claude"))
    assert real_find_program("codex") == found


def test_test_mode_is_on_only_with_the_test_folder(tmp_path, monkeypatch):
    assert not config.test_mode()
    monkeypatch.setenv(config.CLAUDE_BIN_ENV, str(program(tmp_path / "tools", "claude")))
    monkeypatch.setenv(config.CODEX_BIN_ENV, str(program(tmp_path / "tools", "codex")))
    monkeypatch.setenv(config.KEYCHAIN_SERVICE_ENV, "Tearsheet-test")
    assert not config.test_mode()  # program paths and a test Keychain alone don't turn it on
    assert config.test_state() == {}
    monkeypatch.setenv(config.TEST_TOOLS_ENV, str(tmp_path))
    assert config.test_mode()


def test_the_state_file_is_read_one_key_a_line(tmp_path, monkeypatch):
    monkeypatch.setenv(config.TEST_TOOLS_ENV, str(tmp_path))
    assert config.test_state() == {}  # no file yet
    (tmp_path / "state").write_text("claude=signed_in\n\ncodex = api_key\nnot a line\ncheck=fail\n")
    assert config.test_state() == {"claude": "signed_in", "codex": "api_key", "check": "fail"}


# --- the backup folder stays in the home folder (security audit) ------------------------------


def test_the_backup_folder_must_be_inside_the_home_folder(tmp_path, monkeypatch, database):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(config, "home_folder", lambda: home)
    settings = config.Settings(database.conn)
    assert settings.set("backup_dir", str(home / "Backups")) == str(home / "Backups")
    for outside in ("/etc", "/tmp/x", str(home), str(home / ".." / "elsewhere"), str(tmp_path)):
        with pytest.raises(ValueError, match="inside your home folder"):
            settings.set("backup_dir", outside)
    # A folder saved before the rule falls back to the default when read.
    settings.set_internal("backup_dir", "/Volumes/Shared/backups")
    assert config.backup_folder(settings) == config.DEFAULT_BACKUP_DIR
    settings.set_internal("backup_dir", str(home / "Backups"))
    assert config.backup_folder(settings) == home / "Backups"


def test_an_old_folder_others_could_read_becomes_private(tmp_path, capsys):
    """Folders from before 30 Dec 2026 were made 755 with 644 files (security review)."""
    import stat

    from tearsheet.db import open_database
    from tests.test_protocol import Harness

    def mode(path) -> str:
        return f"{stat.S_IMODE(path.stat().st_mode):o}"

    data = tmp_path / "data"
    database = open_database(data / "tearsheet.sqlite")
    keep_open = database.conn.execute("SELECT 1")  # so -wal and -shm are there
    with database.conn:
        database.conn.execute("CREATE TABLE mine (x)")
    logs = data / "logs"
    (data / "raw").mkdir()
    logs.mkdir()
    for name in ("engine.log", "engine.log.1", "setup.log"):
        (logs / name).write_text("a line\n")
    (logs / "ai-signals").mkdir()
    (data / "install-switch.json").write_text("{}")
    outside = tmp_path / "outside.txt"
    outside.write_text("not Tearsheet's")
    (logs / "link").symlink_to(outside)
    folders = [data, data / "raw", logs, logs / "ai-signals"]
    files = [data / f"tearsheet.sqlite{s}" for s in ("", "-wal", "-shm")]
    files += [data / "install-switch.json", *(p for p in logs.glob("*.log*"))]
    for folder in folders:
        folder.chmod(0o755)
    for file in [*files, outside]:
        file.chmod(0o644)

    h = Harness(tmp_path)  # the engine opens the folder
    with capsys.disabled():
        print()
        for path in [*folders, *files]:
            print(f"  {mode(path)}  {path.relative_to(tmp_path)}")

    assert {mode(p) for p in folders} == {"700"}
    assert {mode(p) for p in files} == {"600"}
    assert mode(outside) == "644"  # a link is never followed
    assert keep_open.fetchone()[0] == 1
    h.server.close()
    database.close()


def test_a_new_folder_is_private_from_the_start(tmp_path):
    from tearsheet.db import open_database

    paths = config.Paths(tmp_path / "new").ensure()
    database = open_database(paths.db)
    assert paths.data_dir.stat().st_mode & 0o777 == 0o700
    for path in paths.data_dir.glob("tearsheet.sqlite*"):
        assert path.stat().st_mode & 0o777 == 0o600, path.name
    database.close()


def test_making_private_keeps_a_files_own_run_permission_and_follows_a_moved_folder(tmp_path):
    import stat

    real = tmp_path / "other disk"
    real.mkdir()
    script = real / "mine.sh"
    script.write_text("#!/bin/sh")
    script.chmod(0o755)
    real.chmod(0o755)
    link = tmp_path / "data"
    link.symlink_to(real)
    config.Paths(link).ensure()
    assert stat.S_IMODE(script.stat().st_mode) == 0o700
    assert stat.S_IMODE(real.stat().st_mode) == 0o700
