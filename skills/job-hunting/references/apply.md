# Apply — manual mode, every platform

The agent builds `applications/<slug>/packet.md` and prints it; the person pastes
and submits. Precedence: **what the person pastes from the live form beats any sheet.**

## Before printing

- Check `pipeline.md` first for an existing `applied` (or later) row for the
  same company and role; if already applied, stop and confirm before continuing.
- Read the saved posting and `applications/<slug>/packet.md`; an answer with
  no source in `profile.md` or `answers.md` is a gap, not a guess.
- Echo the load-bearing answers in one line: salary, notice, work authorization.
- Read the sheet named by `sheet:` (`apply/<platform>.md`), if it exists, for
  login, terms and confirmation checks; no file = generic rules here only.

## Print order — default

| # | Block | Notes |
|---|---|---|
| 1 | Contact fields | Name, email, phone, links (`profile.md` §1 / §7) |
| 2 | Resume file | Relative `.docx`/`.pdf` path; the person attaches it |
| 3 | Cover letter | Plain text, paste-ready (when `letter:` is set) |
| 4 | The posting's questions | In the order the posting lists them |
| 5 | Salary | Last unless the sheet or pasted form puts it elsewhere; one number per market |

- One block per answer, plain text, no markdown; number the blocks.
- Leave `Source` lines out of the pasteable text; never reorder to match `answers.md`.

## Standing and person-only rows

- `standing` rows (consent boxes, demographics) come from
  `answers.md` `## Standing form answers`; echo them for the person to confirm.
- `person-only` rows (password, OTP, CAPTCHA, NRIC/IC/passport, e-signature,
  "Did AI help") stay blank in `packet.md`; flag them for the person to
  complete themselves. When printing "Did AI help", tell the person this
  packet was prepared with an AI agent and the answer is theirs to give
  truthfully.

## A question the packet lacks

1. Ask the person to paste the exact question from the form and give the answer.
2. Save the true answer, source, and date under an H2 heading in `answers.md` (or in `profile.md`) first.
3. Update `packet.md` in place: set `Source` to `answers: <heading>` (or `profile §N`), copy `Answer` verbatim from that section, set `Status`, and run `apply.py check`, then print it in place.
- Knockout questions get the honest answer (`answer-bank.md` §4).

## Did it go in?

- Ask "Did it go in?" and accept only a signal the person saw themselves
  (the platform sheet's confirmation screen or applied-jobs list, or an on-page/email confirmation).
- Confirmed → `sh ${CLAUDE_SKILL_DIR}/scripts/jh apply.py event sent "<company>" [--role "<role>"]` (moves the row to `applied`).
- Not sent / abandoned → ask what the last screen said and run
  `sh ${CLAUDE_SKILL_DIR}/scripts/jh apply.py event stopped "<company>" [--role "<role>"] --note "<reason>"`.

## What the agent never does

- Never opens, fills, clicks, or submits the form; never logs in.
- Never creates an account or accepts a platform's terms for the person.
- Never enters a password, one-time code, CAPTCHA, identity number, or e-signature.
- Never answers a question with no source in `profile.md` or `answers.md`.
- Never marks an application `sent` without the person's confirmation.
- Never sends the packet anywhere except the person's own screen.
