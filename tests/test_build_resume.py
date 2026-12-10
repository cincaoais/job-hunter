import base64
import io
import json
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from urllib.parse import urlparse
from urllib.request import url2pathname

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import build_resume as br  # noqa: E402
from _common import docx_text  # noqa: E402

SAMPLE = FIXTURES / "resume-sample.md"
SAMPLE_B = FIXTURES / "resume-sample-b.md"
TEMPLATES = ("chicago", "executive", "corporate-sidebar", "accent-band", "creative-sidebar")
SKIP_LINE = (f"PDF skipped: no PDF renderer found in {sys.executable}; install into that Python: "
             f"{sys.executable} -m pip install playwright && {sys.executable} -m playwright install chromium "
             "(or open the .html and print to PDF)")


@pytest.fixture(scope="module")
def resume():
    return br.parse_resume(SAMPLE.read_text(encoding="utf-8"))


def _fixture_bullets(path):
    return [ln[2:].strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.startswith("- ")]


def _docx_lines(md):
    return docx_text(br.docx_bytes(br.parse_resume(md))).splitlines()


def _json(md):
    return br.json_resume(br.parse_resume(md))


SAMPLE_DOCX_TEXT = """Arif Rahman
Backend Engineer
Kuala Lumpur, Malaysia | +60 12-345 6789 | arif.rahman@example.com
linkedin.com/in/arif-rahman-example | github.com/arif-rahman-example
Summary
Backend engineer with 4 years building payment and logistics systems in Go and Python. Cut payment webhook failures from 2.1% to 0.4% at Moneta Pay; now aiming at senior backend roles in fintech.
Experience
Software Engineer — Moneta Pay, Kuala Lumpur\t03/2023 – Present
- Cut payment webhook failure rate from 2.1% to 0.4% by designing an idempotent retry queue (Go, AWS SQS)
- Reduced p95 latency of the merchant dashboard API 38% (450ms → 280ms) through query optimization and Redis caching
- Own ~15 Go microservices on PostgreSQL and AWS; on the on-call rotation
Junior Software Engineer — Kargo Systems, Kuala Lumpur\t06/2021 – 02/2023
- Built a driver-assignment service handling ~12,000 jobs/day (Python, PostgreSQL)
- Automated manual dispatch reporting, saving the ops team ~10 hours/week
Skills
Languages: Go, Python, SQL
Cloud & data: AWS (EC2, RDS, SQS), PostgreSQL, Redis, Docker, GitLab CI/CD
Education & Certifications
BSc Computer Science — Universiti Malaya\t2021
AWS Solutions Architect – Associate — Amazon Web Services\t2024"""

SAMPLE_B_DOCX_TEXT = """Mei Ling Tan
Data Analyst
Singapore | +65 9123 4567 | meiling.tan@example.com
linkedin.com/in/meiling-tan-example
Summary
Former secondary-school maths teacher moving into data analysis: eight years turning results data into decisions, now certified in SQL and Power BI.
Core skills & proof
- SQL & data cleaning: rebuilt the school's results tracker in PostgreSQL, cutting report prep from 3 days to 4 hours
- Dashboards (Power BI): built a cohort dashboard used by 40 teachers each term
- Stakeholder communication: presented results trends to 300+ parents a year
Experience
Mathematics Teacher — Northvale Secondary School, Singapore\t01/2017 – 06/2025
- Raised the cohort's O-level maths pass rate from 78% to 91% over three years
- Led a 6-teacher data working group
Education & Certifications
Google Data Analytics Certificate — Coursera\t2025
BSc Mathematics — National University of Singapore\t2016"""


@pytest.mark.parametrize("path, expected", [(SAMPLE, SAMPLE_DOCX_TEXT), (SAMPLE_B, SAMPLE_B_DOCX_TEXT)],
                         ids=["role-led", "skills-led"])
def test_docx_text_reads_as_the_resume_in_order(path, expected):
    assert docx_text(br.docx_bytes(br.parse_resume(path.read_text(encoding="utf-8")))) == expected


def test_docx_keeps_markup_shaped_text_and_drops_unwritten_sections():
    md = ("# Tom & <Jerry>\nQA · t@j.co\n## Experience\n### QA — Cat & Mouse Co · 2020 – 2021\n"
          "- Cut costs & latency <50ms for \"key\" 'paths'\n"
          "<!--\nTODO: ask user for the metric\n- placeholder bullet\n-->\n- Second bullet\n"
          "<!-- one line note -->\n## Skills: Go & C#\n- Go, C#, AWS\n")
    data = br.docx_bytes(br.parse_resume(md))
    for part in _parts(data).values():
        ET.fromstring(part)
    assert docx_text(data).splitlines() == [
        "Tom & <Jerry>", "QA", "t@j.co", "Experience", "QA — Cat & Mouse Co\t2020 – 2021",
        "- Cut costs & latency <50ms for \"key\" 'paths'", "- Second bullet",
        "Skills: Go & C#", "Go, C#, AWS"]


def test_an_unindented_hard_wrap_continues_its_bullet():
    md = ("# A B\nEngineer · a@b.co\n## Experience\n### Dev — Acme, KL · 2019 – 2021\n"
          "- Cut latency 40% by moving the hot path\nto Redis and batching writes\n- Second bullet\n"
          "- Indented continuation\n  stays with its bullet\n")
    assert _docx_lines(md)[4:] == [
        "Dev — Acme, KL\t2019 – 2021",
        "- Cut latency 40% by moving the hot path to Redis and batching writes",
        "- Second bullet",
        "- Indented continuation stays with its bullet"]


