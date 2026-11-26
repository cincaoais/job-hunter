"""Tests for search_jobs.py — criteria parsing, knockouts, dedupe, ranking, run().

Nothing here touches the network: `run()` is handed stub modules whose
`search()` returns normalized records built with `_common.job_record`.
"""
import json
import pathlib
import re
import sys
from types import SimpleNamespace

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import search_jobs  # noqa: E402
from _common import job_record  # noqa: E402

SAMPLE_PROFILE = (FIXTURES / "sample-profile.md").read_text(encoding="utf-8")
TEMPLATE_PROFILE = (
    ROOT / "skills" / "job-hunting" / "assets" / "profile-template.md"
).read_text(encoding="utf-8")


def job(**kw):
    """A normalized record with sane defaults, overridable per test."""
    fields = {
        "id": "fake:1", "title": "Backend Engineer", "company": "Acme",
        "location": "Kuala Lumpur", "mode": "Hybrid", "salary_min": 10000,
        "salary_max": 14000, "currency": "MYR", "salary_label": "MYR 10,000 - 14,000",
        "posted": "2026-09-20", "url": "https://example.com/1",
        "teaser": "Go and Python services, hybrid in KL",
    }
    source = kw.pop("source", "fake")
    country = kw.pop("country", "MY")
    fields.update(kw)
    return job_record(source, country, **fields)


class StubSource:
    """Minimal stand-in for a sources.* module."""

    def __init__(self, name, jobs, warnings=(), raises=None):
        self.NAME = name
        self.LAST_WARNINGS = []
        self._jobs = list(jobs)
        self._warnings = list(warnings)
        self._raises = raises
        self.calls = []

    def search(self, keywords, location, *, country, days=None, salary_min=None,
               pages=1, fetch=None):
        self.LAST_WARNINGS.clear()
        self.calls.append({"keywords": keywords, "location": location, "country": country,
                           "days": days, "salary_min": salary_min, "pages": pages})
        if self._raises:
            raise self._raises
        self.LAST_WARNINGS.extend(self._warnings)
        return [dict(j) for j in self._jobs]


# --- criteria read from the profile, observed through main() ---------------

PROFILE_LABELS = {
    "keywords": "Search keywords / title variants", "country": "Job market / country I'm hunting in",
    "location": "Location", "boards": "Job boards to search", "salary": "Salary expectation",
    "floor": "Search salary floor", "dealbreakers": "Dealbreakers (must avoid)",
    "seniority": "Target seniority", "roles": "Desired role(s)",
}


def profile(**fields):
    """A profile.md body with just the named fields; keywords default to one phrase."""
    fields = {"keywords": "backend engineer", **fields}
    return "".join(f"- **{PROFILE_LABELS[k]}:** {v}\n" for k, v in fields.items() if v is not None)


def search_with(workspace, monkeypatch, capsys, md=None, argv=(), jobs=()):
    """Run main() with every board a StubSource; only the first board returns `jobs`."""
    if md is not None:
        (workspace / "profile.md").write_text(md, encoding="utf-8")
    asked, stubs = [], {}

    def fake_get_sources(names):
        asked.extend(names)
        stubs.update({name: StubSource(name, jobs if i == 0 else []) for i, name in enumerate(names)})
        return stubs

    monkeypatch.setattr(search_jobs, "get_sources", fake_get_sources)
    code = search_jobs.main(list(argv))
    return SimpleNamespace(code=code, out=capsys.readouterr().out, names=asked,
                           stubs=stubs, board=stubs[asked[0]] if asked else None)


def test_main_reads_the_sample_profile(workspace, monkeypatch, capsys):
    jobs = [job(id="jobstreet:1"),
            job(id="jobstreet:2", company="Royal Gambling Bhd", title="Go Engineer"),
            job(id="jobstreet:3", company="Beta", teaser="Go services; 6-day work week")]
    r = search_with(workspace, monkeypatch, capsys, jobs=jobs)
    assert r.names == ["jobstreet", "linkedin"]
    assert [c["keywords"] for c in r.board.calls] == [
        "backend engineer", "software engineer", "senior backend engineer",
    ]
    assert r.board.calls[0]["country"] == "MY"
    assert r.board.calls[0]["salary_min"] == 9000
    assert r.board.calls[0]["location"] == "Kuala Lumpur"
    assert "- Royal Gambling Bhd — Go Engineer: dealbreaker: gambling industry" in r.out
    assert "- Beta — Backend Engineer: dealbreaker: 6-day work week" in r.out


def test_main_on_the_unfilled_template_searches_with_defaults(workspace, monkeypatch, capsys):
    r = search_with(workspace, monkeypatch, capsys, md=TEMPLATE_PROFILE, argv=["--keywords", "backend engineer"],
                    jobs=[job(id="jobstreet:1", title="Senior Backend Engineer")])
    assert r.names == ["jobstreet", "linkedin"]
    assert r.board.calls[0]["country"] == "MY"
    assert r.board.calls[0]["salary_min"] is None
    assert r.out.startswith("## 1 new posting (0 knocked out, 0 seen before)")


