#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (  # noqa: E402
    _FRONTMATTER_RE,
    interview_slug,
    parse_frontmatter,
    read_table,
    slugify,
    today as today_iso,
    use_utf8_output,
    workspace_dir,
    write_table,
    write_text_atomic,
)
import apply_platforms as platforms  # noqa: E402
import tracker  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent

STATES = (
    "prepared",
    "handed_over",
    "filling",
    "asking",
    "ready",
    "submitting",
    "submitted",
    "sent",
    "unconfirmed",
    "stopped",
)

TRANSITIONS = {
    "prepared": frozenset({"handed_over", "filling", "stopped"}),
    "filling": frozenset({"asking", "ready", "stopped"}),
    "asking": frozenset({"filling", "stopped"}),
    "ready": frozenset({"handed_over", "submitting", "stopped"}),
    "handed_over": frozenset({"sent", "stopped"}),
    "submitting": frozenset({"submitted", "stopped"}),
    "submitted": frozenset({"sent", "unconfirmed"}),
    "sent": frozenset(),
    "unconfirmed": frozenset(),
    "stopped": frozenset(),
}

PACKET_COLUMNS = ["#", "Question as the form shows it", "Field type", "Answer", "Source", "Status"]
VALID_STATUSES = frozenset({"ready", "needs-input", "standing", "person-only"})