@pytest.mark.parametrize("heading, line", [
    ("Intern — Titik Digital, PJ · 03/2025 – 08/2025", "Intern — Titik Digital, PJ\t03/2025 – 08/2025"),
    ("Intern - Titik Digital - 03/2025 - 08/2025", "Intern — Titik Digital\t03/2025 - 08/2025"),
    ("Intern — Titik Digital, 2025", "Intern — Titik Digital\t2025"),
    ("Intern, Titik Digital (Mar 2025 – Aug 2025)", "Intern, Titik Digital\tMar 2025 – Aug 2025"),
    ("Intern — Titik Digital (Mar 2025 – Aug 2025)", "Intern — Titik Digital\tMar 2025 – Aug 2025"),
    ("Dev — Acme, KL", "Dev — Acme, KL"),
])
def test_heading_forms_put_the_dates_at_the_right_edge(heading, line):
    assert _docx_lines(f"# A B\n## Experience\n### {heading}\n- x\n")[2] == line


def test_docx_is_a_well_formed_package_without_tables_or_drawings(resume):
    parts = _parts(br.docx_bytes(resume))
    for raw in parts.values():
        ET.fromstring(raw)
    content_types = parts["[Content_Types].xml"].decode("utf-8")
    for name in parts:
        if not name.endswith(".rels") and name != "[Content_Types].xml":
            assert f'PartName="/{name}"' in content_types, name
    for rels_name, base in (("_rels/.rels", ""), ("word/_rels/document.xml.rels", "word/")):
        for rel in ET.fromstring(parts[rels_name]):
            if rel.get("TargetMode") != "External":
                assert base + rel.get("Target") in parts, rel.get("Target")
    doc = parts["word/document.xml"].decode("utf-8")
    assert "<w:tbl" not in doc and "<w:drawing" not in doc and "headerReference" not in doc
    assert ET.fromstring(parts["docProps/core.xml"]).findtext("{http://purl.org/dc/elements/1.1/}title") == "Arif Rahman"


A4_MM, MARGIN_MM = (210, 297), 20
TWIPS_PER_MM = 1440 / 25.4
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def test_docx_page_is_a_4_with_20mm_margins_and_dates_at_the_text_edge(resume):
    parts = _parts(br.docx_bytes(resume))
    doc, styles = ET.fromstring(parts["word/document.xml"]), ET.fromstring(parts["word/styles.xml"])
    page, margin = doc.find(f".//{W}pgSz"), doc.find(f".//{W}pgMar")
    assert (int(page.get(W + "w")), int(page.get(W + "h"))) == pytest.approx(
        tuple(mm * TWIPS_PER_MM for mm in A4_MM), abs=2)
    sides = [int(margin.get(W + side)) for side in ("left", "right", "top", "bottom")]
    assert sides == pytest.approx([MARGIN_MM * TWIPS_PER_MM] * 4, abs=2)
    text_edge = int(page.get(W + "w")) - sides[0] - sides[1]
    right_tabs = [int(t.get(W + "pos")) for t in (*doc.iter(W + "tab"), *styles.iter(W + "tab"))
                  if t.get(W + "val") == "right"]
    assert right_tabs and set(right_tabs) == {text_edge}
    assert {s.get(W + "styleId") for s in styles.iter(W + "style")} >= {"Title", "Heading1", "Heading2", "Normal"}


def _parts(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}


