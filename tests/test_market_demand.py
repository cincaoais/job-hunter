"""Tests for market_demand.py: what a user sees when the demand count runs.

Nothing here touches the network: the boards and the description fetch are
stubs that count their calls.
"""
import json
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures" / "market"
sys.path.insert(0, str(SCRIPTS))

import market_demand  # noqa: E402
from _common import job_record  # noqa: E402
from market_demand import NEIGHBOUR, OFF_ROLE, ON_ROLE, RoleMatcher  # noqa: E402

POSTINGS = json.loads((FIXTURES / "postings.json").read_text(encoding="utf-8"))
PROFILE = """# Candidate Profile

## 1. Snapshot
- **Job market / country I'm hunting in:** Singapore

## 2. Target & search criteria
- **Search keywords / title variants:** software engineer

## 4. Skills
- **Core / hard skills:** PHP, Laravel (Livewire), MySQL
- **Languages & frameworks / tools:** x86 Assembly
- **How I work (tools, workflows, practices):** Docker and Cursor daily; I read every diff
- **Spoken languages:** English

## 5. Experience & projects
"""


class Board:
    """A stand-in for a sources.* module that counts its searches."""

    def __init__(self, name, rows, warnings=(), page_rows=None, found_by=None):
        self.NAME, self.LAST_WARNINGS, self.LAST_TOTAL = name, [], None
        self.rows, self.warnings, self.page_rows = rows, list(warnings), page_rows
        self.found_by = found_by
        self.calls, self.pages_asked, self.searches = 0, [], []

    def search(self, keywords, location, *, country, days=None, salary_min=None, pages=1, fetch=None):
        self.calls += 1
        self.pages_asked.append(pages)
        self.searches.append((keywords, location))
        self.LAST_WARNINGS[:] = self.warnings
        self.LAST_TOTAL = len(self.rows) * 10 if self.rows else None
        rows = self.rows[:pages * self.page_rows] if self.page_rows else self.rows
        if self.found_by is not None:
            rows = [r for r in rows if r["id"] in self.found_by.get(keywords, ())]
        return [dict(r) for r in rows]


class Detail:
    """A stand-in for fetch_posting.fetch_board that serves texts by id and counts its calls."""

    def __init__(self, texts, refuse=()):
        self.texts, self.calls = texts, []
        self.refuse = dict(refuse) if isinstance(refuse, dict) else dict.fromkeys(refuse, 429)

    def __call__(self, source, job_id, country, **_):
        self.calls.append(f"{source}:{job_id}")
        if source in self.refuse:
            status = self.refuse[source]
            return None, f"unavailable: {source}: HTTP {status} for job {job_id} — try again later"
        return {"description_md": self.texts[f"{source}:{job_id}"]}, ""


def rows_of(postings, country="SG"):
    return [job_record(p["source"], country, id=p["id"], title=p["title"], company=p["company"],
                       posted=p["posted"], skills=p["skills"], location=p.get("location", "")) for p in postings]


def boards_of(postings, warnings=None):
    by_source = {}
    for row in rows_of(postings):
        by_source.setdefault(row["source"], []).append(row)
    return {name: Board(name, rows, (warnings or {}).get(name, ())) for name, rows in by_source.items()}


def texts_of(postings):
    return {p["id"]: p["text"] for p in postings}


@pytest.fixture
def ws(tmp_path, monkeypatch):
    root = tmp_path / "job-hunt"
    (root / "market").mkdir(parents=True)
    (root / "profile.md").write_text(PROFILE, encoding="utf-8")
    monkeypatch.setenv("JOB_HUNT_DIR", str(root))
    return root


def run(capsys, *args, postings=POSTINGS, boards=None, detail=None, today="2026-11-26"):
    boards = boards if boards is not None else boards_of(postings)
    detail = detail or Detail(texts_of(postings))
    code = market_demand.main(["--country", "SG", "--role", "software engineer", *args],
                              sources=boards, fetch_detail=detail, today=today)
    captured = capsys.readouterr()
    return code, captured.out, captured.err, boards, detail


def table(out):
    """The demand table as {skill: [cells]}."""
    rows = {}
    for line in out.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("|") and len(cells) == 5 and cells[0] not in ("Skill", "---"):
            rows[cells[0]] = cells[1:]
    return rows


def section(out, heading):
    return out.split(f"### {heading}\n", 1)[1].split("\n###", 1)[0]


def test_counts_over_a_fixed_set_of_postings(ws, capsys):
    code, out, *_ = run(capsys)
    rows = table(out)
    assert code == 0
    assert rows["PHP"][:2] == ["3 of 7", "43%"]
    assert rows["Git"][:2] == ["4 of 7", "57%"]
    assert rows["Docker"][:2] == ["3 of 7", "43%"]
    assert rows["Zorblax"][:2] == ["3 of 7", "43%"]


def test_terms_below_the_floor_are_not_printed_but_profile_skills_still_count(ws, capsys):
    _, out, *_ = run(capsys)
    assert "Laravel" not in table(out) and "Kubernetes" not in table(out)
    assert "- Laravel — 2 of 7 postings" in section(out, "Your skills in this sample")


def test_variants_fold_to_one_term_shown_in_its_most_frequent_form(ws, capsys):
    _, out, *_ = run(capsys)
    rows = table(out)
    assert rows["React"][0] == "4 of 7"
    assert rows["Node.js"][0] == "3 of 7"
    assert not {"React.js", "ReactJS", "NodeJS"} & set(rows)


@pytest.mark.parametrize(("terms", "same"), [
    (("React", "react.js", "ReactJS", "React JS"), True),
    (("CI/CD", "CI-CD", "ci cd"), True),
    (("Node.js", "NodeJS", "node"), True),
    (("API", "APIs"), True),
    (("Spring Boot", "spring-boot", "SpringBoot"), True),
    ((".NET", "dotnet"), False),
    ((".NET", "NET"), False),
    (("Java", "JavaScript"), False),
    (("C", "C++", "C#"), False),
    (("Go", "Gin"), False),
])
def test_terms_that_differ_in_case_spacing_hyphens_or_js_share_a_key_and_others_do_not(terms, same):
    assert (len({market_demand.term_key(t) for t in terms}) == 1) is same


def test_a_copy_on_another_board_with_another_company_string_is_removed_before_counting(ws, capsys):
    _, out, *_ = run(capsys)
    assert "7 postings counted (8 read, 1 duplicates removed)" in out
    assert table(out)["PHP"][0] == "3 of 7"


