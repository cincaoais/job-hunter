#!/usr/bin/env python3
"""ATS text-layer check: what a parser actually reads from a resume file.

  python3 ats_check.py <file.docx|file.pdf|file.md|file.txt>
                       [--posting postings/<slug>.md | --keywords "a,b,c"]
                       [--lint] [--target-title "<target role>"] [--slop] [--text] [--json]

Extraction (the **Method:** line):
  docx-xml        a .docx text layer from word/document.xml (list paragraphs read "- ")
  pypdf           a .pdf through pypdf, when it is installed
  pdftotext-raw   a .pdf through `pdftotext -raw` (content-stream order), when on PATH
  markdown, text  a draft read as text; markdown loses #, ** and link syntax
With no PDF extractor the declared fallback line is printed and the exit is 2.

Checks (they combine):
  --posting FILE    keyword coverage against keywords taken from a saved posting
                    (technical terms from every section but benefits and company text,
                    all kept, then requirement-section phrases up to 25 keywords in
                    all), reported as must-have and nice-to-have when it has both
  --keywords LIST   comma-separated keywords to check instead (the jd-match mirror list)
                    Matching ignores case except for ALL-CAPS and 1-2 letter keywords
                    (REST, Go), and a plural "s" is optional both ways.
  --lint            6-second lint: email and phone as literal text, a year in the first
                    15 lines, a measure (count, size, duration, before/after) or named
                    scope in the first bullet of the Experience or Projects section,
                    whichever comes first ("warn", never FAIL; "skip" with neither
                    section), at most 900 words (about two pages, a ceiling and not the
                    one-page rule), a "warn" naming any ligature glyph (U+FB00-FB06) in
                    the text; on a PDF the date and first-bullet checks print "skip"
  --target-title T  also check that T's words (3+ letters) appear in the first 5 lines
                    (on a PDF the title check prints "skip"); implies --lint
  --slop            banned-phrase scan against assets/slop-phrases.txt
  --text            print the extracted text after the report (the reading-order
                    evidence; the default when no check is asked)
  --json            the same report as one JSON object

A relative file or --posting path missing from the current folder is tried under the workspace.
Lint lines start "ok", "FAIL", "warn" (worth a look, not a defect) or "skip".
Exit codes: 0 whenever text was extracted, FAIL and warn lines included; 2 for
bad arguments, an unreadable file, or no PDF extractor.

Keywords come from posting_terms.py, which also serves the market scan.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import docx_text, optional_import, resolve_input, use_utf8_output  # noqa: E402
from posting_terms import MD_HEADING_RE, MD_LINK_RE, extract_keyword_groups, fold  # noqa: E402

SLOP_FILE = Path(__file__).resolve().parent.parent / "assets" / "slop-phrases.txt"
FALLBACK_LINE = ("Text layer not checked: no PDF text extractor here (pip install pypdf, or install "
                 "pdftotext). Check the .docx master instead, or fall back to the pre-delivery "
                 "checklist and tell the user the check did not run.")
PDFTOTEXT_TIMEOUT = 60
MAX_WORDS = 900          # about two pages
TOP_LINES_DATE = 15
TOP_LINES_TITLE = 5

# --- normalising text for matching --------------------------------------------------

_LIGATURE_RE = re.compile("[\ufb00-\ufb06]")


def _one_line(text: str, limit: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# --- extraction -----------------------------------------------------------------------

_MD_STAR_BULLET_RE = re.compile(r"^(\s*)[*+]\s+")
_MD_AUTOLINK_RE = re.compile(r"<((?:https?://|mailto:)[^>\s]+)>")


_HTML_COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.S)


def _link_text(label: str, url: str) -> str:
    """A link as the built file reads it: the label, then the address in brackets unless the label is it."""
    shown = re.sub(r"^mailto:", "", url)
    label = label.strip()
    return label if not label or label in (url, shown) else f"{label} ({shown})"


def markdown_to_text(md: str) -> str:
    """A markdown draft as a parser would see the built file: no #, ** or link syntax.

    `*` and `+` bullets become "- " so bullets read the same as in a .docx. A link reads
    "label (address)" and an HTML comment, one line or many, reads as nothing.
    """
    lines = []
    for line in _HTML_COMMENT_RE.sub("", md).splitlines():
        m = MD_HEADING_RE.match(line)
        if m:
            line = m.group(1)
        line = _MD_STAR_BULLET_RE.sub(r"\1- ", line)
        line = line.replace("**", "")
        line = MD_LINK_RE.sub(lambda m: _link_text(m.group(1), m.group(2)) or m.group(2), line)
        line = _MD_AUTOLINK_RE.sub(lambda m: re.sub(r"^mailto:", "", m.group(1)), line)
        lines.append(line)
    return "\n".join(lines)


def _decode(data: bytes) -> str:
    return data.decode("utf-8-sig", "replace").replace("\r\n", "\n").replace("\r", "\n")


def _pdf_text(path: Path) -> tuple[str, str]:
    """pypdf if importable, else `pdftotext -raw`, else ("", "unavailable")."""
    problem = ""
    pypdf = optional_import("pypdf")
    if pypdf is not None:
        try:
            reader = pypdf.PdfReader(str(path))
            return "\n".join((page.extract_text() or "") for page in reader.pages), "pypdf"
        except Exception as e:  # pypdf raises many types on damaged or encrypted files
            problem = f"pypdf: {e.__class__.__name__}: {e}"
    exe = shutil.which("pdftotext")
    if exe:
        # -raw keeps content-stream order; the default mode interleaves sidebar columns
        try:
            proc = subprocess.run([exe, "-raw", "-enc", "UTF-8", str(path), "-"],
                                  capture_output=True, timeout=PDFTOTEXT_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as e:
            raise ValueError(f"pdftotext failed: {e}") from None
        if proc.returncode != 0:
            err = [ln.strip() for ln in proc.stderr.decode("utf-8", "replace").splitlines() if ln.strip()]
            raise ValueError(f"pdftotext could not read it: {err[-1] if err else proc.returncode}")
        text = proc.stdout.decode("utf-8", "replace").replace("\r\n", "\n").replace("\f", "\n")
        return text, "pdftotext-raw"
    if problem:
        raise ValueError(f"not a readable .pdf ({problem})")
    return "", "unavailable"


def extract_text(path) -> tuple[str, str]:
    """(text, method) for a .docx, .pdf, .md/.markdown or .txt file.

    method is "docx-xml", "pypdf", "pdftotext-raw", "markdown", "text" or
    "unavailable" (a PDF with no extractor on this machine). Raises OSError
    when the file cannot be read and ValueError when it is not a readable
    document of a supported type.
    """
    path = Path(path)
    data = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix == ".docx" or (suffix != ".pdf" and data.startswith(b"PK\x03\x04")):
        try:
            return docx_text(data), "docx-xml"
        except ValueError:
            raise
        except Exception as e:  # zipfile edge cases: encrypted, unsupported compression
            raise ValueError(f"not a readable .docx ({e.__class__.__name__}: {e})") from None
    if suffix == ".pdf" or data.startswith(b"%PDF"):
        return _pdf_text(path)
    if suffix in (".md", ".markdown"):
        return markdown_to_text(_decode(data)), "markdown"
    if suffix == ".txt":
        return _decode(data), "text"
    raise ValueError(f"unsupported file type {suffix or '(no extension)'}: "
                     "pass a .docx, .pdf, .md or .txt")


# --- keyword coverage -------------------------------------------------------------------

_ALPHA_WORD_RE = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)*")


def _keyword_regex(keyword: str) -> re.Pattern:
    """How a keyword is found in extracted text.

    Case-insensitive, except ALL-CAPS keywords and those with at most two
    letters (REST is not "rest", Go is not "go"). Word-bounded: "-" or "&"
    joined to a following letter continues the word (Go-to-market, R&D,
    C-suite), and a keyword starting with "." needs a non-word, non-dot char
    before it (.NET is not in tm.net.my). Whitespace inside a keyword matches
    any whitespace; C++, C#, .NET and Node.js stay literal. A purely
    alphabetic last word matches with or without a plural "s" (Payments ~
    payment, API ~ APIs).
    """
    k = fold(keyword)
    letters = sum(c.isalpha() for c in k)
    exact_case = k.isupper() or letters <= 2
    parts = k.split()
    last, plural = parts[-1], ""
    if letters > 2 and _ALPHA_WORD_RE.fullmatch(last):
        if k.isupper():
            plural = "" if last.endswith("S") else "s?"           # API ~ APIs, never AWS ~ AW
        elif last.endswith("s") and not last.endswith("ss") and len(last) >= 4:
            parts[-1], plural = last[:-1], "s?"                   # Payments ~ payment
        elif not last.endswith("s"):
            plural = "s?"                                         # payment ~ Payments
    body = r"\s+".join(re.escape(part) for part in parts) + plural
    if k.startswith("."):
        left = r"(?<![\w.])"
    else:
        left = r"(?<!\w)" if k[0].isalnum() else ""
    right = r"(?![\w+#]|[-&][^\W\d_])" if k[-1].isalnum() else ""
    return re.compile(left + body + right, 0 if exact_case else re.I)


def keyword_coverage(text: str, keywords) -> dict:
    """{"present": [...], "missing": [...], "ratio": present/total} in keyword order.

    Keywords are deduped case-insensitively (first spelling wins); blanks drop.
    """
    folded = fold(text)
    present, missing, seen = [], [], set()
    for raw in keywords:
        kw = " ".join(str(raw).split())
        if not fold(kw).strip() or kw.lower() in seen:
            continue
        seen.add(kw.lower())
        (present if _keyword_regex(kw).search(folded) else missing).append(kw)
    total = len(present) + len(missing)
    return {"present": present, "missing": missing,
            "ratio": round(len(present) / total, 3) if total else 0.0}


# --- 6-second lint ------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<![\w/.])\+?\(?\d[\d \t().-]{5,}\d(?![\w/])")
_DATE_RANGE_RE = re.compile(
    r"(?:\d{1,2}[./-])?(?:19|20)\d\d[ \t]*[-.][ \t]*(?:\d{1,2}[./-])?(?:19|20)\d\d")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_PAREN_YEAR_RE = re.compile(r"\([^()\n]*?(?<!\d)(?:19|20)\d\d(?!\d)[^()\n]*\)")
_CURRENCY_BEFORE_RE = re.compile(
    r"(?:\b(?:RM|Rp|IDR|SGD|USD|MYR|PHP|THB|VND|EUR|GBP|INR|AUD|HKD|CNY|JPY)|[$€£¥₹])[ \t]?$")
_EXPERIENCE_WORD_RE = re.compile(r"experience|employment|work history|career history|internship", re.I)
_LEAD_HEADING_LAST = frozenset(
    "experience employment history internship internships project projects".split())
_MEASURE_WORD_RE = re.compile(
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|sixty"
    r"|seventy|eighty|ninety|hundreds?|thousands?|millions?|billions?|dozens?|twice|doubled|tripled"
    r"|halved|one(?!\s+of\b))\b", re.I)
_NUMBER_TOKEN_RE = re.compile(
    r"(~?)(?:[$€£¥]|RM|S\$)?(\d[\d,]*(?:\.\d+)?(?:[-–]\d[\d,]*(?:\.\d+)?)?)(\+?)([A-Za-z]{0,3})(\+?)")
_CURRENCY_CODES = frozenset("RM SGD USD MYR IDR THB VND EUR GBP".split())
_PHONE_LABEL_RE = re.compile(r"\b(?:phone|tel|telephone|mobile|hp|whatsapp|contact|call)\b", re.I)
_UNIT_SUFFIXES = frozenset("x k m b ms s sec min mins h hr hrs gb mb tb kb rps qps tps fps".split())
PDF_METHODS = frozenset({"pypdf", "pdftotext-raw"})
SKIP_DATE = ("skip date: a PDF's text order follows its columns, not the page; "
             "lint the .md draft or .docx master")
SKIP_FIRST_BULLET = ("skip first-bullet: a PDF text layer carries no list markers; "
                     "lint the .md draft or .docx master")
SKIP_TITLE = ("skip title: a PDF's text order follows its columns, so the title may not be in the "
              "first lines; lint the .md draft or .docx master")
SKIP_NO_LEAD = ("skip first-bullet: no Experience, Employment, Internship or Projects heading "
                "found, so there is no lead bullet to check")
_LINT_BULLET_RE = re.compile(r"^\s*[-•*●▪◦‣]\s+")
_TITLE_SKIP = frozenset({"and", "of", "the"})


def _blank(m: re.Match) -> str:
    return " " * len(m.group())


def _phones(text: str) -> list[str]:
    """Phone-like runs of 7–15 digits.

    Year ranges ("2019 - 2021"), parenthesised years ("(2017 - 2021)") and
    amounts after a currency ("IDR 10.000.000") do not count.
    """
    cleaned = _DATE_RANGE_RE.sub(_blank, _PAREN_YEAR_RE.sub(_blank, text))
    out = []
    for m in _PHONE_RE.finditer(cleaned):
        s = m.group().strip()
        if (7 <= len(re.sub(r"\D", "", s)) <= 15
                and not _CURRENCY_BEFORE_RE.search(cleaned[max(0, m.start() - 5):m.start()])):
            out.append(s)
    return out


def _is_phone_line(line: str) -> bool:
    """A line that holds a phone number as contact text, not as a figure inside a sentence.

    A number counts when it starts like a phone ("+", "(" or "0"), or the line has a separator
    ("|", "·", "•", "@") or a label ("Phone", "Mobile"), or the line is short and no sentence
    (under 4 other words, no closing full stop).
    """
    for phone in _phones(line):
        rest = _EMAIL_RE.sub(" ", _URL_RE.sub(" ", line.replace(phone, " ")))
        words = re.findall(r"[^\W\d_]{2,}", rest)
        if (phone[:1] in "+(0" or re.search(r"[|·•@]", line) or _PHONE_LABEL_RE.search(line)
                or (len(words) < 4 and not line.rstrip().endswith("."))):
            return True
    return False


def _lead_heading(line: str) -> str | None:
    """"Experience" or "Projects" when `line` is a heading of that section, else None.

    A heading is a bullet-free line of at most 6 words, with no sentence
    punctuation or digit, that ends in experience, employment, history,
    internship(s) or project(s): "Work Experience", "Internships",
    "Experience & Projects". "User Experience Designer" is a job title.
    """
    text = line.strip().rstrip(":").strip()
    words = text.split()
    if (not 0 < len(words) <= 6 or _LINT_BULLET_RE.match(line) or re.search(r"[.!?;@\d]", text)
            or re.sub(r"[^a-z]", "", words[-1].lower()) not in _LEAD_HEADING_LAST):
        return None
    if _EXPERIENCE_WORD_RE.search(text):
        return "Experience"
    return "Projects" if re.search("project", text, re.I) else None


def _first_lead_bullet(lines: list[str]) -> tuple[str | None, str | None]:
    """(lead heading kind, text of the first bullet after it): the section that comes first."""
    for i, line in enumerate(lines):
        kind = _lead_heading(line)
        if kind:
            for later in lines[i + 1:]:
                m = _LINT_BULLET_RE.match(later)
                if m:
                    return kind, later[m.end():].strip()
            return kind, None
    return None, None


def _is_plural(word: str) -> bool:
    word = word.lower()
    return word.isalpha() and word.endswith("s") and not word.endswith("ss") and len(word) >= 4


def _has_measure(bullet: str) -> bool:
    """A count, size, duration, percentage or number word. An estimate written "~30" or "200+"
    is a measure. A version or a product name with digits (Laravel 11, x86, S3) and N+1 are
    not: a short bare number after a capitalised word counts only when a plural noun follows
    ("Handled 30 tickets")."""
    if _MEASURE_WORD_RE.search(bullet):
        return True
    tokens = [t.strip(",.;:()[]\"'") for t in bullet.split()]
    for i, tok in enumerate(tokens):
        if "%" in tok and re.search(r"\d", tok):
            return True
        m = _NUMBER_TOKEN_RE.fullmatch(tok)
        if not m:
            continue
        tilde, number, plus, suffix, plus_after = m.groups()
        if suffix:
            if suffix.lower() in _UNIT_SUFFIXES:
                return True
            continue
        if tilde or plus or plus_after:
            return True
        digits = re.sub(r"\D", "", number)
        prev = tokens[i - 1] if i else ""
        if _YEAR_RE.fullmatch(number) and prev.lower() in ("in", "since", "during", "until"):
            continue
        short = len(digits) <= 2 or re.fullmatch(r"\d+\.\d+(?:\.\d+)*", number)
        if (short and prev[:1].isupper() and prev not in _CURRENCY_CODES
                and not _is_plural(tokens[i + 1] if i + 1 < len(tokens) else "")):
            continue
        return True
    return False


def lint_six_second(text: str, target_title: str | None = None, method: str | None = None) -> list[str]:
    """The recruiter's-skim lint: "ok", "FAIL", "warn" or "skip" lines, "<level> <check>: <why>".

    Checks: contact (an email anywhere, and a 7+ digit phone as contact text in the
    first 15 lines, never in a bullet or a summary sentence, as literal text), date
    (a 19xx/20xx year in the first 15 lines), first-bullet (a measure in the first
    bullet of the Experience or Projects section, whichever heading comes first; a
    missing measure is a "warn" that says not to invent one, and a resume with
    neither section is a "skip"), length (at most 900 words, about two pages),
    ligatures (a "warn" naming each glyph in U+FB00-FB06, counted before any
    normalising) and, with `target_title`, title (every 3+ letter word of it, bar
    and/of/the, in the first 5 lines; "-" and space alike). With a PDF `method`
    ("pypdf", "pdftotext-raw") date, first-bullet and title are skipped: a PDF's text
    follows its columns and wraps its lines differently, it carries no list markers,
    and its phone may sit anywhere.
    """
    pdf = method in PDF_METHODS
    ligatures = Counter(_LIGATURE_RE.findall(text))   # counted before _fold turns them back into letters
    text = fold(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    findings = []

    # a PDF's text follows its columns, so its contact block can sit anywhere
    window = lines if pdf else lines[:TOP_LINES_DATE]
    has_email = bool(_EMAIL_RE.search(text))
    has_phone = any(_is_phone_line(ln) for ln in window if not _LINT_BULLET_RE.match(ln))
    if has_email and has_phone:
        findings.append("ok contact")
    else:
        missing = " or ".join(w for w, ok in (("email address", has_email),
                                                ("phone number (7+ digits)", has_phone)) if not ok)
        findings.append(f"FAIL contact: no {missing} as literal text")

    top = "\n".join(lines[:TOP_LINES_DATE])
    for pattern in (_EMAIL_RE, _URL_RE):
        top = pattern.sub(" ", top)
    for phone in _phones(top):
        top = top.replace(phone, " ")
    if pdf:
        findings.append(SKIP_DATE)
    elif _YEAR_RE.search(top):
        findings.append("ok date")
    else:
        findings.append(f"FAIL date: no year (19xx/20xx) in the first {TOP_LINES_DATE} lines")

    kind, bullet = _first_lead_bullet(lines)
    if pdf:
        findings.append(SKIP_FIRST_BULLET)
    elif kind is None:
        findings.append(SKIP_NO_LEAD)
    elif bullet is None:
        findings.append(f'FAIL first-bullet: no "- " or "• " bullet under the {kind} heading')
    elif _has_measure(bullet):
        findings.append("ok first-bullet")
    else:
        findings.append(f'warn first-bullet: no count, size, duration or before/after figure in '
                        f'"{_one_line(bullet)}" — a named scope ("three couriers") counts; if you '
                        "have none, keep the bullet and do not invent a figure")

    words = sum(1 for tok in text.split() if re.search(r"\w", tok))
    if words <= MAX_WORDS:
        findings.append(f"ok length: {words} words (limit {MAX_WORDS}, about 2 pages)")
    else:
        findings.append(f"FAIL length: {words} words, over the {MAX_WORDS}-word limit (about 2 pages)")

    if ligatures:
        found = ", ".join(f"{g} (U+{ord(g):04X}) ×{n}" for g, n in sorted(ligatures.items()))
        findings.append(f'warn ligatures: {found} in the text layer; a parser searching "filters" or "workflow" '
                        "will not match them. Rebuild the PDF with build_resume.py, or type plain letters in the source")

    if target_title is not None and pdf:
        findings.append(SKIP_TITLE)
    elif target_title is not None:
        wanted, seen = [], set()
        for w in re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", fold(target_title)):
            letters = sum(c.isalpha() for c in w)
            if letters >= 3 and w.lower() not in _TITLE_SKIP and w.lower() not in seen:
                seen.add(w.lower())
                wanted.append(w)
        head = "\n".join(lines[:TOP_LINES_TITLE])
        absent = [w for w in wanted
                  if not re.search(r"(?<!\w)" + re.escape(w).replace(r"\-", r"[-\s]") + r"(?!\w)",
                                   head, re.I)]
        if not wanted:
            findings.append(f'FAIL title: "{target_title}" has no word of 3+ letters to check')
        elif absent:
            quoted = ", ".join(f'"{w}"' for w in absent)
            findings.append(f"FAIL title: {quoted} not in the first {TOP_LINES_TITLE} lines")
        else:
            findings.append("ok title")
    return findings


# --- anti-slop scan ---------------------------------------------------------------------------

def get_slop_phrases(path=None) -> list[str]:
    """The phrase list, one per line; blank lines and # comments skipped."""
    raw = Path(path or SLOP_FILE).read_text(encoding="utf-8-sig")
    return [s for s in (line.strip() for line in raw.splitlines()) if s and not s.startswith("#")]


