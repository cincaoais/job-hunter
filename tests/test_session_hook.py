import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC_SKILL = ROOT / "skills" / "job-hunting"
sys.path.insert(0, str(SRC_SKILL / "scripts"))
import session_hook as sh


def _clean_env(home: pathlib.Path, **extra) -> dict[str, str]:
    drop = {"JOB_HUNT_DIR", "JH_PERSON", "CLAUDE_CODE_SESSION_ID"}
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env.update({"HOME": str(home), "USERPROFILE": str(home)})
    env.update(extra)
    return env


@pytest.fixture
def shared_repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    home = tmp_path / "home"
    home.mkdir()
    shutil.copytree(
        SRC_SKILL,
        repo / "skills" / "job-hunting",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    scripts = repo / "skills" / "job-hunting" / "scripts"
    for name in ("Alice", "Bob"):
        r = subprocess.run(
            [sys.executable, str(scripts / "people.py"), "add", name],
            cwd=repo, env=_clean_env(home), capture_output=True, text=True, encoding="utf-8",
        )
        assert r.returncode == 0, r.stderr
    return repo, scripts, home


def _run_hook(scripts: pathlib.Path, home: pathlib.Path, cwd: pathlib.Path, mode: str, payload: str, **extra_env):
    return subprocess.run(
        [sys.executable, str(scripts / "session_hook.py"), mode],
        input=payload,
        cwd=cwd,
        env=_clean_env(home, **extra_env),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "shared, tool_name, input_fn, bound, expected_allow, expected_terms",
    [
        (False, "Edit", lambda repo: {"file_path": str(repo / "people" / "bob" / "profile.md")}, None, True, ()),
        (False, "Bash", lambda repo: {"command": "sh skills/job-hunting/scripts/jh tracker.py today"}, None, True, ()),
        (True, "Read", lambda repo: {"file_path": str(repo / "README.md")}, None, True, ()),
        (True, "Edit", lambda repo: {"file_path": "README.md"}, "alice", True, ()),
        (True, "Write", lambda repo: {"file_path": str(repo / "people" / "alice" / "profile.md")}, None, False, ("no person selected: ask who this session is for",)),
        (True, "Edit", lambda repo: {"file_path": "people/alice/profile.md"}, "alice", True, ()),
        (True, "Read", lambda repo: {"file_path": "people\\alice\\profile.md"}, "alice", True, ()),
        (True, "Edit", lambda repo: {"file_path": str(repo / "people" / "bob" / "profile.md")}, "alice", False, ("alice", "bob")),
        (True, "Write", lambda repo: {"file_path": "people\\bob\\profile.md"}, "alice", False, ("alice", "bob")),
        (True, "Read", lambda repo: {"file_path": str(repo / "people" / ".sessions" / "s1")}, None, False, (".sessions",)),
        (True, "Edit", lambda repo: {"file_path": "people/.sessions/s1"}, "alice", False, (".sessions",)),
        (True, "Bash", lambda repo: {"command": "sh skills/job-hunting/scripts/jh people.py list"}, None, True, ()),
        (True, "Bash", lambda repo: {"command": 'sh skills/job-hunting/scripts/jh people.py add "Carol"'}, None, True, ()),
        (True, "Bash", lambda repo: {"command": "sh skills/job-hunting/scripts/jh people.py use alice"}, None, True, ()),
        (True, "Bash", lambda repo: {"command": "sh skills/job-hunting/scripts/jh tracker.py today"}, None, False, ("no person selected",)),
        (True, "Bash", lambda repo: {"command": "sh skills/job-hunting/scripts/jh tracker.py today"}, "alice", True, ()),
        (True, "Bash", lambda repo: {"command": "cat people/bob/profile.md"}, "alice", False, ("alice", "bob")),
        (True, "Bash", lambda repo: {"command": "type people\\bob\\profile.md"}, "alice", False, ("alice", "bob")),
    ],
)
def test_decide_guard_table(tmp_path, shared, tool_name, input_fn, bound, expected_allow, expected_terms):
    repo = tmp_path / "repo"
    repo.mkdir()
    people_root = repo / "people" if shared else None
    if people_root is not None:
        (people_root / "alice").mkdir(parents=True)
        (people_root / "bob").mkdir(parents=True)
    allow, reason = sh.decide(tool_name, input_fn(repo), people_root, bound, cwd=repo)
    assert allow is expected_allow
    for term in expected_terms:
        assert term in reason


@pytest.mark.skipif(os.name != "nt", reason="case-insensitive path comparison applies on Windows")
def test_decide_case_insensitive_on_windows(tmp_path):
    repo = tmp_path / "Repo"
    people_root = repo / "People"
    (people_root / "alice").mkdir(parents=True)
    (people_root / "bob").mkdir(parents=True)
    allow_same, _ = sh.decide("Edit", {"file_path": str(repo / "people" / "Alice" / "profile.md")}, people_root, "alice", cwd=repo)
    assert allow_same is True
    allow_other, reason = sh.decide("Edit", {"file_path": str(repo / "people" / "BOB" / "profile.md")}, people_root, "alice", cwd=repo)
    assert allow_other is False
    assert "alice" in reason and "bob" in reason


@pytest.mark.skipif(os.name != "nt", reason="case-insensitive Bash people/ matching applies on Windows")
@pytest.mark.parametrize("cmd, bound, expected_terms", [
    ("cat PEOPLE/bob/profile.md", "alice", ("alice", "bob")),
    ("type People\\Bob\\profile.md", "alice", ("alice", "bob")),
    ("cat people/.SESSIONS/s1", None, (".sessions",)),
])
def test_decide_bash_case_insensitive_on_windows(tmp_path, cmd, bound, expected_terms):
    repo = tmp_path / "repo"
    people_root = repo / "people"
    (people_root / "alice").mkdir(parents=True)
    (people_root / "bob").mkdir(parents=True)
    allow, reason = sh.decide("Bash", {"command": cmd}, people_root, bound, cwd=repo)
    assert allow is False
    for term in expected_terms:
        assert term in reason


@pytest.mark.parametrize("cmd", [
    "sh skills/job-hunting/scripts/jh fetch_posting.py https://company.com/people/operations",
    'grep "people/culture" postings/acme.md',
])
def test_decide_bash_allows_non_person_people_paths(tmp_path, cmd):
    repo = tmp_path / "repo"
    people_root = repo / "people"
    (people_root / "alice").mkdir(parents=True)
    (people_root / "bob").mkdir(parents=True)
    allow, reason = sh.decide("Bash", {"command": cmd}, people_root, "alice", cwd=repo)
    assert allow is True
    assert reason == ""


@pytest.mark.skipif(os.name != "nt", reason="extended-length \\\\?\\ prefix is Windows-specific")
def test_decide_extended_length_path_on_windows(tmp_path):
    repo = tmp_path / "repo"
    people_root = repo / "people"
    (people_root / "alice").mkdir(parents=True)
    (people_root / "bob").mkdir(parents=True)
    ext_bob = "\\\\?\\" + str((people_root / "bob" / "profile.md").resolve())
    allow, reason = sh.decide("Edit", {"file_path": ext_bob}, people_root, "alice", cwd=repo)
    assert allow is False
    assert "alice" in reason and "bob" in reason


def test_start_silent_in_single_mode(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    repo = tmp_path / "single"
    home = tmp_path / "home"
    home.mkdir()
    shutil.copytree(
        SRC_SKILL,
        repo / "skills" / "job-hunting",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    scripts = repo / "skills" / "job-hunting" / "scripts"
    r = _run_hook(scripts, home, repo, "start", json.dumps({"session_id": "s1", "cwd": str(repo)}))
    assert r.returncode == 0
    assert r.stdout == ""


def test_start_shared_mode_unbound_and_bound(shared_repo):
    repo, scripts, home = shared_repo
    r_unbound = _run_hook(scripts, home, repo, "start", json.dumps({"session_id": "s1", "cwd": str(repo)}))
    assert r_unbound.returncode == 0
    out_unbound = json.loads(r_unbound.stdout)
    ctx_unbound = out_unbound["hookSpecificOutput"]["additionalContext"]
    assert "2 people (alice, bob)" in ctx_unbound
    assert "No person selected" in ctx_unbound

    r_use = subprocess.run(
        [sys.executable, str(scripts / "people.py"), "use", "alice", "--session", "s1"],
        cwd=repo, env=_clean_env(home), capture_output=True, text=True, encoding="utf-8",
    )
    assert r_use.returncode == 0, r_use.stderr

    r_bound = _run_hook(scripts, home, repo, "start", json.dumps({"session_id": "s1", "cwd": str(repo)}))
    assert r_bound.returncode == 0
    out_bound = json.loads(r_bound.stdout)
    ctx_bound = out_bound["hookSpecificOutput"]["additionalContext"]
    assert "alice" in ctx_bound
    assert "No person selected" not in ctx_bound


def test_guard_cli_allow_and_deny(shared_repo):
    repo, scripts, home = shared_repo
    subprocess.run(
        [sys.executable, str(scripts / "people.py"), "use", "alice", "--session", "s1"],
        cwd=repo, env=_clean_env(home), check=True, capture_output=True, text=True,
    )

    allow_payload = json.dumps({
        "session_id": "s1",
        "cwd": str(repo),
        "tool_name": "Edit",
        "tool_input": {"file_path": "people/alice/profile.md"},
    })
    r_allow = _run_hook(scripts, home, repo, "guard", allow_payload)
    assert r_allow.returncode == 0
    assert r_allow.stdout == ""

    deny_payload = json.dumps({
        "session_id": "s1",
        "cwd": str(repo),
        "tool_name": "Edit",
        "tool_input": {"file_path": str(repo / "people" / "bob" / "profile.md")},
    })
    r_deny = _run_hook(scripts, home, repo, "guard", deny_payload)
    assert r_deny.returncode == 0
    out = json.loads(r_deny.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    assert out["permissionDecision"] == "deny"
    assert "alice" in out["permissionDecisionReason"]
    assert "bob" in out["permissionDecisionReason"]


@pytest.mark.parametrize("dirname", ["café_repo", "丁_repo"])
def test_guard_cli_utf8_non_ascii_cwd_with_pythonutf8_zero(tmp_path, dirname):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    repo = tmp_path / dirname
    home = tmp_path / "home"
    home.mkdir()
    shutil.copytree(
        SRC_SKILL,
        repo / "skills" / "job-hunting",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    scripts = repo / "skills" / "job-hunting" / "scripts"
    for name in ("Alice", "Bob"):
        subprocess.run(
            [sys.executable, str(scripts / "people.py"), "add", name],
            cwd=repo, env=_clean_env(home), check=True, capture_output=True, text=True, encoding="utf-8",
        )
    subprocess.run(
        [sys.executable, str(scripts / "people.py"), "use", "alice", "--session", "s1"],
        cwd=repo, env=_clean_env(home), check=True, capture_output=True, text=True, encoding="utf-8",
    )
    payload_bytes = json.dumps({
        "session_id": "s1",
        "cwd": str(repo),
        "tool_name": "Edit",
        "tool_input": {"file_path": "people/bob/profile.md"},
    }, ensure_ascii=False).encode("utf-8")
    r = subprocess.run(
        [sys.executable, str(scripts / "session_hook.py"), "guard"],
        input=payload_bytes,
        cwd=repo,
        env=_clean_env(home, PYTHONUTF8="0"),
        capture_output=True,
    )
    assert r.returncode == 0
    out = json.loads(r.stdout.decode("utf-8"))["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    assert "alice" in out["permissionDecisionReason"] and "bob" in out["permissionDecisionReason"]


def test_guard_cli_corrupt_binding_file_treated_as_unbound(shared_repo):
    repo, scripts, home = shared_repo
    sessions = repo / "people" / ".sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / "corrupt-sess").write_bytes(b"\xff\xfe\x81")
    payload = json.dumps({
        "session_id": "corrupt-sess",
        "cwd": str(repo),
        "tool_name": "Edit",
        "tool_input": {"file_path": "people/bob/profile.md"},
    })
    r = _run_hook(scripts, home, repo, "guard", payload)
    assert r.returncode == 0
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    assert "no person selected" in out["permissionDecisionReason"]


def test_guard_allows_on_malformed_stdin(shared_repo):
    repo, scripts, home = shared_repo
    r = _run_hook(scripts, home, repo, "guard", "{not-json")
    assert r.returncode == 0
    assert r.stdout == ""


def test_hooks_json_valid_and_scripts_exist():
    data = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    hooks = data["hooks"]
    assert "SessionStart" in hooks
    pre = hooks["PreToolUse"]
    assert any(entry.get("matcher") == "Bash|Read|Edit|Write" for entry in pre)
    commands = [
        h["command"]
        for entries in hooks.values()
        for entry in entries
        for h in entry["hooks"]
    ]
    assert len(commands) == 2
    for cmd in commands:
        assert '"/people"' in cmd or '/people"' in cmd
        assert '/.git"' in cmd
        rel = re.search(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\s\"]+/scripts/jh)\b", cmd)
        assert rel is not None, cmd
        assert (ROOT / rel.group(1)).is_file()
        script = re.search(r"([a-z_]+\.py)\b", cmd)
        assert script is not None, cmd
        assert (SRC_SKILL / "scripts" / script.group(1)).is_file()
