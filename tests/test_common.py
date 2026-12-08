import pytest
import io, json as json_mod, sys, pathlib, os, shutil, subprocess, urllib.error
SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "skills" / "job-hunting" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import _common as c

MD = """# Pipeline

| Company | Role | Stage |
|---|---|---|
| Grab | SWE | applied |
| GX Bank | Backend | screen |

## Notes
text
"""

def test_read_table_returns_columns_and_rows():
    cols, rows = c.read_table(MD)
    assert cols == ["Company", "Role", "Stage"]
    assert rows[1] == {"Company": "GX Bank", "Role": "Backend", "Stage": "screen"}

def test_write_table_roundtrip_preserves_surroundings():
    cols, rows = c.read_table(MD)
    rows.append({"Company": "Shopee", "Role": "Data", "Stage": "saved"})
    out = c.write_table(MD, cols, rows)
    assert "| Shopee | Data | saved |" in out and out.startswith("# Pipeline") and out.rstrip().endswith("text")
    assert c.read_table(out)[1][2]["Company"] == "Shopee"

@pytest.mark.parametrize("name, slug", [
    ("Grab — Senior SWE (Payments)", "grab-senior-swe-payments"),
    ("  Acme_Corp, Inc.  --  QA/Test #2 ", "acme-corp-inc-qa-test-2"),
    ("华为 软件工程师", "华为-软件工程师"),
    ("Café Müller GmbH", "café-müller-gmbh"),
    ("ＡＢＣ　１２３", "abc-123"),
    ("🚀 ✨ !!!", ""),
])
def test_slugify(name, slug):
    assert c.slugify(name) == slug


def test_interview_slug_falls_back_when_the_names_have_no_letters():
    assert c.interview_slug("Harbour Payments", "Senior Backend Engineer") == "harbour-payments-senior-backend-engineer"
    assert c.interview_slug("华为", "软件工程师") == "华为-软件工程师"
    assert c.interview_slug("🚀", "✨") == "interview"

def test_workspace_dir_env_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path))
    assert c.workspace_dir() == tmp_path

def test_workspace_dir_env_expands_a_leading_tilde(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("JOB_HUNT_DIR", "~/hunt")
    assert c.workspace_dir() == tmp_path / "hunt"

def test_workspace_dir_local_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("JOB_HUNT_DIR", raising=False)
    (tmp_path / "job-hunt").mkdir(); monkeypatch.chdir(tmp_path)
    assert c.workspace_dir() == tmp_path / "job-hunt"


MD2 = ("## Pipeline\n"
       "no table here yet\n"
       "\n"
       "## Offers\n"
       "\n"
       "| Company | Status |\n"
       "|---|---|\n"
       "| Grab | pending |\n")

def test_read_table_heading_scope_does_not_leak_into_next_section():
    assert c.read_table(MD2, "## Pipeline") == ([], [])
    assert c.read_table(MD2, "## Offers") == (["Company", "Status"], [{"Company": "Grab", "Status": "pending"}])

def test_write_table_inserts_under_heading_without_touching_other_sections():
    out = c.write_table(MD2, ["Company", "Role"], [{"Company": "Shopee", "Role": "Data"}], heading="## Pipeline")
    assert "| Shopee | Data |" in out
    assert c.read_table(out, "## Offers") == (["Company", "Status"], [{"Company": "Grab", "Status": "pending"}])
    assert c.read_table(out, "## Pipeline") == (["Company", "Role"], [{"Company": "Shopee", "Role": "Data"}])
    assert out.index("Shopee") < out.index("## Offers")


def test_write_then_read_table_round_trips_pipe_in_cell():
    md = "| A | Notes |\n|---|---|\n| x | y |\n"
    cols, rows = c.read_table(md)
    rows.append({"A": "x2", "Notes": "A|B"})
    out = c.write_table(md, cols, rows)
    assert c.read_table(out)[1][1]["Notes"] == "A|B"


def test_read_table_keeps_raw_pipe_in_last_cell():
    md = "| A | B |\n|---|---|\n| x | note with | pipe |\n"
    cols, rows = c.read_table(md)
    assert cols == ["A", "B"]
    assert rows == [{"A": "x", "B": "note with | pipe"}]


def test_read_write_read_table_round_trips_raw_pipe_in_last_cell():
    md = "| A | B |\n|---|---|\n| x | note with | pipe |\n"
    cols, rows = c.read_table(md)
    out = c.write_table(md, cols, rows)
    assert c.read_table(out)[1][0]["B"] == "note with | pipe"


class _FakeResp:
    def __init__(self, status, body):
        self.status = status
        self._body = body
    def read(self):
        return self._body
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False

def test_http_get_returns_status_and_body(monkeypatch):
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "_last_call", {})
    monkeypatch.setattr(c.urllib.request, "urlopen", lambda req, timeout=None, context=None: _FakeResp(200, b"body"))
    assert c.http_get("http://example.com/x") == (200, b"body")

