# Resume & Cover Letter Builder

The build flow from candidate profile to parser-safe document. The Application
Guide holds the writing rules; this file holds the process. Every claim is the
strongest **true** form of a profile fact — `facts-policy.md` holds the
mechanism.

## Gates

Run in this order on the saved markdown, before the user sees the draft;
gates 5 and 6 run on the built file. None that applies is skipped. Commands
start `sh ${CLAUDE_SKILL_DIR}/scripts/jh`.

| # | Gate | Checks | Command | A miss means |
|---|---|---|---|---|
| 1 | Reviewer pass | A skeptical recruiter's read of the draft and the posting (none: the target role and the demand table): supported posting terms not in the posting's words (`jd-match.md` §3), phrasing that fits any company, bullets off result-first form, machine-written text, a letter that disagrees with the resume. Run it as a fresh-context read-only subagent; with none, read the draft cold yourself in a separate pass | — | Revise; tell the user in one line what changed, and with no subagent that the pass was not independent |
| 2 | Claims audit | Every claim traced to a profile line, reported in the format of `facts-policy.md` §4; every project passes the proof gate (Resume rules) | — | An open ask stops the flow until the user answers; a soften or a drop edits the draft |
| 3 | Anti-slop | No phrase from `assets/slop-phrases.txt` | `ats_check.py <draft.md> --slop` (a resume: part of gate 4's command) | Replace each hit with a specific (a number, a named system, a result), never a synonym; no number to give → ask for the named tool, what was delivered, how long it took or who used it |
| 4 | 6-second lint, resumes only | Contact details as literal text; a year in the first 15 lines; the first bullet (Resume rules); at most 900 words (a ceiling, not the length rule); the target title's words in the first 5 lines; no ligature glyphs. By reading: the title line is true, every role and project has dates, progression shows across roles (not with one role), the master is single column | `ats_check.py resumes/<file>.md --lint --target-title "<target role>" --slop` | `FAIL`: fix it. `warn first-bullet`: write the bullet on scope, never invent a figure. `warn ligatures`: rebuild |
| 5 | Build, resumes only | The .docx master always; a PDF when wanted; the page count in `PDF: N page(s)` meets the length rule | `build_resume.py resumes/<file>.md --docx [--pdf --template <name>]` (gallery: `resume-revamp.md` Step 3) | Over the length rule → cut content, never shrink type (the build may print a little smaller to drop a page but never below 9pt; `PDF: printed at NN% to remove a page` means the script already shrank the print, and below 9pt the agent cuts content; the page count decides). `PDF skipped` → follow the line it prints |
| 6 | Text-layer check on the file actually sent, resumes only | What a parser reads: contact details present, no garbled characters, sane reading order, every must-have keyword the user genuinely has; report coverage plainly ("9/10 must-haves present; 'variance analysis' absent — a real gap, not a wording fix") | `ats_check.py <file> --posting postings/<slug>.md --lint --text`; no saved posting: `--keywords "<terms>"` (the `jd-match.md` §3 mirror list, or the supported demand-table rows) | A supported keyword missing → fix and regenerate. A real gap stays visible and honest, never stuffed. A PDF prints `skip` for `date` and `first-bullet`: gate 4 covered them on the draft |

Gate 4 follows a recruiter's skim of seconds: name, current title and
employer, dates, previous title, education, the first bullet of the lead section.

Gate 6: parsers read the extracted text, not the rendered page. With no PDF
extractor `ats_check.py` prints this and exits 2; say the check did not run:

> Text layer not checked: no PDF text extractor here (pip install pypdf, or install pdftotext). Check the .docx master instead, or fall back to the pre-delivery checklist and tell the user the check did not run.

## Flow

1. **Read** the profile, the posting if any, and `market.md`. A profile from
   an older template may lack `Contact` (§1), `How I work` (§4), project
   blocks (§5) or the `Base resume:` line (§7): add the empty field in place
   first, then ask. Refresh `market.md` first when `market-pulse.md` §1 says
   to (a tailored resume: only when it is missing or never refreshed); if the
   refresh cannot run, say so and build from the profile alone. Its §4 is the
   only source of this year's screening habits and reviewer preferences; no
   reference file states them. A posting named: run the JD match first
   (`jd-match.md`).
2. **Pick the level and the template, and tell the user which and why in one
   line** ("Template C, Experience first: one relevant full-time role, under
   two years"). Profile §5 decides the level; a case between two readings
   takes the lower (the scorecard in `resume-revamp.md` uses the same levels).

   | Level | Test | Template |
   |---|---|---|
   | Fresh graduate | no relevant full-time role; internships, coursework and projects carry the page | C |
   | Early-career | a relevant full-time role, under about two years of relevant experience | C, Experience first |
   | Experienced | about two years or more | A; B for a career changer or after a long gap |

3. **Set the keyword targets.** One posting: its wording decides, and the
   demand table only orders the Skills block. No single posting (base resume,
   revamp, score): the top ten to twelve rows of the `market.md` §1 demand
   table found in at least 5 postings, terms and plain phrases alike
   ("month-end close", "stakeholder management"), that the profile supports
   (evidence ladder, `facts-policy.md` §8), in the postings' wording. A row
   with several senses ("reporting": writing reports, or building a reporting
   system) counts only in the sense the profile supports; name the sense in
   the count; unsure → unsupported. State the coverage as a count with its
   sample and date: "the profile supports 7 of the 12 most-asked skills,
   n=58, as of 2026-11-26" (wording floors: `market-pulse.md` §2). Name the
   unsupported rows to the user as gaps for the market position review
   (`market-position.md`); they never go on the page.
4. **Ask the gap questions** as one grouped batch (SKILL.md memory rules):
   - one raw line per role and per project in the user's own words — what
     they did, what changed — unless the profile line already is their words.
     Tighten and order them; never add a fact, a scene or a number. Text the
     user did not write is text they cannot explain in a screen;
   - per project: whether its link opens signed out; per project and per
     `How I work` tool the page will name: the explain lines
     (`facts-policy.md` §4) and, for a tool, one example of what changed and
     how they checked it; `How I work` empty: what they use day to day and
     check by hand;
   - where they used any skill §4 lists but §5 never shows (their roles and
     projects as options);
   - a missing number, with options, never estimated (`facts-policy.md` §2).

   Skip anything the profile answers: echo the assumption instead. Write the
   answers back to the profile.
5. **Draft and gate.** Write the markdown in the chosen template and save it
   (Versioning, Resume rules). Run gates 1 to 4 and revise until they pass; a
   later edit re-runs gates 2 to 4.
6. **Show and approve.** Show the draft inline as markdown, never only as a
   file, with the one-line audit result, the scan and lint results and what
   the reviewer pass changed. Ask for reactions, the file types they need
   and the PDF design. No .docx or PDF before approval.
7. **Build and check the file sent** (gates 5 and 6). Send what the posting
   or portal asks for; when it does not say, a text-based PDF from a
   single-column design and the .docx are both acceptable, neither called
   safest. Pre-delivery check: every gate that applies ran; say plainly any
   that did not.
8. **Record.** A tailored resume with a pipeline row:
   `sh ${CLAUDE_SKILL_DIR}/scripts/jh tracker.py set --company "<X>" --role "<Y>" --resume resumes/<company>-<role>-vN.md`,
   then ask whether it went out and, if so, set the row `applied`
   (`pipeline.md` §2). A base resume: replace profile §7 `Base resume:` with
   the file, the coverage count with its sample size and the market file's
   refresh date (`resumes/base-<role>-v1.md · 7 of 12 top terms, sample 58 ·
   market.md refreshed 2026-11-26`).

## Cover letters

Steps 1, 4, 5 and 6 of the Flow; skip 2, 3 and 7. Gates 1 to 3 run (gate 1
also checks the letter against the resume); there is no lint, build or
text-layer check. Always for one posting: none named → ask which job.

- Before drafting, the letter needs one **user-supplied story** (an event the
  user tells, or picks from options drawn from profile §5 and the STAR
  stories in `answers.md`) and one **company-specific fact** from the saved
  posting or the dossier (`company-dossier.md`). Neither → no letter: ask, or
  build the dossier. Step 4 asks for them.
- Beats, length and rules: the Application Guide's "Cover letter" section.
  The why-you beat maps 2–3 of the resume's wins onto the posting's stated
  needs. Specific enough that it could not go to another company.
- The claims audit covers every sentence about the user's past, not only
  numbers: the posting's domain words applied to the user's past work (the
  posting says "vendor contracts", the profile never mentions vendors) or a
  scene the profile does not state (a client escalation) are drops.
- Save as `letters/<company>-<role>-vN.md`, run gate 3 as
  `ats_check.py <file> --slop`, show it inline with the audit line and the
  scan result, approve, deliver (ask whether the portal wants a file or
  pasted text). Log it on the pipeline row:
  `sh ${CLAUDE_SKILL_DIR}/scripts/jh tracker.py set --company "<X>" --role "<Y>" --note "cover letter vN"`.

## Resume rules

- **Length, the only length rule:** one page under about two years of
  relevant experience, else at most two. The page count from the build
  decides. Cut old or irrelevant content first, never type below the floor
  in `resume-revamp.md` Step 3.
- **Bullets** are result-first: *Accomplished [X] measured by [Y] by doing
  [Z]*, where [Y] is a measure or named scope from the profile; a
  user-supplied estimate reads "~N" (`facts-policy.md` §3). No measure →
  scope, before and after, or who used it; never an invented figure.
- **The first bullet** is the one the lint checks: the first bullet under
  whichever of Experience or Projects comes first in the file (in Template C
  order, the first Projects bullet). It carries a measure (a count, a size, a
  duration, a before and after) or a named scope ("three couriers"); a
  version number is not a measure. A miss is a `warn`, never a FAIL: write the
  bullet on scope, before and after, or who used it, and mark the profile
  line `TBD` (`facts-policy.md` §2).
- **Mirror the posting's wording** for terms the profile supports (Application
  Guide, Tailoring & screening, which also bars stuffing and hidden text).
- **Projects** are optional: a user with no projects, or none that pass the
  gate, gets no section and nothing is invented to fill it; the jobs carry
  the proof. An entry takes the Template C form: two or three bullets (what
  it does and for whom, the user's part, one result or scope fact); two or
  three entries, strongest first. **Proof gate:** a project goes in only when
  it is in profile §5 with the user's part stated, there is one result or
  scope fact, and either its link opens signed out or it has none and the
  user can show the work in a screen (a document, a model, a campaign). A
  miss → ask once, or leave it off.
- **Skills block:** each group on its own line (`**Group:** item, item`),
  items short, a name and at most a few words of scope, never a sentence.
  Name each group for what its items are; the supported most-asked rows
  first. For a software role the groups are Languages, Frameworks, Tools (the
  one rule here that assumes software).
- **Ways of working:** the Skills block may carry a `How I work` group of
  named tools and practices from profile §4, short items only; `market.md`
  §4 (a tailored resume: the posting first) says which employers ask about
  now. Name only what the profile lists. A tool name alone is not proof: a
  bullet or the summary says what changed and how the user checked the work,
  and the user must be able to explain it (`facts-policy.md` §4).
- **Parser-safe:** no tables, columns, text boxes, images, or header/footer
  content; standard headings and fonts. Market norms decide photo and
  personal details: `markets/<cc>.md` §4 — ask, don't assume.
- **Software roles only:** the PDF design is single column (its text extracts
  in one reading order); the sidebar designs are for roles where design is
  the pitch.
- **Versioning:** every tailored resume and letter is its own file,
  `resumes/<company>-<role>-vN.md` or `letters/<company>-<role>-vN.md`, v1
  first. Edit in place until it goes out; a change after that is vN+1, never
  an overwrite. A resume for no posting is `resumes/base-<role>-vN.md`. The
  pipeline row names the version sent (step 8, `pipeline.md` §1).

## Template A — Reverse-chronological (experienced)

```markdown
# [Full Name]
[Target-role title] · [City, Country] · [phone] · [email] · [LinkedIn] · [portfolio or other work link, if any]

## Summary
[2–3 lines, tailored: identity + strongest quantified proof + what you're
aiming at. Cut the section if it adds no signal.]

## Experience
### [Job title] — [Company], [City] · [MM/YYYY – MM/YYYY]
- [Result-first bullet with a measure or named scope]
- [Result-first bullet with a measure or named scope]
- [Scope or context, one line]

### [Earlier title] — [Company], [City] · [MM/YYYY – MM/YYYY]
- [Result-first bullet]
- [Result-first bullet]

## Projects
[Optional; entries as in Template C, only those that pass the proof gate.]

## Skills
**[Group]:** …
**[Group]:** …
**How I work:** …

## Education & Certifications
[Degree — Institution — Year]
[Certification — Issuer — Year]
```

## Template B — Skills-forward hybrid (career changers, long gaps)

```markdown
# [Full Name]
[Target-role title] · [City, Country] · [phone] · [email] · [LinkedIn]

## Summary
[2–3 lines: the bridge — what you did before, what carries over, what you're
targeting now.]

## Core skills & proof
- **[Skill cluster from the posting]:** [one-line quantified proof it's real]
- **[Skill cluster]:** [proof]
- **[Skill cluster]:** [proof]

## Experience
[Reverse-chronological entries as in Template A, with briefer bullets — the
proof already leads above.]

## Education & Certifications
[As in Template A. Recent retraining/certs go first for career changers.]
```

## Template C — Early-career (fresh graduate or under about two years)

```markdown
# [Full Name]
[Target-role title] · [City, Country] · [phone] · [email] · [LinkedIn] · [portfolio or other work link, if any]

## Summary
[At most two lines: target role, strongest real proof, what you're after.]

## Education
[Degree — Institution — Year]
Relevant coursework: [only what matches the target]

## Projects
### [Name](https://link) — [tools used] · [YYYY]
- [What it does and for whom]
- [Your part]
- [One result or scope fact]

## Experience
### [Title] — [Company], [City] · [MM/YYYY – MM/YYYY]
- [Result-first bullet with a measure or named scope]

## Skills
**[Group]:** …
**[Group]:** …
**How I work:** …
```

With a relevant full-time role, Experience moves above Projects and
Education goes last; internships sit under Experience.
