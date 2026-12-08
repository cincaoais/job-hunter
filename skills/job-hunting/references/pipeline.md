# Pipeline — the Operations role

The tracker is the coach: every application, touch and reply is logged, the
today view says what to do, and the weekly funnel says what to change. Run
the search like a sales pipeline, not a pile of sent emails.

## 1. Schema

`pipeline.md` — one row per
company + role:

| Company | Role | Source | Channel | Applied | Stage | Next action | Due | Last touch | Resume | Notes |

- **Stage** vocabulary, exact: `saved` · `applied` · `screen` · `interview`
  · `final` · `offer` · `accepted` · `rejected` · `withdrawn` · `cold`.
- **Source** = where the application went (JobStreet, MCF, LinkedIn, career
  page, agency, referral). **Channel** = `cold` / `referral` /
  `recruiter-inbound` / `agency`.
- **Resume** names the variant file actually sent (`resumes/<company>-<role>-v2.md`).
- Dates are `YYYY-MM-DD`; never a `|` in a cell.
- `contacts.md` holds the networking CRM (`networking.md` owns its rules).
  Offers live in the `## Offers` table (`offer-coach.md` fills it).

## 2. Logging rules

- Log every application the day it goes out, with Source, Channel and
  Resume version: `tracker.py add --company X --role Y --source S --channel
  C --stage applied --resume <file>`.
- Next action and Due are always set; a row without them is invisible to
  the today view. Stage changes: `tracker.py set --company X [--role Y]
  --stage screen --next "Prep the screen" --due 2026-09-23`.
- After every interview round, debrief within 24 hours (`interview-debrief.md`); when the stage changes after a debrief, also run `interview.py outcome`.
- After a resume or letter is delivered, ask once "Did you submit it?" Yes →
  `tracker.py set --company X --stage applied --applied <date> --next "<action>"
  --due <date>` (the funnel counts only rows past `saved`).
- Through `/job-hunter:apply`, `apply.py event sent` moves the row to `applied` after confirmation, and `applications/<slug>/` holds the packet and journal.
- Follow-up: one polite nudge when an `applied` row goes Overdue (Due = last
  touch + 14), never a second; a row silent 21 days skips it and goes to
  auto-cold. Contacts: `networking.md` §3; interviews: `interview-prep.md`.
- Interviews: set Due to the interview date; the round type goes in Next
  action.
- Auto-cold: an `applied` row silent for 21 days (`AUTO_COLD_DAYS = 21`) is
  proposed for `cold`; apply it only after the user confirms.
- Rejections count as responses only when a human replied: put "rejected by
  email", "replied" or "response" in Notes; "no reply" / "never replied" /
  "without response" are not responses.
- A row closed with `tracker.py set --stage rejected|withdrawn|cold` from
  screen, interview, final or offer gets `reached: <stage>` in Notes, and the
  funnel counts it for every stage it reached. When closing a row by hand,
  add that note yourself.
- Every write sets Last touch to today (`--last-touch` overrides).
- Contacts: `tracker.py contacts` lists touches due (Next touch ≤ today);
  `tracker.py contact --name … --next-touch …` upserts a row.

## 3. The today view — `tracker.py today`

The `today` skill runs it inline. Sections appear in this order and only
when non-empty:

| Section | Rule | What to do |
|---|---|---|
| Overdue | Due before today, non-terminal stage | Draft the one nudge now (`networking.md` §5 Application nudge) and name what follows it — a Next action that is not a second nudge (e.g. 'Await reply — cold if silent') and its Due; log with `tracker.py set --company … --next … --due …` once the user says it was sent |
| Debriefs due | Stage screen/interview/final, Due (the interview date) 1–7 days ago, no `interviews/<slug>/<Due-or-later>-debrief-*.md` file; listed here instead of Overdue | Follow `interview-debrief.md` while it is fresh (or the user types `/job-hunter:interview debrief`) |
| Due today | Due = today | Do the next action; log the touch |
| Interviews within 7 days | Due in the next 7 days, stage screen/interview/final | Start the prep pack (`interview-prep.md`), book a mock |
| Stale | No touch in over 7 days (`STALE_DAYS = 7`; a blank Last touch falls back to Applied), stage applied…final; an `applied` row silent 21+ days is an auto-cold candidate instead, never both | Replace a passive 'Wait…' with a dated action (e.g. 'Nudge the recruiter', Due = last touch + 14) and propose the `tracker.py set` line |
| Auto-cold candidates | `applied` and silent 21+ days | Confirm, then run the printed `tracker.py set … --stage cold` line |
| Contacts due | `Next touch` ≤ today (same list as `tracker.py contacts`) | Send the touch from `networking.md`; log with `tracker.py contact --name … --next-touch …` |
| Rows to fix | An open row with a stage outside the vocabulary, a date not `YYYY-MM-DD`, or neither Last touch nor Applied; or a contact's Next touch not `YYYY-MM-DD` | Correct the cell in the file; the row can be left out of the sections above until then |
| Profile upgrade | One line, once: profile has the old `Soft skills development` table or no Growth plan table | Move it to the current template (§9 Growth plan); old Growth rows stay unseen until then |
| Growth due (n) | Growth plan rows (profile §9) `planned`/`active`, Due past or within 7 days | One-line update per row (`market-position.md` §8) |
| Growth plan rows with no valid Due (n) | A `planned`/`active` row whose Due is blank or not `YYYY-MM-DD` | Ask for the date and set it in profile §9; the row is never listed under Growth due until then |
| Applications | Profile has search criteria (§2 role or keywords), and nothing logged in 14 days, from the newest Applied or Last touch, or from the first search when no row exists | One quick question: what blocks the next application; write the answer to profile §10 Notes |
| Weekly review | Pipeline has rows, and the last review is over 7 days ago, or none yet and the first row is over 7 days old | One pass over the pipeline now (§4) |
| Market pulse | Profile has search criteria, and `market.md` is missing, never refreshed or over 30 days old | The long refresh (`market-pulse.md`), then `market-position.md`; do it last and once |
| Fresh postings | last | `search_jobs.py --days 2` for postings under 48 hours old |

