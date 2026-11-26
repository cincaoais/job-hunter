"""Tests for ats_check.py — text-layer extraction, keyword coverage, 6-second lint, slop scan.

No network. PDF extraction is exercised through monkeypatched backends (pypdf,
pdftotext) plus one real pdftotext run on a hand-built PDF when pdftotext is on
PATH.
"""
import json
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
SLOP_FILE = ROOT / "skills" / "job-hunting" / "assets" / "slop-phrases.txt"
sys.path.insert(0, str(SCRIPTS))

import ats_check as ats  # noqa: E402
import build_resume as br  # noqa: E402

SAMPLE = FIXTURES / "resume-sample.md"
SAMPLE_JD = FIXTURES / "sample-jd.md"
JUNIOR_JD = FIXTURES / "junior-jd.md"
FALLBACK = ("Text layer not checked: no PDF text extractor here (pip install pypdf, or install "
            "pdftotext). Check the .docx master instead, or fall back to the pre-delivery "
            "checklist and tell the user the check did not run.")


@pytest.fixture(scope="module")
def sample_docx(tmp_path_factory):
    resume = br.parse_resume(SAMPLE.read_text(encoding="utf-8"))
    path = tmp_path_factory.mktemp("docx") / "arif.docx"
    path.write_bytes(br.docx_bytes(resume))
    return path


@pytest.fixture(scope="module")
def docx_text(sample_docx):
    text, method = ats.extract_text(sample_docx)
    assert method == "docx-xml"
    return text


def _no_pdf_backends(monkeypatch):
    monkeypatch.setattr(ats, "optional_import", lambda name: None)
    monkeypatch.setattr(ats.shutil, "which", lambda name: None)


# --- extract_text ----------------------------------------------------------------------

def test_extract_text_docx_reads_the_text_layer(docx_text):
    assert "arif.rahman@example.com" in docx_text
    assert "- Cut payment webhook failure rate from 2.1% to 0.4%" in docx_text


def test_extract_text_markdown_reads_the_text_the_built_file_carries(tmp_path):
    md = tmp_path / "draft.md"
    md.write_text("# Arif Rahman\n**Languages:** Go · [GitHub](https://github.com/arif)\n"
                  "## Experience\n* Cut failures 80%\n", encoding="utf-8")
    text, method = ats.extract_text(md)
    assert method == "markdown"
    assert text.splitlines() == ["Arif Rahman", "Languages: Go · GitHub (https://github.com/arif)",
                                 "Experience", "- Cut failures 80%"]


@pytest.mark.parametrize("md,text", [
    ("[design (v2)](https://x.org/docs/design_(v2).md) notes", "design (v2) (https://x.org/docs/design_(v2).md) notes"),
    ("[Snake](https://en.wikipedia.org/wiki/Snake_(video_game)) is fun",
     "Snake (https://en.wikipedia.org/wiki/Snake_(video_game)) is fun"),
    ("[](https://x.org/a_(b)) end", "https://x.org/a_(b) end"),
    ('[repo](<https://x.org/a_(b)> "title") end', "repo (https://x.org/a_(b)) end"),
    ("[Email](mailto:ab@example.com)", "Email (ab@example.com)"),
    ("[ab@example.com](mailto:ab@example.com) call", "ab@example.com call"),
    ("<mailto:ab@example.com> or <https://x.org>", "ab@example.com or https://x.org"),
    ("a <!-- one line --> b", "a  b"),
    ("a\n<!--\nTODO: ask for the metric\n- placeholder bullet\n-->\n- Built a thing", "a\n\n- Built a thing"),
    ("kept\n<!-- never closed\n- hidden", "kept"),
])
def test_markdown_links_and_comments_read_as_the_built_file_reads_them(md, text):
    assert ats.markdown_to_text(md) == text


def test_extract_text_plain_text(tmp_path):
    p = tmp_path / "resume.txt"
    p.write_text("## not a heading here\n", encoding="utf-8")
    assert ats.extract_text(p) == ("## not a heading here\n", "text")


def test_extract_text_pdf_prefers_pypdf(tmp_path, monkeypatch):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")

    class Page:
        def __init__(self, text):
            self.text = text

        def extract_text(self):
            return self.text

    class Reader:
        def __init__(self, path):
            assert str(path) == str(pdf)
            self.pages = [Page("Arif Rahman"), Page(None), Page("Experience")]

    fake = types.SimpleNamespace(PdfReader=Reader)
    monkeypatch.setattr(ats, "optional_import", lambda name: fake if name == "pypdf" else None)
    monkeypatch.setattr(ats.shutil, "which", lambda name: pytest.fail("pdftotext not needed"))
    text, method = ats.extract_text(pdf)
    assert method == "pypdf"
    assert text.split("\n") == ["Arif Rahman", "", "Experience"]


