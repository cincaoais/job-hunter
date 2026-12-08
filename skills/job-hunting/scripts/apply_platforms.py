#!/usr/bin/env python3
from __future__ import annotations

import sys
from dataclasses import dataclass
from urllib.parse import urlsplit

MODES = ("manual", "fill", "auto")


@dataclass(frozen=True)
class Platform:
    name: str
    hosts: tuple[str, ...]
    url_marks: tuple[str, ...]
    login: str
    ceiling: str
    terms: str
    terms_date: str | None
    sheet: str
    verified_on: str | None = None


PLATFORMS = (
    Platform(
        name="greenhouse",
        hosts=("boards.greenhouse.io", "job-boards.greenhouse.io"),
        url_marks=("gh_jid=",),
        login="none",
        ceiling="auto",
        terms="none-found",
        terms_date="2026-12-02",
        sheet="apply/greenhouse.md",
    ),
    Platform(
        name="lever",
        hosts=("jobs.lever.co",),
        url_marks=(),
        login="none",
        ceiling="auto",
        terms="none-found",
        terms_date="2026-12-02",
        sheet="apply/lever.md",
    ),
    Platform(
        name="ashby",
        hosts=("jobs.ashbyhq.com",),
        url_marks=(),
        login="none",
        ceiling="auto",
        terms="none-found",
        terms_date="2026-12-02",
        sheet="apply/ashby.md",
    ),
    Platform(
        name="workable",
        hosts=("apply.workable.com",),
        url_marks=(),
        login="none",
        ceiling="auto",
        terms="none-found",
        terms_date="2026-12-02",
        sheet="apply/workable.md",
    ),
    Platform(
        name="smartrecruiters",
        hosts=("jobs.smartrecruiters.com",),
        url_marks=(),
        login="account",
        ceiling="fill",
        terms="none-found",
        terms_date="2026-12-02",
        sheet="apply/smartrecruiters.md",
    ),
    Platform(
        name="jobstreet",
        hosts=("my.jobstreet.com", "sg.jobstreet.com", "id.jobstreet.com"),
        url_marks=(),
        login="account",
        ceiling="auto",
        terms="bans-automation",
        terms_date="2026-12-02",
        sheet="apply/jobstreet.md",
    ),
    Platform(
        name="linkedin",
        hosts=("linkedin.com",),
        url_marks=(),
        login="account",
        ceiling="auto",
        terms="bans-automation",
        terms_date="2026-12-02",
        sheet="apply/linkedin.md",
    ),
    Platform(
        name="mycareersfuture",
        hosts=("mycareersfuture.gov.sg",),
        url_marks=(),
        login="singpass",
        ceiling="manual",
        terms="bans-automation",
        terms_date="2026-12-02",
        sheet="apply/mycareersfuture.md",
    ),
    Platform(
        name="indeed",
        hosts=("indeed.com",),
        url_marks=(),
        login="account",
        ceiling="manual",
        terms="bans-automation",
        terms_date="2026-12-02",
        sheet="apply/indeed.md",
    ),
    Platform(
        name="glints",
        hosts=("glints.com",),
        url_marks=(),
        login="account",
        ceiling="manual",
        terms="unknown",
        terms_date=None,
        sheet="apply/glints.md",
    ),
    Platform(
        name="hiredly",
        hosts=("hiredly.com",),
        url_marks=(),
        login="account",
        ceiling="manual",
        terms="unknown",
        terms_date=None,
        sheet="apply/hiredly.md",
    ),
    Platform(
        name="workday",
        hosts=(),
        url_marks=("myworkdayjobs.com", "myworkday.com"),
        login="account",
        ceiling="manual",
        terms="unknown",
        terms_date=None,
        sheet="apply/workday.md",
    ),
    Platform(
        name="email",
        hosts=(),
        url_marks=(),
        login="mailbox",
        ceiling="fill",
        terms="none-found",
        terms_date=None,
        sheet="apply/email.md",
    ),
    Platform(
        name="unknown",
        hosts=(),
        url_marks=(),
        login="none",
        ceiling="manual",
        terms="unknown",
        terms_date=None,
        sheet="apply/unknown.md",
    ),
)

EMAIL = next(p for p in PLATFORMS if p.name == "email")
UNKNOWN = next(p for p in PLATFORMS if p.name == "unknown")


def _is_email(target: str) -> bool:
    value = target.strip()
    if value.lower().startswith("mailto:"):
        value = value[7:].split("?", 1)[0]
    local, sep, domain = value.partition("@")
    if not sep or not local or not domain or " " in value or "/" in value:
        return False
    return "." in domain and not domain.startswith(".") and not domain.endswith(".")


def _host(target: str) -> str:
    value = target.strip()
    if "://" not in value:
        value = "//" + value.lstrip("/")
    try:
        host = urlsplit(value).hostname or ""
    except ValueError:
        return ""
    host = host.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def detect(target: str) -> Platform:
    if not target or not target.strip():
        return UNKNOWN
    if _is_email(target):
        return EMAIL
    host = _host(target)
    lowered = target.lower()
    for platform in (p for p in PLATFORMS if p is not EMAIL and p is not UNKNOWN):
        for listed in platform.hosts:
            listed = listed.lower()
            if listed.startswith("www."):
                listed = listed[4:]
            if host == listed or host.endswith("." + listed):
                return platform
        if any(mark.lower() in lowered for mark in platform.url_marks):
            return platform
    return UNKNOWN


def effective_ceiling(p: Platform) -> str:
    return "manual" if p.verified_on is None else p.ceiling


def allowed_modes(p: Platform) -> tuple[str, ...]:
    return MODES[: MODES.index(effective_ceiling(p)) + 1]


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: apply_platforms.py <url-or-email>", file=sys.stderr)
        return 2
    p = detect(args[0])
    print(f"platform: {p.name}")
    print(f"ceiling: {p.ceiling}")
    print(f"effective: {effective_ceiling(p)}")
    print(f"terms: {p.terms}")
    print(f"login: {p.login}")
    print(f"sheet: {p.sheet}")
    return 0


if __name__ == "__main__":
    sys.exit(main())