#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (  # noqa: E402
    NEIGHBOUR, OFF_ROLE, SENIORITY_LEVELS, RoleMatcher, loads_or_empty, slugify,
    title_variants, today as today_iso, use_utf8_output, workspace_dir, write_table,
)

SOURCE_PRIORITY = ("jobstreet", "mcf", "linkedin")
SOURCE_COUNTRIES = {"mcf": {"SG"}}
# Sources whose search takes no place: they list the whole country whatever the location.
SOURCES_WITHOUT_PLACE = {"mcf"}
DEFAULT_SOURCES = ("jobstreet", "mcf", "linkedin")
BOARD_ALIASES = (
    ("jobstreet", "jobstreet"), ("linkedin", "linkedin"),
    ("mycareersfuture", "mcf"), ("mcf", "mcf"),
)

NO_SCRIPT_SOURCE = "no script source (use web search or paste the posting)"
OFF_ROLE_REASON = "off-role title"

MARKET_CURRENCY = {"MY": "MYR", "SG": "SGD"}
COLUMNS = ["#", "Posted", "Source", "Company", "Role", "Location / mode", "Salary", "Link"]

_FIELD_RE = re.compile(r"^\s*[-*]\s*\*\*(?P<label>[^*]+?)\*\*\s*:?\s*(?P<value>.*)$")
_SPLIT_RE = re.compile(r"[,;]")
_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_NUM_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?")
_ANNUAL_RE = re.compile(r"per\s*(?:year|annum)|annually|annual|yearly|/\s*yr|\bp\.?\s?a\.?\b")
_MONTHLY_RE = re.compile(r"per\s*month|monthly|/\s*mo|\bp\.?\s?m\.?\b|a month")
_CURRENCY_RE = re.compile(r"\b(?:(rm|myr|ringgit)|(s\$|sg\$|sgd))(?![a-z])")
_WORD_RE = re.compile(r"[a-z0-9+#.]+")
_NEGATION_RE = re.compile(r"\b(?:no|not|non|without|never)[\s-]+(?:[a-z0-9']+\s+){0,2}$")
_CATEGORY_TAILS = {
    "industry", "industries", "sector", "sectors", "company", "companies",
    "firm", "firms", "business", "businesses", "space", "field",
}

SENIORITY_GAP = 2
_AMBIGUOUS_SENIORITY = {"mid", "lead", "staff", "head", "principal"}
_SENIORITY_LEVEL = {word: level for level, (_, words) in enumerate(SENIORITY_LEVELS) for word in words}
_SENIORITY_RE = re.compile(
    r"\b(" + "|".join(re.escape(w) for w in sorted(_SENIORITY_LEVEL, key=len, reverse=True)) + r")s?\b",
    re.I)