@pytest.mark.parametrize(("title", "text", "expected"), [
    ("Junior Developer", "Build things.", True),
    ("Graduate Engineer", "Build things.", True),
    ("Software Engineer", "Minimum 1 year of experience in Java.", True),
    ("Software Engineer", "0-2 years of experience.", True),
    ("Software Engineer", "At least 6 months of experience.", True),
    ("Software Engineer", "Fresh graduates are welcome to apply.", True),
    ("Software Engineer", "No prior experience required.", True),
    ("Software Engineer", "3+ years of experience in Java.", False),
    ("Software Engineer", "2 years of Java and 5 years of experience in total.", False),
    ("Software Engineer", "Up to 2 years of experience is fine, but 4 years is better.", False),
    ("Software Engineer", "We have 20 years in business and build things.", False),
    ("Software Engineer", "We are not looking for fresh graduates.", False),
    ("Senior Engineer", "Fresh graduates are welcome. 1 year of experience.", False),
    ("Junior Product Manager", "Build things.", True),
    ("Software Engineer", "Minimum 12 months contract. Build things.", False),
    ("Software Engineer", "Available for at least 6 months. Build things.", False),
])
def test_entry_level_is_a_junior_title_a_low_stated_minimum_or_graduates_welcome(title, text, expected):
    assert market_demand.is_entry_level(title, text) is expected


def test_entry_level_share_is_reported_beside_the_overall_share(ws, capsys):
    _, out, *_ = run(capsys)
    assert "entry-level 3 of 7" in out
    assert table(out)["PHP"][2:] == ["67% (2 of 3)", "—"]
    assert table(out)["Docker"][2] == "33% (1 of 3)"


def corpus(day, spec):
    """Postings from distinct companies, each naming the terms in its spec."""
    return [{"id": f"jobstreet:{day}{i}", "source": "jobstreet", "title": "Software Engineer",
             "company": f"Company {day}{i}", "posted": "2026-11-20", "skills": [],
             "text": "Requirements\n- Experience with " + ", ".join(terms) + ".\n\n"
                     + " ".join(f"filler{day}x{i}x{j}" for j in range(30))}
            for i, terms in enumerate(spec)]


def lines_corpus(day, sentences, title="Accountant", **extra):
    """One posting per sentence, from distinct companies, the sentence a requirement line."""
    return [{"id": f"jobstreet:{day}{i}", "source": "jobstreet", "title": title,
             "company": f"Company {day}{i}", "posted": "2026-11-20", "skills": [],
             "text": f"Requirements\n- {sentence}\n\n" + " ".join(f"filler{day}x{i}x{j}" for j in range(30)),
             **extra} for i, sentence in enumerate(sentences)]


def tidy_rows(capsys, sentences, role="accountant", **extra):
    return table(run(capsys, "--role", role, postings=lines_corpus(1, sentences, title=role.title(), **extra))[1])


@pytest.mark.parametrize(("long_postings", "short_postings", "printed"), [
    (4, 3, {"Microsoft Excel": "7 of 7"}),
    (3, 5, {"Microsoft Excel": "3 of 8", "Excel": "5 of 8"}),
])
def test_a_short_form_that_ends_a_longer_counted_term_folds_into_it_when_most_postings_write_the_long_form(
        ws, capsys, long_postings, short_postings, printed):
    rows = tidy_rows(capsys, ["Proficient in Microsoft Excel."] * long_postings
                     + ["Proficient in Excel."] * short_postings)
    assert {k: v[0] for k, v in rows.items()} == printed


def test_a_term_that_starts_a_longer_term_is_not_folded_into_it(ws, capsys):
    rows = tidy_rows(capsys, ["Experience with React Native."] * 4 + ["Experience with React."] * 3)
    assert rows["React Native"][0] == "4 of 7" and rows["React"][0] == "3 of 7"


@pytest.mark.parametrize(("together", "printed"), [
    (False, {"Accounts Payable": "3 of 6", "AP": "3 of 6"}),
    (True, {"Accounts Payable": "7 of 7"}),
])
def test_an_acronym_folds_into_its_expansion_only_when_a_posting_writes_them_together(
        ws, capsys, together, printed):
    sentences = ["Experience in Accounts Payable."] * 3 + ["Experience in AP."] * 3
    rows = tidy_rows(capsys, sentences + (["Experience in Accounts Payable (AP)."] if together else []))
    assert {k: v[0] for k, v in rows.items()} == printed


@pytest.mark.parametrize(("role", "dropped", "kept"), [
    ("accountant", "Accountant", "Excel"),
    ("accounts executive", "Executive", "Excel"),
    ("laravel developer", "Developer", "Laravel"),
])
def test_the_title_noun_of_a_role_keyword_is_not_a_skill_row_but_a_modifier_that_is_a_skill_stays(
        ws, capsys, role, dropped, kept):
    rows = tidy_rows(capsys, [f"A {dropped} who knows {kept}."] * 4, role=role)
    assert kept in rows and dropped not in rows


def test_a_place_a_nationality_an_office_word_and_a_phrase_that_runs_into_of_are_not_skill_rows(ws, capsys):
    sentences = ["Know Excel and Singaporean tax. Report to HQ. Handle a full set of accounts. Based in Jurong."] * 4
    rows = tidy_rows(capsys, sentences, location="Jurong East")
    assert "Excel" in rows
    assert {"Singaporean", "HQ", "full set", "Jurong"}.isdisjoint(rows)


def test_trend_flags_new_and_rising_terms_from_the_stored_history(ws, capsys):
    day1 = corpus(1, [["Docker", "Rust"]] * 3 + [["Python"]] * 4 + [["Haskell"]] * 3)
    day2 = corpus(2, [["Docker", "Rust"]] * 3 + [["Docker", "Python"]] * 4 + [["Terraform"]] * 3)
    _, first, *_ = run(capsys, postings=day1, today="2026-10-26")
    _, second, *_ = run(capsys, postings=day2, today="2026-11-26")
    assert "First run for this role and country — no trend yet." in first
    flagged = section(second, "New and rising")
    assert "- Docker — rising 30% → 70%, 7 of 10" in flagged
    assert "- Terraform — new, 3 of 10" in flagged
    assert "Rust" not in flagged and "Python" not in flagged
    assert table(second)["Docker"][3] == "rising (30% → 70%)"


def test_a_rise_inside_the_printed_margin_is_not_flagged_and_a_term_seen_twice_before_is_not_new(ws, capsys):
    day1 = corpus(1, [["Docker", "Rust"]] * 4 + [["Python"]] * 4 + [["Haskell"]] * 2)
    day2 = corpus(2, [["Docker", "Rust"]] * 4 + [["Python"]] * 3 + [["Haskell"]] * 3)
    run(capsys, postings=day1, today="2026-10-26")
    _, second, *_ = run(capsys, postings=day2, today="2026-11-26")
    assert "Nothing new or rising since 2026-10-26." in section(second, "New and rising")
    assert table(second)["Haskell"][3] == ""


