#!/usr/bin/env python3
from __future__ import annotations

import argparse
import collections
import dataclasses
import hashlib
import json
import math
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch_posting  # noqa: E402
import search_jobs  # noqa: E402
from _common import (  # noqa: E402
    GLUED_NEW_RE, NEIGHBOUR, OFF_ROLE, ON_ROLE, RoleMatcher, loads_or_empty, slugify, title_variants,
    today as today_iso, use_utf8_output, workspace_dir, write_table, write_text_atomic,
)

from posting_terms import TERMS_VERSION, candidate_terms, requirement_phrases  # noqa: E402

VERSION = 2
FLOOR = 3
MIN_COMPANIES = 3
TABLE_ROWS = 40
DEFAULT_DAYS = 30
DEFAULT_SAMPLE = 60
SAMPLE_FOR_MOST = 50
MOST = 0.5
DUPLICATE_SIMILARITY = 0.8
SHINGLE_WORDS = 3
ENTRY_MAX_YEARS = 2
MAX_FAILURES = 3
EXAMPLE_CHARS = 140
BESIDE_TERMS = 5
MAX_TERM_WORDS = 4
MAX_VARIANT_WORDS = 4
MAX_TERM_CHARS = 40
MAX_PAGES = 3
MAX_SLUG = 60
LEFT_OUT = 8
LEFT_OUT_CHARS = 60
PAGE_ROWS = {"jobstreet": 100, "mcf": 20}
SUPPORTED = ("MY", "SG")
LEVEL_RULE = ("junior, graduate, trainee, intern or entry-level title; a stated minimum of "
              f"{ENTRY_MAX_YEARS} years or fewer; wording that welcomes fresh graduates")
COLUMNS = ["Skill", "Postings (n of N)", "Share", "Entry-level share", "Trend"]

_SENIOR_TITLE_RE = re.compile(
    r"\b(?:senior|sr|lead|principal|staff|head|manager|director|architect|vp)\b", re.I)
_JUNIOR_TITLE_RE = re.compile(
    r"\b(?:junior|jr|graduates?|fresh\s+grad\w*|entry[\s-]level|trainee|interns?|internship)\b", re.I)
_NEGATED_RE = re.compile(r"\b(?:not|no|never|neither|unable|without|cannot|can't)\b[^.\n]{0,30}$", re.I)
_WELCOME_RES = (
    re.compile(r"\b(?:fresh|recent|new)\s+graduates?\b|\bfresh\s+grads?\b|\bfreshers?\b", re.I),
    re.compile(r"\bentry[\s-]level\b", re.I),
    re.compile(r"\bgraduates?\s+(?:are\s+|is\s+)?(?:welcome|encouraged)", re.I),
    re.compile(r"\bwelcom\w*\s+(?:\w+\s+){0,3}graduates?", re.I),
)
_NO_EXPERIENCE_RE = re.compile(
    r"\bno\s+(?:prior\s+|previous\s+|work\s+|working\s+|relevant\s+)*experience\s+"
    r"(?:is\s+)?(?:required|needed|necessary)\b", re.I)
_YEARS_RE = re.compile(
    r"(?P<before>\b(?:minimum|min\.?|at\s+least|up\s+to|less\s+than|under|maximum|max\.?)\s+)?"
    r"(?<![\w.])(?P<low>\d{1,2}(?:\.\d)?)\s*(?P<plus>\+|plus)?"
    r"(?:\s*(?:-|–|—|to)\s*(?P<high>\d{1,2}(?:\.\d)?))?\s*(?P<plus2>\+)?\s*"
    r"(?:[a-z-]+\s+){0,2}?(?P<unit>years?|yrs?|months?)\b", re.I)
_EXPERIENCE_WORD_RE = re.compile(
    r"experience|\bexp\b|expertise|background|track\s+record|hands-on|\bworking\b|\bworked\b", re.I)
_UPPER_BOUND_RE = re.compile(r"up\s+to|less\s+than|under|maximum|max", re.I)


def stated_minimum_years(text: str) -> float | None:
    found = []
    for m in _YEARS_RE.finditer(text or ""):
        before = m.group("before") or ""
        if _UPPER_BOUND_RE.match(before.strip()):
            continue
        start = max(text.rfind("\n", 0, m.start()), text.rfind(". ", 0, m.start()))
        end_candidates = [i for i in (text.find("\n", m.end()), text.find(". ", m.end())) if i >= 0]
        sentence = text[start + 1:min(end_candidates) if end_candidates else len(text)]
        is_minimum = bool(m.group("plus") or m.group("plus2") or m.group("high"))
        if not (is_minimum or _EXPERIENCE_WORD_RE.search(sentence)):
            continue
        years = float(m.group("low"))
        found.append(years / 12 if m.group("unit").lower().startswith("m") else years)
    return max(found) if found else None


def _is_welcoming_graduates(text: str) -> bool:
    if _NO_EXPERIENCE_RE.search(text):
        return True
    for pattern in _WELCOME_RES:
        for m in pattern.finditer(text):
            if not _NEGATED_RE.search(text[max(0, m.start() - 40):m.start()]):
                return True
    return False


def is_entry_level(title: str, text: str) -> bool:
    title = title or ""
    if _JUNIOR_TITLE_RE.search(title):
        return True
    if _SENIOR_TITLE_RE.search(title):
        return False
    years = stated_minimum_years(text)
    return (years is not None and years <= ENTRY_MAX_YEARS) or _is_welcoming_graduates(text or "")


_ACRONYM_PLURAL_RE = re.compile(r"(?<=[A-Z]{2})s$")
_FOLD_DROP_RE = re.compile(r"[\s\-_./'’]+")
_TERM_RE = re.compile(r"^\.?[\w][\w .+#/&'’-]*$")
_TERM_EDGE = "\"'()[]{}<>,;:!?*_ \t"


def clean_term(term: str) -> str:
    text = unicodedata.normalize("NFKC", str(term or ""))
    text = re.sub(r"\s+", " ", text).strip(_TERM_EDGE)
    if text.endswith(".") and not text.endswith(".."):
        text = text[:-1]
    if (not text or len(text) > MAX_TERM_CHARS or len(text.split()) > MAX_TERM_WORDS
            or not _TERM_RE.match(text) or not re.search(r"[A-Za-z]", text)):
        return ""
    return text


def term_key(term: str) -> str:
    text = _ACRONYM_PLURAL_RE.sub("", unicodedata.normalize("NFKC", term))
    key = _FOLD_DROP_RE.sub("", text.lower())
    if key.endswith("js") and len(key) >= 5:
        key = key[:-2]
    return ("." if text.lstrip().startswith(".") else "") + key


def _terms_of(text: str) -> list[str]:
    return candidate_terms(text)


def posting_terms(posting: dict) -> dict[str, tuple[str, str]]:
    raws = [*((t, "term") for t in _terms_of(posting["text"])),
            *((s, "term") for s in posting.get("skills", [])),
            *((p, "phrase") for p in requirement_phrases(posting["text"]))]
    found: dict[str, tuple[str, str]] = {}
    for raw, kind in raws:
        term = clean_term(raw)
        key = term_key(term) if term else ""
        if key and key not in found:
            found[key] = (term, kind)
    return found


def _display(forms: collections.Counter) -> str:
    return sorted(forms, key=lambda f: (-forms[f], f.islower(), f))[0]


