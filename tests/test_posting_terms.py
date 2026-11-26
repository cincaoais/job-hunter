"""Tests for posting_terms.py: the terms and phrases a job posting names, read as blocks.

No network. A lead-in line decides the kind of the lines under it; the tests state that through
what the extractor returns for a posting, never through its helpers.
"""
import json
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
HINTS = ROOT / "skills" / "job-hunting" / "assets" / "term-hints.txt"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import posting_terms as pt  # noqa: E402

SAMPLE_JD = FIXTURES / "sample-jd.md"
JUNIOR_JD = FIXTURES / "junior-jd.md"


def keywords(posting: str) -> list[str]:
    groups = pt.extract_keyword_groups(posting)
    return groups["must"] + groups["nice"]


# --- candidate_terms: names found by shape and position -------------------------------------

@pytest.mark.parametrize("text,found", [
    # names found by shape and position, no tool list
    ("Use AI coding tools such as Claude Code, Cursor and GitHub Copilot",
     ["AI", "Claude Code", "Cursor", "GitHub Copilot"]),
    ("Experience with Livewire and Microsoft SQL Server (MSSQL).", ["Livewire", "Microsoft SQL Server", "MSSQL"]),
    ("We ship with Zorblax and Quuxify every week", ["Zorblax", "Quuxify"]),
    ("Familiar with Git, Tailwind CSS and Vue 3", ["Git", "Tailwind CSS", "Vue"]),
    ("Git/GitLab, CI/CD, TCP/IP and Java/Go", ["Git", "GitLab", "CI/CD", "TCP/IP", "Java", "Go"]),
    ("Python Django Flask", ["Python", "Django", "Flask"]),   # two known names never join
    ("Build with Laravel 11, Livewire and Tailwind CSS in Kuala Lumpur on Monday.",
     ["Laravel", "Livewire", "Tailwind CSS"]),
    # an everyday-word name at the start of a sentence is no skill ...
    ("Excel at communicating with clients", []),
    ("Spring into action when production breaks", []),
    ("Go beyond what is asked", []),
    ("Swift decision making under pressure", []),
    ("Express ideas clearly in writing", []),
    ("Unity of purpose across the team", []),
    ("Spark curiosity in the team", []),
    ("Rails of process discipline", []),
    # ... unless a second signal agrees
    ("Spring Boot and Go", ["Spring Boot", "Go"]),          # a capitalised neighbour agrees
    ("Go, Rust, Swift", ["Go", "Rust", "Swift"]),           # each alone in its segment
    ("Python experience required", ["Python"]),             # a skill-noun follows
    ("Kubernetes in production", ["Kubernetes"]),           # not an everyday word
    ("Strong Go in production", ["Go"]),                    # mid-sentence
    # the words before a line's first colon are a label, not names
    ("Collaboration with Functional & Technical Teams: Study the requirements", []),
    ("Code Quality & Testing: Contribute to maintaining code quality", []),
    ("- Backend Framework: Livewire", ["Livewire"]),         # a lone word after a label is a list item
    # months, days, places, degrees, boards give nothing
    ("Join us in Kuala Lumpur or Singapore on Monday in March", []),
    ("Diploma or Degree in Computer Science or Information Technology", []),
    ("Reach us through JobStreet or LinkedIn", []),
    ("Good command of English and Bahasa Malaysia", ["English", "Bahasa Malaysia"]),
    # a capitalised run that a role word edges is a name only in a list of names
    ("Hands-on with Meta Ads Manager, Google Analytics 4, Canva and TikTok", [
        "Google Analytics", "Canva", "TikTok", "Meta Ads Manager"]),
    ("We hired a Regional Sales Manager last year", []),
])
def test_candidate_terms_by_shape_and_position(text, found):
    assert pt.candidate_terms(text) == found


def test_candidate_terms_whole_body_in_first_seen_order_without_a_cap():
    tools = [f"Tool{i}X" for i in range(40)]
    posting = ("---\ncompany: Acme\n---\n\n## Description\n\n**What you will do**\n"
               f"- Build with {', '.join(tools[:20])}\n- Then {', '.join(tools[20:])}, Tool0X again\n\n"
               "**What we offer**\n- A MacBook and ESOP\n")
    assert pt.candidate_terms(posting) == tools


# --- blocks: the lead-in line decides the kind of the lines under it ------------------------

