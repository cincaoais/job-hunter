import io
import pathlib
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
SAMPLE = pathlib.Path(__file__).resolve().parent / "fixtures" / "resume-sample.md"
sys.path.insert(0, str(SCRIPTS))

import build_resume as br  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WORD_BLUE = "1F3864"
ACCENT = "334155"
MUTED = "555555"


def _parts():
    data = br.docx_bytes(br.parse_resume(SAMPLE.read_text(encoding="utf-8")))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


def _style(styles, style_id):
    return next(s for s in styles.iter(W + "style") if s.get(W + "styleId") == style_id)


def _text(paragraph):
    return "".join(t.text or "" for t in paragraph.iter(W + "t"))


def test_section_headings_are_uppercase_by_property_and_keep_their_plain_text():
    parts = _parts()
    styles = ET.fromstring(parts["word/styles.xml"])
    doc = ET.fromstring(parts["word/document.xml"])
    heading = _style(styles, "Heading1")
    rpr = heading.find(W + "rPr")
    assert rpr.find(W + "caps") is not None
    assert rpr.find(W + "color") is None or rpr.find(W + "color").get(W + "val") != WORD_BLUE
    assert int(rpr.find(W + "sz").get(W + "val")) >= 21
    assert int(rpr.find(W + "spacing").get(W + "val")) > 0
    border = heading.find(f"{W}pPr/{W}pBdr/{W}bottom")
    assert border.get(W + "color") == ACCENT
    paragraphs = [p for p in doc.iter(W + "p")
                  if (p.find(f"{W}pPr/{W}pStyle") is not None
                      and p.find(f"{W}pPr/{W}pStyle").get(W + "val") == "Heading1")]
    assert paragraphs
    assert {_text(p) for p in paragraphs} >= {"Summary", "Experience"}
    assert all(not _text(p).isupper() for p in paragraphs)


def test_the_accent_is_only_the_section_rule_and_word_blue_is_gone():
    parts = _parts()
    styles = parts["word/styles.xml"].decode("utf-8")
    doc = parts["word/document.xml"].decode("utf-8")
    assert WORD_BLUE not in styles and WORD_BLUE not in doc
    assert f'w:color="{ACCENT}"' in styles
    assert ACCENT not in doc


def test_no_tables_headers_or_footers_are_added():
    parts = _parts()
    doc = parts["word/document.xml"].decode("utf-8")
    assert "<w:tbl" not in doc and "<w:tblPr" not in doc
    assert "headerReference" not in doc and "footerReference" not in doc
    assert not [name for name in parts if re.match(r"word/(header|footer)", name)]


def test_dates_stay_at_the_right_text_edge_in_muted_gray():
    parts = _parts()
    styles = ET.fromstring(parts["word/styles.xml"])
    doc = ET.fromstring(parts["word/document.xml"])
    page, margin = doc.find(f".//{W}pgSz"), doc.find(f".//{W}pgMar")
    edge = (int(page.get(W + "w")) - int(margin.get(W + "left"))
            - int(margin.get(W + "right")))
    tabs = [int(t.get(W + "pos")) for t in (*doc.iter(W + "tab"), *styles.iter(W + "tab"))
            if t.get(W + "val") == "right"]
    assert tabs and set(tabs) == {edge}
    date_runs = [r for r in doc.iter(W + "r")
                 if re.fullmatch(r"\d{2}/\d{4} [–-] (Present|\d{2}/\d{4})", _run_text(r))]
    assert date_runs
    assert all(r.find(W + "rPr").find(W + "color").get(W + "val") == MUTED for r in date_runs)
    assert all(r.find(W + "rPr").find(W + "b").get(W + "val") == "0" for r in date_runs)


def test_body_text_is_ten_point_or_larger_calibri_near_black():
    parts = _parts()
    styles = ET.fromstring(parts["word/styles.xml"])
    defaults = styles.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr")
    normal = _style(styles, "Normal")
    assert int(defaults.find(W + "sz").get(W + "val")) >= 20
    assert int(normal.find(W + "rPr").find(W + "sz").get(W + "val")) >= 20
    assert defaults.find(W + "rFonts").get(W + "ascii") == "Calibri"
    assert defaults.find(W + "color").get(W + "val") == "1A1A1A"


def _run_text(run):
    return "".join(t.text or "" for t in run.iter(W + "t"))