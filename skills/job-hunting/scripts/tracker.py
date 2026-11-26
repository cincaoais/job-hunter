#!/usr/bin/env python3
"""Pipeline and contacts CLI over the workspace markdown tables.

Reads and writes the first table in `pipeline.md` (one row per company+role)
and the table in `contacts.md` (the networking CRM), and turns them into the
daily view, the weekly funnel and the weekly review file.

  python3 tracker.py add --company "Apex Digital" --role "Backend Engineer" \
      --source JobStreet --channel cold --stage applied
  python3 tracker.py set --company "Apex Digital" --stage screen --next "Prep the screen" --due 2026-09-23
  python3 tracker.py today [--today 2026-09-16] [--json]
  python3 tracker.py funnel [--json]
  python3 tracker.py digest          # reviews/<today>.md + the last-review line
  python3 tracker.py contacts        # contacts whose Next touch is due
  python3 tracker.py contact --name "Aisyah Rahman" --company Nimbus --next-touch 2026-09-22

Every write sets `Last touch` to today unless `--last-touch` is given, and
`--today YYYY-MM-DD` overrides the clock for every command. Exit codes: 0 on
success — read commands also exit 0 when no workspace is found, because the
today/review skills run them inline and a non-zero exit would abort them — 2 for
bad input, and 2 for a write command that found no workspace.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (  # noqa: E402
    interview_slug, loads_or_empty, read_table, today as today_iso, use_utf8_output, workspace_dir,
    write_table, write_text_atomic)

SCRIPT_DIR = Path(__file__).resolve().parent
# Files of the plugin, not of the workspace: a line that points at one prints its real path.
MARKET_PULSE_GUIDE = SCRIPT_DIR.parent / "references" / "market-pulse.md"
PROFILE_TEMPLATE = SCRIPT_DIR.parent / "assets" / "profile-template.md"

# --- vocabulary --------------------------------------------------------------

STAGES = ("saved", "applied", "screen", "interview", "final", "offer",
          "accepted", "rejected", "withdrawn", "cold")
TERMINAL_STAGES = frozenset({"accepted", "rejected", "withdrawn", "cold"})
# Stages a row can go stale in: sent, not yet closed.
OPEN_STAGES = frozenset({"applied", "screen", "interview", "final"})
INTERVIEW_DUE_STAGES = frozenset({"screen", "interview", "final"})
DEBRIEF_WINDOW_DAYS = 7  # an interview this recent with no debrief file is 'debrief due'
# Funnel buckets. "Sent" is every stage but `saved`; a stage counts for every
# bucket it has already passed through, judged by the row's current stage.
RESPONSE_STAGES = frozenset({"screen", "interview", "final", "offer", "accepted"})
INTERVIEWED_STAGES = frozenset({"interview", "final", "offer", "accepted"})
OFFER_STAGES = frozenset({"offer", "accepted"})
# Stages that mean the application went out and has not been closed — the
# only ones that back-fill an empty `Applied` cell.
SENT_OPEN_STAGES = frozenset({"applied", "screen", "interview", "final", "offer"})
# A `rejected` row only counts as a response when its Notes say a human
# actually answered (see the funnel --help). The lookbehinds keep "no reply",
# "never replied" and "without response" out of the response count.
REPLY_NOTE_RE = re.compile(r"(?<!no )(?<!never )(?<!without )(reply|replied|response|rejected by)",
                           re.I)
# A closed row remembers how far it got in a `reached: <stage>` Notes marker,
# written by `set --stage rejected` (see _reached and the funnel --help).
REACHED_RE = re.compile(r"\breached:?\s*(screen|interview|final|offer)\b", re.I)

PIPELINE_COLUMNS = ["Company", "Role", "Source", "Channel", "Applied", "Stage",
                    "Next action", "Due", "Last touch", "Resume", "Notes"]
CONTACT_COLUMNS = ["Name", "Company", "Role", "Relationship", "Target role",
                   "Last touch", "Next touch", "Status", "Notes"]

STALE_DAYS = 7
AUTO_COLD_DAYS = 21
INTERVIEW_WINDOW_DAYS = 7
GROWTH_WINDOW_DAYS = 7
GROWTH_OPEN_STATUSES = frozenset({"planned", "active"})
MARKET_STALE_DAYS = 30
REVIEW_STALE_DAYS = 7
IDLE_DAYS = 14

BENCHMARKS = ("cold ~3% interview, referral ~40%, recruiter-inbound ~25% "
              "(Ashby, as of 2025/26; the market file, `market.md` §3, may hold a newer figure that wins)")
# The profile's `Status` on a contact is the last touch sent; contacts.md defines the letters.
TOUCH_CODES = {"c": "comment", "k": "connect", "m": "message", "f": "follow-up"}
FRESH_LINE = "run search_jobs.py --days 2 for postings under 48 hours old."
NOTHING_DUE = "Nothing due — run search_jobs.py --days 2 for fresh postings."

FIX_TARGETING = ("Tighten targeting: re-run the knockout pre-check on the last 10 applications "
                 "and move to referral-first outreach (networking.md)")
FIX_SCREEN = ("Screens aren't converting: run a mock recruiter screen (interview-coach.md) "
              "and rework the six prepared answers")
FIX_CLOSE = ("Onsites aren't closing: debrief each final round, run the offer-stage questions, "
             "and rehearse negotiation (offer-coach.md)")
FIX_TOO_SMALL = "Pipeline too small to diagnose (n<10) — keep logging"
FIX_HEALTHY = ("No clear leak — hold the cadence: stay within the `Weekly application cap` on your "
               "profile (it comes from your weekly hours) and keep the 60/40 outreach-to-applications split")

FUNNEL_RULES = """\
counting rules:
  Sent        every row whose Stage is not `saved`
  Responses   Stage in screen/interview/final/offer/accepted, plus `rejected`
              rows whose Notes contain "reply", "replied", "response" or
              "rejected by" (case-insensitive) — a rejection letter is still a
              response, while "no reply" / "never replied" / "without
              response" are not
  Interviews  Stage in interview/final/offer/accepted
  Offers      Stage in offer/accepted
  Closed rows (rejected/withdrawn/cold) count for the stages named by a
              "reached: <stage>" note, which `set --stage rejected` adds
              automatically when the row was at screen/interview/final/offer
