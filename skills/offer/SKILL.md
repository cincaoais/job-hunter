---
name: offer
description: Normalize an offer to true annual comp, compare offers, and coach the negotiation. Runs the job-hunting skill's Negotiator role.
argument-hint: [paste the offer details]
disable-model-invocation: true
---

Use the `job-hunting` skill, role **Negotiator** (`${CLAUDE_SKILL_DIR}/../job-hunting/references/offer-coach.md`), with the comp mechanics from `${CLAUDE_SKILL_DIR}/../job-hunting/references/markets/<cc>.md`. Offer(s): $ARGUMENTS
If that is empty, ask for the offer letter or its details before proceeding.

1. Run `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh workspace.py where`; read profile.md §3 expectations (add `Current salary / total comp` in place if missing) and dealbreakers, and pipeline.md first.
2. Normalize each offer to true annual comp (contractual 13th month/AWS only; discretionary bonus as a labeled estimate; EPF/CPF when comparing across countries); flag probation, notice and deadline traps.
3. Compare against the profile, `market.md` §5 (with its as-of date) and live market data (cited); a junior with no competing offer follows `offer-coach.md` §4; give an honest accept / negotiate first / decline read and one specific counter on true leverage only.
4. Log the offer in the Offers table in pipeline.md, set the pipeline stage with `sh ${CLAUDE_SKILL_DIR}/../job-hunting/scripts/jh tracker.py set --company "<X>" --role "<Y>" --stage offer`, and offer a mock negotiation. Offer accepted → `${CLAUDE_SKILL_DIR}/../job-hunting/references/post-offer.md`.
5. End with the `saved:` line.
