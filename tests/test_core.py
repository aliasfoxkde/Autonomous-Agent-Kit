"""Unit tests for aak.core: processes, git, globs, hashing, json, state dir."""

import hashlib
import json

import pytest

from aak import core


def test_sh_runs_command_and_captures_output(tmp_path):
    code, out = core.sh("echo hello", cwd=tmp_path)
    assert code == 0
    assert "hello" in out


def test_sh_captures_stderr_with_stdout(tmp_path):
    code, out = core.sh("echo oops >&2", cwd=tmp_path)
    assert code == 0
    assert "oops" in out


def test_sh_returns_nonzero_exit_code(tmp_path):
    code, _ = core.sh("exit 3", cwd=tmp_path)
    assert code == 3


def test_sh_timeout_returns_124(tmp_path):
    code, out = core.sh("sleep 5", cwd=tmp_path, timeout=1)
    assert code == 124
    assert "TIMEOUT" in out


def test_git_returns_stdout(git_project):
    out = core.git(git_project, "rev-parse", "--is-inside-work-tree")
    assert out.strip() == "true"


def test_git_raises_on_failure(git_project):
    with pytest.raises(RuntimeError):
        core.git(git_project, "rev-parse", "--verify", "no-such-ref")


def test_glob_regex_star_does_not_cross_slash():
    rx = core.glob_regex("src/*.py")
    assert rx.match("src/a.py")
    assert not rx.match("src/deep/a.py")


def test_glob_regex_double_star_crosses_slash():
    rx = core.glob_regex("src/**/*.py")
    assert rx.match("src/a.py")
    assert rx.match("src/deep/a.py")


def test_glob_regex_question_mark_is_one_char():
    rx = core.glob_regex("a?c")
    assert rx.match("abc")
    assert not rx.match("ac")
    assert not rx.match("abbc")


def test_glob_regex_escapes_dots():
    rx = core.glob_regex("a.py")
    assert rx.match("a.py")
    assert not rx.match("apy")


def test_matches_any_pattern():
    assert core.matches("src/a.py", ["docs/*.md", "src/*.py"])
    assert not core.matches("src/a.ts", ["src/*.py"])


def test_digest_of_file(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("data", encoding="utf-8")
    assert core.digest(f) == hashlib.sha256(b"data").hexdigest()


def test_digest_of_missing_file_returns_none(tmp_path):
    assert core.digest(tmp_path / "ghost.txt") is None


def test_read_json_existing(tmp_path):
    f = tmp_path / "x.json"
    f.write_text(json.dumps({"a": 1}), encoding="utf-8")
    assert core.read_json(f, default={}) == {"a": 1}


def test_read_json_missing_returns_default(tmp_path):
    assert core.read_json(tmp_path / "ghost.json", default={"d": 2}) == {"d": 2}


def test_write_json_creates_parents_and_content(tmp_path):
    f = tmp_path / "nested" / "dir" / "x.json"
    core.write_json(f, {"a": 1})
    assert json.loads(f.read_text(encoding="utf-8")) == {"a": 1}


def test_write_json_leaves_no_tmp_file(tmp_path):
    f = tmp_path / "x.json"
    core.write_json(f, {"a": 1})
    assert not (tmp_path / "x.tmp").exists()


def test_state_dir_is_stable_and_hash_suffixed(project):
    d1 = core.state_dir(project)
    d2 = core.state_dir(project)
    assert d1 == d2
    # The state dir name embeds the project name and a 10-char hash suffix.
    assert d1.name.startswith(project.name)
    assert len(d1.name.split("-", 1)[1]) == 10


def test_state_dir_differs_per_project(tmp_path):
    a = tmp_path / "alpha"
    b = tmp_path / "beta"
    a.mkdir()
    b.mkdir()
    assert core.state_dir(a) != core.state_dir(b)


def test_reject_is_an_exception():
    assert issubclass(core.Reject, Exception)