def _phrase_regex(phrase: str) -> re.Pattern:
    p = fold(phrase).strip()
    body = r"\s+".join(re.escape(w) for w in p.split()).replace(r"\-", r"[-\s]")
    left = r"(?<![^\W\d_])" if p[:1].isalpha() else ""
    right = r"(?![^\W\d_])" if p[-1:].isalpha() else ""
    return re.compile(left + body + right, re.I)


def slop_scan(text: str, phrases=None) -> list[tuple[str, int]]:
    """[(phrase, count)] for every banned phrase in `text`, most frequent first.

    Overlapping hits count once, for the longest phrase ("dynamic team
    player" is not also a "team player"); ties keep the list's order.
    """
    if phrases is None:
        phrases = get_slop_phrases()
    folded = fold(text)
    order = {}
    spans = []
    for phrase in (p.strip() for p in phrases):
        if phrase and phrase not in order:
            order[phrase] = len(order)
            spans += [(m.start(), m.end(), phrase) for m in _phrase_regex(phrase).finditer(folded)]
    spans.sort(key=lambda sp: (sp[0] - sp[1], sp[0]))          # longest first, then leftmost
    taken, counts = [], {}
    for start, end, phrase in spans:
        if not any(start < t_end and t_start < end for t_start, t_end in taken):
            taken.append((start, end))
            counts[phrase] = counts.get(phrase, 0) + 1
    return sorted(counts.items(), key=lambda hit: (-hit[1], order[hit[0]]))