@pytest.mark.parametrize("lead,kept", [
    ("Requirements", True), ("**Requirements**", True), ("### Qualifications", True),
    ("Nice to have:", True), ("What you'll do", True), ("Responsibilities:", True),
    ("What Essential Skills You Will Need", True),
    ("Here's what you'll enjoy as part of our team:", False), ("Benefits", False),
    ("**What we offer**", False), ("Perks & Benefits:", False), ("## About us", False),
    ("Life at Grab", False), ("Our office location:", False), ("How to apply", False),
])
def test_the_lead_in_line_decides_whether_the_lines_under_it_name_skills(lead, kept):
    assert ("Terraform" in keywords(f"{lead}\n- Experience with Terraform\n- Written Kafka pipelines\n")) is kept


@pytest.mark.parametrize("line", [
    "Information security fundamentals matter here",   # a section word inside a sentence is no lead-in
    "Package management experience required here",
    "Compensation benchmarking exposure is useful",
    "Duties may vary by project needs",
    "Culture fit matters more than tenure",
])
def test_a_sentence_with_a_section_word_does_not_end_the_requirements(line):
    posting = f"Requirements\nGo, Kafka, Redis, gRPC and Kubernetes\n{line}\nWritten English, Docker and Terraform\n"
    assert {"English", "Docker", "Terraform"} <= set(keywords(posting))


@pytest.mark.parametrize("line", ["Additional Information", "Things we would love to see from you:"])
def test_a_heading_that_names_no_requirement_ends_the_requirements_block(line):
    posting = f"Requirements\nGo, Kafka, Redis, gRPC and Kubernetes\n{line}\nStakeholder reporting and release notes\n"
    assert {"Stakeholder reporting", "release notes"}.isdisjoint(keywords(posting))


def test_a_short_unrecognised_label_keeps_the_block_it_sits_in():
    posting = "Requirements\nBackend:\n- Go and Kafka\nTooling:\n- Terraform and Docker\n"
    assert {"Go", "Kafka", "Terraform", "Docker"} <= set(keywords(posting))


def test_benefit_text_gives_no_keyword_in_the_saved_jobstreet_format():
    """The saved-posting proof: benefits under a long lead-in, each item under its own "-" and led by an emoji."""
    posting = (FIXTURES / "posting-benefits.md").read_text(encoding="utf-8")
    kws = keywords(posting)
    assert {"React.js", "Next.js", ".NET Core", "Node.js", "MySQL", "Docker", "Agile"} <= set(kws)
    for noise in ("Annual Leave", "Gym", "Staff Insurance", "Inpatient", "Hybrid Working Arrangement",
                  "Corporate Tower", "Bandar Sunway", "Brightwell", "Harlow"):
        assert noise not in kws and noise not in pt.candidate_terms(posting)


def test_an_emoji_led_line_is_benefit_text_in_an_open_block_and_a_skill_line_under_requirements():
    open_block = "We hire in Kuala Lumpur\n🏋️ Free Access to Gym\n"
    assert pt.candidate_terms(open_block) == []
    assert "Terraform" in pt.candidate_terms("Requirements\n✅ Strong Terraform and Docker\n")


def test_a_line_under_a_stray_dash_can_still_be_a_heading():
    posting = "Requirements\n-\n\nKubernetes\n\n-\n\nBenefits\n\n- Free Snowflake\n"
    assert pt.candidate_terms(posting) == ["Kubernetes"]


@pytest.mark.parametrize("closing", ["To apply, please send your CV to Jobs@Acme.example.",
                                     "Please note that only shortlisted candidates will be contacted."])
def test_how_to_apply_text_gives_nothing(closing):
    assert pt.candidate_terms(f"Requirements\n- Python\n\n{closing}\n") == ["Python"]


def test_company_introduction_before_the_first_section_gives_nothing():
    posting = "Acme Payments is a Singapore fintech backed by Sequoia.\n\nRequirements\n- Go and Kafka\n"
    assert pt.candidate_terms(posting) == ["Go", "Kafka"]


def test_a_posting_with_no_sections_is_read_for_every_name_in_it():
    kws = keywords("We build payment rails in Go with PostgreSQL, gRPC and C++ at scale.")
    assert kws[:4] == ["Go", "PostgreSQL", "gRPC", "C++"]


# --- extract_keyword_groups -----------------------------------------------------------------

