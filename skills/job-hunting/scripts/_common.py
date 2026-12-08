#!/usr/bin/env python3
from __future__ import annotations

import datetime
import errno
import html as html_mod
import http.client
import importlib
import io
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from urllib.parse import urlparse

UA = "job-hunter-skill/6.0 (+https://github.com/cincaoais/job-hunter)"


def use_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def write_text_atomic(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


_REPO_ROOT = Path(__file__).resolve().parents[3]
SESSION_ID_RE = re.compile(r"[A-Za-z0-9_-]+")


def main_checkout_root() -> Path | None:
    root = _REPO_ROOT
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--path-format=absolute",
             "--show-toplevel", "--git-common-dir"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
    except OSError:
        return None
    if r.returncode != 0 or not r.stdout:
        return None
    lines = [line.strip() for line in r.stdout.splitlines() if line.strip()]
    if len(lines) != 2:
        return None
    try:
        if not os.path.samefile(Path(lines[0]), root):
            return None
    except OSError:
        return None
    return Path(lines[1]).resolve().parent


def people_root() -> Path | None:
    checkout = main_checkout_root()
    if checkout is None:
        return None
    people = checkout / "people"
    return people if people.is_dir() else None


def person_dir(slug: str, root: Path | None = None) -> Path | None:
    if not slug or slug != slugify(slug):
        return None
    root = people_root() if root is None else root
    if root is None:
        return None
    return root / slug


def session_binding_path(session_id: str, root: Path | None = None) -> Path | None:
    if not SESSION_ID_RE.fullmatch(session_id):
        return None
    root = people_root() if root is None else root
    if root is None:
        return None
    return root / ".sessions" / session_id


def read_binding(binding: Path | None) -> str:
    if binding is None or not binding.is_file():
        return ""
    try:
        lines = binding.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return ""
    return lines[0].strip() if lines else ""


def list_people(root: Path | None = None) -> list[str]:
    root = people_root() if root is None else root
    if root is None or not root.is_dir():
        return []
    return sorted(
        p.name for p in root.iterdir()
        if p.is_dir() and not p.name.startswith(".") and p.name == slugify(p.name)
    )


def workspace_dir() -> Path:
    env = os.environ.get("JOB_HUNT_DIR")
    if env:
        return Path(env).expanduser()
    root = people_root()
    if root is not None:
        slug = os.environ.get("JH_PERSON") or ""
        if not slug:
            slug = read_binding(session_binding_path(os.environ.get("CLAUDE_CODE_SESSION_ID", ""), root=root))
        folder = person_dir(slug, root=root) if slug else None
        if folder is not None and folder.is_dir():
            return folder
        people = list_people(root)
        if slug:
            print(f"unknown person: {slug}", file=sys.stderr)
        print("people: " + (", ".join(people) if people else "(none)"), file=sys.stderr)
        print("no person selected: ask who this session is for", file=sys.stderr)
        raise SystemExit(2)
    local = Path.cwd() / "job-hunt"
    if local.exists():
        return local
    return Path.home() / "job-hunt"


def resolve_input(path) -> Path:
    path = Path(path)
    if path.is_absolute() or path.exists():
        return path
    in_workspace = workspace_dir() / path
    if in_workspace.exists():
        return in_workspace
    raise FileNotFoundError(errno.ENOENT, f"not found (looked in {Path.cwd() / path} and {in_workspace})", str(path))


def slugify(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = "".join(ch if unicodedata.category(ch)[0] in "LNM" else "-" for ch in s)
    return re.sub(r"-+", "-", s).strip("-")


def interview_slug(company: str, role: str) -> str:
    return slugify(f"{company} {role}") or "interview"


def optional_import(name: str):
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


_last_call: dict[str, float] = {}


def _rate_limit(url: str) -> None:
    host = urlparse(url).netloc
    now = time.monotonic()
    last = _last_call.get(host, 0.0)
    wait = 1.0 - (now - last)
    if wait > 0:
        time.sleep(wait)
    _last_call[host] = time.monotonic()


def _ssl_context() -> ssl.SSLContext:
    certifi = optional_import("certifi")
    if certifi is not None:
        return ssl.create_default_context(cafile=certifi.where())
    return ssl.create_default_context()


def _send(req, timeout: int) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        return 0, str(e).encode()
    except http.client.HTTPException as e:
        return 0, f"{e.__class__.__name__}: {e}".encode()
    except OSError as e:
        # timeouts and dropped connections during getresponse()/read()
        return 0, f"{e.__class__.__name__}: {e}".encode()


def http_get(url, headers=None, timeout=20) -> tuple[int, bytes]:
    _rate_limit(url)
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    return _send(urllib.request.Request(url, headers=hdrs), timeout)


def http_post_json(url, payload, headers=None, timeout=20) -> tuple[int, bytes]:
    _rate_limit(url)
    hdrs = {"User-Agent": UA, "Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    data = json.dumps(payload).encode("utf-8")
    return _send(urllib.request.Request(url, data=data, headers=hdrs, method="POST"), timeout)


def default_fetch(url, headers=None, method="GET", payload=None) -> tuple[int, bytes]:
    if method.upper() == "POST":
        return http_post_json(url, payload or {}, headers=headers)
    return http_get(url, headers=headers)


_DROP_RE = re.compile(r"<(script|style)\b.*?</\1\s*>", re.S | re.I)
_LI_RE = re.compile(r"<\s*li[^>]*>\s*", re.I)
_BREAK_RE = re.compile(
    r"<\s*br\s*/?>"
    r"|<\s*/\s*(?:p|div|li|ul|ol|tr|table|section|blockquote|h[1-6])\s*>"
    r"|<\s*(?:p|h[1-6])[^>]*>",
    re.I,
)
_TAG_RE = re.compile(r"<[^>]*>")


def html_to_text(html: str) -> str:
    if not html:
        return ""
    s = _DROP_RE.sub("", html)
    s = _LI_RE.sub("\n- ", s)
    s = _BREAK_RE.sub("\n", s)
    s = _TAG_RE.sub("", s)
    s = html_mod.unescape(s)
    s = s.replace(" ", " ").replace("\r\n", "\n").replace("\r", "\n")
    s = "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in s.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", s).strip()


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise ValueError(f"not a readable .docx: {e}") from None
    lines = []
    for p in root.iter(f"{_W}p"):
        parts = []
        for run in p.iter(f"{_W}r"):
            for el in run:
                if el.tag == f"{_W}t":
                    parts.append(el.text or "")
                elif el.tag == f"{_W}tab":
                    parts.append("\t")
                elif el.tag in (f"{_W}br", f"{_W}cr"):
                    parts.append("\n")
        text = "".join(parts)
        if p.find(f"{_W}pPr/{_W}numPr") is not None:
            text = "- " + text
        lines.append(text)
    return "\n".join(lines)


_FIRST_INTS_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)([kK]\b)?")


def first_two_ints(label: str) -> tuple[int | None, int | None]:
    found = _FIRST_INTS_RE.findall(label or "")
    nums = [round(float(raw.replace(",", "")) * (1000 if suffix else 1)) for raw, suffix in found]
    if not nums:
        return None, None
    if len(nums) == 1:
        return nums[0], nums[0]
    if found[1][1] and not found[0][1] and nums[0] * 1000 <= nums[1]:
        nums[0] *= 1000
    return nums[0], nums[1]


_YEARLY_RE = re.compile(
    r"per\s*(?:year|annum)|annually|annual|yearly|/\s*yr|\bp\.?\s?a\.?\b")
_HOURLY_RE = re.compile(r"per\s*hour|hourly|/\s*hr")
_DAILY_RE = re.compile(r"per\s*day|daily")
_WEEKLY_RE = re.compile(r"per\s*week|weekly")


def to_monthly(low: int | None, high: int | None,
               label: str) -> tuple[int | None, int | None]:
    text = (label or "").lower()
    if _YEARLY_RE.search(text):
        factor = 1 / 12
    elif _HOURLY_RE.search(text):
        factor = 173
    elif _DAILY_RE.search(text):
        factor = 22
    elif _WEEKLY_RE.search(text):
        factor = 52 / 12
    else:
        return low, high
    return (None if low is None else round(low * factor),
            None if high is None else round(high * factor))


def loads_or_empty(raw: bytes | str):
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return {}


def dict_at(container, *keys) -> dict:
    current = container
    for key in keys:
        if not isinstance(current, dict):
            return {}
        current = current.get(key)
    return current if isinstance(current, dict) else {}


def rows_of(container, key: str) -> list:
    if not isinstance(container, dict):
        return []
    rows = container.get(key)
    return rows if isinstance(rows, list) else []


JOB_KEYS = (
    "id", "source", "title", "company", "location", "mode",
    "salary_min", "salary_max", "currency", "salary_label",
    "posted", "url", "teaser", "applicants", "country", "skills",
)
DETAIL_KEYS = ("description_md", "title", "company", "url", "screening_questions",
               "location", "salary_label", "posted")


def job_record(source: str, country: str, **fields) -> dict:
    rec = dict.fromkeys(JOB_KEYS, "")
    rec.update(source=source, country=country, salary_min=None, salary_max=None, applicants=None,
               skills=[])
    unknown = sorted(set(fields) - set(JOB_KEYS))
    if unknown:
        raise KeyError(f"unknown job fields: {unknown}")
    rec.update(fields)
    return rec


def detail_record(**fields) -> dict:
    rec = dict.fromkeys(DETAIL_KEYS, "")
    rec["screening_questions"] = []
    unknown = sorted(set(fields) - set(DETAIL_KEYS))
    if unknown:
        raise KeyError(f"unknown detail fields: {unknown}")
    rec.update(fields)
    return rec


def finish_detail(got: dict) -> dict | None:
    return got if got["description_md"] or got["title"] else None


_SEP_RE = re.compile(r"^\|?\s*:?-{3,}")


def _is_separator_line(line: str) -> bool:
    s = line.strip()
    if not s or not _SEP_RE.match(s):
        return False
    return all(ch in "|-: \t" for ch in s)


_UNESCAPED_PIPE_RE = re.compile(r"(?<!\\)\|")


def _split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [cell.strip().replace("\\|", "|") for cell in _UNESCAPED_PIPE_RE.split(s)]


def _section_bounds(lines: list[str], heading: str | None):
    if heading is None:
        return 0, len(lines)
    for i, line in enumerate(lines):
        if line.strip() == heading:
            start = i + 1
            break
    else:
        return None
    end = len(lines)
    for j in range(start, len(lines)):
        if lines[j].lstrip().startswith("#"):
            end = j
            break
    return start, end


def _find_table(lines: list[str], heading: str | None):
    bounds = _section_bounds(lines, heading)
    if bounds is None:
        return None
    start_search, limit = bounds
    for i in range(start_search, limit - 1):
        if lines[i].lstrip().startswith("|") and _is_separator_line(lines[i + 1]):
            j = i + 2
            while j < limit and lines[j].lstrip().startswith("|"):
                j += 1
            return i, j - 1
    return None


def read_table(md: str, heading: str | None = None) -> tuple[list[str], list[dict]]:
    lines = md.splitlines()
    found = _find_table(lines, heading)
    if not found:
        return [], []
    start, end = found
    columns = _split_row(lines[start])
    rows = []
    for line in lines[start + 2 : end + 1]:
        cells = _split_row(line)
        if columns and len(cells) > len(columns):
            cells = cells[: len(columns) - 1] + [" | ".join(cells[len(columns) - 1 :])]
        rows.append({col: (cells[idx] if idx < len(cells) else "") for idx, col in enumerate(columns)})
    return columns, rows


def _render_table(columns: list[str], rows: list[dict]) -> list[str]:
    def esc(v) -> str:
        # read_table splits with str.splitlines(), so every line break it knows (CR, U+2028, NEL, ...)
        # must become a space here, or the rest of the cell starts a new line and ends the table.
        return " ".join(str(v).replace("|", "\\|").splitlines())

    lines = ["| " + " | ".join(columns) + " |", "|" + "|".join(["---"] * len(columns)) + "|"]
    for row in rows:
        cells = [esc(row.get(col, "")) for col in columns]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def write_table(md: str, columns: list[str], rows: list[dict], heading: str | None = None) -> str:
    lines = md.splitlines()
    found = _find_table(lines, heading)
    table_lines = _render_table(columns, rows)
    if found:
        start, end = found
        new_lines = lines[:start] + table_lines + lines[end + 1 :]
        out = "\n".join(new_lines)
        if md.endswith("\n"):
            out += "\n"
        return out

    bounds = _section_bounds(lines, heading) if heading is not None else None
    if heading is not None and bounds is not None:
        start, limit = bounds
        section = lines[start:limit]
        while section and section[-1].strip() == "":
            section.pop()
        new_section = section + [""] + table_lines
        new_lines = lines[:start] + new_section
        tail = lines[limit:]
        new_lines += ([""] + tail) if tail else tail
        out = "\n".join(new_lines)
        if md.endswith("\n"):
            out += "\n"
        return out

    block = ([f"## {heading}", ""] if heading is not None else []) + table_lines
    out = md.rstrip("\n")
    if out:
        out += "\n\n"
    return out + "\n".join(block) + "\n"


_SQUARE_NOTE_RE = re.compile(r"\[[^\]]*\]|\[[^\],;|\n]*")
_ROUND_NOTE_RE = re.compile(r"\([^()]*\)|\([^(),;|\n]*")


def drop_notes(value: str) -> str:
    return _ROUND_NOTE_RE.sub("", _SQUARE_NOTE_RE.sub("", value or ""))


def title_variants(value: str) -> list[str]:
    parts = (p.strip().strip('"').strip("'").strip() for p in re.split(r"[,;]", drop_notes(value)))
    return [p for p in parts if p]


SENIORITY_LEVELS = (
    ("intern", ("intern", "internship", "trainee")),
    ("junior", ("junior", "jr", "graduate", "entry level", "entry-level")),
    ("mid", ("mid", "mid-level", "intermediate")),
    ("senior", ("senior", "sr")),
    ("lead", ("lead", "staff", "principal", "architect")),
    ("head", ("head", "manager", "director")),
)

ON_ROLE, NEIGHBOUR, OFF_ROLE = "on-role", "neighbour", "off-role"
_TOKEN_RE = re.compile(r"[a-z0-9+#]+")
GLUED_NEW_RE = re.compile(r"(?<=[a-z])New$")
_STEM_SUFFIXES = ("ments", "ment", "ings", "ing", "ers", "er", "ors", "or", "es", "s")
_LEVEL_WORDS = frozenset(w for _, entries in SENIORITY_LEVELS
                         for entry in entries for w in re.findall(r"[a-z]+", entry))
MIN_STEM = 4


def _stem(word: str) -> str:
    changed = True
    while changed:
        changed = False
        for suffix in _STEM_SUFFIXES:
            if word.endswith(suffix) and len(word) - len(suffix) >= MIN_STEM:
                word, changed = word[:-len(suffix)], True
                break
    return word


def _is_level(word: str) -> bool:
    return word in _LEVEL_WORDS or word.rstrip("s") in _LEVEL_WORDS


class RoleMatcher:

    def __init__(self, keywords: list[str]):
        self.keywords: list[tuple[set[str], set[str]]] = []
        for keyword in keywords:
            words = _TOKEN_RE.findall(keyword.lower())
            kept = [w for i, w in enumerate(words) if i == len(words) - 1 or not _is_level(w)]
            stems = list(dict.fromkeys(_stem(w) for w in kept))
            if stems:
                self.keywords.append((set(stems), set(stems[:-1] if len(stems) > 1 else stems)))

    def tier(self, title: str) -> str:
        stems = {_stem(w) for w in _TOKEN_RE.findall(GLUED_NEW_RE.sub("", title or "").lower())}
        if any(words <= stems for words, _ in self.keywords):
            return ON_ROLE
        if any(distinctive & stems for _, distinctive in self.keywords):
            return NEIGHBOUR
        return OFF_ROLE


def today() -> str:
    return datetime.date.today().isoformat()


_FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def parse_frontmatter(text: str) -> dict:
    match = _FRONTMATTER_RE.match(text.replace("\r\n", "\n"))
    fields = {}
    for line in match.group(1).splitlines() if match else []:
        key, sep, value = line.partition(":")
        if not sep:
            continue
        value = value.strip()
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        fields[key.strip()] = value
    return fields