Leak diagnosis: fewer than 10 sent -> too small to diagnose; otherwise the
first failing stage — response % < 10 -> targeting; responses >= 3 and
interviews == 0 -> screen performance; interviews >= 3 and offers == 0 ->
close; nothing failing -> healthy, hold the cadence.
"""

TODAY_RULES = """\
when the signal lines print (a new workspace stays quiet), in the order to act on them:
  Profile upgrade  profile.md has the old `Soft skills development` table or no Growth plan table
  Applications     the profile has search criteria (§2 desired role or search keywords), and
                   nothing was logged for 14 days: counted from the newest Applied or Last
                   touch, or when no row exists from the first search (earliest date in
                   seen-jobs.json), else the profile's Market position date, else the
                   earliest reviews/ file name date, else its Last updated date; nothing
                   when there is none of these
  Weekly review    the pipeline has rows, and the last review is over 7 days old, or none
                   exists and the first logged row is over 7 days old
  Market pulse     the profile has search criteria, and market.md is missing, never
                   refreshed, or refreshed over 30 days ago
Rows to fix lists an open row whose stage is not in the list, whose date is not YYYY-MM-DD,
or that has neither Last touch nor Applied; Last touch falls back to Applied for Stale and
Auto-cold.
"""

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REVIEW_LINE_RE = re.compile(r"^_Last weekly review:.*_[ \t]*$", re.M)
_REVIEW_DATE_RE = re.compile(r"^_Last weekly review:\s*(.*?)_[ \t]*$", re.M)
_MARKET_DATE_RE = re.compile(r"^_Last refreshed:\s*(.*?)_[ \t]*$", re.M)
_GROWTH_HEADING_RE = re.compile(r"^#{2,4}\s*growth plan\b", re.I)
_SOFT_HEADING_RE = re.compile(r"^#{2,4}\s*soft skills development\b", re.I)
_UPDATED_RE = re.compile(r"^_Last updated:\s*(\d{4}-\d{2}-\d{2})\s*_[ \t]*$", re.M)
_ANY_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_FIELD_RE = re.compile(r"^\s*[-*]\s*\*\*(?P<label>[^*]+?)\*\*\s*:?\s*(?P<value>.*)$")
CRITERIA_LABELS = ("desired role(s)", "search keywords / title variants")


# --- small helpers -----------------------------------------------------------

def _cell(row: dict, key: str) -> str:
    return (row.get(key) or "").strip()


def _stage(row: dict) -> str:
    """The row's stage, lowercased; a blank stage reads as `saved`."""
    return _cell(row, "Stage").lower() or "saved"


def _reached(row: dict) -> str:
    """The furthest stage the row got to, even after it was closed."""
    stage = _stage(row)
    if stage in RESPONSE_STAGES or stage in ("applied", "saved"):
        return stage
    matches = REACHED_RE.findall(_cell(row, "Notes"))
    return matches[-1].lower() if matches else stage


def parse_date(value: str | None) -> datetime.date | None:
    """`YYYY-MM-DD` -> date; None for blank or unparseable cells."""
    value = (value or "").strip()
    if not _DATE_RE.match(value):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def _as_date(value) -> datetime.date:
    """Accept a date or an ISO string (so the pure functions take either)."""
    if isinstance(value, datetime.date):
        return value
    parsed = parse_date(str(value))
    if parsed is None:
        raise ValueError(f"bad date: {value!r}")
    return parsed


def _age(row: dict, key: str, date: datetime.date) -> int | None:
    d = parse_date(row.get(key))
    return None if d is None else (date - d).days


def _days(n: int) -> str:
    return "1 day" if abs(n) == 1 else f"{n} days"


def _append_note(existing: str, note: str) -> str:
    existing = existing.strip()
    note = note.strip()
    if not note:
        return existing
    return f"{existing}; {note}" if existing else note


def _pct(part: int, whole: int) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


# --- file I/O ----------------------------------------------------------------

def _read(path: Path, columns: list[str]) -> tuple[list[str], list[dict]]:
    if not path.exists():
        return list(columns), []
    cols, rows = read_table(path.read_text(encoding="utf-8"))
    return (cols or list(columns)), rows


def _write(path: Path, columns: list[str], rows: list[dict]) -> None:
    md = path.read_text(encoding="utf-8") if path.exists() else ""
    out = write_table(md, columns, rows)
    write_text_atomic(path, out)


def pipeline_path(ws: Path) -> Path:
    return ws / "pipeline.md"


def contacts_path(ws: Path) -> Path:
    return ws / "contacts.md"


def load(ws: Path) -> tuple[list[str], list[dict]]:
    """The pipeline table of `ws/pipeline.md` as (columns, rows)."""
    return _read(pipeline_path(ws), PIPELINE_COLUMNS)


def save(ws: Path, columns: list[str], rows: list[dict]) -> None:
    """Write `rows` back into the pipeline table of `ws/pipeline.md`."""
    _write(pipeline_path(ws), columns, rows)


def get_contacts(ws: Path) -> tuple[list[str], list[dict]]:
    return _read(contacts_path(ws), CONTACT_COLUMNS)


def save_contacts(ws: Path, columns: list[str], rows: list[dict]) -> None:
    _write(contacts_path(ws), columns, rows)


def set_review_line(ws: Path, iso: str) -> None:
    """Point the `_Last weekly review: …_` line at `iso` (appending it if absent)."""
    path = pipeline_path(ws)
    md = path.read_text(encoding="utf-8") if path.exists() else ""
    line = f"_Last weekly review: {iso}_"
    out, n = _REVIEW_LINE_RE.subn(line, md, count=1)
    if not n:
        out = (md.rstrip("\n") + "\n\n" + line + "\n") if md.strip() else line + "\n"
    if not out.endswith("\n"):
        out += "\n"
    write_text_atomic(path, out)