def _fields(profile_md: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (profile_md or "").splitlines():
        m = _FIELD_RE.match(line)
        if not m:
            continue
        label = m.group("label").strip().rstrip(":").strip().lower()
        value = m.group("value").strip()
        if value.startswith("(") and value.endswith(")"):
            value = ""
        if value.lower() in {"tbd", "n/a", "none", "-", "—"}:
            value = ""
        out.setdefault(label, value)
    return out


def _split(value: str) -> list[str]:
    parts = (p.strip().strip('"').strip("'").strip() for p in _SPLIT_RE.split(value or ""))
    return [p for p in parts if p]


COUNTRY_NAMES = {"MY": "malaysia", "SG": "singapore"}


def _country_of(value: str) -> str:
    text = (value or "").lower()
    hits = [(text.find(name), code) for code, name in COUNTRY_NAMES.items() if text.find(name) >= 0]
    if hits:
        return min(hits)[1]
    letters = re.sub(r"[^a-z]", "", text)
    return letters[:2].upper()


def _salary_floor(value: str) -> int | None:
    text = (value or "").lower()
    annual = bool(_ANNUAL_RE.search(text))
    monthly = bool(_MONTHLY_RE.search(text))
    nums = []
    for raw, suffix in _NUM_RE.findall(text):
        n = float(raw.replace(",", "")) * (1000 if suffix else 1)
        if n >= 1000:
            nums.append(n)
    if not nums:
        return None
    n = min(nums) if (annual and monthly) else nums[0]
    return round(n / 12) if (annual and not monthly) else round(n)


def _salary_currency(value: str) -> str:
    m = _CURRENCY_RE.search((value or "").lower())
    if not m:
        return ""
    return "MYR" if m.group(1) else "SGD"


def _boards(value: str) -> list[str]:
    found = []
    for token in _split(value.lower() if value else ""):
        for needle, name in BOARD_ALIASES:
            if needle in token and name not in found:
                found.append(name)
    if not found:
        return list(DEFAULT_SOURCES)
    return [name for name in SOURCE_PRIORITY if name in found]


def _unsearched(value: str) -> list[str]:
    out: list[str] = []
    for token in _split(value):
        low = token.lower()
        if not any(needle in low for needle, _ in BOARD_ALIASES) and low not in (o.lower() for o in out):
            out.append(token)
    return out


def _location_of(value: str) -> str:
    loc = re.split(r"\(|;|\s[-–—]\s", value or "")[0].strip(" ,")
    for country in COUNTRY_NAMES.values():
        if loc.lower().endswith("," + country) or loc.lower().endswith(", " + country):
            loc = loc.rsplit(",", 1)[0].strip()
    return loc


def read_criteria(profile_md: str) -> dict:
    f = _fields(profile_md)
    floor_line = f.get("search salary floor", "")
    floor = _salary_floor(floor_line)
    if floor is None:
        floor_line = f.get("salary expectation", "")
        floor = _salary_floor(floor_line)
    return {
        "keywords": title_variants(f.get("search keywords / title variants", "")),
        "roles": _split(f.get("desired role(s)", "")),
        "location": _location_of(f.get("location", "")),
        "country": _country_of(f.get("job market / country i'm hunting in", "")) or "MY",
        "salary_min": floor,
        "salary_currency": (_salary_currency(floor_line)
                            or _salary_currency(f.get("salary expectation", ""))),
        "dealbreakers": _split(f.get("dealbreakers (must avoid)", "")),
        "seniority": f.get("target seniority", ""),
        "boards": _boards(f.get("job boards to search", "")),
        "unsearched": _unsearched(f.get("job boards to search", "")),
    }


def _plural_tolerant(word: str) -> str:
    stem = word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
    if stem.endswith("s"):
        return re.escape(stem)
    return re.escape(stem) + "s?"


def _phrase_re(phrase: str) -> re.Pattern | None:
    words = _WORD_RE.findall(phrase.lower())
    if not words:
        return None
    parts = [re.escape(w) for w in words[:-1]] + [_plural_tolerant(words[-1])]
    return re.compile(r"\b" + r"[\s\-/]+".join(parts) + r"\b")


def _dealbreaker_res(phrase: str) -> list[re.Pattern]:
    words = _WORD_RE.findall(phrase.lower())
    variants = [words]
    if len(words) > 1 and words[-1] in _CATEGORY_TAILS:
        variants.append(words[:-1])
    out = []
    for variant in variants:
        pattern = _phrase_re(" ".join(variant))
        if pattern is not None:
            out.append(pattern)
    return out


def _is_hit(pattern: re.Pattern, haystack: str) -> bool:
    return any(not _NEGATION_RE.search(haystack[max(0, m.start() - 40):m.start()])
               for m in pattern.finditer(haystack))


def _floor_currency(criteria: dict) -> str:
    stated = str(criteria.get("salary_currency") or "").upper()
    return stated or MARKET_CURRENCY.get(str(criteria.get("country") or "").upper(), "")


def _is_floor_comparable(job: dict, criteria: dict) -> bool:
    floor_currency = _floor_currency(criteria)
    if not floor_currency:
        return True
    currency = str(job.get("currency") or "").strip().upper()
    if currency:
        return currency == floor_currency
    return MARKET_CURRENCY.get(str(job.get("country") or "").upper()) == floor_currency


def _stem(word: str) -> str:
    return re.sub(r"(ing|s)$", "", word.lower())


def _seniority_words(text: str, role: str | None = None) -> list[tuple[int, str]]:
    text = text or ""
    stems = {_stem(w) for w in re.findall(r"\w+", role or "")}
    out = []
    for m in _SENIORITY_RE.finditer(text):
        word = m.group(1).lower()
        if role is not None and word in _AMBIGUOUS_SENIORITY:
            before = re.search(r"(\w+)\s+$", text[:m.start()])
            after = re.match(r"\s+(\w+)", text[m.end():])
            if not any(n and _stem(n.group(1)) in stems for n in (before, after)):
                continue
        out.append((_SENIORITY_LEVEL[word], word))
    return out


def _seniority_knockout(title: str, target: str, role: str = "") -> str | None:
    wanted = [level for level, _ in _seniority_words(target)]
    named = {word for _, word in _seniority_words(role)}
    found = [(level, word) for level, word in _seniority_words(title, role) if word not in named]
    if not wanted or not found:
        return None
    low, high = min(wanted), max(wanted)
    gap, word = min((max(low - level, level - high, 0), word) for level, word in found)
    return f"seniority: {word}" if gap >= SENIORITY_GAP else None


def knockout(job: dict, criteria: dict) -> str | None:
    haystack = " ".join(str(job.get(k) or "") for k in ("title", "company", "teaser")).lower()
    for phrase in criteria.get("dealbreakers") or []:
        if any(_is_hit(p, haystack) for p in _dealbreaker_res(str(phrase))):
            return f"dealbreaker: {phrase}"

    role = " ".join(str(r) for r in (*(criteria.get("keywords") or ()), *(criteria.get("roles") or ())))
    seniority = _seniority_knockout(str(job.get("title") or ""), str(criteria.get("seniority") or ""), role)
    if seniority:
        return seniority

    floor = criteria.get("salary_min")
    top = job.get("salary_max")
    if (floor and isinstance(top, (int, float)) and top < floor
            and _is_floor_comparable(job, criteria)):
        return "salary below floor"
    return None


def _priority(job: dict) -> int:
    source = str(job.get("source") or "")
    return SOURCE_PRIORITY.index(source) if source in SOURCE_PRIORITY else len(SOURCE_PRIORITY)


def _posted_date(job: dict) -> datetime.date | None:
    m = _DATE_RE.match(str(job.get("posted") or "")[:10])
    if not m:
        return None
    try:
        return datetime.date(*(int(g) for g in m.groups()))
    except ValueError:
        return None


def _freshness_key(job: dict) -> tuple:
    d = _posted_date(job)
    if d is None:
        return (1, 0, 0, 0)
    return (0, -d.year, -d.month, -d.day)


def rank(jobs: list[dict]) -> list[dict]:
    out = sorted(jobs, key=_priority)
    out.sort(key=lambda j: (j.get("salary_max") is None, -(j.get("salary_max") or 0)))
    out.sort(key=_freshness_key)
    return out


def _pair_key(job: dict) -> str:
    company = str(job.get("company") or "").strip()
    if not company:
        return ""
    city = (job.get("location") or "").split(",")[0].strip()
    return slugify(f"{company} {job.get('title') or ''} {city}")


def dedupe(jobs: list[dict], seen: dict, *, today: str | None = None,
           keep_seen: bool = False) -> tuple[list[dict], dict]:
    stamp = today or today_iso()
    updated = dict(seen or {})
    ids: set[str] = set()
    pairs: set[str] = set()
    out: list[dict] = []
    for job in sorted(jobs, key=_priority):
        job_id = str(job.get("id") or "")
        pair = _pair_key(job)
        if (job_id and job_id in ids) or (pair and pair in pairs):
            continue
        if job_id:
            ids.add(job_id)
        if pair:
            pairs.add(pair)
        already = job_id in updated
        if job_id:
            updated.setdefault(job_id, stamp)
        if already and not keep_seen:
            continue
        out.append(job)
    return out, updated


def _source_skip(name: str, country: str) -> str:
    markets = SOURCE_COUNTRIES.get(name)
    if markets and country not in markets:
        return f"{'/'.join(sorted(markets))} only"
    return ""


def _gather(criteria: dict, sources: dict) -> tuple[list[dict], dict]:
    country = str(criteria.get("country") or "").upper()
    keywords = [k for k in (criteria.get("keywords") or []) if str(k).strip()] or [""]
    # A board filters on the bare number, so a floor in another currency stays local.
    salary_min = (criteria.get("salary_min")
                  if _floor_currency(criteria) in ("", MARKET_CURRENCY.get(country, "")) else None)
    jobs: list[dict] = []
    stats: dict[str, dict] = {}
    for name in sorted(sources, key=lambda n: (_priority({"source": n}), n)):
        module = sources[name]
        stat = {"count": 0, "warnings": [], "skipped": "", "totals": {}}
        stats[name] = stat
        stat["skipped"] = _source_skip(name, country)
        if stat["skipped"]:
            continue
        for keyword in keywords:
            try:
                found = module.search(
                    keyword, criteria.get("location") or "", country=country,
                    days=criteria.get("days"), salary_min=salary_min,
                    pages=int(criteria.get("pages") or 1),
                )
            except ValueError as exc:
                problem = (f"unsupported country {country or '(none)'}"
                           if "unsupported country" in str(exc) else "search failed (ValueError)")
                stat["warnings"].append(f"{name}: {problem}")
                break
            except Exception as exc:
                stat["warnings"].append(f"{name}: search failed ({exc.__class__.__name__})")
                break
            warnings = list(getattr(module, "LAST_WARNINGS", []) or [])
            for warning in warnings:
                if warning not in stat["warnings"]:
                    stat["warnings"].append(warning)
            total = getattr(module, "LAST_TOTAL", None)
            if isinstance(total, int):
                stat["totals"][keyword] = total
            rows = [j for j in (found or []) if isinstance(j, dict)]
            stat["count"] += len(rows)
            jobs.extend(rows)
            reason = str(getattr(module, "UNAVAILABLE_REASON", "") or "")
            if reason:
                stat["skipped"] = reason
                stat["warnings"] = []
                break
            if warnings:
                break
    if jobs:
        for name, stat in stats.items():
            if not stat["skipped"] and not stat["count"] and not stat["warnings"]:
                stat["warnings"].append(
                    f'{name}: no rows for location "{criteria.get("location") or ""}", '
                    "check profile section 1 Location")
    return jobs, stats


def _is_fresh(job: dict, days, today: str) -> bool:
    if not days:
        return True
    posted = _posted_date(job)
    if posted is None:
        return True
    try:
        cutoff = datetime.date.fromisoformat(today) - datetime.timedelta(days=int(days))
    except (TypeError, ValueError):
        return True
    return posted >= cutoff


gather = _gather
is_fresh = _is_fresh
posted_date = _posted_date
location_of = _location_of


def run(criteria: dict, *, sources: dict, seen: dict, today: str | None = None,
        all_: bool = False) -> dict:
    stamp = today or today_iso()
    raw, stats = _gather(criteria, sources)
    for name in criteria.get("unsearched") or []:
        stats.setdefault(name, {"count": 0, "warnings": [], "skipped": "", "totals": {},
                                "not_searched": NO_SCRIPT_SOURCE})
    fresh = [j for j in raw if _is_fresh(j, criteria.get("days"), stamp)]

    matcher = RoleMatcher(criteria.get("keywords") or [])
    knocked: list[tuple[dict, str]] = []
    kept: list[dict] = []
    for job in fresh:
        reason = knockout(job, criteria)
        if reason is None and matcher.keywords and matcher.tier(str(job.get("title") or "")) == OFF_ROLE:
            reason = OFF_ROLE_REASON
        if reason is None:
            kept.append(job)
        else:
            knocked.append((job, reason))

    known = set(seen or {})
    kept_ids = {str(j.get("id") or "") for j in kept}
    survivors, updated = dedupe(kept, seen or {}, today=stamp, keep_seen=all_)
    is_neighbour = [matcher.tier(str(j.get("title") or "")) == NEIGHBOUR for j in rank(survivors)]
    new = sorted(rank(survivors), key=lambda j: matcher.tier(str(j.get("title") or "")) == NEIGHBOUR)
    return {
        "new": new,
        "neighbours": sum(is_neighbour),
        "knocked_out": [[job, reason] for job, reason in _drop_repeats(knocked)],
        "sources": stats,
        "seen": updated,
        "seen_before": len(kept_ids & known),
    }


def _drop_repeats(knocked: list[tuple[dict, str]]) -> list[tuple[dict, str]]:
    ids: set[str] = set()
    pairs: set[str] = set()
    out = []
    for job, reason in knocked:
        job_id, pair = str(job.get("id") or ""), _pair_key(job)
        if (job_id and job_id in ids) or (pair and pair in pairs):
            continue
        ids.add(job_id)
        pairs.add(pair)
        out.append((job, reason))
    return out


def _salary_cell(job: dict) -> str:
    label = str(job.get("salary_label") or "").strip()
    if label:
        return label
    low, high = job.get("salary_min"), job.get("salary_max")
    currency = str(job.get("currency") or "").strip()
    if not low and not high:
        return "—"
    if low and high and low != high:
        body = f"{low:,} - {high:,}"
    else:
        body = f"{(low or high):,}"
    return f"{currency} {body}".strip()


def _row(index: int, job: dict) -> dict:
    where = str(job.get("location") or "").strip()
    mode = str(job.get("mode") or "").strip()
    url = str(job.get("url") or "").strip()
    return {
        "#": index,
        "Posted": str(job.get("posted") or "").strip() or "—",
        "Source": job.get("source") or "",
        "Company": job.get("company") or "",
        "Role": job.get("title") or "",
        "Location / mode": " · ".join(p for p in (where, mode) if p) or "—",
        "Salary": _salary_cell(job),
        "Link": f"[open]({url})" if url else "—",
    }


def _table(jobs: list[dict]) -> str:
    rows = [_row(i, job) for i, job in enumerate(jobs, 1)]
    return write_table("", COLUMNS, rows).rstrip("\n")


def _sources_line(sources: dict | None) -> str:
    parts = []
    for name in sorted(sources or {}, key=lambda n: (_priority({"source": n}), n)):
        stat = (sources or {}).get(name) or {}
        if stat.get("not_searched"):
            parts.append(f"{name} not searched: {stat['not_searched']}")
            continue
        skipped = str(stat.get("skipped") or "")
        if skipped:
            parts.append(f"{name} skipped: {skipped}")
            continue
        text = f"{name} {stat.get('count', 0)}"
        warnings = [re.sub(rf"^{re.escape(name)}:\s*", "", w) for w in stat.get("warnings") or []]
        if warnings:
            text += " (" + "; ".join(warnings) + ")"
        parts.append(text)
    return "Sources: " + (" · ".join(parts) if parts else "none")


def _title_match_line(shown: int, total: int, neighbours: int, limit: int | None) -> str:
    parts = []
    first_neighbour = total - neighbours + 1
    if neighbours and first_neighbour <= shown:
        rows = f"row {first_neighbour}" if first_neighbour == shown else f"rows {first_neighbour}-{shown}"
        parts.append(f"{rows} share{'s' if first_neighbour == shown else ''} only part of a keyword with the title"
                     if first_neighbour > 1 else "every row shares only part of a keyword with the title")
    if limit and shown < total:
        parts.append(f"showing the first {shown} of {total}, the rest stay unseen (--limit raises the cap)")
    return ("Titles: " + "; ".join(parts) + ".") if parts else ""


def render_markdown(jobs: list[dict], knocked: list, *, sources=None,
                    seen_before: int = 0, neighbours: int = 0, limit: int | None = None,
                    days: int | None = None) -> str:
    knocked = list(knocked or [])
    count = len(jobs)
    noun = "posting" if count == 1 else "postings"
    headline = f"{count} new {noun}" if count else "0 new since last run"
    tail = f"{len(knocked)} knocked out, {seen_before} seen before"
    window = (" · last day" if days == 1
              else f" · last {days} days" if days else "")
    out = [f"## {headline} ({tail}){window}", ""]
    if jobs:
        shown = jobs[:limit] if limit else jobs
        out += [_table(shown), ""]
        note = _title_match_line(len(shown), count, neighbours, limit)
        out += [note, ""] if note else []
    if knocked:
        out += ["### Knocked out", ""]
        for job, reason in knocked:
            company = str(job.get("company") or "?")
            title = str(job.get("title") or "?")
            out.append(f"- {company} — {title}: {reason}")
        out.append("")
    out.append(_sources_line(sources))
    return "\n".join(out) + "\n"


def default_sources(country: str) -> list[str]:
    c = (country or "").upper()
    return [n for n in DEFAULT_SOURCES if not _source_skip(n, c)]


def get_sources(names) -> dict:
    mods = {}
    for name in names:
        if name not in SOURCE_PRIORITY:
            continue
        try:
            mods[name] = __import__(f"sources.{name}", fromlist=[name])
        except Exception as exc:
            print(f"warning: source {name} failed to import ({exc.__class__.__name__})",
                  file=sys.stderr)
    return mods


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="search_jobs.py", description="Search the job boards with the profile's criteria.")
    p.add_argument("--keywords", help="comma-separated title variants (overrides profile)")
    p.add_argument("--location", help="city or state to search in")
    p.add_argument("--country", choices=["MY", "SG", "my", "sg"], help="job market")
    p.add_argument("--days", type=int, default=30, help="only postings this fresh (default 30)")
    p.add_argument("--salary-min", type=int, dest="salary_min",
                   help="monthly salary floor, in the market's currency")
    p.add_argument("--sources", help=f"comma-separated: {','.join(SOURCE_PRIORITY)}")
    p.add_argument("--pages", type=int, default=1, help="pages per board (default 1)")
    p.add_argument("--limit", type=int, help="show at most this many table rows (the JSON is not capped)")
    p.add_argument("--all", action="store_true", dest="all_",
                   help="include postings already in seen-jobs.json")
    p.add_argument("--no-seen", action="store_true", dest="no_seen",
                   help="do not write seen-jobs.json")
    out = p.add_mutually_exclusive_group()
    out.add_argument("--markdown", action="store_true", help="markdown output (default)")
    out.add_argument("--json", action="store_true", dest="as_json", help="JSON output")
    return p