COUNTRY_CASES = [
    ("Singapore", "SG"),
    # Today's behaviour: any other country is its first two letters. IN is India's code, not
    # Indonesia's (ID); no board serves either, so the run warns. Open question for the owner.
    ("Indonesia", "IN"),
]


@pytest.mark.parametrize("value,country", COUNTRY_CASES, ids=[c[0] for c in COUNTRY_CASES])
def test_main_searches_in_the_profile_country(workspace, monkeypatch, capsys, value, country):
    r = search_with(workspace, monkeypatch, capsys, md=profile(country=value))
    assert r.board.calls[0]["country"] == country


# Each row: the salary line, the search-floor line, the market, the floor the board is given.
# A floor in the other market's currency stays local, so the board gets None.
SALARY_CASES = [
    pytest.param("RM 9,000–12,000 / month", None, "Malaysia", 9000, id="monthly range"),
    pytest.param("up to 8 months bonus, SGD 7,500 / month", None, "Singapore", 7500, id="noise first"),
    pytest.param("RM9k/month", None, "Malaysia", 9000, id="k suffix"),
    pytest.param("RM 120,000 per year", None, "Malaysia", 10000, id="annual"),
    pytest.param("SGD 96k p.a.", None, "Singapore", 8000, id="annual k"),
    pytest.param("RM 120,000 per year (RM 10,000/month)", None, "Malaysia", 10000,
                 id="annual plus monthly"),
    pytest.param("RM 1.5k / month", None, "Malaysia", 1500, id="decimal k"),
    pytest.param("", None, "Malaysia", None, id="unset"),
    pytest.param("RM 4,500 / month", "RM 3,000", "Malaysia", 3000, id="search floor wins"),
    pytest.param("RM 4,500 / month", "", "Malaysia", 4500, id="blank search floor"),
    pytest.param("RM9k/month", None, "Singapore", None, id="RM floor in SG stays local"),
    pytest.param("MYR 9,000", None, "Singapore", None, id="MYR floor in SG stays local"),
    pytest.param("S$8,000 / month", None, "Malaysia", None, id="S$ floor in MY stays local"),
    pytest.param("S$8,000 / month", None, "Singapore", 8000, id="S$ floor in SG"),
    pytest.param("9,000 per month, permanent", None, "Singapore", 9000, id="no currency: the market's"),
]


@pytest.mark.parametrize("salary,floor_line,market,board_floor", SALARY_CASES)
def test_main_gives_the_board_the_monthly_salary_floor(
        workspace, monkeypatch, capsys, salary, floor_line, market, board_floor):
    r = search_with(workspace, monkeypatch, capsys,
                    md=profile(country=market, salary=salary, floor=floor_line))
    assert r.board.calls[0]["salary_min"] == board_floor


LOCATION_CASES = [
    ("note in brackets", "Kuala Lumpur, Malaysia (Klang Valley is fine)", "Kuala Lumpur"),
    ("country only", "Kuala Lumpur, Malaysia", "Kuala Lumpur"),
    ("state kept", "Petaling Jaya, Selangor, Malaysia", "Petaling Jaya, Selangor"),
    ("after semicolon", "Penang; or remote", "Penang"),
    ("after spaced dash", "Kuala Lumpur - hybrid", "Kuala Lumpur"),
]


@pytest.mark.parametrize(
    "value,place", [c[1:] for c in LOCATION_CASES], ids=[c[0] for c in LOCATION_CASES]
)
def test_main_searches_only_the_place_in_the_location(workspace, monkeypatch, capsys, value, place):
    r = search_with(workspace, monkeypatch, capsys, md=profile(location=value))
    assert r.board.calls[0]["location"] == place


def test_main_reads_target_seniority_and_desired_roles(workspace, monkeypatch, capsys):
    jobs = [job(id="jobstreet:1", title="Product Manager"),
            job(id="jobstreet:2", title="Senior Backend Engineer")]
    r = search_with(workspace, monkeypatch, capsys, jobs=jobs, md=profile(
        seniority="junior", roles="Product Manager; QA Analyst", keywords="product manager, backend engineer"))
    assert r.out.startswith("## 1 new posting (1 knocked out")
    assert "| Product Manager |" in r.out
    assert "- Acme — Senior Backend Engineer: seniority: senior" in r.out


SOURCES_LINE_CASES = [
    pytest.param(
        {"jobstreet": [], "linkedin": [job(id="linkedin:1", source="linkedin")]},
        'Sources: jobstreet 0 (no rows for location "Kuala Lumpur", '
        'check profile section 1 Location) · linkedin 1',
        id="a board with no rows warns when another has some"),
    pytest.param(
        {"jobstreet": [], "linkedin": []}, "Sources: jobstreet 0 · linkedin 0",
        id="no warning when every board is empty"),
]


@pytest.mark.parametrize("rows,expected", SOURCES_LINE_CASES)
def test_the_sources_line_of_the_markdown(rows, expected):
    criteria = {"keywords": ["x"], "location": "Kuala Lumpur", "country": "MY"}
    sources = {name: StubSource(name, jobs) for name, jobs in rows.items()}
    out = search_jobs.run(criteria, sources=sources, seen={})
    line = search_jobs.render_markdown(out["new"], out["knocked_out"], sources=out["sources"])
    assert line.splitlines()[-1] == expected