# --- report -------------------------------------------------------------------------------

def _coverage_lines(label: str, cov: dict) -> list[str]:
    total = len(cov["present"]) + len(cov["missing"])
    if not total:
        return [f'**{label}:** none found in the posting; pass --keywords "a,b" '
                "(the jd-match mirror list)"]
    line = f"**{label}:** {len(cov['present'])}/{total} present"
    if cov["missing"]:
        line += " — missing: " + ", ".join(cov["missing"])
    return [line] + (["present: " + ", ".join(cov["present"])] if cov["present"] else [])


def render_report(result: dict) -> str:
    out = [f"**Method:** {result['method']} ({result['file']})"]
    if result["empty"]:
        out.append("**Text layer:** empty, so an ATS would read nothing (image-only or flattened file)")
    if "keywords" in result:
        kw = result["keywords"]
        if "must_have" in kw:
            out += _coverage_lines("Keywords (must-have)", kw["must_have"])
            out += _coverage_lines("Keywords (nice-to-have)", kw["nice_to_have"])
        else:
            out += _coverage_lines("Keywords", kw)
    if "lint" in result:
        out.append("**Lint:**")
        out += result["lint"]
    if "slop" in result:
        if result["slop"]:
            out.append("**Slop:**")
            out += [f"{hit['phrase']} ×{hit['count']}" for hit in result["slop"]]
        else:
            out.append("**Slop:** none found")
    if "text" in result:
        out += ["**Text layer:**", "```text", result["text"].rstrip("\n"), "```"]
    return "\n".join(out)


