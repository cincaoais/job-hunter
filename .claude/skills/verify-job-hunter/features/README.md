# job-hunter verification map

This directory is the maintained source for verifying the user-facing behavior of job-hunter. Read the index before driving the plugin, then use the matching feature file as the recipe.

## Baseline preconditions

- Run from the repo root. `V=.claude/skills/verify-job-hunter/verify.sh`.
- `R=$(sh $V launch)` created a fresh scratch workspace, and `sh $V doctor $R` printed `DOCTOR OK`.
- The scratch workspace holds only the templates from `workspace.py init` unless a recipe seeds a fixture.
- Never drive `~/job-hunt` or a `./job-hunt` folder. They hold the owner's real data.

## Driving conventions

- Run every script through `sh $V jh $R <script>.py ...` so the command, output and exit code are logged.
- Pass `--today YYYY-MM-DD` to `tracker.py` and `interview.py`. Recipes use `2026-12-01` as the base date.
- Seed inputs from `tests/fixtures/` with `sh $V seed $R <fixture> <subdir>`.
- After a mutation, `sh $V snap $R <file>` the changed workspace file.
- Treat every command as literal. Keep quoted names and flags unchanged.

## Proof and skip reporting

- CLI proof is the logged command, stdout, stderr and exit code, plus a snapshot of each file the command changed.
- Mutation proof includes a second, read-only view of the stored value (`tracker.py today`, `funnel`, or a snapshot).
- Report an unreachable path with the attempted command and the unmet precondition (for example, playwright missing for `--pdf`).
- Do not report a skipped entry point as verified through a different path. The CLI tier does not prove the slash command's wording; only the headless tier does.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the user-visible behavior. It then uses exactly four H2 sections in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify.sh`, `Gotchas`.

## Features

- [Pipeline tracker](./pipeline.md) covers adding and updating application rows and the today and funnel views.
- [Resume build and ATS check](./resume-build.md) covers building the `.docx` master and scoring it against a posting.
- [Posting terms](./posting-terms.md) covers classifying a saved posting's lines into must-have, nice-to-have and duty terms.
- [Interview files](./interview-files.md) covers creating prep, mock and debrief files and recording outcomes.
- [Apply (manual mode)](./apply-manual.md) covers preparing, checking, handing over, and recording manual job applications.
- [Shared mode](./shared-mode.md) covers multi-person workspaces under `people/`, session binding and the `PreToolUse` guard hook.

## Not mapped yet

- Job search (`search_jobs.py`, `/job-hunter:search`), posting fetch (`fetch_posting.py`, `/job-hunter:match <url>`) and market demand (`market_demand.py`) hit live boards. Map them with `/maintain-verification-skill` when a change needs live proof; until then use `pytest tests/test_search_jobs.py tests/test_sources.py tests/test_fetch_posting.py tests/test_market_demand.py` with recorded fixtures.
- Offer evaluation (`/job-hunter:offer`) and cover letters are skill-only flows with no script; only the headless tier can drive them.
