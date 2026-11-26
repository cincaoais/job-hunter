"""Tests for tracker.py — add/set round-trip, today view, funnel, diagnosis, digest, contacts.

No network and no clock dependency: every date-sensitive assertion pins
`--today 2026-09-16`, which is what `fixtures/pipeline-sample.md` and
`fixtures/contacts-sample.md` are written against.
"""
import datetime
import json
import pathlib
import shutil
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
ASSETS = ROOT / "skills" / "job-hunting" / "assets"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import tracker  # noqa: E402
from _common import read_table  # noqa: E402

TODAY = "2026-09-16"
DATE = datetime.date(2026, 9, 16)


@pytest.fixture
def ws(tmp_path, monkeypatch):
    """An empty-but-initialized workspace (templates copied, like workspace.py init)."""
    shutil.copyfile(ASSETS / "pipeline-template.md", tmp_path / "pipeline.md")
    shutil.copyfile(ASSETS / "contacts-template.md", tmp_path / "contacts.md")
    (tmp_path / "reviews").mkdir()
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def filled(tmp_path, monkeypatch):
    """A workspace holding the 8-row sample pipeline and the sample contacts."""
    shutil.copyfile(FIXTURES / "pipeline-sample.md", tmp_path / "pipeline.md")
    shutil.copyfile(FIXTURES / "contacts-sample.md", tmp_path / "contacts.md")
    (tmp_path / "reviews").mkdir()
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path))
    return tmp_path


def run(capsys, *argv):
    """Run the CLI in-process, returning (exit code, stdout)."""
    code = tracker.main(list(argv))
    return code, capsys.readouterr().out


def pipeline_rows(ws):
    return read_table((ws / "pipeline.md").read_text(encoding="utf-8"))[1]


SAMPLE_ROWS = read_table((FIXTURES / "pipeline-sample.md").read_text(encoding="utf-8"))[1]
SAMPLE_CONTACTS = read_table((FIXTURES / "contacts-sample.md").read_text(encoding="utf-8"))[1]


# --- add / set ---------------------------------------------------------------

def test_add_writes_a_row_with_last_touch_today(ws, capsys):
    code, out = run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer",
                    "--source", "JobStreet", "--channel", "cold", "--next", "Apply with v1 resume",
                    "--due", "2026-09-18", "--today", TODAY)
    assert code == 0, out
    rows = pipeline_rows(ws)
    assert len(rows) == 1
    row = rows[0]
    assert row["Company"] == "Apex Digital"
    assert row["Role"] == "Backend Engineer"
    assert row["Source"] == "JobStreet"
    assert row["Channel"] == "cold"
    assert row["Stage"] == "saved"
    assert row["Next action"] == "Apply with v1 resume"
    assert row["Due"] == "2026-09-18"
    assert row["Last touch"] == TODAY
    assert row["Applied"] == ""  # saved rows were never sent


def test_add_then_set_round_trip(ws, capsys):
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer", "--today", TODAY)
    code, out = run(capsys, "set", "--company", "apex digital", "--stage", "applied",
                    "--next", "Send the one polite nudge", "--due", "2026-09-23",
                    "--resume", "apex-backend-v1.md", "--note", "Applied via board",
                    "--today", "2026-09-17")
    assert code == 0, out
    rows = pipeline_rows(ws)
    assert len(rows) == 1
    row = rows[0]
    assert row["Stage"] == "applied"
    assert row["Next action"] == "Send the one polite nudge"
    assert row["Due"] == "2026-09-23"
    assert row["Resume"] == "apex-backend-v1.md"
    assert row["Applied"] == "2026-09-17"  # filled when the stage leaves `saved`
    assert row["Last touch"] == "2026-09-17"
    assert "Applied via board" in row["Notes"]


def test_set_note_appends_to_existing_notes(ws, capsys):
    run(capsys, "add", "--company", "Apex", "--role", "Backend Engineer",
        "--notes", "first note", "--today", TODAY)
    run(capsys, "set", "--company", "Apex", "--note", "second note", "--today", TODAY)
    assert pipeline_rows(ws)[0]["Notes"] == "first note; second note"


def test_add_existing_pair_updates_instead_of_duplicating(ws, capsys):
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer", "--today", TODAY)
    code, out = run(capsys, "add", "--company", "APEX DIGITAL", "--role", "backend engineer",
                    "--stage", "applied", "--today", TODAY)
    assert code == 0
    assert "updated existing row" in out
    rows = pipeline_rows(ws)
    assert len(rows) == 1
    assert rows[0]["Stage"] == "applied"
    assert rows[0]["Company"] == "Apex Digital"  # original casing kept


def test_add_on_an_existing_row_keeps_the_stage_it_had(ws, capsys):
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer", "--today", TODAY)
    run(capsys, "set", "--company", "Apex Digital", "--stage", "screen", "--today", TODAY)
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer",
        "--source", "LinkedIn", "--today", TODAY)
    row = pipeline_rows(ws)[0]
    assert row["Stage"] == "screen"  # no --stage given -> not reset to saved
    assert row["Source"] == "LinkedIn"