def test_keyword_groups_sample_posting_splits_must_and_nice():
    groups = pt.extract_keyword_groups(SAMPLE_JD.read_text(encoding="utf-8"))
    assert {"Go", "PostgreSQL", "gRPC", "Kubernetes", "English"} <= set(groups["must"])
    assert {"Payments", "AWS"} <= set(groups["nice"])
    assert not set(groups["must"]) & set(groups["nice"])
    everything = [k.lower() for k in groups["must"] + groups["nice"]]
    for noise in ("macbook", "esop", "finora", "merchants", "mentoring", "experience", "strong"):
        assert noise not in everything


def test_keyword_groups_of_the_junior_posting_keep_the_responsibilities_tools():
    groups = pt.extract_keyword_groups(JUNIOR_JD.read_text(encoding="utf-8"))
    must, nice = groups["must"], groups["nice"]
    assert {"Claude Code", "Cursor", "GitHub Copilot", "PHP", "Laravel", "MySQL", "Git", "Tailwind CSS"} <= set(must)
    assert {"Docker", "GitHub Actions", "CI/CD", "LLM", "RAG", "MCP", "TypeScript", "Next.js"} <= set(nice)
    for noise in ("welcome", "read", "debug", "command", "Exposure", "fresh graduates", "Computer Science",
                  "people's code", "features", "Actions", "GitHub"):
        assert noise not in must + nice


def test_keyword_groups_survive_requirement_lines_without_bullets():
    posting = "\n".join(line.removeprefix("- ") for line in SAMPLE_JD.read_text(encoding="utf-8").splitlines())
    assert {"Go", "gRPC", "Kubernetes", "PostgreSQL"} <= set(keywords(posting))


def test_keyword_groups_nothing_to_find_is_empty_not_filled_from_skipped_text():
    posting = "Requirements\nFintech domain\n\nAbout the team\nWe run Go and Kafka on AWS.\n"
    assert not {"Go", "Kafka", "AWS"} & set(keywords(posting))


@pytest.mark.parametrize("line", ["Able to read and debug other people's code", "Good command of English",
                                  "Exposure to cloud tools", "Fresh graduates are welcome",
                                  "Able to go the extra mile and express ideas clearly",
                                  "Strong teamwork and proactive attitude", "Detail-oriented and fast-paced"])
def test_keywords_drop_filler_and_soft_skill_runs(line):
    kws = keywords(f"Requirements\nGo, Kafka and Redis\n{line}\n")
    assert set(kws) <= {"Go", "Kafka", "Redis", "English", "cloud tools"}


PROSE_RUNS = [f"{w} lattice" for w in "amber birch cedar dune ember fjord grove heath iris jade".split()]


@pytest.mark.parametrize("n_tech,n_prose_kept", [(30, 0), (20, 5), (5, 10)])
def test_the_keyword_cap_limits_prose_runs_only(n_tech, n_prose_kept):
    tech = [f"Tool{i}X" for i in range(n_tech)]
    posting = "**Skills**\n" + ", ".join(PROSE_RUNS + tech) + "\n"
    assert keywords(posting) == tech + PROSE_RUNS[:n_prose_kept]


def test_the_keyword_cap_keeps_every_technical_term_in_both_groups():
    must, nice = [f"Tool{i}X" for i in range(15)], [f"Tool{i}Y" for i in range(15, 30)]
    groups = pt.extract_keyword_groups(
        f"Requirements\n{', '.join(must)}\n\nNice to have\n{', '.join(nice)}, {', '.join(PROSE_RUNS)}\n")
    assert groups == {"must": must, "nice": nice}


# --- requirement_phrases --------------------------------------------------------------------

@pytest.mark.parametrize("fixture,wanted,unwanted", [
    ("posting-accountant.md",
     ["accounts payable", "bank reconciliation", "month-end closing", "pivot tables", "e-invoicing"],
     ["annual leave", "medical card", "parking allowance", "free lunch", "meet tight", "tight deadlines",
      "audit firm", "management accounts", "intercompany billing"]),
    ("posting-marketing.md",
     ["digital marketing", "content writing", "social media management", "email campaigns",
      "influencer outreach", "copywriting"],
     ["staff discount", "birthday leave", "gym membership", "rooftop pantry", "creative agency"]),
])
def test_requirement_phrases_of_a_non_technical_posting(fixture, wanted, unwanted):
    phrases = pt.requirement_phrases((FIXTURES / fixture).read_text(encoding="utf-8"))
    assert set(wanted) <= set(phrases)
    assert not set(unwanted) & set(phrases)
    assert phrases == [p.lower() for p in phrases] and len(set(phrases)) == len(phrases)


