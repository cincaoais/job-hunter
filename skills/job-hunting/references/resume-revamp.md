# Resume Revamp & HR-Eye Score

For when tailoring edits aren't enough: the resume is technically fine but
visually forgettable, the user says it looks plain / unattractive / "not
something I'd shortlist if I were HR", asks to **revamp**, **redesign**, or
**score** it, or the funnel diagnosis (`pipeline.md` §5) shows replies
stalling after targeting and channel mix check out. Score first,
then rebuild content **and** design from the ground up — never patch
sentence by sentence. Every claim follows `facts-policy.md`. Read `market.md`
first (`resume-builder.md` step 1); its §4 holds this year's screening habits.

## Step 1 — HR-eye scorecard (0–100)

Get the resume: a .docx/.pdf through
`sh ${CLAUDE_SKILL_DIR}/scripts/jh ats_check.py <file> --text`, the file
profile §7 names (a paste is saved as `resumes/original-<date>.md` at intake),
or pasted text, which you save the same way. No resume yet → say so, score
nothing, build from the profile.

Screening runs in the order in the Application Guide (Tailoring &
screening): knockouts and hard requirements → volume and timing → ranking by
search or by a model → a human skim of seconds → the hiring manager. Read the
resume as the last three readers. Five dimensions, 20 points each. **A heading's
presence earns nothing — only content quality counts**, and the marks are
level-aware: levels are defined in `resume-builder.md` (Flow step 2) as
fresh graduate, early-career and experienced.

Marks per dimension: low 0–6, middle 7–13, high 14–20; **G** fresh
graduate, **E** early-career, **X** experienced where levels differ.

| Dimension | Low | Middle | High |
|---|---|---|---|
| **First impression** | No target title; generic filler ("dynamic team player"); dead bottom third | Target title and one differentiator, buried below the top third | Differentiators in the top third, hierarchy pulling the eye to them — **G** degree and a linked project; **E** current role and best project; **X** scope and strongest result |
| **Impact evidence** | Duty-verb bullets ("responsible for", "assisted with"); **G/E** projects, if any, named with no outcome | Result-first bullets, but no measure or named scope | Strong verbs and a measure or named scope on every lead bullet. **G/E:** Projects bullets earn these marks when there are any (who used it, scope, before and after); with none, the jobs earn them. **X:** the marks come from the jobs |
| **Relevance** | Not positioned for the role and market; none of the supported terms | Role clear; supported terms present but not in the posting's wording (the JD match; with no posting, `market.md` §1), or order misfits the level | Order fits the level — **G** education and projects first; **E** experience then projects; **X** no school detail — and supported terms lead the Skills line |
| **Credibility & hygiene** (same at every level) | A `[add URL]` placeholder or private link; undated entries; claims with no profile source | Complete contact block, links work; a few soft or unexplained claims | Every project link public (when it has one), dates consistent, no typos, every claim traceable and explainable in a screen (`facts-policy.md` §4) |
| **Design & ATS** (same at every level) | Over the length rule; sidebar on a software role; broken text layer | Within the length rule, clean text layer, uneven typography | Typography rules below met; parser-safe master; one clean fill; photo and personal details per market norms |

Output: the score, the table with per-dimension marks, and **max 8
suggestions ranked by impact (high / medium / low), each with a concrete
example rewrite** — never "strengthen your bullets" without showing one
strengthened. Deliver misses as actionable one-liners, not lectures. For
a pasted text resume leave **Design & ATS** unscored, report the total out of
80 (rebuild below 56), and score all five on the built file in Step 4.

**Anti-pattern warning.** Many free "resume score" tools award points for
section *presence* (Objective, Hobbies, Interests, Declaration). Do not:
those sections are filler or actively dated in most markets (MY/SG
included), and presence-scoring is trivially gameable. If the user arrives
with such a score, explain the difference once and move on.

## Step 2 — Revamp, don't patch

A `score` request stops at the Step 1 report; below ~70 (56 of 80) offer the rebuild,
never start it unasked. If the user asked for a revamp: rebuild from the
profile and the scorecard. Everything is allowed to change — structure,
section order, positioning, wording, design tier — except the facts.
Follow the builder flow (`resume-builder.md`) — its gate order is the only
one.

Content moves that need no invented numbers:

- Summary cut to 2–3 lines (two in Template C); the differentiators (certs,
  licenses, languages) named in line one, not buried mid-paragraph.
- Mine the **countable truths** already in the profile: number of languages,
  certifications, years/duration, team lead scope, locations covered. "4
  languages" and "2 years across Klang Valley events" are real numbers.
- Layout by level (`resume-builder.md` Flow step 2): a fresh
  graduate or early-career user gets Template C — Education in the top half
  for a graduate, Experience first once there is a relevant full-time role;
  high school one line max (or cut once a degree exists).
- Fill a thin page with real substance — a Projects section that passes the
  proof gate, internships, relevant coursework — never font inflation or
  padding sections.
- Soft skills are **evidenced, not listed**: a "Soft Skills: communication,
  teamwork" line weakens the page; multilingual client work proves it.

## Step 3 — Design: fresh from the gallery, never from the old file

**Master** — .docx, single column, parser-safe per `resume-builder.md`.
Always built; portals get the file they ask for, else the master or a
text-based PDF from a single-column template (`resume-builder.md` Flow step 7).
`sh ${CLAUDE_SKILL_DIR}/scripts/jh build_resume.py resumes/<file>.md --docx`.