def test_set_bad_stage_exits_2_and_lists_the_vocabulary(ws, capsys):
    run(capsys, "add", "--company", "Apex", "--role", "Backend Engineer", "--today", TODAY)
    code, out = run(capsys, "set", "--company", "Apex", "--stage", "ghosted", "--today", TODAY)
    assert code == 2
    assert "ghosted" in out
    for stage in tracker.STAGES:
        assert stage in out
    assert pipeline_rows(ws)[0]["Stage"] == "saved"  # nothing written


def test_add_bad_stage_exits_2(ws, capsys):
    code, out = run(capsys, "add", "--company", "Apex", "--role", "BE", "--stage", "nope")
    assert code == 2
    assert "nope" in out
    assert pipeline_rows(ws) == []


def test_set_ambiguous_company_lists_candidates_and_exits_2(ws, capsys):
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer", "--today", TODAY)
    run(capsys, "add", "--company", "Apex Digital", "--role", "Platform Engineer", "--today", TODAY)
    code, out = run(capsys, "set", "--company", "Apex Digital", "--stage", "applied", "--today", TODAY)
    assert code == 2
    assert "Backend Engineer" in out and "Platform Engineer" in out
    assert all(r["Stage"] == "saved" for r in pipeline_rows(ws))
    code, out = run(capsys, "set", "--company", "Apex Digital", "--role", "Platform Engineer",
                    "--stage", "applied", "--today", TODAY)
    assert code == 0, out
    stages = {r["Role"]: r["Stage"] for r in pipeline_rows(ws)}
    assert stages == {"Backend Engineer": "saved", "Platform Engineer": "applied"}


def test_set_unknown_company_exits_2(ws, capsys):
    code, out = run(capsys, "set", "--company", "Nowhere", "--stage", "applied", "--today", TODAY)
    assert code == 2
    assert "Nowhere" in out


def test_set_with_nothing_to_change_exits_2(ws, capsys):
    run(capsys, "add", "--company", "Apex", "--role", "BE", "--today", TODAY)
    code, out = run(capsys, "set", "--company", "Apex", "--today", TODAY)
    assert code == 2
    assert "nothing to set" in out.lower()


def test_applied_stays_empty_when_a_saved_row_is_closed(ws, capsys):
    run(capsys, "add", "--company", "Apex", "--role", "BE", "--today", TODAY)
    run(capsys, "set", "--company", "Apex", "--stage", "cold", "--today", TODAY)
    row = pipeline_rows(ws)[0]
    assert (row["Stage"], row["Applied"]) == ("cold", "")
    run(capsys, "set", "--company", "Apex", "--stage", "screen", "--today", TODAY)
    assert pipeline_rows(ws)[0]["Applied"] == TODAY  # an open sent stage does back-fill


def test_bad_date_exits_2(ws, capsys):
    code, out = run(capsys, "add", "--company", "Apex", "--role", "BE", "--due", "18/09/2026")
    assert code == 2
    assert "YYYY-MM-DD" in out


# --- today view --------------------------------------------------------------

def test_today_view_lists_the_planted_rows(filled, capsys):
    code, report = run(capsys, "today", "--today", TODAY)
    assert code == 0
    sections = {}
    current = None
    for line in report.splitlines():
        if line.startswith("**"):
            current = line.strip("*").split(" (")[0]
            sections[current] = []
        elif line.startswith("- ") and current:
            sections[current].append(line)

    def body(name):
        return "\n".join(sections[name])

    assert "Apex Digital" in body("Overdue")
    assert "Nimbus Logistics" in body("Due today")
    assert "Selangor Cloud" in body("Interviews within 7 days")
    assert "**Interviews within 7 days (1)** — due in the next 7 days" in report
    stale = body("Stale")
    assert "Harbour Fintech" in stale
    assert "Apex Digital" not in stale  # last touch is exactly 7 days old
    assert "Pulse Retail" not in stale  # 25 days silent: listed once, under Auto-cold
    cold = body("Auto-cold candidates")
    assert "Pulse Retail" in cold and "Harbour Fintech" not in cold
    assert 'tracker.py set --company "Pulse Retail" --role "Backend Engineer" --stage cold' in cold
    assert "Aisyah Rahman" in body("Contacts due")
    assert "Daniel Lim" not in report and "Priya Nair" not in report
    assert "search_jobs.py --days 2" in report
    for company in ("Orion Systems", "Kuala Data", "Straits Media"):  # closed and saved rows
        assert company not in report
    assert "Rows to fix" not in report


def test_today_view_of_an_empty_pipeline_says_nothing_due(ws, capsys):
    out = run(capsys, "today", "--today", TODAY)[1]
    assert "Nothing due — run search_jobs.py --days 2 for fresh postings." in out
    assert "Overdue" not in out


