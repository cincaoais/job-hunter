# Pipeline tracker

The pipeline tracker keeps one row per application in `pipeline.md`. The user logs an application, moves it through stages, and reads a daily view of overdue actions, debriefs due and stale rows, plus a funnel of response and interview rates by channel and source.

## Sub-features

- `pipeline-add` adds a row, or updates the row with the same company and role.
- `pipeline-set` changes stage, next action and due date on an existing row.
- `pipeline-today` lists what is due, overdue or stale on a given date.
- `pipeline-funnel` reports sent, responses, interviews and offers by channel and source.

## How to get to it (user POV)

- `/job-hunter:today` and `/job-hunter:today week` in Claude Code (runs `tracker.py today` / `digest`).
- Claude runs `tracker.py add` and `set` after `/job-hunter:match`, `/job-hunter:resume` and interview steps.
- Directly: `sh skills/job-hunting/scripts/jh tracker.py <add|set|today|funnel|digest|contacts|contact>`.

## Driving it with verify.sh

Preconditions:

- Baseline from [README.md](./README.md). `pipeline.md` is the empty template.

- **Add a row.** Run `sh $V jh $R tracker.py add --company Acme --role "Data Analyst" --source JobStreet --channel cold --stage applied --applied 2026-11-20 --today 2026-12-01`. Exit 0, stdout `added: Acme — Data Analyst · applied · last touch 2026-12-01`.
- **Confirm it stored.** Run `sh $V snap $R pipeline.md`. The snapshot has a row starting `| Acme | Data Analyst | JobStreet | cold | 2026-11-20 | applied |`.
- **Funnel view.** Run `sh $V jh $R tracker.py funnel --today 2026-12-01`. The `cold` and `JobStreet` rows show `Sent 1`.
- **Move the stage.** Run `sh $V jh $R tracker.py set --company Acme --stage interview --next "HR screen prep" --due 2026-12-04 --today 2026-12-01`. Stdout starts `updated: Acme — Data Analyst · interview · next HR screen prep · due 2026-12-04`.
- **Overdue view.** Run `sh $V jh $R tracker.py today --today 2026-12-05`. Stdout has a `**Debriefs due (1)**` section naming `Acme — Data Analyst` with `due 2026-12-04 (1 day ago)`.
- **Proof.** `sh $V snap $R pipeline.md` again. The row now reads `interview | HR screen prep | 2026-12-04`.

## Gotchas

- Without `--today`, views use the system date and overdue sections drift between runs.
- `add` on an existing company and role updates that row instead of adding a second one, and prints `updated existing row:` instead of `added:`. Assert the row count, not just the success line.
- `set --company` needs `--role` when the company has more than one row. Without it, it exits 2 and prints `2 rows match company 'Acme' — add --role to pick one:` with the candidate rows.
- The table has no URL column. `--url` is appended to Notes.