# --- knockout ----------------------------------------------------------------

FLOOR_AND_DEALBREAKERS = {
    "salary_min": 9000,
    "dealbreakers": ["6-day work week", "fully onsite", "gambling industry"],
}
SIX_DAY_OR_GAMBLING = {"dealbreakers": ["6-day work week", "gambling industry"]}

KNOCKOUT_CASES = [
    ("clean", FLOOR_AND_DEALBREAKERS, {}, None),
    ("gambling company", FLOOR_AND_DEALBREAKERS, {"company": "Royal Flush Gambling Sdn Bhd"},
     "dealbreaker: gambling industry"),
    ("gambling teaser", FLOOR_AND_DEALBREAKERS,
     {"teaser": "Go backend for our online gambling platform"}, "dealbreaker: gambling industry"),
    ("multiword phrase", FLOOR_AND_DEALBREAKERS,
     {"teaser": "Go services; 6-day work week, hybrid after probation"},
     "dealbreaker: 6-day work week"),
    ("absent dealbreaker", FLOOR_AND_DEALBREAKERS, {"teaser": "hybrid Python role"}, None),
    ("below floor", FLOOR_AND_DEALBREAKERS, {"salary_min": 4000, "salary_max": 6000},
     "salary below floor"),
    ("no salary", FLOOR_AND_DEALBREAKERS, {"salary_min": None, "salary_max": None}, None),
    ("no criteria never knocks out", {}, {"title": "Croupier", "company": "Gambling Bhd"}, None),
    ("variant: commission-only kept", {"dealbreakers": ["commission-only roles"]},
     {"teaser": "Base salary plus commission on closed deals"}, None),
    ("variant: contract work kept", {"dealbreakers": ["contract work"]},
     {"teaser": "Contract negotiation with vendors, permanent headcount"}, None),
    ("variant: gambling category dropped", {"dealbreakers": ["gambling industry"]},
     {"teaser": "Go backend for our online gambling platform"}, "dealbreaker: gambling industry"),
    ("variant: full phrase dropped", {"dealbreakers": ["commission-only roles"]},
     {"teaser": "This is a commission-only role, no base"}, "dealbreaker: commission-only roles"),
    ("negated: no", SIX_DAY_OR_GAMBLING, {"teaser": "Go services; no 6-day work week, hybrid"}, None),
    ("negated: not", SIX_DAY_OR_GAMBLING, {"teaser": "This is not a 6-day work week role"}, None),
    ("negated: without", SIX_DAY_OR_GAMBLING,
     {"teaser": "Competitive pay without any 6 day work week"}, None),
    ("negated: non-", SIX_DAY_OR_GAMBLING, {"teaser": "A non-gambling company"}, None),
    ("negated and real", SIX_DAY_OR_GAMBLING,
     {"teaser": "no 6-day work week in KL; 6-day work week in Penang"},
     "dealbreaker: 6-day work week"),
    ("punctuation ends the negation", SIX_DAY_OR_GAMBLING,
     {"teaser": "No agencies. 6-day work week"}, "dealbreaker: 6-day work week"),
    ("an unrelated word containing no", SIX_DAY_OR_GAMBLING,
     {"teaser": "Casino-free; 6-day work week"}, "dealbreaker: 6-day work week"),
]


@pytest.mark.parametrize(
    "criteria,fields,reason", [c[1:] for c in KNOCKOUT_CASES], ids=[c[0] for c in KNOCKOUT_CASES]
)
def test_knockout(criteria, fields, reason):
    assert search_jobs.knockout(job(**fields), criteria) == reason


