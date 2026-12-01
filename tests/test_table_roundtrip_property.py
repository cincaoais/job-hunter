"""Property check: the workspace markdown tables never lose, reorder or split rows.

pipeline.md, contacts.md and the interview files are all read and written through
_common.read_table / write_table. If a cell value can end the table early, every
row below it silently drops out of `today`, the funnel and weekly reviews.

Needs Hypothesis, so plain `pytest` (and CI) skips this file. Run it with:
    uv run --no-project --with pytest --with hypothesis python -m pytest -q -p no:cacheprovider tests/test_table_roundtrip_property.py
See .claude/skills/verify-table-roundtrip/SKILL.md.
"""
import os
import pathlib
import shutil
import sys
import tempfile

import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, given, settings, strategies as st  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "job-hunting" / "scripts"
ASSETS = ROOT / "skills" / "job-hunting" / "assets"
sys.path.insert(0, str(SCRIPTS))

import tracker  # noqa: E402
from _common import read_table, write_table  # noqa: E402

# Every character str.splitlines() breaks on. read_table splits the file with it.
LINE_BREAKS = "\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"

# Cell text: any Unicode, with pipes, backslashes and every line break made likely.
cell = st.lists(st.one_of(st.characters(), st.sampled_from(list(LINE_BREAKS) + ["|", "\\", "\\|", " "])),
                max_size=30).map("".join)
# Free text around the table: lines that do not start with "|" (anything else is a table row by design).
prose_line = st.text(alphabet=st.characters(blacklist_characters=LINE_BREAKS), max_size=20).filter(
    lambda s: not s.lstrip().startswith("|") and not s.lstrip().startswith("#"))

CONTACT_COLUMNS = read_table((ASSETS / "contacts-template.md").read_text(encoding="utf-8"))[0]
COLUMN_SETS = [tracker.PIPELINE_COLUMNS, CONTACT_COLUMNS]

SETTINGS = settings(max_examples=1500, deadline=None, derandomize=True,
                    suppress_health_check=[HealthCheck.too_slow])


def expected(value: str) -> str:
    """What a cell is promised to read back as: line breaks become spaces, ends trimmed."""
    return " ".join(value.splitlines()).strip()


@st.composite
def table(draw):
    columns = draw(st.sampled_from(COLUMN_SETS))
    rows = draw(st.lists(st.fixed_dictionaries({c: cell for c in columns}), max_size=6))
    return columns, rows


@SETTINGS
@given(table(), st.lists(prose_line, max_size=3), st.lists(prose_line, max_size=3))
def test_write_then_read_returns_every_row(tbl, before, after):
    columns, rows = tbl
    md = "\n".join(["# Pipeline", *before, ""]) + "\n"
    out = write_table(md, columns, rows)
    out = write_table(out + "\n".join(["", *after]) + "\n", columns, rows)  # rewrite in place, prose after
    got_columns, got = read_table(out)
    assert got_columns == columns
    assert len(got) == len(rows), f"{len(rows)} rows written, {len(got)} read back"
    for i, (want, have) in enumerate(zip(rows, got)):
        for col in columns:
            assert have[col] == expected(want[col]), f"row {i} column {col!r}"
    for line in before + after:
        assert line in out.splitlines(), f"text around the table lost: {line!r}"


@settings(max_examples=150, deadline=None, derandomize=True, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(cell, min_size=1, max_size=4))
def test_tracker_add_never_hides_an_existing_row(notes):
    """The user path: `tracker.py add` once per application, Notes from pasted text."""
    with tempfile.TemporaryDirectory() as tmp:
        ws = pathlib.Path(tmp)
        shutil.copyfile(ASSETS / "pipeline-template.md", ws / "pipeline.md")
        old = os.environ.get("JOB_HUNT_DIR")
        os.environ["JOB_HUNT_DIR"] = str(ws)
        try:
            for i, note in enumerate(notes):
                argv = ["add", "--company", f"Co{i}", "--role", "Analyst", "--stage", "applied",
                        "--applied", "2026-11-20", "--today", "2026-12-01"]
                if note.strip():
                    argv += ["--notes", note]
                assert tracker.main(argv) == 0
        finally:
            if old is None:
                del os.environ["JOB_HUNT_DIR"]
            else:
                os.environ["JOB_HUNT_DIR"] = old
        _, rows = read_table((ws / "pipeline.md").read_text(encoding="utf-8"))
        assert [r["Company"] for r in rows] == [f"Co{i}" for i in range(len(notes))]