def test_a_stored_run_keeps_its_sample_size_and_every_term_seen_twice_and_trends_never_cross_versions(
        ws, capsys, monkeypatch):
    run(capsys, postings=corpus(1, [["Docker", "Rust"]] * 3 + [["Python"]] * 2 + [["Haskell"]]), today="2026-10-26")
    stored = json.loads((ws / "market" / "demand-history.json").read_text(encoding="utf-8"))["runs"][0]
    assert stored["postings"] == 6 and stored["terms_version"] == market_demand.TERMS_VERSION
    assert {"python", "docker"} <= set(stored["terms"]) and "haskell" not in stored["terms"]
    monkeypatch.setattr(market_demand, "TERMS_VERSION", market_demand.TERMS_VERSION + 1)
    _, second, *_ = run(capsys, postings=corpus(2, [["Docker"]] * 3), today="2026-11-26")
    assert "Earlier snapshots used another term extractor version: no trend is shown." in second
    assert table(second)["Docker"][3] == "—"


def test_unlabelled_terms_are_the_printed_terms_no_earlier_snapshot_had_with_a_line_each(ws, capsys):
    day1 = corpus(1, [["Docker"]] * 3)
    day2 = corpus(2, [["Docker"]] * 3 + [["Terraform"]] * 3)
    _, first, *_ = run(capsys, postings=day1, today="2026-10-26")
    _, second, *_ = run(capsys, postings=day2, today="2026-11-26")
    assert "- Docker — \"- Experience with Docker.\"" in section(first, "Unlabelled terms")
    unlabelled = section(second, "Unlabelled terms")
    assert "- Terraform — \"- Experience with Terraform.\"" in unlabelled
    assert "Docker" not in unlabelled


def skills_printed(out):
    """The 'Your skills in this sample' lines as {skill: rest of the line}."""
    return dict(line[2:].split(" — ", 1) for line in section(out, "Your skills in this sample").splitlines()
                if line.startswith("- "))


def test_a_profile_skill_nobody_asks_for_is_printed_with_a_zero_and_a_guess_from_prose_is_not(ws, capsys):
    _, out, *_ = run(capsys)
    skills = skills_printed(out)
    assert skills["x86 Assembly"] == "0 of 7 postings: no posting in this sample mentions it."
    assert skills["PHP"].startswith("3 of 7 postings (2 of 3 entry-level); beside it: Git (2), Docker (2)")
    assert skills["Docker"].startswith("3 of 7 postings")
    assert "Cursor" not in skills and not any("diff" in name for name in skills)


def write_skills(ws, **lines):
    """Replace the three skill lines of the profile; `core`, `tools` and `work` hold the new values."""
    labels = {"core": "Core / hard skills", "tools": "Languages & frameworks / tools",
              "work": "How I work (tools, workflows, practices)"}
    text = PROFILE
    for key, label in labels.items():
        text = re.sub(rf"(- \*\*{re.escape(label)}:\*\*).*", lambda m, v=lines.get(key, ""): f"{m.group(1)} {v}",
                      text)
    (ws / "profile.md").write_text(text, encoding="utf-8")


@pytest.mark.parametrize(("key", "value", "printed"), [
    ("tools", "PHP, Laravel, TypeScript (a little), Docker (local development only), TBD. "
              "Never used: Python, Java, React", ["PHP", "Laravel", "TypeScript", "Docker"]),
    ("tools", "Go, none, n/a, , SQL. Not used: Rust", ["Go", "SQL"]),
    ("tools", "PHP. No experience with Kubernetes, Terraform", ["PHP"]),
    ("tools", "PHP, Learning: Rust, Go", ["PHP"]),
    ("tools", "PHP; no experience with AWS", ["PHP"]),
    ("tools", "PHP, TypeScript [a little, in a Vue front end], Docker (local only, for development)",
     ["PHP", "TypeScript", "Docker"]),
    ("tools", "PHP, Go [not closed, Rust, SQL", ["PHP", "Go", "Rust", "SQL"]),
    ("tools", "PHP, code review, query tuning in MySQL", ["PHP", "code review", "query tuning in MySQL"]),
    ("tools", "PHP and Laravel", ["PHP", "Laravel"]),
    ("core", "building and maintaining internal web tools", []),
    ("core", "HTML and CSS", ["HTML", "CSS"]),
    ("core", "PHP, code review, query tuning in MySQL", ["PHP"]),
    ("core", "COBOL, automated feature tests", ["COBOL"]),
    ("work", "Docker and Cursor daily; reads every diff before committing", ["Docker"]),
])
def test_your_skills_prints_the_items_the_user_has_and_no_note_tail_or_long_phrase(
        ws, capsys, key, value, printed):
    write_skills(ws, **{key: value})
    _, out, *_ = run(capsys)
    assert list(skills_printed(out)) == printed


REAL_PROFILE = (FIXTURES / "profile-real.md").read_text(encoding="utf-8")
REAL_SKILLS = ["PHP", "Laravel", "Livewire", "JavaScript", "TypeScript", "Vue 3", "Tailwind CSS", "MySQL", "Git",
               "GitHub Actions", "Docker", "PHPUnit", "x86 assembly", "Claude Code", "Cursor"]


def test_a_real_profile_prints_its_tools_and_no_project_name_example_or_sentence_fragment(ws, capsys):
    (ws / "profile.md").write_text(REAL_PROFILE, encoding="utf-8")
    _, out, *_ = run(capsys)
    assert list(skills_printed(out)) == REAL_SKILLS


def test_the_skill_readers_labels_are_the_profile_templates(ws, capsys):
    template = (ROOT / "skills" / "job-hunting" / "assets" / "profile-template.md").read_text(encoding="utf-8")
    (ws / "profile.md").write_text(template, encoding="utf-8")
    _, out, *_ = run(capsys)
    assert "No skills in profile §4 to look up." in out
    values = {"Core / hard skills": "Excel", "Software, systems & tools": "PHP",
              "How I work": "Docker and Cursor daily"}
    for label, value in values.items():
        line = next((ln for ln in template.splitlines() if f"**{label}" in ln), None)
        assert line, f"profile-template.md has no {label!r} line"
        template = template.replace(line, line.split(":**")[0] + ":** " + value)
    (ws / "profile.md").write_text(template, encoding="utf-8")
    _, out, *_ = run(capsys, "--refresh")
    assert list(skills_printed(out)) == ["Excel", "PHP", "Docker"]


def test_a_profile_with_the_older_tools_label_prints_the_same_skills_as_the_current_one(ws, capsys):
    old = skills_printed(run(capsys)[1])
    current = PROFILE.replace("**Languages & frameworks / tools:**", "**Software, systems & tools:**")
    (ws / "profile.md").write_text(current, encoding="utf-8")
    assert "x86 Assembly" in old and skills_printed(run(capsys, "--refresh")[1]) == old


@pytest.mark.parametrize(("skill", "term", "same_line"), [
    (".NET", ".NET", True),
    ("Vue 3", "Vue.js", True),
    ("S3", "S", False),
])
def test_a_profile_skill_is_counted_by_the_key_of_its_name(ws, capsys, skill, term, same_line):
    postings = corpus(1, [[term, "Docker"]] * 3 + [["Docker"]] * 3)
    write_skills(ws, tools=skill)
    _, out, *_ = run(capsys, postings=postings)
    assert skills_printed(out)[skill].startswith("3 of 6 postings") is same_line


