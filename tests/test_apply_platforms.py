import json
import pathlib
import re
import subprocess
import sys
from dataclasses import replace

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
RECORDED = pathlib.Path(__file__).resolve().parent / "fixtures" / "recorded"
sys.path.insert(0, str(SCRIPTS))

import apply_platforms as ap  # noqa: E402


def recorded_posting_urls() -> list[str]:
    urls: list[str] = []
    detail = json.loads((RECORDED / "jobstreet_detail.json").read_text(encoding="utf-8"))
    urls.append(detail["data"]["jobDetails"]["job"]["shareLink"])
    for name in ("linkedin_detail.html", "linkedin_search.html"):
        text = (RECORDED / name).read_text(encoding="utf-8")
        for url in re.findall(r"https://[a-z]+\.linkedin\.com/jobs/view/[A-Za-z0-9\-]+", text):
            if url not in urls:
                urls.append(url)
    mcf = (RECORDED / "mcf_detail.json").read_text(encoding="utf-8")
    for url in re.findall(r"https://www\.mycareersfuture\.gov\.sg/job/[^\"\\\s]+", mcf):
        if url not in urls:
            urls.append(url)
    return urls


CASES = [
    ("https://boards.greenhouse.io/acme/jobs/123", "greenhouse", "auto", "none-found"),
    ("https://job-boards.greenhouse.io/acme/jobs/123", "greenhouse", "auto", "none-found"),
    ("https://acme.example/careers/apply?gh_jid=123", "greenhouse", "auto", "none-found"),
    ("https://jobs.lever.co/acme/abc-123", "lever", "auto", "none-found"),
    ("https://jobs.ashbyhq.com/acme/abc-123", "ashby", "auto", "none-found"),
    ("https://apply.workable.com/acme/j/ABC123/", "workable", "auto", "none-found"),
    ("https://jobs.smartrecruiters.com/Acme/12345678-engineer", "smartrecruiters", "fill", "none-found"),
    ("https://my.jobstreet.com/job/1", "jobstreet", "auto", "bans-automation"),
    ("https://sg.jobstreet.com/job/1", "jobstreet", "auto", "bans-automation"),
    ("https://www.linkedin.com/jobs/view/4455634411/", "linkedin", "auto", "bans-automation"),
    (
        "https://www.mycareersfuture.gov.sg/job/engineering/software-engineer-creative-labs-74c51e4e07647ca4c27451ce89742e14",
        "mycareersfuture",
        "manual",
        "bans-automation",
    ),
    ("https://www.indeed.com/viewjob?jk=abc123", "indeed", "manual", "bans-automation"),
    ("https://glints.com/id/opportunities/jobs/abc-123", "glints", "manual", "unknown"),
    ("https://www.hiredly.com/jobs/abc-123", "hiredly", "manual", "unknown"),
    (
        "https://acme.wd1.myworkdayjobs.com/en-US/External/job/Kuala-Lumpur/Engineer_R123",
        "workday",
        "manual",
        "unknown",
    ),
    ("person@example.com", "email", "fill", "none-found"),
    ("mailto:person@example.com", "email", "fill", "none-found"),
    ("mailto:person@example.com?subject=Application", "email", "fill", "none-found"),
    ("https://example.com/jobs/123", "unknown", "manual", "unknown"),
    ("", "unknown", "manual", "unknown"),
    ("not a url", "unknown", "manual", "unknown"),
    ("https://BOARDS.GREENHOUSE.IO/acme/jobs/123", "greenhouse", "auto", "none-found"),
]

FIXTURE_CASES = [
    (url, "jobstreet", "auto", "bans-automation")
    if "jobstreet.com" in url
    else (url, "linkedin", "auto", "bans-automation")
    if "linkedin.com" in url
    else (url, "mycareersfuture", "manual", "bans-automation")
    for url in recorded_posting_urls()
]


@pytest.mark.parametrize("target,platform,ceiling,terms", CASES + FIXTURE_CASES)
def test_detect_returns_the_platform_and_its_terms(target, platform, ceiling, terms):
    p = ap.detect(target)
    assert (p.name, p.ceiling, p.terms) == (platform, ceiling, terms)


@pytest.mark.parametrize("target,expected", [
    (
        "https://www.linkedin.com/jobs/view/1/",
        ["platform: linkedin", "ceiling: auto", "effective: manual", "terms: bans-automation",
         "login: account", "sheet: apply/linkedin.md"],
    ),
    (
        "https://my.jobstreet.com/job/1",
        ["platform: jobstreet", "ceiling: auto", "terms: bans-automation"],
    ),
    (
        "https://www.indeed.com/viewjob?jk=abc123",
        ["platform: indeed", "ceiling: manual", "terms: bans-automation"],
    ),
    (
        "https://www.mycareersfuture.gov.sg/job/engineering/software-engineer-74c51e4e07647ca4c27451ce89742e14",
        ["platform: mycareersfuture", "ceiling: manual", "terms: bans-automation"],
    ),
    (
        "https://example.com/jobs/1",
        ["platform: unknown", "ceiling: manual", "effective: manual", "terms: unknown",
         "login: none", "sheet: apply/unknown.md"],
    ),
    (
        "person@example.com",
        ["platform: email", "ceiling: fill", "effective: manual", "terms: none-found",
         "login: mailbox", "sheet: apply/email.md"],
    ),
])
def test_cli_prints_the_platform_row(target, expected):
    r = subprocess.run(
        [sys.executable, str(SCRIPTS / "apply_platforms.py"), target],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    for line in expected:
        assert line in lines


@pytest.mark.parametrize("platform", ap.PLATFORMS, ids=lambda p: p.name)
def test_every_row_starts_at_manual_until_verified(platform):
    assert platform.verified_on is None
    assert ap.effective_ceiling(platform) == "manual"
    assert ap.allowed_modes(platform) == ("manual",)

    verified = replace(platform, verified_on="2026-12-02")
    assert ap.effective_ceiling(verified) == verified.ceiling
    assert ap.allowed_modes(verified) == ap.MODES[: ap.MODES.index(verified.ceiling) + 1]