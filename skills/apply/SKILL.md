---
name: apply
description: Prepare a paste-ready application packet from your profile and answers, validate every source, and record the submitted application — manual mode only. Runs the job-hunting skill's Operations and Writer roles.
argument-hint: <company> [--role R]
disable-model-invocation: true
---

Use the `job-hunting` skill (`${CLAUDE_SKILL_DIR}/../job-hunting/references/apply.md`). Target: $ARGUMENTS
If empty, ask for the company (and role if needed) before proceeding.

1. Run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh workspace.py where` (in shared mode, run `people.py list` and bind the person first per `job-hunting/SKILL.md`). Read `profile.md` and `pipeline.md`; profile still the blank template → run the first-run intake in `job-hunting/SKILL.md` first. Check `pipeline.md` for an already-applied row for that company/role before starting a duplicate.
2. Run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh apply.py start "<company>"` (pass `--role "<role>"` if needed). Show every refusal line from `apply.py` to the person as is; on exit 2, stop and report the exact gap or state.
3. Read `${CLAUDE_SKILL_DIR}/../job-hunting/references/apply.md`. From `applications/<slug>/packet.md`, read `apply_url:` and run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh apply.py detect "<apply_url>"`. If the file named by `sheet:` exists under `${CLAUDE_SKILL_DIR}/../job-hunting/references/`, read it; no file = generic `references/apply.md` only.
4. Echo the load-bearing answers in one line (salary, notice, work authorization). For each `needs-input` row, ask the person in one batch, write the answer under an H2 heading in `answers.md` (or in `profile.md`) first, then update `applications/<slug>/packet.md` in place: set `Source` to `answers: <heading>` (or `profile §N`) where the answer was saved and copy `Answer` verbatim from that section (`apply.py check` refuses anything else; rebuild with `apply.py start` only if restarting after `stopped`). Run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh apply.py check "<company>"` (pass `--role "<role>"` if needed); show any refusal line as is and fix before printing.
5. Print the packet in form order (`references/apply.md`), plain text and numbered without source lines; flag `person-only` fields and any sheet login/terms rules. Run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh apply.py event handed_over "<company>" [--role "<role>"]`.
6. Ask "Did it go in?" and wait for the person's own confirmation signal. Confirmed → run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh apply.py event sent "<company>" [--role "<role>"]` (moves the `pipeline.md` row to `applied`). Not submitted → run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh apply.py event stopped "<company>" [--role "<role>"] --note "<reason>"`. Show every refusal line as is. Never open, fill, click, or submit the form, and never log in. End with the `saved:` line.
