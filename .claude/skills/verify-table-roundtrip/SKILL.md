---
name: verify-table-roundtrip
description: Property check that the job-hunter workspace markdown tables (pipeline.md, contacts.md, interview files) never lose, add, reorder or split rows when written and read back. Run it after any change to read_table, write_table, _render_table, _split_row, _find_table or _section_bounds in skills/job-hunting/scripts/_common.py, or to how tracker.py add/set builds and stores row values.
---

# Verify the workspace table round-trip

## The promise

**Property:** for any rows of any text, `write_table` then `read_table` returns every row, in the same order, with each cell equal to the value written, except that line breaks become spaces and leading/trailing whitespace is trimmed.

**Harm when it breaks:** applications drop out of `tracker.py today`, the funnel and the weekly review, or phantom empty rows appear, with no error. The user misses follow-ups on rows they think are tracked.

## Does my change touch it?

Coverage record. Rerun the check when a diff touches any of these:

| Code | What the check relies on |
|---|---|
| `skills/job-hunting/scripts/_common.py`: `_split_row`, `_UNESCAPED_PIPE_RE`, `_section_bounds`, `_find_table`, `read_table` | How a file becomes rows: lines from `str.splitlines()`, a row is a line starting with `|` after `lstrip()`, cells split on unescaped `|` |
| `_common.py`: `_render_table`, `write_table` | How rows become a file: `|` escaped as `\|`, every `splitlines()` break replaced by a space |
| `skills/job-hunting/scripts/tracker.py`: `cmd_add`, `cmd_set`, `PIPELINE_COLUMNS`, `main` | The user path the second property drives (`tracker.py add` with pasted Notes) |
| `skills/job-hunting/assets/contacts-template.md`, `pipeline-template.md` | Column sets and the starting file |

**Sync commit:** `1cc4650` plus the uncommitted `_render_table` fix of 2026-12-01 (the `esc` that joins `splitlines()`). Whoever commits that fix replaces this line with the new commit hash. Move the sync commit forward only after you have run the check at the new commit and confirmed the table above still names the code that reads and writes these tables (`git log <sync>..HEAD -- skills/job-hunting/scripts/_common.py skills/job-hunting/scripts/tracker.py` shows what changed).

## Run it

From the repo root (needs `uv`; nothing is installed into the project):

```sh
uv run --no-project --with pytest --with hypothesis python -m pytest -q -p no:cacheprovider tests/test_table_roundtrip_property.py
```

Expect `2 passed` in about 30-50 seconds. Plain `python -m pytest` and CI skip this file (`1 skipped`) because Hypothesis is not installed there; that skip is not a pass.

What it runs (`tests/test_table_roundtrip_property.py`):

1. `test_write_then_read_returns_every_row`: 1,500 generated tables per run, with pipeline and contacts columns and 0-6 rows. Cells are arbitrary Unicode with `|`, `\`, `\|`, spaces and every `splitlines()` break (`\n \r \x0b \x0c \x1c \x1d \x1e \x85 \u2028 \u2029`) made likely. The table is written into a document with text before and after it, rewritten in place, and read back. It checks row count, every cell, the column header and the surrounding text.
2. `test_tracker_add_never_hides_an_existing_row`: 150 runs of 1-4 `tracker.main(["add", ...])` calls in a temp workspace with generated `--notes`. It checks that `pipeline.md` reads back exactly the companies added, in order.

`derandomize=True` makes every run use the same inputs, so a pass or fail reproduces exactly.

## Reading a failure

Hypothesis prints a `Falsifying example` with the smallest input it found. Tell it as steps: "a row whose Notes is `'0\r'` was added; reading `pipeline.md` back gave 2 rows instead of 1".

- **Real bug:** the counterexample is text a user could produce (pasted posting text, Windows line endings, a `|` in a note, a path ending in `\`), and the code listed above produced it. Report it with the steps. Do not narrow the generators or loosen `expected()` to make it pass.
- **Test bug:** the failure needs input the product never writes, for example a column name that is not in `PIPELINE_COLUMNS` or the contacts template, or prose around the table that starts with `|` or `#` (a `#` line is a heading; a `|` line is a table row by design). Fix the generator and say why in the commit.
- **Intended behaviour change** (for example cells now keep internal newlines as `<br>`): change `expected()` to the new promise, update **The promise** above, and rerun.

## Proof it can fail

On 2026-12-01 the check was run against code with a known defect, and against a scratch break:

- **Original defect (now fixed):** `_render_table` replaced only `\n`, so a cell containing `\r`, `\u2028`, `\x85`, `\x0c`, `\x1c`-`\x1e`, `\x0b` or `\u2029` was cut across lines. Both tests failed: `notes=['0\r']` produced a phantom empty row, and a mid-table cell hid every row below it.
- **Scratch break:** with the `|` escaping removed from `esc` in `_render_table`, `test_write_then_read_returns_every_row` failed (`row 1 column 'Notes'`, a `|` came back as ` | `) and the run reported `1 failed, 1 passed`. The tracker test alone did not catch it: Notes is the last pipeline column and `read_table` folds extra cells into the last column. Do not drop the first test on the grounds that the second covers the user path. Reverted; the check passed again (`2 passed`).

## Scope: what this does not cover

- It is generated-input testing, not a proof: thousands of inputs per run, not all inputs. Rows are capped at 6 and cells at 30 characters.
- `read_table` on hand-edited files (misaligned columns, a missing separator line, a table the user indented) is not covered. Only files `write_table` produced are checked.
- The `contacts.md` user path (`tracker.py contact`) and `interview.py` writes reuse the same helpers but are not driven through their CLIs.
- Encoding and atomic replace on disk (`write_text_atomic`) are exercised only through the tracker test, not checked on their own.