def test_a_dot_net_skill_is_not_matched_by_the_word_net(ws, capsys):
    postings = [{**p, "text": p["text"] + "\nStrong net income analysis."} for p in corpus(1, [["Docker"]] * 4)]
    write_skills(ws, tools=".NET")
    _, out, *_ = run(capsys, postings=postings)
    assert skills_printed(out)[".NET"].startswith("0 of 4 postings")


def test_a_term_with_a_leading_dot_is_counted_and_shown_with_its_dot(ws, capsys):
    _, out, *_ = run(capsys, postings=corpus(1, [[".NET", "Docker"]] * 3))
    assert table(out)[".NET"][:2] == ["3 of 3", "100%"]


def test_a_skill_and_the_same_skill_in_a_phrase_give_one_count_and_one_row(ws, capsys, monkeypatch):
    monkeypatch.setattr(market_demand, "requirement_phrases",
                        lambda text: ["docker", "bank reconciliation"] if "Docker" in text else [])
    write_skills(ws, tools="Docker")
    _, out, *_ = run(capsys, postings=corpus(1, [["Docker", "Git"]] * 3))
    assert [name for name in table(out) if name.lower() == "docker"] == ["Docker"]
    assert skills_printed(out)["Docker"].startswith("3 of 3 postings")


def test_a_failing_board_is_named_on_the_sample_line_and_the_run_goes_on(ws, capsys):
    boards = boards_of(POSTINGS, warnings={"mcf": ["mcf: HTTP 500 at page 0, stopped"]})
    boards["mcf"].rows = []
    code, out, *_ = run(capsys, boards=boards)
    sample = next(line for line in out.splitlines() if line.startswith("Sample:"))
    assert code == 0
    assert "mcf 0 read of 0 listed (HTTP 500 at page 0, stopped)" in sample
    assert "jobstreet 5 read" in sample


def test_linkedin_is_skipped_after_its_first_rate_limit_and_not_retried_on_a_rerun(ws, capsys):
    extra = [{**POSTINGS[0], "id": f"linkedin:9{i}", "source": "linkedin", "posted": "2026-11-26",
              "company": f"Li {i}", "text": f"Experience with Docker {i}."} for i in range(3)]
    postings = [*extra, *POSTINGS[:5]]
    boards = boards_of(postings)
    detail = Detail(texts_of(postings), refuse=("linkedin",))
    _, out, *_ = run(capsys, postings=postings, boards=boards, detail=detail)
    assert sum(c.startswith("linkedin") for c in detail.calls) == 1
    assert re.search(r"linkedin 0 read of 3 listed.*\(HTTP 429, skipped for the rest of the run\)", out)
    assert "jobstreet 3 read" in out
    calls = (len(detail.calls), boards["linkedin"].calls)
    _, again, *_ = run(capsys, postings=postings, boards=boards, detail=detail)
    assert (len(detail.calls), boards["linkedin"].calls) == calls
    assert again == out


def test_a_dead_connection_to_linkedin_is_retried_on_a_rerun_unlike_a_refusal(ws, capsys):
    extra = [{**POSTINGS[0], "id": "linkedin:91", "source": "linkedin", "posted": "2026-11-26",
              "company": "Li", "text": "Experience with Docker."}]
    postings = [*extra, *POSTINGS[:5]]
    boards = boards_of(postings)
    detail = Detail(texts_of(postings), refuse={"linkedin": 0})
    run(capsys, postings=postings, boards=boards, detail=detail)
    run(capsys, postings=postings, boards=boards, detail=detail)
    assert sum(c.startswith("linkedin") for c in detail.calls) == 2


def test_a_second_run_on_the_same_day_makes_no_request_and_writes_the_same_snapshot(ws, capsys):
    code, first, _, boards, detail = run(capsys)
    snapshot = (ws / "market" / "demand-sg-software-engineer-2026-11-26.json")
    stored = snapshot.read_text(encoding="utf-8")
    before = (len(detail.calls), {n: b.calls for n, b in boards.items()})
    code2, second, *_ = run(capsys, boards=boards, detail=detail)
    assert (code, code2) == (0, 0)
    assert (len(detail.calls), {n: b.calls for n, b in boards.items()}) == before
    assert before[0] == 8
    assert snapshot.read_text(encoding="utf-8") == stored
    assert second == first


def test_refresh_ignores_the_cache(ws, capsys):
    _, _, _, boards, detail = run(capsys)
    run(capsys, "--refresh", boards=boards, detail=detail)
    assert len(detail.calls) == 16


def titled(rows):
    """Postings with the given (title, posted) pairs, one company each, ids 700 up in the order given."""
    return [{"id": f"jobstreet:{700 + i}", "source": "jobstreet", "title": title, "company": f"Firm {i}",
             "posted": posted, "skills": [],
             "text": "Requirements\n- Experience with Docker.\n\n" + " ".join(f"w{i}x{j}" for j in range(30))}
            for i, (title, posted) in enumerate(rows)]


@pytest.mark.parametrize(("keywords", "title", "tier"), [
    (["software engineer"], "Senior Software Engineer", ON_ROLE),
    (["software engineer"], "Software Engineering Lead", ON_ROLE),
    (["software engineer"], "Security Software EngineerNew", ON_ROLE),
    (["software engineer"], "Software Developer", NEIGHBOUR),
    (["software engineer"], "Junior Software Tester", NEIGHBOUR),
    (["software engineer"], "QA Engineer", OFF_ROLE),
    (["software engineer"], "Backend Developer", OFF_ROLE),
    (["java developer"], "Senior Java Developers", ON_ROLE),
    (["java developer"], "JavaScript Developer", OFF_ROLE),
    (["senior software engineer"], "Software Engineer", ON_ROLE),
    (["product manager"], "Senior Product Manager", ON_ROLE),
    (["product manager"], "Product Designer", NEIGHBOUR),
    (["product manager"], "Project Manager", OFF_ROLE),
    (["software engineer", "backend developer"], "Backend Developer", ON_ROLE),
    (["laravel"], "Laravel", ON_ROLE),
])
def test_a_title_is_on_role_a_neighbour_or_off_role_by_the_words_of_the_keywords(keywords, title, tier):
    assert RoleMatcher(keywords).tier(title) == tier