def test_today_json_lists_the_planted_rows(filled, capsys):
    data = json.loads(run(capsys, "today", "--today", TODAY, "--json")[1])
    assert data["date"] == TODAY
    assert [r["Company"] for r in data["overdue"]] == ["Apex Digital"]
    assert [r["Company"] for r in data["due_today"]] == ["Nimbus Logistics"]
    assert [r["Company"] for r in data["interviews"]] == ["Selangor Cloud"]
    assert [r["Company"] for r in data["stale"]] == ["Harbour Fintech"]
    assert [r["Company"] for r in data["auto_cold"]] == ["Pulse Retail"]
    assert [c["Name"] for c in data["contacts_due"]] == ["Aisyah Rahman"]


@pytest.mark.parametrize("due, debriefed, listed", [
    ("2026-09-15", False, True),   # yesterday, no debrief
    ("2026-09-15", True, False),   # debriefed
    ("2026-09-06", False, False),  # 10 days late: plain overdue
])
def test_today_view_lists_a_debrief_due_only_for_a_recent_undebriefed_interview(ws, capsys, due, debriefed, listed):
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer",
        "--stage", "interview", "--due", due, "--today", TODAY)
    if debriefed:
        folder = ws / "interviews" / "apex-digital-backend-engineer"
        folder.mkdir(parents=True)
        (folder / f"{due}-debrief-technical.md").write_text("x", encoding="utf-8")
    out = run(capsys, "today", "--today", TODAY)[1]
    assert ("**Debriefs due (1)**" in out and "/job-hunter:interview debrief" in out) is listed
    assert ("**Overdue" in out) is (not listed)


def test_debriefs_due_line_shows_the_next_action(ws, capsys):
    # A past-due interview-stage row may carry a non-interview action; it must stay visible.
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer",
        "--stage", "interview", "--due", "2026-09-15", "--next", "Email recruiter for update",
        "--today", TODAY)
    code, out = run(capsys, "today", "--today", TODAY)
    assert code == 0
    line = next(l for l in out.splitlines() if "Apex Digital" in l)
    assert "Email recruiter for update" in line and "/job-hunter:interview debrief" in line


def test_a_debrief_filed_by_interview_py_is_found_for_a_row_with_no_letters_in_its_name(ws, capsys):
    import interview
    run(capsys, "add", "--company", "\U0001F680", "--role", "\u2728", "--stage", "interview",
        "--due", "2026-09-15", "--today", TODAY)
    assert "**Debriefs due (1)**" in run(capsys, "today", "--today", TODAY)[1]
    assert interview.main(["new", "--kind", "debrief", "--company", "\U0001F680", "--role", "\u2728",
                           "--round-type", "technical", "--date", "2026-09-15"]) == 0
    assert "Debriefs due" not in run(capsys, "today", "--today", TODAY)[1]


def test_malformed_dates_are_listed_instead_of_dropping_the_row_silently(ws, capsys):
    def row(columns, **cells):
        return {**dict.fromkeys(columns, ""), **cells}

    pipeline = ws / "pipeline.md"
    rows = [row(tracker.PIPELINE_COLUMNS, Company="Apex Digital", Role="Backend", Stage="applied",
                Due="2026-9-15", **{"Last touch": "2026-09-10"}),
            row(tracker.PIPELINE_COLUMNS, Company="Pulse Retail", Role="Backend", Stage="rejected",
                Due="soon", **{"Last touch": "2026-09-10"}),
            row(tracker.PIPELINE_COLUMNS, Company="Nimbus", Role="Backend", Stage="screen",
                Due="2026-09-30", **{"Last touch": "yesterday"})]
    pipeline.write_text(tracker.write_table(pipeline.read_text(encoding="utf-8"), tracker.PIPELINE_COLUMNS, rows),
                        encoding="utf-8")
    contacts = [row(tracker.CONTACT_COLUMNS, Name="Aisyah", **{"Next touch": "next week"})]
    (ws / "contacts.md").write_text(tracker.write_table("", tracker.CONTACT_COLUMNS, contacts), encoding="utf-8")
    out = run(capsys, "today", "--today", TODAY)[1]
    assert "**Rows to fix (3)**" in out
    assert "- Apex Digital — Backend · Due '2026-9-15'" in out
    assert "- Nimbus — Backend · Last touch 'yesterday'" in out
    assert "- Aisyah · Next touch 'next week'" in out
    assert "Pulse Retail" not in out  # closed rows are not shown
    data = json.loads(run(capsys, "today", "--today", TODAY, "--json")[1])
    assert [d["field"] for d in data["rows_to_fix"]] == ["Due", "Last touch", "Next touch"]


def test_an_open_row_with_an_unknown_stage_or_no_date_is_listed_not_dropped(ws, capsys):
    def row(**cells):
        return {**dict.fromkeys(tracker.PIPELINE_COLUMNS, ""), "Role": "Backend", **cells}

    pipeline = ws / "pipeline.md"
    rows = [row(Company="Apex Digital", Stage="interviewing", **{"Last touch": "2026-09-10"}),
            row(Company="Nimbus", Stage="applied", Applied="2026-08-20"),
            row(Company="Pulse Retail", Stage="applied"),
            row(Company="Orion", Stage="rejected")]
    pipeline.write_text(tracker.write_table(pipeline.read_text(encoding="utf-8"), tracker.PIPELINE_COLUMNS, rows),
                        encoding="utf-8")
    out = run(capsys, "today", "--today", TODAY)[1]
    assert "**Rows to fix (2)**" in out
    assert "- Apex Digital — Backend · Stage 'interviewing' → use one of: " in out
    assert "- Pulse Retail — Backend · no Last touch or Applied date → set Last touch" in out
    assert "Orion" not in out  # closed rows are not shown
    assert "applied 2026-08-20 (27 days ago) → `" in out  # Applied stands in for the blank Last touch
    assert "**Auto-cold candidates (1)**" in out