def test_http_get_returns_http_error_code_and_body(monkeypatch):
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "_last_call", {})
    def raise_it(req, timeout=None, context=None):
        raise urllib.error.HTTPError("http://example.com/x", 404, "nf", {}, io.BytesIO(b"missing"))
    monkeypatch.setattr(c.urllib.request, "urlopen", raise_it)
    assert c.http_get("http://example.com/x") == (404, b"missing")

def test_http_post_json_sends_content_type_and_json_body(monkeypatch):
    captured = {}
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "_last_call", {})
    def fake_urlopen(req, timeout=None, context=None):
        captured["req"] = req
        return _FakeResp(200, b"{}")
    monkeypatch.setattr(c.urllib.request, "urlopen", fake_urlopen)
    status, body = c.http_post_json("http://example.com/x", {"a": 1})
    assert (status, body) == (200, b"{}")
    req = captured["req"]
    assert req.get_header("Content-type") == "application/json"
    assert json_mod.loads(req.data.decode("utf-8")) == {"a": 1}

@pytest.mark.parametrize("send", [
    lambda: c.http_get("http://example.com/x"),
    lambda: c.http_post_json("http://example.com/x", {}),
], ids=["get", "post"])
@pytest.mark.parametrize("error, message", [
    (urllib.error.URLError("boom"), b"boom"),
    (TimeoutError("timed out"), b"timed out"),
    (c.http.client.RemoteDisconnected("closed"), b"closed"),
], ids=["url-error", "timeout", "dropped-connection"])
def test_a_network_failure_comes_back_as_status_zero_with_the_reason(monkeypatch, send, error, message):
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "_last_call", {})
    def raise_it(req, timeout=None, context=None):
        raise error
    monkeypatch.setattr(c.urllib.request, "urlopen", raise_it)
    status, body = send()
    assert status == 0
    assert message in body

@pytest.mark.parametrize("second_url, sleeps", [
    ("http://example.com/b", [1.0]),
    ("http://other.com/a", []),
], ids=["same-host-waits", "other-host-does-not"])
def test_a_second_request_to_the_same_host_waits_a_second(monkeypatch, second_url, sleeps):
    waited = []
    monkeypatch.setattr(c.time, "sleep", waited.append)
    monkeypatch.setattr(c.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(c, "_last_call", {})
    monkeypatch.setattr(c.urllib.request, "urlopen", lambda req, timeout=None, context=None: _FakeResp(200, b""))
    c.http_get("http://example.com/a")
    c.http_get(second_url)
    assert waited == sleeps

@pytest.mark.parametrize("certifi_installed", [True, False], ids=["certifi", "no-certifi"])
def test_requests_verify_the_server_certificate(monkeypatch, certifi_installed):
    seen = {}
    if not certifi_installed:
        monkeypatch.setattr(c, "optional_import", lambda name: None)
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "_last_call", {})
    def fake_urlopen(req, timeout=None, context=None):
        seen["context"] = context
        return _FakeResp(200, b"")
    monkeypatch.setattr(c.urllib.request, "urlopen", fake_urlopen)
    c.http_get("http://example.com/x")
    assert seen["context"].verify_mode == c.ssl.CERT_REQUIRED and seen["context"].check_hostname

