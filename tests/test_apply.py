from dataclasses import replace
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
APPLY_WS = FIXTURES / "apply" / "workspace"
sys.path.insert(0, str(SCRIPTS))

import apply  # noqa: E402
import apply_platforms as ap  # noqa: E402
from _common import read_table  # noqa: E402

TODAY = "2026-10-01"
COMPANY = "Harbour Payments"
ROLE = "Senior Backend Engineer"
SLUG = "harbour-payments-senior-backend-engineer"


def _snapshot(root: pathlib.Path) -> dict[pathlib.Path, bytes | None]:
    snap: dict[pathlib.Path, bytes | None] = {}
    for p in sorted(root.rglob("*")):
        if ".git" in p.parts or "__pycache__" in p.parts:
            continue
        snap[p] = p.read_bytes() if p.is_file() else None
    return snap


def _run(capsys, *argv):
    code = apply.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _run_refusal(ws: pathlib.Path, capsys, *argv):
    before = _snapshot(ws)
    code, out = _run(capsys, *argv)
    assert code == 2
    assert _snapshot(ws) == before
    return out


def _patch_platform(monkeypatch, name: str, *, verified_on: str | None = "2026-12-02", terms_date: str | None = None):
    patched = []
    for p in ap.PLATFORMS:
        if p.name == name:
            kw = {"verified_on": verified_on}
            if terms_date is not None:
                kw["terms_date"] = terms_date
            patched.append(replace(p, **kw))
        else:
            patched.append(p)
    monkeypatch.setattr(ap, "PLATFORMS", tuple(patched))


def _set_profile_field(ws: pathlib.Path, label: str, replacement: str | None) -> None:
    p = ws / "profile.md"
    lines = p.read_text(encoding="utf-8").splitlines()
    out = []
    prefix = f"- **{label}:**"
    for line in lines:
        if line.startswith(prefix):
            if replacement is not None:
                out.append(f"{prefix} {replacement}")
        else:
            out.append(line)
    p.write_text("\n".join(out) + "\n", encoding="utf-8")