def test_digest_respects_debrief_files(ws, capsys):
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer",
        "--stage", "interview", "--due", "2026-09-15", "--today", TODAY)
    folder = ws / "interviews" / "apex-digital-backend-engineer"
    folder.mkdir(parents=True)
    (folder / "2026-09-15-debrief-technical.md").write_text("x", encoding="utf-8")
    code, _ = run(capsys, "digest", "--today", TODAY)
    assert code == 0
    review = (ws / "reviews" / f"{TODAY}.md").read_text(encoding="utf-8")
    assert "Debriefs due" not in review


# --- today view: profile, growth plan, market pulse, weekly review -------------

GROWTH_HEAD = "| Skill | Kind | Why (evidence, as of) | Level now | Proof artifact | Due | Status |\n|---|---|---|---|---|---|---|\n"
OLD_SOFT_TABLE = ("### Soft skills development\n\n| Skill | Why | Practice actions | Status | Evidence |\n"
                  "|---|---|---|---|---|\n| Presenting | feedback | demo | active | none |\n")


def growth_profile(*rows, criteria="Backend Engineer", old_table=False):
    body = "".join(f"| {skill} | technical | why | none | {proof} | {due} | {status} |\n"
                   for skill, proof, due, status in rows)
    return (f"# Profile\n\n## 2. Target\n- **Desired role(s):** {criteria}\n\n## 9. Tracking\n\n"
            f"### Growth plan\n> note\n\n{GROWTH_HEAD}{body}\n{OLD_SOFT_TABLE if old_table else ''}\n## 10. Notes\n")


GROWTH_ROWS = (
    ("Docker", "dockerised app", "2026-09-15", "active"),     # due yesterday
    ("Pest", "tests PR", "2026-09-19", "planned"),            # in three days
    ("Week", "demo", "2026-09-23", "planned"),                # in exactly seven days
    ("Eight", "demo", "2026-09-24", "planned"),               # in eight days
    ("Redis", "cache layer", "2026-10-16", "planned"),        # in thirty days
    ("SQL", "tuning notes", "2026-09-01", "done"),            # finished
    ("Presenting", "meetup demo", "2026-9-5", "active"),      # malformed
    ("Kubernetes", "cluster", "", "planned"),                 # no date
)


def test_today_command_prints_growth_due_and_reports_the_bad_date(ws, capsys):
    (ws / "profile.md").write_text(growth_profile(*GROWTH_ROWS), encoding="utf-8")
    code, out = run(capsys, "today", "--today", TODAY)
    assert code == 0
    assert "**Growth due (3)**" in out
    assert "- Docker · dockerised app · due 2026-09-15 (1 day late)" in out
    assert "- Pest · tests PR · due 2026-09-19 (in 3 days)" in out
    assert "- Week · demo · due 2026-09-23 (in 7 days)" in out
    assert "Eight" not in out and "Redis" not in out and "SQL" not in out
    assert "- Presenting · Due '2026-9-5' → set YYYY-MM-DD in profile.md §9" in out
    assert "- Kubernetes · no Due → set YYYY-MM-DD in profile.md §9" in out
    data = json.loads(run(capsys, "today", "--today", TODAY, "--json")[1])
    assert [r["Skill"] for r in data["growth_due"]] == ["Docker", "Pest", "Week"]
    assert [r["Skill"] for r in data["growth_bad_due"]] == ["Presenting", "Kubernetes"]
    assert "Profile upgrade" not in out


@pytest.mark.parametrize("profile, expected", [
    (OLD_SOFT_TABLE.join(["# P\n\n", ""]), "the old `Soft skills development` table and no `Growth plan` table"),
    ("# P\n\n## 9. Tracking\n", "no `Growth plan` table"),
    (growth_profile(old_table=True), "the old `Soft skills development` table beside the Growth plan"),
    (growth_profile(), None),
], ids=["old-table", "no-table", "both-tables", "current"])
def test_today_command_names_what_an_old_profile_lacks_once(ws, capsys, profile, expected):
    (ws / "profile.md").write_text(profile, encoding="utf-8")
    out = run(capsys, "today", "--today", TODAY)[1]
    assert out.count("Profile upgrade") == (expected is not None)
    if expected:
        assert f"**Profile upgrade** — profile.md has {expected} — " in out
        assert "Growth due" not in out  # old rows stay invisible until migrated


