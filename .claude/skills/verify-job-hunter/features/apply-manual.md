# Apply (manual mode)

The user prepares a paste-ready application packet from their saved profile, answers, posting, and built resume, verifies every source, pastes and submits the form themselves, and records the result so `pipeline.md` moves to `applied`.

## Sub-features

- `apply-detect` identifies platform, mode ceiling, terms, login requirement, and sheet path from a URL or email.
- `apply-start` runs preflight checks and writes `applications/<slug>/packet.md` and `attempt.json` in `prepared`.
- `apply-check` validates `packet.md` frontmatter, resume hash, non-empty answers, and real `profile.md` / `answers.md` sources.
- `apply-event` records `handed_over` and `sent` (moving `pipeline.md` to `applied`) or `stopped`.

## How to get to it (user POV)

- `/job-hunter:apply <company> [--role R]` in Claude Code.
- Directly: `sh skills/job-hunting/scripts/jh apply.py <detect|start|check|event|status> ...`.

## Driving it with verify.sh

Preconditions:

- Baseline from [README.md](./README.md).
- Seed the workspace inputs and build the resume:
  `sh $V seed $R tests/fixtures/apply/workspace/profile.md .`
  `sh $V seed $R tests/fixtures/apply/workspace/answers.md .`
  `sh $V seed $R tests/fixtures/apply/workspace/postings/harbour-payments-senior-backend-engineer.md postings`
  `sh $V seed $R tests/fixtures/apply/workspace/resumes/harbour-backend-v1.md resumes`
  `sh $V jh $R build_resume.py "$(sh $V ws $R)/resumes/harbour-backend-v1.md" --docx`
- Save a pipeline row at `saved`:
  `sh $V jh $R tracker.py add --company "Harbour Payments" --role "Senior Backend Engineer" --source "career page" --channel cold --stage saved --resume harbour-backend-v1.md --next "Apply with v1 resume" --due 2026-12-05 --note "Posting: postings/harbour-payments-senior-backend-engineer.md" --today 2026-12-01`
  Exit 0, stdout starts `added: Harbour Payments — Senior Backend Engineer · saved`.

- **Detect target platform.** Run `sh $V jh $R apply.py detect "https://boards.greenhouse.io/acme/jobs/123"`. Exit 0, stdout prints `platform: greenhouse` and `sheet: apply/greenhouse.md`.
- **Start the packet.** Run `sh $V jh $R apply.py start "Harbour Payments" --today 2026-12-01`. Exit 0, stdout ends with `prepared: .../applications/harbour-payments-senior-backend-engineer/packet.md (platform: unknown, mode: manual)`.
- **Check the packet.** Run `sh $V jh $R apply.py check "Harbour Payments"`. Exit 0, stdout prints `ok: .../applications/harbour-payments-senior-backend-engineer/packet.md`.
- **Hand over to the person.** Run `sh $V jh $R apply.py event handed_over "Harbour Payments" --today 2026-12-01`. Exit 0, stdout prints `event: prepared -> handed_over`.
- **Record submission.** Run `sh $V jh $R apply.py event sent "Harbour Payments" --today 2026-12-01`. Exit 0, stdout prints `updated: Harbour Payments — Senior Backend Engineer · applied · next Follow up if no reply · due 2026-12-15 · last touch 2026-12-01` and `event: handed_over -> sent`.
- **Verify status and pipeline.md.** Run `sh $V jh $R apply.py status "Harbour Payments"` (`state: sent`, `mode: manual`), `sh $V snap $R pipeline.md`, and `sh $V snap $R applications/harbour-payments-senior-backend-engineer/attempt.json`. The `pipeline.md` snapshot row shows `| 2026-12-01 | applied | Follow up if no reply | 2026-12-15 | 2026-12-01 |` and `sent: manual via unknown`.

## Gotchas

- `apply.py start` refuses (`exit 2`) if the pipeline row is not at `saved`, if no `.docx`/`.pdf` resume exists in `resumes/`, or if an open attempt already exists.
- Manual mode refuses `apply.py event filling`; the manual transitions are `prepared -> handed_over -> sent` (or `stopped`).
- Pass `--today YYYY-MM-DD` to `tracker.py` and `apply.py start` / `event` so dates stay deterministic.