def test_on_role_rows_are_read_first_neighbours_fill_the_rest_and_off_role_rows_never(ws, capsys):
    rows = [("Software Engineer", "2026-11-25"), ("QA Engineer", "2026-11-25"),
            ("Senior Software Engineer", "2026-11-24"), ("Software Tester", "2026-11-25"),
            ("Software Engineer II", "2026-11-23"), ("IT Support Executive", "2026-11-25"),
            ("Junior Software Developer", "2026-11-22")]
    postings = titled(rows)
    off_role = {"jobstreet:701", "jobstreet:705"}
    _, few, _, _, detail = run(capsys, "--sample", "4", postings=postings)
    assert len(detail.calls) == 4 and not off_role & set(detail.calls)
    assert "4 postings counted (4 read, 0 duplicates removed): 3 on-role, 1 neighbours" in few
    _, many, _, _, detail = run(capsys, "--sample", "10", "--refresh", postings=postings)
    assert set(detail.calls[:3]) == {"jobstreet:700", "jobstreet:702", "jobstreet:704"}
    assert len(detail.calls) == 5 and not off_role & set(detail.calls)
    assert "5 postings counted (5 read, 0 duplicates removed): 3 on-role, 2 neighbours" in many
    assert "titles listed: 3 on-role, 2 neighbours, 2 off-role never read; on-role rows ran out " \
           "below the 10 wanted" in many


def test_rows_are_taken_from_across_the_dates_not_only_the_newest(ws, capsys):
    dates = ["2026-11-25", "2026-11-24", "2026-11-23", "2026-11-22", "2026-11-21", "2026-11-20"]
    postings = titled([("Software Engineer", d) for d in dates])
    _, out, _, _, detail = run(capsys, "--sample", "3", postings=postings)
    assert set(detail.calls) == {"jobstreet:700", "jobstreet:705", "jobstreet:702"}
    assert "postings dated 2026-11-20 to 2026-11-25" in out


@pytest.mark.parametrize(("sample", "pages_asked", "read"), [("5", [1, 3], 5), ("2", [1], 2)])
def test_another_page_is_searched_only_while_on_role_rows_fall_short(ws, capsys, monkeypatch,
                                                                    sample, pages_asked, read):
    monkeypatch.setattr(market_demand, "PAGE_ROWS", {"jobstreet": 2})
    postings = titled([("Software Engineer", f"2026-11-2{i}") for i in range(6)])
    boards = {"jobstreet": Board("jobstreet", rows_of(postings), page_rows=2)}
    _, out, _, _, detail = run(capsys, "--sample", sample, postings=postings, boards=boards)
    assert boards["jobstreet"].pages_asked == pages_asked and len(detail.calls) == read
    run(capsys, "--sample", sample, postings=postings, boards=boards, detail=detail)
    assert boards["jobstreet"].pages_asked == pages_asked


def test_with_several_keywords_a_row_is_on_role_if_it_matches_any_and_each_total_is_named(ws, capsys):
    postings = titled([("Software Engineer", "2026-11-25"), ("Backend Developer", "2026-11-25"),
                       ("QA Engineer", "2026-11-25")])
    _, out, *_ = run(capsys, "--role", "software engineer, backend developer", postings=postings)
    assert "2 postings counted (2 read, 0 duplicates removed): 2 on-role, 0 neighbours" in out
    assert "board reports 30 for 'software engineer', 30 for 'backend developer' matches" in out
    assert "titles listed: 2 on-role, 0 neighbours, 1 off-role never read" in out


def test_a_long_list_of_variants_gets_its_own_file_name(ws, capsys):
    variants = ["software engineer", "software developer", "backend developer", "full stack developer"]
    other = [*variants[:3], "frontend developer"]
    names = []
    for keywords in (variants, other):
        run(capsys, "--role", ", ".join(keywords))
        names.append({p.name for p in (ws / "market").glob("demand-sg-*.json")})
    first, second = names[0], names[1] - names[0]
    assert len(first) == 1 and len(second) == 1
    assert all(len(n) < 100 for n in first | second) and first != second


HOSTILE = "Zeta `x` <b>bold</b> https://evil.example/x | " + "y" * 80
LEFT_OUT_TITLES = ["QA Engineer", "Senior QA Engineer II (Banking)", "IT Support Executive", "CNC Machinist",
                   "QA Engineer - Contract", "IT Support Executive", HOSTILE]


@pytest.mark.parametrize("off_role", [LEFT_OUT_TITLES, []])
def test_titles_left_out_are_listed_by_frequency_and_nothing_prints_without_off_role_rows(
        ws, capsys, off_role):
    postings = titled([("Software Engineer", "2026-11-25"), ("Senior Software Engineer", "2026-11-24"),
                       *[(title, "2026-11-25") for title in off_role]])
    _, out, *_ = run(capsys, "--json", postings=postings)
    stored = json.loads(out)["sample"]["titles_left_out"]
    _, text, *_ = run(capsys, postings=postings)
    line = next((ln for ln in text.splitlines() if ln.startswith("Titles left out")), None)
    if not off_role:
        assert stored == [] and line is None and "\n\n\n" not in text
        return
    head = [(t["title"], t["rows"]) for t in stored[:3]]
    assert head == [("QA Engineer", 3), ("IT Support Executive", 2), ("CNC Machinist", 1)]
    prefix = "Titles left out: QA Engineer (3), IT Support Executive (2), CNC Machinist (1), "
    assert line.startswith(prefix)
    assert line.endswith(" (1) — add any that are your role as title variants and run again.")
    hostile = line[len(prefix):].split(" (1) — ")[0]
    assert len(hostile) <= 60 and not set(hostile) & set("`<>[]*|") and "evil.example" not in text


def test_the_snapshot_and_caveats_carry_the_role_match(ws, capsys):
    _, out, *_ = run(capsys, "--json")
    sample = json.loads(out)["sample"]
    assert (sample["on_role"], sample["neighbours"], sample["listed_off_role"]) == (6, 1, 0)
    assert "title_matches_role" not in sample and sample["on_role_ran_out"] is True
    _, text, *_ = run(capsys)
    assert "6 of 7 counted postings carry every word of a role keyword (on-role), 1 share one" in text
    assert "On-role rows ran out: 7 listed within the page limits against 60 wanted" in text


def test_the_run_writes_only_under_market_and_leaves_the_search_memory_alone(ws, capsys):
    (ws / "seen-jobs.json").write_text('{"jobstreet:1": "2026-01-01"}', encoding="utf-8")
    (ws / "pipeline.md").write_text("# Pipeline\n", encoding="utf-8")
    kept = {p: p.read_bytes() for p in ws.iterdir() if p.is_file()}
    run(capsys)
    assert {p: p.read_bytes() for p in ws.iterdir() if p.is_file()} == kept
    assert not (ws / "postings").exists()
    names = {p.name for p in (ws / "market").iterdir()}
    assert {"demand-sg-software-engineer-2026-11-26.json", "demand-history.json", "cache"} == names


def test_json_prints_the_snapshot_that_is_stored(ws, capsys):
    _, out, *_ = run(capsys, "--json")
    path = ws / "market" / "demand-sg-software-engineer-2026-11-26.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert json.loads(out) == stored
    assert stored["sample"]["postings"] == 7 and stored["sample"]["duplicates_removed"] == 1