A new workspace prints none of Profile upgrade, Applications, Weekly review
or Market pulse. Act on the signal lines top to bottom: Profile upgrade,
Applications, Weekly review, then Market pulse; never start Market pulse
ahead of the others.

When every section is empty it prints
`Nothing due — run search_jobs.py --days 2 for fresh postings.`
— that is the cue to source and to do outreach, not to rest.

## 4. The weekly review ritual — Monday

1. `tracker.py digest` (the `/job-hunter:today week` skill runs
   `tracker.py funnel` inline first) — writes `reviews/<date>.md` with the
   funnel and today view and updates `_Last weekly review: <date>_` in
   `pipeline.md`.
2. Read the two tables (by Channel, by Source) and the `Leak:` line.
3. Apply **one** change this week — the fix the leak names, or the user's
   own refinement of it. One change, so next week's numbers mean something.
   Record it as the first line of profile §10 Notes: `Change this week
   (<date>): <change>`. Read last week's line first at each review, say
   whether the numbers moved, then replace it.
4. Set next week's cap and outreach target in profile §8 on the lines
   "Weekly application cap:" and "Weekly outreach target:": the cap per
   `strategy.md` §5; 60/40 outreach to applications by time spent.
5. Read profile §9 Growth plan; ask for updates (`market-position.md` §8).
   A targeting leak → also run `market-position.md`.
6. Check wellbeing (§6) before closing.

Run the review when the today view shows `Weekly review`, the user asks how
the search is going, or about ten applications have accumulated.

## 5. Funnel and leak diagnosis

Counting: **Sent** = every row not `saved`; **Responses** = stage in
screen/interview/final/offer/accepted plus `rejected` rows whose Notes show a
human reply; **Interviews** = interview/final/offer/accepted; **Offers** =
offer/accepted. Benchmarks printed under the table:
`cold ~3% interview, referral ~40%, recruiter-inbound ~25% (Ashby, as of 2025/26; the market file, `market.md` §3, may hold a newer figure that wins)`.

The script picks the first failing stage and prints one recommended change:

| Branch | Rule | Recommended change (verbatim from the script) |
|---|---|---|
| too small | sent < 10 | Pipeline too small to diagnose (n<10) — keep logging |
| targeting | sent ≥ 10 and response % < 10 | Tighten targeting: re-run the knockout pre-check on the last 10 applications and move to referral-first outreach (networking.md) |
| screen performance | responses ≥ 3 and interviews == 0 | Screens aren't converting: run a mock recruiter screen (interview-coach.md) and rework the six prepared answers |
| close | interviews ≥ 3 and offers == 0 | Onsites aren't closing: debrief each final round, run the offer-stage questions, and rehearse negotiation (offer-coach.md) |
| healthy | none of the above | No clear leak — hold the cadence: stay within the `Weekly application cap` on your profile (it comes from your weekly hours) and keep the 60/40 outreach-to-applications split |

Read the channel split before accepting the diagnosis: a cold-only pipeline
at 3% is performing at benchmark, and the change is channel mix
(`networking.md`), not the resume. Three rejections at the same stage point
at that stage's coach file; a targeting leak goes to `strategy.md` and
`market-position.md`, and with clean knockout checks points at the resume
too: offer `/job-hunter:resume score`. Under 10 sent the script only says
keep logging — read `Missing:` notes, referral touches and Growth plan rows
done instead.

## 6. Cadence and wellbeing

- **Weekly cap**: the cap comes from the user's hours, by the rule in
  `strategy.md` §5; 60/40 outreach to applications by time spent. Fit, not
  volume, moves the funnel.
- **Batch and rest**: source and apply in two or three blocks a week; keep
  one weekday application-free. Interview weeks pause new applications.
- **Runway-aware urgency**: runway = months of pay without a job; an
  employed user has none, so use the date they want a role by (profile §1
  Urgency). Under 3 months of runway → widen targets one notch, add
  agencies and contract roles (`markets/<cc>.md`), recompute the cap from
  added hours (`strategy.md` §5); over 6 months → hold the bar and the
  referral-first rule.
- **Median search length**: `market.md` §3 when it has a figure; else the
  fallback 82–108 days (Huntr tracker users, not MY or SG data, Q1/Q2 2026, as
  of 2026-Q2). Add the notice period (`markets/<cc>.md` §7) and say the sum,
  with source and date, at the start so week six does not read as failure.
- **Rejection reframing** — one line, then move on: a rejection is one
  reader's decision on one day; a lone form rejection says little about the
  user, but three citing the same requirement are information — run
  `strategy.md` §3 and `market-position.md`, do not reframe it; a rejection
  after a final round means the profile is interviewing at the right level.
- **Rest week trigger**: three rejections in one week, or two weeks of zero
  responses, → propose a rest week (no new applications; outreach and prep
  only) and run the funnel review before restarting.
- Ghosting is common: the auto-cold rule exists so silence stops costing
  attention.

## 7. Record

Every change is a `tracker.py` call or an in-place edit; end with the
`saved:` line.