def _set_posting_url(ws: pathlib.Path, url: str, *, screening_questions: list[str] | None = None) -> None:
    p = ws / "postings" / f"{SLUG}.md"
    sq_lines = ["screening_questions: []"]
    if screening_questions:
        sq_lines = ["screening_questions:"] + [f"  - {json.dumps(q)}" for q in screening_questions]
    text = "\n".join([
        "---",
        "source: generic",
        f"url: {json.dumps(url) if url else ''}",
        f"company: {COMPANY}",
        f"title: {ROLE}",
        "fetched: 2026-08-24",
        *sq_lines,
        "---",
        "",
        "## Description",
        "",
        "Backend engineering role.",
        "",
    ])
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def ws(tmp_path, monkeypatch):
    shutil.copytree(APPLY_WS, tmp_path, dirs_exist_ok=True)
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path))
    monkeypatch.delenv("JH_PERSON", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    return tmp_path


@pytest.mark.parametrize("url, expected", [
    ("https://www.linkedin.com/jobs/view/4455634411/", ["platform: linkedin", "ceiling: auto", "terms: bans-automation"]),
    ("https://my.jobstreet.com/job/94655291", ["platform: jobstreet", "ceiling: auto", "terms: bans-automation"]),
    ("https://www.indeed.com/viewjob?jk=abc123", ["platform: indeed", "ceiling: manual"]),
    ("https://www.mycareersfuture.gov.sg/job/engineering/se-74c51e4e07647ca4c27451ce89742e14", ["platform: mycareersfuture", "ceiling: manual"]),
    ("https://boards.greenhouse.io/acme/jobs/123", ["platform: greenhouse", "ceiling: auto"]),
    ("https://jobs.lever.co/acme/abc-123", ["platform: lever", "ceiling: auto"]),
    ("https://jobs.ashbyhq.com/acme/abc-123", ["platform: ashby", "ceiling: auto"]),
    ("https://apply.workable.com/acme/j/ABC123/", ["platform: workable", "ceiling: auto"]),
    ("https://unknown.example.com/jobs/1", ["platform: unknown", "ceiling: manual"]),
])
def test_detect_rows_1_to_3(capsys, url, expected):
    code, out = _run(capsys, "detect", url)
    assert code == 0
    lines = out.splitlines()
    for line in expected:
        assert line in lines


def test_detect_cli_subprocess(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in {"JOB_HUNT_DIR", "JH_PERSON", "CLAUDE_CODE_SESSION_ID"}}
    r = subprocess.run(
        [sys.executable, str(SCRIPTS / "apply.py"), "detect", "https://my.jobstreet.com/job/1"],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0
    assert "platform: jobstreet" in r.stdout
    assert "ceiling: auto" in r.stdout
    assert "terms: bans-automation" in r.stdout


def test_row_1b_bans_automation_without_acceptance_refuses(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "jobstreet", verified_on="2026-12-02")
    _set_posting_url(ws, "https://my.jobstreet.com/job/94655291")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill")
    _set_profile_field(ws, "Boards accepted despite their terms", None)
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", TODAY)
    assert "jobstreet" in out.lower()
    assert "Boards accepted despite their terms" in out


def test_row_1c_bans_automation_with_older_terms_date_refuses(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "jobstreet", verified_on="2026-12-02", terms_date="2026-12-02")
    _set_posting_url(ws, "https://my.jobstreet.com/job/94655291")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill")
    _set_profile_field(ws, "Boards accepted despite their terms", "jobstreet (2026-11-01)")
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", "2026-12-02")
    assert "jobstreet" in out.lower()
    assert "terms changed" in out.lower()
    assert "Boards accepted despite their terms" in out

    _set_profile_field(ws, "Boards accepted despite their terms", "jobstreet (2026-12-02)")
    code, out2 = _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", "2026-12-02")
    assert code == 0, out2


def test_row_4_missing_apply_modes_allowed_refuses_fill(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "unknown", verified_on="2026-12-02")
    _set_profile_field(ws, "Apply modes allowed", None)
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", TODAY)
    assert "Apply modes allowed" in out


def test_row_5_applied_pipeline_row_refuses_start(ws, capsys):
    out = _run_refusal(ws, capsys, "start", "Lumen Logistics", "--today", TODAY)
    assert "applied" in out
    assert not (ws / "applications" / "lumen-logistics-backend-engineer-python").exists()


def test_row_6_open_attempt_refuses_second_start(ws, capsys):
    code, _ = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert "open attempt" in out.lower()


def test_row_7_check_refuses_needs_input_row(ws, capsys):
    _set_posting_url(
        ws,
        "https://careers.harbourpayments.example/jobs/senior-backend-engineer",
        screening_questions=["Describe a distributed system you scaled"],
    )
    code, _ = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    sq_row = next(r for r in rows if r["Question as the form shows it"] == "Describe a distributed system you scaled")
    assert sq_row["Status"] == "needs-input"
    assert sq_row["Answer"] == ""
    assert sq_row["Source"] == ""

    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "Describe a distributed system you scaled" in out


@pytest.mark.parametrize("bad_source", [
    "internet",
    "profile §99",
    "answers: Nonexistent heading",
    "postings/harbour-payments-senior-backend-engineer.md",
    "../outside.md",
])
def test_row_8_and_postings_source_fail_check(ws, capsys, bad_source):
    code, _ = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    packet = ws / "applications" / SLUG / "packet.md"
    text = packet.read_text(encoding="utf-8")
    packet.write_text(text.replace("| profile §1 | ready |", f"| {bad_source} | ready |", 1), encoding="utf-8")
    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "Full name" in out


@pytest.mark.parametrize("bad_source", [
    "dossiers/harbour-payments.md",
    "profile.md",
    f"applications/{SLUG}/packet.md",
    "resumes/harbour-backend-v1.docx",
])
def test_check_rejects_file_sources_on_text_rows(ws, capsys, bad_source):
    code, _ = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    packet = ws / "applications" / SLUG / "packet.md"
    text = packet.read_text(encoding="utf-8")
    packet.write_text(text.replace("| profile §1 | ready |", f"| {bad_source} | ready |", 1), encoding="utf-8")
    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "Full name" in out


def test_check_allows_only_pinned_files_on_file_rows(ws, capsys):
    (ws / "letters").mkdir(exist_ok=True)
    (ws / "letters" / f"{SLUG}-v1.md").write_text("Dear hiring team,\n", encoding="utf-8")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    code, out = _run(capsys, "check", COMPANY, "--role", ROLE)
    assert code == 0, out

    packet = ws / "applications" / SLUG / "packet.md"
    base = packet.read_text(encoding="utf-8")
    packet.write_text(
        base + "| 99 | Other attachment | file | dossiers/harbour-payments.md | dossiers/harbour-payments.md | ready |\n",
        encoding="utf-8",
    )
    out2 = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "Other attachment" in out2


@pytest.mark.parametrize("mutation, expected_frag", [
    (lambda text: text.replace("| Arif Rahman | profile §1 | ready |", "|  | profile §1 | ready |", 1), "Full name"),
    (lambda text: text.replace("| answers: Standing form answers | standing |", "| answers: Work authorization | standing |", 1), "standing"),
    (lambda text: text + "| 99 | OTP code | text | 123456 | | person-only |\n", "person-only"),
])
def test_check_enforces_row_invariants(ws, capsys, mutation, expected_frag):
    code, _ = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    packet = ws / "applications" / SLUG / "packet.md"
    packet.write_text(mutation(packet.read_text(encoding="utf-8")), encoding="utf-8")
    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert expected_frag in out


def test_check_verifies_resume_sha256(ws, capsys):
    code, _ = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    (ws / "resumes" / "harbour-backend-v1.docx").write_bytes(b"tampered")
    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "resume_sha256" in out


def _start_auto_ready(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill, auto")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "auto", "--today", TODAY)[0] == 0
    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0
    assert _run(capsys, "event", "filling", COMPANY, "--role", ROLE)[0] == 0
    assert _run(capsys, "event", "ready", COMPANY, "--role", ROLE)[0] == 0


def test_row_9_submitting_refuses_second_submitting(ws, capsys, monkeypatch):
    _start_auto_ready(ws, capsys, monkeypatch)
    assert _run(capsys, "event", "submitting", COMPANY, "--role", ROLE)[0] == 0
    out = _run_refusal(ws, capsys, "event", "submitting", COMPANY, "--role", ROLE)
    assert "submitting" in out


def test_row_10_forbidden_transition_filling_to_sent_refuses(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", TODAY)[0] == 0
    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0
    assert _run(capsys, "event", "filling", COMPANY, "--role", ROLE)[0] == 0
    out = _run_refusal(ws, capsys, "event", "sent", COMPANY, "--role", ROLE, "--today", TODAY)
    assert "not allowed" in out


def test_row_11b_packet_edited_after_approve_refuses_filling_and_submitting(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill, auto")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "auto", "--today", TODAY)[0] == 0
    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0

    packet = ws / "applications" / SLUG / "packet.md"
    packet.write_text(packet.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    out_status = _run(capsys, "status", COMPANY, "--role", ROLE)[1]
    assert "not matching" in out_status

    out_fill = _run_refusal(ws, capsys, "event", "filling", COMPANY, "--role", ROLE)
    assert "packet changed, approve again" in out_fill

    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0
    assert _run(capsys, "event", "filling", COMPANY, "--role", ROLE)[0] == 0
    assert _run(capsys, "event", "ready", COMPANY, "--role", ROLE)[0] == 0

    packet.write_text(packet.read_text(encoding="utf-8").replace("Arif Rahman", "Arif R."), encoding="utf-8")
    out_sub = _run_refusal(ws, capsys, "event", "submitting", COMPANY, "--role", ROLE)
    assert "packet changed, approve again" in out_sub


def test_profile_without_contact_line_leaves_email_and_phone_needs_input(ws, capsys):
    _set_profile_field(ws, "Contact (phone, email)", None)
    code, out = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0, out
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    by_q = {r["Question as the form shows it"]: r for r in rows}
    assert by_q["Full name"]["Status"] == "ready"
    assert by_q["Email"]["Status"] == "needs-input" and by_q["Email"]["Answer"] == ""
    assert by_q["Phone"]["Status"] == "needs-input" and by_q["Phone"]["Answer"] == ""


def test_empty_slug_is_refused(ws, capsys):
    pipe = ws / "pipeline.md"
    cols, rows = read_table(pipe.read_text(encoding="utf-8"))
    rows.append(dict(rows[0], Company="🚀", Role="✨"))
    from _common import write_table
    pipe.write_text(write_table(pipe.read_text(encoding="utf-8"), cols, rows), encoding="utf-8")
    out = _run_refusal(ws, capsys, "start", "🚀", "--role", "✨", "--today", TODAY)
    assert "empty slug" in out
    assert not (ws / "applications" / "interview").exists()


def test_start_after_stopped_rebuilds_packet(ws, capsys):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    packet = ws / "applications" / SLUG / "packet.md"
    packet.write_text(packet.read_text(encoding="utf-8").replace("Arif Rahman", "OLD EDITED"), encoding="utf-8")
    assert _run(capsys, "event", "handed_over", COMPANY, "--role", ROLE)[0] == 0
    assert _run(capsys, "event", "stopped", COMPANY, "--role", ROLE, "--note", "changed mind")[0] == 0
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    rebuilt = packet.read_text(encoding="utf-8")
    assert "OLD EDITED" not in rebuilt
    assert "Arif Rahman" in rebuilt
    assert "approval: none" in _run(capsys, "status", COMPANY, "--role", ROLE)[1]


def test_submitting_to_stopped_requires_note(ws, capsys, monkeypatch):
    _start_auto_ready(ws, capsys, monkeypatch)
    assert _run(capsys, "event", "submitting", COMPANY, "--role", ROLE)[0] == 0
    out = _run_refusal(ws, capsys, "event", "stopped", COMPANY, "--role", ROLE)
    assert "--note" in out
    code, _ = _run(capsys, "event", "stopped", COMPANY, "--role", ROLE, "--note", "person confirmed nothing was sent")
    assert code == 0


@pytest.mark.parametrize("send_day, expected_due", [
    (TODAY, "2026-10-15"),
    ("2026-12-01", "2026-12-15"),
])
def test_event_sent_moves_pipeline_row_to_applied_via_tracker(ws, capsys, send_day, expected_due):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", send_day)[0] == 0
    assert _run(capsys, "event", "handed_over", COMPANY, "--role", ROLE)[0] == 0
    code, out = _run(capsys, "event", "sent", COMPANY, "--role", ROLE, "--today", send_day)
    assert code == 0
    assert f"updated: {COMPANY} — {ROLE} · applied" in out
    _, rows = read_table((ws / "pipeline.md").read_text(encoding="utf-8"))
    row = next(r for r in rows if r["Company"] == COMPANY)
    assert row["Stage"] == "applied"
    assert row["Applied"] == send_day
    assert row["Next action"] == "Follow up if no reply"
    assert row["Due"] == expected_due
    assert "sent: manual via unknown" in row["Notes"]


def test_weekly_cap_checks_and_missing_cap_note(ws, capsys):
    _set_profile_field(ws, "Weekly application cap", "1 targeted application")
    pipe = ws / "pipeline.md"
    cols, rows = read_table(pipe.read_text(encoding="utf-8"))
    rows[1]["Applied"] = "2026-09-29"
    from _common import write_table
    pipe.write_text(write_table(pipe.read_text(encoding="utf-8"), cols, rows), encoding="utf-8")
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert "weekly application cap" in out.lower()

    _set_profile_field(ws, "Weekly application cap", "(scales with your hours)")
    code, out2 = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    assert "skipping cap check" in out2


def test_start_refuses_missing_posting_url_or_resume(ws, capsys):
    _set_posting_url(ws, "")
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert "url" in out.lower()

    _set_posting_url(ws, "https://careers.harbourpayments.example/jobs/senior-backend-engineer")
    (ws / "resumes" / "harbour-backend-v1.docx").unlink()
    out2 = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert "resume" in out2.lower()


def test_letter_is_included_in_packet_when_present(ws, capsys):
    (ws / "letters").mkdir(exist_ok=True)
    letter = ws / "letters" / f"{SLUG}-v1.md"
    letter.write_text("Dear hiring team,\n", encoding="utf-8")
    code, _ = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    assert any(r["Question as the form shows it"] == "Cover letter" and r["Answer"] == f"letters/{SLUG}-v1.md" for r in rows)


def test_approve_refuses_when_check_fails_and_event_filling_requires_approval(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(
        ws,
        "https://boards.greenhouse.io/harbourpayments/jobs/4012345",
        screening_questions=["Describe a distributed system you scaled"],
    )
    _set_profile_field(ws, "Apply modes allowed", "manual, fill, auto")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "auto", "--today", TODAY)[0] == 0
    out_app = _run_refusal(ws, capsys, "approve", COMPANY, "--role", ROLE)
    assert "needs-input" in out_app
    out_fill = _run_refusal(ws, capsys, "event", "filling", COMPANY, "--role", ROLE)
    assert "no approval record" in out_fill


def test_auto_mode_submitted_to_sent_and_unconfirmed(ws, capsys, monkeypatch):
    _start_auto_ready(ws, capsys, monkeypatch)
    assert _run(capsys, "event", "submitting", COMPANY, "--role", ROLE)[0] == 0
    assert _run(capsys, "event", "submitted", COMPANY, "--role", ROLE)[0] == 0
    code, out = _run(capsys, "event", "sent", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0
    assert f"updated: {COMPANY} — {ROLE} · applied" in out
    assert "state: sent" in _run(capsys, "status", COMPANY, "--role", ROLE)[1]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_shared_mode_writes_into_person_workspace(tmp_path):
    repo = tmp_path / "repo"
    home = tmp_path / "home"
    home.mkdir()
    shutil.copytree(ROOT / "skills" / "job-hunting", repo / "skills" / "job-hunting",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    scripts = repo / "skills" / "job-hunting" / "scripts"
    drop = {"JOB_HUNT_DIR", "JH_PERSON", "CLAUDE_CODE_SESSION_ID"}
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env.update({"HOME": str(home), "USERPROFILE": str(home)})
    subprocess.run([sys.executable, str(scripts / "people.py"), "add", "Alice"],
                   cwd=repo, env=env, check=True, capture_output=True, text=True)
    shutil.copytree(APPLY_WS, repo / "people" / "alice", dirs_exist_ok=True)
    r = subprocess.run(
        [sys.executable, str(scripts / "apply.py"), "start", COMPANY, "--role", ROLE, "--today", TODAY],
        cwd=repo, env={**env, "JH_PERSON": "alice"}, capture_output=True, text=True, encoding="utf-8",
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert (repo / "people" / "alice" / "applications" / SLUG / "packet.md").is_file()
    assert (repo / "people" / "alice" / "applications" / SLUG / "attempt.json").is_file()


@pytest.mark.parametrize("source", [
    "answers: Relocation",
    "answers: Tell me about yourself",
    "answers: Years in each tool / skill",
    "profile §9",
])
def test_r7_empty_sources_fail_check(ws, capsys, source):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    packet = ws / "applications" / SLUG / "packet.md"
    packet.write_text(packet.read_text(encoding="utf-8").replace("| profile §1 | ready |", f"| {source} | ready |", 1), encoding="utf-8")
    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "not contained in" in out


def test_r7_template_placeholder_standing_fails_check(ws, capsys):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    answers = ws / "answers.md"
    answers.write_text(
        answers.read_text(encoding="utf-8")
        .replace("- **Privacy and terms consent boxes:** Agree", "- **Privacy and terms consent boxes:** (agree, or ask me each time)")
        .replace("- **Demographic and self-identification questions:** prefer not to say", "- **Demographic and self-identification questions:** (your answer, or \"prefer not to say\")"),
        encoding="utf-8",
    )
    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "not contained in" in out


@pytest.mark.parametrize("bad_payload", [
    "{not json",
    json.dumps({"events": [{"time": "2026-10-01T00:00:00+00:00"}], "approvals": []}),
    json.dumps({"events": ["bad"], "approvals": []}),
    json.dumps({"events": [{"state": "bogus", "time": "2026-10-01T00:00:00+00:00"}], "approvals": []}),
    json.dumps({"events": [{"state": "prepared", "time": 123}], "approvals": []}),
    json.dumps({"events": [{"state": "prepared", "time": "2026-10-01T00:00:00+00:00"}], "approvals": "bad"}),
    json.dumps({"events": [{"state": "prepared", "time": "2026-10-01T00:00:00+00:00"}], "approvals": [{"packet_sha256": "abc"}]}),
    json.dumps({"mode": "bogus", "events": [{"state": "prepared", "time": "2026-10-01T00:00:00+00:00"}], "approvals": []}),
])
def test_r7_damaged_attempt_json_fails_closed(ws, capsys, bad_payload):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    (ws / "applications" / SLUG / "attempt.json").write_text(bad_payload, encoding="utf-8")
    for argv in (
        ("start", COMPANY, "--role", ROLE, "--today", TODAY),
        ("check", COMPANY, "--role", ROLE),
        ("approve", COMPANY, "--role", ROLE),
        ("event", "handed_over", COMPANY, "--role", ROLE),
        ("status", COMPANY, "--role", ROLE),
    ):
        out = _run_refusal(ws, capsys, *argv)
        assert "attempt.json is damaged:" in out


def test_r7_journal_mode_override_and_non_resume_file_refused(ws, capsys):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    journal_path = ws / "applications" / SLUG / "attempt.json"
    j = json.loads(journal_path.read_text(encoding="utf-8"))
    assert "mode" not in j
    j["mode"] = "auto"
    journal_path.write_text(json.dumps(j, indent=2), encoding="utf-8")
    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0
    out = _run_refusal(ws, capsys, "event", "filling", COMPANY, "--role", ROLE)
    assert "manual mode" in out

    packet = ws / "applications" / SLUG / "packet.md"
    import hashlib
    from _common import parse_frontmatter
    profile_sha = hashlib.sha256((ws / "profile.md").read_bytes()).hexdigest()
    old_sha = parse_frontmatter(packet.read_text(encoding="utf-8"))["resume_sha256"]
    packet.write_text(
        packet.read_text(encoding="utf-8")
        .replace("resume: resumes/harbour-backend-v1.docx", "resume: profile.md")
        .replace(f"resume_sha256: {old_sha}", f"resume_sha256: {profile_sha}"),
        encoding="utf-8",
    )
    out2 = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "resumes/" in out2


def test_r7_resume_and_letter_tampered_or_gate_revoked_after_approve(ws, capsys, monkeypatch):
    (ws / "letters").mkdir(exist_ok=True)
    letter = ws / "letters" / f"{SLUG}-v1.md"
    letter.write_text("Dear Harbour team,\n", encoding="utf-8")
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill, auto")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "auto", "--today", TODAY)[0] == 0
    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0

    j = json.loads((ws / "applications" / SLUG / "attempt.json").read_text(encoding="utf-8"))
    assert len(j["approvals"][-1]["resume_sha256"]) == 64
    assert len(j["approvals"][-1]["letter_sha256"]) == 64

    orig_resume = (ws / "resumes" / "harbour-backend-v1.docx").read_bytes()
    (ws / "resumes" / "harbour-backend-v1.docx").write_bytes(b"tampered")
    out_r = _run_refusal(ws, capsys, "event", "filling", COMPANY, "--role", ROLE)
    assert "resume_sha256 mismatch" in out_r
    (ws / "resumes" / "harbour-backend-v1.docx").write_bytes(orig_resume)

    letter.write_text("Tampered letter\n", encoding="utf-8")
    out_l = _run_refusal(ws, capsys, "event", "filling", COMPANY, "--role", ROLE)
    assert "letter changed" in out_l
    letter.write_text("Dear Harbour team,\n", encoding="utf-8")

    _set_profile_field(ws, "Apply modes allowed", "manual")
    out_m = _run_refusal(ws, capsys, "event", "filling", COMPANY, "--role", ROLE)
    assert "Apply modes allowed" in out_m
    _set_profile_field(ws, "Apply modes allowed", "manual, fill, auto")

    assert _run(capsys, "event", "filling", COMPANY, "--role", ROLE)[0] == 0
    assert _run(capsys, "event", "ready", COMPANY, "--role", ROLE)[0] == 0
    _patch_platform(monkeypatch, "greenhouse", verified_on=None)
    out_p = _run_refusal(ws, capsys, "event", "submitting", COMPANY, "--role", ROLE)
    assert "effective ceiling" in out_p


@pytest.mark.parametrize("line", [
    "manual (never auto, no fill)",
    "manual — do not auto-submit",
    "manual, bogus",
    "manual,",
])
def test_r7_apply_modes_allowed_rejects_prose_and_warns(ws, capsys, monkeypatch, line):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", line)
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", TODAY)
    assert "Apply modes allowed" in out
    assert "warning:" in out

    code, out_m = _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "manual", "--today", TODAY)
    assert code == 0
    assert "Apply modes allowed" in out_m and "warning:" in out_m


def test_r7_future_board_acceptance_date_refused(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "jobstreet", verified_on="2026-12-02", terms_date="2026-12-02")
    _set_posting_url(ws, "https://my.jobstreet.com/job/94655291")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill")
    _set_profile_field(ws, "Boards accepted despite their terms", "jobstreet (2099-12-31)")
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", TODAY)
    assert "in the future" in out


def test_r7_orphan_files_without_journal_refused_on_start(ws, capsys):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    (ws / "applications" / SLUG / "attempt.json").unlink()
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert "attempt files exist without a journal; inspect applications/" in out
    assert (ws / "applications" / SLUG / "packet.md").is_file()


def test_r8_event_stopped_always_reachable_after_rebuild_or_missing_hash(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill, auto")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "auto", "--today", TODAY)[0] == 0

    (ws / "resumes" / "harbour-backend-v1.docx").write_bytes(b"rebuilt-docx-bytes")
    code, out = _run(capsys, "event", "stopped", COMPANY, "--role", ROLE, "--note", "rebuilt resume")
    assert code == 0, out

    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "auto", "--today", TODAY)[0] == 0
    packet = ws / "applications" / SLUG / "packet.md"
    lines = [ln for ln in packet.read_text(encoding="utf-8").splitlines() if not ln.startswith("resume_sha256:")]
    packet.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code2, out2 = _run(capsys, "event", "stopped", COMPANY, "--role", ROLE)
    assert code2 == 0, out2


def test_r8_rebuild_update_hash_and_reapprove_allows_filling(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill, auto")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "auto", "--today", TODAY)[0] == 0
    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0

    import hashlib
    from _common import parse_frontmatter
    new_bytes = b"rebuilt-v2-docx"
    (ws / "resumes" / "harbour-backend-v1.docx").write_bytes(new_bytes)
    new_sha = hashlib.sha256(new_bytes).hexdigest()
    packet = ws / "applications" / SLUG / "packet.md"
    old_sha = parse_frontmatter(packet.read_text(encoding="utf-8"))["resume_sha256"]
    packet.write_text(packet.read_text(encoding="utf-8").replace(old_sha, new_sha), encoding="utf-8")

    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0
    assert "approval: present (matching)" in _run(capsys, "status", COMPANY, "--role", ROLE)[1]
    code, out = _run(capsys, "event", "filling", COMPANY, "--role", ROLE)
    assert code == 0, out


def test_r8_status_and_event_agree_when_approval_lacks_resume_sha256(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill, auto")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "auto", "--today", TODAY)[0] == 0
    assert _run(capsys, "approve", COMPANY, "--role", ROLE)[0] == 0

    jpath = ws / "applications" / SLUG / "attempt.json"
    j = json.loads(jpath.read_text(encoding="utf-8"))
    j["approvals"][-1].pop("resume_sha256")
    jpath.write_text(json.dumps(j, indent=2), encoding="utf-8")

    assert "approval: present (not matching)" in _run(capsys, "status", COMPANY, "--role", ROLE)[1]
    out = _run_refusal(ws, capsys, "event", "filling", COMPANY, "--role", ROLE)
    assert "resume changed since approval" in out


@pytest.mark.parametrize("section_body", [
    "### Notes\n",
    "---\n",
])
def test_r8_containment_rejects_subheading_and_hr_only_sections(ws, capsys, section_body):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    answers = ws / "answers.md"
    answers.write_text(answers.read_text(encoding="utf-8") + f"\n## Custom\n{section_body}", encoding="utf-8")
    packet = ws / "applications" / SLUG / "packet.md"
    packet.write_text(
        packet.read_text(encoding="utf-8").replace("| profile §1 | ready |", "| answers: Custom | ready |", 1),
        encoding="utf-8",
    )
    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "not contained in" in out


def test_r8_containment_allows_none_na_and_template_default_and_rejects_brackets(ws, capsys):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    answers = ws / "answers.md"
    answers.write_text(
        answers.read_text(encoding="utf-8") + "\n## Restrictions\n- None\n\n## Secondary\n- N/A\n",
        encoding="utf-8",
    )
    packet = ws / "applications" / SLUG / "packet.md"
    base = packet.read_text(encoding="utf-8")
    packet.write_text(
        base
        + "| 97 | Restrictions | text | None | answers: Restrictions | ready |\n"
        + "| 98 | Secondary | text | N/A | answers: Secondary | ready |\n"
        + "| 99 | Modes | text | manual | profile §3 | ready |\n",
        encoding="utf-8",
    )
    code, out = _run(capsys, "check", COMPANY, "--role", ROLE)
    assert code == 0, out

    packet.write_text(
        base + "| 99 | Modes | text | [Your Name] | profile §1 | ready |\n",
        encoding="utf-8",
    )
    out2 = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "without a real Answer" in out2


def test_r8_apply_modes_allowed_accepts_dated_format(ws, capsys, monkeypatch):
    _patch_platform(monkeypatch, "greenhouse", verified_on="2026-12-02")
    _set_posting_url(ws, "https://boards.greenhouse.io/harbourpayments/jobs/4012345")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill (2026-12-02)")
    code, out = _run(capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", "2026-12-02")
    assert code == 0, out
    assert "warning:" not in out


@pytest.mark.parametrize("line", [
    "not jobstreet (2026-12-02)",
    "unknownboard (2026-12-02)",
    "jobstreet (2026-12-02) except auto",
])
def test_r8_boards_accepted_rejects_prose_and_unknown_boards(ws, capsys, monkeypatch, line):
    _patch_platform(monkeypatch, "jobstreet", verified_on="2026-12-02", terms_date="2026-12-02")
    _set_posting_url(ws, "https://my.jobstreet.com/job/94655291")
    _set_profile_field(ws, "Apply modes allowed", "manual, fill")
    _set_profile_field(ws, "Boards accepted despite their terms", line)
    out = _run_refusal(ws, capsys, "start", COMPANY, "--role", ROLE, "--mode", "fill", "--today", "2026-12-02")
    assert "Boards accepted despite their terms" in out
    assert "warning:" in out


def _replace_answers_section(ws: pathlib.Path, heading: str, body: str) -> None:
    p = ws / "answers.md"
    lines = p.read_text(encoding="utf-8").splitlines()
    out, skipping = [], False
    for line in lines:
        if line.strip() == f"## {heading}":
            out.append(line)
            out.extend(body.splitlines())
            skipping = True
        elif skipping and line.startswith("## "):
            skipping = False
            out.append(line)
        elif not skipping:
            out.append(line)
    p.write_text("\n".join(out) + "\n", encoding="utf-8")


@pytest.mark.parametrize("heading, body", [
    ("Notice period / earliest start", "- **Notice period:** 1 month (Moneta Pay contract)"),
    ("Notice period / earliest start", "- **Standard:** 1 month\n- **Buyout:** 2 weeks"),
    ("Notice period / earliest start", "- **1 month** (Moneta Pay contract)"),
    ("Notice period / earliest start", "1. 1 month standard notice\n2. Negotiable to 2 weeks"),
    ("Notice period / earliest start", "+ 1 month standard notice"),
    ("Notice period / earliest start", "### Current contract\n- 1 month notice"),
    ("Notice period / earliest start", "1 month\n---\nNegotiable"),
    ("Work authorization", "| Country | Status | Notes |\n|---|---|---|\n| Malaysia | Citizen | Local |\n| Singapore | Visa needed | EP |"),
    ("Work authorization", "| Country | Status |\n|---|---|\n| Malaysia | Citizen |\n| Singapore | |\n| UK | Visa needed |"),
    ("Expected salary", "| Market | Single number | Range |\n|---|---|---|\n| MY | RM 11,000 \\| SGD 3,500 | RM 10,000–12,500 |"),
])
def test_r9_start_and_check_agree_on_all_answers_formats(ws, capsys, heading, body):
    _replace_answers_section(ws, heading, body)
    code, out = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0, out
    code2, out2 = _run(capsys, "check", COMPANY, "--role", ROLE)
    assert code2 == 0, out2


@pytest.mark.parametrize("heading, body, row_q", [
    ("Notice period / earliest start", "### Notes\n", "Notice period"),
    ("Notice period / earliest start", "---\n", "Notice period"),
    ("Work authorization", "| Country | Status |\n|---|---|\n| Singapore | |\n", "Work authorization"),
])
def test_r9_unextractable_sections_become_needs_input(ws, capsys, heading, body, row_q):
    _replace_answers_section(ws, heading, body)
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    target = next(r for r in rows if r["Question as the form shows it"] == row_q)
    assert target["Status"] == "needs-input"
    assert target["Answer"] == ""
    out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert row_q in out


def test_r9_containment_requires_whole_word_tokens(ws, capsys):
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    packet = ws / "applications" / SLUG / "packet.md"
    base = packet.read_text(encoding="utf-8")

    packet.write_text(
        base.replace("| prefer not to say | answers: Standing form answers | standing |", "| no | answers: Standing form answers | standing |"),
        encoding="utf-8",
    )
    out1 = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "Demographic and self-identification questions" in out1

    packet.write_text(base.replace("| Arif Rahman | profile §1 | ready |", "| a | profile §1 | ready |"), encoding="utf-8")
    out2 = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
    assert "Full name" in out2


def test_r11_screening_questions_require_exact_heading_match(ws, capsys):
    _set_posting_url(
        ws,
        "https://careers.harbourpayments.example/jobs/senior-backend-engineer",
        screening_questions=[
            "What is your current salary?",
            "Do you require visa sponsorship to work in Singapore?",
        ],
    )
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    by_q = {r["Question as the form shows it"]: r for r in rows}
    assert by_q["What is your current salary?"]["Status"] == "needs-input"
    assert by_q["What is your current salary?"]["Answer"] == ""
    assert by_q["Do you require visa sponsorship to work in Singapore?"]["Status"] == "needs-input"
    assert by_q["Do you require visa sponsorship to work in Singapore?"]["Answer"] == ""

    shutil.rmtree(ws / "applications" / SLUG)
    answers = ws / "answers.md"
    answers.write_text(
        answers.read_text(encoding="utf-8") + "\n## What is your current salary?\n- RM 9,500\n",
        encoding="utf-8",
    )
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    _, rows2 = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    by_q2 = {r["Question as the form shows it"]: r for r in rows2}
    assert by_q2["What is your current salary?"]["Status"] == "ready"
    assert by_q2["What is your current salary?"]["Answer"] == "RM 9,500"
    assert by_q2["What is your current salary?"]["Source"] == "answers: What is your current salary?"
    assert by_q2["Do you require visa sponsorship to work in Singapore?"]["Status"] == "needs-input"


def test_r11_heading_names_case_insensitive_in_start_and_check(ws, capsys):
    answers = ws / "answers.md"
    answers.write_text(
        answers.read_text(encoding="utf-8").replace("## Standing form answers", "## Standing Form Answers"),
        encoding="utf-8",
    )
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    code, out = _run(capsys, "check", COMPANY, "--role", ROLE)
    assert code == 0, out

    packet = ws / "applications" / SLUG / "packet.md"
    packet.write_text(
        packet.read_text(encoding="utf-8")
        .replace("answers: Work authorization", "answers: work authorization")
        .replace("answers: Expected salary", "answers: EXPECTED SALARY"),
        encoding="utf-8",
    )
    code2, out2 = _run(capsys, "check", COMPANY, "--role", ROLE)
    assert code2 == 0, out2


@pytest.mark.parametrize("setup_fn, row_q", [
    (lambda w: _replace_answers_section(w, "Notice period / earliest start", "+ **Notice period:** (e.g. 1 month)"), "Notice period"),
    (lambda w: _replace_answers_section(w, "Notice period / earliest start", "1. **Notice period:** (TBD)"), "Notice period"),
    (lambda w: _replace_answers_section(w, "Notice period / earliest start", "- Notice period:"), "Notice period"),
    (lambda w: _set_profile_field(w, "Name", "..."), "Full name"),
    (lambda w: _set_profile_field(w, "Name", "--"), "Full name"),
    (lambda w: _set_profile_field(w, "Name", "?"), "Full name"),
    (lambda w: _replace_answers_section(w, "Standing form answers", "- **Privacy and terms consent boxes:** ...\n- **Demographic and self-identification questions:** prefer not to say"), "Privacy and terms consent boxes"),
    (lambda w: _replace_answers_section(w, "Standing form answers", "- **Privacy and terms consent boxes:** --\n- **Demographic and self-identification questions:** prefer not to say"), "Privacy and terms consent boxes"),
    (lambda w: _replace_answers_section(w, "Standing form answers", "- **Privacy and terms consent boxes:** ?\n- **Demographic and self-identification questions:** prefer not to say"), "Privacy and terms consent boxes"),
])
def test_r11_unfilled_prompts_and_punctuation_become_needs_input(ws, capsys, setup_fn, row_q):
    setup_fn(ws)
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    target = next(r for r in rows if r["Question as the form shows it"] == row_q)
    assert target["Status"] == "needs-input"
    assert target["Answer"] == ""


def test_r11_nfc_normalization_and_currency_tokens(ws, capsys):
    _replace_answers_section(
        ws,
        "Expected salary",
        "| Market | Single number | Range |\n|---|---|---|\n| MY | RM 8,000 | RM 7,500–9,000 |\n| SG | S$6,500 | S$6,000–7,000 |",
    )
    _replace_answers_section(ws, "Notice period / earliest start", "- café, résumé")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0

    packet = ws / "applications" / SLUG / "packet.md"
    base = packet.read_text(encoding="utf-8")

    for bad_salary in ("$8,000", "$6,500", "£8,000", "€8,000"):
        packet.write_text(base.replace("| RM 8,000 | answers: Expected salary |", f"| {bad_salary} | answers: Expected salary |"), encoding="utf-8")
        out = _run_refusal(ws, capsys, "check", COMPANY, "--role", ROLE)
        assert "Expected salary" in out

    packet.write_text(base.replace("| RM 8,000 | answers: Expected salary |", "| S$6,500 | answers: Expected salary |"), encoding="utf-8")
    assert _run(capsys, "check", COMPANY, "--role", ROLE)[0] == 0

    packet.write_text(
        base.replace("| café, résumé | answers: Notice period / earliest start |", "| cafe\u0301, re\u0301sume\u0301 | answers: Notice period / earliest start |"),
        encoding="utf-8",
    )
    assert _run(capsys, "check", COMPANY, "--role", ROLE)[0] == 0


def test_r11_find_resume_build_strips_resumes_prefix_case_insensitively(ws, capsys):
    pipe = ws / "pipeline.md"
    pipe.write_text(pipe.read_text(encoding="utf-8").replace("harbour-backend-v1.md", "Resumes/harbour-backend-v1.docx"), encoding="utf-8")
    assert _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)[0] == 0
    assert _run(capsys, "check", COMPANY, "--role", ROLE)[0] == 0


@pytest.mark.parametrize("with_legacy_line", [False, True])
def test_ai_help_row_is_person_only_and_ignores_legacy_answers_line(ws, capsys, with_legacy_line):
    answers = ws / "answers.md"
    legacy_line = "- **Did AI help with this application:** Yes when the agent fills the form"
    lines = [ln for ln in answers.read_text(encoding="utf-8").splitlines() if "Did AI help" not in ln]
    if with_legacy_line:
        lines.append(legacy_line)
    answers.write_text("\n".join(lines) + "\n", encoding="utf-8")

    code, out = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0, out
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    questions = [r["Question as the form shows it"] for r in rows]
    demo_idx = questions.index("Demographic and self-identification questions")
    ai_idx = questions.index("Did AI help with this application?")
    assert ai_idx > demo_idx
    ai_row = rows[ai_idx]
    assert ai_row["Field type"] == "yes-no"
    assert ai_row["Answer"] == ""
    assert ai_row["Source"] == ""
    assert ai_row["Status"] == "person-only"

    code2, out2 = _run(capsys, "check", COMPANY, "--role", ROLE)
    assert code2 == 0, out2


@pytest.mark.parametrize("question", [
    "Did AI help with this application?",
    "Did you use ChatGPT or other generative AI tools?",
    "Did you use A.I. tools?",
])
def test_posting_ai_screening_question_deduped_and_person_only(ws, capsys, question):
    _set_posting_url(
        ws,
        "https://careers.harbourpayments.example/jobs/senior-backend-engineer",
        screening_questions=[question],
    )
    answers = ws / "answers.md"
    answers.write_text(
        answers.read_text(encoding="utf-8") + f"\n## {question}\n- Yes\n",
        encoding="utf-8",
    )
    code, out = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0, out
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    ai_rows = [
        r for r in rows
        if r["Question as the form shows it"] in {question, "Did AI help with this application?"}
    ]
    assert len(ai_rows) == 1
    assert ai_rows[0]["Question as the form shows it"] == question
    assert ai_rows[0]["Answer"] == ""
    assert ai_rows[0]["Source"] == ""
    assert ai_rows[0]["Status"] == "person-only"

    code2, out2 = _run(capsys, "check", COMPANY, "--role", ROLE)
    assert code2 == 0, out2


def test_posting_substring_ai_question_not_treated_as_ai_help(ws, capsys):
    question = "Describe your experience with maintaining APIs"
    _set_posting_url(
        ws,
        "https://careers.harbourpayments.example/jobs/senior-backend-engineer",
        screening_questions=[question],
    )
    code, out = _run(capsys, "start", COMPANY, "--role", ROLE, "--today", TODAY)
    assert code == 0, out
    _, rows = read_table((ws / "applications" / SLUG / "packet.md").read_text(encoding="utf-8"))
    by_q = {r["Question as the form shows it"]: r for r in rows}
    assert by_q[question]["Status"] == "needs-input"
    assert by_q["Did AI help with this application?"]["Status"] == "person-only"
    assert by_q["Did AI help with this application?"]["Answer"] == ""
    assert by_q["Did AI help with this application?"]["Source"] == ""