class _Links(HTMLParser):

    def __init__(self, html):
        super().__init__()
        self.links, self._open = [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._open = [dict(attrs).get("href"), ""]
            self.links.append(self._open)

    def handle_data(self, data):
        if self._open:
            self._open[1] += data

    def handle_endtag(self, tag):
        if tag == "a":
            self._open = None


@pytest.mark.parametrize("bullet, links", [
    ("see [design (v2)](https://x.io/a/design_(v2).md) now",
     [("https://x.io/a/design_(v2).md", "design (v2)")]),
    ("[Snake](https://en.wikipedia.org/wiki/Snake_(video_game)).",
     [("https://en.wikipedia.org/wiki/Snake_(video_game)", "Snake")]),
    ("Demo at https://x.io/demo/, then done", [("https://x.io/demo/", "x.io/demo")]),
    ("Use <https://example.com/x_y_z> here", [("https://example.com/x_y_z", "example.com/x_y_z")]),
    ("(see https://x.io/a)", [("https://x.io/a", "x.io/a")]),
])
def test_html_urls_become_whole_links_with_their_label(bullet, links):
    html = br.html_str(br.parse_resume(f"# A B\n## Experience\n### Dev — Acme · 2024\n- {bullet}\n"), "chicago")
    assert [tuple(link) for link in _Links(html).links] == links
    assert "&lt;https" not in html


def test_html_labelled_link_shows_only_its_label():
    md = "# A B\n## Projects\n### [Parcel Tracker](https://www.github.com/u/parcel-tracker/) — Laravel · 2025\n"
    html = br.html_str(br.parse_resume(md), "chicago")
    assert '<a href="https://www.github.com/u/parcel-tracker/">Parcel Tracker</a>' in html
    assert 'class="url"' not in html and 'github.com/u/parcel-tracker</span>' not in html


def test_docx_links_are_clickable_and_the_text_stays_plain():
    md = ("# A B\nDev · a@b.co · https://github.com/ab\n## Projects\n"
          "### [Parcel](https://github.com/ab/parcel) — Laravel · 2025\n"
          "- see [write-up](https://x.io/d_(v2).md) and https://x.io/demo\n")
    data = br.docx_bytes(br.parse_resume(md))
    rels = _parts(data)["word/_rels/document.xml.rels"].decode()
    assert re.findall(r'Target="([^"]+)" TargetMode="External"', rels) == [
        "mailto:a@b.co", "https://github.com/ab", "https://github.com/ab/parcel",
        "https://x.io/d_(v2).md", "https://x.io/demo"]
    assert docx_text(data).splitlines() == [
        "A B", "Dev", "a@b.co", "github.com/ab", "Projects",
        "Parcel (github.com/ab/parcel) — Laravel\t2025",
        "- see write-up (x.io/d_(v2).md) and x.io/demo"]


@pytest.mark.parametrize("template", TEMPLATES)
def test_html_each_template(resume, template):
    out = br.html_str(resume, template)
    assert out.lstrip().lower().startswith("<!doctype html>")
    assert _fixture_bullets(SAMPLE)[0] in out
    assert "{{" not in out and "}}" not in out
    assert "<img" not in out
    assert "Cloud &amp; data" in out
    assert not re.search(r"<link[^>]+stylesheet|<script\b|@import|fonts\.googleapis", out)
    assert out.index("<h1>Arif Rahman</h1>") < out.index("arif.rahman@example.com")


def test_html_keeps_a_short_hyphenated_word_whole_but_lets_an_address_wrap():
    md = ("# A B\nDev · a@b.co\n## Summary\nAP lead: e-invoicing and month-end close, see https://my-site.io/e-invoicing-guide "
          "and [my-notes](https://x.io/my-notes) or www.my-site.com\n## Skills\n**Tools:** e-invoicing, month-end close\n")
    for template in TEMPLATES:
        out = br.html_str(br.parse_resume(md), template)
        assert re.search(r"\.nb\s*\{\s*white-space:\s*nowrap", out)
        assert out.count('<span class="nb">e-invoicing</span>') == 2
        assert out.count('<span class="nb">month-end</span>') == 2
        assert not re.search(r'(?:href="[^"]*|class="url"[^>]*>[^<]*|www\.)<span class="nb"', out)
        assert 'class="nb">my-site' not in out and 'class="nb">my-notes' not in out
        assert '<a class="url" href="https://my-site.io/e-invoicing-guide">my-site.io/e-invoicing-guide</a>' in out
        assert '<a href="https://x.io/my-notes">my-notes</a>' in out


@pytest.mark.parametrize("template, sidebar", [
    ("chicago", False), ("executive", False), ("accent-band", False),
    ("corporate-sidebar", True), ("creative-sidebar", True)])
def test_html_sidebar_split(resume, template, sidebar):
    out = br.html_str(resume, template)
    m = re.search(r'<aside\b[^>]*class="[^"]*sidebar[^"]*"[^>]*>(.*?)</aside>', out, re.S)
    skills_in_sidebar = bool(m and "Cloud &amp; data" in m.group(1))
    assert skills_in_sidebar is sidebar
    if sidebar:
        assert "Universiti Malaya" not in m.group(1) and "Moneta Pay" not in m.group(1)


def test_html_escapes_text():
    r = br.parse_resume("# Eve <script>alert(1)</script>\nDev · e@x.io\n## Summary\nI like <b> & \"quotes\"\n")
    out = br.html_str(r, "chicago")
    assert "<script>alert" not in out
    assert "Eve &lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "I like &lt;b&gt; &amp; &quot;quotes&quot;" in out


def test_html_photo_only_when_given(resume, tmp_path):
    png = tmp_path / "me.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    assert re.search(r'<img [^>]*src="data:image/png;base64,', br.html_str(resume, "creative-sidebar", photo=png))
    for template in TEMPLATES:
        assert "<img" in br.html_str(resume, template, photo=png)


def test_html_unknown_template_raises(resume):
    with pytest.raises(ValueError):
        br.html_str(resume, "nope")


@pytest.mark.parametrize("template", TEMPLATES)
def test_skill_groups_keep_the_order_the_markdown_gives(template):
    labels = ["Languages", "How I work", "Spoken"]
    md = ("# A B\n\n## Skills\n**Languages:** Go, Python\n"
          "**How I work:** Claude Code daily; read every diff before committing; write the tests myself\n"
          "**Spoken:** English, Malay\n")
    html = br.html_str(br.parse_resume(md), template)
    pos = [html.index(label) for label in labels]
    assert pos == sorted(pos)


def test_json_resume(resume):
    j = br.json_resume(resume)
    b = j["basics"]
    assert b["name"] == "Arif Rahman" and b["label"] == "Backend Engineer"
    assert b["email"] == "arif.rahman@example.com" and b["phone"] == "+60 12-345 6789"
    assert b["location"]["city"] == "Kuala Lumpur"
    assert {p["network"] for p in b["profiles"]} == {"LinkedIn", "GitHub"}
    assert b["summary"].startswith("Backend engineer with 4 years")
    w0, w1 = j["work"]
    assert (w0["name"], w0["position"], w0["startDate"]) == ("Moneta Pay", "Software Engineer", "2023-03")
    assert "endDate" not in w0
    assert (w1["startDate"], w1["endDate"]) == ("2021-06", "2023-02")
    assert len(w0["highlights"]) == 3
    assert j["skills"][0] == {"name": "Languages", "keywords": ["Go", "Python", "SQL"]}
    assert j["skills"][1]["keywords"][0] == "AWS (EC2, RDS, SQS)"
    assert j["education"] == [{"institution": "Universiti Malaya", "area": "BSc Computer Science",
                               "endDate": "2021"}]
    assert j["certificates"][0]["name"] == "AWS Solutions Architect – Associate"
    json.dumps(j)


def test_json_resume_skills_led_resume():
    j = br.json_resume(br.parse_resume(SAMPLE_B.read_text(encoding="utf-8")))
    assert j["basics"]["profiles"][0]["url"] == "https://linkedin.com/in/meiling-tan-example"
    assert j["basics"]["location"]["city"] == "Singapore"
    assert j["work"][0]["startDate"] == "2017-01" and j["work"][0]["endDate"] == "2025-06"
    assert [s["name"] for s in j["skills"]][0] == "SQL & data cleaning"
    assert j["education"][0]["institution"] == "National University of Singapore"
    assert j["certificates"][0]["issuer"] == "Coursera"


@pytest.mark.parametrize("dates, start, end", [
    ("03/2023 – Present", "2023-03", None),
    ("06/2021 - 02/2023", "2021-06", "2023-02"),
    ("6/2021 — 2/2023", "2021-06", "2023-02"),
    ("Jan 2020 – Mar 2021", "2020-01", "2021-03"),
    ("2019 – 2021", "2019", "2021"),
    ("2019-2021", "2019", "2021"),
    ("2024", "2024", None),
])
def test_json_work_dates(dates, start, end):
    work = _json(f"# A B\n## Experience\n### Dev — Acme · {dates}\n- x\n")["work"][0]
    assert (work["startDate"], work.get("endDate")) == (start, end)


def test_json_project_link_goes_in_url_not_in_the_name():
    md = ("# A B\n## Projects\n### [Parcel Tracker](https://github.com/u/parcel-tracker) — Laravel, Livewire · 2025\n"
          "- Tracks parcels\n")
    assert _json(md)["projects"] == [{
        "name": "Parcel Tracker", "url": "https://github.com/u/parcel-tracker",
        "keywords": ["Laravel", "Livewire"], "startDate": "2025", "highlights": ["Tracks parcels"]}]


def test_json_places_the_sections_json_resume_has_a_field_for():
    md = ("# A B\n## Internships\n### Intern — Acme, KL · 03/2025 – 08/2025\n- Added CSV export\n"
          "## Open Source\n- [laravel/framework #1](https://github.com/laravel/framework/pull/1) — fixed a typo\n"
          "## Awards\nDean's List — UTAR — 2024\n2nd place, Hackathon — 2023\n"
          "## Volunteer Experience\n### Mentor — Code Club · 2024\n- Taught PHP\n"
          "## Education\nBSc Computer Science — UTAR — 2025\nRelevant coursework: Databases, Algorithms\n")
    j = _json(md)
    assert [(w["name"], w["position"], w["startDate"]) for w in j["work"]] == [("Acme", "Intern", "2025-03")]
    assert j["projects"] == [{"name": "laravel/framework #1", "url": "https://github.com/laravel/framework/pull/1",
                              "description": "fixed a typo"}]
    assert j["awards"] == [{"title": "Dean's List", "awarder": "UTAR", "date": "2024"},
                           {"title": "2nd place, Hackathon", "date": "2023"}]
    assert [(v["organization"], v["position"]) for v in j["volunteer"]] == [("Code Club", "Mentor")]
    assert j["education"] == [{"institution": "UTAR", "area": "BSc Computer Science", "endDate": "2025",
                               "courses": ["Databases", "Algorithms"]}]


@pytest.fixture
def md_copy(tmp_path):
    dst = tmp_path / "resumes" / "moneta-backend-v1.md"
    dst.parent.mkdir()
    shutil.copyfile(SAMPLE, dst)
    return dst


def test_cli_writes_next_to_input(md_copy, capsys):
    assert br.main([str(md_copy), "--docx", "--html", "--json", "--template", "accent-band"]) == 0
    printed = [l.strip() for l in capsys.readouterr().out.splitlines()]
    stem = md_copy.with_suffix("")
    for ext in (".docx", ".html", ".json"):
        path = stem.with_suffix(ext)
        assert path.exists() and str(path) in printed
    assert "accent" in stem.with_suffix(".html").read_text(encoding="utf-8")
    assert json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))["basics"]["name"] == "Arif Rahman"
    assert sorted(p.name for p in md_copy.parent.iterdir()) == [
        "moneta-backend-v1.docx", "moneta-backend-v1.html", "moneta-backend-v1.json", "moneta-backend-v1.md"]


