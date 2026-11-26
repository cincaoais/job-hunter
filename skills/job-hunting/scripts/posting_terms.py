#!/usr/bin/env python3
"""Skills named in a job posting: technical terms and plain skill phrases.

  python3 posting_terms.py <posting.md> [--json]

Prints how a saved posting reads as blocks (the kind of each line), then its terms and phrases.

A posting is read as blocks. A lead-in line ("Requirements", "Nice to have:", "What we offer",
"Here's what you'll enjoy:") decides the kind of every line under it until the next lead-in:
  must    requirements, qualifications, skills
  nice    nice-to-have, preferred, bonus
  duty    responsibilities, the role, what you will do
  skip    benefits, office, company, how to apply: gives nothing
  open    before any lead-in, or under one the rules do not recognise
A term is found by shape or position, never by a tool list: a vocabulary or shape hit (Go, gRPC,
C++, S3), or a capitalised word that does not start its sentence (Cursor, Livewire).
`assets/term-hints.txt` only helps with names that look like everyday words.

Import `candidate_terms(text)` for the terms of a whole posting, `requirement_phrases(text)` for
the skill phrases of its requirement lines, and `extract_keyword_groups(text)` for the resume check.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import use_utf8_output  # noqa: E402

# Bump when a change alters what the extractor returns for the same posting.
TERMS_VERSION = 1
MAX_KEYWORDS = 25
HINTS_FILE = Path(__file__).resolve().parent.parent / "assets" / "term-hints.txt"


def get_hints(path=HINTS_FILE) -> tuple[frozenset, frozenset]:
    """(names, names that are also everyday words) from the hints file; empty when it cannot be read."""
    try:
        raw = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return frozenset(), frozenset()
    names = [s for s in (line.strip() for line in raw.splitlines()) if s and not s.startswith("#")]
    return (frozenset(n.rstrip("*") for n in names),
            frozenset(n[:-1] for n in names if n.endswith("*")))


_HINTS, _EVERYDAY = get_hints()

# --- text helpers --------------------------------------------------------------------------

_FOLD = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                       "‐": "-", "‑": "-", "­": None})  # soft hyphen dropped
MD_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)(?:\s+#+)?\s*$")
MD_LINK_RE = re.compile(
    r"!?\[([^\]]*)\]\(\s*<?((?:[^()\s>]|\([^()\s>]*\))*)>?(?:\s+\"[^\"]*\")?\s*\)")
_BOLD_LINE_RE = re.compile(r"(\*\*|__)(.+?)\1\s*:?")
_DESCRIPTION_RE = re.compile(r"^##\s+Description\s*$", re.M | re.I)
_FRONTMATTER_RE = re.compile(r"\A---\n.*?\n---[ \t]*(?:\n|\Z)", re.S)
_ANY_BULLET_RE = re.compile(r"^\s*(?:[-*+•●▪◦‣·]|\d{1,2}[.)])\s+")
_LONE_MARKER_RE = re.compile(r"^\s*[-*+•●▪◦‣]\s*$")   # a saved Jobstreet list item sits under its own "-"
_LABEL_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 '/&,+()-]{0,200}?)\s*:(?:\s+(.*))?$")
_SEGMENT_SPLIT_RE = re.compile(r"[,;:()\[\]{}|!?·•—–\"]|\s[/&+-]\s|\.(?=\s|$)")


def fold(text: str) -> str:
    """NFKC (ligatures, no-break spaces) plus straight quotes and plain hyphens."""
    return unicodedata.normalize("NFKC", text or "").translate(_FOLD)


def _strip_md(text: str) -> str:
    return MD_LINK_RE.sub(lambda m: m.group(1) or m.group(2), text.replace("**", "").replace("`", ""))


def _posting_body(posting_md: str) -> str:
    md = fold(posting_md).replace("\r\n", "\n")
    m = _DESCRIPTION_RE.search(md)
    if m:
        return md[m.end():]
    return _FRONTMATTER_RE.sub("", md, count=1)


# --- word lists ----------------------------------------------------------------------------

# Words that end a keyword run: function words plus the generic posting vocabulary.
_STOP = frozenset("""
a an the and or nor but of in on at to for with without from by as into onto over under about
across within via per than then that this these those such is are be been being was were will
would should can could may might must shall have has had having do does did done you your yours
you'll you're you've we our ours we're we'll us they their them it its it's who whom which what
where when how why all any some each every both either neither other others more most less least
very well also just not no yes if so up out own able like including include includes etc eg ie
e.g i.e plus get make run runs running ideally
experience experienced experiences knowledge knowledgeable ability abilities strong solid good
great excellent exceptional outstanding proven demonstrated demonstrable deep team teams year
years yrs minimum min preferred preferably prefer required require requires requirement
requirements nice bonus advantage advantageous added familiarity familiar understanding
understand comfortable proficiency proficient hands-on working work skills skill production
environment environments background degree degrees bachelor bachelor's bachelors master master's
masters diploma phd field fields discipline disciplines related relevant similar equivalent basic
advanced senior junior mid mid-level level professional practical real clear effective
effectively high highly using use used new willing willingness learn learning attention detail
details communication written spoken verbal interpersonal collaboration collaborative teamwork
problem-solving analytical motivated self-motivated passionate independently independent
ambiguity mindset fast-paced dynamic common best daily here essential need needs needed
above below after before during ideal candidate candidates applicant applicants position role
welcome read debug command
exposure graduate graduates fresh side features provisioned mile ideas clearly prior r&d
teamwork leadership initiative proactive proactively ownership adaptability flexibility creativity
curiosity curious enthusiasm enthusiastic passion attitude reliability accountability empathy
punctual eager smart people mentoring mentor multitask multi-task time-management deadlines
feedback pressure solving technical organisational organizational presentation negotiation
listening multitasking expert through throughout towards toward along alongside between among around
against beyond upon while whilst once until because based foundational introductory general
""".split())
# Hyphenated soft traits: "detail-oriented", "fast-paced", "results-driven".
_SOFT_HYPHEN_RE = re.compile(r"-(?:oriented|driven|minded|focused|paced|motivated|solving)$", re.I)
# Leading verbs trimmed from a run ("operating gRPC services" -> gRPC, services).
_LEAD_TRIM = frozenset("""
designing operating building developing maintaining writing leading managing scaling owning
delivering driving supporting implementing deploying creating shipping manage
build develop write read debug solve ask communicate collaborate ensure provide deliver implement
join take seek suggest conduct establish promote translate evaluate analyze analyse investigate
submit inform learn contribute participate coordinate support maintain improve create drive lead
own ship
""".split())
# Generic nouns that are no keyword on their own.
_ALONE_DROP = _LEAD_TRIM | frozenset("""
services service systems system tools tool platform platforms domain concepts principles
practices methodologies methodology frameworks technologies technology tech stack programming
language languages certification certifications certified applications application solutions
products product software code coding projects project tasks task processes process engineers
engineer engineering development developer developers
""".split())
# Lowercase tails trimmed from a run ("backend engineering" -> backend).
_SUFFIX_TRIM = frozenset("""
development engineering domain programming language languages concepts principles practices
methodologies methodology certification certifications background
""".split())
# All-caps tokens that are not skills (currencies, titles, places, filler).
_CAPS_IGNORE = frozenset("""
A I RM SGD USD MYR IDR THB VND EUR GBP HR CEO CTO CFO COO VP OT EPF SOCSO CPF ESOP KL PJ SG
MY US UK EU APAC SEA ETA NA TBC OK CV ASAP FAQ EOE II III IV EA
""".split())
# Words that commonly follow a skill name ("Python experience", "Java developer").
_FOLLOWERS = frozenset("""
experience experiences knowledge skills skill proficiency familiarity expertise background
development developer developers engineer engineers programming framework frameworks library
libraries platform stack
""".split())
# One plain word before one of these is a skill ("copywriting skills").
_SKILL_NOUNS = frozenset("skill skills expertise knowledge".split())
# Lowercase single words that are skills without a tool name behind them.
_CONCEPTS = frozenset("""
backend frontend microservices testing debugging refactoring observability concurrency caching
monitoring networking security databases automation devops troubleshooting
""".split())
# Capitalised words that are no skill: months, days, places, section labels, company and role words.
_NOT_SKILL = frozenset("""
january february march april june july august september sept october november december
monday tuesday wednesday thursday friday saturday sunday
malaysia singapore kuala lumpur selangor penang johor petaling jaya bangsar damansara cyberjaya
china vietnam indonesia poland germany netherlands india philippines thailand japan korea australia
europe asia america
requirements responsibilities qualifications benefits skills education description overview summary
salary location job company apply home careers contact share message copyright privacy policy terms
vision sdn bhd pte ltd inc limited corporation group berhad
engineer engineers developer developers manager managers director directors lead head officer analyst
executive team squad department interview stage recruiter
hybrid remote onsite on-site full-time part-time contract permanent temporary
jobstreet linkedin indeed glassdoor mycareersfuture posted career license licence registration reg personnel
""".split())
# Role words that can edge a product name ("Meta Ads Manager").
_ROLE_EDGES = frozenset({"manager"})
# A capitalised run made only of these is a degree name ("Computer Science"), not a skill.
_DEGREE_WORDS = frozenset("""
computer science sciences information technology engineering electrical electronic electronics
mathematics statistics systems studies management communications automation mechanical informatics
software physics analysis ict stem
""".split())
_LANGUAGE_RUNS = frozenset({"bahasa malaysia", "bahasa melayu", "bahasa indonesia"})
# "able to <verb phrase>" and its kin name a trait, not a skill.
_ABLE_WORDS = frozenset("able ability willing willingness ready prepared eager".split())
_TITLE_SMALL = frozenset("a an the and or of in on at to for with from by as vs after before into over via per"
                         .split())
_NOT_A_SENTENCE_END = frozenset("e.g i.e etc vs no inc ltd pte sdn bhd mr mrs ms dr st approx".split())

_MIXED_CASE_RE = re.compile(r"[a-z][A-Z]")                        # gRPC, PostgreSQL, iOS
_ALL_CAPS_RE = re.compile(r"[A-Z][A-Z0-9]*[A-Z0-9](?:/[A-Z0-9]+)*")  # AWS, EC2, CI/CD
_SYMBOL_RE = re.compile(r"[+#]|^\.[A-Za-z]|[A-Za-z]\.[A-Za-z]")     # C++, C#, .NET, Node.js
_ABBREV_RE = re.compile(r"(?:[A-Za-z]\.)+[A-Za-z]")                # e.g, U.S, J.P
_LETTER_THEN_DIGIT_RE = re.compile(r"[A-Za-z][\w.+#-]*\d|^\d+[A-Z]{1,3}$")  # S3, x86, Web3, 2FA, 5G
_PREFIXED_HYPHEN_RE = re.compile(r"[A-Za-z]-[A-Za-z]{3,}")        # e-invoicing, e-filing
_URLISH_RE = re.compile(r"https?://\S+|www\.\S+|\S+@\S+", re.I)
_SENTENCE_ENDS = (".", "!", "?")

# --- block classifier ----------------------------------------------------------------------

_NICE_RE = re.compile(
    r"nice[\s-]*to[\s-]*haves?|good[\s-]*to[\s-]*haves?|great[\s-]*to[\s-]*haves?|bonus|preferred"
    r"|desirable|pluses|plus points?|added advantage|an advantage|would be a plus", re.I)
_MUST_RE = re.compile(
    r"requirement|qualification|\bskills?\b(?!\s+(?:development|training|upgrad))|must[\s-]*haves?"
    r"|what you(?:'ll| will)? (?:need|bring|have)|about you|who you are|tech stack|looking for"
    r"|your profile|candidate profile|ideal candidate|the candidate|you should have|you must have", re.I)
_SKIP_RE = re.compile(
    r"benefit|what we offer|we offer|perks?|compensation|welfare|package|how to apply|to apply"
    r"|life at|why join|culture|enjoy|equal opportunit|journey|privacy|disclaimer|who we are"
    r"|^about\b(?!\s+(?:the\s+)?(?:role|job|position|opportunity|you|this)\b)"
    r"|^our\s+(?:team|story|mission|values|culture|company|journey|office|benefits|people)\b"
    r"|^the team|^meet the|company overview|^the company|^company\b", re.I)
_DUTY_RE = re.compile(
    r"responsibilit|duties|what you(?:'ll| will)? (?:do|be doing)|day[\s-]to[\s-]day|a day in"
    r"|your role|the role|about the (?:role|job|position|opportunity)|job (?:description|scope|summary)"
    r"|role (?:overview|description|summary)|scope of work|key tasks|the job", re.I)
# A word before the section word that still leaves a heading ("Key skills", "Required skills").
_HEADING_ADJECTIVES = frozenset("key required essential technical minimum mandatory additional other desired".split())
# A closing sentence that tells the reader how to apply opens a skip block.
_APPLY_RE = re.compile(r"(?:to apply|please (?:submit|send|apply|note)|kindly (?:submit|send)"
                       r"|interested (?:candidates|applicants)|only shortlisted|click (?:the|on))\b", re.I)
# Headings that end a requirements block without naming any kind of text.
_OPEN_RE = re.compile(r"additional information|other information|general information|more information"
                      r"|overview|summary|^description", re.I)
_EMOJI_RE = re.compile("[←-⇿⌀-⏿☀-➿⬀-⯿\U0001f000-\U0001faff]")


def _section_kind(title: str) -> str | None:
    """"nice", "must", "skip", "duty", "open", or None when the title is no recognised section."""
    for kind, pattern in (("nice", _NICE_RE), ("must", _MUST_RE), ("skip", _SKIP_RE), ("duty", _DUTY_RE),
                          ("open", _OPEN_RE)):
        if pattern.search(title):
            return kind
    return None


def _is_title_cased(text: str) -> bool:
    """At least two words of 4+ letters, and 75% or more of those start uppercase."""
    long_words = [w for w in text.split() if sum(c.isalpha() for c in w) >= 4]
    upper = sum(next(c for c in w if c.isalpha()).isupper() for w in long_words)
    return len(long_words) >= 2 and upper >= 0.75 * len(long_words)


def _is_heading_shape(title: str) -> bool:
    """A bare line with no colon reads as a heading: one word, title case (up to 8 words), or at
    most 4 words with the section word first ("What we offer", "Key skills")."""
    words = title.split()
    if len(words) == 1 or title.isupper() or _is_title_cased(title):
        return True
    first = re.sub(r"[^a-z]", "", words[0].lower())
    return len(words) <= 4 and (first in _HEADING_ADJECTIVES or any(
        (m := p.search(title)) and m.start() == 0 for p in (_NICE_RE, _MUST_RE, _SKIP_RE, _DUTY_RE)))


def _lead_kind(title: str, current: str, hard: bool) -> str:
    """The kind a lead-in line sets: its words decide. An unrecognised short label ("Backend:")
    keeps the block it sits in; any other unrecognised lead-in starts an open block."""
    kind = _section_kind(title)
    if kind:
        return kind
    if hard or current == "open" or len(title.split()) > 3:
        return "open"
    return current


def _lead_in(line: str, current: str, before_list: bool) -> tuple[str, str] | None:
    """(kind, rest of the line) when `line` opens a block, else None."""
    m = MD_HEADING_RE.match(line)
    if m:
        return _lead_kind(_strip_md(m.group(1)).strip().rstrip(":"), current, True), ""
    m = _BOLD_LINE_RE.fullmatch(line)
    if m:
        return _lead_kind(m.group(2).strip().rstrip(":"), current, False), ""
    plain = _strip_md(line).strip()
    if _APPLY_RE.match(plain):
        return "skip", ""
    m = _LABEL_RE.match(plain)
    if m and not re.search(r"[.!?;]", m.group(1)):
        label, rest = m.group(1).strip(), (m.group(2) or "").strip()
        if not rest:
            return _lead_kind(label, current, False), ""
        kind = _section_kind(label) if len(label.split()) <= 10 else None
        return (kind, rest) if kind else None
    if plain[:1].isalpha() and plain[:1].isupper() and not re.search(r"[,;:]", plain):
        bare = plain.rstrip(".")
        kind = _section_kind(bare)
        if kind and (before_list or (len(bare.split()) <= 8 and _is_heading_shape(bare))):
            return kind, ""
        if before_list and not plain.endswith(_SENTENCE_ENDS):
            return _lead_kind(bare, current, False), ""
    return None


def _is_title_line(text: str) -> bool:
    """A short unpunctuated Title Case line with no tool name ("Your Role in Our Mission")."""
    words = [w for w in text.split() if re.search(r"[A-Za-z]", w)]
    return (2 <= len(words) <= 8 and not re.search(r"[.!?;]", text)
            and all(w[0].isupper() or w.lower() in _TITLE_SMALL for w in words)
            and not any(_is_tech(w.strip(",:")) for w in words))


def _is_emoji_led(line: str) -> bool:
    text = _ANY_BULLET_RE.sub("", line).lstrip()
    return bool(text) and bool(_EMOJI_RE.match(text[0]))


def read_blocks(text: str) -> list[tuple[str, str, str]]:
    """[(line, kind, mode)] for the content lines of a posting, lead-in lines folded into their kind.

    kind is "must", "nice", "duty", "skip" or "open". A line under a lead-in takes its kind; a
    line after a lone "-" (the saved Jobstreet format) is a list item, never a lead-in. An emoji-led
    line in an open block is benefit text, and so is an open paragraph (no bullet) before the first
    requirement, nice-to-have or responsibility block. mode is "title" for a Title Case heading-like line after
    a blank line (capitalisation says nothing there), else "sentence".
    """
    lines = _posting_body(text).split("\n")
    out, kind, after_blank, item_next, first_lead = [], "open", True, False, None
    for i, raw in enumerate(lines):
        if not raw.strip():
            after_blank = True
            continue
        was_blank, after_blank = after_blank, False
        if _LONE_MARKER_RE.match(raw):
            item_next = True
            continue
        following = next((x for x in lines[i + 1:] if x.strip()), "")
        is_bullet, via_marker, item_next = bool(_ANY_BULLET_RE.match(raw)), item_next, False
        # a stray "-" can sit above a heading: a line after one leads when it ends in a colon or a bullet follows
        is_item = is_bullet or (via_marker and not (
            raw.rstrip().endswith(":") or _ANY_BULLET_RE.match(following)))
        line = raw
        if not is_item:
            lead = _lead_in(raw.strip(), kind, bool(_ANY_BULLET_RE.match(following)
                                                    or _LONE_MARKER_RE.match(following)))
            if lead:
                kind, line = lead[0], lead[1]
                if first_lead is None and kind in ("must", "nice", "duty"):
                    first_lead = len(out)
                if not line:
                    continue
        if kind == "open" and _is_emoji_led(line):
            out.append((line, "skip", "sentence", is_bullet))
            continue
        titled = was_blank and not is_item and line is raw and _is_title_line(raw.strip())
        out.append((line, kind, "title" if titled else "sentence", is_bullet))
    # in a posting with sections, the unlisted text before the first of them is the company's introduction
    return [(ln, "skip" if i < (first_lead or 0) and k == "open" and not b else k, m)
            for i, (ln, k, m, b) in enumerate(out)]


# --- the shape of a term -------------------------------------------------------------------

def _is_tech(word: str) -> bool:
    if word in _HINTS or (word.isupper() and word.capitalize() in _HINTS):
        return True
    if (word in _CAPS_IGNORE or not re.search(r"[A-Za-z]", word) or _ABBREV_RE.fullmatch(word)
            or "@" in word or len(re.findall(r"\d", word)) > 4):   # 5+ digits: licence and phone numbers
        return False
    return bool(_MIXED_CASE_RE.search(word) or _ALL_CAPS_RE.fullmatch(word)
                or _LETTER_THEN_DIGIT_RE.search(word) or _SYMBOL_RE.search(word))


def _split_slashes(text: str) -> str:
    """"Git/GitLab" -> "Git / GitLab"; CI/CD, TCP/IP, 24/7 and and/or stay whole."""
    def spread(m):
        core = m.group().strip(",.;:()[]\"'")
        keep = _ALL_CAPS_RE.fullmatch(core) or core.lower() == "and/or"
        return m.group() if keep else re.sub(r"(?<=[A-Za-z0-9#+])/(?=[A-Za-z.])", " / ", m.group())
    return re.sub(r"\S*[A-Za-z0-9#+]/[A-Za-z.]\S*", spread, text)


def _segments(line: str) -> list[tuple[list[str], bool, bool]]:
    """A line split at punctuation into (cleaned words, starts a sentence, is a label).

    A segment starts a sentence at the start of a bullet or line, and after
    `.`, `!` or `?` that is no abbreviation. A label is whatever comes before
    the first colon of a line when that is at most 6 words with no sentence
    punctuation ("Backend Framework: Laravel", "Code Quality & Testing: ...");
    what follows a label starts a sentence unless it is a single word.
    """
    initial = True
    text = _split_slashes(_URLISH_RE.sub(" ", _strip_md(_ANY_BULLET_RE.sub("", line))))
    head = text[:text.find(":")] if text.find(":") > 0 else ""
    label_end = len(head) if head and len(head.split()) <= 6 and not re.search(r"[.!?;]", head) else -1
    out, start, after_label = [], 0, False
    for m in [*_SEGMENT_SPLIT_RE.finditer(text), None]:
        seg = text[start:m.start()] if m else text[start:]
        words = [re.sub(r"'s$", "", w.strip("'\"`*_/").rstrip(".")) for w in seg.split()]
        words = [w for w in words if w]
        if words:
            label = 0 <= (m.start() if m else len(text)) <= label_end
            out.append((words, initial or (after_label and len(words) > 1), label))
            initial, after_label = False, bool(m) and m.start() == label_end
        if m:
            last = words[-1] if words else ""
            ends = m.group() in _SENTENCE_ENDS and not (
                m.group() == "." and (last.lower() in _NOT_A_SENTENCE_END or _ABBREV_RE.fullmatch(last)))
            initial = initial or ends
            start = m.end()
    return out


def _has_second_signal(words: list[str], i: int) -> bool:
    """A sentence-initial plain-word name (Go, Spring) counts only with company."""
    nxt = words[i + 1] if i + 1 < len(words) else ""
    if len(words) == 1 or nxt.lower() in _FOLLOWERS or nxt[:1].isupper() or nxt[:1].isdigit():
        return True
    return any(j != i and _is_tech(w) and w.lower() not in _STOP for j, w in enumerate(words))


def _word_kinds(words: list[str], initial: bool, weak_ok: bool = True) -> list[str]:
    """Per word: sep (ends a run), block (initial plain-word name, no 2nd signal), strong
    (vocabulary or shape), weak (capitalised, not first of its sentence) or plain."""
    long_words = [w for w in words if len(w) >= 4 and w.isalpha()]
    title_case = not weak_ok or (len(words) >= 4 and len(long_words) >= 4
                                 and all(w[0].isupper() for w in long_words)
                                 and not any(_is_tech(w) for w in words))
    kinds = []
    for i, w in enumerate(words):
        lead = initial and i == 0
        if ((w.lower() in _STOP and not (w.isupper() and len(w) >= 4)) or w in _CAPS_IGNORE
                or not re.search(r"[A-Za-z]", w) or _SOFT_HYPHEN_RE.search(w)):
            kinds.append("sep")
        elif _is_tech(w) and w.lower() in _NOT_SKILL:
            kinds.append("sep")
        elif _is_tech(w):
            blocked = lead and w in _EVERYDAY and not _has_second_signal(words, i)
            kinds.append("block" if blocked else "strong")
        elif (w[:1].isupper() and not lead and not title_case and len(w) > 1
              and re.fullmatch(r"[A-Z][A-Za-z-]*", w)):
            kinds.append("weak")
        else:
            kinds.append("plain")
    return kinds


def _cut_after_able_to(words: list[str], kinds: list[str]) -> list[str]:
    """Plain words after "able to" / "willing to" end no skill phrase ("able to meet tight deadlines")."""
    armed = False
    for i, w in enumerate(words):
        if armed and w.lower() == "to":
            return kinds[:i + 1] + ["sep" if k == "plain" else k for k in kinds[i + 1:]]
        armed = armed or w.lower() in _ABLE_WORDS
    return kinds


def _group_terms(group: list[tuple[str, str]]) -> list[str]:
    """Terms from adjacent strong/weak words; weak words never join two strong ones."""
    words = [w for w, _ in group]
    low = [w.lower() for w in words]
    if all(k == "weak" for _, k in group):
        if " ".join(low) in _LANGUAGE_RUNS:
            return [" ".join(words)]
        if len(words) > 3 or any(w in _NOT_SKILL for w in low) or all(
                w in _DEGREE_WORDS or w in _ALONE_DROP for w in low):
            return []
        return [" ".join(words)]
    if len(words) > 3:
        return [w for w, k in group if k == "strong"]
    parts, cur = [], []
    for w, k in group:
        if k == "weak" and (w.lower() in _NOT_SKILL or w.lower() in _DEGREE_WORDS):
            parts, cur = parts + ([cur] if cur else []), []
        else:
            cur.append(w)
    return [" ".join(p) for p in [*parts, cur] if p]


def _role_edged_name(group: list[tuple[str, str]]) -> str | None:
    """A capitalised run of 3+ words that a role word edges ("Meta Ads Manager"), else None."""
    words = [w for w, k in group]
    low = [w.lower() for w in words]
    if (len(words) < 3 or len(words) > 4 or any(k != "weak" for _, k in group)
            or not (low[0] in _ROLE_EDGES or low[-1] in _ROLE_EDGES)
            or any(w in _NOT_SKILL and w not in _ROLE_EDGES for w in low)
            or any(w in _DEGREE_WORDS for w in low[:-1] if w not in _ROLE_EDGES)):
        return None
    return " ".join(words)


def _prose_term(run: list[str], follower: str = "", starts_sentence: bool = False) -> str | None:
    """A requirement-section run of plain words trimmed of generic edges, or None.

    `follower` is the stop word that ended the run: one plain word before "skills" is a skill.
    A lone capitalised word that starts a longer sentence says nothing by its capital.
    """
    run = list(run)
    while run and run[0].lower() in _LEAD_TRIM:
        run.pop(0)
    trimmed = list(run)
    while trimmed and trimmed[-1] in _SUFFIX_TRIM:
        trimmed.pop()
    if len(trimmed) >= 2 or (trimmed and trimmed[0].lower() in _CONCEPTS) or (
            trimmed and trimmed[0][:1].isupper()):
        run = trimmed
    low = [w.lower() for w in run]
    capitalised = all(w[:1].isupper() for w in run)
    single_ok = len(run) == 1 and (
        low[0] in _CONCEPTS or (capitalised and not starts_sentence) or _PREFIXED_HYPHEN_RE.fullmatch(run[0])
        or (follower in _SKILL_NOUNS and len(run[0]) >= 4))
    if (not run or all(w in _ALONE_DROP for w in low) or len(run) > (5 if capitalised else 3)
            or len(" ".join(run)) <= 1 or any(w in _NOT_SKILL for w in low)
            or all(w in _DEGREE_WORDS for w in low) or (len(run) == 1 and not single_ok)):
        return None
    return " ".join(run)


def _chunks(words: list[str], initial: bool = True,
            weak_ok: bool = True) -> tuple[list[str], list[str], list[str]]:
    """(technical terms, prose runs, role-edged names) in one segment, in order.

    A technical term is a vocabulary or shape hit (Go, gRPC, C++, S3) or a
    capitalised word that does not start its sentence (Cursor, Livewire),
    joined with an adjacent one when at least one of the two is plain
    capitalised (Claude Code, GitHub Actions; Python Django stays two). A
    prose run is a stretch of other words between stopwords. A capitalised
    run that a role word edges ("Meta Ads Manager") is returned apart: it is
    a name only in a list of other names.
    """
    tech, prose, edged, group, run = [], [], [], [], []

    def close_group():
        name = _role_edged_name(group)
        if name:
            edged.append(name)
        tech.extend(_group_terms(group))
        group.clear()

    def close_run(follower: str = ""):
        term = _prose_term(run, follower, initial and run_start == 0 and len(words) > 1)
        if term:
            prose.append(term)
        run.clear()

    run_start = 0
    kinds = _cut_after_able_to(words, _word_kinds(words, initial, weak_ok))
    for i, (w, kind) in enumerate(zip(words, kinds)):
        if kind == "plain":
            close_group()
            if not run:
                run_start = i
            run.append(w)
            continue
        close_run(w.lower() if kind == "sep" else "")
        if kind in ("strong", "weak"):
            if kind == "strong" and group and group[-1][1] == "strong":
                close_group()
            group.append((w, kind))
        else:
            close_group()
    close_group()
    close_run()
    return tech, prose, edged


def _line_terms(line: str, mode: str = "sentence") -> tuple[list[str], list[str]]:
    """(technical terms, prose runs) in one posting line; a shouted line names no skill.

    `mode` is "title" for a Title Case heading line (capitalisation says
    nothing there), else "sentence". A role-edged name joins the terms when
    the line names at least two other terms.
    """
    if line.strip().isupper() and len(line.split()) >= 3:
        return [], []
    tech, prose, edged = [], [], []
    for words, initial, label in _segments(line):
        t, p, e = _chunks(words, initial, weak_ok=mode != "title" and not label)
        tech += t
        edged += e
        prose += [] if mode == "title" else p
    if len(tech) >= 2:
        tech += [name for name in edged if name not in tech]
    return tech, prose


def _dedupe(items: list[str], seen: set | None = None) -> list[str]:
    seen = set() if seen is None else seen
    out = []
    for item in items:
        if item.lower() not in seen:
            seen.add(item.lower())
            out.append(item)
    return out


# --- what the callers read -----------------------------------------------------------------

def candidate_terms(text: str) -> list[str]:
    """Distinct candidate skill terms from a whole posting, first seen first, in its casing.

    No cap. A term is found by shape or position, never by a tool list: a
    vocabulary or shape hit (Go, gRPC, C++, S3, EC2), or a capitalised word
    that does not start its sentence or bullet (Cursor, Livewire). Adjacent
    words join when one of them is plain capitalised ("Claude Code", "GitHub
    Actions"). A vocabulary hit that is an everyday word and starts a sentence
    ("Spring into action") needs a second signal. Months, days, places, degree
    names, company and role words, and every line of a benefits, office,
    company or how-to-apply block give nothing.
    """
    found = []
    for line, kind, mode in read_blocks(text):
        if kind != "skip":
            found += _line_terms(line, mode)[0]
    return _dedupe(found)


def requirement_phrases(text: str) -> list[str]:
    """Distinct skill phrases from the requirement and nice-to-have lines of one posting.

    Lower-cased, first seen first: plain words of two to four, with lead-in words ("experience
    in", "knowledge of"), soft traits and generic edges left out ("accounts payable", "month-end
    closing"). A single word counts when "skills" or "knowledge" follows it ("copywriting skills")
    or it is a prefixed hyphen word ("e-invoicing"). Found by rule, with no list of skills.
    """
    found = []
    for line, kind, mode in read_blocks(text):
        if kind in ("must", "nice"):
            runs = _line_terms(line, mode)[1]
            found += [r.lower() for r in runs if _is_phrase(r)]
    return _dedupe(found)


def _is_phrase(term: str) -> bool:
    words = term.split()
    if len(words) == 1:
        return term.lower() not in _CONCEPTS and not term[:1].isupper()
    return 2 <= len(words) <= 4


def extract_keyword_groups(posting_md: str) -> dict:
    """{"must": [...], "nice": [...]}: a saved posting's keywords for the resume check.

    Technical terms come from every block but benefits, office, company and
    how-to-apply text (see `candidate_terms`). Those in a requirement block
    rank first, then those in nice-to-have blocks ("nice"), then those in
    responsibility and other blocks (must-haves, after the first). Requirement
    and nice-to-have blocks also add their other items as prose runs trimmed
    of generic and soft-skill words. Every technical term is kept; the cap of
    25 keywords in all limits prose runs only, so a posting with more than 25
    technical terms gets no prose runs. Deduped case-insensitively, in the
    posting's own spelling.
    """
    tech = {"must": [], "nice": [], "other": []}
    prose = {"must": [], "nice": []}
    for line, kind, mode in read_blocks(posting_md):
        if kind == "skip":
            continue
        found, runs = _line_terms(line, mode)
        tech[kind if kind in prose else "other"] += found
        if kind in prose:
            prose[kind] += runs
    seen: set = set()
    ranked = [_dedupe(tech["must"], seen), _dedupe(tech["nice"], seen), _dedupe(tech["other"], seen),
              _dedupe(prose["must"], seen), _dedupe(prose["nice"], seen)]
    room = max(0, MAX_KEYWORDS - sum(map(len, ranked[:3])))
    prose_must, prose_nice = ranked[3][:room], ranked[4][:max(0, room - len(ranked[3]))]
    return {"must": ranked[0] + ranked[2] + prose_must, "nice": ranked[1] + prose_nice}


def main(argv=None) -> int:
    use_utf8_output()
    ap = argparse.ArgumentParser(prog="posting_terms.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("posting", type=Path, help="a saved posting, e.g. postings/<slug>.md")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    a = ap.parse_args(argv)
    try:
        text = a.posting.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as e:
        print(f"posting_terms.py: cannot read {a.posting}: {e.strerror or e}", file=sys.stderr)
        return 2
    result = {"terms_version": TERMS_VERSION, "blocks": [{"kind": k, "line": ln} for ln, k, _ in read_blocks(text)],
              "terms": candidate_terms(text), "phrases": requirement_phrases(text)}
    if a.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    print(f"terms version {TERMS_VERSION}\n\nBlocks (the kind each line was read as):")
    print("\n".join(f"  {b['kind']:5} {b['line'].strip()[:90]}" for b in result["blocks"]))
    print("\nTerms: " + (", ".join(result["terms"]) or "none"))
    print("Phrases: " + (", ".join(result["phrases"]) or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