def test_extract_text_pdf_falls_back_to_pdftotext_raw(tmp_path, monkeypatch):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, stdout="Arif Rahman\nGo · PostgreSQL\n\x0cPage two\n".encode(),
                                           stderr=b"")

    monkeypatch.setattr(ats, "optional_import", lambda name: None)
    monkeypatch.setattr(ats.shutil, "which", lambda name: "/opt/bin/pdftotext" if name == "pdftotext" else None)
    monkeypatch.setattr(ats.subprocess, "run", fake_run)
    text, method = ats.extract_text(pdf)
    assert method == "pdftotext-raw"
    assert text == "Arif Rahman\nGo · PostgreSQL\n\nPage two\n"
    (args, _kwargs), = calls
    assert "-raw" in args and "-layout" not in args       # content-stream order, not interleaved columns


def test_extract_text_pdftotext_failure_raises_valueerror(tmp_path, monkeypatch):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"not a pdf")
    monkeypatch.setattr(ats, "optional_import", lambda name: None)
    monkeypatch.setattr(ats.shutil, "which", lambda name: "/opt/bin/pdftotext")
    monkeypatch.setattr(ats.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 1, stdout=b"", stderr=b"Syntax Warning: May not be a PDF file (continuing anyway)\n"
                                    b"Syntax Error: Couldn't find trailer dictionary\n\n"))
    with pytest.raises(ValueError, match="trailer") as e:
        ats.extract_text(pdf)
    assert "Warning" not in str(e.value)  # only the last non-empty stderr line


def test_extract_text_pdf_unavailable(tmp_path, monkeypatch):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    _no_pdf_backends(monkeypatch)
    assert ats.extract_text(pdf) == ("", "unavailable")


