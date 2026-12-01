# Interview files

For each pipeline row, the user keeps dated prep, mock and debrief files under `interviews/<company>-<role>/`, records each round's outcome, and builds a question bank from past debriefs.

## Sub-features

- `interview-new` creates a prep, mock or debrief file for a round.
- `interview-outcome` sets the newest debrief's outcome.
- `interview-bank` rebuilds `interviews/question-bank.md`.
- `interview-validate` rejects an unknown round type.

## How to get to it (user POV)

- `/job-hunter:interview` (prep pack), `/job-hunter:interview mock`, `/job-hunter:interview debrief`.
- `/job-hunter:today` points at `/job-hunter:interview debrief` when a debrief is due.
- Directly: `sh skills/job-hunting/scripts/jh interview.py <new|outcome|bank>`.

## Driving it with verify.sh

Preconditions:

- Baseline from [README.md](./README.md).
- A pipeline row exists: `sh $V jh $R tracker.py add --company Acme --role "Data Analyst" --stage interview --applied 2026-11-20 --today 2026-12-01`.

- **Create a prep file.** Run `sh $V jh $R interview.py new --kind prep --company Acme --role "Data Analyst" --round-type hr-screen --date 2026-12-05 --today 2026-12-01`. Exit 0, stdout `created: .../interviews/acme-data-analyst/2026-12-05-prep-hr-screen.md`.
- **Confirm the file.** Run `sh $V snap $R interviews/acme-data-analyst/2026-12-05-prep-hr-screen.md`. The snapshot exists and holds the prep template.
- **Reject a bad round type.** Run `sh $V jh $R interview.py new --kind prep --company Acme --role "Data Analyst" --round-type "HR screen" --today 2026-12-01`. Exit 2 and the message lists `hr-screen, behavioral, technical, coding, system-design, case, assessment, final`. Here exit 2 is the expected result.
- **Create a debrief.** Run `sh $V jh $R interview.py new --kind debrief --company Acme --role "Data Analyst" --round-type hr-screen --date 2026-12-05 --today 2026-12-05`. Exit 0, stdout `created: .../2026-12-05-debrief-hr-screen.md`.
- **Record the outcome.** Run `sh $V jh $R interview.py outcome --company Acme --role "Data Analyst" --outcome advanced --today 2026-12-05`. Exit 0, stdout `outcome: advanced — .../2026-12-05-debrief-hr-screen.md`. Outcomes are `pending, advanced, rejected, offer, withdrawn`.
- **Proof.** Run `sh $V snap $R interviews/acme-data-analyst/2026-12-05-debrief-hr-screen.md`. The snapshot has the line `outcome: advanced`.

## Gotchas

- Round types are slugs (`hr-screen`), not display names (`HR screen`).
- The folder name is a slug of company and role; snapshot the path the script printed rather than guessing it.
- `tracker.py today` lists "Debriefs due" from interview-stage rows with no debrief file, so creating a debrief changes that view.