def test_a_new_workspace_from_the_real_templates_is_quiet(ws, capsys):
    shutil.copyfile(ASSETS / "profile-template.md", ws / "profile.md")
    shutil.copyfile(ASSETS / "market-template.md", ws / "market.md")
    out = run(capsys, "today", "--today", TODAY)[1]
    assert out.strip() == f"## Today — {TODAY}\n\nNothing due — run search_jobs.py --days 2 for fresh postings."
    profile = (ws / "profile.md").read_text(encoding="utf-8")
    (ws / "profile.md").write_text(profile.replace("- **Desired role(s):**", "- **Desired role(s):** Accountant"),
                                   encoding="utf-8")
    assert "**Market pulse** — market.md has never been refreshed" in run(capsys, "today", "--today", TODAY)[1]


@pytest.mark.parametrize("market, expected", [
    (None, "market.md is missing"),
    ("_Last refreshed: —_\n", "has never been refreshed"),
    ("# Market\n", "has never been refreshed"),
    ("_Last refreshed: 2026-9-5_\n", "is not YYYY-MM-DD ('2026-9-5')"),
    ("_Last refreshed: 2026-08-16_\n", "last refreshed 2026-08-16 (31 days ago)"),
    ("_Last refreshed: 2026-08-17_\n", None),
    ("_Last refreshed: 2026-09-16_\n", None),
])
def test_today_command_prints_market_pulse_only_when_the_market_file_is_stale(ws, capsys, market, expected):
    (ws / "profile.md").write_text(growth_profile(), encoding="utf-8")
    if market is not None:
        (ws / "market.md").write_text(market, encoding="utf-8")
    out = run(capsys, "today", "--today", TODAY)[1]
    assert ("**Market pulse** — " in out) is (expected is not None)
    if expected:
        assert expected in out


def test_market_pulse_points_at_a_file_that_exists(ws, capsys):
    (ws / "profile.md").write_text(growth_profile(), encoding="utf-8")
    out = run(capsys, "today", "--today", TODAY)[1]
    assert "workspace.py init" in out and str(tracker.MARKET_PULSE_GUIDE) in out
    assert tracker.MARKET_PULSE_GUIDE.is_file()


def test_market_pulse_waits_for_search_criteria(ws, capsys):
    (ws / "profile.md").write_text(growth_profile(criteria="(e.g. accountant)"), encoding="utf-8")
    assert "Market pulse" not in run(capsys, "today", "--today", TODAY)[1]


def set_review_stamp(ws, stamp):
    path = ws / "pipeline.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(tracker._REVIEW_LINE_RE.sub(f"_Last weekly review: {stamp}_", text), encoding="utf-8")


@pytest.mark.parametrize("stamp, logged, expected", [
    ("—", "2026-09-01", "no weekly review yet"),
    ("—", "2026-09-10", None),   # first row is 6 days old: too early
    ("—", None, None),           # nothing in the pipeline
    ("2026-09-08", "2026-09-10", "last weekly review 2026-09-08 (8 days ago)"),
    ("2026-09-09", "2026-09-10", None),
    ("soon", "2026-09-10", "is not YYYY-MM-DD ('soon')"),
])
def test_today_command_prints_weekly_review_only_when_due(ws, capsys, stamp, logged, expected):
    set_review_stamp(ws, stamp)
    if logged:
        run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer", "--today", logged)
    out = run(capsys, "today", "--today", TODAY)[1]
    assert ("**Weekly review** — " in out) is (expected is not None)
    if expected:
        assert expected in out


@pytest.mark.parametrize("criteria, touched, first_search, expected", [
    (True, None, None, None),            # no search and no dated evidence
    (True, None, None, "nothing is logged yet, 21 days after the first review (2026-08-26)"),
    (True, None, "2026-09-13", None),    # first search 3 days old
    (True, None, "2026-09-03", None),    # first search 13 days ago
    (True, None, "2026-09-02", "nothing is logged yet, 14 days after the first search (2026-09-02)"),
    (False, None, "2026-08-01", None),   # no search criteria on the profile
    (True, "2026-09-03", None, None),
    (True, "2026-09-02", None, "nothing has been logged in 14 days (last activity 2026-09-02)"),
    (True, "2026-08-27", None, "nothing has been logged in 20 days (last activity 2026-08-27)"),
    (True, "2026-09-13", None, None),
    (False, "2026-08-27", None, None),
], ids=["no-search-no-evidence", "no-search-review-21-days", "search-3-days", "search-13-days", "search-14-days", "no-criteria", "logged-13-days", "logged-14-days",
        "logged-20-days", "logged-3-days", "no-criteria-logged"])
def test_today_command_prints_applications_line_only_when_idle(ws, capsys, criteria, touched, first_search, expected):
    (ws / "profile.md").write_text(growth_profile(criteria="Backend Engineer" if criteria else ""), encoding="utf-8")
    if expected and "first review" in expected:
        (ws / "reviews" / "2026-08-26.md").write_text("# review\n", encoding="utf-8")
    if first_search:
        (ws / "seen-jobs.json").write_text(json.dumps({"jobstreet:1": first_search, "jobstreet:2": TODAY}),
                                           encoding="utf-8")
    if touched:
        run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer", "--today", touched)
    out = run(capsys, "today", "--today", TODAY)[1]
    data = json.loads(run(capsys, "today", "--today", TODAY, "--json")[1])
    if expected is None:
        assert "Applications" not in out and data["applications"] is None
    else:
        assert f"**Applications** — {expected}" in out and data["applications"] in out