def test_html_to_text_flattens_lists_breaks_and_entities():
    html = (
        "<h2>About</h2><p>We build <b>things</b>&nbsp;fast.</p>"
        "<ul><li>Ship code</li><li>Own outcomes &amp; results</li></ul>"
        "<div>Line one<br>Line two</div><script>alert('x')</script>"
    )
    out = c.html_to_text(html)
    assert [line for line in out.splitlines() if line] == [
        "About",
        "We build things fast.",
        "- Ship code",
        "- Own outcomes & results",
        "Line one",
        "Line two",
    ]
    assert "<" not in out

def test_html_to_text_collapses_blank_runs_and_handles_empty():
    assert c.html_to_text("<p>a</p><p></p><p></p><p>b</p>") == "a\n\nb"
    assert c.html_to_text("") == ""

def test_job_record_fills_what_the_board_did_not_give():
    rec = c.job_record("jobstreet", "MY", title="Dev")
    assert rec["title"] == "Dev" and rec["source"] == "jobstreet" and rec["country"] == "MY"
    assert rec["salary_min"] is None and rec["salary_max"] is None and rec["applicants"] is None
    assert rec["teaser"] == "" and rec["skills"] == []

def test_job_record_rejects_unknown_fields():
    try:
        c.job_record("jobstreet", "MY", salaryMin=1)
    except KeyError as e:
        assert "salaryMin" in str(e)
    else:
        raise AssertionError("expected KeyError")

def test_detail_record_fills_what_the_board_did_not_give():
    rec = c.detail_record(title="Dev")
    assert rec["title"] == "Dev"
    assert rec["screening_questions"] == [] and rec["description_md"] == ""

@pytest.mark.parametrize("fields, kept", [
    ({}, False),
    ({"title": "Dev"}, True),
    ({"description_md": "long text"}, True),
], ids=["empty", "title-only", "description-only"])
def test_a_detail_with_neither_title_nor_description_is_dropped(fields, kept):
    got = c.finish_detail(c.detail_record(**fields))
    assert (got is not None) == kept

@pytest.mark.parametrize("method, payload, expected_method, expected_body", [
    ("GET", None, "GET", None),
    ("POST", {"a": 1}, "POST", {"a": 1}),
    ("post", None, "POST", {}),
], ids=["get", "post", "lowercase-post-without-payload"])
def test_default_fetch_sends_the_request_the_method_asks_for(monkeypatch, method, payload, expected_method, expected_body):
    sent = {}
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "_last_call", {})
    def fake_urlopen(req, timeout=None, context=None):
        sent["req"] = req
        return _FakeResp(200, b"ok")
    monkeypatch.setattr(c.urllib.request, "urlopen", fake_urlopen)
    assert c.default_fetch("http://example.com/x", {"X-Test": "1"}, method, payload) == (200, b"ok")
    req = sent["req"]
    assert req.get_method() == expected_method and req.get_header("X-test") == "1"
    assert (json_mod.loads(req.data) if req.data else None) == expected_body

@pytest.mark.parametrize("label, expected", [
    ("RM 15,000 - RM 20,000 per month", (15000, 20000)),
    ("$4,000 \u2013 $6,500 per month", (4000, 6500)),
    ("5000", (5000, 5000)),
    ("SGD5,500.00", (5500, 5500)),
    ("Undisclosed", (None, None)),
    ("World Class Benefits", (None, None)),
    ("", (None, None)),
    ("$10k - $25k RM p.m.", (10000, 25000)),
    ("$5k - $6k p.m.", (5000, 6000)),
    ("RM 3.5k \u2013 5k", (3500, 5000)),
    ("SGD 3.5k - 5k", (3500, 5000)),
    ("RM 120k per year", (120000, 120000)),
    ("RM 8-10k", (8000, 10000)),
    ("800 - 1k", (800, 1000)),
    ("RM 8,000.50 - RM 9,000.50", (8000, 9000)),
    ("MYR8,000.00 - MYR12,000.00", (8000, 12000)),
    ("RM 5km commute", (5, 5)),
])
def test_first_two_ints(label, expected):
    assert c.first_two_ints(label) == expected

