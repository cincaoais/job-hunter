---
name: verify-job-hunter
description: Prove a change to the job-hunter plugin works by driving it the way a user does, in a disposable JOB_HUNT_DIR workspace, and capturing evidence. Use after editing skills/job-hunting/scripts/*.py, a SKILL.md or reference that tells Claude which script to run, or the templates and assets those scripts read. Covers the jh CLI offline (pipeline tracker, resume build and ATS check, posting terms, interview files) and an optional headless tier that runs a real /job-hunter:* slash command.
---

# Verify job-hunter

job-hunter is a Claude Code plugin. Users type `/job-hunter:<command>`; the command's SKILL.md tells Claude to run scripts through the `jh` launcher (`skills/job-hunting/scripts/jh <script>.py`), and those scripts read and write markdown files in the workspace (`$JOB_HUNT_DIR`, else `./job-hunt`, else `~/job-hunt`). There is no server. "The app" is the jh CLI plus the workspace it mutates.

Two tiers:

- **CLI tier (default, free, deterministic).** Drive `jh` scripts against a scratch workspace. Use for every script change.
- **Headless tier (optional, spends the owner's Claude Pro quota).** Run one real slash command with `claude -p`. Use only when the change is in skill wording (a SKILL.md or reference file) and you need proof that Claude still runs the right script. Say in your report that you used it.

Never point a run at the owner's real workspace. `~/job-hunt` and any `./job-hunt` hold their real pipeline and profile.

## Launch

From the repo root:

```sh
V=.claude/skills/verify-job-hunter/verify.sh
R=$(sh $V launch)      # prints RUN_ID, e.g. 20261201-174308-610
```

`launch` creates `$TMPDIR/jh-verify-<RUN_ID>/job-hunt`, runs `workspace.py init` in it, and creates `.verify-evidence/<RUN_ID>/`. Ready means it printed a RUN_ID and exited 0: init must report `Created: profile.md, ...`, which proves the workspace is fresh. Shell variables do not persist between tool calls, so keep the RUN_ID and pass it to every later call.

No build step. `jh` picks the first Python 3.10+ (`python3`, `python`, `py -3`, then `uv run`). Optional installs change behaviour: without `playwright` + Chromium, `build_resume.py --pdf` prints "PDF skipped"; without `pypdf`, `ats_check.py` cannot read PDFs. Check with `python -c "import playwright"` before mapping a PDF journey, and report a missing dependency as an unmet precondition, not a pass.

## Doctor

```sh
sh $V doctor $R
```

Read-only. Exits 0 and prints `DOCTOR OK` when Python works, `workspace.py where` resolves to the scratch dir (path contains `jh-verify-`), and the template files exist. Run it first and again whenever output looks wrong, especially "workspace" paths that are not the scratch dir.

## Drive

Every CLI action goes through the harness so it is logged:

```sh
sh $V jh $R <script>.py [args]        # runs with JOB_HUNT_DIR=<scratch>, prints output, logs it
sh $V seed $R <fixture> <subdir>      # copy a repo fixture into the workspace, prints its new path
sh $V snap $R <workspace-relative>    # copy a workspace file into evidence (side-effect proof)
sh $V ws $R                           # print the scratch workspace path
```

- Pass `--today YYYY-MM-DD` to `tracker.py` and `interview.py` so date-dependent views (overdue, stale, debriefs due) are reproducible.
- Fixtures live in `tests/fixtures/` (`resume-sample.md`, `sample-jd.md`, `posting-*.md`, `pipeline-sample.md`, `sample-profile.md`). Seed them; do not hand-write workspace files when a fixture exists.
- Feature recipes are in [features/README.md](features/README.md). Drive every entry point the feature file lists that your change touches.

### Headless tier

Seed the workspace first, then:

```sh
JOB_HUNT_DIR="$(sh $V ws $R)" claude -p "/job-hunter:today 2026-12-05" --plugin-dir . \
  --allowedTools "Bash(sh:*)" "Read" > ".verify-evidence/$R/headless-today.txt" 2>&1
```

Proof is the transcript naming the script it ran plus the same workspace side effect the CLI tier checks. Unverified as of 2026-12-01: this command shape was not executed when the skill was written (to save quota). The first agent to run it must fix the flags if they are wrong and remove this note.

## Evidence

Everything lands in `.verify-evidence/<RUN_ID>/` (gitignored):

- `meta.txt`: run id, git revision (`+dirty` when tracked files changed), start and finish time.
- `NN-<script>.txt`: the command, stdout, stderr and exit code for each `jh` call.
- `NN-snap-<file>`: copies of workspace files after a mutation.

Proof standards:

- Exercise the path the skill tells Claude to take: the same script and flags the SKILL.md or reference file names. Do not call internal Python functions or test helpers.
- Capture the action and the resulting state: a `tracker.py add` proof includes a `snap` of `pipeline.md`, and a later read-only view (`tracker.py today` or `funnel`) that shows the row.
- Verify files written (`.docx` exists, interview file created at the printed path), not only the success message.
- Network scripts (`search_jobs.py`, `fetch_posting.py`, `market_demand.py`) hit live job boards. Run them only when the change touches `scripts/sources/` or those scripts, say so in the report, and prefer `pytest` with the recorded fixtures in `tests/fixtures/recorded/` for everything else.
- A non-zero exit is a failure unless the journey expects it (for example, an invalid `--round-type` must exit 2).

## Cleanup

```sh
sh $V cleanup $R
```

Removes only `$TMPDIR/jh-verify-<RUN_ID>` (it refuses any path without `jh-verify-`) and appends the finish time to `meta.txt`. Evidence stays. Run cleanup after failed attempts too. Never kill processes by name; this harness starts no long-lived process. A headless `claude -p` run exits on its own.

## Helpers

- `verify.sh` (this folder): POSIX sh, runs in Git Bash on Windows, macOS and Linux. Run with `sh`, from inside the checkout. Usage is in its header (`sh $V` with no arguments prints it).
- Unit tests stay the first line: `python -m pytest -q` (needs `pip install pytest`) and `python build.py --check` match CI. This skill adds proof that the user path works on top of them.
