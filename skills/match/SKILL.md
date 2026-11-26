---
name: match
description: Should you apply? Knockout pre-check, legitimacy check, fit scorecard and honest apply/stretch/skip verdict for a posting, with truthful resume edits. Runs the job-hunting skill's Qualifier role.
argument-hint: [posting URL or pasted posting]
disable-model-invocation: true
---

Use the `job-hunting` skill, role **Qualifier** (`${CLAUDE_SKILL_DIR}/../job-hunting/references/jd-match.md`). Posting: $ARGUMENTS
If that is empty, ask for the posting URL or text before proceeding.

1. Run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh workspace.py where`; read profile.md first and never re-ask what it answers. Profile still the blank template → the first-run intake in SKILL.md first.
2. With a URL: run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh fetch_posting.py <url> --save` and read the saved file under `postings/`; pasted text: `fetch_posting.py --stdin --company "<X>" --title "<Y>" --save`; a `postings/<file>` path is read directly. Exit 3 (blocked) or `unavailable:` (board did not answer) → ask the user to paste the posting text; `not found:` → tell the user the job is gone.
3. Run jd-match end to end, in its order: fetch → extract → knockout pre-check → score → legitimacy block (the cap on the honest verdict) → optimize (truthful before/after edits) → record per `jd-match.md` §4 (`tracker.py add … --stage saved --source … --url … --next "<action>" --due YYYY-MM-DD --notes "<verdict>"`; a row without Next action and Due is invisible to the today view). A years or skills knockout also leaves its `Missing:` line in profile §10 Notes (`jd-match.md` §1.5).
4. Before any application is drafted, name the referral path and an apply-direct date (`networking.md` §1–§2). For a full rebuild or a tailored resume, tell the user to type `/job-hunter:resume`; if they say they applied, set the row to `applied` (`pipeline.md` §2).
5. End with the `saved:` line naming `postings/<file>`, the pipeline row and any `Missing:` note (`saved: nothing` only when nothing was written).
