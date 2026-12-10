import os
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import build_resume as br  # noqa: E402

SAMPLE = FIXTURES / "resume-sample.md"
TEMPLATES = br.TEMPLATES
AUTOFIT = br.TEMPLATE_DIR / "autofit.js"
INJECTED = f"<script>{AUTOFIT.read_text(encoding='utf-8')}</script>\n"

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
**Languages:** PHP, JavaScript, TypeScript, SQL, x86 Assembly · **Frameworks:** Laravel, Livewire, Vue 3, Tailwind CSS · **Tools:** MySQL, Git, GitHub Actions, Docker, PHPUnit, [CC]

## Education
BSc (Hons) Computer Science — Universiti Tunku Abdul Rahman — 2025
Relevant coursework: Computer Organisation and Assembly Language, Data Structures, Database Systems, Web Application Development
"""

EXTRA_PROJECTS = """
### Inventory Sync Service — Laravel, MySQL, Redis · 2024
- Built a nightly stock-sync job that reconciles three warehouses against the storefront catalogue
- Added idempotent retries and a dead-letter table so failed rows can be replayed without duplicates
- Wrote feature tests covering partial failures and timezone edges around the daily cut-off

### Expense Splitter — Vue 3, TypeScript, Supabase · 2023
- Small group-expense app with optimistic updates and offline drafts stored in IndexedDB
- Row-level security policies keep each group's records private while sharing one database
- Deployed on Vercel with preview builds per pull request and a seeded demo account

### Shift Rota Planner — Laravel, Livewire, MySQL · 2023
- Rota builder for a 40-person retail team with conflict warnings and swap requests
- Exports the weekly rota to PDF and iCal so managers can print or subscribe
- Cache-aware queries keep the planner responsive on a shared cPanel host

### Conference Talk Tracker — Vue 3, Supabase · 2022
- Tracks CFP deadlines and talk submissions for a regional developer meetup
- Email reminders run on a scheduled edge function with retry and audit logging
- Small public API exposes accepted talks for the meetup website to embed
"""

browser = pytest.mark.browser


def _long_md():
    return JUNIOR_MD.replace("\n## Skills\n", EXTRA_PROJECTS + "\n## Skills\n", 1)


def _without(html):
    assert INJECTED in html
    return html.replace(INJECTED, "", 1)


def _print(html, directory, name):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        if os.environ.get("JH_REQUIRE_BROWSER"):
            pytest.fail("playwright is not installed")
        pytest.skip("playwright is not installed")
    directory.mkdir(parents=True, exist_ok=True)
    html_path, pdf_path = directory / f"{name}.html", directory / f"{name}.pdf"
    html_path.write_text(html, encoding="utf-8")
    try:
        with sync_playwright() as pw:
            page = pw.chromium.launch(headless=True).new_page()
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            page.pdf(path=str(pdf_path), format="A4", print_background=True, prefer_css_page_size=True)
            k = page.evaluate("document.documentElement.getAttribute('data-autofit')")
            page.context.browser.close()
    except Exception as exc:  # noqa: BLE001
        if os.environ.get("JH_REQUIRE_BROWSER"):
            pytest.fail(f"no Chromium backend can launch here: {exc}")
        pytest.skip(f"no Chromium backend can launch here: {exc}")
    return pdf_path, k


def _pages(pdf):
    pypdf = pytest.importorskip("pypdf")
    return len(pypdf.PdfReader(str(pdf)).pages)


def _k(k):
    assert k and k.startswith("k="), k
    return float(k.split("=", 1)[1])


def _fills(pdf):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open(pdf)
    try:
        return [max((b[3] for b in page.get_text("blocks")), default=0) / page.rect.height for page in doc]
    finally:
        doc.close()


def _text(pdf):
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(str(pdf))
    return re.sub(r"\s+", "", "".join(page.extract_text() or "" for page in reader.pages))


@pytest.mark.parametrize("template", TEMPLATES)
def test_html_str_inlines_the_autofit_script_once(template):
    html = br.html_str(br.parse_resume(SAMPLE.read_text(encoding="utf-8")), template)
    assert html.count(INJECTED) == 1
    assert html.index(INJECTED) < html.index("</body>")


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_junior_resume_prints_to_one_page(tmp_path, template):
    pdf, k = _print(br.html_str(br.parse_resume(JUNIOR_MD), template), tmp_path, template)
    assert _pages(pdf) == 1
    assert 0.85 <= _k(k) <= 1.0


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_short_resume_keeps_the_authored_spacing(tmp_path, template):
    html = br.html_str(br.parse_resume(SAMPLE.read_text(encoding="utf-8")), template)
    with_script, k = _print(html, tmp_path, f"{template}-with")
    without, _ = _print(_without(html), tmp_path, f"{template}-without")
    assert _k(k) == pytest.approx(1.0)
    assert _fills(with_script)[0] == pytest.approx(_fills(without)[0], abs=0.01)


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_a_resume_around_one_and_a_half_pages_keeps_two_pages(tmp_path, template):
    pdf, k = _print(br.html_str(br.parse_resume(_long_md()), template), tmp_path, template)
    assert _pages(pdf) == 2
    assert _k(k) == pytest.approx(1.0)


@browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_the_text_layer_is_identical_with_and_without_the_script(tmp_path, template):
    html = br.html_str(br.parse_resume(JUNIOR_MD), template)
    with_script, _ = _print(html, tmp_path, f"{template}-with")
    without, _ = _print(_without(html), tmp_path, f"{template}-without")
    assert _text(with_script) == _text(without)
