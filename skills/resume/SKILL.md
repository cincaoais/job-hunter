---
name: resume
description: Tailor a resume to a posting, build a base resume from what the market asks for, revamp and HR-score the whole resume, or (with `cover`) write a cover letter, outreach note or screening answers. Builds the .docx and presentation PDF and runs the text-layer check. Runs the job-hunting skill's Writer role.
argument-hint: [tailor <posting> | base | revamp | score | cover <company/role>]
disable-model-invocation: true
---

Use the `job-hunting` skill, role **Writer**. Request: $ARGUMENTS

1. Run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh workspace.py where`; read `profile.md` (and `answers.md` for cover letters) first; profile still the blank template → the first-run intake in SKILL.md first. Apply `${CLAUDE_SKILL_DIR}/../job-hunting/references/facts-policy.md` to every claim.
2. Pick the path: a posting named or pasted → **tailor**; **revamp** or **score** (the user says redesign, plain, or asks for a score) → `${CLAUDE_SKILL_DIR}/../job-hunting/references/resume-revamp.md` (`score` stops at the report); **cover** → the builder's "Cover letters" + `${CLAUDE_SKILL_DIR}/../job-hunting/references/answer-bank.md`, and an outreach note → `${CLAUDE_SKILL_DIR}/../job-hunting/references/networking.md` §5, screening answers → `answer-bank.md`. No posting and no other word (a user with only a resume) → **base**. Ask only when two paths fit.
3. Tailor and base: follow `${CLAUDE_SKILL_DIR}/../job-hunting/references/resume-builder.md` from the Flow, step 1; it owns the order, the gates and every command.
4. End with the `saved:` line (SKILL.md closing step).
