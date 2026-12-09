import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
REFS = ROOT / "skills" / "job-hunting" / "references"
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
APPLY_SKILL = ROOT / "skills" / "apply" / "SKILL.md"
sys.path.insert(0, str(SCRIPTS))

import apply_platforms as ap  # noqa: E402

EXPECTED_SHEETS = ("greenhouse.md", "jobstreet.md", "mycareersfuture.md", "indeed.md")
VERIFIED_HEADER = "Verified on: never (vendor documentation only, checked 2026-12-08)"


@pytest.mark.parametrize("filename", EXPECTED_SHEETS)
def test_platform_sheet_exists_within_limits(filename):
    path = REFS / "apply" / filename
    assert path.is_file()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert 1 <= len(lines) <= 15
    assert lines[0] == VERIFIED_HEADER
    assert "https://" in "\n".join(lines[1:])


def test_every_existing_sheet_is_named_by_registry():
    registered = {p.sheet for p in ap.PLATFORMS}
    existing = {f"apply/{p.name}" for p in (REFS / "apply").glob("*.md")}
    assert existing <= registered
    assert {f"apply/{name}" for name in EXPECTED_SHEETS} <= existing


def test_apply_skill_handles_missing_sheet_files():
    skill_text = APPLY_SKILL.read_text(encoding="utf-8").lower()
    ref_text = (REFS / "apply.md").read_text(encoding="utf-8").lower()
    assert "sheet:" in skill_text
    assert "no file" in skill_text or "if the file" in skill_text
    assert "generic" in skill_text and "generic" in ref_text
    for p in ap.PLATFORMS:
        sheet_path = REFS / p.sheet
        if p.name in ("greenhouse", "jobstreet", "mycareersfuture", "indeed"):
            assert sheet_path.is_file()


def test_apply_reference_contains_precedence_rule_and_line_limit():
    path = REFS / "apply.md"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 70
    assert "what the person pastes from the live form beats any sheet" in text.lower()


def test_ai_help_documented_as_person_only_and_dropped_from_answers_template():
    ref_text = (REFS / "apply.md").read_text(encoding="utf-8")
    standing_line = next(ln for ln in ref_text.splitlines() if "`standing` rows" in ln)
    assert "did ai help" not in standing_line.lower()
    section = ref_text.split("## Standing and person-only rows", 1)[1].split("\n## ", 1)[0]
    assert "did ai help" in section.lower()
    assert "person-only" in section.lower()
    assert "ai agent" in section.lower()
    assert "truthfully" in section.lower()

    tmpl_text = (ROOT / "skills" / "job-hunting" / "assets" / "answers-template.md").read_text(encoding="utf-8")
    assert "did ai help" not in tmpl_text.lower()
