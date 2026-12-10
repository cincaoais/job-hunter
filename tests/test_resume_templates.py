import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import build_resume as br  # noqa: E402


def test_the_gallery_has_four_templates_each_with_a_file():
    assert br.TEMPLATES == ("chicago", "executive", "corporate-sidebar", "accent-band")
    missing = [t for t in br.TEMPLATES if not (br.TEMPLATE_DIR / f"{t}.html").is_file()]
    assert missing == []


def test_creative_sidebar_is_not_a_choice(capsys):
    with pytest.raises(SystemExit) as exc:
        br.main([str(FIXTURES / "resume-sample.md"), "--html", "--template", "creative-sidebar"])
    assert exc.value.code == 2
    assert "invalid choice: 'creative-sidebar'" in capsys.readouterr().err