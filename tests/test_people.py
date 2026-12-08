import os
import pathlib
import shutil
import subprocess
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC_SKILL = ROOT / "skills" / "job-hunting"


def _clean_env(home: pathlib.Path, **extra) -> dict[str, str]:
    drop = {"JOB_HUNT_DIR", "JH_PERSON", "CLAUDE_CODE_SESSION_ID"}
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env.update({"HOME": str(home), "USERPROFILE": str(home)})
    env.update(extra)
    return env


def _snapshot(root: pathlib.Path) -> dict[pathlib.Path, bytes | None]:
    snap = {}
    for p in sorted(root.rglob("*")):
        if ".git" in p.parts or "__pycache__" in p.parts:
            continue
        snap[p] = p.read_bytes() if p.is_file() else None
    return snap


@pytest.fixture
def shared_repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    home = tmp_path / "home"
    home.mkdir()
    shutil.copytree(SRC_SKILL, repo / "skills" / "job-hunting",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    scripts = repo / "skills" / "job-hunting" / "scripts"
    return repo, scripts, home


def _run_people(scripts: pathlib.Path, home: pathlib.Path, cwd: pathlib.Path, *args, **extra_env):
    return subprocess.run(
        [sys.executable, str(scripts / "people.py"), *args],
        cwd=cwd, env=_clean_env(home, **extra_env),
        capture_output=True, text=True, encoding="utf-8",
    )


def test_list_reports_single_then_shared(shared_repo):
    repo, scripts, home = shared_repo
    r = _run_people(scripts, home, repo, "list")
    assert r.returncode == 0
    assert r.stdout.strip().splitlines() == ["mode: single"]
    assert _run_people(scripts, home, repo, "add", "Alice").returncode == 0
    assert _run_people(scripts, home, repo, "add", "Bob").returncode == 0
    (repo / "people" / ".sessions").mkdir(exist_ok=True)
    r2 = _run_people(scripts, home, repo, "list")
    assert r2.returncode == 0
    assert r2.stdout.strip().splitlines() == ["mode: shared", "alice", "bob"]


def test_add_creates_workspace_and_is_idempotent(shared_repo):
    repo, scripts, home = shared_repo
    r = _run_people(scripts, home, repo, "add", "Alice")
    assert r.returncode == 0
    alice = repo / "people" / "alice"
    for f in ["profile.md", "pipeline.md", "contacts.md", "answers.md", "market.md", "seen-jobs.json"]:
        assert (alice / f).is_file()
    for d in ["postings", "resumes", "letters", "dossiers", "reviews", "interviews", "market"]:
        assert (alice / d).is_dir()
    (alice / "profile.md").write_text("# Alice\n", encoding="utf-8")
    before = _snapshot(repo)
    r2 = _run_people(scripts, home, repo, "add", "Alice")
    assert r2.returncode == 0
    assert _snapshot(repo) == before
    assert not (home / "job-hunt").exists()


@pytest.mark.parametrize("bad_name", ["", "🚀", "alice/../bob", "a/b", "a\\b"])
def test_add_rejects_invalid_names(shared_repo, bad_name):
    repo, scripts, home = shared_repo
    before = _snapshot(repo)
    r = _run_people(scripts, home, repo, "add", bad_name)
    assert r.returncode == 2
    assert _snapshot(repo) == before


def test_add_refuses_outside_git_checkout(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    plain = tmp_path / "plain"
    shutil.copytree(SRC_SKILL, plain / "skills" / "job-hunting",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    scripts = plain / "skills" / "job-hunting" / "scripts"
    r = _run_people(scripts, home, plain, "add", "Alice")
    assert r.returncode == 2
    assert not (plain / "people").exists()


def test_add_from_copies_workspace_and_keeps_source(shared_repo, tmp_path):
    repo, scripts, home = shared_repo
    src = tmp_path / "old-hunt"
    src.mkdir()
    (src / "profile.md").write_text("# Candidate Profile — Alice\n- **Name:** Alice\n", encoding="utf-8")
    (src / "pipeline.md").write_text("| Company | Role |\n|---|---|\n| Acme | Eng |\n", encoding="utf-8")
    r = _run_people(scripts, home, repo, "add", "Alice", "--from", str(src))
    assert r.returncode == 0, r.stderr
    assert "Acme" in (repo / "people" / "alice" / "pipeline.md").read_text(encoding="utf-8")
    assert (repo / "people" / "alice" / "market.md").is_file()
    assert (src / "profile.md").is_file() and (src / "pipeline.md").is_file()


def test_add_from_refuses_missing_profile_or_filled_target(shared_repo, tmp_path):
    repo, scripts, home = shared_repo
    empty_src = tmp_path / "no-profile"
    empty_src.mkdir()
    before = _snapshot(repo)
    r = _run_people(scripts, home, repo, "add", "Alice", "--from", str(empty_src))
    assert r.returncode == 2
    assert _snapshot(repo) == before

    assert _run_people(scripts, home, repo, "add", "Alice").returncode == 0
    (repo / "people" / "alice" / "profile.md").write_text("# Filled\n- **Name:** Alice\n", encoding="utf-8")
    filled_src = tmp_path / "other"
    filled_src.mkdir()
    (filled_src / "profile.md").write_text("# Other\n", encoding="utf-8")
    before2 = _snapshot(repo)
    r2 = _run_people(scripts, home, repo, "add", "Alice", "--from", str(filled_src))
    assert r2.returncode == 2
    assert _snapshot(repo) == before2


def test_use_binds_session_and_refuses_second_person(shared_repo):
    repo, scripts, home = shared_repo
    assert _run_people(scripts, home, repo, "add", "Alice").returncode == 0
    assert _run_people(scripts, home, repo, "add", "Bob").returncode == 0
    r1 = _run_people(scripts, home, repo, "use", "alice", "--session", "s1")
    assert r1.returncode == 0
    binding = repo / "people" / ".sessions" / "s1"
    assert binding.read_text(encoding="utf-8").strip() == "alice"

    before = _snapshot(repo)
    r_same = _run_people(scripts, home, repo, "use", "alice", "--session", "s1")
    assert r_same.returncode == 0
    assert _snapshot(repo) == before

    r_other = _run_people(scripts, home, repo, "use", "bob", "--session", "s1")
    assert r_other.returncode == 2
    assert "this session works for alice: start a new session for bob" in (r_other.stdout + r_other.stderr)
    assert binding.read_text(encoding="utf-8").strip() == "alice"


def test_use_reads_env_session_and_guides_when_missing(shared_repo):
    repo, scripts, home = shared_repo
    assert _run_people(scripts, home, repo, "add", "Alice").returncode == 0
    r_missing = _run_people(scripts, home, repo, "use", "alice")
    assert r_missing.returncode == 2
    err = r_missing.stdout + r_missing.stderr
    assert "--session" in err and "JH_PERSON=" in err

    r_env = _run_people(scripts, home, repo, "use", "alice", CLAUDE_CODE_SESSION_ID="env-42")
    assert r_env.returncode == 0
    assert (repo / "people" / ".sessions" / "env-42").read_text(encoding="utf-8").strip() == "alice"


@pytest.mark.parametrize("args", [
    ("use", "carol", "--session", "s1"),
    ("use", "alice/../bob", "--session", "s1"),
    ("use", ".sessions", "--session", "s1"),
    ("use", "alice", "--session", "../bad"),
    ("use", "alice", "--session", "bad/id"),
    ("use", "alice", "--session", "bad id"),
    ("use", "alice", "--session", "s1\n"),
])
def test_use_rejects_invalid_slug_or_session_id(shared_repo, args):
    repo, scripts, home = shared_repo
    assert _run_people(scripts, home, repo, "add", "Alice").returncode == 0
    before = _snapshot(repo)
    r = _run_people(scripts, home, repo, *args)
    assert r.returncode == 2
    assert _snapshot(repo) == before


def test_use_30_day_cleanup_never_deletes_calling_binding(shared_repo):
    repo, scripts, home = shared_repo
    assert _run_people(scripts, home, repo, "add", "Alice").returncode == 0
    assert _run_people(scripts, home, repo, "add", "Bob").returncode == 0
    sessions = repo / "people" / ".sessions"
    sessions.mkdir(parents=True)
    old = time.time() - 31 * 86400
    caller = sessions / "s-caller"
    caller.write_text("alice\n", encoding="utf-8")
    os.utime(caller, (old, old))
    stale = sessions / "s-stale"
    stale.write_text("bob\n", encoding="utf-8")
    os.utime(stale, (old, old))
    fresh = sessions / "s-fresh"
    fresh.write_text("bob\n", encoding="utf-8")

    r_switch = _run_people(scripts, home, repo, "use", "bob", "--session", "s-caller")
    assert r_switch.returncode == 2
    assert caller.is_file() and caller.read_text(encoding="utf-8").strip() == "alice"

    r_new = _run_people(scripts, home, repo, "use", "bob", "--session", "s-new")
    assert r_new.returncode == 0
    assert not stale.exists()
    assert fresh.exists()


def test_linked_worktree_uses_main_checkout_people_root(shared_repo, tmp_path):
    repo, scripts, home = shared_repo
    (repo / ".gitignore").write_text("people/\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=t@example.com", "commit", "-m", "init"],
        cwd=repo, check=True, capture_output=True,
    )
    assert _run_people(scripts, home, repo, "add", "Alice").returncode == 0
    wt = tmp_path / "wt"
    subprocess.run(["git", "worktree", "add", str(wt), "-b", "wt-branch"],
                   cwd=repo, check=True, capture_output=True)
    wt_scripts = wt / "skills" / "job-hunting" / "scripts"
    r = _run_people(wt_scripts, home, wt, "list")
    assert r.returncode == 0
    assert r.stdout.strip().splitlines() == ["mode: shared", "alice"]
    r2 = subprocess.run(
        [sys.executable, str(wt_scripts / "tracker.py"), "add", "--company", "Acme",
         "--role", "Dev", "--source", "JobStreet", "--channel", "cold",
         "--stage", "saved", "--next", "Apply", "--due", "2026-12-10"],
        cwd=wt, env=_clean_env(home, JH_PERSON="alice"),
        capture_output=True, text=True, encoding="utf-8",
    )
    assert r2.returncode == 0, r2.stderr
    assert "Acme" in (repo / "people" / "alice" / "pipeline.md").read_text(encoding="utf-8")
    assert not (wt / "people").exists()
