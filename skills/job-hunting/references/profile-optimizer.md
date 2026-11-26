# Profile Optimizer — LinkedIn & JobStreet

Resumes get read after the user applies; profiles get **searched** before a
recruiter ever meets them. Run this when the user asks to improve their
LinkedIn or JobStreet presence, when recruiter inbound is weak, or after a
resume rebuild (the two must stay consistent). Writing rules come from the
Application Guide; platform mechanics from `references/markets/<cc>.md`
§1, §5. Every claim follows `facts-policy.md`.

## 1. Intake (one grouped batch — SKILL.md memory rules)

This batch runs even when the ask is a single element ("just rewrite my
headline") — draft from the profile if that's enough to be useful, but the
same response must still ask for the current text and cover the settings in
§2/§3, or the optimization is blind and findability hangs on one line.

- **Current content** — a paste of headline/About/skills, an export, or
  screenshots. A profile §7 note like "LinkedIn: up to date" is a status,
  not the content — ask for the text anyway.
- **Target keywords** — from profile §2 (search keywords, stack, target
  seniority) plus the demand-table terms in `market.md` §1 that the profile
  supports (the resume's rule, `resume-builder.md` step 1). The optimizer's
  one job: make the user findable for exactly those terms.
- **Visibility constraints** — actively looking (loud signals on) vs
  passively open (quiet settings); discretion needed from the current
  employer?

## 2. LinkedIn

- **Headline** — keyword-first, not title-only: role + stack + domain
  ("Backend Engineer · Go, PostgreSQL, AWS · Payments") — findability
  starts with the terms in the headline. State the truthful level or a truthful
  target ("Backend Engineer targeting senior roles"), never an unearned
  title.
- **About** — the first 2–3 lines carry the hook (they show before "see
  more"): the profile's one-line identity plus the strongest quantified
  win. Then two short first-person paragraphs; no buzzword lists.
- **Experience** — result-first bullets, lighter than the resume's.
- **Skills** — ordered by §2 target keywords and the literal-term mirror
  list (`jd-match.md` §3); pin the top three.
- **Settings** — "Open to work" recruiters-only while employed; the public
  banner only when openness is safe. Fill target titles and locations —
  recruiter filters use them.
- SEA note (`markets/<cc>.md` §1): LinkedIn skews mid-senior, sourcing, and
  referral paths — optimize to be found and vetted; JobStreet stays the
  volume apply channel, and for junior or local IC roles it comes first:
  finish §3 before polishing LinkedIn.

## 3. JobStreet (SEA's volume channel)

- **Completeness** — the matching engine feeds on structured fields; fill
  role preferences, skills, and location fully.
- **Expected salary** — the single-number field: mechanics in
  `markets/<cc>.md` §5.
- **Skills & keywords** — mirror §2 keywords in the exact phrasing target
  postings use; the engine matches strings, not synonyms.

## 4. Deliver and record

Show every change as before → after pairs (jd-match style) with a one-line
reason tied to recruiter search. Finish with the findability test: "a
recruiter searches [top §2 keyword] + [city] — what on this profile
matches?" Record updates in profile §7 (materials) and new preferences in
profile §10 Notes, then the closing step (SKILL.md).

A GitHub or portfolio link in profile §7 gets the same review: each project
the resume names opens signed out, its README says what it does, how to run
it and the user's part, and those repositories are pinned. A link that fails
comes off the resume (`resume-builder.md` Resume rules).

Keyword-rich never means title-inflated — no unearned "Senior", no skill
the user couldn't back in a screening call (`facts-policy.md`).