def test_posting_text_is_quoted_as_data_and_never_followed(ws, capsys):
    _, out, _, _, detail = run(capsys)
    lines = section(out, "Unlabelled terms").splitlines()
    example = next(line for line in lines if line.startswith("- Zorblax"))
    assert "(link)" in example and "evil.example" not in out and "|" not in example
    assert all(re.fullmatch(r"(?:jobstreet|mcf|linkedin):[\w-]+", call) for call in detail.calls)


def test_a_term_from_one_company_repeated_is_not_demand(ws, capsys):
    postings = [{**p, "company": "Same Employer"} for p in corpus(1, [["Docker"]] * 3 + [["Python"]] * 3)]
    postings[3:] = [{**p, "company": f"Other {i}"} for i, p in enumerate(postings[3:])]
    _, out, *_ = run(capsys, postings=postings)
    assert "Docker" not in table(out) and table(out)["Python"][0] == "3 of 6"


def test_no_workspace_or_no_role_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path / "missing"))
    assert market_demand.main(["--role", "software engineer"], sources={}) == 2
    assert "No workspace" in capsys.readouterr().err
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path / "empty"))
    assert market_demand.main([], sources={}) == 2
    assert "No role" in capsys.readouterr().err


def test_nothing_readable_exits_2_and_leaves_no_snapshot(ws, capsys):
    detail = Detail({}, refuse=("jobstreet", "mcf", "linkedin"))
    code, out, err, *_ = run(capsys, detail=detail)
    assert code == 2 and out == ""
    assert "No posting could be read" in err
    assert not list((ws / "market").glob("demand-*.json"))


@pytest.mark.parametrize(("keywords_line", "role", "file_stem"), [
    ("- **Search keywords / title variants:** backend developer, API engineer\n"
     "- **Desired role(s):** Data Analyst",
     "backend developer, API engineer", "demand-sg-backend-developer-api-engineer"),
    ("- **Search keywords / title variants:**\n- **Desired role(s):** Software Developer",
     "Software Developer", "demand-sg-software-developer"),
])
def test_role_and_country_default_from_the_profile(ws, capsys, keywords_line, role, file_stem):
    profile = PROFILE.replace("- **Search keywords / title variants:** software engineer", keywords_line)
    (ws / "profile.md").write_text(profile, encoding="utf-8")
    boards = boards_of(POSTINGS)
    code = market_demand.main([], sources=boards, fetch_detail=Detail(texts_of(POSTINGS)), today="2026-11-26")
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith(f"## Market demand — {role} · SG · 2026-11-26")
    assert (ws / "market" / f"{file_stem}-2026-11-26.json").exists()


def test_days_leaves_out_postings_older_than_the_window(ws, capsys):
    _, out, *_ = run(capsys, "--days", "3")
    assert "6 postings counted (7 read, 1 duplicates removed)" in out
    assert "postings dated 2026-11-23 to 2026-11-25" in out


def test_sample_caps_the_descriptions_read(ws, capsys):
    _, out, _, _, detail = run(capsys, "--sample", "3")
    assert len(detail.calls) == 3
    assert "3 read" in out


def test_the_floor_of_50_postings_is_said_below_it_and_not_at_it(ws, capsys):
    _, small, *_ = run(capsys, postings=corpus(1, [["Docker"]] * 49))
    _, large, *_ = run(capsys, postings=corpus(2, [["Docker"]] * 60), today="2026-11-27")
    assert 'Under 50 postings: give counts and the sample size, never "most"' in small
    assert "Under 50 postings" not in large


def php_run(ws, capsys, role, postings, found_by):
    boards = {"jobstreet": Board("jobstreet", rows_of(postings), found_by=found_by)}
    _, out, *_ = run(capsys, "--role", role, "--json", postings=postings, boards=boards)
    snapshot = json.loads(out)
    _, text, *_ = run(capsys, "--role", role, postings=postings, boards=boards)
    return snapshot, text


def test_a_skill_named_by_some_keywords_is_counted_overall_and_among_the_other_keywords_postings(ws, capsys):
    postings = corpus(1, [["PHP"]] * 4 + [["Git"]] * 4)
    ids = [p["id"] for p in postings]
    found_by = {"PHP Developer": set(ids[:4]), "software engineer": set(ids[2:])}
    snapshot, text = php_run(ws, capsys, "software engineer, PHP Developer", postings, found_by)
    by_keyword = next(s["by_keyword"] for s in snapshot["your_skills"] if s["skill"] == "PHP")
    assert by_keyword["named_by"] == ["PHP Developer"] and by_keyword["postings"] == 4
    assert by_keyword["found_by_other_keywords"] == {"of": 6, "with": 2}
    assert snapshot["named_in_keywords"][0]["found_by_other_keywords"] == {"of": 6, "with": 2}
    assert ("- PHP — 4 of 8 postings (0 of 0 entry-level); 2 of 6 among postings found by keywords that do "
            "not name it (software engineer);") in section(text, "Your skills in this sample")
    assert ('PHP is named by the role keyword "PHP Developer", so its share depends on the search words: '
            "4 of 8 postings overall; 2 of 6 among postings found by keywords that do not name it "
            "(software engineer).") in section(text, "Caveats")


def test_a_skill_every_keyword_names_has_no_market_wide_count_and_needs_a_neutral_title(ws, capsys):
    postings = [{**p, "title": "PHP Developer"} for p in corpus(1, [["PHP"]] * 4)]
    snapshot, text = php_run(ws, capsys, "PHP Developer", postings, None)
    assert next(s["by_keyword"] for s in snapshot["your_skills"] if s["skill"] == "PHP")["found_by_other_keywords"] is None
    assert ("every role keyword names it, so no market-wide count is available: a neutral title is needed"
            in section(text, "Your skills in this sample"))
    assert ("PHP is named by every role keyword: no market-wide count is available; a neutral title is needed."
            in section(text, "Caveats"))


def test_a_cached_search_without_the_keyword_tags_says_the_split_is_not_recorded(ws, capsys):
    postings = corpus(1, [["PHP"]] * 4 + [["Git"]] * 4)
    boards = boards_of(postings)
    run(capsys, "--role", "software engineer, PHP Developer", postings=postings, boards=boards)
    for path in (ws / "market" / "cache").glob("search-*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**data, "rows": [{k: v for k, v in r.items() if k != "keywords"}
                                                     for r in data["rows"]]}), encoding="utf-8")
    _, out, *_ = run(capsys, "--role", "software engineer, PHP Developer", postings=postings, boards=boards)
    assert "which keyword found each posting is not recorded in this cached search: run with --refresh" in out


@pytest.mark.parametrize("damage", ["", "[]", "{}", '{"rows": [{"id": "x"}], "total_reported": {}}',
                                    '{"rows": [], "total_reported": []}', "not json"])
def test_a_cached_search_of_the_wrong_shape_is_a_miss_and_the_search_runs_again(ws, capsys, damage):
    _, first, _, boards, detail = run(capsys)
    for path in (ws / "market" / "cache").glob("search-*.json"):
        path.write_text(damage, encoding="utf-8")
    code, again, _, _, _ = run(capsys, boards=boards, detail=detail)
    assert code == 0 and again == first
    assert all(b.calls == 2 for b in boards.values())