def _tiny_pdf(text: str) -> bytes:
    """A one-page PDF with `text` in Helvetica — enough for a real pdftotext run."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="pdftotext not installed")
def test_extract_text_real_pdftotext(tmp_path, monkeypatch):
    pdf = tmp_path / "hello.pdf"
    pdf.write_bytes(_tiny_pdf("Hello PostgreSQL 2024"))
    monkeypatch.setattr(ats, "optional_import", lambda name: None)  # force the pdftotext path
    text, method = ats.extract_text(pdf)
    assert method == "pdftotext-raw"
    assert "Hello PostgreSQL 2024" in text


def test_extract_text_bad_docx_raises_valueerror(tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(ValueError):
        ats.extract_text(bad)


# --- keyword_coverage ------------------------------------------------------------------

def test_keyword_coverage_on_sample_docx(docx_text):
    cov = ats.keyword_coverage(docx_text, ["Go", "PostgreSQL", "gRPC"])
    assert cov["present"] == ["Go", "PostgreSQL"]
    assert cov["missing"] == ["gRPC"]
    assert cov["ratio"] == pytest.approx(2 / 3, abs=0.01)


def test_keyword_coverage_word_boundaries_and_literal_symbols():
    text = "Shipped C++ and Node.js services on .NET; JavaScript at Google; postgresql tuning; on-call"
    cov = ats.keyword_coverage(text, ["C++", "Node.js", ".NET", "C#", "C", "Java", "Go", "PostgreSQL",
                                      "on-call", "SQL"])
    assert cov["present"] == ["C++", "Node.js", ".NET", "PostgreSQL", "on-call"]
    assert cov["missing"] == ["C#", "C", "Java", "Go", "SQL"]


@pytest.mark.parametrize("text,keyword,found", [
    ("We go live on Monday", "Go", False),                # 1-2 letter keywords match case-sensitively
    ("Owned the Go-to-market plan", "Go", False),         # "-" + letter continues the word
    ("Email me at arif@tm.net.my", ".NET", False),        # "." before a dotted keyword is no boundary
    ("Ran the R&D budget", "R", False),
    ("Presented to the C-suite", "C", False),
    ("Handled the rest of the backlog", "REST", False),   # ALL-CAPS keywords match case-sensitively
    ("Built payment services in Go.", "Go", True),
    ("Moved C# services to .NET 8", ".NET", True),
    ("Designed REST APIs", "API", True),                  # plural tolerance, both ways
    ("Owned payment reconciliation", "Payments", True),
    ("Settled Payments daily", "payment", True),
])
def test_keyword_coverage_lookalikes_and_true_positives(text, keyword, found):
    cov = ats.keyword_coverage(text, [keyword])
    assert cov["present" if found else "missing"] == [keyword]


def test_keyword_coverage_phrase_spans_whitespace_and_dedupes():
    cov = ats.keyword_coverage("schema\n design and Query  Tuning", ["schema design", "query tuning",
                                                                     "Query tuning", " "])
    assert cov == {"present": ["schema design", "query tuning"], "missing": [], "ratio": 1.0}


def test_keyword_coverage_empty_list():
    assert ats.keyword_coverage("anything", []) == {"present": [], "missing": [], "ratio": 0.0}


# --- keywords from a saved posting -----------------------------------------------------

def _printed(argv, capsys):
    assert ats.main(argv) == 0
    return capsys.readouterr().out


def test_posting_check_lists_the_skills_a_resume_lacks_and_never_the_benefits(tmp_path, capsys):
    """The saved posting that once reported "Annual Leave" and "Gym" as missing keywords."""
    draft = tmp_path / "draft.md"
    draft.write_text("Jane Tan\nBuilt React.js and Next.js apps on Node.js with MySQL\n", encoding="utf-8")
    out = _printed([str(draft), "--posting", str(FIXTURES / "posting-benefits.md")], capsys)
    must = re.search(r"^\*\*Keywords \(must-have\):\*\* (\d+)/(\d+) present — missing: (.+)$", out, re.M)
    nice = re.search(r"^\*\*Keywords \(nice-to-have\):\*\* (\d+)/(\d+) present — missing: (.+)$", out, re.M)
    assert must and ".NET Core" in must.group(3).split(", ")
    assert nice and nice.group(3).split(", ") == ["Docker", "Agile", "Scrum", "Kanban"]
    for noise in ("Annual Leave", "Gym", "Staff Insurance", "Corporate Tower", "Bandar Sunway", "Brightwell"):
        assert noise not in out


def test_posting_check_reads_a_posting_without_bullets_or_sections(tmp_path, capsys):
    posting = tmp_path / "jd.md"
    posting.write_text("We build payment rails in Go with PostgreSQL, gRPC and C++ at scale.\n", encoding="utf-8")
    draft = tmp_path / "draft.md"
    draft.write_text("Built Go services on PostgreSQL\n", encoding="utf-8")
    out = _printed([str(draft), "--posting", str(posting)], capsys)
    assert "**Keywords:** 2/4 present — missing: gRPC, C++" in out


# --- lint_six_second -------------------------------------------------------------------

@pytest.fixture
def lint(tmp_path, capsys):
    """The lint lines `ats_check.py <draft.md> --lint` prints for a markdown draft."""
    def run(text, *flags):
        draft = tmp_path / "draft.md"
        draft.write_text(text, encoding="utf-8")
        assert ats.main([str(draft), "--lint", *flags]) == 0
        out = capsys.readouterr().out.splitlines()
        return out[out.index("**Lint:**") + 1:]
    return run


def _fails(findings):
    return [f for f in findings if f.startswith("FAIL")]


CONTACT = "a@b.co 555 1234 567 2024"      # an email, a phone and a year


def test_lint_passes_on_the_sample_resume(docx_text, lint):
    findings = lint(docx_text)
    assert not _fails(findings), findings
    assert {f.split(":")[0].split()[1] for f in findings} == {"contact", "date", "first-bullet", "length"}
    assert any(re.match(r"ok length: \d+ words", f) for f in findings)


@pytest.mark.parametrize("contact_line,missing", [
    ("Data Analyst · +65 9123 4567", "email"),       # the brief's case: no email
    ("jane@example.com · 2019 - 2021", "phone"),     # a year range is not a phone number
    ("jane@example.com · Universiti Malaya (2017 - 2021)", "phone"),
    ("jane@example.com · expected IDR 10.000.000", "phone"),  # currency is not a phone number
])
def test_lint_flags_missing_contact(lint, contact_line, missing):
    fails = _fails(lint(f"Jane Tan\n{contact_line}\nExperience\nAnalyst — Acme · 2022 – Present\n"
                        "- Cut report time 40%\n"))
    assert len(fails) == 1 and fails[0].startswith("FAIL contact:") and missing in fails[0]


@pytest.mark.parametrize("summary", [
    "ISO 27001 2013 certified auditor.",
    "Scored 1200 1300 1400 on three tests",
    "Managed a team of 12 across 2019 2020 2021 2022 audits",
])
def test_lint_phone_is_not_taken_from_a_summary_sentence(lint, summary):
    findings = lint(f"Jane Tan\njane@example.com\nSummary\n{summary}\nExperience\n- Cut report time 40%\n")
    assert "FAIL contact: no phone number (7+ digits) as literal text" in findings


@pytest.mark.parametrize("line", [
    "Phone: 9123 4567", "Based in Kuala Lumpur 012-345 6789", "Kuala Lumpur · 9123 4567", "9123 4567",
    "+65 9123 4567 (WhatsApp)",
])
def test_lint_phone_written_as_contact_text_counts(lint, line):
    assert "ok contact" in lint(f"Jane Tan\njane@example.com\n{line}\nExperience\n- Cut report time 40%\n")


def test_lint_phone_below_the_first_15_lines_does_not_count(lint):
    text = "Jane Tan\njane@example.com\n" + "Filler line\n" * 15 + "+65 9123 4567\n"
    assert "FAIL contact: no phone number (7+ digits) as literal text" in lint(text)


def test_lint_phone_is_not_taken_from_a_bullet(lint):
    text = "Jane Tan\njane@example.com\nExperience\n- Served 5000000 users with Laravel\n"
    assert "FAIL contact: no phone number (7+ digits) as literal text" in lint(text)


def test_a_mailto_link_counts_as_an_email_in_the_draft_as_in_the_built_docx(tmp_path, capsys):
    md = "# Jane Tan\n[Email](mailto:jane@example.com) · +65 9123 4567 · 2024\n## Experience\n- Cut report time 40%\n"
    draft = tmp_path / "draft.md"
    draft.write_text(md, encoding="utf-8")
    docx = tmp_path / "draft.docx"
    docx.write_bytes(br.docx_bytes(br.parse_resume(md)))
    for path in (draft, docx):
        assert "ok contact" in _printed([str(path), "--lint"], capsys)


def test_a_multi_line_html_comment_is_not_part_of_the_resume(tmp_path, capsys):
    draft = tmp_path / "draft.md"
    draft.write_text("# Jane Tan\njane@example.com · +65 9123 4567 · 2024\n## Experience\n<!--\n"
                     "TODO: ask for the metric\n- placeholder bullet\n-->\n- Cut report time 40%\n", encoding="utf-8")
    out = _printed([str(draft), "--lint", "--text"], capsys)
    assert "TODO" not in out and "placeholder" not in out
    assert "ok first-bullet" in out


def test_lint_fails_a_resume_with_no_year_in_the_first_15_lines(lint):
    findings = lint("Jane Tan\njane@example.com +65 9123 4567\nExperience\nAnalyst — Acme\n- Cut report time 40%\n")
    assert [f.split(":")[0] for f in _fails(findings)] == ["FAIL date"]


def test_lint_fails_a_resume_over_the_word_limit(lint):
    findings = lint("Jane Tan\njane@example.com · +65 9123 4567 · 2024\nExperience\n- Cut report time 40%\n"
                    f"{' '.join(['word'] * 950)}\n")
    assert [f.split(":")[0] for f in _fails(findings)] == ["FAIL length"]
    assert any(re.search(r"\b9\d\d words, over the 900-word limit", f) for f in findings)


def test_lint_parenthesised_year_range_counts_as_a_date(lint):
    findings = lint("Jane Tan\njane@example.com +65 9123 4567\nAcme (2019 - 2021)\n")
    assert "ok date" in findings and "ok contact" in findings


PDF_SKIPS = ("skip date: a PDF's text order follows its columns, not the page; "
             "lint the .md draft or .docx master",
             "skip first-bullet: a PDF text layer carries no list markers; "
             "lint the .md draft or .docx master")


@pytest.mark.parametrize("method", ["pypdf", "pdftotext-raw"])
def test_lint_skips_date_and_first_bullet_on_pdf_text(method):
    text = "Jane Tan\nSKILLS\nGo\nEXPERIENCE\nEngineer\nOwned things\njane@example.com +65 9123 4567\n"
    findings = ats.lint_six_second(text, target_title="Engineer", method=method)
    assert findings[:3] == ["ok contact", *PDF_SKIPS]
    assert findings[3].startswith("ok length:")  # the rest still run
    assert findings[4].startswith("skip title:") and not _fails(findings[4:])


@pytest.mark.parametrize("method", ["pypdf", "pdftotext-raw"])
def test_lint_skips_title_on_pdf_text_instead_of_failing(method):
    text = "Jane Tan\njane@example.com +65 9123 4567\nEngineer\n"  # "Senior" wrapped off the top lines
    findings = ats.lint_six_second(text, target_title="Senior Engineer", method=method)
    assert findings[-1] == ats.SKIP_TITLE and "lint the .md draft or .docx master" in findings[-1]
    assert not any(f.startswith("FAIL title") for f in findings)
    md = ats.lint_six_second(text, target_title="Senior Engineer", method="markdown")
    assert any(f.startswith("FAIL title:") for f in md)


def test_lint_target_title_pass_and_fail(docx_text, lint):
    assert "ok title" in lint(docx_text, "--target-title", "Backend Engineer (Go)")
    fails = _fails(lint(docx_text, "--target-title", "Head of Frontend Engineering"))
    assert len(fails) == 1 and fails[0].startswith("FAIL title:")
    assert "head" in fails[0].lower() and "frontend" in fails[0].lower()
    assert '"of"' not in fails[0]


@pytest.mark.parametrize("target,title_line", [
    ("Full-Stack Engineer", "Full Stack Engineer"),
    ("Full Stack Engineer", "Full-Stack Engineer"),
])
def test_lint_title_treats_hyphen_and_space_alike(lint, target, title_line):
    assert "ok title" in lint(f"Jane Tan\n{title_line}\n", "--target-title", target)


@pytest.mark.parametrize("bullet", [
    "Built the consignment-note module in Laravel 11 and Livewire", "Built the UI with Vue 3 and Tailwind",
    "Fixed N+1 queries in the order list", "Ported the game to x86 assembly",
    "Migrated from PHP 7 to PHP 8", "Wrote tests for the 2FA flow", "Wrote a 16-bit emulator",
    "Stored uploads on S3", "Added CSV export",
    "Laravel 11 admin panel for the logistics team", "Built a Laravel 11 admin panel for the logistics team",
])
def test_lint_first_bullet_warns_when_the_only_digits_are_names_and_versions(lint, bullet):
    findings = lint(f"{CONTACT}\nExperience\n- {bullet}\n")
    line, = [f for f in findings if "first-bullet" in f]
    assert line.startswith("warn first-bullet: no count, size, duration or before/after figure in")
    assert '"three couriers"' in line and "do not invent a figure" in line
    assert not any(f.startswith("FAIL first-bullet") for f in findings)


@pytest.mark.parametrize("bullet", [
    "Served three couriers with a Laravel 11 portal", "Wrote two MySQL indexes", "Cut page load from 4s to 1.2s",
    "Handled 200 merchants", "Reduced errors by 40%", "Led 5 engineers", "Processed 1,200 parcels a day",
    "Doubled export speed", "Shipped in 3-5 days", "Saved RM 5,000 a month",
    # an estimate written the way the facts policy tells users to write it
    "Handled ~30 tickets a week", "Served ~200 users", "Supported 200+ users",
    "Processed 10,000+ requests a day", "Handled 30 tickets a week",
    "Maintained ~20 Laravel apps", "Wrote 40+ Cypress tests",
])
def test_lint_first_bullet_accepts_a_count_size_duration_estimate_or_number_word(lint, bullet):
    assert "ok first-bullet" in lint(f"{CONTACT}\nExperience\n- {bullet}\n")


@pytest.mark.parametrize("heading,lead", [
    ("Internships", True), ("Relevant Experience", True), ("Experience & Projects", True),
    ("Technical Experience", True), ("Work history", True), ("Career History", True),
    ("Projects", True), ("Personal Projects", True), ("Professional Experience:", True),
    ("User Experience Designer", False), ("Education", False), ("Skills", False),
])
def test_lint_first_bullet_lead_heading_forms(lint, heading, lead):
    findings = lint(f"{CONTACT}\n{heading}\n- Cut costs 40%\n")
    assert ("ok first-bullet" in findings) is lead
    if not lead:
        assert any(f.startswith("skip first-bullet: no Experience") for f in findings)


@pytest.mark.parametrize("first,second,expected", [
    ("Projects\n- Built a tracker", "Experience\n- Cut costs 40%", "warn first-bullet"),
    ("Experience\n- Cut costs 40%", "Projects\n- Built a tracker", "ok first-bullet"),
])
def test_lint_first_bullet_checks_whichever_lead_section_comes_first(lint, first, second, expected):
    assert [f for f in lint(f"{CONTACT}\n{first}\n{second}\n") if "first-bullet" in f][0].startswith(expected)


def test_lint_first_bullet_reads_a_round_bullet(lint):
    assert "ok first-bullet" in lint("a@b.co 555 1234 567 2024\nWork Experience\n• Grew revenue 3x\n")


@pytest.mark.parametrize("body,heading", [
    ("EXPERIENCE\nEngineer 2023\nCut costs 40%", "Experience"),
    ("Projects\nTracker (2024)", "Projects"),
])
def test_lint_fails_a_lead_section_with_no_bullet_and_names_it(lint, body, heading):
    assert f'FAIL first-bullet: no "- " or "• " bullet under the {heading} heading' in lint(f"{CONTACT}\n{body}\n")


@pytest.mark.parametrize("sentence, warns", [
    ("Built ﬁlters and a ﬂow for the ﬁnance team", ["ﬁ (U+FB01) ×2", "ﬂ (U+FB02) ×1"]),
    ("Built filters and a workflow for the finance team", None),
], ids=["ligatures", "plain-letters"])
def test_lint_warns_when_the_text_layer_holds_ligature_glyphs(lint, sentence, warns):
    found = [f for f in lint(f"Jane Doe jane@example.com +60 12-345 6789 2024\n{sentence}\n")
             if f.startswith("warn ligatures")]
    if warns is None:
        assert not found
    else:
        assert len(found) == 1 and all(w in found[0] for w in warns)


def test_cli_json_lint_carries_the_warn_level_and_exit_stays_zero(tmp_path, capsys):
    draft = tmp_path / "draft.md"
    draft.write_text("# Jane Tan\njane@example.com · +65 9123 4567 · 2024\n## Experience\n"
                     "- Built the portal in Laravel 11\n", encoding="utf-8")
    assert ats.main([str(draft), "--lint", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert set(data) == {"file", "method", "empty", "lint"}
    assert [f.split(" ")[0] for f in data["lint"]] == ["ok", "ok", "warn", "ok"]
    assert data["lint"][2].startswith("warn first-bullet:")


# --- slop_scan -------------------------------------------------------------------------

def test_slop_scan_counts_case_insensitive_word_bounded_sorted():
    text = "Robust design. A ROBUST queue; robustness is not a hit. I’m Passionate About Go. Streamlined."
    assert ats.slop_scan(text) == [("robust", 2), ("passionate about", 1)]


def test_slop_scan_longest_match_wins():
    assert ats.slop_scan("A dynamic team player, and a team player.") == [
        ("dynamic team player", 1), ("team player", 1)]


def test_slop_scan_apostrophes_and_custom_list():
    assert ats.slop_scan("In today’s fast-paced world", ["in today's fast-paced"]) == [
        ("in today's fast-paced", 1)]
    assert ats.slop_scan("clean text", ["synergy"]) == []


@pytest.mark.parametrize("draft,phrase", [
    ("I am passionate about distributed systems.", "passionate about"),
    ("A proven track record of delivery.", "proven track record"),
    ("Results-driven engineer.", "results-driven"),
    ("I am writing to express my interest in the role.", "I am writing to express my interest"),
    ("Moreover, the service was fast.", "moreover"),
    ("Spearheading the migration.", "spearheading"),
    ("Responsible for the billing service.", "responsible for"),
])
def test_the_shipped_phrase_list_flags_each_kind_of_slop(draft, phrase):
    hits = [hit for hit, _ in ats.slop_scan(draft, ats.get_slop_phrases(SLOP_FILE))]
    assert phrase.lower() in [h.lower() for h in hits]


def test_get_slop_phrases_skips_comments_and_blanks(tmp_path):
    f = tmp_path / "s.txt"
    f.write_text("# header\n\n  synergy  \n#comment\ndelve\n", encoding="utf-8")
    assert ats.get_slop_phrases(f) == ["synergy", "delve"]


# --- CLI -------------------------------------------------------------------------------

def test_cli_docx_keywords_lint_slop(sample_docx, capsys):
    rc = ats.main([str(sample_docx), "--keywords", "Go,PostgreSQL,gRPC", "--lint", "--slop"])
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    assert "**Method:** docx-xml" in lines[0]
    assert "**Keywords:** 2/3 present — missing: gRPC" in lines
    assert "**Lint:**" in lines and "ok contact" in lines and "ok first-bullet" in lines
    assert "**Slop:** none found" in lines


def test_cli_posting_splits_must_and_nice_to_have(sample_docx, capsys):
    assert ats.main([str(sample_docx), "--posting", str(SAMPLE_JD)]) == 0
    out = capsys.readouterr().out
    must = re.search(r"^\*\*Keywords \(must-have\):\*\* (\d+)/(\d+) present — missing: (.+)$", out, re.M)
    nice = re.search(r"^\*\*Keywords \(nice-to-have\):\*\* (\d+)/(\d+) present", out, re.M)
    assert must and "gRPC" in must.group(3) and "Go" not in must.group(3).split(", ")
    assert nice and must.start() < nice.start()
    assert "**Lint:**" not in out and "**Slop:**" not in out and "**Text layer:**" not in out


def test_cli_posting_lint_text_prints_all_three_parts(sample_docx, capsys):
    assert ats.main([str(sample_docx), "--posting", str(SAMPLE_JD), "--lint", "--text"]) == 0
    out = capsys.readouterr().out
    assert out.index("**Keywords (must-have):**") < out.index("**Lint:**") < out.index("**Text layer:**")
    assert "arif.rahman@example.com" in out.split("**Text layer:**")[1]


SKILLS = ROOT / "skills"
VALUE_FLAGS = {"--posting": str(SAMPLE_JD), "--keywords": "Go,gRPC", "--target-title": "Backend Engineer"}


def _documented_invocations():
    """(file, flags) for every `ats_check.py ...` command the instruction files give."""
    found = []
    for path in sorted(SKILLS.rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"ats_check\.py([^`\n]*)", text):
            tokens = shlex.split(m.group(1).replace("<", "").replace(">", ""))
            found.append((path.relative_to(ROOT).as_posix(), [t for t in tokens if t.startswith("--")]))
    return found


DOCUMENTED = _documented_invocations()


def test_the_instruction_files_document_ats_check_commands():
    assert len(DOCUMENTED) >= 8


@pytest.mark.parametrize("where,flags", DOCUMENTED, ids=[f"{w}:{' '.join(f)}" for w, f in DOCUMENTED])
def test_every_documented_ats_check_command_runs(sample_docx, capsys, where, flags):
    argv = [str(sample_docx)]
    for flag in flags:
        argv += [flag, VALUE_FLAGS[flag]] if flag in VALUE_FLAGS else [flag]
    assert ats.main(argv) == 0, f"{where} documents `ats_check.py {' '.join(flags)}`"
    assert capsys.readouterr().out


def test_a_resume_check_against_a_saved_posting_asks_for_lint_and_text():
    posting_checks = [(w, f) for w, f in DOCUMENTED if "--posting" in f]
    assert posting_checks
    for where, flags in posting_checks:
        assert {"--lint", "--text"} <= set(flags), where


def test_cli_markdown_lint_target_title_and_slop_hits(tmp_path, capsys):
    draft = tmp_path / "draft.md"
    draft.write_text(SAMPLE.read_text(encoding="utf-8") + "\nPassionate about robust, robust systems.\n",
                     encoding="utf-8")
    rc = ats.main([str(draft), "--slop", "--target-title", "Frontend Engineer"])
    out = capsys.readouterr().out
    assert rc == 0  # FAIL lines never change the exit code
    assert "**Method:** markdown" in out
    assert "FAIL title:" in out and "ok contact" in out  # --target-title implies --lint
    assert "robust ×2" in out and "passionate about ×1" in out


@pytest.fixture
def workspace_session(tmp_path, monkeypatch):
    """A workspace holding resumes/draft.md and postings/jd.md, and a session in another folder."""
    for name, source in (("resumes/draft.md", SAMPLE), ("postings/jd.md", SAMPLE_JD)):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path))
    away = tmp_path / "elsewhere"
    away.mkdir()
    monkeypatch.chdir(away)
    return tmp_path


def test_cli_finds_the_resume_and_the_posting_under_the_workspace(workspace_session, capsys):
    assert ats.main(["resumes/draft.md", "--posting", "postings/jd.md"]) == 0
    out = capsys.readouterr().out
    assert f"({workspace_session / 'resumes' / 'draft.md'})" in out
    assert re.search(r"^\*\*Keywords \(must-have\):\*\* \d+/\d+ present", out, re.M)


@pytest.mark.parametrize("argv, missing", [
    (["resumes/none.md", "--lint"], "resumes/none.md"),
    (["resumes/draft.md", "--posting", "postings/none.md"], "postings/none.md"),
])
def test_cli_missing_input_names_the_current_folder_and_the_workspace(workspace_session, capsys, argv, missing):
    assert ats.main(argv) == 2
    err = capsys.readouterr().err
    assert str(workspace_session / "elsewhere" / missing) in err and str(workspace_session / missing) in err


def test_cli_json(sample_docx, capsys):
    rc = ats.main([str(sample_docx), "--keywords", "Go, gRPC", "--lint", "--slop", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert data["method"] == "docx-xml"
    assert data["keywords"] == {"present": ["Go"], "missing": ["gRPC"], "ratio": 0.5}
    assert all(line.startswith(("ok ", "FAIL ")) for line in data["lint"])
    assert data["slop"] == []


def test_cli_unavailable_prints_declared_line_and_exits_2(tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    _no_pdf_backends(monkeypatch)
    assert ats.main([str(pdf), "--lint"]) == 2
    captured = capsys.readouterr()
    assert captured.out == FALLBACK + "\n"


def test_fallback_line_matches_resume_builder_reference():
    ref = (ROOT / "skills" / "job-hunting" / "references" / "resume-builder.md").read_text(encoding="utf-8")
    assert "> " + FALLBACK in ref
    assert ats.FALLBACK_LINE == FALLBACK


def test_cli_pdf_via_pdftotext(tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    monkeypatch.setattr(ats, "optional_import", lambda name: None)
    monkeypatch.setattr(ats.shutil, "which", lambda name: "/opt/bin/pdftotext")
    monkeypatch.setattr(ats.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 0, stdout=b"Arif Rahman\nGo and PostgreSQL\n", stderr=b""))
    assert ats.main([str(pdf), "--keywords", "Go,gRPC"]) == 0
    out = capsys.readouterr().out
    assert "**Method:** pdftotext-raw" in out and "**Keywords:** 1/2 present — missing: gRPC" in out
    assert ats.main([str(pdf), "--lint", "--json"]) == 0
    lint = json.loads(capsys.readouterr().out)["lint"]
    assert [line.split(":")[0] for line in lint] == ["FAIL contact", "skip date", "skip first-bullet",
                                                     "ok length"]


def test_cli_empty_text_layer_is_reported(tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    monkeypatch.setattr(ats, "optional_import", lambda name: None)
    monkeypatch.setattr(ats.shutil, "which", lambda name: "/opt/bin/pdftotext")
    monkeypatch.setattr(ats.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 0, stdout=b"\x0c", stderr=b""))
    assert ats.main([str(pdf), "--lint"]) == 0
    assert "empty" in capsys.readouterr().out.lower()


@pytest.mark.parametrize("argv_tail,needle", [
    (["--posting", "nope.md"], "nope.md"),
    (["--keywords", " , "], "--keywords"),
])
def test_cli_bad_inputs_exit_2(sample_docx, capsys, argv_tail, needle):
    assert ats.main([str(sample_docx), *argv_tail]) == 2
    assert needle in capsys.readouterr().err


def test_cli_unreadable_phrase_list_exits_2(tmp_path, monkeypatch, capsys):
    bad_list = tmp_path / "slop.txt"
    bad_list.write_bytes(b"synergy\n\xff\xfe broken\n")
    monkeypatch.setattr(ats, "SLOP_FILE", bad_list)
    md = tmp_path / "draft.md"
    md.write_text("fine", encoding="utf-8")
    assert ats.main([str(md), "--slop"]) == 2
    assert "slop.txt" in capsys.readouterr().err


@pytest.mark.parametrize("name,content", [
    ("bad.docx", b"not a zip"),
    ("missing.docx", None),
    ("resume.doc", b"\xd0\xcf\x11\xe0 old word binary \xff\xfe"),
])
def test_cli_unreadable_resume_exits_2_with_the_file_named(tmp_path, capsys, name, content):
    path = tmp_path / name
    if content is not None:
        path.write_bytes(content)
    assert ats.main([str(path), "--lint"]) == 2
    err = capsys.readouterr().err
    assert name in err and "Traceback" not in err


def test_cli_posting_and_keywords_are_exclusive(sample_docx, capsys):
    with pytest.raises(SystemExit) as e:
        ats.main([str(sample_docx), "--posting", str(SAMPLE_JD), "--keywords", "Go"])
    assert e.value.code == 2


def test_script_runs_as_a_subprocess(sample_docx):
    proc = subprocess.run([sys.executable, str(SCRIPTS / "ats_check.py"), str(sample_docx),
                           "--keywords", "Go,gRPC", "--lint"],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "**Keywords:** 1/2 present — missing: gRPC" in proc.stdout