def test_signal_lines_print_in_the_order_to_act_on_them(ws, capsys):
    (ws / "profile.md").write_text(growth_profile(), encoding="utf-8")
    run(capsys, "add", "--company", "Apex Digital", "--role", "Backend Engineer", "--today", "2026-08-20")
    out = run(capsys, "today", "--today", TODAY)[1]
    order = ["Applications", "Weekly review", "Market pulse"]
    assert all(f"**{t}**" in out for t in order)
    assert sorted(order, key=lambda t: out.index(f"**{t}**")) == order


@pytest.mark.parametrize("status, printed", [
    ("k", "last sent: connect"), ("f", "last sent: follow-up"), ("referral asked", "status: referral asked"),
])
def test_contacts_due_spells_out_the_status(ws, capsys, status, printed):
    run(capsys, "contact", "--name", "Farah Aziz", "--company", "Tenang Pay", "--status", status,
        "--next-touch", "2026-09-15", "--today", "2026-09-10")
    line = next(ln for ln in run(capsys, "today", "--today", TODAY)[1].splitlines() if "Farah Aziz" in ln)
    assert line.endswith(f"next touch 2026-09-15 · {printed}")


def test_digest_review_file_leaves_out_the_nudges(ws, capsys):
    (ws / "profile.md").write_text(growth_profile(*GROWTH_ROWS), encoding="utf-8")
    run(capsys, "digest", "--today", TODAY)
    review = (ws / "reviews" / f"{TODAY}.md").read_text(encoding="utf-8")
    assert "Growth due" not in review and "Market pulse" not in review


# --- funnel ------------------------------------------------------------------

def test_funnel_channel_counts_match_hand_computed():
    f = tracker.funnel(SAMPLE_ROWS)
    by_channel = {r["key"]: r for r in f["channels"]}
    assert set(by_channel) == {"cold", "referral", "recruiter-inbound"}
    cold = by_channel["cold"]
    assert (cold["sent"], cold["responses"], cold["interviews"], cold["offers"]) == (3, 0, 0, 0)
    ref = by_channel["referral"]
    assert (ref["sent"], ref["responses"], ref["interviews"], ref["offers"]) == (2, 2, 1, 0)
    inb = by_channel["recruiter-inbound"]
    assert (inb["sent"], inb["responses"], inb["interviews"], inb["offers"]) == (2, 2, 1, 1)
    assert inb["response_pct"] == 100.0
    assert cold["response_pct"] == 0.0
    total = f["total"]
    assert (total["sent"], total["responses"], total["interviews"], total["offers"]) == (7, 4, 2, 1)


def test_funnel_source_counts_match_hand_computed():
    by_source = {r["key"]: r for r in tracker.funnel(SAMPLE_ROWS)["sources"]}
    assert set(by_source) == {"JobStreet", "LinkedIn", "MCF", "career page"}
    assert (by_source["JobStreet"]["sent"], by_source["JobStreet"]["responses"]) == (2, 0)
    assert (by_source["LinkedIn"]["sent"], by_source["LinkedIn"]["responses"],
            by_source["LinkedIn"]["interviews"]) == (2, 2, 0)
    assert (by_source["MCF"]["sent"], by_source["MCF"]["responses"],
            by_source["MCF"]["offers"]) == (2, 1, 1)
    assert (by_source["career page"]["sent"], by_source["career page"]["interviews"]) == (1, 1)


@pytest.mark.parametrize("notes, counts_as_response", [
    ("Rejected by email after the take-home", True),
    ("replied with a template", True),
    ("some response from the recruiter", True),
    ("no reply after 3 weeks", False),
    ("never replied", False),
    ("closed it myself without response", False),
    ("ghosted", False),
    ("no word, closed it myself", False),
])
def test_funnel_counts_a_rejection_as_a_response_only_when_a_human_answered(notes, counts_as_response):
    rows = [{"Company": "A", "Role": "R", "Source": "S", "Channel": "cold",
             "Stage": "rejected", "Notes": notes}]
    total = tracker.funnel(rows)["total"]
    assert (total["sent"], total["responses"]) == (1, int(counts_as_response))


def test_funnel_counts_stages_a_rejected_row_reached():
    rows = [{"Company": f"C{i}", "Role": "R", "Source": "S", "Channel": "cold",
             "Stage": "rejected", "Notes": "reached: final" if i < 5 else "no reply"}
            for i in range(12)]
    f = tracker.funnel(rows)
    assert f["total"]["interviews"] == 5
    assert f["total"]["responses"] >= 5
    assert tracker.diagnose(f)[0] != "targeting"