def test_a_non_technical_posting_still_gives_its_names_as_terms():
    marketing = (FIXTURES / "posting-marketing.md").read_text(encoding="utf-8")
    assert {"Meta Ads Manager", "Google Analytics", "Canva", "TikTok", "SEO"} <= set(pt.candidate_terms(marketing))
    assert not {"Grab", "Shopee", "Nestle", "Lumen Studio"} & set(pt.candidate_terms(marketing))


@pytest.mark.parametrize("line,phrases", [
    ("Experience in accounts payable and bank reconciliation", ["accounts payable", "bank reconciliation"]),
    ("Knowledge of e-Invoicing", ["e-invoicing"]),
    ("Good copywriting skills", ["copywriting"]),
    ("Strong attention to detail and able to meet tight deadlines", []),
    ("Self-motivated, detail-oriented and fast-paced", []),
    ("Excellent communication and interpersonal skills", []),
    ("Experience in handling customer complaints, social media and one two three four five", [
        "handling customer complaints", "social media"]),
])
def test_requirement_phrases_by_rule(line, phrases):
    assert pt.requirement_phrases(f"Requirements\n- {line}\n") == phrases


@pytest.mark.parametrize("lead", ["Responsibilities", "Benefits", "About us"])
def test_requirement_phrases_come_from_requirement_and_nice_lines_only(lead):
    assert pt.requirement_phrases(f"{lead}\n- Experience in bank reconciliation\n") == []
    assert pt.requirement_phrases(f"Nice to have\n- Experience in bank reconciliation\n") == ["bank reconciliation"]


# --- the hints file -------------------------------------------------------------------------

def test_hints_file_names_the_everyday_word_names_and_says_it_is_a_hint():
    raw = HINTS.read_text(encoding="utf-8")
    assert "Last reviewed: 20" in raw and "never the gate" in raw
    names, everyday = pt.get_hints(HINTS)
    assert {"Kubernetes", "Terraform", "Go", "Spring"} <= names
    assert {"Go", "Spring", "Swift"} <= everyday and "Kubernetes" not in everyday
    assert everyday <= names


@pytest.mark.parametrize("make", [
    lambda tmp: tmp / "missing.txt",
    lambda tmp: (tmp / "bad.txt").write_bytes(b"Go*\n\xff\xfe broken\n") and tmp / "bad.txt",
])
def test_a_missing_or_unreadable_hints_file_gives_no_hints_and_no_crash(tmp_path, make):
    assert pt.get_hints(make(tmp_path)) == (frozenset(), frozenset())


def test_scripts_run_without_the_hints_file_and_still_find_names_by_position(tmp_path):
    scripts = tmp_path / "skills" / "job-hunting" / "scripts"
    shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    posting = tmp_path / "posting.md"
    posting.write_text("Requirements\n- Experience with Livewire and gRPC\n", encoding="utf-8")
    proc = subprocess.run([sys.executable, str(scripts / "posting_terms.py"), str(posting), "--json"],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["terms"] == ["Livewire", "gRPC"]
    resume = tmp_path / "resume.md"
    resume.write_text("Jane\nBuilt Livewire apps\n", encoding="utf-8")
    proc = subprocess.run([sys.executable, str(scripts / "ats_check.py"), str(resume), "--posting", str(posting)],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0 and "1/2 present — missing: gRPC" in proc.stdout, proc.stderr


# --- the command line -----------------------------------------------------------------------

def test_cli_prints_the_kind_each_line_was_read_as_then_terms_and_phrases(capsys):
    assert pt.main([str(FIXTURES / "posting-accountant.md")]) == 0
    out = capsys.readouterr().out
    assert f"terms version {pt.TERMS_VERSION}" in out
    assert "  must  - Knowledge of SST, e-Invoicing and MFRS reporting." in out
    assert "  skip  - 18 days Annual Leave, Medical Card and Parking Allowance" in out
    assert "Terms: Accounting, ACCA, CPA, SQL Accounting, AutoCount, SAP, Microsoft Excel, VLOOKUP, SST, MFRS" in out
    assert "Phrases: accounts payable, bank reconciliation, month-end closing, pivot tables, e-invoicing" in out


def test_cli_json_and_a_missing_file(capsys, tmp_path):
    assert pt.main([str(FIXTURES / "posting-marketing.md"), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["terms_version"] == pt.TERMS_VERSION and "copywriting" in data["phrases"]
    assert {b["kind"] for b in data["blocks"]} == {"must", "skip"}
    assert pt.main([str(tmp_path / "none.md")]) == 2
    assert "none.md" in capsys.readouterr().err