def _growth_table(profile_md: str) -> tuple[list[str], list[dict]]:
    """The profile's Growth plan table; empty when it is missing or has no `Due` column."""
    heading = next((ln.strip() for ln in profile_md.splitlines()
                    if _GROWTH_HEADING_RE.match(ln.strip())), None)
    columns, rows = read_table(profile_md, heading) if heading else ([], [])
    return (columns, rows) if "Due" in columns else ([], [])


def profile_upgrade_line(profile_md: str | None) -> str | None:
    """What a profile made by an older version lacks, in one line; None for a current profile."""
    if profile_md is None:
        return None
    has_table = bool(_growth_table(profile_md)[0])
    has_old = any(_SOFT_HEADING_RE.match(ln.strip()) for ln in profile_md.splitlines())
    if has_table and not has_old:
        return None
    what = ("the old `Soft skills development` table beside the Growth plan" if has_table
            else "the old `Soft skills development` table and no `Growth plan` table" if has_old
            else "no `Growth plan` table")
    steps = ([] if has_table else [f"add the Growth plan table from `{PROFILE_TEMPLATE}` §9"]
             + (["move the old rows into it (Kind `soft`) and delete the old table"] if has_old else []))
    return f"profile.md has {what} — " + ", then ".join(steps)


def has_search_criteria(profile_md: str) -> bool:
    """True when the profile names a desired role or search keywords (a template hint or TBD does not count)."""
    for line in profile_md.splitlines():
        m = _FIELD_RE.match(line)
        if not m or m.group("label").strip().rstrip(":").strip().lower() not in CRITERIA_LABELS:
            continue
        value = m.group("value").strip()
        if value and not (value.startswith("(") and value.endswith(")")) \
                and value.lower() not in {"tbd", "n/a", "none", "-", "—"}:
            return True
    return False


def growth_plan(profile_md: str, date) -> tuple[list[dict], list[dict]]:
    """(due, undated): open Growth plan rows due within a week or late, and open rows with no valid Due.

    A profile with the old `Soft skills development` table, no table, or no `Due`
    column yields nothing.
    """
    date = _as_date(date)
    columns, rows = _growth_table(profile_md)
    if not columns:
        return [], []
    horizon = date + datetime.timedelta(days=GROWTH_WINDOW_DAYS)
    due_rows, undated = [], []
    for row in rows:
        if not _cell(row, "Skill") or _cell(row, "Status").lower() not in GROWTH_OPEN_STATUSES:
            continue
        due = parse_date(row.get("Due"))
        if due is None:
            undated.append(row)
        elif due <= horizon:
            due_rows.append(row)
    return sorted(due_rows, key=lambda r: (r["Due"], _cell(r, "Skill"))), undated


def market_pulse_line(market_md: str | None, date) -> str | None:
    """Why `market.md` needs a refresh, or None when it was refreshed within 30 days."""
    if market_md is None:
        return (f"market.md is missing — run `sh {SCRIPT_DIR / 'jh'} workspace.py init` to create it, "
                f"then refresh it (follow `{MARKET_PULSE_GUIDE}`)")
    found = _MARKET_DATE_RE.search(market_md)
    stamp = found.group(1).strip() if found else ""
    if stamp in ("", "—"):
        return f"market.md has never been refreshed — refresh it (follow `{MARKET_PULSE_GUIDE}`)"
    refreshed = parse_date(stamp)
    if refreshed is None:
        return f"market.md `_Last refreshed:_` line is not YYYY-MM-DD ({stamp!r}) — fix it, then refresh"
    age = (_as_date(date) - refreshed).days
    if age <= MARKET_STALE_DAYS:
        return None
    return (f"market.md was last refreshed {refreshed.isoformat()} ({_days(age)} ago) "
            f"— refresh it (follow `{MARKET_PULSE_GUIDE}`)")


def _logged_dates(rows: list[dict]) -> list[datetime.date]:
    """Every valid Applied and Last touch date in the pipeline."""
    return [d for r in rows for k in ("Last touch", "Applied") if (d := parse_date(r.get(k)))]


def weekly_review_line(pipeline_md: str, rows: list[dict], date) -> str | None:
    """Why the weekly review is due, or None.

    Never with an empty pipeline. With no review on record it waits until the
    first logged row is over 7 days old; after that, until the last review is.
    """
    found = _REVIEW_DATE_RE.search(pipeline_md)
    stamp = found.group(1).strip() if found else ""
    if stamp in ("", "—"):
        if not rows:
            return None
        logged = _logged_dates(rows)
        if logged and (_as_date(date) - min(logged)).days <= REVIEW_STALE_DAYS:
            return None
        return "no weekly review yet — run `/job-hunter:today week`"
    last = parse_date(stamp)
    if last is None:
        return f"`_Last weekly review:_` line is not YYYY-MM-DD ({stamp!r}) — run `/job-hunter:today week`"
    age = (_as_date(date) - last).days
    if age <= REVIEW_STALE_DAYS:
        return None
    return f"last weekly review {last.isoformat()} ({_days(age)} ago) — run `/job-hunter:today week`"


def applications_line(rows: list[dict], date, first_search: datetime.date | None = None,
                      source: str = "the first search") -> str | None:
    """Why the pipeline looks idle, or None when something was logged in the last 14 days.

    With nothing logged the 14 days count from `first_search` (the first search, or
    the earliest other sign of use, named by `source`); with none there is nothing to say.
    """
    logged = _logged_dates(rows)
    if rows and not logged:
        return None
    since = max(logged) if logged else first_search
    if since is None:
        return None
    age = (_as_date(date) - since).days
    if age < IDLE_DAYS:
        return None
    if not rows:
        return f"nothing is logged yet, {_days(age)} after {source} ({since.isoformat()}); what blocks the first application?"
    return f"nothing has been logged in {_days(age)} (last activity {since.isoformat()}); what is blocking the next application?"