def test_cli_out_dir(md_copy, tmp_path, capsys):
    out = tmp_path / "build" / "nested"
    assert br.main([str(md_copy), "--docx", "--out", str(out)]) == 0
    assert (out / "moneta-backend-v1.docx").exists()
    assert not md_copy.with_suffix(".docx").exists()


@pytest.mark.parametrize("stale", [False, True])
def test_cli_pdf_skipped_without_renderer(md_copy, monkeypatch, capsys, stale):
    pdf = md_copy.with_suffix(".pdf")
    if stale:
        pdf.write_bytes(b"%PDF-1.7 old name")
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    assert br.main([str(md_copy), "--pdf", "--template", "executive"]) == 0
    assert SKIP_LINE in capsys.readouterr().out
    assert md_copy.with_suffix(".html").exists() and not pdf.exists()


@pytest.mark.parametrize("argv_tail, needle", [
    (["--docx", "--template", "nope"], "invalid choice"),
    ([], "nothing to build"),
])
def test_cli_bad_args_exit_2(md_copy, capsys, argv_tail, needle):
    with pytest.raises(SystemExit) as exc:
        code = br.main([str(md_copy)] + argv_tail)
        raise SystemExit(code)
    assert exc.value.code == 2
    assert needle in capsys.readouterr().err


