import os
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FONT_DIR = ROOT / "skills" / "job-hunting" / "assets" / "fonts"
SCENARIO = pathlib.Path(__file__).resolve().parent / "fixtures" / "scenarios" / "persona-junior-software-engineer-resume.md"
sys.path.insert(0, str(SCRIPTS))

import build_resume as br  # noqa: E402

TEMPLATES = ("chicago", "executive", "corporate-sidebar", "accent-band", "creative-sidebar")
FONT_FILES = (
    "Inter-Regular.woff2",
    "Inter-Italic.woff2",
    "Inter-SemiBold.woff2",
    "Inter-SemiBoldItalic.woff2",
    "SourceSerif4-Regular.woff2",
    "SourceSerif4-Italic.woff2",
    "SourceSerif4-SemiBold.woff2",
    "SourceSerif4-SemiBoldItalic.woff2",
)
DATA_URI = re.compile(r'src: url\(data:font/woff2;base64,[A-Za-z0-9+/=]+\) format\("woff2"\);')


@pytest.fixture(scope="module")
def resume():
    return br.parse_resume(SCENARIO.read_text(encoding="utf-8"))


@pytest.mark.parametrize("template", TEMPLATES)
def test_every_template_inlines_both_bundled_families(resume, template):
    html = br.html_str(resume, template)
    assert html.count("@font-face") == 8
    assert html.count('@font-face { font-family: "Inter";') == 4
    assert html.count('@font-face { font-family: "Source Serif 4";') == 4
    assert len(DATA_URI.findall(html)) == 8


def test_font_files_exist_and_stay_within_the_size_budget():
    files = [FONT_DIR / name for name in FONT_FILES]
    assert [path for path in files if not path.is_file()] == []
    assert (FONT_DIR / "OFL-Inter.txt").is_file()
    assert (FONT_DIR / "OFL-SourceSerif4.txt").is_file()
    assert sum(path.stat().st_size for path in files) <= 400_000


def _print(html, out):
    fit = {}
    if br.render_pdf(html, out, fit=fit) is None:
        message = "no Chromium backend can launch here"
        if os.environ.get("JH_REQUIRE_BROWSER"):
            pytest.fail(message)
        pytest.skip(message)
    return out


@pytest.fixture(scope="module")
def printed(resume, tmp_path_factory):
    directory = tmp_path_factory.mktemp("fonts")
    return {template: _print(br.html_str(resume, template), directory / f"{template}.pdf")
            for template in TEMPLATES}


@pytest.mark.browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_printed_pdf_embeds_only_the_bundled_families(printed, template):
    pymupdf = pytest.importorskip("pymupdf")
    document = pymupdf.open(printed[template])
    fonts = [font for page in document for font in page.get_fonts()]
    assert fonts
    for font in fonts:
        name, kind = font[3], font[2]
        base = re.sub(r"^[A-Z]{6}\+", "", name)
        assert kind != "Type3", f"{template} embeds Type3 font {name}"
        assert base.startswith(("Inter", "SourceSerif4")), f"{template} embeds {name} ({kind})"


BOLD_ITALIC_MD = """# Jane Doe
Engineer · KL · jane@example.com

## Experience

### *Lead* Engineer — *Acme* Corp · 2024 – Present
- Built ***bold italic*** systems with *care* and **tests**.
"""


@pytest.mark.browser
@pytest.mark.parametrize("template", TEMPLATES)
def test_bold_italic_text_embeds_no_type3_font(tmp_path, template):
    pymupdf = pytest.importorskip("pymupdf")
    pdf = _print(br.html_str(br.parse_resume(BOLD_ITALIC_MD), template), tmp_path / f"{template}.pdf")
    document = pymupdf.open(pdf)
    fonts = [font for page in document for font in page.get_fonts()]
    assert fonts
    assert not [font[3] for font in fonts if font[2] == "Type3"]
    assert any("semiboldit" in font[3].lower() for font in fonts)
