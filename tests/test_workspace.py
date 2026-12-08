import sys, pathlib, subprocess, os, shutil
import pytest
SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "skills" / "job-hunting" / "scripts"

@pytest.mark.parametrize("arg,code", [("--help", 0), ("-h", 0), ("bogus", 2)])
def test_help_and_unknown_command(tmp_path, arg, code):
    env = {**os.environ, "JOB_HUNT_DIR": str(tmp_path)}
    r = subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), arg], env=env, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == code
    assert "init" in r.stdout and "where" in r.stdout

def test_init_creates_files(tmp_path):
    env = {**os.environ, "JOB_HUNT_DIR": str(tmp_path)}
    r = subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), "init"], env=env, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    for f in ["profile.md", "pipeline.md", "contacts.md", "answers.md", "market.md", "seen-jobs.json"]:
        assert (tmp_path / f).exists()
    for d in ["postings", "resumes", "letters", "dossiers", "reviews", "interviews", "market", "applications"]:
        assert (tmp_path / d).is_dir()

def test_init_adds_applications_to_existing_workspace(tmp_path):
    env = {**os.environ, "JOB_HUNT_DIR": str(tmp_path)}
    subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), "init"], env=env, check=True)
    (tmp_path / "applications").rmdir()
    (tmp_path / "profile.md").write_text("mine", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), "init"], env=env, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "applications").is_dir()
    assert (tmp_path / "profile.md").read_text(encoding="utf-8") == "mine"

def test_init_is_idempotent(tmp_path):
    env = {**os.environ, "JOB_HUNT_DIR": str(tmp_path)}
    subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), "init"], env=env, check=True)
    (tmp_path / "profile.md").write_text("mine", encoding="utf-8")
    (tmp_path / "market.md").write_text("mine too", encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), "init"], env=env, check=True)
    assert (tmp_path / "profile.md").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / "market.md").read_text(encoding="utf-8") == "mine too"

def test_init_market_file_starts_unrefreshed(tmp_path):
    env = {**os.environ, "JOB_HUNT_DIR": str(tmp_path)}
    subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), "init"], env=env, check=True)
    assert "_Last refreshed: —_" in (tmp_path / "market.md").read_text(encoding="utf-8")

def _isolated_env(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "JOB_HUNT_DIR"}
    return {**env, "HOME": str(tmp_path / "home"), "USERPROFILE": str(tmp_path / "home")}

def test_where_warns_when_started_below_a_vault(tmp_path):
    (tmp_path / "vault" / "job-hunt").mkdir(parents=True)
    (tmp_path / "vault" / "wiki").mkdir()
    r = subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), "where"], cwd=tmp_path / "vault" / "wiki",
                       env=_isolated_env(tmp_path), capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and r.stdout.strip() == str(tmp_path / "home" / "job-hunt")
    assert "warning:" in r.stderr and "vault" in r.stderr

def test_init_refuses_to_create_a_stray_workspace(tmp_path):
    (tmp_path / "vault" / "job-hunt").mkdir(parents=True)
    (tmp_path / "vault" / "wiki").mkdir()
    r = subprocess.run([sys.executable, str(SCRIPTS / "workspace.py"), "init"], cwd=tmp_path / "vault" / "wiki",
                       env=_isolated_env(tmp_path), capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2 and "warning:" in r.stderr
    assert not (tmp_path / "home" / "job-hunt").exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_shared_mode_skips_stray_job_hunt_warning(tmp_path):
    (tmp_path / "job-hunt").mkdir()
    repo = tmp_path / "repo"
    home = tmp_path / "home"
    home.mkdir()
    shutil.copytree(SCRIPTS.parent, repo / "skills" / "job-hunting",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    scripts = repo / "skills" / "job-hunting" / "scripts"
    drop = {"JOB_HUNT_DIR", "JH_PERSON", "CLAUDE_CODE_SESSION_ID"}
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env.update({"HOME": str(home), "USERPROFILE": str(home)})
    subprocess.run([sys.executable, str(scripts / "people.py"), "add", "Alice"],
                   cwd=repo, env=env, check=True, capture_output=True, text=True)
    for cmd in ("where", "init"):
        r = subprocess.run([sys.executable, str(scripts / "workspace.py"), cmd],
                           cwd=repo, env={**env, "JH_PERSON": "alice"},
                           capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr
        assert "warning:" not in r.stderr