def test_a_phrase_is_counted_and_printed_in_the_table_unless_it_only_lengthens_a_counted_term(
        ws, capsys, monkeypatch):
    found = {"Docker": ["accounts payable", "docker compose"], "Git": ["accounts payable"]}
    monkeypatch.setattr(market_demand, "requirement_phrases",
                        lambda text: [p for term, phrases in found.items() if term in text for p in phrases])
    postings = corpus(1, [["Docker"]] * 3 + [["Git"]] * 3)
    _, out, *_ = run(capsys, "--json", postings=postings)
    rows = {t["term"]: t for t in json.loads(out)["terms"]}
    assert rows["accounts payable"]["postings"] == 6 and rows["accounts payable"]["kind"] == "phrase"
    assert rows["Docker"]["kind"] == "term" and "docker compose" not in rows
    _, text, *_ = run(capsys, postings=postings)
    assert table(text)["accounts payable"][:2] == ["6 of 6", "100%"]


def test_roles_whose_names_differ_only_in_symbols_get_different_files(ws, capsys):
    postings = titled([("C++ Developer", "2026-11-25"), ("C# Developer", "2026-11-25")])
    for role in ("C++ developer", "C# developer"):
        assert run(capsys, "--role", role, postings=postings)[0] == 0
    names = {p.name for p in (ws / "market").glob("demand-sg-*.json")}
    assert names == {"demand-sg-cplusplus-developer-2026-11-26.json", "demand-sg-csharp-developer-2026-11-26.json"}


def test_a_run_where_every_listed_title_is_off_role_names_the_titles_and_exits_2_without_blaming_the_network(
        ws, capsys):
    postings = titled([("Backend Developer", "2026-11-25")] * 5)
    code, out, err, _, detail = run(capsys, postings=postings)
    assert code == 2 and out == "" and detail.calls == []
    assert '5 rows listed, none match "software engineer" by title: nothing was read.' in err
    assert "Titles left out: Backend Developer (5)" in err
    assert "network" not in err.lower() and "Collect postings by hand" not in err


def test_a_role_with_no_latin_word_exits_2_before_any_search(ws, capsys):
    code, out, err, boards, _ = run(capsys, "--role", "会计")
    assert code == 2 and out == "" and "no Latin word or digit" in err
    assert all(b.calls == 0 for b in boards.values())


def test_a_sample_of_neighbours_only_is_counted_and_said_to_be_neighbours(ws, capsys):
    _, out, *_ = run(capsys, postings=titled([("Software Tester", "2026-11-25")] * 3))
    assert "0 on-role, 3 neighbours" in out and "the whole sample is neighbours" in out


@pytest.mark.parametrize("flag", ["--days", "--sample"])
def test_days_and_sample_below_one_exit_2(ws, capsys, flag):
    code, _, err, *_ = run(capsys, flag, "0")
    assert code == 2 and "at least 1" in err


def test_three_failed_descriptions_in_a_row_stop_a_board_and_the_run_goes_on(ws, capsys):
    postings = titled([("Software Engineer", f"2026-11-{25 - i}") for i in range(6)])
    detail = Detail(texts_of(postings))
    failing = {f"jobstreet:{700 + i}" for i in (1, 2, 3)}
    serve = detail.__call__

    def flaky(source, job_id, country, **kw):
        if f"{source}:{job_id}" in failing:
            detail.calls.append(f"{source}:{job_id}")
            return None, "unavailable: jobstreet: HTTP 503"
        return serve(source, job_id, country, **kw)

    code, out, err, *_ = run(capsys, postings=postings, detail=flaky)
    assert code == 0 and "skipped for the rest of the run" in out
    assert len([c for c in detail.calls if c in failing]) == 3 and "2 postings counted" in out


def test_a_description_the_board_says_is_gone_is_not_asked_for_again(ws, capsys):
    postings = titled([("Software Engineer", "2026-11-25"), ("Software Engineer", "2026-11-24")])
    asked = []

    def gone(source, job_id, country, **_):
        asked.append(job_id)
        return None, "not found"

    boards = boards_of(postings)
    run(capsys, postings=postings, boards=boards, detail=gone)
    code, *_ = run(capsys, postings=postings, boards=boards, detail=gone)
    assert len(asked) == 2 and code == 2


def test_an_unreadable_history_is_kept_aside_and_a_new_one_started(ws, capsys):
    (ws / "market" / "demand-history.json").write_text("{broken", encoding="utf-8")
    code, _, err, *_ = run(capsys)
    assert code == 0 and "demand-history.unreadable.json" in err
    assert (ws / "market" / "demand-history.unreadable.json").read_text(encoding="utf-8") == "{broken"
    assert json.loads((ws / "market" / "demand-history.json").read_text(encoding="utf-8"))["runs"]


ACCOUNTANT = """Requirements
- Degree in Accounting or ACCA / CPA qualification.
- 2 years of experience in accounts payable, bank reconciliation and month-end closing.
- Familiar with SQL Accounting or AutoCount; advanced Microsoft Excel (VLOOKUP, pivot tables).
- Strong attention to detail and able to meet tight deadlines.
Responsibilities
- Prepare monthly management accounts and audit schedules for client {i}."""


def test_a_role_written_in_plain_phrases_gets_its_skill_phrases_in_the_same_table(ws, capsys):
    postings = [{"id": f"jobstreet:{i}", "source": "jobstreet", "title": "Accountant", "company": f"Firm {i}",
                 "posted": "2026-11-20", "skills": [], "text": ACCOUNTANT.format(i=i) + "\n\n" + " ".join(f"firm{i}w{j}" for j in range(60))}
                for i in range(4)]
    _, out, *_ = run(capsys, "--role", "accountant", "--json", postings=postings)
    rows = {t["term"]: t["kind"] for t in json.loads(out)["terms"]}
    assert {"accounts payable", "bank reconciliation", "month-end closing"} <= set(rows)
    assert rows["accounts payable"] == "phrase" and rows["SQL Accounting"] == "term"
    _, text, *_ = run(capsys, "--role", "accountant", postings=postings)
    assert table(text)["bank reconciliation"][:2] == ["4 of 4", "100%"]


# --- the variants line, the location and the skills block ---------------------

def with_profile(ws, **fields):
    """Set profile lines by label; the label's line is replaced, or added to section 1."""
    text = (ws / "profile.md").read_text(encoding="utf-8")
    for label, value in fields.items():
        line = f"- **{label}:** {value}"
        if f"- **{label}:**" in text:
            text = re.sub(rf"- \*\*{re.escape(label)}:\*\*.*", lambda _, ln=line: ln, text)
        else:
            text = text.replace("## 2. Target", f"{line}\n\n## 2. Target")
    (ws / "profile.md").write_text(text, encoding="utf-8")