SENIORITY_CASES = [
    ("junior sees junior", "junior", "Junior PHP Developer", None),
    ("junior sees graduate", "junior", "Graduate Software Engineer", None),
    ("junior sees intern", "junior", "Software Engineering Intern", None),
    ("junior sees mid", "junior", "Mid-Level Backend Developer", None),
    ("junior sees untitled", "junior", "Backend Developer", None),
    *[(f"junior loses {word}", "junior", f"{word} Backend Engineer", f"seniority: {word.lower()}", {"keywords": ["backend engineer"]})
      for word in ("Senior", "Lead", "Staff", "Principal", "Head", "Manager", "Director", "Architect")],
    ("junior loses sr.", "junior", "Sr. Software Engineer", "seniority: sr"),
    ("senior loses intern", "senior", "Software Engineering Intern", "seniority: intern"),
    ("senior loses graduate", "senior", "Graduate Trainee Programme", "seniority: graduate"),
    ("senior loses junior", "senior", "Junior Developer", "seniority: junior"),
    ("senior keeps mid", "senior", "Mid-Level Developer", None),
    ("senior keeps lead", "senior", "Lead Software Engineer", None),
    ("mid to senior keeps junior", "mid moving to senior", "Junior Developer", None),
    ("mid to senior loses intern", "mid moving to senior", "Intern", "seniority: intern"),
    ("a range title is judged by its nearest level", "senior", "Junior to Mid Developer", None,
     {"keywords": ["developer"]}),
    ("blank target", "", "Senior Engineer", None),
    ("unrecognised target", "wizard", "Senior Engineer", None),
    ("a word inside another word", "junior", "Seniority Systems Engineer", None),
    ("role keyword keeps Product Manager", "junior", "Product Manager", None, {"keywords": ["product manager"]}),
    ("role keyword keeps Associate Product Manager", "junior", "Associate Product Manager", None,
     {"keywords": ["product manager"]}),
    ("role keyword still drops senior", "junior", "Senior Product Manager", "seniority: senior",
     {"keywords": ["product manager"]}),
    ("another level word still drops", "junior", "Engineering Manager", "seniority: manager",
     {"keywords": ["software engineer"]}),
    ("role keyword keeps Solutions Architect", "junior", "Solutions Architect", None,
     {"keywords": ["solutions architect"]}),
    ("a plural keyword names the role too", "junior", "Product Manager", None, {"keywords": ["product managers"]}),
    *[(f"junior target, title {title!r}", "junior", title, reason, {"keywords": ["software engineer"]})
      for title, reason in (
          ("Customer Service Staff", None), ("Sales Lead Generation Executive", None), ("Head Chef", None),
          ("Staff Software Engineer", "seniority: staff"), ("Lead Engineer", "seniority: lead"),
          ("Software Engineering Lead", "seniority: lead"), ("Senior Software Engineer", "seniority: senior"))],
    ("desired role names the role too", "junior", "Product Manager", None, {"roles": ["Product Manager"]}),
]


@pytest.mark.parametrize("case", SENIORITY_CASES, ids=[c[0] for c in SENIORITY_CASES])
def test_knockout_seniority(case):
    _, target, title, reason, *extra = case
    criteria = {"seniority": target, **(extra[0] if extra else {})}
    assert search_jobs.knockout(job(title=title), criteria) == reason


def test_run_lists_a_seniority_knockout_under_knocked_out():
    stub = StubSource("fake", [job(id="fake:1", title="Junior Backend Engineer"),
                               job(id="fake:2", title="Senior Backend Engineer", company="Beta")])
    out = search_jobs.run({**BASE, "seniority": "junior"}, sources={"fake": stub}, seen={},
                          today="2026-09-22")
    assert [j["id"] for j in out["new"]] == ["fake:1"]
    text = search_jobs.render_markdown(out["new"], out["knocked_out"], sources=out["sources"])
    assert "### Knocked out" in text and "- Beta — Senior Backend Engineer: seniority: senior" in text


def test_a_k_suffix_salary_label_is_not_below_the_floor():
    from sources import jobstreet
    low, high = jobstreet.parse_salary("$5k - $6k p.m.")
    assert search_jobs.knockout(job(salary_min=low, salary_max=high), {"salary_min": 4000}) is None


@pytest.mark.parametrize("value, market, names, unsearched", [
    ("JobStreet MY, Glassdoor", "Malaysia", ["jobstreet"], ["Glassdoor"]),
    ("Glassdoor", "Malaysia", ["jobstreet", "linkedin"], ["Glassdoor"]),
    ("LinkedIn, mycareersfuture", "Singapore", ["mcf", "linkedin"], []),
    ("MyCareersFuture, Glassdoor, Craigslist", "Singapore", ["mcf"], ["Glassdoor", "Craigslist"]),
])
def test_boards_the_script_cannot_search_are_named_on_the_sources_line(
        workspace, monkeypatch, capsys, value, market, names, unsearched):
    r = search_with(workspace, monkeypatch, capsys, md=profile(country=market, boards=value),
                    jobs=[job(id=f"{names[0]}:1")])
    assert r.names == names
    line = r.out.splitlines()[-1]
    note = "not searched: no script source (use web search or paste the posting)"
    assert all(f"{name} {note}" in line for name in unsearched)
    assert ("not searched" in line) == bool(unsearched)


# --- dedupe ------------------------------------------------------------------

def test_dedupe_first_run_returns_all_and_records_first_seen():
    jobs = [job(id="fake:1"), job(id="fake:2", title="Platform Engineer")]
    out, seen = search_jobs.dedupe(jobs, {}, today="2026-09-22")
    assert [j["id"] for j in out] == ["fake:1", "fake:2"]
    assert seen == {"fake:1": "2026-09-22", "fake:2": "2026-09-22"}


def test_dedupe_second_run_drops_repeats_and_keeps_the_original_date():
    jobs = [job(id="fake:1"), job(id="fake:2", title="Platform Engineer")]
    _, seen = search_jobs.dedupe(jobs, {}, today="2026-09-20")
    out, seen2 = search_jobs.dedupe(jobs + [job(id="fake:3", title="SRE")], seen,
                                   today="2026-09-22")
    assert [j["id"] for j in out] == ["fake:3"]
    assert seen2["fake:1"] == "2026-09-20"
    assert seen2["fake:3"] == "2026-09-22"


def test_dedupe_does_not_mutate_the_caller_s_seen_map():
    seen = {}
    search_jobs.dedupe([job()], seen, today="2026-09-22")
    assert seen == {}