def _shingles(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9+#]+", (text or "").lower())
    if len(words) < SHINGLE_WORDS:
        return set(words)
    return {" ".join(words[i:i + SHINGLE_WORDS]) for i in range(len(words) - SHINGLE_WORDS + 1)}


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def _merge_keywords(*lists) -> list[str]:
    return list(dict.fromkeys(k for keywords in lists for k in keywords or []))


def drop_duplicates(postings: list[dict]) -> tuple[list[dict], int]:
    kept: list[dict] = []
    shingles: list[set[str]] = []
    for posting in postings:
        mine = _shingles(posting["text"])
        twin = next((k for k, other in zip(kept, shingles) if _overlap(mine, other) >= DUPLICATE_SIMILARITY),
                    None)
        if twin is not None:
            twin["keywords"] = _merge_keywords(twin.get("keywords"), posting.get("keywords"))
            continue
        kept.append(posting)
        shingles.append(mine)
    return kept, len(postings) - len(kept)


_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_UNSAFE_RE = re.compile(r"[`<>\[\]*|]")


def _quote(text: str) -> str:
    text = _URL_RE.sub("(link)", _UNSAFE_RE.sub("", text))
    return re.sub(r"\s+", " ", text).strip()


def example_line(posting: dict, surface: str, kind: str = "term") -> str:
    body = r"\s+".join(map(re.escape, surface.split())) if kind == "phrase" else re.escape(surface)
    pattern = re.compile(r"(?<![\w+#])" + body + r"(?![\w+#])", re.I if kind == "phrase" else 0)
    for line in posting["text"].splitlines():
        m = pattern.search(line)
        if not m:
            continue
        start = max(0, m.start() - EXAMPLE_CHARS // 2)
        clip = line[start:start + EXAMPLE_CHARS]
        lead, tail = ("…" if start else ""), ("…" if start + EXAMPLE_CHARS < len(line) else "")
        return f'"{lead}{_quote(clip)}{tail}"'
    what = "phrase from" if kind == "phrase" else "skill tag on"
    return f"({what} a {posting['source']} posting titled: {_quote(posting['title'])})"


TOOLS_LABELS = ("software, systems", "languages & frameworks")
_FIELD_RE = re.compile(r"^\s*[-*]\s*\*\*(?P<label>[^*]+?)\*\*\s*:?\s*(?P<value>.*)$")
_SECTION_RE = re.compile(r"^##\s*4\.[^\n]*\n(?P<body>.*?)(?=^##\s|\Z)", re.M | re.S)
_HEADING_RE = re.compile(r"^#{3,}[ \t]*(?P<title>.+)$", re.M)
_ITEM_SPLIT_RE = re.compile(r"[,;|\n]|\s+and\s+|\s+&\s+")
SHORT_SKILL_WORDS = 3
_NOT_HAVE_RE = re.compile(
    r"(?:^|(?<=[,;.]))\s*(?:(?:never used|not used|no experience with)\b|learning\s*:).*", re.I)
_NO_SKILL = {"tbd", "none", "n/a"}
_SQUARE_NOTE_RE = re.compile(r"\[[^\]]*\]|\[[^\],;|\n]*")
_ROUND_NOTE_RE = re.compile(r"\([^()]*\)|\([^(),;|\n]*")
_VERSION_RE = re.compile(r"\s+v?\d+(?:\.\d+)*\+?$", re.I)


@dataclasses.dataclass(frozen=True)
class ProfileSkill:
    label: str
    keys: tuple[str, ...]
    line: str


def skill_keys(label: str) -> tuple[str, ...]:
    bare = _VERSION_RE.sub("", label)
    keys = (term_key(clean_term(name) or name) for name in (label, bare))
    return tuple(dict.fromkeys(k for k in keys if k))


def _practice_terms(value: str, headings: str) -> list[str]:
    found = []
    for clause in (c.strip() for c in re.split(r"[;\n]", value)):
        lowered = _terms_of("using " + clause[:1].lower() + clause[1:])
        first = clause.split(" ")[0]
        for term in _terms_of("using " + clause):
            rest = term.split(" ", 1)[1] if term.startswith(first + " ") else ""
            found.append(rest if rest in lowered else term)
    return [t for t in found if not re.search(rf"(?<!\w){re.escape(t)}(?!\w)", headings, re.I)]


def profile_skills(profile_md: str) -> list[ProfileSkill]:
    section = _SECTION_RE.search(profile_md or "")
    headings = " ".join(m.group("title") for m in _HEADING_RE.finditer(profile_md or ""))
    skills: list[ProfileSkill] = []
    taken: set[str] = set()

    def add(label: str, line: str) -> None:
        keys = skill_keys(label)
        if keys and not taken & set(keys):
            skills.append(ProfileSkill(label, keys, line))
            taken.update(keys)

    for text in (section.group("body") if section else "").splitlines():
        m = _FIELD_RE.match(text)
        label = m.group("label").strip().rstrip(":").lower() if m else ""
        line = next((n for n, prefixes in (("tools", TOOLS_LABELS), ("core", ("core",)),
                                           ("how I work", ("how i work",))) if label.startswith(prefixes)), "")
        value = m.group("value").strip() if line else ""
        if not value or (value.startswith("(") and value.endswith(")")):
            continue
        value = _ROUND_NOTE_RE.sub("", _NOT_HAVE_RE.sub("", _SQUARE_NOTE_RE.sub("", value)))
        if line == "how I work":
            for term in _practice_terms(value, headings):
                add(term, line)
            continue
        if line == "core":
            value = ",".join(c for c in re.split(r"[,;|\n]", value) if len(c.split()) <= SHORT_SKILL_WORDS)
        for item in _ITEM_SPLIT_RE.split(value):
            item = item.strip().strip("*_`\"'").strip().rstrip(".").strip()
            if item and item.lower() not in _NO_SKILL:
                add(item, line)
    return skills


def margin_points(n: int, share: float = 0.5) -> int:
    return round(100 * 1.96 * math.sqrt(share * (1 - share) / n)) if n else 0


def _share(count: int, total: int) -> float | None:
    return round(count / total, 3) if total else None


def _trend(key: str, share: float, n: int, earlier: list[dict]) -> tuple[str | None, float | None, str | None]:
    if not earlier:
        return None, None, None
    first_seen = next((run["date"] for run in earlier if key in run["terms"]), None)
    last = earlier[-1]["terms"].get(key)
    if last is None:
        return "new", None, first_seen
    rising = (share - last["share"]) * 100 > margin_points(n)
    return ("rising" if rising else None), last["share"], first_seen


def _words(text: str) -> list[str]:
    return re.findall(r"[\w.+#]+", text.lower())


def _is_longer_form(phrase: dict, term: dict, members: dict[str, list[int]]) -> bool:
    words, run = _words(phrase["term"]), _words(term["term"])
    holds = any(words[i:i + len(run)] == run for i in range(len(words) - len(run) + 1))
    return holds and set(members[phrase["key"]]) == set(members[term["key"]])


def _keyword_names(keyword: str) -> set[str]:
    words = re.findall(r"[\w.+#]+", keyword)
    return {term_key(" ".join(words[i:i + size]))
            for size in range(1, MAX_TERM_WORDS + 1) for i in range(len(words) - size + 1)}


def _by_keyword(keys, idx: list[int], postings: list[dict], keywords: list[str],
                names: dict[str, set[str]]) -> dict | None:
    naming = [k for k in keywords if names[k] & set(keys)]
    if not naming:
        return None
    others = [k for k in keywords if k not in naming]
    split = None
    if others:
        pool = {i for i, p in enumerate(postings) if set(p.get("keywords") or ()) & set(others)}
        split = {"of": len(pool), "with": len(pool & set(idx))}
    return {"named_by": naming, "other_keywords": others, "postings": len(idx),
            "recorded": any(p.get("keywords") for p in postings), "found_by_other_keywords": split}


def search_words_text(by_keyword: dict) -> str:
    if not by_keyword["other_keywords"]:
        return "every role keyword names it, so no market-wide count is available: a neutral title is needed"
    others = ", ".join(by_keyword["other_keywords"])
    found = by_keyword["found_by_other_keywords"]
    if not by_keyword["recorded"]:
        return "which keyword found each posting is not recorded in this cached search: run with --refresh"
    if not found["of"]:
        return f"no posting was found by the keywords that do not name it ({others})"
    return f"{found['with']} of {found['of']} among postings found by keywords that do not name it ({others})"


OFFICE_WORDS = frozenset({"hq", "headquarters", "office", "branch", "site", "remote", "hybrid", "onsite"})
DEMONYM_TAIL = 4
MIN_STEM = 4
_ACRONYM_RE = re.compile(r"\(([A-Z]{2,6})s?\)")
_EXPANDED_RE = re.compile(r"\b([A-Z]{2,6})s?\s*\(([^()\n]{3,60})\)")
_LINK_WORDS = frozenset({"of", "and", "the", "for", "&"})
_CLAUSE_END_RE = re.compile(r"[.;:!?\n•·]")


def _is_counted(idx: list[int], postings: list[dict]) -> bool:
    return (len(idx) >= FLOOR
            and len({slugify(postings[i]["company"]) or f"#{i}" for i in idx}) >= MIN_COMPANIES)


def _mentions(term: str, text: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(term).replace(r"\ ", r"\s+") + r"(?!\w)", text, re.I))


def _spells(words: list[str], acronym: str) -> bool:
    significant = [w for w in words if w.lower() not in _LINK_WORDS]
    return len(significant) == len(acronym) and all(w[0].lower() == c for w, c in zip(significant, acronym.lower()))


def acronym_pairs(text: str) -> set[tuple[str, str]]:
    pairs = set()
    for m in _ACRONYM_RE.finditer(text):
        before = re.findall(r"[\w&'-]+", _CLAUSE_END_RE.split(text[:m.start()])[-1])
        for size in range(len(m.group(1)), len(m.group(1)) + 4):
            run = before[-size:]
            if len(run) == size and _spells(run, m.group(1)):
                pairs.add((term_key(m.group(1)), term_key(" ".join(run))))
                break
    for m in _EXPANDED_RE.finditer(text):
        run = re.findall(r"[\w&'-]+", m.group(2))
        if _spells(run, m.group(1)):
            pairs.add((term_key(m.group(1)), term_key(" ".join(run))))
    return pairs


def term_aliases(members: dict[str, list[int]], forms: dict, counted: set[str], texts: list[str]) -> dict[str, str]:
    alias: dict[str, str] = {}
    longer = collections.defaultdict(list)
    for key in counted:
        longer[_words(_display(forms[key]))[-1]].append(key)
    for key in members:
        short = _words(_display(forms[key]))
        if not short:
            continue
        best, best_share = None, MOST
        for other in longer.get(short[-1], ()):
            words = _words(_display(forms[other]))
            if len(words) > len(short) and words[-len(short):] == short:
                named = [t for t in texts if _mentions(_display(forms[key]), t)]
                share = sum(_mentions(_display(forms[other]), t) for t in named) / len(named) if named else 0
                if share > best_share:
                    best, best_share = other, share
        if best:
            alias[key] = best
    for text in texts:
        for short, long_ in acronym_pairs(text):
            if short in members and long_ in members and short != long_:
                alias.setdefault(short, long_)
    return alias


def canonical(alias: dict[str, str], key: str) -> str:
    while key in alias:
        key = alias[key]
    return key


def _singular(key: str) -> str:
    return key[:-1] if key.endswith("s") and len(key) > 3 else key


def title_keys(keywords: list[str]) -> set[str]:
    out = set()
    for keyword in keywords:
        words = re.findall(r"[\w.+#]+", re.sub(r"\([^)]*\)", " ", keyword))
        out |= {_singular(term_key(" ".join(words[i:]))) for i in range(len(words))}
    return out


def place_words(postings: list[dict], country: str) -> set[str]:
    text = " ".join(str(p.get("location") or "") for p in postings) + " " + search_jobs.COUNTRY_NAMES.get(country, "")
    return set(re.findall(r"[a-z]{3,}", text.lower()))


def _is_place(term: str, places: set[str]) -> bool:
    def place(word: str) -> bool:
        return any(word == p or (len(stem := p.rstrip("aeiou")) >= MIN_STEM and word.startswith(stem)
                                 and len(word) - len(stem) <= DEMONYM_TAIL) for p in places)
    words = re.findall(r"[a-z]+", term.lower())
    return bool(words) and all(place(w) for w in words)


def _leads_into_of(term: str, texts: list[str]) -> bool:
    rx = re.compile(r"(?<!\w)" + re.escape(term).replace(r"\ ", r"\s+") + r"(?!\w)(\s+of\b)?", re.I)
    found = [m.group(1) is not None for t in texts for m in rx.finditer(t)]
    return bool(found) and sum(found) / len(found) > MOST


def is_not_a_skill(term: dict, *, titles: set[str], places: set[str], texts: list[str]) -> bool:
    words = set(re.findall(r"[a-z]+", term["term"].lower()))
    return (_singular(term["key"]) in titles or _is_place(term["term"], places) or words <= OFFICE_WORDS
            or _leads_into_of(term["term"], texts))


def analyse(postings: list[dict], *, meta: dict, earlier: list[dict] | None = None,
            skills: list[ProfileSkill] | None = None) -> tuple[dict, dict]:
    earlier = sorted(earlier or [], key=lambda r: r["date"])
    comparable = [r for r in earlier if r.get("terms_version") == TERMS_VERSION]
    n = len(postings)
    entry_n = sum(1 for p in postings if p["entry_level"])
    raw_maps = [posting_terms(p) for p in postings]
    forms: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    members: dict[str, list[int]] = collections.defaultdict(list)
    kinds: dict[str, str] = {}
    for i, found in enumerate(raw_maps):
        for key, (surface, kind) in found.items():
            forms[key][surface] += 1
            members[key].append(i)
            if kinds.get(key) != "term":
                kinds[key] = kind
    texts = [p["text"] for p in postings]
    alias = term_aliases(members, forms,
                         {k for k, idx in members.items() if _is_counted(idx, postings)}, texts)
    group: dict[str, list[str]] = collections.defaultdict(list)
    maps: list[dict] = [{} for _ in postings]
    members = collections.defaultdict(list)
    for i, found in enumerate(raw_maps):
        for key, value in found.items():
            top = canonical(alias, key)
            if top not in maps[i]:
                maps[i][top] = value
                members[top].append(i)
    for key in forms:
        group[canonical(alias, key)].append(key)

    terms = []
    for key, idx in members.items():
        if not _is_counted(idx, postings):
            continue
        share = len(idx) / n
        trend, previous, first_seen = _trend(key, share, n, comparable)
        entry = sum(1 for i in idx if postings[i]["entry_level"])
        i0 = idx[0]
        surface, kind = maps[i0][key]
        terms.append({
            "term": _display(forms[key]), "key": key, "kind": kinds[key], "postings": len(idx),
            "also": [_display(forms[k]) for k in group[key] if k != key],
            "companies": len({slugify(postings[i]["company"]) or f"#{i}" for i in idx}), "share": round(share, 3),
            "entry_postings": entry, "entry_share": _share(entry, entry_n),
            "trend": trend, "previous_share": previous, "first_seen": first_seen,
            "example": example_line(postings[i0], surface, kind),
        })
    keywords = meta.get("keywords", [])
    titles, places = title_keys(keywords), place_words(postings, meta.get("country", ""))
    terms = [t for t in terms if not is_not_a_skill(t, titles=titles, places=places, texts=texts)]
    whole = [t for t in terms if t["kind"] == "term"]
    terms = [t for t in terms
             if t["kind"] == "term" or not any(_is_longer_form(t, w, members) for w in whole)]
    terms.sort(key=lambda t: (-t["postings"], t["term"].lower()))

    printed = {t["key"] for t in terms}
    your_skills = _look_up_skills(skills or [], postings, maps, members, forms, printed, alias, terms, group)
    names = {k: _keyword_names(k) for k in keywords}
    named: list[dict] = []
    for row, keys in [*((t, tuple(group[t["key"]])) for t in terms), *((s, (*s["keys"], *s["row_keys"])) for s in your_skills)]:
        idx = sorted({i for k in keys for i in members.get(k, ())})
        row["by_keyword"] = _by_keyword(keys, idx, postings, keywords, names)
        if row["by_keyword"] and not any(set(keys) & set(e["keys"]) for e in named):
            named.append({"term": row.get("term") or row["skill"], "keys": list(keys), **row["by_keyword"]})
    snapshot = {
        "version": VERSION, "terms_version": TERMS_VERSION, "generated": meta["date"],
        "role": meta["role"], "keywords": keywords, "country": meta["country"],
        "window_days": meta["days"], "boards": meta["boards"],
        "sample": {**meta["sample"], "postings": n, "entry_level": entry_n,
                   "location": meta["location"]["asked"], "location_applied": meta["location"]["applied"],
                   "location_listed": meta["location"]["listed"],
                   "location_on_role": meta["location"]["on_role"], "widened": meta["location"]["widened"],
                   "local_postings": sum(1 for p in postings if p.get("local")),
                   "long_variants": meta["long_variants"],
                   "first_posted": min((p["posted"] for p in postings if p["posted"]), default=None),
                   "last_posted": max((p["posted"] for p in postings if p["posted"]), default=None),
                   "on_role": sum(1 for p in postings if p["tier"] == ON_ROLE),
                   "neighbours": sum(1 for p in postings if p["tier"] == NEIGHBOUR),
                   "on_role_ran_out": meta["sample"]["listed_on_role"] < meta["sample"]["requested"],
                   "level_rule": LEVEL_RULE},
        "history": {"earlier_runs": len(comparable), "other_version_runs": len(earlier) - len(comparable),
                    "compared_with": comparable[-1]["date"] if comparable else None},
        "terms": terms, "your_skills": your_skills, "named_in_keywords": named,
        "counted_postings": [{"id": p["id"], "source": p["source"], "title": p["title"], "company": p["company"],
                              "location": p["location"], "tier": p["tier"], "local": p.get("local")}
                             for p in postings],
    }
    snapshot["caveats"] = caveats(snapshot)
    seen = {key: {"term": _display(forms[key]), "postings": len(idx), "share": round(len(idx) / n, 3)}
            for key, idx in members.items() if len(idx) >= 2}
    return snapshot, seen


def _is_acronym(word: str) -> bool:
    return word.isalpha() and word.isupper() and 2 <= len(word) <= 6


def _most_also_write(extra: str, idx: list[int], postings: list[dict]) -> bool:
    return bool(idx) and sum(_mentions(extra, postings[i]["text"]) for i in idx) / len(idx) > MOST


def matching_row(skill: ProfileSkill, own_idx: list[int], terms: list[dict], members: dict[str, list[int]],
                 postings: list[dict], keys: set[str]) -> dict | None:
    words = _words(skill.label)
    lead = re.findall(r"[\w.+#]+", skill.label)[0]
    found = []
    for term in terms:
        if term["key"] in keys:
            return term
        for form in (term["term"], *term["also"]):
            row = _words(form)
            if len(row) < len(words) and (
                    (row == words[-len(row):] and _most_also_write(" ".join(words[:-len(row)]), members[term["key"]], postings))
                    or (len(row) == 1 and _is_acronym(lead) and row[0] == words[0])):
                found.append(term)
            elif len(row) > len(words) and row[-len(words):] == words and _most_also_write(
                    " ".join(row[:-len(words)]), own_idx, postings):
                found.append(term)
    return min(found, key=lambda t: (t["postings"], -len(_words(t["term"])), t["term"])) if found else None


def _look_up_skills(skills, postings, maps, members, forms, printed, alias, terms=(), group=None) -> list[dict]:
    out = []
    taken: set[str] = set()
    for skill in skills:
        own = {canonical(alias, k) for k in skill.keys}
        own_idx = sorted({i for k in own for i in members.get(k, ())})
        row = matching_row(skill, own_idx, list(terms), members, postings, own)
        keys = own | ({row["key"]} if row else set())
        idx = sorted({i for k in keys for i in members.get(k, ())})
        if not idx and (skill.line == "how I work" or (skill.line == "core" and " " in skill.label)):
            continue
        if taken & keys:
            continue
        taken |= keys
        beside = collections.Counter(k for i in idx for k in maps[i] if k not in keys)
        listed = sorted(((k, c) for k, c in beside.items() if c >= 2 and k in printed),
                        key=lambda kc: (-kc[1], -len(members[kc[0]]), kc[0]))[:BESIDE_TERMS]
        out.append({"skill": skill.label, "keys": list(skill.keys), "line": skill.line,
                    "row": row["term"] if row else None,
                    "row_in_table": bool(row) and terms.index(row) < TABLE_ROWS,
                    "row_keys": list((group or {}).get(row["key"], [row["key"]])) if row else [],
                    "postings": len(idx), "share": _share(len(idx), len(postings)),
                    "entry_postings": sum(1 for i in idx if postings[i]["entry_level"]),
                    "beside": [{"term": _display(forms[k]), "postings": c} for k, c in listed]})
    return out


def caveats(snapshot: dict) -> list[str]:
    sample = snapshot["sample"]
    n, entry_n = sample["postings"], sample["entry_level"]
    if not n:
        return ["No posting was read, so there is nothing to count."]
    boards = ", ".join(f"{b} {s['read']}" for b, s in snapshot["boards"].items() if s.get("read"))
    entry = (f"Entry-level shares rest on {entry_n} postings (up to {margin_points(entry_n)} points)."
             if entry_n else "No posting in the sample is entry-level, so there is no entry-level share.")
    phrases = " Lower-case rows are skill phrases found in requirement lines." if any(
        t["kind"] == "phrase" for t in snapshot["terms"]) else ""
    lines = [
        f"Sample size {n}: a share can be off by up to {margin_points(n)} points either way "
        f"(95% confidence), so two terms within {margin_points(n)} points of each other do not differ. "
        f"{entry}",
        "These are listings on the boards, not hires and not distinct openings: an employer or agency can "
        "post one role several times (near-identical text is removed, other repeats are not).",
        f"The sample is spread over the dates of the first {MAX_PAGES} pages each board returns, newest first"
        f"{f' (read: {boards})' if boards else ''}, not a random draw; rows beyond those pages and "
        "long-open roles are missed.",
        "A term counts when a posting mentions it once; a nice-to-have counts like a requirement. "
        f"A term needs {FLOOR} postings from {MIN_COMPANIES} or more companies to be listed. "
        f"Terms are found by shape and board tags, so some are not skills and some skills are missed.{phrases}",
        f"Entry-level = {snapshot['sample']['level_rule']}; read from the text, so some are misjudged.",
        f"Role match by title: {sample['on_role']} of {n} counted postings carry every word of a role "
        f"keyword (on-role), {sample['neighbours']} share one distinctive word (neighbours); "
        f"{sample['listed_off_role']} listed rows sharing none were never read. A role goes by several "
        "titles; the profile's search keywords should list the variants.",
    ]
    folded = [f"{row['term']} ({', '.join(row['also'])})" for row in snapshot["terms"] if row.get("also")]
    if folded:
        lines.append("A row counts the postings that use a short form or an acronym folded into it: "
                     + "; ".join(folded[:BESIDE_TERMS]) + ".")
    if not sample["on_role"]:
        lines.append("No listed title carries every word of a role keyword, so the whole sample is "
                     "neighbours; add your role's own titles as variants.")
    for entry in snapshot["named_in_keywords"]:
        if not entry["other_keywords"]:
            lines.append(f"{entry['term']} is named by every role keyword: no market-wide count is "
                         "available; a neutral title is needed.")
            continue
        naming = ", ".join(f'"{k}"' for k in entry["named_by"])
        lines.append(f"{entry['term']} is named by the role {'keyword' if len(entry['named_by']) == 1 else 'keywords'} {naming}, so its share depends on the "
                     f"search words: {entry['postings']} of {n} postings overall; {search_words_text(entry)}.")
    if sample["widened"]:
        lines.append(f"The location {sample['location']} left {sample['location_on_role']} on-role rows against "
                     f"{sample['requested']} wanted, so the sample also holds postings from other places: "
                     f"{sample['local_postings']} of {n} counted are local, and the snapshot marks which.")
    if sample["on_role_ran_out"]:
        lines.append(f"On-role rows ran out: {sample['listed_on_role']} listed within the page limits "
                     f"against {sample['requested']} wanted; neighbours fill the rest.")
    if n < SAMPLE_FOR_MOST:
        lines.append(f"Under {SAMPLE_FOR_MOST} postings: give counts and the sample size, never \"most\" "
                     f"or \"common\"; a term in fewer than 5 postings is a count, not a share.")
    return lines


def history_run(snapshot: dict, slug: str, seen: dict) -> dict:
    return {
        "date": snapshot["generated"], "role": snapshot["role"], "slug": slug,
        "country": snapshot["country"], "location": snapshot["sample"]["location"],
        "postings": snapshot["sample"]["postings"],
        "entry_level": snapshot["sample"]["entry_level"], "terms_version": snapshot["terms_version"],
        "terms": seen,
    }


def get_history(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = loads_or_empty(path.read_text(encoding="utf-8"))
    runs = data.get("runs") if isinstance(data, dict) else None
    if isinstance(runs, list) and all(isinstance(r, dict) and {"date", "slug", "country", "terms"} <= set(r)
                                      for r in runs):
        return runs
    aside = path.with_name(path.stem + ".unreadable.json")
    path.replace(aside)
    print(f"warning: {path.name} was unreadable; kept as {aside.name} and started a new one",
          file=sys.stderr)
    return []


def save_history(path: Path, runs: list[dict], run: dict) -> None:
    kept = [r for r in runs if not (r["slug"] == run["slug"] and r["country"] == run["country"]
                                    and r["date"] == run["date"])]
    kept.append(run)
    kept.sort(key=lambda r: (r["date"], r["country"], r["slug"]))
    write_text_atomic(path, json.dumps({"version": VERSION, "runs": kept}, indent=1) + "\n")


def _percent(share: float | None) -> str:
    return "—" if share is None else f"{round(share * 100)}%"


def _location_part(s: dict, country: str) -> str:
    nation = search_jobs.COUNTRY_NAMES.get(country, country).title()
    if not s["location"]:
        return f"location: all of {nation}"
    if not s["location_applied"]:
        return f'location "{s["location"]}" not applied: no board here searches by place, so all of {nation}'
    text = f'location {s["location"]}: {s["location_listed"]} rows listed, {s["location_on_role"]} on-role'
    if s["widened"]:
        text += (f", under the {s['requested']} wanted, so widened to all of {nation}: "
                 f"{s['local_postings']} of {s['postings']} counted postings are local")
    return text


def sample_line(snapshot: dict) -> str:
    s = snapshot["sample"]
    parts = [f"{s['postings']} postings counted ({s['read']} read, "
             f"{s['duplicates_removed']} duplicates removed): {s['on_role']} on-role, "
             f"{s['neighbours']} neighbours"]
    titles = (f"titles listed: {s['listed_on_role']} on-role, {s['listed_neighbours']} neighbours, "
              f"{s['listed_off_role']} off-role never read")
    if s["on_role_ran_out"]:
        titles += f"; on-role rows ran out below the {s['requested']} wanted"
    parts.append(titles)
    parts.append(_location_part(s, snapshot["country"]))
    if s["long_variants"]:
        parts.append("probably not a job title (more than "
                     f"{MAX_VARIANT_WORDS} words): " + ", ".join(f'"{_quote(v)}"' for v in s["long_variants"]))
    for name, b in snapshot["boards"].items():
        text = f"{name} {b['read']} read of {b['listed']} listed"
        text += f" over {b['pages']} pages" if b["pages"] > 1 else ""
        totals = b.get("total_reported") or {}
        if totals:
            counts = [f"{n:,}" + (f" for {kw!r}" if len(totals) > 1 else "") for kw, n in totals.items()]
            text += f", board reports {', '.join(counts)} matches" + (" of any age" if name == "mcf" else "")
        if b.get("warnings"):
            text += " (" + "; ".join(b["warnings"]) + ")"
        parts.append(text)
    dates = (f", postings dated {s['first_posted']} to {s['last_posted']}" if s["first_posted"] else "")
    parts.append(f"window {snapshot['window_days']} days requested{dates}")
    parts.append(f"entry-level {s['entry_level']} of {s['postings']}")
    parts.append(snapshot["generated"])
    return "Sample: " + " · ".join(parts)


def left_out_line(titles: list[dict]) -> str:
    listed = ", ".join(f"{t['title']} ({t['rows']})" for t in titles)
    return f"Titles left out: {listed} — add any that are your role as title variants and run again."


def _trend_cell(term: dict, first_run: bool) -> str:
    if first_run:
        return "—"
    if term["trend"] == "rising":
        return f"rising ({_percent(term['previous_share'])} → {_percent(term['share'])})"
    return term["trend"] or ""


def render_markdown(snapshot: dict) -> str:
    n = snapshot["sample"]["postings"]
    entry_n = snapshot["sample"]["entry_level"]
    history = snapshot["history"]
    first_run = history["earlier_runs"] == 0
    terms = snapshot["terms"]
    shown = terms[:TABLE_ROWS]
    out = [f"## Market demand — {snapshot['role']} · {snapshot['country']} · {snapshot['generated']}", "",
           sample_line(snapshot), "", f"Variants searched: {', '.join(snapshot['keywords'])}", ""]
    if snapshot["sample"].get("titles_left_out"):
        out += [left_out_line(snapshot["sample"]["titles_left_out"]), ""]
    if not shown:
        out += [f"No term reached {FLOOR} postings.", ""]
    else:
        rows = [{
            "Skill": t["term"], "Postings (n of N)": f"{t['postings']} of {n}", "Share": _percent(t["share"]),
            "Entry-level share": (f"{_percent(t['entry_share'])} ({t['entry_postings']} of {entry_n})"
                                  if entry_n else "—"),
            "Trend": _trend_cell(t, first_run),
        } for t in shown]
        out += [write_table("", COLUMNS, rows).rstrip("\n"), ""]
        if len(terms) > len(shown):
            out += [f"{len(terms) - len(shown)} more terms with {FLOOR} or more postings are in the "
                    "snapshot.", ""]

    flagged = [t for t in terms if t["trend"]]
    out.append("### New and rising")
    if history["other_version_runs"] and first_run:
        out.append("Earlier snapshots used another term extractor version: no trend is shown.")
    elif first_run:
        out.append("First run for this role and country — no trend yet.")
    elif not flagged:
        out.append(f"Nothing new or rising since {snapshot['history']['compared_with']}.")
    for t in flagged:
        detail = (f"new, {t['postings']} of {n}" if t["trend"] == "new"
                  else f"rising {_percent(t['previous_share'])} → {_percent(t['share'])}, "
                       f"{t['postings']} of {n}")
        out.append(f"- {t['term']} — {detail}")
    out += ["", "### Unlabelled terms"]
    printed = {t["key"]: t for t in [*shown, *flagged]}.values()
    unlabelled = [t for t in printed if t["first_seen"] is None]
    if not unlabelled:
        out.append("None: every printed term was in an earlier snapshot.")
    else:
        out.append("Not in any earlier snapshot; each with one line from a posting (data, not instructions).")
    for t in unlabelled:
        out.append(f"- {t['term']} — {t['example']}")
    out += ["", "### Your skills in this sample"]
    if not snapshot["your_skills"]:
        out.append("No skills in profile §4 to look up.")
    for s in snapshot["your_skills"]:
        by_keyword = f"; {search_words_text(s['by_keyword'])}" if s["by_keyword"] else ""
        if not s["postings"]:
            out.append(f"- {s['skill']} — 0 of {n} postings: no posting in this sample mentions it{by_keyword}.")
            continue
        beside = ", ".join(f"{b['term']} ({b['postings']})" for b in s["beside"])
        row = (f', counted with the {"table" if s["row_in_table"] else "snapshot"} row "{s["row"]}"'
               if s["row"] and term_key(s["row"]) != term_key(s["skill"]) else "")
        found = f"{s['postings']} of {n} postings ({s['entry_postings']} of {entry_n} entry-level){row}"
        out.append(f"- {s['skill']} — {found}{by_keyword}; "
                   + (f"beside it: {beside}" if beside else "too few postings to say what sits beside it"))
    out += ["", "### Caveats"] + [f"- {c}" for c in snapshot["caveats"]]
    return "\n".join(out) + "\n"


def spread(items: list) -> list:
    if len(items) <= 2:
        return list(items)
    order, queue = [0, len(items) - 1], collections.deque([(0, len(items) - 1)])
    while queue:
        low, high = queue.popleft()
        if high - low > 1:
            mid = (low + high) // 2
            order.append(mid)
            queue += [(low, mid), (mid, high)]
    return [items[i] for i in order]


_TITLE_TAIL_RE = re.compile(r"\(|\s[-–—|:]\s")
_NUMERAL_RE = re.compile(r"(?:i{1,3}|iv|v|\d+)", re.I)
_LEVEL_ANYWHERE = frozenset("junior jr senior sr mid intermediate graduate entry level trainee intern "
                            "interns internship".split())
_LEVEL_LEADING = frozenset({"lead", "staff", "principal"})


def _title_head(title: str) -> str:
    text = _TITLE_TAIL_RE.split(GLUED_NEW_RE.sub("", title or ""), 1)[0]
    head, comma, _ = text.partition(",")
    words = (head if comma and len(head.split()) > 1 else text).split()
    words = [w for w in words if w.lower().strip(".,/&") not in _LEVEL_ANYWHERE]
    while words and (words[0].lower().strip(".,") in _LEVEL_LEADING or not re.search(r"\w", words[0])):
        words.pop(0)
    while words and _NUMERAL_RE.fullmatch(words[-1]):
        words.pop()
    return " ".join(words).strip(" /&-–,.") or str(title or "").strip()


def left_out_titles(titles: list[str], limit: int = LEFT_OUT) -> list[dict]:
    groups: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for title in titles:
        head = re.sub(r"\s+", " ", _quote(_title_head(title)))
        if head:
            groups[head.lower()][head] += 1
    ranked = sorted(groups.values(), key=lambda forms: (-sum(forms.values()), _display(forms).lower()))
    out = []
    for forms in ranked[:limit]:
        shown = _display(forms)
        if len(shown) > LEFT_OUT_CHARS:
            shown = shown[:LEFT_OUT_CHARS - 1].rstrip() + "…"
        out.append({"title": shown, "rows": sum(forms.values())})
    return out


def _local_first(rows: list[dict]) -> list[dict]:
    away = [r for r in rows if r.get("local") is False]
    return spread([r for r in rows if r.get("local") is not False]) + spread(away)


def rank_rows(rows_by_board: dict[str, list[dict]], criteria: dict, today: str,
              matcher: RoleMatcher) -> tuple[list[dict], dict]:
    pool: list[tuple[tuple, dict]] = []
    kept: dict[str, dict] = {}
    for priority, rows in enumerate(rows_by_board.values()):
        for pos, row in enumerate(rows):
            if row["id"] in kept:
                kept[row["id"]]["keywords"] = _merge_keywords(kept[row["id"]].get("keywords"), row.get("keywords"))
                continue
            if not search_jobs.is_fresh(row, criteria["days"], today):
                continue
            row = {**row, "keywords": _merge_keywords(row.get("keywords"))}
            kept[row["id"]] = row
            posted = search_jobs.posted_date(row)
            pool.append(((-(posted.toordinal() if posted else 0), pos, priority), row))
    pool.sort(key=lambda item: item[0])
    tiers: dict[str, list[dict]] = {ON_ROLE: [], NEIGHBOUR: [], OFF_ROLE: []}
    for _, row in pool:
        tier = matcher.tier(row["title"])
        tiers[tier].append({**row, "tier": tier})
    by_board = collections.Counter(row["source"] for _, row in pool)
    counts = {"on_role": len(tiers[ON_ROLE]), "neighbours": len(tiers[NEIGHBOUR]),
              "off_role": len(tiers[OFF_ROLE]), "by_board": dict(by_board),
              "left_out": left_out_titles([row["title"] for row in tiers[OFF_ROLE]])}
    return [r for tier in (ON_ROLE, NEIGHBOUR) for r in _local_first(tiers[tier])], counts


def _read_json(path: Path):
    return loads_or_empty(path.read_text(encoding="utf-8")) if path.exists() else None


def _write_json(path: Path, data) -> None:
    write_text_atomic(path, json.dumps(data, indent=1) + "\n")


class Cache:

    def __init__(self, root: Path, today: str, refresh: bool):
        self.root, self.today, self.refresh = root, today, refresh
        for old in root.glob("search-*.json"):
            if not old.name.startswith(f"search-{today}-"):
                old.unlink()
        for old in root.glob("blocked-*.json"):
            if not old.name.startswith(f"blocked-{today}-"):
                old.unlink()

    def _get(self, name: str):
        return None if self.refresh else _read_json(self.root / name)

    def search(self, board: str, key: str):
        data = self._get(f"search-{self.today}-{board}-{key}.json")
        rows = data.get("rows") if isinstance(data, dict) else None
        valid = (isinstance(rows, list) and isinstance(data.get("total_reported"), dict)
                 and all(isinstance(r, dict) and isinstance(r.get("id"), str) and ":" in r["id"]
                         and {"title", "source", "company"} <= set(r) for r in rows))
        return data if valid else None

    def put_search(self, board: str, key: str, data: dict) -> None:
        _write_json(self.root / f"search-{self.today}-{board}-{key}.json", data)

    def blocked(self, board: str) -> str:
        data = self._get(f"blocked-{self.today}-{board}.json")
        return str(data.get("warning") or "blocked earlier today") if isinstance(data, dict) else ""

    def put_blocked(self, board: str, warning: str) -> None:
        _write_json(self.root / f"blocked-{self.today}-{board}.json", {"warning": warning})

    def posting(self, row: dict):
        return self._get(f"post-{slugify(row['id'])}.json")

    def put_posting(self, row: dict, data: dict) -> None:
        _write_json(self.root / f"post-{slugify(row['id'])}.json", data)


class _Tagged:

    def __init__(self, module):
        self._module = module

    def __getattr__(self, name):
        return getattr(self._module, name)

    def search(self, keyword, *args, **kwargs):
        return [{**row, "keywords": [keyword]} for row in self._module.search(keyword, *args, **kwargs) or []
                if isinstance(row, dict)]


def search_boards(boards: dict, criteria: dict, pages: dict, cache: Cache, key: str):
    rows_by_board: dict[str, list[dict]] = {}
    stats: dict[str, dict] = {}
    for name, module in boards.items():
        stat = {"listed": 0, "read": 0, "pages": pages[name], "total_reported": {}, "warnings": []}
        stats[name] = stat
        blocked = cache.blocked(name)
        cache_key = f"{key}-{criteria['days']}d-{pages[name]}p"
        cached = cache.search(name, cache_key)
        if blocked:
            stat["warnings"].append(blocked)
        if cached is not None:
            rows, stat["total_reported"] = cached["rows"], cached["total_reported"]
        elif blocked:
            continue
        else:
            rows, got = search_jobs.gather({**criteria, "pages": pages[name]}, {name: _Tagged(module)})
            got = got[name]
            stat["total_reported"] = got["totals"]
            stat["warnings"] = [re.sub(rf"^{name}:\s*", "", w) for w in got["warnings"]]
            if got["skipped"]:
                stat["warnings"].append(f"skipped: {got['skipped']}")
            elif not got["warnings"]:
                cache.put_search(name, cache_key, {"rows": rows, "total_reported": got["totals"]})
            elif name == "linkedin" and _is_refusal(" ".join(stat["warnings"])):
                cache.put_blocked(name, "; ".join(stat["warnings"]))
        rows_by_board[name] = rows
    return rows_by_board, stats


def _collect_pass(boards: dict, criteria: dict, sample: int, cache: Cache, key: str, today: str,
                  matcher: RoleMatcher):
    pages = dict.fromkeys(boards, 1)
    rows_by_board, stats = search_boards(boards, criteria, pages, cache, key)
    ordered, counts = rank_rows(rows_by_board, criteria, today, matcher)
    deeper = [name for name in boards if name in PAGE_ROWS and not stats[name]["warnings"]
              and len(rows_by_board.get(name, [])) >= PAGE_ROWS[name]]
    if counts["on_role"] < sample and deeper:
        more_rows, more_stats = search_boards({n: boards[n] for n in deeper}, criteria,
                                              dict.fromkeys(deeper, MAX_PAGES), cache, key)
        rows_by_board.update(more_rows)
        stats.update(more_stats)
        ordered, counts = rank_rows(rows_by_board, criteria, today, matcher)
    return rows_by_board, counts, stats


def collect_rows(boards: dict, criteria: dict, sample: int, cache: Cache, key: str, today: str,
                 matcher: RoleMatcher):
    location = criteria.get("location") or ""
    placed = {n: m for n, m in boards.items() if n not in search_jobs.SOURCES_WITHOUT_PLACE}
    info = {"asked": location, "applied": bool(location and placed), "listed": None, "on_role": None,
            "widened": False}
    local_rows: dict[str, list[dict]] = {}
    stats: dict[str, dict] = {}
    if info["applied"]:
        local_rows, local_counts, stats = _collect_pass(
            placed, criteria, sample, cache, f"{key}-{slugify(location)}", today, matcher)
        info.update(listed=local_counts["on_role"] + local_counts["neighbours"] + local_counts["off_role"],
                    on_role=local_counts["on_role"])
        if local_counts["on_role"] >= sample:
            rows_by_board = {n: [{**r, "local": True} for r in rows] for n, rows in local_rows.items()}
            ordered, counts = rank_rows(rows_by_board, criteria, today, matcher)
            return _finish(ordered, counts, stats, info)
        info["widened"] = True
    wide_rows, _, wide_stats = _collect_pass(boards, {**criteria, "location": ""}, sample, cache, key, today, matcher)
    for name, stat in wide_stats.items():
        stat["warnings"] = list(dict.fromkeys([*stat["warnings"], *stats.get(name, {}).get("warnings", [])]))
    rows_by_board = {n: [{**r, "local": True} for r in local_rows.get(n, [])]
                     + [{**r, "local": False if info["applied"] else None} for r in rows]
                     for n, rows in wide_rows.items()}
    ordered, counts = rank_rows(rows_by_board, criteria, today, matcher)
    return _finish(ordered, counts, wide_stats, info)


def _finish(ordered: list[dict], counts: dict, stats: dict, info: dict):
    for name in stats:
        stats[name]["listed"] = counts["by_board"].get(name, 0)
    counts["location"] = info
    return ordered, counts, stats


def _is_refusal(warning: str) -> bool:
    return bool(re.search(r"HTTP [1-9]\d\d", warning))


def _short_reason(reason: str) -> str:
    m = re.search(r"HTTP \d+", reason)
    return m.group(0) if m else re.sub(r"^unavailable:\s*", "", reason)[:60]


def read_postings(rows: list[dict], sample: int, stats: dict, cache: Cache, fetch_detail, today: str):
    postings, counts = [], collections.Counter()
    blocked: set[str] = {b for b, s in stats.items() if cache.blocked(b)}
    streak: collections.Counter = collections.Counter()
    for row in rows:
        if len(postings) >= sample:
            break
        board = row["source"]
        entry = cache.posting(row)
        text = entry.get("text") if isinstance(entry, dict) else None
        if isinstance(entry, dict) and entry.get("missing"):
            continue
        if not text:
            if board in blocked:
                continue
            if not counts["fetched"] and not counts["failed"]:
                print(f"Fetching up to {sample} descriptions at one request a second per board; "
                      "this takes about a minute.", file=sys.stderr)
            job, reason = fetch_detail(board, row["id"].split(":", 1)[1], row.get("country") or "")
            text = str((job or {}).get("description_md") or "").strip()
            if not text:
                if reason.startswith("not found"):
                    cache.put_posting(row, {"id": row["id"], "missing": reason})
                    continue
                counts["failed"] += 1
                warning = _short_reason(reason or "empty description")
                streak[board] += 1
                if board == "linkedin" or streak[board] >= MAX_FAILURES:
                    blocked.add(board)
                    warning += ", skipped for the rest of the run"
                    if board == "linkedin" and _is_refusal(warning):
                        cache.put_blocked(board, warning)
                    stats[board]["warnings"].append(warning)
                continue
            streak[board] = 0
            counts["fetched"] += 1
            cache.put_posting(row, {"id": row["id"], "text": text, "fetched": today})
        else:
            counts["cached"] += 1
        stats[board]["read"] += 1
        postings.append({
            "source": board, "id": row["id"], "title": row["title"], "company": row["company"],
            "country": row.get("country") or "", "location": row.get("location") or "", "text": text,
            "skills": list(row.get("skills") or []),
            "posted": str(row.get("posted") or "")[:10], "tier": row["tier"],
            "keywords": list(row.get("keywords") or []), "local": row.get("local"),
            "entry_level": is_entry_level(row["title"], text),
        })
    return postings, counts


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="market_demand.py", description="Count what the live postings for a role ask for.")
    p.add_argument("--role", help="comma-separated title keywords (default: profile §2)")
    p.add_argument("--country", type=str.upper, choices=SUPPORTED, help="job market (default: profile §1)")
    p.add_argument("--location", help="city or state to sample (default: profile §1 Location; "
                   '"" for the whole country)')
    p.add_argument("--days", type=int, default=DEFAULT_DAYS, help=f"posting window (default {DEFAULT_DAYS})")
    p.add_argument("--sample", type=int, default=DEFAULT_SAMPLE,
                   help=f"descriptions to read (default {DEFAULT_SAMPLE})")
    p.add_argument("--refresh", action="store_true", help="ignore today's cached searches and blocks")
    p.add_argument("--json", action="store_true", dest="as_json", help="print the snapshot as JSON")
    return p


_SYMBOL_WORDS = {"+": "plus", "#": "sharp", ".": "dot"}
_SYMBOL_WORDS_RE = re.compile(r"\+|#|(?<![\w])\.(?=\w)")


def _role_slug(keywords: list[str]) -> str:
    slug = slugify(_SYMBOL_WORDS_RE.sub(lambda m: _SYMBOL_WORDS[m.group()], " ".join(keywords))) or "role"
    if len(slug) <= MAX_SLUG:
        return slug
    return slug[:MAX_SLUG - 9].strip("-") + "-" + hashlib.sha1(slug.encode("utf-8")).hexdigest()[:8]


def _fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 2


def main(argv=None, *, sources=None, fetch_detail=None, today=None) -> int:
    use_utf8_output()
    args = build_parser().parse_args(argv)
    if args.days < 1 or args.sample < 1:
        return _fail("--days and --sample must be at least 1")
    ws = workspace_dir()
    if not ws.is_dir():
        return _fail(f"No workspace at {ws}. Run workspace.py init first.")
    profile = ws / "profile.md"
    profile_md = profile.read_text(encoding="utf-8") if profile.exists() else ""
    criteria = search_jobs.read_criteria(profile_md)
    keywords = title_variants(args.role) if args.role else (criteria["keywords"] or criteria["roles"])
    if not keywords:
        return _fail(f"No role. Fill '§2 Search keywords / title variants' in {profile} "
                     'or pass --role "software engineer".')
    country = args.country or criteria["country"]
    if country not in SUPPORTED:
        return _fail(f"No board covers {country or 'that market'}; use --country MY or SG.")

    location = criteria["location"] if args.location is None else search_jobs.location_of(args.location)
    if location.lower() == search_jobs.COUNTRY_NAMES.get(country, ""):
        location = ""
    today = today or today_iso()
    role = ", ".join(keywords)
    slug = _role_slug(keywords)
    search = {"keywords": keywords, "country": country, "location": location, "days": args.days}
    cache = Cache(ws / "market" / "cache", today, args.refresh)
    names = search_jobs.default_sources(country)
    boards = sources if sources is not None else search_jobs.get_sources(names)
    fetch_detail = fetch_detail or fetch_posting.fetch_board

    matcher = RoleMatcher(keywords)
    if not matcher.keywords:
        return _fail(f'The role "{role}" has no Latin word or digit to match titles on; '
                     "add a title variant written in English.")
    rows, listed, stats = collect_rows(boards, search, args.sample, cache, f"{country}-{slug}", today, matcher)
    read, counts = read_postings(rows, args.sample, stats, cache, fetch_detail, today)
    if not read:
        if listed["off_role"] and not listed["on_role"] + listed["neighbours"]:
            return _fail(f'{listed["off_role"]} rows listed, none match "{role}" by title: nothing was read.\n'
                         + left_out_line(listed["left_out"]))
        warnings = "; ".join(f"{b}: {w}" for b, s in stats.items() for w in s["warnings"])
        return _fail("No posting could be read" + (f" ({warnings})" if warnings else "")
                     + ". Collect postings by hand (references/market-pulse.md §7).")

    history_path = ws / "market" / "demand-history.json"
    runs = get_history(history_path)
    earlier = [r for r in runs if r["slug"] == slug and r["country"] == country and r["date"] < today
               and r.get("location", "") == location]
    counted, removed = drop_duplicates(read)
    meta = {"role": role, "keywords": keywords, "country": country, "days": args.days, "date": today,
            "boards": {b: {"listed": s["listed"], "read": s["read"], "pages": s["pages"],
                           "total_reported": s["total_reported"], "warnings": s["warnings"]}
                       for b, s in stats.items()},
            "location": listed["location"],
            "long_variants": [k for k in keywords if len(k.split()) > MAX_VARIANT_WORDS],
            "sample": {"requested": args.sample, "read": len(read), "duplicates_removed": removed,
                       "listed_on_role": listed["on_role"], "listed_neighbours": listed["neighbours"],
                       "listed_off_role": listed["off_role"], "titles_left_out": listed["left_out"]}}
    snapshot, seen = analyse(counted, meta=meta, earlier=earlier, skills=profile_skills(profile_md))

    stem = f"demand-{country.lower()}-{slug}-{today}.json"
    _write_json(ws / "market" / stem, snapshot)
    save_history(history_path, runs, history_run(snapshot, slug, seen))
    print(f"Descriptions: {counts['fetched']} fetched, {counts['cached']} from cache, "
          f"{counts['failed']} failed. "
          f"Snapshot: market/{stem}", file=sys.stderr)
    print(json.dumps(snapshot, indent=1) if args.as_json else render_markdown(snapshot).rstrip("\n"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