def _read_optional(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.exists() else None


def first_search(ws: Path) -> datetime.date | None:
    """The day of the first search: the earliest date in seen-jobs.json (id -> first-seen date)."""
    seen = loads_or_empty(_read_optional(ws / "seen-jobs.json") or "")
    dates = [d for v in seen.values() if isinstance(v, str) and (d := parse_date(v))] if isinstance(seen, dict) else []
    return min(dates, default=None)


def idle_start(ws: Path, profile_md: str) -> tuple[datetime.date | None, str]:
    """(date, what it dates): the first search, else the earliest sign the workspace is in use.

    Those are the profile's Market position date, the earliest date in a reviews/
    file name, then the profile's Last updated date.
    """
    searched = first_search(ws)
    if searched:
        return searched, "the first search"
    for line in profile_md.splitlines():
        m = _FIELD_RE.match(line)
        if m and m.group("label").strip().rstrip(":").strip().lower() == "market position":
            if found := parse_date(m.group("value").strip()[:10]):
                return found, "the market position review"
    names = [d for p in (ws / "reviews").glob("*") if (m := _ANY_DATE_RE.search(p.name)) and (d := parse_date(m.group()))]
    if names:
        return min(names), "the first review"
    m = _UPDATED_RE.search(profile_md)
    return (parse_date(m.group(1)) if m else None), "the profile was last updated"


def workspace_signals(ws: Path, rows: list[dict], date) -> dict:
    """The today-view keys that come from profile.md, market.md, pipeline.md and seen-jobs.json.

    A new workspace stays quiet. `Applications` and `Market pulse` need search
    criteria on the profile (the scan has no role without them); `Applications`
    also waits 14 days from the last logged activity or, with none, the first search
    or other dated sign of use;
    `Weekly review` needs rows, and a week since the first one.
    """
    profile = _read_optional(ws / "profile.md")
    growth_due, growth_undated = growth_plan(profile or "", date)
    ready = profile is not None and has_search_criteria(profile)
    start, source = idle_start(ws, profile or "") if ready else (None, "")
    return {
        "profile_upgrade": profile_upgrade_line(profile),
        "applications": applications_line(rows, date, start, source) if ready else None,
        "growth_due": growth_due,
        "growth_bad_due": growth_undated,
        "market_pulse": market_pulse_line(_read_optional(ws / "market.md"), date) if ready else None,
        "weekly_review": weekly_review_line(_read_optional(pipeline_path(ws)) or "", rows, date),
    }


# --- today view (pure) -------------------------------------------------------

def _last_activity(row: dict) -> tuple[str, datetime.date] | None:
    """The row's newest sign of life: its Last touch, else its Applied date."""
    for label, key in (("last touch", "Last touch"), ("applied", "Applied")):
        if (d := parse_date(row.get(key))) is not None:
            return label, d
    return None


def _row_problems(row: dict) -> list[dict]:
    """What keeps an open row out of the sections above: a stage outside the list, a bad date, no date."""
    stage = _stage(row)
    if stage in TERMINAL_STAGES:
        return []
    found = [("Stage", _cell(row, "Stage"))] if stage not in STAGES else []
    found += [(key, _cell(row, key)) for key in ("Due", "Last touch", "Applied")
              if _cell(row, key) and parse_date(row.get(key)) is None]
    if stage in OPEN_STAGES and not _cell(row, "Last touch") and not _cell(row, "Applied"):
        found.append(("Last touch", ""))
    return [{"who": _who(row), "field": field, "value": value} for field, value in found]


def _fix_line(problem: dict) -> str:
    field, value = problem["field"], problem["value"]
    if field == "Stage":
        return f"- {problem['who']} · Stage {value!r} → use one of: {', '.join(STAGES)}"
    if not value and field == "Last touch":
        return f"- {problem['who']} · no Last touch or Applied date → set Last touch"
    return f"- {problem['who']} · {field} {value!r}"


def today_data(rows: list[dict], contacts_rows: list[dict], date,
               debriefs: dict[str, str] | None = None,
               signals: dict | None = None) -> dict:
    """The today view as structured data — no I/O, no clock.

    `debriefs` maps a row slug (`interview_slug(company, role)`) to its newest
    debrief date (ISO); a recent interview row without one is "debrief due".
    `signals` is the output of `workspace_signals` (profile upgrade, growth plan,
    applications, weekly review, market pulse); without it those keys are empty.
    """
    date = _as_date(date)
    horizon = date + datetime.timedelta(days=INTERVIEW_WINDOW_DAYS)
    debriefs = debriefs or {}
    overdue, debriefs_due, due_today, interviews, stale, auto_cold = [], [], [], [], [], []

    for row in rows:
        stage, due = _stage(row), parse_date(row.get("Due"))
        open_row = stage not in TERMINAL_STAGES
        if due and open_row:
            if due < date:
                slug = interview_slug(_cell(row, "Company"), _cell(row, "Role"))
                if (stage in INTERVIEW_DUE_STAGES
                        and (date - due).days <= DEBRIEF_WINDOW_DAYS
                        and debriefs.get(slug, "") < due.isoformat()):
                    debriefs_due.append(row)
                else:
                    overdue.append(row)
            elif due == date:
                due_today.append(row)
            elif due <= horizon and stage in INTERVIEW_DUE_STAGES:
                interviews.append(row)
        touch = _last_activity(row)
        if touch is None:
            continue
        touch_age = (date - touch[1]).days
        if stage == "applied" and touch_age >= AUTO_COLD_DAYS:
            auto_cold.append(row)
        elif stage in OPEN_STAGES and touch_age > STALE_DAYS:
            stale.append(row)

    def by_due(row):
        return (row.get("Due") or "", _cell(row, "Company"))

    def by_touch(row):
        return (_last_activity(row)[1].isoformat(), _cell(row, "Company"))

    to_fix = [problem for r in rows for problem in _row_problems(r)]
    to_fix += [{"who": _cell(c, "Name"), "field": "Next touch", "value": _cell(c, "Next touch")}
               for c in contacts_rows
               if _cell(c, "Next touch") and parse_date(c.get("Next touch")) is None]

    contacts_due = [c for c in contacts_rows
                    if (d := parse_date(c.get("Next touch"))) is not None and d <= date]
    return {
        "date": date.isoformat(),
        "overdue": sorted(overdue, key=by_due),
        "debriefs_due": sorted(debriefs_due, key=by_due),
        "due_today": sorted(due_today, key=by_due),
        "interviews": sorted(interviews, key=by_due),
        "stale": sorted(stale, key=by_touch),
        "auto_cold": sorted(auto_cold, key=by_touch),
        "contacts_due": sorted(contacts_due, key=lambda c: (c.get("Next touch") or "",
                                                            _cell(c, "Name"))),
        "rows_to_fix": to_fix,
        "profile_upgrade": None, "growth_due": [], "growth_bad_due": [],
        "applications": None, "weekly_review": None, "market_pulse": None,
        **(signals or {}),
    }


def _who(row: dict) -> str:
    company, role = _cell(row, "Company") or "(no company)", _cell(row, "Role")
    return f"{company} — {role}" if role else company


def _status_text(contact: dict) -> str:
    """A contact's Status, labelled; the single-letter touch codes are spelled out."""
    status = _cell(contact, "Status")
    code = TOUCH_CODES.get(status.lower())
    return f"last sent: {code}" if code else f"status: {status}"


def _touch_text(row: dict, day: datetime.date) -> str:
    label, d = _last_activity(row)
    return f"{label} {d.isoformat()} ({_days((day - d).days)} ago)"


def _next_action(row: dict) -> str:
    return _cell(row, "Next action") or "(no next action set)"


def _cold_command(row: dict) -> str:
    return (f'tracker.py set --company "{_cell(row, "Company")}" '
            f'--role "{_cell(row, "Role")}" --stage cold')


def _growth_when(due_iso: str, day: datetime.date) -> str:
    late = (day - _as_date(due_iso)).days
    if late == 0:
        return "today"
    return f"{_days(late)} late" if late > 0 else f"in {_days(-late)}"


def _section(title: str, items: list[str], note: str = "") -> list[str]:
    if not items:
        return []
    head = f"**{title} ({len(items)})**" + (f" — {note}" if note else "")
    return [head, *items, ""]


def today_report(rows: list[dict], contacts_rows: list[dict], date,
                 debriefs: dict[str, str] | None = None,
                 signals: dict | None = None) -> str:
    """The today view as markdown — sections omitted when empty."""
    data = today_data(rows, contacts_rows, date, debriefs, signals)
    day = _as_date(date)
    out = [f"## Today — {data['date']}", ""]

    def line(row, tail):
        return f"- {_who(row)} · {_stage(row)} · {tail}"

    out += _section("Overdue", [
        line(r, f"due {_cell(r, 'Due')} ({_days(_age(r, 'Due', day))} late) · {_next_action(r)}")
        for r in data["overdue"]])
    # The Due on an interview-stage row is usually the interview date, but it
    # may be any next action — so show that action instead of assuming.
    out += _section("Debriefs due", [
        line(r, f"due {_cell(r, 'Due')} ({_days(_age(r, 'Due', day))} ago) · {_next_action(r)} "
                f"· no debrief yet → if this was the interview, run `/job-hunter:interview debrief`")
        for r in data["debriefs_due"]], note="past due on an interview-stage row with no debrief file")
    out += _section("Due today", [line(r, _next_action(r)) for r in data["due_today"]])
    out += _section("Interviews within 7 days", [
        line(r, f"{_cell(r, 'Due')} (in {_days(-_age(r, 'Due', day))}) · {_next_action(r)}")
        for r in data["interviews"]], note=f"due in the next {INTERVIEW_WINDOW_DAYS} days")
    out += _section("Stale", [
        line(r, f"{_touch_text(r, day)} · {_next_action(r)}") for r in data["stale"]],
        note=f"no touch in over {STALE_DAYS} days")
    out += _section("Auto-cold candidates", [
        line(r, f"{_touch_text(r, day)} → `{_cold_command(r)}`") for r in data["auto_cold"]],
        note=f"applied and silent for {AUTO_COLD_DAYS}+ days")
    out += _section("Contacts due", [
        f"- {_cell(c, 'Name')} — {_cell(c, 'Company') or '(no company)'} · "
        f"{_cell(c, 'Relationship') or 'contact'} · next touch {_cell(c, 'Next touch')}"
        f"{' · ' + _status_text(c) if _cell(c, 'Status') else ''}"
        for c in data["contacts_due"]])
    out += _section("Rows to fix", [_fix_line(d) for d in data["rows_to_fix"]],
                    note="a stage outside the list, or a date that is missing or not YYYY-MM-DD; "
                         "the row can be left out of the sections above")
    if data["profile_upgrade"]:
        out += [f"**Profile upgrade** — {data['profile_upgrade']}", ""]
    out += _section("Growth due", [
        f"- {_cell(r, 'Skill')} · {_cell(r, 'Proof artifact') or '(no proof artifact set)'} "
        f"· due {r['Due']} ({_growth_when(r['Due'], day)})"
        for r in data["growth_due"]], note=f"planned or active, due within {GROWTH_WINDOW_DAYS} days")
    out += _section("Growth plan rows with no valid Due", [
        f"- {_cell(r, 'Skill')} · {'Due ' + repr(_cell(r, 'Due')) if _cell(r, 'Due') else 'no Due'} "
        f"→ set YYYY-MM-DD in profile.md §9" for r in data["growth_bad_due"]],
        note="never listed under Growth due until the date is fixed")
    # The order to act in: the quick question, the review, then the long market refresh.
    for title, key in (("Applications", "applications"), ("Weekly review", "weekly_review"),
                       ("Market pulse", "market_pulse")):
        if data[key]:
            out += [f"**{title}** — {data[key]}", ""]

    if len(out) == 2:  # nothing but the header
        return "\n".join(out + [NOTHING_DUE, ""])
    return "\n".join(out + [f"**Fresh postings** — {FRESH_LINE}", ""])


# --- funnel (pure) -----------------------------------------------------------

def _is_response(row: dict) -> bool:
    stage = _stage(row)
    if _reached(row) in RESPONSE_STAGES:
        return True
    return stage == "rejected" and bool(REPLY_NOTE_RE.search(_cell(row, "Notes")))


def _bucket(key: str, rows: list[dict]) -> dict:
    sent = [r for r in rows if _stage(r) != "saved"]
    responses = [r for r in sent if _is_response(r)]
    interviews = [r for r in sent if _reached(r) in INTERVIEWED_STAGES]
    offers = [r for r in sent if _reached(r) in OFFER_STAGES]
    return {
        "key": key, "rows": len(rows), "sent": len(sent), "responses": len(responses),
        "interviews": len(interviews), "offers": len(offers),
        "response_pct": _pct(len(responses), len(sent)),
        "interview_pct": _pct(len(interviews), len(sent)),
    }


def _group(rows: list[dict], column: str) -> list[dict]:
    groups: dict[str, tuple[str, list[dict]]] = {}
    for row in rows:
        if not _cell(row, column) and _stage(row) == "saved":
            continue  # never sent: an "(unset)" bucket of zeros says nothing
        label = _cell(row, column) or "(unset)"
        _, members = groups.setdefault(label.lower(), (label, []))
        members.append(row)
    buckets = [_bucket(label, members) for label, members in groups.values()]
    return sorted(buckets, key=lambda b: (-b["sent"], b["key"].lower()))


def funnel(rows: list[dict]) -> dict:
    """Sent -> response -> interview -> offer counts by channel and by source."""
    return {
        "channels": _group(rows, "Channel"),
        "sources": _group(rows, "Source"),
        "total": _bucket("All", rows),
    }


def diagnose(f: dict) -> tuple[str, str]:
    """(leak stage, the one recommended change) — takes a funnel or a totals dict."""
    c = f.get("total", f)
    sent, responses = int(c.get("sent", 0)), int(c.get("responses", 0))
    interviews, offers = int(c.get("interviews", 0)), int(c.get("offers", 0))
    response_pct = c.get("response_pct", _pct(responses, sent))
    if sent < 10:
        return "too small", FIX_TOO_SMALL
    if response_pct < 10:
        return "targeting", FIX_TARGETING
    if responses >= 3 and interviews == 0:
        return "screen performance", FIX_SCREEN
    if interviews >= 3 and offers == 0:
        return "close", FIX_CLOSE
    return "healthy", FIX_HEALTHY


def _funnel_table(label: str, buckets: list[dict], total: dict) -> str:
    columns = [label, "Sent", "Responses", "Interviews", "Offers", "Response %", "Interview %"]

    def row(b, key):
        return {label: key, "Sent": b["sent"], "Responses": b["responses"],
                "Interviews": b["interviews"], "Offers": b["offers"],
                "Response %": f"{b['response_pct']:.0f}%",
                "Interview %": f"{b['interview_pct']:.0f}%"}

    rows = [row(b, b["key"]) for b in buckets] + [row(total, "**All**")]
    return write_table("", columns, rows).rstrip("\n")


def funnel_report(rows: list[dict], date) -> str:
    """The funnel as markdown: two tables, the benchmarks line, the leak diagnosis."""
    f = funnel(rows)
    leak, fix = diagnose(f)
    return "\n".join([
        f"## Funnel — {_as_date(date).isoformat()}",
        "",
        _funnel_table("Channel", f["channels"], f["total"]),
        "",
        _funnel_table("Source", f["sources"], f["total"]),
        "",
        f"Benchmarks: {BENCHMARKS}",
        f"Leak: {leak} — {fix}",
        "",
    ])


def contacts_report(contacts_rows: list[dict], date) -> str:
    """Contacts whose Next touch is due, oldest first."""
    due = today_data([], contacts_rows, date)["contacts_due"]
    day = _as_date(date).isoformat()
    if not due:
        return f"## Contacts due — {day}\n\nNothing due — pick two targets and set a next touch.\n"
    lines = [f"## Contacts due — {day}", ""]
    for c in due:
        target = _cell(c, "Target role")
        lines.append(
            f"- {_cell(c, 'Name')} — {_cell(c, 'Company') or '(no company)'} · "
            f"{_cell(c, 'Relationship') or 'contact'} · next touch {_cell(c, 'Next touch')}"
            f"{' · for ' + target if target else ''}"
            f"{' · ' + _cell(c, 'Notes') if _cell(c, 'Notes') else ''}")
    return "\n".join(lines + [""])


# --- commands ----------------------------------------------------------------

def _has_workspace(ws: Path) -> bool:
    return pipeline_path(ws).exists()


def _bad_stage(stage: str) -> str | None:
    if stage is None or stage.lower() in STAGES:
        return None
    return f"Unknown stage {stage!r} — use one of: {', '.join(STAGES)}"


def _bad_dates(args) -> str | None:
    for flag in ("due", "applied", "last_touch", "next_touch", "today_"):
        value = getattr(args, flag, None)
        if value and parse_date(value) is None:
            return f"Bad date {value!r} for --{flag.rstrip('_').replace('_', '-')} — use YYYY-MM-DD"
    return None


def _is_same(a: str, b: str) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


def _matches(rows: list[dict], field: str, value: str) -> list[dict]:
    """Exact case-insensitive matches, falling back to substring matches."""
    needle = (value or "").strip().lower()
    exact = [r for r in rows if _is_same(r.get(field), needle)]
    if exact:
        return exact
    return [r for r in rows if needle and needle in _cell(r, field).lower()]


def _apply_fields(row: dict, args, touch: str, *, creating: bool) -> None:
    """Copy the given flags onto `row`; Last touch always becomes `touch`."""
    for flag, column in (("source", "Source"), ("channel", "Channel"),
                         ("next_", "Next action"), ("due", "Due"), ("resume", "Resume"),
                         ("applied", "Applied")):
        value = getattr(args, flag, None)
        if value is not None:
            row[column] = value
    stage = getattr(args, "stage", None)
    previous = _stage(row)
    if stage:
        row["Stage"] = stage.lower()
        if (previous in ("screen", "interview", "final", "offer")
                and _stage(row) in ("rejected", "withdrawn", "cold")):
            row["Notes"] = _append_note(_cell(row, "Notes"), f"reached: {previous}")
    notes = getattr(args, "notes", None)
    if notes is not None:
        row["Notes"] = notes if creating else _append_note(_cell(row, "Notes"), notes)
    for extra in (getattr(args, "note", None), getattr(args, "url", None)):
        if extra:
            row["Notes"] = _append_note(_cell(row, "Notes"), extra)
    # An open sent row carries the date it went out; a row closed straight
    # from `saved` (cold, withdrawn) never had one.
    if not _cell(row, "Applied") and _stage(row) in SENT_OPEN_STAGES:
        row["Applied"] = touch
    row["Last touch"] = touch


def cmd_add(ws: Path, args, touch: str) -> int:
    columns, rows = load(ws)
    existing = [r for r in rows
                if _is_same(r.get("Company"), args.company) and _is_same(r.get("Role"), args.role)]
    if existing:
        row, created = existing[0], False
    else:
        row = dict.fromkeys(columns, "")
        row["Company"], row["Role"], row["Stage"] = args.company, args.role, "saved"
        rows.append(row)
        created = True
    _apply_fields(row, args, touch, creating=created)
    save(ws, columns, rows)
    verb = "added" if created else "updated existing row"
    print(f"{verb}: {_who(row)} · {_stage(row)} · last touch {row['Last touch']}")
    return 0


SET_FLAGS = ("stage", "next_", "due", "note", "resume", "applied", "source", "channel", "url")


def cmd_set(ws: Path, args, touch: str) -> int:
    if not any(getattr(args, flag, None) for flag in SET_FLAGS) and not args.last_touch:
        print("nothing to set — pass at least one of "
              "--stage/--next/--due/--note/--resume/--applied/--source/--channel/--last-touch")
        return 2
    columns, rows = load(ws)
    found = _matches(rows, "Company", args.company)
    if args.role:
        found = _matches(found, "Role", args.role)
    if not found:
        role = f" and role {args.role!r}" if args.role else ""
        print(f"No pipeline row for company {args.company!r}{role} — run `tracker.py add` first.")
        return 2
    if len(found) > 1:
        print(f"{len(found)} rows match company {args.company!r} — add --role to pick one:")
        for row in found:
            print(f"  - {_who(row)} · {_stage(row)}")
        return 2
    row = found[0]
    _apply_fields(row, args, touch, creating=False)
    save(ws, columns, rows)
    print(f"updated: {_who(row)} · {_stage(row)} · next {_next_action(row)} "
          f"· due {_cell(row, 'Due') or '—'} · last touch {row['Last touch']}")
    return 0


def cmd_contact(ws: Path, args, touch: str) -> int:
    columns, rows = get_contacts(ws)
    found = [r for r in rows if _is_same(r.get("Name"), args.name)]
    if args.company is not None:
        found = [r for r in found if _is_same(r.get("Company"), args.company)]
    elif len(found) > 1:
        print(f"{len(found)} contacts named {args.name!r} — add --company to pick one:")
        for row in found:
            print(f"  - {_cell(row, 'Name')} — {_cell(row, 'Company') or '(no company)'}")
        return 2
    if found:
        row, created = found[0], False
    else:
        row, created = dict.fromkeys(columns, ""), True
        row["Name"], row["Company"] = args.name, args.company or ""
        rows.append(row)
    for flag, column in (("role", "Role"), ("relationship", "Relationship"),
                         ("target", "Target role"), ("next_touch", "Next touch"),
                         ("status", "Status")):
        value = getattr(args, flag, None)
        if value is not None:
            row[column] = value
    if args.note:
        row["Notes"] = _append_note(_cell(row, "Notes"), args.note)
    row["Last touch"] = touch
    save_contacts(ws, columns, rows)
    verb = "added contact" if created else "updated contact"
    print(f"{verb}: {_cell(row, 'Name')} — {_cell(row, 'Company') or '(no company)'} "
          f"· last touch {row['Last touch']} · next touch {_cell(row, 'Next touch') or '—'}")
    return 0


_DEBRIEF_NAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-debrief-")


def debrief_dates(ws: Path) -> dict[str, str]:
    """Row slug -> newest debrief date, from file NAMES under interviews/ only.

    File contract shared with interview.py (never imported):
    interviews/<slug>/<YYYY-MM-DD>-debrief-<round_type>[-2].md
    """
    found: dict[str, str] = {}
    for path in (ws / "interviews").glob("*/*-debrief-*.md"):
        m = _DEBRIEF_NAME_RE.match(path.name)
        if m and m.group(1) > found.get(path.parent.name, ""):
            found[path.parent.name] = m.group(1)
    return found


def cmd_today(ws: Path, args, date: datetime.date) -> int:
    _, rows = load(ws)
    _, contacts_rows = get_contacts(ws)
    debriefs = debrief_dates(ws)
    signals = workspace_signals(ws, rows, date)
    if args.as_json:
        print(json.dumps(today_data(rows, contacts_rows, date, debriefs, signals), indent=2))
    else:
        print(today_report(rows, contacts_rows, date, debriefs, signals))
    return 0


def cmd_funnel(ws: Path, args, date: datetime.date) -> int:
    _, rows = load(ws)
    if args.as_json:
        data = funnel(rows)
        leak, fix = diagnose(data)
        data["leak"], data["recommendation"], data["benchmarks"] = leak, fix, BENCHMARKS
        print(json.dumps(data, indent=2))
    else:
        print(funnel_report(rows, date))
    return 0


def cmd_contacts(ws: Path, args, date: datetime.date) -> int:
    _, contacts_rows = get_contacts(ws)
    print(contacts_report(contacts_rows, date))
    return 0


def cmd_digest(ws: Path, args, date: datetime.date) -> int:
    _, rows = load(ws)
    _, contacts_rows = get_contacts(ws)
    iso = date.isoformat()
    text = "\n".join([
        f"# Weekly review — {iso}",
        "",
        funnel_report(rows, date),
        today_report(rows, contacts_rows, date, debrief_dates(ws)),
        "_Next: apply the one recommended change, then set this week's application cap "
        "and outreach target._",
        "",
    ])
    out = ws / "reviews" / f"{iso}.md"
    write_text_atomic(out, text)
    set_review_line(ws, iso)
    print(f"Wrote {out}\nLast weekly review in pipeline.md is now {iso}.")
    return 0


# --- CLI ---------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tracker.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--today", dest="today_", metavar="YYYY-MM-DD",
                        help="pretend today is this date (default: the system date)")

    def add_sub(name, help_, **kw):
        return sub.add_parser(name, parents=[common], help=help_, description=help_, **kw)

    a = add_sub("add", "add a pipeline row (or update the matching company+role)")
    a.add_argument("--company", required=True)
    a.add_argument("--role", required=True)
    a.add_argument("--source", help="JobStreet, MCF, LinkedIn, career page, agency, referral")
    a.add_argument("--channel", help="cold / referral / recruiter-inbound / agency")
    a.add_argument("--stage", help=f"one of: {', '.join(STAGES)} (default: saved on a new row)")
    a.add_argument("--url", help="posting URL — appended to Notes (the table has no URL column)")
    a.add_argument("--next", dest="next_", metavar="TEXT", help="next action")
    a.add_argument("--due", metavar="YYYY-MM-DD", help="when the next action is due")
    a.add_argument("--applied", metavar="YYYY-MM-DD",
                   help="date the application went out (default: today for any stage past saved)")
    a.add_argument("--resume", help="resume file used")
    a.add_argument("--notes", help="Notes cell (appended when the row already exists)")
    a.add_argument("--last-touch", dest="last_touch", metavar="YYYY-MM-DD",
                   help="override Last touch (default: today)")

    s = add_sub("set", "update the matching pipeline row")
    s.add_argument("--company", required=True)
    s.add_argument("--role", help="required when the company matches more than one row")
    s.add_argument("--stage", help=f"one of: {', '.join(STAGES)}")
    s.add_argument("--next", dest="next_", metavar="TEXT")
    s.add_argument("--due", metavar="YYYY-MM-DD")
    s.add_argument("--note", metavar="TEXT", help="appended to Notes with '; '")
    s.add_argument("--resume")
    s.add_argument("--applied", metavar="YYYY-MM-DD")
    s.add_argument("--source")
    s.add_argument("--channel")
    s.add_argument("--url", help="appended to Notes")
    s.add_argument("--last-touch", dest="last_touch", metavar="YYYY-MM-DD")

    t = add_sub("today", "overdue, due today, interviews, stale, auto-cold, contacts due, rows to fix, "
                "profile upgrade, growth due, applications, weekly review, market pulse",
                epilog=TODAY_RULES, formatter_class=argparse.RawDescriptionHelpFormatter)
    t.add_argument("--json", dest="as_json", action="store_true", help="structured output")

    f = add_sub("funnel", "sent -> response -> interview -> offer by channel and source",
                epilog=FUNNEL_RULES, formatter_class=argparse.RawDescriptionHelpFormatter)
    f.add_argument("--json", dest="as_json", action="store_true", help="structured output")

    add_sub("digest", "write reviews/<today>.md and update the last-review line")
    add_sub("contacts", "contacts whose Next touch is due")

    c = add_sub("contact", "upsert a contact row (matched by name + company)")
    c.add_argument("--name", required=True)
    c.add_argument("--company", help="required only when one name appears at two companies")
    c.add_argument("--role")
    c.add_argument("--relationship",
                   help="alumni / ex-colleague / recruiter / hiring-manager / peer / 2nd-degree")
    c.add_argument("--target", metavar="ROLE", help="target role at that company")
    c.add_argument("--last-touch", dest="last_touch", metavar="YYYY-MM-DD")
    c.add_argument("--next-touch", dest="next_touch", metavar="YYYY-MM-DD")
    c.add_argument("--status")
    c.add_argument("--note", metavar="TEXT", help="appended to Notes with '; '")
    return p


WRITERS = {"add": cmd_add, "set": cmd_set, "contact": cmd_contact}
READERS = {"today": cmd_today, "funnel": cmd_funnel, "contacts": cmd_contacts,
           "digest": cmd_digest}


def main(argv=None) -> int:
    use_utf8_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 2

    ws = workspace_dir()
    if not _has_workspace(ws):
        print(f"No workspace found — run: sh {SCRIPT_DIR / 'jh'} workspace.py init")
        return 2 if args.cmd in WRITERS else 0

    problem = _bad_dates(args) or _bad_stage(getattr(args, "stage", None))
    if problem:
        print(problem)
        return 2

    date = parse_date(args.today_) or datetime.date.fromisoformat(today_iso())
    if args.cmd in WRITERS:
        touch = getattr(args, "last_touch", None) or date.isoformat()
        return WRITERS[args.cmd](ws, args, touch)
    return READERS[args.cmd](ws, args, date)


if __name__ == "__main__":
    sys.exit(main())