@pytest.mark.parametrize("content, message", [
    ("## Experience\n- no name line\n", "no '# Name' line"),
    (None, "cannot read"),
])
def test_cli_unusable_input_exits_2_with_a_message(tmp_path, content, message):
    target = tmp_path / "in.md"
    if content is not None:
        target.write_text(content, encoding="utf-8")
    proc = subprocess.run([sys.executable, str(SCRIPTS / "build_resume.py"), str(target), "--docx"],
                          capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 2
    assert message in proc.stderr and "Traceback" not in proc.stderr
    assert not target.with_suffix(".docx").exists()


def test_cli_missing_photo_exit_2(md_copy, capsys):
    assert br.main([str(md_copy), "--html", "--photo", str(md_copy.parent / "nope.jpg")]) == 2
    assert "photo" in capsys.readouterr().err.lower()


@pytest.fixture
def elsewhere(md_copy, tmp_path, monkeypatch):
    monkeypatch.setenv("JOB_HUNT_DIR", str(tmp_path))
    away = tmp_path / "elsewhere"
    away.mkdir()
    monkeypatch.chdir(away)
    return away


def test_cli_finds_a_workspace_relative_input_and_writes_beside_it(md_copy, elsewhere, capsys):
    assert br.main(["resumes/moneta-backend-v1.md", "--docx"]) == 0
    assert md_copy.with_suffix(".docx").exists() and not list(elsewhere.iterdir())
    assert capsys.readouterr().out.strip() == str(md_copy.with_suffix(".docx"))


def test_cli_json_names_each_section_it_cannot_place(tmp_path, capsys):
    md = tmp_path / "r.md"
    md.write_text("# A B\nDev · a@b.co\n## Interests\n- Chess\n## Experience\n- Freelance bits, no heading\n"
                  "### Dev — Acme · 2024\n- Shipped\n", encoding="utf-8")
    assert br.main([str(md), "--json"]) == 0
    assert capsys.readouterr().err.splitlines() == [
        "note: --json left out section 'Interests': JSON Resume has no field for it",
        "note: --json left out part of section 'Experience': JSON Resume has no field for it"]
    assert "Chess" not in md.with_suffix(".json").read_text(encoding="utf-8")


@pytest.mark.parametrize("browsers_path, expected", [
    ("/opt/pw-browsers", "it looked in PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers;"),
    (None, "it looked in its default cache (PLAYWRIGHT_BROWSERS_PATH is unset);"),
])
def test_cli_pdf_says_how_to_fix_a_playwright_without_chromium(
        md_copy, monkeypatch, capsys, browsers_path, expected):
    if browsers_path is None:
        monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    else:
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", browsers_path)
    mods = _fake_modules([], playwright_ok=False)
    monkeypatch.setattr(br, "optional_import", lambda name: mods["playwright.sync_api"]
                        if name == "playwright.sync_api" else None)
    assert br.main([str(md_copy), "--pdf"]) == 0
    captured = capsys.readouterr()
    assert f"Chromium would not launch (RuntimeError: Executable doesn't exist); {expected} run: playwright install chromium" in captured.out
    assert "playwright (RuntimeError: Executable doesn't exist)" in captured.err


class _FakePage:
    def goto(self, url, wait_until=None):
        page_file = pathlib.Path(url2pathname(urlparse(url).path))
        assert "Arif Rahman" in page_file.read_text(encoding="utf-8")

    def pdf(self, path=None, **kw):
        pathlib.Path(path).write_bytes(b"%PDF-1.7 fake " + kw["format"].encode())


class _FakeBrowser:
    def __init__(self, log):
        self.log = log

    def new_page(self):
        return _FakePage()

    def close(self):
        self.log.append("closed")


def _fake_modules(log, playwright_ok):
    class Chromium:
        def launch(self, **kw):
            if not playwright_ok:
                raise RuntimeError("Executable doesn't exist")
            log.append("playwright")
            return _FakeBrowser(log)

    class _PW:
        chromium = Chromium()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def launch(headless=True, **kw):
        log.append("cloakbrowser")
        return _FakeBrowser(log)

    return {"playwright.sync_api": type("M", (), {"sync_playwright": staticmethod(lambda: _PW())}),
            "cloakbrowser": type("M", (), {"launch": staticmethod(launch)})}


@pytest.mark.parametrize("playwright_ok, backend", [(True, "playwright"), (False, "cloakbrowser")])
def test_cli_pdf_uses_the_first_backend_that_launches_and_closes_it(
        md_copy, monkeypatch, capsys, playwright_ok, backend):
    log = []
    mods = _fake_modules(log, playwright_ok)
    monkeypatch.setattr(br, "optional_import", lambda name: mods.get(name))
    assert br.main([str(md_copy), "--pdf", "--template", "creative-sidebar"]) == 0
    pdf = md_copy.with_suffix(".pdf")
    assert pdf.read_bytes() == b"%PDF-1.7 fake A4" and str(pdf) in capsys.readouterr().out
    assert log[0] == backend and "closed" in log
    assert sorted(p.name for p in md_copy.parent.iterdir()) == ["moneta-backend-v1.md", "moneta-backend-v1.pdf"]


class _PagedPage(_FakePage):
    def __init__(self, pages, calls):
        self.pages, self.calls = pages, calls

    def pdf(self, path=None, **kw):
        self.calls.append(dict(kw))
        pathlib.Path(path).write_bytes(b"%PDF-1.4\n" + b"<< /Type /Page >>\n" * self.pages)


def _root_vars(css):
    block = re.search(r":root\s*\{([^}]*)\}", css, re.S)
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;}]+)", block.group(1))) if block else {}


def _pt_size(value, root, depth=0):
    value = value.strip()
    if depth > 8:
        return None
    m = re.fullmatch(r"var\(\s*(--[\w-]+)\s*(?:,\s*(.+?)\s*)?\)", value, re.S)
    if m:
        raw = root.get(m.group(1)) or m.group(2)
        return _pt_size(raw, root, depth + 1) if raw else None
    m = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*(pt|em|%)", value)
    if not m:
        return None
    n = float(m.group(1))
    if m.group(2) == "pt":
        return n
    body = float(_pt_size(root.get("--body", "10pt"), root, depth + 1) or 10.0)
    return n / 100 * body if m.group(2) == "%" else n * body


def _template_smallest_pt(name):
    css = (br.TEMPLATE_DIR / f"{name}.html").read_text(encoding="utf-8")
    root = _root_vars(css)
    sizes = [pt for raw in re.findall(r"font-size\s*:\s*([^;}]+)", css)
             if (pt := _pt_size(raw, root)) is not None]
    return min(sizes)


@pytest.mark.parametrize("template", TEMPLATES)
def test_every_template_prints_its_smallest_text_at_nine_points_or_more(template):
    assert _template_smallest_pt(template) >= 9