STANDING_ROWS = (
    ("Privacy and terms consent boxes", "checkbox", ("privacy", "consent")),
    ("Demographic and self-identification questions", "select", ("demographic", "self-identification")),
    ("Did AI help with this application?", "yes-no", ("did ai help", "ai help")),
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FIELD_RE = re.compile(r"^\s*[-*]\s*\*\*(?P<label>[^*]+?)\*\*\s*:?\s*(?P<value>.*)$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{5,}\d")
_POSTING_NOTE_RE = re.compile(r"\bPosting:\s*([^\s;]+)", re.I)
_BOARD_ACCEPT_RE = re.compile(r"([a-z0-9_-]+)\s*\((\d{4}-\d{2}-\d{2})\)", re.I)
_PERSON_ONLY_RE = re.compile(
    r"\b(password|one-time code|otp|captcha|nric|ic number|identity number|passport number|e-signature)\b",
    re.I,
)


def _fail(msg: str) -> int:
    print(msg)
    return 2


def _parse_date(value: str | None) -> datetime.date | None:
    v = (value or "").strip()
    if not _DATE_RE.match(v):
        return None
    try:
        return datetime.date.fromisoformat(v)
    except ValueError:
        return None


def _is_placeholder(value: str | None) -> bool:
    v = (value or "").strip()
    return (
        not v
        or (v.startswith("(") and v.endswith(")"))
        or v.lower() in {"tbd", "n/a", "none", "-", "—"}
    )


def _norm_label(label: str) -> str:
    return re.sub(r"\s+", " ", label.strip().rstrip(":?").strip().lower())


def _is_same(a: str | None, b: str | None) -> bool:
    return " ".join((a or "").lower().split()) == " ".join((b or "").lower().split())


def _match_rows(rows: list[dict], field: str, value: str) -> list[dict]:
    needle = " ".join((value or "").lower().split())
    exact = [r for r in rows if _is_same(r.get(field), value)]
    if exact:
        return exact
    return [r for r in rows if needle and needle in " ".join((r.get(field) or "").lower().split())]


def _find_pipeline_row(ws: Path, company: str, role: str | None) -> tuple[dict | None, str | None]:
    _, rows = read_table((ws / "pipeline.md").read_text(encoding="utf-8"))
    found = _match_rows(rows, "Company", company)
    if role:
        found = _match_rows(found, "Role", role)
    if not found:
        role_msg = f" and role {role!r}" if role else ""
        return None, f"no pipeline row for company {company!r}{role_msg} — run tracker.py add first"
    if len(found) > 1:
        options = "; ".join(f"{r.get('Company', '')} — {r.get('Role', '')}" for r in found)
        return None, f"multiple pipeline rows match {company!r} ({options}) — pass --role"
    return found[0], None


def _resolve_slug_and_row(ws: Path, company: str, role: str | None) -> tuple[str | None, str, str, dict | None, str | None]:
    if (ws / "pipeline.md").is_file():
        _, rows = read_table((ws / "pipeline.md").read_text(encoding="utf-8"))
        found = _match_rows(rows, "Company", company)
        if role:
            found = _match_rows(found, "Role", role)
        if len(found) > 1:
            options = "; ".join(f"{r.get('Company', '')} — {r.get('Role', '')}" for r in found)
            return None, "", "", None, f"multiple pipeline rows match {company!r} ({options}) — pass --role"
        if len(found) == 1:
            row = found[0]
            c_name = (row.get("Company") or "").strip()
            r_name = (row.get("Role") or "").strip()
            if not slugify(f"{c_name} {r_name}"):
                return None, c_name, r_name, row, f"company and role {c_name!r} / {r_name!r} produce an empty slug"
            return interview_slug(c_name, r_name), c_name, r_name, row, None
    c_name = company.strip()
    r_name = (role or "").strip()
    if not slugify(f"{c_name} {r_name}"):
        return None, c_name, r_name, None, f"company and role {c_name!r} / {r_name!r} produce an empty slug"
    slug = interview_slug(c_name, r_name)
    if (ws / "applications" / slug).is_dir():
        return slug, c_name, r_name, None, None
    role_msg = f" and role {role!r}" if role else ""
    return None, c_name, r_name, None, f"no application attempt found for {company!r}{role_msg}"


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _safe_rel_path(ws: Path, rel: str) -> Path | None:
    p = Path(rel)
    if p.is_absolute():
        return None
    ws_resolved = ws.resolve()
    try:
        candidate = (ws_resolved / p).resolve()
    except OSError:
        return None
    if not candidate.is_relative_to(ws_resolved):
        return None
    return candidate


def _is_under_postings(ws: Path, path: Path) -> bool:
    try:
        return path.resolve().is_relative_to((ws / "postings").resolve())
    except OSError:
        return False


def _extract_sections(md: str) -> dict[str, str]:
    lines = md.replace("\r\n", "\n").splitlines()
    sections: dict[str, str] = {}
    current_heading: str | None = None
    buf: list[str] = []
    for line in lines:
        m = re.match(r"^(#{1,2})\s+(.*?)\s*$", line)
        if m:
            if current_heading is not None:
                sections[current_heading] = "\n".join(buf)
            if len(m.group(1)) == 2:
                current_heading = m.group(2).strip()
                buf = []
            else:
                current_heading = None
                buf = []
        elif current_heading is not None:
            buf.append(line)
    if current_heading is not None:
        sections[current_heading] = "\n".join(buf)
    return sections


def _profile_section_numbers(profile_md: str) -> set[str]:
    nums: set[str] = set()
    for heading in _extract_sections(profile_md):
        m = re.match(r"^(\d+)(?:\.|\b)", heading)
        if m:
            nums.add(m.group(1))
    return nums


def _profile_section_body(profile_md: str, number: str) -> str:
    for heading, body in _extract_sections(profile_md).items():
        if re.match(rf"^{re.escape(number)}(?:\.|\b)", heading):
            return body
    return ""


def _profile_fields(section_body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in section_body.splitlines():
        m = _FIELD_RE.match(line)
        if m:
            fields[_norm_label(m.group("label"))] = m.group("value").strip()
    return fields


def _extract_contact(profile_md: str) -> tuple[str, str, str]:
    s1 = _profile_section_body(profile_md, "1")
    fields = _profile_fields(s1)
    name = fields.get("name", "")
    if _is_placeholder(name):
        name = ""
    email = fields.get("email", "")
    if _is_placeholder(email):
        email = ""
    phone = fields.get("phone", "")
    if _is_placeholder(phone):
        phone = ""
    contact = ""
    for key, val in fields.items():
        if key == "contact" or key.startswith("contact ("):
            contact = val
            break
    if contact and not _is_placeholder(contact):
        if not email:
            em = _EMAIL_RE.search(contact)
            if em:
                email = em.group(0)
        if not phone:
            cleaned = _EMAIL_RE.sub(" ", contact)
            pm = _PHONE_RE.search(cleaned)
            if pm:
                phone = pm.group(0).strip(" ,;|")
    return name, email, phone


def _weekly_cap(profile_md: str) -> int | None:
    s8 = _profile_section_body(profile_md, "8")
    fields = _profile_fields(s8)
    raw = fields.get("weekly application cap", "")
    if not raw or _is_placeholder(raw):
        return None
    m = re.search(r"\d+", raw)
    return int(m.group(0)) if m else None


def _applied_this_iso_week(ws: Path, day: datetime.date) -> int:
    _, rows = read_table((ws / "pipeline.md").read_text(encoding="utf-8"))
    target_week = day.isocalendar()[:2]
    count = 0
    for row in rows:
        applied = _parse_date(row.get("Applied"))
        if applied is not None and applied.isocalendar()[:2] == target_week:
            count += 1
    return count


def _allowed_profile_modes(profile_md: str) -> set[str]:
    s3 = _profile_section_body(profile_md, "3")
    fields = _profile_fields(s3)
    raw = fields.get("apply modes allowed", "")
    modes = {"manual"}
    if not raw or _is_placeholder(raw):
        return modes
    for tok in re.findall(r"\b(manual|fill|auto)\b", raw.lower()):
        modes.add(tok)
    return modes


def _accepted_boards(profile_md: str) -> dict[str, datetime.date]:
    s3 = _profile_section_body(profile_md, "3")
    fields = _profile_fields(s3)
    raw = fields.get("boards accepted despite their terms", "")
    accepted: dict[str, datetime.date] = {}
    if not raw or _is_placeholder(raw):
        return accepted
    for board, date_str in _BOARD_ACCEPT_RE.findall(raw):
        parsed = _parse_date(date_str)
        if parsed is not None:
            key = board.lower()
            if key not in accepted or parsed > accepted[key]:
                accepted[key] = parsed
    return accepted


def _find_posting(ws: Path, row: dict, slug: str) -> Path | None:
    notes = row.get("Notes") or ""
    m = _POSTING_NOTE_RE.search(notes)
    if m:
        raw = m.group(1).strip()
        candidate = _safe_rel_path(ws, raw)
        if candidate is not None and candidate.is_file():
            return candidate
        in_postings = _safe_rel_path(ws, str(Path("postings") / raw))
        if in_postings is not None and in_postings.is_file():
            return in_postings
    fallback = ws / "postings" / f"{slug}.md"
    return fallback if fallback.is_file() else None


def _parse_screening_questions(posting_text: str) -> list[str]:
    match = _FRONTMATTER_RE.match(posting_text.replace("\r\n", "\n"))
    if not match:
        return []
    lines = match.group(1).splitlines()
    questions: list[str] = []
    in_list = False
    for line in lines:
        if in_list:
            if re.match(r"^\s+-\s+", line):
                item = re.sub(r"^\s+-\s+", "", line).strip()
                if item.startswith('"'):
                    try:
                        item = json.loads(item)
                    except ValueError:
                        item = item.strip('"')
                elif item.startswith("'") and item.endswith("'") and len(item) >= 2:
                    item = item[1:-1]
                if str(item).strip():
                    questions.append(str(item).strip())
                continue
            if line.strip() == "":
                continue
            in_list = False
        if line.startswith("screening_questions:"):
            rest = line.partition(":")[2].strip()
            if rest == "[]" or rest == "":
                in_list = rest == ""
            elif rest.startswith("[") and rest.endswith("]"):
                try:
                    parsed = json.loads(rest)
                    if isinstance(parsed, list):
                        questions.extend(str(x).strip() for x in parsed if str(x).strip())
                except ValueError:
                    pass
    return questions


def _posting_target(posting_text: str) -> str:
    fm = parse_frontmatter(posting_text)
    for key in ("apply_url", "url", "email"):
        val = str(fm.get(key) or "").strip()
        if val and not _is_placeholder(val):
            if platforms._is_email(val) or "://" in val or "." in val:
                return val
    body = posting_text.split("\n---", 1)[-1] if "\n---" in posting_text else posting_text
    m = _EMAIL_RE.search(body)
    return m.group(0) if m else ""


def _find_resume_build(ws: Path, row: dict) -> Path | None:
    raw = (row.get("Resume") or "").strip()
    if not raw or _is_placeholder(raw):
        return None
    p = Path(raw)
    if p.is_absolute():
        return None
    rel = Path(*p.parts[1:]) if p.parts and p.parts[0] == "resumes" else p
    base = _safe_rel_path(ws, str(Path("resumes") / rel))
    if base is None:
        return None
    if base.suffix.lower() in (".docx", ".pdf"):
        candidates = [base]
    else:
        candidates = [base.with_suffix(".docx"), base.with_suffix(".pdf")]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _find_letter(ws: Path, slug: str) -> Path | None:
    letters_dir = ws / "letters"
    if not letters_dir.is_dir():
        return None
    matches = sorted(
        p
        for p in letters_dir.iterdir()
        if p.is_file() and (p.stem == slug or p.stem.startswith(f"{slug}-"))
    )
    if not matches:
        return None
    for ext in (".md", ".docx", ".pdf"):
        for p in matches:
            if p.suffix.lower() == ext:
                return p
    return matches[0]


def _extract_answers_section_value(heading: str, body: str) -> str:
    cols, rows = read_table(body)
    if cols and rows:
        low_heading = heading.lower()
        if "salary" in low_heading:
            for r in rows:
                single = (r.get("Single number") or "").strip()
                rng = (r.get("Range") or "").strip()
                if single and not _is_placeholder(single):
                    return single
                if rng and not _is_placeholder(rng):
                    return rng
        elif "work authorization" in low_heading:
            parts = []
            for r in rows:
                country = (r.get("Country") or "").strip()
                status = (r.get("Status") or "").strip()
                if status and not _is_placeholder(status):
                    parts.append(f"{country}: {status}" if country and not _is_placeholder(country) else status)
            if parts:
                return "; ".join(parts)
        else:
            for r in rows:
                vals = [v.strip() for v in r.values() if v and not _is_placeholder(v)]
                if vals:
                    return " | ".join(vals)
        return ""
    lines = []
    for raw_line in body.splitlines():
        s = raw_line.strip()
        if not s or s.startswith(">"):
            continue
        if s.startswith(("- ", "* ")):
            s = s[2:].strip()
        elif s in ("-", "*"):
            continue
        if not _is_placeholder(s):
            lines.append(s)
    return "; ".join(lines)


def _match_answers_heading(question: str, answers_sections: dict[str, str]) -> tuple[str, str] | None:
    q = _norm_label(question)
    by_lower = {k.lower(): (k, v) for k, v in answers_sections.items()}
    if q in by_lower:
        k, v = by_lower[q]
        if k.lower() not in {"standing form answers", "star stories", "project walk-throughs", "essay prompts", "references"}:
            return k, v
    hints = (
        (("expected salary", "salary expectation", "salary"), "expected salary"),
        (("notice period", "earliest start", "start date"), "notice period"),
        (("work authorization", "work authorisation", "legally authorised", "legally authorized", "visa", "sponsorship"), "work authorization"),
        (("relocate", "relocation"), "relocation"),
        (("why leaving", "leaving your"), "why leaving"),
    )
    for triggers, target in hints:
        if any(t in q for t in triggers):
            for low, pair in by_lower.items():
                if low == target or low.startswith(target):
                    return pair
    return None


def _find_standing_answers(answers_sections: dict[str, str]) -> tuple[str | None, dict[str, str]]:
    for heading, body in answers_sections.items():
        if heading.strip().lower() == "standing form answers":
            fields = _profile_fields(body)
            cleaned = {k: v for k, v in fields.items() if not _is_placeholder(v)}
            return heading, cleaned
    return None, {}


def _guess_field_type(question: str) -> str:
    low = question.strip().lower()
    if any(w in low for w in ("agree", "consent", "privacy policy", "terms")):
        return "checkbox"
    if low.startswith(("are you", "do you", "have you", "will you", "can you", "did ")):
        return "yes-no"
    if "salary" in low or "how many years" in low:
        return "number"
    if any(w in low for w in ("describe", "explain", "tell us")):
        return "long text"
    return "text"


def _format_fm_value(value: str) -> str:
    if not value:
        return ""
    if any(ch in value for ch in ('"', "\n", "\r")) or value != value.strip():
        return json.dumps(value, ensure_ascii=False)
    return value


def _build_packet(
    ws: Path,
    row: dict,
    slug: str,
    posting_path: Path,
    apply_target: str,
    platform: platforms.Platform,
    mode: str,
    resume_path: Path,
    resume_sha256: str,
    letter_path: Path | None,
    profile_md: str,
    answers_md: str,
    screening_questions: list[str],
) -> str:
    ws_resolved = ws.resolve()
    posting_rel = posting_path.resolve().relative_to(ws_resolved).as_posix()
    resume_rel = resume_path.resolve().relative_to(ws_resolved).as_posix()
    letter_rel = letter_path.resolve().relative_to(ws_resolved).as_posix() if letter_path else ""

    fm_lines = [
        "---",
        "contract: 1",
        f"company: {_format_fm_value(row['Company'].strip())}",
        f"role: {_format_fm_value(row['Role'].strip())}",
        f"posting: {posting_rel}",
        f"apply_url: {_format_fm_value(apply_target)}",
        f"platform: {platform.name}",
        f"mode: {mode}",
        f"resume: {resume_rel}",
        f"resume_sha256: {resume_sha256}",
        f"letter: {letter_rel}" if letter_rel else "letter:",
        "---",
    ]

    packet_rows: list[dict[str, str]] = []

    def add_row(question: str, field_type: str, answer: str, source: str, status: str) -> None:
        packet_rows.append({
            "#": str(len(packet_rows) + 1),
            "Question as the form shows it": question,
            "Field type": field_type,
            "Answer": answer,
            "Source": source,
            "Status": status,
        })

    name, email, phone = _extract_contact(profile_md)
    for label, val in (("Full name", name), ("Email", email), ("Phone", phone)):
        if val:
            add_row(label, "text", val, "profile §1", "ready")
        else:
            add_row(label, "text", "", "", "needs-input")

    add_row("Resume", "file", resume_rel, resume_rel, "ready")
    if letter_rel:
        add_row("Cover letter", "file", letter_rel, letter_rel, "ready")

    answers_sections = _extract_sections(answers_md)
    for label, field_type in (
        ("Work authorization", "text"),
        ("Expected salary", "text"),
        ("Notice period", "text"),
    ):
        matched = _match_answers_heading(label, answers_sections)
        if matched:
            exact_h, body = matched
            ans = _extract_answers_section_value(exact_h, body)
            if ans:
                add_row(label, field_type, ans, f"answers: {exact_h}", "ready")
            else:
                add_row(label, field_type, "", "", "needs-input")
        else:
            add_row(label, field_type, "", "", "needs-input")

    for question in screening_questions:
        if _PERSON_ONLY_RE.search(question):
            add_row(question, "text", "", "", "person-only")
            continue
        matched = _match_answers_heading(question, answers_sections)
        if matched:
            exact_h, body = matched
            ans = _extract_answers_section_value(exact_h, body)
            if ans:
                add_row(question, _guess_field_type(question), ans, f"answers: {exact_h}", "ready")
                continue
        add_row(question, _guess_field_type(question), "", "", "needs-input")

    standing_heading, standing_map = _find_standing_answers(answers_sections)
    for label, field_type, keywords in STANDING_ROWS:
        ans = ""
        if standing_heading is not None:
            for k, v in standing_map.items():
                if any(kw in k for kw in keywords):
                    ans = v
                    break
        if ans and standing_heading is not None:
            add_row(label, field_type, ans, f"answers: {standing_heading}", "standing")
        else:
            add_row(label, field_type, "", "", "needs-input")

    head = "\n".join(fm_lines) + "\n"
    return write_table(head, PACKET_COLUMNS, packet_rows)


def _load_journal(path: Path) -> tuple[dict | None, str | None]:
    if not path.is_file():
        return None, f"no attempt journal at {path} — run apply.py start first"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"unreadable attempt journal at {path}: {exc}"
    if not isinstance(data, dict) or not isinstance(data.get("events"), list) or not data["events"]:
        return None, f"invalid attempt journal at {path}"
    return data, None


def _last_prepared_index(events: list[dict]) -> int:
    idx = 0
    for i, ev in enumerate(events):
        if isinstance(ev, dict) and ev.get("state") == "prepared":
            idx = i
    return idx


def _current_approvals(journal: dict) -> list[dict]:
    events = journal.get("events") or []
    start_idx = _last_prepared_index(events)
    approvals = journal.get("approvals") or []
    return [a for a in approvals if isinstance(a, dict) and a.get("attempt_index", 0) == start_idx]


def _validate_source(ws: Path, source: str, profile_nums: set[str], answers_headings: set[str]) -> str | None:
    s = source.strip()
    if not s:
        return "missing Source"
    m = re.fullmatch(r"profile\s*§\s*(\d+)", s, re.I)
    if m:
        num = m.group(1)
        if num in profile_nums:
            return None
        return f"Source {s!r} refers to missing profile §{num}"
    if s.lower().startswith("answers:"):
        heading = s.split(":", 1)[1].strip()
        if heading and heading in answers_headings:
            return None
        return f"Source {s!r} refers to missing heading in answers.md"
    candidate = _safe_rel_path(ws, s)
    if candidate is None or not candidate.is_file():
        return f"Source {s!r} is not a profile §N, answers: <heading>, or workspace file"
    if _is_under_postings(ws, candidate):
        return f"Source {s!r} is under postings/ — answers may never come from postings"
    return None


def _validate_packet(ws: Path, packet_path: Path) -> str | None:
    if not packet_path.is_file():
        return f"missing packet at {packet_path} — run apply.py start first"
    text = packet_path.read_text(encoding="utf-8", errors="replace")
    fm = parse_frontmatter(text)
    resume_rel = str(fm.get("resume") or "").strip()
    expected_sha = str(fm.get("resume_sha256") or "").strip()
    if not resume_rel or not expected_sha:
        return "packet frontmatter missing resume or resume_sha256"
    resume_path = _safe_rel_path(ws, resume_rel)
    if resume_path is None or not resume_path.is_file() or _is_under_postings(ws, resume_path):
        return f"packet resume file not found in workspace: {resume_rel}"
    actual_sha = _sha256_file(resume_path)
    if actual_sha != expected_sha:
        return f"resume_sha256 mismatch for {resume_rel} (expected {expected_sha}, got {actual_sha})"

    cols, rows = read_table(text)
    if not cols or not rows:
        return f"packet {packet_path} has no question table"

    profile_md = (ws / "profile.md").read_text(encoding="utf-8") if (ws / "profile.md").is_file() else ""
    answers_md = (ws / "answers.md").read_text(encoding="utf-8") if (ws / "answers.md").is_file() else ""
    profile_nums = _profile_section_numbers(profile_md)
    answers_headings = set(_extract_sections(answers_md).keys())

    for idx, row in enumerate(rows, 1):
        num = (row.get("#") or str(idx)).strip()
        question = (row.get("Question as the form shows it") or "").strip()
        label = f"row {num} ({question})" if question else f"row {num}"
        status = (row.get("Status") or "").strip()
        answer = (row.get("Answer") or "").strip()
        source = (row.get("Source") or "").strip()
        if status not in VALID_STATUSES:
            return f"{label} has invalid Status {status!r}"
        if status == "needs-input":
            return f"{label} is needs-input — fill it in profile.md or answers.md and update the packet"
        if status == "person-only":
            if answer:
                return f"{label} is person-only and must have no Answer"
            if source:
                err = _validate_source(ws, source, profile_nums, answers_headings)
                if err:
                    return f"{label}: {err}"
            continue
        if not answer:
            return f"{label} is {status} without an Answer"
        if status == "standing" and source != "answers: Standing form answers":
            return f"{label} is standing and must cite 'answers: Standing form answers' (got {source!r})"
        err = _validate_source(ws, source, profile_nums, answers_headings)
        if err:
            return f"{label}: {err}"
    return None


def cmd_detect(args) -> int:
    p = platforms.detect(args.target)
    print(f"platform: {p.name}")
    print(f"ceiling: {p.ceiling}")
    print(f"effective: {platforms.effective_ceiling(p)}")
    print(f"terms: {p.terms}")
    print(f"login: {p.login}")
    print(f"sheet: {p.sheet}")
    return 0


def cmd_start(ws: Path, args) -> int:
    if args.mode not in platforms.MODES:
        return _fail(f"unknown mode {args.mode!r} — use one of: {', '.join(platforms.MODES)}")
    day = _parse_date(args.today_) if args.today_ else datetime.date.fromisoformat(today_iso())
    if day is None:
        return _fail(f"bad date {args.today_!r} — use YYYY-MM-DD")

    row, err = _find_pipeline_row(ws, args.company, args.role)
    if err:
        return _fail(err)

    company = (row.get("Company") or "").strip()
    role = (row.get("Role") or "").strip()
    if not slugify(f"{company} {role}"):
        return _fail(f"company and role {company!r} / {role!r} produce an empty slug — rename before applying")
    slug = interview_slug(company, role)

    stage = (row.get("Stage") or "").strip().lower() or "saved"
    if stage != "saved":
        return _fail(f"pipeline row for {company} — {role} is at {stage!r}, expected 'saved'")

    posting_path = _find_posting(ws, row, slug)
    if posting_path is None:
        return _fail(f"no saved posting found for {company} — {role} (expected postings/{slug}.md) — save it first")
    posting_text = posting_path.read_text(encoding="utf-8", errors="replace")
    apply_target = _posting_target(posting_text)
    if not apply_target:
        return _fail(f"posting {posting_path.name} has no apply URL or email address")

    resume_path = _find_resume_build(ws, row)
    if resume_path is None:
        return _fail(f"no .docx or .pdf resume build in resumes/ for {row.get('Resume') or '(unset)'!r} — build it first")

    profile_md = (ws / "profile.md").read_text(encoding="utf-8") if (ws / "profile.md").is_file() else ""
    cap = _weekly_cap(profile_md)
    cap_note = None
    if cap is None:
        cap_note = "note: no Weekly application cap number in profile.md §8 — skipping cap check"
    else:
        applied_count = _applied_this_iso_week(ws, day)
        if applied_count >= cap:
            return _fail(f"weekly application cap reached ({applied_count}/{cap} this week) — wait or raise the cap")

    app_dir = ws / "applications" / slug
    journal_path = app_dir / "attempt.json"
    existing_journal = None
    if journal_path.exists():
        existing_journal, jerr = _load_journal(journal_path)
        if jerr:
            return _fail(jerr)
        last_state = existing_journal["events"][-1]["state"]
        if last_state != "stopped":
            return _fail(f"open attempt already exists for {company} — {role} in state {last_state!r}")

    platform = platforms.detect(apply_target)
    if args.mode not in _allowed_profile_modes(profile_md):
        return _fail(f"mode {args.mode!r} is not allowed by 'Apply modes allowed' in profile.md §3")
    if args.mode not in platforms.allowed_modes(platform):
        return _fail(
            f"platform {platform.name!r} only allows {', '.join(platforms.allowed_modes(platform))} "
            f"(effective ceiling is {platforms.effective_ceiling(platform)!r})"
        )
    if args.mode != "manual" and platform.terms == "bans-automation":
        accepted = _accepted_boards(profile_md)
        accepted_date = accepted.get(platform.name.lower())
        if accepted_date is None:
            return _fail(
                f"board {platform.name!r} bans automation — ask the person and add it to "
                f"'Boards accepted despite their terms' in profile.md §3"
            )
        terms_date = _parse_date(platform.terms_date)
        if terms_date is not None and accepted_date < terms_date:
            return _fail(
                f"terms changed for {platform.name!r} since {accepted_date.isoformat()} "
                f"(current terms date {terms_date.isoformat()}) — ask the person again and update "
                f"'Boards accepted despite their terms' in profile.md §3"
            )

    answers_md = (ws / "answers.md").read_text(encoding="utf-8") if (ws / "answers.md").is_file() else ""
    screening_questions = _parse_screening_questions(posting_text)
    resume_sha256 = _sha256_file(resume_path)
    letter_path = _find_letter(ws, slug)

    packet_md = _build_packet(
        ws,
        row,
        slug,
        posting_path,
        apply_target,
        platform,
        args.mode,
        resume_path,
        resume_sha256,
        letter_path,
        profile_md,
        answers_md,
        screening_questions,
    )

    ws_resolved = ws.resolve()
    resume_rel = resume_path.resolve().relative_to(ws_resolved).as_posix()
    event = {"state": "prepared", "time": _now_iso(), "note": ""}
    if existing_journal is not None:
        events = list(existing_journal["events"]) + [event]
        approvals = list(existing_journal.get("approvals") or [])
    else:
        events = [event]
        approvals = []

    journal = {
        "contract": 1,
        "company": company,
        "role": role,
        "slug": slug,
        "platform": platform.name,
        "mode": args.mode,
        "apply_url": apply_target,
        "resume": resume_rel,
        "resume_sha256": resume_sha256,
        "events": events,
        "approvals": approvals,
    }

    packet_path = app_dir / "packet.md"
    write_text_atomic(packet_path, packet_md)
    write_text_atomic(journal_path, json.dumps(journal, indent=2) + "\n")
    if cap_note:
        print(cap_note)
    print(f"prepared: {packet_path} (platform: {platform.name}, mode: {args.mode})")
    return 0


def cmd_check(ws: Path, args) -> int:
    slug, _, _, _, err = _resolve_slug_and_row(ws, args.company, args.role)
    if err:
        return _fail(err)
    packet_path = ws / "applications" / slug / "packet.md"
    perr = _validate_packet(ws, packet_path)
    if perr:
        return _fail(perr)
    print(f"ok: {packet_path}")
    return 0


def cmd_approve(ws: Path, args) -> int:
    slug, company, role, _, err = _resolve_slug_and_row(ws, args.company, args.role)
    if err:
        return _fail(err)
    app_dir = ws / "applications" / slug
    packet_path = app_dir / "packet.md"
    journal_path = app_dir / "attempt.json"
    journal, jerr = _load_journal(journal_path)
    if jerr:
        return _fail(jerr)
    last_state = journal["events"][-1]["state"]
    if last_state in ("stopped", "sent", "unconfirmed"):
        return _fail(f"cannot approve attempt in state {last_state!r} — start a new attempt if stopped")
    perr = _validate_packet(ws, packet_path)
    if perr:
        return _fail(perr)
    packet_sha = _sha256_file(packet_path)
    start_idx = _last_prepared_index(journal["events"])
    journal.setdefault("approvals", []).append({
        "packet_sha256": packet_sha,
        "time": _now_iso(),
        "attempt_index": start_idx,
    })
    write_text_atomic(journal_path, json.dumps(journal, indent=2) + "\n")
    print(f"approved: {journal.get('company', company)} — {journal.get('role', role)} ({packet_sha[:12]})")
    return 0


def cmd_event(ws: Path, args) -> int:
    if args.state not in STATES:
        return _fail(f"unknown state {args.state!r} — use one of: {', '.join(STATES)}")
    day = _parse_date(args.today_) if args.today_ else datetime.date.fromisoformat(today_iso())
    if day is None:
        return _fail(f"bad date {args.today_!r} — use YYYY-MM-DD")

    slug, company, role, _, err = _resolve_slug_and_row(ws, args.company, args.role)
    if err:
        return _fail(err)
    app_dir = ws / "applications" / slug
    packet_path = app_dir / "packet.md"
    journal_path = app_dir / "attempt.json"
    journal, jerr = _load_journal(journal_path)
    if jerr:
        return _fail(jerr)

    last_state = journal["events"][-1]["state"]
    target_state = args.state
    mode = journal.get("mode", "manual")

    if last_state == "submitting" and target_state == "submitting":
        return _fail("journal is already at 'submitting' — never submit twice; move to 'submitted' or 'stopped --note'")

    if target_state not in TRANSITIONS.get(last_state, frozenset()):
        return _fail(f"transition {last_state!r} -> {target_state!r} is not allowed")

    if last_state == "prepared" and target_state == "handed_over" and mode != "manual":
        return _fail(f"transition 'prepared' -> 'handed_over' is for manual mode (attempt mode is {mode!r})")
    if last_state == "ready" and target_state == "handed_over" and mode != "fill":
        return _fail(f"transition 'ready' -> 'handed_over' is for fill mode (attempt mode is {mode!r})")
    if target_state == "filling" and mode == "manual":
        return _fail("transition to 'filling' is not allowed in manual mode")
    if target_state == "submitting" and mode != "auto":
        return _fail(f"transition to 'submitting' requires auto mode (attempt mode is {mode!r})")

    if last_state == "submitting" and target_state == "stopped" and not (args.note or "").strip():
        return _fail("transition 'submitting' -> 'stopped' requires --note confirming nothing was sent")

    if target_state in ("filling", "submitting"):
        if not packet_path.is_file():
            return _fail(f"missing packet at {packet_path}")
        approvals = _current_approvals(journal)
        if not approvals:
            return _fail("no approval record for this packet — run apply.py approve first")
        current_sha = _sha256_file(packet_path)
        if approvals[-1].get("packet_sha256") != current_sha:
            return _fail("packet changed, approve again — run apply.py approve before continuing")

    if target_state == "sent":
        j_company = journal.get("company") or company
        j_role = journal.get("role") or role
        tracker_argv = [
            "set",
            "--company", j_company,
            "--stage", "applied",
            "--applied", day.isoformat(),
            "--note", f"sent: {mode} via {journal.get('platform', 'unknown')}",
            "--today", day.isoformat(),
        ]
        if j_role:
            tracker_argv[3:3] = ["--role", j_role]
        if journal.get("resume"):
            tracker_argv.extend(["--resume", journal["resume"]])
        rc = tracker.main(tracker_argv)
        if rc != 0:
            return 2

    journal["events"].append({
        "state": target_state,
        "time": _now_iso(),
        "note": (args.note or "").strip(),
    })
    write_text_atomic(journal_path, json.dumps(journal, indent=2) + "\n")
    print(f"event: {last_state} -> {target_state}")
    return 0


def cmd_status(ws: Path, args) -> int:
    slug, _, _, _, err = _resolve_slug_and_row(ws, args.company, args.role)
    if err:
        return _fail(err)
    app_dir = ws / "applications" / slug
    packet_path = app_dir / "packet.md"
    journal_path = app_dir / "attempt.json"
    journal, jerr = _load_journal(journal_path)
    if jerr:
        return _fail(jerr)

    last_state = journal["events"][-1]["state"]
    approvals = _current_approvals(journal)
    if not approvals:
        approval_str = "none"
    elif not packet_path.is_file():
        approval_str = "present (packet missing)"
    elif approvals[-1].get("packet_sha256") == _sha256_file(packet_path):
        approval_str = "present (matching)"
    else:
        approval_str = "present (not matching)"

    print(f"state: {last_state}")
    print(f"mode: {journal.get('mode', '')}")
    print(f"platform: {journal.get('platform', '')}")
    print(f"packet: {packet_path}")
    print(f"approval: {approval_str}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="apply.py")
    sub = p.add_subparsers(dest="cmd")

    d = sub.add_parser("detect", help="detect platform, ceiling, and terms from a URL or email")
    d.add_argument("target")

    s = sub.add_parser("start", help="run preflight checks and write packet.md and attempt.json")
    s.add_argument("company")
    s.add_argument("--role")
    s.add_argument("--mode", default="manual")
    s.add_argument("--today", dest="today_", metavar="YYYY-MM-DD")

    c = sub.add_parser("check", help="validate packet.md rows, sources, and resume hash")
    c.add_argument("company")
    c.add_argument("--role")

    a = sub.add_parser("approve", help="check packet.md and record approval with its SHA-256")
    a.add_argument("company")
    a.add_argument("--role")

    e = sub.add_parser("event", help="append a validated state transition to attempt.json")
    e.add_argument("state")
    e.add_argument("company")
    e.add_argument("--role")
    e.add_argument("--note", default="")
    e.add_argument("--today", dest="today_", metavar="YYYY-MM-DD")

    st = sub.add_parser("status", help="print current attempt state, mode, platform, packet, and approval")
    st.add_argument("company")
    st.add_argument("--role")

    return p


COMMANDS = {
    "start": cmd_start,
    "check": cmd_check,
    "approve": cmd_approve,
    "event": cmd_event,
    "status": cmd_status,
}


def main(argv=None) -> int:
    use_utf8_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 2
    if args.cmd == "detect":
        return cmd_detect(args)
    ws = workspace_dir()
    if not (ws / "pipeline.md").is_file():
        return _fail(f"No workspace found — run: sh {SCRIPT_DIR / 'jh'} workspace.py init")
    return COMMANDS[args.cmd](ws, args)


if __name__ == "__main__":
    sys.exit(main())