def test_set_rejected_records_the_stage_it_reached(ws, capsys):
    run(capsys, "add", "--company", "Apex", "--role", "Backend Engineer",
        "--stage", "interview", "--today", TODAY)
    code, out = run(capsys, "set", "--company", "Apex", "--stage", "rejected", "--today", TODAY)
    assert code == 0, out
    assert "reached: interview" in pipeline_rows(ws)[0]["Notes"]


def test_set_rejected_from_applied_adds_no_reached_note(ws, capsys):
    run(capsys, "add", "--company", "Apex", "--role", "Backend Engineer",
        "--stage", "applied", "--today", TODAY)
    code, out = run(capsys, "set", "--company", "Apex", "--stage", "rejected", "--today", TODAY)
    assert code == 0, out
    assert "reached:" not in pipeline_rows(ws)[0]["Notes"]


def test_funnel_report_has_both_tables_benchmarks_and_leak(filled, capsys):
    code, out = run(capsys, "funnel", "--today", TODAY)
    assert code == 0
    assert "| Channel | Sent | Responses | Interviews | Offers | Response % | Interview % |" in out
    assert "| Source | Sent | Responses | Interviews | Offers | Response % | Interview % |" in out
    assert tracker.BENCHMARKS in out
    assert "Ashby, as of 2025/26" in out and "`market.md` §3, may hold a newer figure" in out
    assert "Leak: too small — " + tracker.FIX_TOO_SMALL in out
    code, out = run(capsys, "funnel", "--today", TODAY, "--json")
    assert json.loads(out)["total"]["sent"] == 7


# --- diagnosis ---------------------------------------------------------------

def counts(sent, responses, interviews, offers):
    return {"sent": sent, "responses": responses, "interviews": interviews, "offers": offers,
            "response_pct": (responses / sent * 100) if sent else 0.0}


@pytest.mark.parametrize("figures, branch", [
    ((20, 1, 0, 0), "targeting"),
    ((12, 5, 0, 0), "screen performance"),
    ((20, 8, 4, 0), "close"),
    ((4, 1, 1, 0), "too small"),
    ((0, 0, 0, 0), "too small"),
    ((9, 9, 5, 0), "too small"),   # would read as `close` at n >= 10
    ((9, 0, 0, 0), "too small"),
    ((20, 10, 5, 2), "healthy"),
    ((10, 2, 1, 1), "healthy"),
])
def test_diagnose_names_the_leak(figures, branch):
    assert tracker.diagnose(counts(*figures))[0] == branch


def test_the_healthy_advice_names_the_cap_on_the_profile_and_no_fixed_number():
    advice = tracker.diagnose(counts(20, 10, 5, 2))[1]
    assert "`Weekly application cap`" in advice and "60/40" in advice
    assert not any(ch.isdigit() for ch in advice.replace("60/40", ""))


def test_diagnose_accepts_a_whole_funnel_dict():
    assert tracker.diagnose(tracker.funnel(SAMPLE_ROWS))[0] == "too small"


# --- digest ------------------------------------------------------------------

def test_digest_writes_the_review_file_and_updates_the_review_line(filled, capsys):
    code, out = run(capsys, "digest", "--today", TODAY)
    assert code == 0, out
    review = filled / "reviews" / f"{TODAY}.md"
    assert review.exists()
    text = review.read_text(encoding="utf-8")
    assert "Leak:" in text
    assert "| Channel | Sent |" in text
    assert "Apex Digital" in text  # the today sections travel with the funnel
    assert str(review) in out
    pipeline = (filled / "pipeline.md").read_text(encoding="utf-8")
    assert f"_Last weekly review: {TODAY}_" in pipeline
    assert "_Last weekly review: 2026-09-07_" not in pipeline
    assert len(pipeline_rows(filled)) == 8  # rows untouched


def test_digest_on_a_fresh_workspace_sets_the_review_line(ws, capsys):
    code, out = run(capsys, "digest", "--today", TODAY)
    assert code == 0, out
    assert f"_Last weekly review: {TODAY}_" in (ws / "pipeline.md").read_text(encoding="utf-8")


# --- contacts ----------------------------------------------------------------

def test_contacts_lists_only_those_due(filled, capsys):
    code, out = run(capsys, "contacts", "--today", TODAY)
    assert code == 0
    assert "Aisyah Rahman" in out
    assert "Daniel Lim" not in out and "Priya Nair" not in out


def test_contact_creates_then_upserts(ws, capsys):
    code, out = run(capsys, "contact", "--name", "Aisyah Rahman", "--company", "Nimbus Logistics",
                    "--role", "Engineering Manager", "--relationship", "ex-colleague",
                    "--target", "Senior Backend Engineer", "--next-touch", "2026-09-22",
                    "--status", "connected", "--note", "asked about the team", "--today", TODAY)
    assert code == 0, out
    rows = read_table((ws / "contacts.md").read_text(encoding="utf-8"))[1]
    assert len(rows) == 1
    assert rows[0]["Name"] == "Aisyah Rahman"
    assert rows[0]["Last touch"] == TODAY
    assert rows[0]["Next touch"] == "2026-09-22"
    assert rows[0]["Notes"] == "asked about the team"

    code, out = run(capsys, "contact", "--name", "aisyah rahman", "--company", "nimbus logistics",
                    "--status", "referral asked", "--note", "she will flag my CV",
                    "--today", "2026-09-18")
    assert code == 0, out
    assert "updated" in out.lower()
    rows = read_table((ws / "contacts.md").read_text(encoding="utf-8"))[1]
    assert len(rows) == 1
    assert rows[0]["Name"] == "Aisyah Rahman"  # original casing kept
    assert rows[0]["Status"] == "referral asked"
    assert rows[0]["Relationship"] == "ex-colleague"  # untouched fields survive
    assert rows[0]["Last touch"] == "2026-09-18"
    assert rows[0]["Notes"] == "asked about the team; she will flag my CV"