@pytest.mark.parametrize("low, high, label, expected", [
    (120000, 144000, "RM 120,000 - RM 144,000 per year", (10000, 12000)),
    (96000, 96000, "SGD 96,000.00 per annum", (8000, 8000)),
    (96000, 96000, "SGD 96k p.a.", (8000, 8000)),
    (50, 50, "50 per hour", (8650, 8650)),
    (8000, 12000, "MYR8,000 - MYR12,000 per month", (8000, 12000)),
    (8000, 12000, "MYR8,000 - MYR12,000", (8000, 12000)),
    (None, None, "", (None, None)),
])
def test_to_monthly(low, high, label, expected):
    assert c.to_monthly(low, high, label) == expected


def test_write_text_atomic_writes_and_overwrites(tmp_path):
    path = tmp_path / "nested" / "pipeline.md"
    c.write_text_atomic(path, "# Pipeline\n")
    assert path.read_text(encoding="utf-8") == "# Pipeline\n"
    c.write_text_atomic(path, "# Pipeline\n| A | B |\n")
    assert path.read_text(encoding="utf-8") == "# Pipeline\n| A | B |\n"


def test_write_text_atomic_leaves_no_extra_files(tmp_path):
    path = tmp_path / "pipeline.md"
    c.write_text_atomic(path, "text\n")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pipeline.md"]


def test_write_text_atomic_uses_lf_newlines(tmp_path):
    path = tmp_path / "review.md"
    c.write_text_atomic(path, "a\nb\n")
    assert path.read_bytes() == b"a\nb\n"


@pytest.fixture
def folders(tmp_path, monkeypatch):
    workspace, cwd = tmp_path / "ws", tmp_path / "elsewhere"
    for folder in (workspace, cwd):
        folder.mkdir()
    monkeypatch.setenv("JOB_HUNT_DIR", str(workspace))
    monkeypatch.chdir(cwd)

    def put(folder):
        (folder / "resumes").mkdir(exist_ok=True)
        (folder / "resumes" / "a.md").write_text("x", encoding="utf-8")
    return workspace, cwd, put


@pytest.mark.parametrize("in_cwd, in_workspace, expected", [
    (True, True, "cwd"),
    (True, False, "cwd"),
    (False, True, "workspace"),
])
def test_resolve_input_takes_the_current_folder_first_then_the_workspace(folders, in_cwd, in_workspace, expected):
    workspace, cwd, put = folders
    for present, folder in ((in_cwd, cwd), (in_workspace, workspace)):
        if present:
            put(folder)
    got = c.resolve_input("resumes/a.md")
    assert got.resolve() == ({"cwd": cwd, "workspace": workspace}[expected] / "resumes" / "a.md").resolve()
    assert got.read_text(encoding="utf-8") == "x"


def test_resolve_input_leaves_an_absolute_path_alone(folders, tmp_path):
    workspace, _cwd, put = folders
    put(workspace)
    elsewhere = tmp_path / "gone" / "resumes" / "a.md"
    assert c.resolve_input(elsewhere) == elsewhere


def test_resolve_input_names_both_places_when_neither_has_the_file(folders):
    workspace, cwd, _put = folders
    with pytest.raises(FileNotFoundError) as exc:
        c.resolve_input("resumes/a.md")
    message = exc.value.strerror
    assert str(cwd / "resumes" / "a.md") in message and str(workspace / "resumes" / "a.md") in message


@pytest.mark.parametrize("line, variants", [
    ("accounts executive, finance executive (agreed by the user 2026-11-26)", ["accounts executive", "finance executive"]),
    ("backend engineer [from the review, 2026-11-26]; golang", ["backend engineer", "golang"]),
    ('"software engineer", "software engineer (Go)"', ["software engineer", "software engineer"]),
    ("accountant, finance executive (not closed, one more", ["accountant", "finance executive", "one more"]),
    ("", []),
])
def test_title_variants_drop_bracketed_notes_before_splitting(line, variants):
    assert c.title_variants(line) == variants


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