def test_dedupe_keep_seen_returns_repeats_for_the_all_flag():
    _, seen = search_jobs.dedupe([job()], {}, today="2026-09-20")
    out, _ = search_jobs.dedupe([job()], seen, today="2026-09-22", keep_seen=True)
    assert len(out) == 1


DEDUPE_CASES = [
    ("the same posting on two boards: the higher-priority board wins",
     [job(id="linkedin:9", source="linkedin"), job(id="jobstreet:9", source="jobstreet")],
     ["jobstreet:9"]),
    ("different postings from the same company",
     [job(id="fake:1"), job(id="fake:2", title="Data Engineer")], ["fake:1", "fake:2"]),
    ("the same title in different cities",
     [job(id="fake:1", location="Kuala Lumpur"), job(id="fake:2", location="Penang")],
     ["fake:1", "fake:2"]),
    ("the same title and city on two boards: the higher-priority board wins",
     [job(id="linkedin:9", source="linkedin", location="Kuala Lumpur"),
      job(id="jobstreet:9", source="jobstreet",
          location="Kuala Lumpur, Federal Territory of Kuala Lumpur")],
     ["jobstreet:9"]),
    ("rows with no company that share title and city stay distinct",
     [job(id="jobstreet:1", source="jobstreet", company=""),
      job(id="jobstreet:2", source="jobstreet", company="")],
     ["jobstreet:1", "jobstreet:2"]),
    ("a blank-company row with the same id collapses",
     [job(id="jobstreet:1", company=""), job(id="jobstreet:1", company="")], ["jobstreet:1"]),
]


@pytest.mark.parametrize(
    "jobs,kept", [c[1:] for c in DEDUPE_CASES], ids=[c[0] for c in DEDUPE_CASES]
)
def test_dedupe_collapses_duplicates_and_keeps_distinct_postings(jobs, kept):
    out, _ = search_jobs.dedupe(jobs, {}, today="2026-09-22")
    assert [j["id"] for j in out] == kept


# --- rank --------------------------------------------------------------------

RANK_CASES = [
    ("freshness, then salary, then source",
     [job(id="a", posted="2026-09-10", salary_max=30000),
      job(id="b", posted="", salary_max=99000),
      job(id="c", posted="2026-09-20", salary_max=12000, source="linkedin"),
      job(id="d", posted="2026-09-20", salary_max=12000, source="jobstreet"),
      job(id="e", posted="2026-09-20", salary_max=20000, source="mcf")],
     ["e", "d", "c", "a", "b"]),
    ("unknown salary after a known one on the same day",
     [job(id="a", posted="2026-09-20", salary_max=None),
      job(id="b", posted="2026-09-20", salary_max=5000)],
     ["b", "a"]),
]


@pytest.mark.parametrize(
    "jobs,order", [c[1:] for c in RANK_CASES], ids=[c[0] for c in RANK_CASES]
)
def test_rank(jobs, order):
    assert [j["id"] for j in search_jobs.rank(jobs)] == order


# --- run ---------------------------------------------------------------------

BASE = {
    "keywords": ["backend engineer"], "location": "Kuala Lumpur", "country": "MY",
    "salary_min": 9000,
    "dealbreakers": ["gambling industry"], "boards": ["fake"], "days": None, "pages": 1,
}


