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
PDF_BYTES = b"%PDF-1.4\n<< /Type /Page >>\n"

FAKE_BROWSER = """import pathlib, sys
out = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--print-to-pdf="))
pathlib.Path(out).write_bytes(b"%PDF-1.4\\n<< /Type /Page >>\\n")
"""

STRICT_BROWSER = """import pathlib, sys
out = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--print-to-pdf="))
path = pathlib.Path(out)
if not path.is_absolute():
    sys.stderr.write("Failed to write file " + out + ": Access is denied. (0x5)\\n")
    sys.exit(0)
path.write_bytes(b"%PDF-1.4\\n<< /Type /Page >>\\n")
"""

FAIL_BROWSER = """import sys
sys.stderr.write("fake browser failed\\n")
sys.exit(1)
"""


@pytest.fixture
def md_copy(tmp_path):
    dst = tmp_path / "resumes" / "moneta-backend-v1.md"
    dst.parent.mkdir()
    dst.write_bytes(SAMPLE.read_bytes())
    return dst


def _fake_browser(directory, script_text=FAKE_BROWSER):
    script = directory / "fake_browser.py"
    script.write_text(script_text, encoding="utf-8")
    if os.name == "nt":
        exe = directory / "fake_browser.cmd"
        exe.write_text(f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        exe = directory / "fake_browser.sh"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    return exe


def _skip_without_browser(captured):
    if "PDF skipped" in captured.out and "no Chrome, Edge or Chromium found" in captured.err:
        pytest.skip("no installed Chrome, Edge or Chromium found")


def test_pdf_falls_back_to_the_installed_browser(md_copy, monkeypatch, capsys):
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.setenv("JH_BROWSER", str(_fake_browser(md_copy.parent)))
    assert br.main([str(md_copy), "--pdf"]) == 0
    pdf = md_copy.with_suffix(".pdf")
    assert capsys.readouterr().out.splitlines() == [str(pdf), "PDF: 1 page(s)"]
    assert pdf.read_bytes() == PDF_BYTES


def test_pdf_skipped_names_the_browser_option(md_copy, monkeypatch, capsys):
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.setenv("JH_BROWSER", str(md_copy.parent / "missing-browser"))
    assert br.main([str(md_copy), "--pdf"]) == 0
    captured = capsys.readouterr()
    assert "PDF skipped" in captured.out and "install Chrome or Edge" in captured.out
    assert "note: no Chrome, Edge or Chromium found" in captured.err
    assert "installed but failed: browser" not in captured.err
    assert md_copy.with_suffix(".html").exists() and not md_copy.with_suffix(".pdf").exists()


def test_relative_input_without_out_prints_the_pdf(tmp_path, monkeypatch, capsys):
    work = tmp_path / "resumes"
    work.mkdir()
    (work / "moneta-backend-v1.md").write_bytes(SAMPLE.read_bytes())
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.setenv("JH_BROWSER", str(_fake_browser(tmp_path, STRICT_BROWSER)))
    monkeypatch.chdir(work)
    assert br.main(["moneta-backend-v1.md", "--pdf"]) == 0
    assert capsys.readouterr().out.splitlines() == ["moneta-backend-v1.pdf", "PDF: 1 page(s)"]
    assert (work / "moneta-backend-v1.pdf").read_bytes() == PDF_BYTES


def test_relative_out_prints_the_pdf(tmp_path, monkeypatch, capsys):
    md = tmp_path / "resumes" / "moneta-backend-v1.md"
    md.parent.mkdir()
    md.write_bytes(SAMPLE.read_bytes())
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.setenv("JH_BROWSER", str(_fake_browser(tmp_path, STRICT_BROWSER)))
    monkeypatch.chdir(tmp_path)
    assert br.main([str(md), "--pdf", "--out", "sub/out"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "PDF: 1 page(s)"
    assert (tmp_path / "sub" / "out" / "moneta-backend-v1.pdf").read_bytes() == PDF_BYTES


def test_failed_browser_does_not_count_a_stale_pdf_as_success(tmp_path, monkeypatch):
    out = tmp_path / "resume.pdf"
    out.write_bytes(PDF_BYTES)
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.setenv("JH_BROWSER", str(_fake_browser(tmp_path, FAIL_BROWSER)))
    failures, fit = [], {}
    assert br.render_pdf("<html></html>", out, failures, fit) is None
    assert fit == {} and "fake browser failed" in failures[0]


@pytest.mark.browser
def test_real_installed_browser_prints_one_a4_page(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("JH_BROWSER", raising=False)
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    assert br.main([str(SAMPLE), "--pdf", "--template", "chicago", "--out", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    _skip_without_browser(captured)
    assert "PDF: 1 page(s)" in captured.out
    reader = pytest.importorskip("pypdf").PdfReader(tmp_path / "resume-sample.pdf")
    assert len(reader.pages) == 1
    assert tuple(round(float(v)) for v in reader.pages[0].mediabox[2:]) == (595, 842)
    assert "Arif Rahman" in reader.pages[0].extract_text()


@pytest.mark.browser
def test_real_browser_prints_a_relative_input_without_out(tmp_path, monkeypatch, capsys):
    work = tmp_path / "resumes"
    work.mkdir()
    (work / "moneta-backend-v1.md").write_bytes(SAMPLE.read_bytes())
    monkeypatch.delenv("JH_BROWSER", raising=False)
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.chdir(work)
    assert br.main(["moneta-backend-v1.md", "--pdf", "--template", "chicago"]) == 0
    captured = capsys.readouterr()
    _skip_without_browser(captured)
    assert "PDF: 1 page(s)" in captured.out
    assert len(pytest.importorskip("pypdf").PdfReader(work / "moneta-backend-v1.pdf").pages) == 1


@pytest.mark.browser
def test_real_browser_prints_a_relative_out(tmp_path, monkeypatch, capsys):
    md = tmp_path / "resumes" / "moneta-backend-v1.md"
    md.parent.mkdir()
    md.write_bytes(SAMPLE.read_bytes())
    monkeypatch.delenv("JH_BROWSER", raising=False)
    monkeypatch.setattr(br, "optional_import", lambda name: None)
    monkeypatch.chdir(tmp_path)
    assert br.main([str(md), "--pdf", "--template", "chicago", "--out", "sub/out"]) == 0
    captured = capsys.readouterr()
    _skip_without_browser(captured)
    assert "PDF: 1 page(s)" in captured.out
    assert len(pytest.importorskip("pypdf").PdfReader(tmp_path / "sub" / "out" / "moneta-backend-v1.pdf").pages) == 1