def _make_shared_repo(tmp_path: pathlib.Path, slugs: tuple[str, ...] = ("alice", "bob")):
    repo = tmp_path / "repo"
    home = tmp_path / "home"
    home.mkdir()
    src_skill = pathlib.Path(__file__).resolve().parents[1] / "skills" / "job-hunting"
    shutil.copytree(src_skill, repo / "skills" / "job-hunting",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    scripts = repo / "skills" / "job-hunting" / "scripts"
    env = _clean_env(home)
    for slug in slugs:
        subprocess.run([sys.executable, str(scripts / "people.py"), "add", slug],
                       cwd=repo, env=env, check=True, capture_output=True, text=True)
    return repo, scripts, home


def test_single_mode_when_no_people_root(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "_REPO_ROOT", tmp_path)
    assert c.people_root() is None
    assert c.person_dir("alice") is None


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_plugin_inside_another_git_repo_does_not_enable_shared_mode(tmp_path):
    dotfiles = tmp_path / "dotfiles"
    home = tmp_path / "home"
    home.mkdir()
    plugin = dotfiles / ".claude" / "plugin"
    src_skill = pathlib.Path(__file__).resolve().parents[1] / "skills" / "job-hunting"
    shutil.copytree(src_skill, plugin / "skills" / "job-hunting",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (dotfiles / "people" / "alice").mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=dotfiles, check=True, capture_output=True)
    scripts = plugin / "skills" / "job-hunting" / "scripts"
    r = subprocess.run([sys.executable, str(scripts / "workspace.py"), "where"],
                       cwd=tmp_path, env=_clean_env(home), capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0
    assert pathlib.Path(r.stdout.strip()).resolve() == (home / "job-hunt").resolve()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_job_hunt_dir_wins_without_calling_git(tmp_path, monkeypatch):
    repo, _, _ = _make_shared_repo(tmp_path, ("alice",))
    monkeypatch.setattr(c, "_REPO_ROOT", repo)
    override = tmp_path / "custom"
    monkeypatch.setenv("JOB_HUNT_DIR", str(override))
    monkeypatch.setattr(c.subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("git called")))
    assert c.workspace_dir() == override


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_shared_mode_without_person_exits_2_and_writes_nothing(tmp_path):
    repo, scripts, home = _make_shared_repo(tmp_path, ("alice", "bob"))
    before = _snapshot(repo)
    r = subprocess.run([sys.executable, str(scripts / "tracker.py"), "today"],
                       cwd=repo, env=_clean_env(home), capture_output=True, text=True, encoding="utf-8")
    out = r.stdout + r.stderr
    assert r.returncode == 2
    assert "alice" in out and "bob" in out
    assert "no person selected: ask who this session is for" in out
    assert _snapshot(repo) == before
    assert not (home / "job-hunt").exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_shared_mode_keeps_two_people_separate(tmp_path):
    repo, scripts, home = _make_shared_repo(tmp_path, ("alice", "bob"))
    for person, company, role, due in (
        ("alice", "Acme", "Engineer", "2026-12-05"),
        ("bob", "Bolt", "Accountant", "2026-12-06"),
    ):
        r = subprocess.run(
            [sys.executable, str(scripts / "tracker.py"), "add", "--company", company,
             "--role", role, "--source", "JobStreet", "--channel", "cold",
             "--stage", "saved", "--next", "Tailor resume", "--due", due],
            cwd=repo, env=_clean_env(home, JH_PERSON=person),
            capture_output=True, text=True, encoding="utf-8",
        )
        assert r.returncode == 0, r.stderr
    alice_pipe = (repo / "people" / "alice" / "pipeline.md").read_text(encoding="utf-8")
    bob_pipe = (repo / "people" / "bob" / "pipeline.md").read_text(encoding="utf-8")
    assert "Acme" in alice_pipe and "Bolt" not in alice_pipe
    assert "Bolt" in bob_pipe and "Acme" not in bob_pipe
    assert not (home / "job-hunt").exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
@pytest.mark.parametrize("person", ["carol", "../bob", ".sessions"])
def test_shared_mode_unknown_or_invalid_person_exits_2_and_writes_nothing(tmp_path, person):
    repo, scripts, home = _make_shared_repo(tmp_path, ("alice", "bob"))
    before = _snapshot(repo)
    r = subprocess.run([sys.executable, str(scripts / "tracker.py"), "today"],
                       cwd=repo, env=_clean_env(home, JH_PERSON=person),
                       capture_output=True, text=True, encoding="utf-8")
    out = r.stdout + r.stderr
    assert r.returncode == 2
    assert "no person selected: ask who this session is for" in out
    assert not (repo / "people" / "carol").exists()
    assert _snapshot(repo) == before
    assert not (home / "job-hunt").exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_shared_mode_uses_session_binding_when_jh_person_is_unset(tmp_path):
    repo, scripts, home = _make_shared_repo(tmp_path, ("alice", "bob"))
    subprocess.run([sys.executable, str(scripts / "people.py"), "use", "alice", "--session", "sess-1"],
                   cwd=repo, env=_clean_env(home), check=True, capture_output=True, text=True)
    r = subprocess.run([sys.executable, str(scripts / "workspace.py"), "where"],
                       cwd=repo, env=_clean_env(home, CLAUDE_CODE_SESSION_ID="sess-1"),
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0
    assert pathlib.Path(r.stdout.strip()).resolve() == (repo / "people" / "alice").resolve()
    r2 = subprocess.run([sys.executable, str(scripts / "workspace.py"), "where"],
                        cwd=repo, env=_clean_env(home, CLAUDE_CODE_SESSION_ID="sess-1", JH_PERSON="bob"),
                        capture_output=True, text=True, encoding="utf-8")
    assert r2.returncode == 0
    assert pathlib.Path(r2.stdout.strip()).resolve() == (repo / "people" / "bob").resolve()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_shared_mode_unreadable_binding_counts_as_no_person(tmp_path):
    repo, scripts, home = _make_shared_repo(tmp_path, ("alice", "bob"))
    sessions = repo / "people" / ".sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / "sess-bad").write_bytes(b"\xff\xfe\x81")
    r = subprocess.run([sys.executable, str(scripts / "workspace.py"), "where"],
                       cwd=repo, env=_clean_env(home, CLAUDE_CODE_SESSION_ID="sess-bad"),
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2
    assert "no person selected: ask who this session is for" in r.stdout + r.stderr
    assert "Traceback" not in r.stderr


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
@pytest.mark.parametrize("folder", ["café_repo", "丁_repo"])
def test_non_ascii_repo_path_works_under_locale_encoding(tmp_path, folder):
    repo = tmp_path / folder
    home = tmp_path / "home"
    home.mkdir()
    src_skill = pathlib.Path(__file__).resolve().parents[1] / "skills" / "job-hunting"
    shutil.copytree(src_skill, repo / "skills" / "job-hunting",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    scripts = repo / "skills" / "job-hunting" / "scripts"
    r_single = subprocess.run(
        [sys.executable, str(scripts / "workspace.py"), "where"],
        cwd=repo, env=_clean_env(home, PYTHONUTF8="0"),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert r_single.returncode == 0, r_single.stderr
    assert pathlib.Path(r_single.stdout.strip()).resolve() == (home / "job-hunt").resolve()

    subprocess.run(
        [sys.executable, str(scripts / "people.py"), "add", "Alice"],
        cwd=repo, env=_clean_env(home, PYTHONUTF8="0"),
        check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    r_shared = subprocess.run(
        [sys.executable, str(scripts / "workspace.py"), "where"],
        cwd=repo, env=_clean_env(home, PYTHONUTF8="0"),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert r_shared.returncode == 2
    assert "no person selected: ask who this session is for" in (r_shared.stdout + r_shared.stderr)
    assert not (home / "job-hunt").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows \\\\?\\ path check")
@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_extended_length_path_counts_as_same_checkout(tmp_path, monkeypatch):
    repo, _, _ = _make_shared_repo(tmp_path, ("alice",))
    ext_repo = pathlib.Path("\\\\?\\" + str(repo.resolve()))
    monkeypatch.setattr(c, "_REPO_ROOT", ext_repo)
    root = c.people_root()
    assert root is not None
    assert os.path.samefile(root, repo / "people")
    alice = c.person_dir("alice")
    assert alice is not None
    assert os.path.samefile(alice, repo / "people" / "alice")