def _fail(msg: str) -> int:
    print(f"ats_check.py: {msg}", file=sys.stderr)
    return 2


def main(argv=None) -> int:
    use_utf8_output()
    ap = argparse.ArgumentParser(prog="ats_check.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path, help="the built .docx/.pdf, or a .md/.txt draft")
    source = ap.add_mutually_exclusive_group()
    source.add_argument("--posting", type=Path, help="saved posting, e.g. postings/<slug>.md")
    source.add_argument("--keywords", help='comma-separated keywords, e.g. "Go,PostgreSQL,gRPC"')
    ap.add_argument("--lint", action="store_true", help="6-second lint")
    ap.add_argument("--target-title", help="target role title for the lint's title check")
    ap.add_argument("--slop", action="store_true", help="banned-phrase scan")
    ap.add_argument("--text", action="store_true", help="print the extracted text too")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    a = ap.parse_args(argv)

    keywords, groups = None, None
    if a.keywords is not None:
        keywords = [k.strip() for k in re.split(r"[,;\n]", a.keywords) if k.strip()]
        if not keywords:
            return _fail("--keywords is empty: pass a comma-separated list")
    elif a.posting is not None:
        try:
            a.posting = resolve_input(a.posting)
            groups = extract_keyword_groups(a.posting.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError as e:
            return _fail(f"cannot read the posting {a.posting}: {e.strerror or e}")
        keywords = groups["must"] + groups["nice"]
    phrases = None
    if a.slop:
        try:
            phrases = get_slop_phrases()
        except OSError as e:
            return _fail(f"cannot read the phrase list {SLOP_FILE}: {e.strerror or e}")
        except UnicodeDecodeError:
            return _fail(f"cannot read the phrase list {SLOP_FILE}: it is not UTF-8 text")

    try:
        a.file = resolve_input(a.file)
        text, method = extract_text(a.file)
    except OSError as e:
        return _fail(f"cannot read {a.file}: {e.strerror or e}")
    except ValueError as e:
        return _fail(f"{a.file}: {e}")
    if method == "unavailable":
        print(FALLBACK_LINE)
        return 2

    lint = a.lint or a.target_title is not None
    result = {"file": str(a.file), "method": method, "empty": not text.strip()}
    if keywords is not None:
        result["keywords"] = keyword_coverage(text, keywords)
        if groups and groups["nice"]:
            result["keywords"]["must_have"] = keyword_coverage(text, groups["must"])
            result["keywords"]["nice_to_have"] = keyword_coverage(text, groups["nice"])
    if lint:
        result["lint"] = lint_six_second(text, target_title=a.target_title or None, method=method)
    if phrases is not None:
        result["slop"] = [{"phrase": p, "count": n} for p, n in slop_scan(text, phrases)]
    if a.text or not (keywords is not None or lint or phrases is not None):
        result["text"] = text
    print(json.dumps(result, indent=2, ensure_ascii=False) if a.json else render_report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