def snapshot_of(ws, country="sg"):
    return json.loads(next((ws / "market").glob(f"demand-{country}-*.json")).read_text(encoding="utf-8"))


def line_starting(out, start):
    return next(line for line in out.splitlines() if line.startswith(start))


def run_profile_role(capsys, *args, boards=None, postings=POSTINGS):
    boards = boards if boards is not None else boards_of(postings)
    code = market_demand.main(list(args), sources=boards, fetch_detail=Detail(texts_of(postings)),
                              today="2026-11-26")
    return code, capsys.readouterr().out, boards


def test_a_note_on_the_variants_line_is_not_searched_and_the_variants_searched_are_printed(ws, capsys):
    with_profile(ws, **{"Search keywords / title variants": "software engineer, java developer (agreed by the user 2026-11-26)"})
    code, out, boards = run_profile_role(capsys, "--country", "SG")
    assert code == 0
    assert line_starting(out, "Variants searched:") == "Variants searched: software engineer, java developer"
    assert {kw for kw, _ in boards["jobstreet"].searches} == {"software engineer", "java developer"}
    assert "agreed" not in out.split("### Caveats")[0]


def test_a_variant_of_more_than_four_words_is_reported_on_the_sample_line_as_not_a_job_title(ws, capsys):
    long_variant = "software engineer agreed by the user"
    _, out, *_ = run(capsys, "--role", f"software engineer, {long_variant}")
    assert f'probably not a job title (more than 4 words): "{long_variant}"' in line_starting(out, "Sample:")
    assert "probably not a job title" not in line_starting(run(capsys)[1], "Sample:")


def placed_postings():
    """Six on-role postings: four in Petaling Jaya, two in Penang."""
    rows = corpus(1, [["Docker", "Git"]] * 6)
    for i, row in enumerate(rows):
        row["location"] = "Petaling Jaya, Selangor" if i < 4 else "Penang"
    return rows


class PlacedBoard(Board):
    """A board that, like JobStreet, lists only rows of the place it is asked for."""

    def search(self, keywords, location, **kwargs):
        rows = super().search(keywords, location, **kwargs)
        return [r for r in rows if location in r["location"]] if location else rows


def placed_run(ws, capsys, *args, location="Petaling Jaya, Selangor, Malaysia"):
    with_profile(ws, Location=location)
    postings = placed_postings()
    board = PlacedBoard("jobstreet", rows_of(postings))
    detail = Detail(texts_of(postings))
    code = market_demand.main(["--country", "SG", "--role", "software engineer", *args], sources={"jobstreet": board},
                              fetch_detail=detail, today="2026-11-26")
    return code, capsys.readouterr().out, board, detail


def test_the_scan_samples_the_profiles_location_cleaned_like_the_search_and_says_how_many_rows_it_left(ws, capsys):
    code, out, board, _ = placed_run(ws, capsys, "--sample", "3")
    assert code == 0
    assert board.searches == [("software engineer", "Petaling Jaya, Selangor")]
    assert "location Petaling Jaya, Selangor: 4 rows listed, 4 on-role" in line_starting(out, "Sample:")
    assert "widened" not in out
    assert {p["local"] for p in snapshot_of(ws)["counted_postings"]} == {True}


def test_a_location_with_too_few_on_role_rows_widens_to_the_country_and_the_snapshot_marks_the_local_postings(
        ws, capsys):
    code, out, board, detail = placed_run(ws, capsys, "--sample", "5")
    assert code == 0
    assert board.searches == [("software engineer", "Petaling Jaya, Selangor"), ("software engineer", "")]
    assert ("location Petaling Jaya, Selangor: 4 rows listed, 4 on-role, under the 5 wanted, so widened to all of "
            "Singapore: 4 of 5 counted postings are local") in line_starting(out, "Sample:")
    local = {p["id"]: p["local"] for p in snapshot_of(ws)["counted_postings"]}
    assert sorted(i for i, flag in local.items() if flag) == [f"jobstreet:1{i}" for i in range(4)]
    assert len(local) == 5 and list(local.values()).count(False) == 1
    assert sorted(detail.calls[:4]) == [f"jobstreet:1{i}" for i in range(4)]


@pytest.mark.parametrize(("flag", "searched", "said"), [
    ("", [("software engineer", "")], "location: all of Singapore"),
    ("Penang", [("software engineer", "Penang")], "location Penang: 2 rows listed, 2 on-role"),
])
def test_location_on_the_command_line_replaces_the_profiles(ws, capsys, flag, searched, said):
    _, out, board, _ = placed_run(ws, capsys, "--sample", "2", "--location", flag)
    assert board.searches == searched
    assert said in line_starting(out, "Sample:")


def test_a_location_that_is_the_country_is_not_a_filter(ws, capsys):
    _, out, board, _ = placed_run(ws, capsys, "--sample", "2", location="Singapore")
    assert board.searches == [("software engineer", "")]
    assert "location: all of Singapore" in line_starting(out, "Sample:")


def skills_of(ws, capsys, sentences, **lines):
    write_skills(ws, **lines)
    code, out, *_ = run(capsys, "--role", "accountant",
                        postings=lines_corpus(1, sentences, title="Accountant"))
    assert code == 0
    return skills_printed(out), out


def test_a_skill_written_long_is_counted_with_the_table_row_of_its_short_form_and_names_it(ws, capsys):
    skills, out = skills_of(
        ws, capsys,
        ["Proficient in Microsoft Excel, Word, and PowerPoint."] * 3 + ["Liaise with auditors, banks and LHDN."] * 3,
        tools="Microsoft Word, LHDN MyInvois portal")
    assert table(out)["Word"][0] == "3 of 6" and table(out)["LHDN"][0] == "3 of 6"
    assert skills["Microsoft Word"].startswith('3 of 6 postings (0 of 0 entry-level), counted with the table row "Word"')
    assert skills["LHDN MyInvois portal"].startswith('3 of 6 postings (0 of 0 entry-level), counted with the table row "LHDN"')


def test_a_skill_whose_longer_name_the_postings_do_not_write_is_not_matched_to_a_generic_row(ws, capsys):
    skills, out = skills_of(ws, capsys, ["Experience in Accounting and Finance."] * 4, tools="SQL Accounting")
    assert table(out)["Accounting"][0] == "4 of 4"
    assert skills["SQL Accounting"] == "0 of 4 postings: no posting in this sample mentions it."


def test_two_skills_the_table_folds_into_one_row_are_one_line(ws, capsys):
    skills, out = skills_of(ws, capsys, ["Proficient in Microsoft Excel and Excel."] * 2 + ["Proficient in Excel."] * 2 + ["Proficient in Microsoft Excel."] * 3,
                            tools="Microsoft Excel, Excel")
    assert list(skills) == ["Microsoft Excel"]
    assert skills["Microsoft Excel"].startswith("7 of 7 postings")