def _criteria_from(args, profile_md: str) -> dict:
    criteria = read_criteria(profile_md)
    if args.keywords:
        criteria["keywords"] = title_variants(args.keywords)
    if args.location:
        criteria["location"] = args.location.strip()
    if args.country:
        criteria["country"] = args.country.upper()
    if args.salary_min is not None:
        criteria["salary_min"] = args.salary_min
        criteria["salary_currency"] = ""
    criteria["days"] = args.days
    criteria["pages"] = max(1, args.pages or 1)
    return criteria


def main(argv=None) -> int:
    use_utf8_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")

    ws = workspace_dir()
    profile = ws / "profile.md"
    profile_md = profile.read_text(encoding="utf-8") if profile.exists() else ""
    criteria = _criteria_from(args, profile_md)

    if not criteria["keywords"]:
        print(f"No search keywords. Fill '§2 Search keywords / title variants' in "
              f"{profile} or pass --keywords \"backend engineer\".", file=sys.stderr)
        return 2

    if args.sources:
        names = [n.strip().lower() for n in _SPLIT_RE.split(args.sources) if n.strip()]
        unknown = [n for n in names if n not in SOURCE_PRIORITY]
        if unknown:
            parser.error(f"unknown source(s): {', '.join(unknown)} "
                         f"(known: {', '.join(SOURCE_PRIORITY)})")
    else:
        names = [n for n in criteria["boards"] if not _source_skip(n, criteria["country"])]
        names = names or default_sources(criteria["country"])

    seen_path = ws / "seen-jobs.json"
    seen = loads_or_empty(seen_path.read_text(encoding="utf-8")) if seen_path.exists() else {}
    if not isinstance(seen, dict):
        seen = {}

    result = run(criteria, sources=get_sources(names), seen=seen, all_=args.all_)

    limit = None if args.as_json else args.limit
    if args.as_json:
        print(json.dumps({k: result[k] for k in ("new", "knocked_out", "sources")},
                         indent=2))
    else:
        print(render_markdown(result["new"], result["knocked_out"],
                              sources=result["sources"],
                              seen_before=result["seen_before"],
                              neighbours=result["neighbours"], limit=limit,
                              days=criteria["days"]), end="")

    updated = result["seen"]
    if limit and len(result["new"]) > limit:
        updated = dict(seen)
        for job in result["new"][:limit]:
            if job.get("id"):
                updated.setdefault(str(job["id"]), today_iso())
    if not args.no_seen and ws.exists():
        seen_path.write_text(json.dumps(updated, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