def test_contact_updates_by_name_when_company_is_omitted(ws, capsys):
    run(capsys, "contact", "--name", "Aisyah Rahman", "--company", "Nimbus Logistics",
        "--relationship", "ex-colleague", "--today", TODAY)
    code, out = run(capsys, "contact", "--name", "aisyah rahman", "--status", "referral asked",
                    "--today", "2026-09-18")
    assert code == 0, out
    rows = read_table((ws / "contacts.md").read_text(encoding="utf-8"))[1]
    assert len(rows) == 1
    assert rows[0]["Company"] == "Nimbus Logistics"  # company not blanked
    assert rows[0]["Status"] == "referral asked"
    assert rows[0]["Last touch"] == "2026-09-18"


def test_contact_ambiguous_name_without_company_lists_candidates_and_exits_2(ws, capsys):
    run(capsys, "contact", "--name", "Sam Tan", "--company", "Apex Digital", "--today", TODAY)
    run(capsys, "contact", "--name", "Sam Tan", "--company", "Nimbus Logistics", "--today", TODAY)
    code, out = run(capsys, "contact", "--name", "Sam Tan", "--status", "messaged", "--today", TODAY)
    assert code == 2
    assert "Apex Digital" in out and "Nimbus Logistics" in out
    rows = read_table((ws / "contacts.md").read_text(encoding="utf-8"))[1]
    assert len(rows) == 2
    assert all(r["Status"] == "" for r in rows)  # nothing written


def test_contact_same_name_different_company_is_a_new_row(ws, capsys):
    run(capsys, "contact", "--name", "Sam Tan", "--company", "Apex Digital", "--today", TODAY)
    run(capsys, "contact", "--name", "Sam Tan", "--company", "Nimbus Logistics", "--today", TODAY)
    rows = read_table((ws / "contacts.md").read_text(encoding="utf-8"))[1]
    assert [r["Company"] for r in rows] == ["Apex Digital", "Nimbus Logistics"]


# --- no workspace ------------------------------------------------------------

@pytest.mark.parametrize("argv", [
    ["today"], ["funnel"], ["contacts"], ["digest"],
])
def test_no_workspace_read_commands_exit_zero(tmp_path, monkeypatch, capsys, argv):
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path / "missing"))
    code, out = run(capsys, *argv)
    assert code == 0, out
    assert "No workspace found — run: sh" in out
    assert "workspace.py init" in out


@pytest.mark.parametrize("argv", [
    ["add", "--company", "Apex", "--role", "BE"],
    ["set", "--company", "Apex", "--stage", "applied"],
    ["contact", "--name", "Sam Tan"],
])
def test_no_workspace_write_commands_exit_two(tmp_path, monkeypatch, capsys, argv):
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path / "missing"))
    code, out = run(capsys, *argv)
    assert code == 2, out
    assert "No workspace found — run: sh" in out
    assert "workspace.py init" in out


def test_no_workspace_beats_bad_input(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path / "missing"))
    code, out = run(capsys, "set", "--company", "Apex", "--stage", "ghosted", "--due", "nope")
    assert code == 2, out
    assert "No workspace found — run: sh" in out


def test_cli_runs_as_a_subprocess(filled):
    import os
    import subprocess
    # a piped stdout on Windows is cp1252, which has no "→"
    r = subprocess.run([sys.executable, str(SCRIPTS / "tracker.py"), "today", "--today", TODAY],
                       capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "JOB_HUNT_DIR": str(filled), "PYTHONIOENCODING": "cp1252"})
    assert r.returncode == 0, r.stderr
    assert "Apex Digital" in r.stdout and "→" in r.stdout


def test_funnel_has_no_unset_bucket_for_rows_never_sent():
    rows = [{"Company": "A", "Role": "R", "Source": "JobStreet", "Channel": "cold", "Stage": "applied"},
            {"Company": "B", "Role": "R", "Source": "", "Channel": "", "Stage": "saved"}]
    f = tracker.funnel(rows)
    assert [b["key"] for b in f["channels"]] == ["cold"]
    assert [b["key"] for b in f["sources"]] == ["JobStreet"]
    assert f["total"]["rows"] == 2
    sent_unset = [dict(rows[1], Stage="applied")]
    assert [b["key"] for b in tracker.funnel(sent_unset)["channels"]] == ["(unset)"]
