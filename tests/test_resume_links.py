import io
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_resume as br  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_part(data, name):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(name).decode("utf-8")


def _docx_lines(md):
    lines = []
    for p in ET.fromstring(_docx_part(br.docx_bytes(br.parse_resume(md)), "word/document.xml")).iter(f"{W}p"):
        parts = []
        for run in p.iter(f"{W}r"):
            for el in run:
                if el.tag == f"{W}t":
                    parts.append(el.text or "")
                elif el.tag == f"{W}tab":
                    parts.append("\t")
                elif el.tag in (f"{W}br", f"{W}cr"):
                    parts.append("\n")
        lines.append("".join(parts))
    return lines


TEMPLATES = ("chicago", "executive", "corporate-sidebar", "accent-band", "creative-sidebar")


def _html(md, template="chicago"):
    return br.html_str(br.parse_resume(md), template)


def _visible(html):
    return re.sub(r'href="[^"]*"', "", html.split("<body", 1)[-1])


LABELLED = ("# A B\n## Projects\n### [Parcel Tracker](https://github.com/u/parcel-tracker) — Laravel · 2025\n"
            "- see the [write-up](https://github.com/u/asm/blob/main/docs/design_(v2).md) first\n")
BARE = "# A B\n## Summary\nDemo at https://www.x.io/demo/ today\n"
CONTACT = ("# A B\nDev · Kuala Lumpur · +60 12-345 6789 · a@b.co · "
           "https://www.linkedin.com/in/ab · https://github.com/ab\n")


def test_html_labelled_links_show_only_their_labels():
    html = _html(LABELLED)
    assert '<a href="https://github.com/u/parcel-tracker">Parcel Tracker</a>' in html
    assert '<a href="https://github.com/u/asm/blob/main/docs/design_(v2).md">write-up</a>' in html
    visible = _visible(html)
    assert "github.com" not in visible and "https://" not in visible and 'class="url"' not in visible


def test_html_bare_and_url_labelled_links_show_the_short_address():
    html = _html(BARE)
    assert '<a class="url" href="https://www.x.io/demo/">x.io/demo</a>' in html
    same = _html("# A B\n## Summary\nSee [https://www.x.io/demo/](https://www.x.io/demo/)\n")
    assert '<a class="url" href="https://www.x.io/demo/">x.io/demo</a>' in same


def test_docx_labelled_links_show_the_label_then_the_short_address():
    md = LABELLED
    data = br.docx_bytes(br.parse_resume(md))
    text = "\n".join(_docx_lines(md))
    assert "Parcel Tracker (github.com/u/parcel-tracker)" in text
    assert "write-up (github.com/u/asm/blob/main/docs/design_(v2).md)" in text
    assert "https://" not in text
    rels = _docx_part(data, "word/_rels/document.xml.rels")
    assert 'Target="https://github.com/u/parcel-tracker" TargetMode="External"' in rels


def test_docx_bare_urls_show_the_short_address():
    text = "\n".join(_docx_lines(BARE))
    assert "x.io/demo" in text
    assert "https://" not in text


@pytest.mark.parametrize("template", TEMPLATES)
def test_contact_html_puts_plain_items_first_and_short_links_on_a_second_line(template):
    html = _html(CONTACT, template)
    rows = re.findall(r'<ul class="contact">(.*?)</ul>', html)
    assert len(rows) == 1
    items = re.split(r"(?=<li\b)", rows[0])[1:]
    assert len(items) == 6
    assert ["contact-break" in item for item in items] == [False] * 3 + [True] + [False] * 2
    assert re.fullmatch(r'<li\b[^>]*></li>', items[3])
    plain, links = "".join(items[:3]), "".join(items[4:])
    assert "Kuala Lumpur" in plain and "+60 12-345 6789" in plain and "a@b.co" in plain
    assert "linkedin.com" not in plain and "github.com" not in plain
    assert "linkedin.com/in/ab" in links and "github.com/ab" in links
    assert "https://" not in re.sub(r'href="[^"]*"', "", links)
    assert all('class="nb' in item for item in items[:3] + items[4:])


def test_contact_docx_puts_plain_items_first_and_short_links_on_a_second_line():
    lines = _docx_lines(CONTACT)
    assert lines[2] == "Kuala Lumpur | +60 12-345 6789 | a@b.co"
    assert lines[3] == "linkedin.com/in/ab | github.com/ab"
    assert "https://" not in "\n".join(lines)