@pytest.mark.parametrize("pages, line", [(1, "PDF: 1 page(s)"), (2, "PDF: 2 page(s)")])
def test_cli_pdf_prints_once_at_full_size_and_reports_the_page_count(
        md_copy, monkeypatch, capsys, pages, line):
    calls = []
    mods = _fake_modules([], playwright_ok=True)
    monkeypatch.setattr(br, "optional_import", lambda name: mods.get(name))
    monkeypatch.setattr(_FakeBrowser, "new_page", lambda self: _PagedPage(pages, calls))
    assert br.main([str(md_copy), "--pdf"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(calls) == 1 and "scale" not in calls[0]
    assert out == [str(md_copy.with_suffix(".pdf")), line]
    assert "printed at" not in "\n".join(out)
    assert md_copy.with_suffix(".pdf").read_bytes().count(b"/Type /Page") == pages


PRINT_RULES = {
    "long tokens wrap": r"\.bullets li[^{]*\{[^}]*overflow-wrap: anywhere",
    "an entry stays whole": r"\.entry \{ break-inside: avoid; \}",
    "ligatures are off": r"\nbody \{[^}]*font-variant-ligatures: none;",
}


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("rule", PRINT_RULES)
def test_template_stylesheet_carries_the_print_rule(template, rule):
    css = (br.TEMPLATE_DIR / f"{template}.html").read_text(encoding="utf-8")
    assert re.search(PRINT_RULES[rule], css), f"{template}: {rule}"


@pytest.mark.parametrize("template", ("corporate-sidebar", "creative-sidebar"))
def test_sidebar_templates_space_a_prose_skill_line_from_the_groups_below_it(template):
    css = (br.TEMPLATE_DIR / f"{template}.html").read_text(encoding="utf-8")
    assert re.search(r"\.line \+ \.skills[^{]*\{[^}]*margin-top", css)


JUNIOR_MD = """# Lim Wei Jie
Junior Software Engineer · Kuala Lumpur, Malaysia · +60 12-345 6789 · weijie.lim@example.com · https://linkedin.com/in/weijie-lim-example · https://github.com/weijie-lim-example

## Summary
Junior software engineer with one year building and maintaining Laravel applications for a logistics SME in Kuala Lumpur. Comfortable across PHP, MySQL and Vue, with a university grounding in assembly language and computer architecture. Looking for a backend-leaning role on a product team.

## Experience
### Junior Software Engineer — Kargo Niaga Sdn Bhd, Kuala Lumpur · 11/2025 – Present
- Built the consignment-note module of the customer portal in Laravel 11 and Livewire, replacing a spreadsheet the operations team emailed around
- Wrote PHPUnit feature tests for the booking and invoicing flows before each release
- Fixed N+1 queries on the shipment list page by adding eager loading and two MySQL indexes
- Review pull requests from the other junior on the team and pair with the senior engineer on deployments to DigitalOcean

### Software Engineering Intern — Titik Digital Sdn Bhd, Petaling Jaya · 03/2025 – 08/2025
- Added CSV export and filtering to an internal inventory dashboard (Laravel, Blade, Alpine.js)
- Migrated the contact form from a PHP mail script to a queued Laravel job with retry
- Documented the local setup in the README so the next intern could start on day one

## Projects
### [Parcel Tracker](https://github.com/weijie-lim-example/parcel-tracker) — Laravel, Livewire, MySQL · 2025
- Multi-courier parcel tracking app that polls courier APIs on a schedule and emails status changes
- Uses queued jobs, rate limiting and a small REST API consumed by a Vue 3 front end

### asm-snake — x86 Assembly (NASM), DOSBox · 2024
https://github.com/weijie-lim-example/asm_snake
- Snake game written in 16-bit x86 assembly for the Computer Organisation and Assembly Language course
- Handles keyboard interrupts and draws directly to video memory; see the [write-up](https://github.com/weijie-lim-example/asm_snake/blob/main/docs/design_(v2).md)

## Skills
**Languages:** PHP, JavaScript, TypeScript, SQL, x86 Assembly · **Frameworks:** Laravel, Livewire, Vue 3, Tailwind CSS · **Tools:** MySQL, Git, GitHub Actions, Docker, PHPUnit, Claude Code

## Education
BSc (Hons) Computer Science — Universiti Tunku Abdul Rahman — 2025
Relevant coursework: Computer Organisation and Assembly Language, Data Structures, Database Systems, Web Application Development
"""


browser = pytest.mark.browser


class Printed:

    def __init__(self, pdf, pages):
        self.pdf, self.count = pdf, pages
        reader = _pypdf().PdfReader(pdf)
        self.pages = [[ln.strip() for ln in page.extract_text().splitlines()] for page in reader.pages]
        self.lines = [ln for page in self.pages for ln in page]
        self.size = tuple(float(v) for v in reader.pages[0].mediabox[2:])


def _pypdf():
    if os.environ.get("JH_REQUIRE_BROWSER"):
        import pypdf
        return pypdf
    return pytest.importorskip("pypdf")


def _print(html, directory, name="printed"):
    _pypdf()
    out, fit = directory / f"{name}.pdf", {}
    if br.render_pdf(html, out, fit=fit) is None:
        message = "no Chromium backend can launch here"
        if os.environ.get("JH_REQUIRE_BROWSER"):
            pytest.fail(message)
        pytest.skip(message)
    return Printed(out, fit["pages"])


def _print_resume(md, template, directory, name="printed"):
    return _print(br.html_str(br.parse_resume(md), template), directory, name)


def _with_style(html, css):
    return html.replace("</head>", f"<style>{css}</style></head>", 1)


def _skills_first(md):
    skills = re.search(r"\n## Skills\n.*?(?=\n## |\Z)", md, re.S).group(0)
    return md.replace(skills, "", 1).replace("\n## Summary", skills.rstrip("\n") + "\n\n## Summary", 1)


@pytest.fixture(scope="module")
def printed_by_template(tmp_path_factory):
    md = _skills_first(JUNIOR_MD)
    return {t: _print_resume(md, t, tmp_path_factory.mktemp(t)) for t in TEMPLATES}


@pytest.fixture(scope="module", params=[(t, n) for t in ("chicago", "accent-band") for n in (5, 6)],
                ids=lambda p: f"{p[0]}-{p[1]}-contacts")
def contact_pdf(request, tmp_path_factory):
    template, count = request.param
    md = JUNIOR_MD.replace(" · https://github.com/weijie-lim-example\n", " · https://github.com/weijie-lim-example"
                           + " · https://weijie-lim-example.dev/portfolio" * (count - 5) + "\n", 1)
    return _print_resume(md, template, tmp_path_factory.mktemp(template))


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_pdf_of_a_thin_junior_resume_is_one_a4_page(printed_by_template, template):
    printed = printed_by_template[template]
    assert printed.count == 1 and len(printed.pages) == 1
    assert printed.size == pytest.approx((595.3, 841.9), abs=1)


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_pdf_text_layer_starts_with_the_name(printed_by_template, template):
    assert printed_by_template[template].lines[0] == "Lim Wei Jie"


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_pdf_text_layer_shows_link_labels_and_short_bare_urls(printed_by_template, template):
    text = "".join(printed_by_template[template].lines).replace(" ", "")   # a long URL wraps at a hyphen
    assert "ParcelTracker" in text and "write-up" in text
    assert "github.com/weijie-lim-example/parcel-tracker" not in text
    assert "github.com/weijie-lim-example/asm_snake/blob/main/docs/design_(v2).md" not in text
    assert "github.com/weijie-lim-example/asm_snake" in text


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_pdf_link_annotations_carry_the_project_urls(printed_by_template, template):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open(printed_by_template[template].pdf)
    uris = {link.get("uri") for page in doc for link in page.get_links()}
    doc.close()
    assert "https://github.com/weijie-lim-example/parcel-tracker" in uris
    assert "https://github.com/weijie-lim-example/asm_snake/blob/main/docs/design_(v2).md" in uris


CONTACT_MDS = [
    ("resume-sample", SAMPLE.read_text(encoding="utf-8")),
    ("resume-sample-b", SAMPLE_B.read_text(encoding="utf-8")),
    ("junior-persona", JUNIOR_MD),
    ("long-linkedin", "# Lim Wei Jie\nSenior Software Engineer · Kuala Lumpur · +60 12-345 6789 · a@b.co · "
                      "https://linkedin.com/in/lim-wei-jie-software-engineer\n## Summary\nHi.\n"),
]

CONTACT_BOUNDS_JS = """() => {
  const rows = [...document.querySelectorAll("ul.contact")];
  const out = [];
  for (const ul of rows) {
    const box = ul.closest(".sidebar") || ul;
    const right = box.getBoundingClientRect().right;
    for (const li of ul.children) {
      if (!li.querySelector("a")) continue;
      out.push({
        text: li.innerText,
        boxRight: Math.round(right),
        aRight: Math.round(li.querySelector("a").getBoundingClientRect().right),
        liScrollW: li.scrollWidth,
        liClientW: li.clientWidth,
      });
    }
  }
  return out;
}"""

ID_WIDTH_JS = """() => Math.round(document.querySelector("header .id").getBoundingClientRect().width)"""


@pytest.fixture(scope="module")
def chromium_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    pw = sync_api.sync_playwright().start()
    try:
        browser = pw.chromium.launch()
    except Exception as e:
        pw.stop()
        message = f"no Chromium backend can launch here: {e}"
        if os.environ.get("JH_REQUIRE_BROWSER"):
            pytest.fail(message)
        pytest.skip(message)
    page = browser.new_page(viewport={"width": 688, "height": 1000})
    yield page
    browser.close()
    pw.stop()


@browser
@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("name, md", CONTACT_MDS, ids=[case[0] for case in CONTACT_MDS])
def test_contact_links_stay_inside_their_container(chromium_page, name, md, template):
    chromium_page.set_content(br.html_str(br.parse_resume(md), template), wait_until="load")
    chromium_page.emulate_media(media="print")
    over = [row for row in chromium_page.evaluate(CONTACT_BOUNDS_JS)
            if row["aRight"] > row["boxRight"] or row["liScrollW"] > row["liClientW"]]
    assert not over, f"{name} [{template}]: {over}"


def _main_html(md, template, photo=None):
    try:
        src = subprocess.check_output(
            ["git", "-C", str(ROOT), "show", "main:skills/job-hunting/scripts/build_resume.py"],
            text=True, encoding="utf-8", stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("no main branch here to compare the executive header against")
    ns = {"__file__": str(SCRIPTS / "build_resume.py"), "__name__": "main_build_resume"}
    exec(compile(src, "main_build_resume.py", "exec"), ns)
    return ns["html_str"](ns["parse_resume"](md), template, photo)


@browser
def test_executive_header_keeps_the_contact_column_from_squeezing_the_id(chromium_page, tmp_path):
    photo = tmp_path / "photo.png"
    photo.write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))
    for photo_path in (None, photo):
        chromium_page.set_content(br.html_str(br.parse_resume(JUNIOR_MD), "executive", photo_path),
                                  wait_until="load")
        chromium_page.emulate_media(media="print")
        width = chromium_page.evaluate(ID_WIDTH_JS)
        chromium_page.set_content(_main_html(JUNIOR_MD, "executive", photo_path), wait_until="load")
        chromium_page.emulate_media(media="print")
        assert width == chromium_page.evaluate(ID_WIDTH_JS)


def _reading(printed):
    lines = [ln for ln in printed.lines if ln.casefold() != "contact"]
    return re.sub(r"[^a-z0-9]", "", "".join(lines).casefold())


@browser
@pytest.mark.parametrize("template", [t for t in TEMPLATES if t != "chicago"])
def test_every_template_prints_the_same_words_in_the_same_order(printed_by_template, template):
    expected, got = _reading(printed_by_template["chicago"]), _reading(printed_by_template[template])
    at = next((i for i, (a, b) in enumerate(zip(expected, got)) if a != b), min(len(expected), len(got)))
    assert got == expected, f"{template} departs from chicago at: …{expected[at:at + 40]} vs …{got[at:at + 40]}"


_PADS = random.Random(7)
_WORDS = [f"{'w' * _PADS.randint(1, 25)} e-invoicing" for _ in range(120)]
HYPHEN_RESUME = f"# A B\nDev · a@b.co\n## Summary\n{' '.join(_WORDS)}\n## Skills\n**Tools:** {', '.join(_WORDS)}\n"


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_pdf_keeps_a_hyphenated_word_whole_at_the_end_of_a_line(template, tmp_path):
    html = br.html_str(br.parse_resume(HYPHEN_RESUME), template)
    loose = _print(_with_style(html, ".nb { white-space: normal !important; }"), tmp_path, "loose")
    assert any(ln.endswith("e-") for ln in loose.lines)
    printed = _print(html, tmp_path)
    assert not [ln for ln in printed.lines if ln.endswith("e-")]
    assert sum(ln.count("e-invoicing") for ln in printed.lines) == 240


LIGATURE_WORDS = "office fluffy affluent final flows filtering"
LIGATURE_FONTS = ("Helvetica Neue", "Avenir Next", "Baskerville", "Palatino", "Times", "Helvetica",
                  "Liberation Serif", "Liberation Sans", "DejaVu Serif", "DejaVu Sans", "Noto Serif",
                  "Noto Sans", "serif", "sans-serif")
LIGATURE_RESUME = f"""# Lim Wei Jie
Engineer · w@j.co
## Summary
{LIGATURE_WORDS}.
## Experience
### Engineer — Acme, KL · 2024
- Cut the {LIGATURE_WORDS} queue
"""


def _has_ligature_glyph(text):
    return any("ﬀ" <= ch <= "ﬆ" for ch in text)


@pytest.fixture(scope="module")
def ligating_font(tmp_path_factory):
    html = "<body style='font-size:14pt;font-variant-ligatures:normal'>" + "".join(
        f"<p style=\"font-family:'{font}'\">{i} {LIGATURE_WORDS}</p>" for i, font in enumerate(LIGATURE_FONTS))
    lines = _print(html, tmp_path_factory.mktemp("probe"), "probe").lines
    for line in lines:
        index, _, text = line.partition(" ")
        if index.isdigit() and _has_ligature_glyph(text):
            return LIGATURE_FONTS[int(index)]
    pytest.skip("no installed font turns fi/fl into a ligature glyph the text layer shows")


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_pdf_text_layer_has_no_ligature_glyphs(ligating_font, template, tmp_path):
    html = _with_style(br.html_str(br.parse_resume(LIGATURE_RESUME), template),
                       f"body, body * {{ font-family: '{ligating_font}' !important; }}")
    forced = _print(_with_style(html, "body * { font-variant-ligatures: normal !important; }"), tmp_path, "forced")
    assert _has_ligature_glyph(" ".join(forced.lines)), "the font must ligate when ligatures are on"
    printed = _print(html, tmp_path)
    text = " ".join(printed.lines)
    assert not _has_ligature_glyph(text)
    assert all(word in text for word in LIGATURE_WORDS.split())


LONG_TOKEN = "averyveryverylongunbrokenwordwithoutspaces_" * 6   # no f-pair: ligatures cannot alter it


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_a_token_longer_than_the_line_wraps_inside_the_page(template, tmp_path):
    md = (f"# A B\nDev · a@b.co\n## Experience\n### Dev — Acme · 2024\n- Renamed {LONG_TOKEN} across the repo\n")
    printed = _print_resume(md, template, tmp_path)
    assert LONG_TOKEN in "".join(printed.lines)
    assert not [ln for ln in printed.lines if LONG_TOKEN in ln]
    assert max(len(ln) for ln in printed.lines) < len(LONG_TOKEN)


def _long_resume(entries=14):
    out = ["# A B", "Dev · a@b.co", "## Experience"]
    for n in range(1, entries + 1):
        out.append(f"### Role{n:02d} — Company{n:02d} · 20{10 + n:02d}")
        out += [f"- Entry{n:02d} bullet{b} " + "shipped a measurable change across the whole platform " * 2
                for b in range(1, 3 + n % 3)]
        out.append(f"- Entry{n:02d} closing")
    return "\n".join(out) + "\n"


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_an_entry_never_splits_across_pages(template, tmp_path):
    printed = _print_resume(_long_resume(), template, tmp_path)
    assert printed.count >= 2
    page_of = lambda needle: next(i for i, page in enumerate(printed.pages) if any(needle in ln for ln in page))  # noqa: E731
    split = [n for n in range(1, 15) if page_of(f"Role{n:02d}") != page_of(f"Entry{n:02d} closing")]
    assert not split, f"entries {split} start and end on different pages"


@browser
def test_accent_band_name_and_body_text_share_one_left_edge(tmp_path):
    out = tmp_path / "band.pdf"
    if br.render_pdf(br.html_str(br.parse_resume(JUNIOR_MD), "accent-band"), out) is None:
        pytest.skip("no Chromium backend can launch here")
    left = {}

    def visit(text, cm, tm, font_dict, font_size):
        for start in ("Lim Wei Jie", "Junior software engineer with"):
            if text.strip().startswith(start):
                left.setdefault(start, tm[4] * cm[0] + tm[5] * cm[2] + cm[4])

    _pypdf().PdfReader(out).pages[0].extract_text(visitor_text=visit)
    assert left["Lim Wei Jie"] == pytest.approx(left["Junior software engineer with"], abs=0.5)


@browser
def test_pdf_contact_block_has_no_separator_at_either_end_of_a_line(contact_pdf):
    lines = contact_pdf.lines
    assert not [ln for ln in lines if ln and set(ln) <= set("|·• ")]
    assert not [ln for ln in lines if ln.startswith(("|", "·")) or ln.endswith(("|", "·"))]