**Presentation copy** — PDF for human readers (referrals, direct email,
career fairs, printed copies). **Never inherit the incoming resume's
layout** — a revamp that keeps the old skeleton reproduces exactly what
scored low. Instead, recommend the two gallery templates that best fit the
target industry, describe each in one line, and let the user pick.

Software and engineering roles: single-column templates only (Chicago,
Executive, Accent band); the sidebar ones suit roles where design is the pitch.

**Archetype check (mandatory before recommending).** Classify the incoming
resume in one line — column count, header style, accent color and
placement (e.g. "centered name, navy heading rules, single column ≈
Chicago"). Both recommended templates must be **structurally different**
from that archetype: different column structure or accent placement, not
just new fonts and better words (for a software role both picks stay single
column and differ in header and accent placement). A pasted text resume has no layout: ask the user in one
question what the old one looked like, or skip the check and say so. A rebuild that lands back on the old
archetype reads as "nothing changed", however much the content improved —
this is the single most common way a revamp disappoints. When the industry
default *is* the old archetype (plain single-column finance resume →
Chicago), say so explicitly and put the nearest structurally distinct
option (usually Corporate sidebar) first — the user picks the trade-off
between safest-conventional and visibly-redesigned.

### Template gallery

| Template | File | Layout | Signature look | Fits |
|---|---|---|---|---|
| **Chicago** | `assets/templates/chicago.html` | Single column | Black on white; 1pt rules under headings; one muted accent (navy/deep gray) used only structurally; serif or neutral sans; no icons or skill bars | Banking, finance, law, consulting, government — the conservative default |
| **Executive** | `assets/templates/executive.html` | Single column, generous margins | Name at ~1.85× heading size; thin hairline rules; near-monochrome; whitespace does the talking | Senior/managerial roles in any conservative industry |
| **Corporate sidebar** | `assets/templates/corporate-sidebar.html` | Two-column, light-tint sidebar (25–35% width) | Sidebar holds skills, certs, languages; main column keeps summary + experience + education | Standard corporate, client-facing, HR/ops/sales |
| **Accent band** | `assets/templates/accent-band.html` | Single column + full-width solid accent header band | Name/title reversed out of the band; skill tags as subtle pills; clean sans | Tech, product, data — modern look without a sidebar |
| **Creative sidebar** | `assets/templates/creative-sidebar.html` | Two-column, solid-accent sidebar | Saturated sidebar; skill tags; optional small headshot where the photo rule allows | Design, marketing, media, startup-facing roles |

All five share the typography numbers below — they differ in structure and
accent placement, so the same content drops into any of them.

Typography numbers that work (any tier):

- Body 10pt — floor is 9pt; the build never shrinks the print, so over
  the length rule **cut content, never shrink text**.
  Headings ~14pt; name ≈1.5× heading size (up to 1.85× for an executive
  look); secondary text (dates, locations) 0.875× body; line-height 1.4–1.5.
- Bold means semibold (600), not heavy; hierarchy comes from size and
  weight, not gray-on-gray.
- Dates right-aligned on the same row as the title; one accent color used
  structurally (rules, sidebar tint) and never for body text.
- Spacing on one rhythm: pick a base gap; item gap = 1×, section gap ≈ 2×.
  A consistent rhythm is most of what reads as "designed".

### Presentation-copy build mechanics

The ATS master stays .docx. But sidebar, accent-band, and photo
layouts do **not** survive docx generation reliably — build the
presentation copy as **HTML/CSS rendered to PDF** (one file, print CSS,
exact page size): multi-column grids, tint blocks, and image placement
hold precisely there. Content stays the master's wording; only the
shell differs (the PDF makes each link's label clickable, and the .docx shows the short address after the label).

- One run builds both —
  `sh ${CLAUDE_SKILL_DIR}/scripts/jh build_resume.py resumes/<file>.md --docx --pdf --template <name>`,
  where `<name>` is the gallery file's name (`chicago`, `executive`,
  `corporate-sidebar`, `accent-band`, `creative-sidebar`). If the PDF
  step is skipped because no renderer is installed, follow the line the
  script prints.

### Photo rule

Never a photo in the ATS master. For the presentation copy, decide the
market's norm crossed with the role's norm (client-facing or not), and
state the decision and its reason to the user. `markets/<cc>.md` §4 says
what a country expects. A country with no market file: look it up now and
cite the source. When unsure, **omit** — a missing photo almost never
rejects a resume; a present one can. **The user's stated preference wins**:
if they want a photo where the norm says skip (or vice versa), state the
trade-off in one line and build what they chose
(`build_resume.py ... --pdf --photo <path>`; the .docx never carries one).
If a photo goes in: recent professional headshot,
plain background, business attire, small, top corner of page one.
LinkedIn/JobStreet **profile** photos are a separate matter and always
recommended. `markets/<cc>.md` §4 holds the per-country resume detail.

## Step 4 — Re-score before delivery

Run the same scorecard on the revamped draft and report **before → after**
per dimension. Ship only when the build meets the length rule and the file
sent passes gates 5 and 6 (`resume-builder.md` Gates). If a dimension
didn't move, say why
(usually: a real number only the user can supply — name exactly which
bullet is waiting for it).
