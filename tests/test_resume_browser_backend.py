import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import build_resume as br  # noqa: E402

SAMPLE = FIXTURES / "resume-sample.md"

FAKE_BROWSER = """import pathlib, sys
out = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--print-to-pdf="))
pathlib.Path(out).write_bytes(b"%PDF-1.4\\n<< /Type /Page >>\\n")
"""


@pytest.fixture
def md_copy(tmp_path):
    dst = tmp_path / "resumes" / "moneta-backend-v1.md"
    dst.parent.mkdir()
    dst.write_bytes(SAMPLE.read_bytes())
    return dst


def _fake_browser(directory):
    script = directory / "fake_browser.py"
    script.write_text(FAKE_BROWSER, encoding="utf-8")
    if os.name == "nt":
        exe = directory / "fake_browser.cmd"
        exe.write_text(f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        exe = directory / "fake_browser.sh"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    return exe


def test_pdf_falls_back_to_the_installed_browser(md_copy, monkeypatch, capsys):
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.setenv("JH_BROWSER", str(_fake_browser(md_copy.parent)))
    assert br.main([str(md_copy), "--pdf"]) == 0
    pdf = md_copy.with_suffix(".pdf")
    assert capsys.readouterr().out.splitlines() == [str(pdf), "PDF: 1 page(s)"]
    assert pdf.read_bytes() == b"%PDF-1.4\n<< /Type /Page >>\n"


def test_pdf_skipped_names_the_browser_option(md_copy, monkeypatch, capsys):
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.setenv("JH_BROWSER", str(md_copy.parent / "missing-browser"))
    assert br.main([str(md_copy), "--pdf"]) == 0
    out = capsys.readouterr().out
    assert "PDF skipped" in out and "install Chrome or Edge" in out
    assert md_copy.with_suffix(".html").exists() and not md_copy.with_suffix(".pdf").exists()


@pytest.mark.browser
def test_real_installed_browser_prints_one_a4_page(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("JH_BROWSER", raising=False)
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    browser = br._find_browser()
    if browser is None:
        pytest.skip("no installed Chrome, Edge or Chromium found")
    monkeypatch.setenv("JH_BROWSER", str(browser))
    assert br.main([str(SAMPLE), "--pdf", "--template", "chicago", "--out", str(tmp_path)]) == 0
    assert "PDF: 1 page(s)" in capsys.readouterr().out
    reader = pytest.importorskip("pypdf").PdfReader(tmp_path / "resume-sample.pdf")
    assert len(reader.pages) == 1
    assert tuple(round(float(v)) for v in reader.pages[0].mediabox[2:]) == (595, 842)
    assert "Arif Rahman" in reader.pages[0].extract_text()