def test_run_splits_new_and_knocked():
    stub = StubSource("fake", [
        job(id="fake:1"),
        job(id="fake:2", company="Royal Gambling Bhd", title="Go Engineer"),
    ])
    out = search_jobs.run(BASE, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert [j["id"] for j in out["new"]] == ["fake:1"]
    assert "needs_look" not in out
    assert [(j["id"], reason) for j, reason in out["knocked_out"]] == [
        ("fake:2", "dealbreaker: gambling industry"),
    ]
    assert out["sources"]["fake"]["count"] == 2
    assert stub.calls[0]["keywords"] == "backend engineer"
    assert stub.calls[0]["country"] == "MY"


def test_run_reports_each_keyword_s_board_total_per_source():
    stub = StubSource("fake", [job(id="fake:1")])
    stub.LAST_TOTAL = 1239
    crit = {**BASE, "keywords": ["backend engineer", "php developer"]}
    out = search_jobs.run(crit, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert out["sources"]["fake"]["totals"] == {"backend engineer": 1239, "php developer": 1239}
    plain = search_jobs.run(BASE, sources={"fake": StubSource("fake", [])}, seen={}, today="2026-09-22")
    assert plain["sources"]["fake"]["totals"] == {}


def test_run_keeps_a_posting_without_any_must_have_words():
    stub = StubSource("fake", [
        job(id="fake:1", title="Backend Engineer", teaser="shift rosters, stock counts"),
    ])
    out = search_jobs.run(BASE, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert [j["id"] for j in out["new"]] == ["fake:1"]
    assert out["knocked_out"] == []


def test_run_queries_every_keyword():
    stub = StubSource("fake", [job()])
    criteria = dict(BASE, keywords=["backend engineer", "golang"])
    search_jobs.run(criteria, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert [c["keywords"] for c in stub.calls] == ["backend engineer", "golang"]


def test_run_drops_stale_postings_and_keeps_undated_ones():
    stub = StubSource("fake", [
        job(id="fake:1", posted="2026-09-22"),
        job(id="fake:2", posted="2026-08-01", title="Old Role"),
        job(id="fake:3", posted="", company="Beta", title="Backend Engineer"),
    ])
    criteria = dict(BASE, days=3)
    out = search_jobs.run(criteria, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert sorted(j["id"] for j in out["new"]) == ["fake:1", "fake:3"]
    assert stub.calls[0]["days"] == 3


def test_run_records_source_warnings():
    stub = StubSource("fake", [], warnings=["fake: HTTP 429 at page 2, stopped"])
    out = search_jobs.run(BASE, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert out["sources"]["fake"]["warnings"] == ["fake: HTTP 429 at page 2, stopped"]


def test_run_stops_querying_a_source_that_warned():
    stub = StubSource("fake", [], warnings=["fake: HTTP 429 at page 1, stopped"])
    criteria = dict(BASE, keywords=["a", "b", "c"])
    search_jobs.run(criteria, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert len(stub.calls) == 1


def test_run_survives_a_source_that_raises():
    boom = StubSource("fake", [], raises=RuntimeError("kaboom"))
    ok = StubSource("other", [job(id="other:1")])
    out = search_jobs.run(dict(BASE, boards=["fake", "other"]),
                          sources={"fake": boom, "other": ok}, seen={}, today="2026-09-22")
    assert [j["id"] for j in out["new"]] == ["other:1"]
    assert any("RuntimeError" in w for w in out["sources"]["fake"]["warnings"])


def test_run_skips_a_source_that_does_not_serve_the_country():
    stub = StubSource("mcf", [job(id="mcf:1")])
    out = search_jobs.run(BASE, sources={"mcf": stub}, seen={}, today="2026-09-22")
    assert stub.calls == []
    assert out["sources"]["mcf"]["skipped"]
    assert out["new"] == []


def test_run_reports_an_unavailable_optional_source():
    stub = StubSource("fakeboard", [])
    stub.UNAVAILABLE_REASON = "needs an API key"
    out = search_jobs.run(BASE, sources={"fakeboard": stub}, seen={}, today="2026-09-22")
    assert out["sources"]["fakeboard"]["skipped"] == "needs an API key"


def test_run_returns_ranked_new_jobs():
    stub = StubSource("fake", [
        job(id="fake:1", posted="2026-09-10"),
        job(id="fake:2", posted="2026-09-21", title="Senior Backend Engineer"),
    ])
    out = search_jobs.run(BASE, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert [j["id"] for j in out["new"]] == ["fake:2", "fake:1"]


# --- render_markdown ---------------------------------------------------------

def test_render_markdown_has_the_table_sections_and_sources_line():
    jobs = [job(id="fake:1")]
    knocked = [(job(id="fake:2", company="Gambling Bhd"), "dealbreaker: gambling industry")]
    stats = {
        "jobstreet": {"count": 42, "warnings": [], "skipped": ""},
        "linkedin": {"count": 0, "warnings": ["linkedin: HTTP 429 at page 2, stopped"],
                     "skipped": ""},
        "fakeboard": {"count": 0, "warnings": [], "skipped": "needs an API key"},
    }
    md = search_jobs.render_markdown(jobs, knocked, sources=stats, seen_before=4)
    assert md.startswith("## 1 new posting (1 knocked out, 4 seen before)")
    assert "| # | Posted | Source | Company | Role | Location / mode | Salary | Link |" in md
    assert "### Knocked out" in md
    assert "- Gambling Bhd — Backend Engineer: dealbreaker: gambling industry" in md
    assert "jobstreet 42" in md
    assert "429 at page 2, stopped" in md
    assert "fakeboard skipped: needs an API key" in md


def test_render_markdown_has_no_soft_bucket():
    md = search_jobs.render_markdown([job(title="Warehouse Supervisor")], [], sources={})
    assert "Needs a look" not in md
    assert "needs a look" not in md


def test_render_markdown_says_zero_new_since_last_run():
    md = search_jobs.render_markdown([], [], sources={})
    assert "0 new since last run" in md
    assert "###" not in md


def test_render_markdown_escapes_pipes_in_titles():
    md = search_jobs.render_markdown([job(title="Engineer | Backend")], [], sources={})
    assert "Engineer \\| Backend" in md


# --- main --------------------------------------------------------------------

@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path))
    (tmp_path / "profile.md").write_text(SAMPLE_PROFILE, encoding="utf-8")
    (tmp_path / "seen-jobs.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(search_jobs, "today_iso", lambda: "2026-09-22")
    return tmp_path


def test_main_prints_markdown_and_saves_only_the_kept_postings_as_seen(workspace, monkeypatch, capsys):
    jobs = [job(id="jobstreet:1"),
            job(id="jobstreet:2", company="Royal Gambling Bhd", title="Go Engineer")]
    r = search_with(workspace, monkeypatch, capsys, argv=["--keywords", "backend engineer"], jobs=jobs)
    assert r.code == 0
    assert r.out.startswith("## 1 new posting (1 knocked out, 0 seen before)")
    seen = json.loads((workspace / "seen-jobs.json").read_text(encoding="utf-8"))
    assert seen == {"jobstreet:1": "2026-09-22"}


@pytest.mark.parametrize("flags,headline", [
    ([], "## 0 new since last run (0 knocked out, 1 seen before)"),
    (["--all"], "## 1 new posting (0 knocked out, 1 seen before)"),
])
def test_main_leaves_out_postings_seen_on_an_earlier_run_unless_all(
        workspace, monkeypatch, capsys, flags, headline):
    (workspace / "seen-jobs.json").write_text('{"jobstreet:1": "2026-09-01"}', encoding="utf-8")
    r = search_with(workspace, monkeypatch, capsys, argv=flags, jobs=[job(id="jobstreet:1")])
    assert r.out.startswith(headline)
    seen = json.loads((workspace / "seen-jobs.json").read_text(encoding="utf-8"))
    assert seen == {"jobstreet:1": "2026-09-01"}


def test_main_json_output(workspace, monkeypatch, capsys):
    stub = StubSource("jobstreet", [job(id="jobstreet:1")])
    monkeypatch.setattr(search_jobs, "get_sources", lambda names: {"jobstreet": stub})
    assert search_jobs.main(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"new", "knocked_out", "sources"}
    assert payload["new"][0]["id"] == "jobstreet:1"


def test_main_no_seen_does_not_write_the_file(workspace, monkeypatch, capsys):
    stub = StubSource("jobstreet", [job(id="jobstreet:1")])
    monkeypatch.setattr(search_jobs, "get_sources", lambda names: {"jobstreet": stub})
    assert search_jobs.main(["--no-seen"]) == 0
    capsys.readouterr()
    assert (workspace / "seen-jobs.json").read_text(encoding="utf-8") == "{}"


def test_main_flags_override_the_profile(workspace, monkeypatch, capsys):
    stub = StubSource("jobstreet", [])
    monkeypatch.setattr(search_jobs, "get_sources", lambda names: {"jobstreet": stub})
    assert search_jobs.main(["--keywords", "sre, platform", "--location", "Penang",
                             "--country", "MY", "--days", "2", "--pages", "3",
                             "--salary-min", "12000"]) == 0
    capsys.readouterr()
    assert [c["keywords"] for c in stub.calls] == ["sre", "platform"]
    assert stub.calls[0]["location"] == "Penang"
    assert stub.calls[0]["days"] == 2
    assert stub.calls[0]["pages"] == 3
    assert stub.calls[0]["salary_min"] == 12000


def test_main_zero_results_still_exits_zero(workspace, monkeypatch, capsys):
    monkeypatch.setattr(search_jobs, "get_sources",
                        lambda names: {"jobstreet": StubSource("jobstreet", [])})
    assert search_jobs.main([]) == 0
    assert "0 new since last run" in capsys.readouterr().out


def test_main_rejects_an_unknown_source(workspace, capsys):
    with pytest.raises(SystemExit) as exc:
        search_jobs.main(["--sources", "monster"])
    assert exc.value.code == 2


def test_main_without_keywords_explains_itself(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path))
    (tmp_path / "profile.md").write_text(TEMPLATE_PROFILE, encoding="utf-8")
    assert search_jobs.main([]) == 2
    assert "keywords" in capsys.readouterr().err.lower()


def test_default_sources_follow_the_country():
    assert search_jobs.default_sources("MY") == ["jobstreet", "linkedin"]
    assert search_jobs.default_sources("SG") == ["jobstreet", "mcf", "linkedin"]


def test_get_sources_imports_the_real_modules():
    mods = search_jobs.get_sources(["jobstreet", "mcf"])
    assert mods["jobstreet"].NAME == "jobstreet"
    assert mods["mcf"].NAME == "mcf"


# --- final review: the salary floor's currency, an unsupported country --------

RM_FLOOR = {"salary_min": 15000, "salary_currency": "MYR"}

FLOOR_CURRENCY_CASES = [
    ("sgd posting kept", {"currency": "SGD", "country": "SG", "salary_max": 8000}, None),
    ("rm posting knocked", {"currency": "MYR", "salary_max": 9000}, "salary below floor"),
    ("no currency, same market", {"currency": "", "country": "MY", "salary_max": 9000},
     "salary below floor"),
    ("no currency, other market", {"currency": "", "country": "SG", "salary_max": 9000}, None),
]


@pytest.mark.parametrize(
    "fields,reason", [c[1:] for c in FLOOR_CURRENCY_CASES], ids=[c[0] for c in FLOOR_CURRENCY_CASES]
)
def test_salary_floor_applies_only_in_its_own_currency(fields, reason):
    assert search_jobs.knockout(job(**fields), dict(RM_FLOOR)) == reason


def test_run_keeps_a_foreign_floor_away_from_the_board_filter():
    stub = StubSource("fake", [job(id="fake:1", currency="SGD", country="SG", salary_max=8000)])
    criteria = dict(BASE, country="SG", salary_currency="MYR", salary_min=15000)
    out = search_jobs.run(criteria, sources={"fake": stub}, seen={}, today="2026-09-22")
    assert stub.calls[0]["salary_min"] is None
    assert [j["id"] for j in out["new"]] == ["fake:1"]


def test_run_names_an_unsupported_country():
    """The real jobstreet guard fires before any request; a request would fail the test."""
    from sources import jobstreet

    def no_network(*args, **kwargs):
        raise AssertionError("reached the network")

    class Board:
        NAME = "jobstreet"
        LAST_WARNINGS = []

        def search(self, *args, **kwargs):
            return jobstreet.search(*args, fetch=no_network, **kwargs)

    out = search_jobs.run(dict(BASE, country="ID"), sources={"jobstreet": Board()}, seen={},
                          today="2026-09-22")
    assert out["sources"]["jobstreet"]["warnings"] == ["jobstreet: unsupported country ID"]


# --- title variants, relevance, repeats and --limit ---------------------------------

def table_titles(out):
    return [line.split("|")[5].strip() for line in out.splitlines() if re.match(r"\| \d+ \|", line)]


def accounts_jobs():
    return [job(id="jobstreet:1", title="Accounts Executive", company="Acme", posted="2026-09-10"),
            job(id="jobstreet:2", title="Key Account Manager", company="Beta", posted="2026-09-21"),
            job(id="jobstreet:3", title="Sales Executive", company="Gamma", posted="2026-09-21")]


def test_a_note_on_the_title_variants_line_is_not_a_search_word(workspace, monkeypatch, capsys):
    r = search_with(workspace, monkeypatch, capsys,
                    md=profile(keywords="backend engineer (agreed by the user 2026-11-26), golang [from the review]"))
    assert [c["keywords"] for c in r.board.calls] == ["backend engineer", "golang"]


def test_on_role_rows_come_first_then_neighbours_and_an_off_role_row_is_listed_as_knocked_out(
        workspace, monkeypatch, capsys):
    r = search_with(workspace, monkeypatch, capsys, md=profile(keywords="accounts executive"), jobs=accounts_jobs())
    assert table_titles(r.out) == ["Accounts Executive", "Key Account Manager"]
    assert "- Gamma — Sales Executive: off-role title" in r.out
    assert "Titles: row 2 shares only part of a keyword with the title." in r.out
    assert r.out.startswith("## 2 new postings (1 knocked out, 0 seen before)")


def test_a_posting_several_keywords_found_is_listed_once_in_the_table_the_knocked_out_list_and_the_json(
        workspace, monkeypatch, capsys):
    md = profile(keywords="accounts executive, finance executive")
    text = search_with(workspace, monkeypatch, capsys, md=md, jobs=accounts_jobs(), argv=["--no-seen"]).out
    assert table_titles(text) == ["Accounts Executive", "Key Account Manager"]
    assert text.count("Sales Executive: off-role title") == 1
    data = json.loads(search_with(workspace, monkeypatch, capsys, md=md, jobs=accounts_jobs(),
                                  argv=["--json", "--no-seen"]).out)
    ids = [j["id"] for j in data["new"]] + [j["id"] for j, _ in data["knocked_out"]]
    assert sorted(ids) == ["jobstreet:1", "jobstreet:2", "jobstreet:3"]
    assert [reason for _, reason in data["knocked_out"]] == ["off-role title"]


def test_limit_caps_the_table_says_so_and_leaves_the_hidden_rows_unseen(workspace, monkeypatch, capsys):
    jobs = [job(id=f"jobstreet:{i}", company=f"Firm {i}", posted=f"2026-09-{10 + i}") for i in range(1, 4)]
    r = search_with(workspace, monkeypatch, capsys, jobs=jobs, argv=["--limit", "2"])
    assert len(table_titles(r.out)) == 2
    assert "Titles: showing the first 2 of 3, the rest stay unseen (--limit raises the cap)." in r.out
    seen = json.loads((workspace / "seen-jobs.json").read_text(encoding="utf-8"))
    assert sorted(seen) == ["jobstreet:2", "jobstreet:3"]


def test_limit_below_one_is_refused(workspace, monkeypatch, capsys):
    with pytest.raises(SystemExit) as stop:
        search_with(workspace, monkeypatch, capsys, argv=["--limit", "0"])
    assert stop.value.code == 2


def test_a_user_whose_keywords_match_every_recorded_row_sees_them_ranked_as_before(workspace, monkeypatch, capsys):
    from sources import mcf
    rows = mcf.parse_search((FIXTURES / "recorded" / "mcf_search.json").read_bytes(), country="SG")
    r = search_with(workspace, monkeypatch, capsys, jobs=rows, argv=["--keywords", "software engineer", "--country", "SG",
                                                                    "--sources", "mcf", "--no-seen"])
    assert r.out.startswith(f"## {len(rows)} new postings (0 knocked out, 0 seen before)")
    assert "Titles:" not in r.out
    assert table_titles(r.out) == [j["title"] for j in search_jobs.rank(rows)]
