# job-hunter

<p align="center">
  <img src="docs/workflow.svg" width="100%"
       alt="How job-hunter works: a weekly loop of roles (Scout, Qualifier, Networker, Writer, you submit, Coach, Operations) around the ~/job-hunt workspace, with Strategist (market refresh, review, growth plan) feeding the loop, growth items due returning from Operations, and an offer branching to Negotiator and Onboarder">
</p>

The diagram runs on a 14-second loop. A posting card travels round the ring
from Scout to Operations and turns into a resume at the Writer. Each role
drops its output into a file in your workspace, and the `pipeline.md` stage
lights up as the application moves along. The Strategist also writes
`market.md` and a growth plan, and an arrow carries growth items due from
Operations back to it. For the full 13-step 3D walkthrough, open [`docs/workflow.html`](docs/workflow.html) in a browser
from a clone. GitHub shows that file as source, and the page loads three.js
from unpkg, so it needs an internet connection.

job-hunter is a Claude skill that acts as a job-search agent and career coach
for tech and other white-collar roles. Three full runs have been made, all for Malaysia: two for a junior software engineer and one for an accounts executive; none for Singapore. Malaysia and Singapore come first
(JobStreet, MyCareersFuture, LinkedIn, local salary and notice norms); other
countries use a per-market template. It runs as a Claude Code plugin: your
profile, pipeline and contacts are markdown files in `~/job-hunt` by default,
and bundled Python scripts search the boards, fetch postings, track
applications, sample what live postings ask for, build resume files and check
them. It reads your profile before it answers, asks only about gaps, and
drafts only from facts in that profile (`references/facts-policy.md`). Every
request goes to one of nine roles:

| # | Role | What it does | Try saying | Claude Code verb |
|---|---|---|---|---|
| 1 | Strategist | Target roles, positioning, career map, cadence and runway; the market pulse and the market position review with its growth plan | "Where do I stand, what should I learn?" | (plain English) |
| 2 | Scout | Fresh openings from the boards, daily digest, shortlist | "Find me fresh openings this week" | `/job-hunter:search [rank] [--days N]` |
| 3 | Qualifier | Knockout check, legitimacy check, fit score, apply / stretch / skip | "Am I a fit for this?" + posting | `/job-hunter:match <posting>` |
| 4 | Writer | Resume tailor, base resume built from the demand table, revamp, HR-eye score, cover letter, screening answers | "Tailor my resume for this posting" | `/job-hunter:resume [tailor\|base\|revamp\|score\|cover]` |
| 5 | Networker | Referral map before applying, outreach, contacts CRM | "Who can refer me at Grab?" | (plain English) |
| 6 | Coach | Interview prep pack, mock interview, debrief, company dossier, soft skills | "Mock interview me for Friday" | `/job-hunter:interview [mock\|debrief\|company <name>]` |
| 7 | Negotiator | True annual comp, offer comparison, negotiation | "I got an offer — should I take it?" | `/job-hunter:offer` |
| 8 | Operations | Today view (growth plan due, market pulse, weekly review), weekly funnel review, stale and silent applications | "What should I do today?" | `/job-hunter:today [week] [YYYY-MM-DD]` |
| 9 | Onboarder | Resignation, notice, references, background check, 30-60-90 plan | "I accepted — what now?" | (plain English) |

Those six verbs are the whole command surface. Strategist, Networker and
Onboarder work in plain English: ask in a sentence and the same role answers.

## Install — Claude Code

Needs Claude Code, `git`, and Python 3.10 or later (or `uv`, which the launcher uses when no working Python is found).

```sh
claude plugin marketplace add cincaoais/job-hunter
claude plugin install job-hunter@job-hunter
```

Start a new session afterwards. The repository `cincaoais/job-hunter` is
private: you need read access to it on GitHub, and Claude Code clones it with
`git` using the credentials already on your machine (it never prompts).

- The `owner/repo` shorthand tries SSH first and falls back to HTTPS. To use
  SSH explicitly, add the marketplace by its SSH URL:

  ```sh
  claude plugin marketplace add git@github.com:cincaoais/job-hunter.git
  ```

  SSH needs a key that works without a passphrase prompt (for example one
  loaded in `ssh-agent`) and github.com in `known_hosts`.
- HTTPS needs a stored credential: `gh auth login`, then `gh auth setup-git`.
  On a machine without a GitHub SSH key, set
  `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` to skip the SSH attempt.

Updates: `claude plugin marketplace update job-hunter`, then
`claude plugin update job-hunter@job-hunter` and restart; or turn on
auto-update for the marketplace under **Marketplaces** in `/plugin`. An
installed copy changes only when the plugin's `version` changes.

**From a clone** (for working on the skill itself):

```sh
git clone git@github.com:cincaoais/job-hunter.git
cd job-hunter
python build.py
```

`python build.py` validates the skill files; it is the same as
`python build.py --check`. The scripts run through
`sh skills/job-hunting/scripts/jh <script>.py …`, a small POSIX-sh launcher;
its Python detection is described under [Windows](#windows). `sh jh --help` lists the scripts, and the launcher keeps Python from writing cache files into the plugin folder.

## First run

In Claude Code:

1. `/job-hunter:today` — runs `tracker.py today`. With no workspace yet it
   prints `No workspace found — run: sh …/jh workspace.py init`; say yes
   when Claude offers to run it. From a clone you can run it yourself:

   ```sh
   sh skills/job-hunting/scripts/jh workspace.py init
   ```

   The installed plugin keeps the launcher and its copy of the scripts under
   `~/.claude/plugins/cache/job-hunter/job-hunter/<version>/skills/job-hunting/scripts/`;
   the commands use that path for you.
2. Give it your resume (paste it or name the file) and say what you are
   looking for. It fills `profile.md` from the resume first, then asks one
   grouped batch of questions about what is missing, writes the search
   keywords the Scout needs and closes the first session with the market
   position review (below). A first session takes about 15 to 20 minutes and three rounds of
   questions, with some waiting on searches.

`sh skills/job-hunting/scripts/jh workspace.py where` prints the workspace it
will use: `$JOB_HUNT_DIR` if set, else `./job-hunt/` if that folder exists in
the current directory, else `~/job-hunt`. `init` creates only what is missing
and never overwrites, so an older workspace gains `market.md` and `market/` on
its next `init`:

| Path | Holds |
|---|---|
| `profile.md` | Snapshot, targets and search criteria (§1–§3 feed `search_jobs.py`; Location may carry a note, and an optional `Search salary floor` line sets the knockout floor), skills, experience and projects, positioning and market position, `Growth plan` table, weekly cap |
| `pipeline.md` | One row per company and role: source, channel, stage, next action, due date, resume sent; an Offers table |
| `contacts.md` | Networking CRM: relationship, last touch, next touch, status |
| `answers.md` | Screening answers (salary, notice, work authorization, …), STAR stories, project walk-throughs, references |
| `market.md` | Dated market facts for your target role: what postings ask for, published reports, hiring practice, pay bands; refreshed when over 30 days old |
| `market/` | Snapshots written by `market_demand.py` (`demand-<cc>-<role>-<date>.json`), the history file `demand-history.json`, and `cache/` (the day's searches, descriptions read and blocked boards; safe to delete) |
| `seen-jobs.json` | Postings already shown, so each search lists only new ones |
| `postings/` | Saved postings (`fetch_posting.py --save`) |
| `resumes/`, `letters/` | Versioned resume and cover-letter drafts and the built files |
| `dossiers/` | Company briefs |
| `reviews/` | Weekly review files (`<date>.md`, from `tracker.py digest`) and market position reviews (`position-<date>.md`) |
| `interviews/` | Prep packs, mock scorecards and debriefs per pipeline row, written by `interview.py` (every file carries `contract: 1`), plus a generated `question-bank.md` |

Each workspace session ends with one `saved: …` line naming the files and
sections it changed.

## Scripts

In `skills/job-hunting/scripts/`, all run through the `jh` launcher. The core
uses only the Python standard library. A missing optional package is named in
the output and the script carries on without it, except a PDF check with no
extractor, which exits 2. Each script prints its usage with `--help`. The
skills run them for you.

| Script | What it does | Optional extras |
|---|---|---|
| `workspace.py` | `init` creates the workspace from the templates (including `market.md` and `market/`); `where` prints the resolved path | — |
| `search_jobs.py` | Searches JobStreet (MY/SG), MyCareersFuture (SG) and LinkedIn guest search with the profile's criteria (flags override: `--keywords --location --country --days --salary-min --sources --pages --limit --all --no-seen`), drops seen postings and knockouts (dealbreakers, the salary floor, a title two or more levels from your target seniority, a title off your role, listed under Knocked out), ranks by freshness with on-role titles first; `--limit N` caps the table rows, not the JSON; sends only the place from the profile's Location, not a note after it; `--markdown` or `--json` (which also carries MyCareersFuture's skill tags and the totals JobStreet and MyCareersFuture report). The `Sources:` line names any board in your profile it has no script for, and a board with no rows while another has rows, with the location sent | — |
| `fetch_posting.py` | A posting URL, JobStreet id or MyCareersFuture uuid → markdown in `postings/<slug>.md` (`--save`); `--stdin` takes pasted text (the same text again overwrites the file); LinkedIn results-page links with `currentJobId` work; exit 3 when the page is blocked by a bot challenge or a login wall, and exit 4 with `not found: …` when the job is gone or `unavailable: …` when the board did not answer | `cloakbrowser` (pages behind a bot challenge) |
| `market_demand.py` | Samples live postings for a role and country (`--role` comma-separated title keywords, `--country MY\|SG`, the only markets it covers, `--location` (a city or state; default the profile's Location; `""` for the whole country), `--days 30`, `--sample 60`, `--refresh`, `--json`; defaults from profile §2 and §1). Samples only postings whose title matches the role's title variants: titles sharing every word of a keyword first, near matches only to fill, the rest never read; it prints a `Variants searched` line and a `Titles left out` line so you can add variants. Counts what they ask for with no fixed skill list, and prints a demand table with entry-level share and trend, new and rising terms, unlabelled terms, your skills in the sample (notes in brackets after a skill are ignored) and caveats (which name a term whose share is raised because a role keyword names it). A term is listed only with 3 or more postings from 3 or more companies. Writes `market/demand-<cc>-<role>-<date>.json`, `market/demand-history.json` and `market/cache/`; touches nothing else; a rerun the same day makes no request (`--refresh` ignores the cache) | — |
| `posting_terms.py` | The skills a saved posting names: it reads the posting as blocks (must, nice, duty, skip) and prints its technical terms and plain skill phrases, with no fixed skill list (`assets/term-hints.txt` only helps with names that look like everyday words). `ats_check.py` and `market_demand.py` import it, so a keyword check and the market scan read a posting the same way; `--json` | — |
| `tracker.py` | `add`, `set` (pipeline rows), `today` (overdue, due today, interviews, stale, auto-cold and contacts due, then `Rows to fix`, `Profile upgrade`, `Growth due`, `Applications` (nothing logged yet, or nothing for 14 days; counted from the first search or, with none, the market position date or the first review), `Weekly review` and `Market pulse` lines when they apply, in that order), `funnel`, `digest` (writes `reviews/<date>.md`), `contacts` (touches due), `contact` (upsert a contact); `--today YYYY-MM-DD` overrides the date. Read commands exit 0 even with no workspace; a write command with no workspace exits 2 | — |
| `interview.py` | `new`, `outcome` (prep, mock and debrief files per pipeline row; every file carries `contract: 1`), `bank` (rebuilds `interviews/question-bank.md`); a write with no workspace or no matching pipeline row exits 2 | — |
| `build_resume.py` | Resume markdown (Template A, B or C) → ATS `.docx` (`--docx`, standard library only, links clickable), presentation `--html`/`--pdf` from five templates (`--template chicago`, `executive`, `corporate-sidebar`, `accent-band`, `creative-sidebar`), JSON Resume (`--json`; a section it cannot place is named on stderr). Skill groups keep the resume's order; a relative `resumes/<file>.md` is also tried in the workspace. `--pdf` prints `PDF: N page(s)` and, to drop a spill onto a second page, retries at a smaller print size down to 90% | `playwright` with Chromium for `--pdf`, else `cloakbrowser`; with neither it writes the `.html` and prints "PDF skipped", which names the Python it checked; with playwright but Chromium will not launch, "PDF skipped" names `PLAYWRIGHT_BROWSERS_PATH` and `playwright install chromium` |
| `ats_check.py` | What a parser reads from a `.docx`, `.pdf`, `.md` or `.txt`: keyword coverage (`--posting` or `--keywords`; a posting's technical terms are all kept, and the 25-keyword limit applies only to phrases from its requirements text), 6-second lint (`--lint`, `--target-title`; the first bullet of Experience or Projects with no measure or named scope is a `warn`; a section with no bullets is a `FAIL`; no such section is a `skip`; a `warn` when the text layer has ligature glyphs; a PDF skips the date, first-bullet and title checks), banned-phrase scan (`--slop`), extracted text (`--text`), `--json`; a relative file or `--posting` path missing from the current folder is tried in the workspace | `pypdf` or poppler's `pdftotext` for PDFs; with neither, a PDF check exits 2 and says so |

Optional installs:

```sh
python -m pip install certifi         # TLS on python.org Python for macOS
python -m pip install cloakbrowser    # blocked posting pages; PDF fallback
python -m pip install playwright && python -m playwright install chromium   # PDF rendering
python -m pip install pypdf           # PDF text for ats_check.py (or install poppler for pdftotext)
```

On Python from python.org's macOS installer, board requests fail with
`CERTIFICATE_VERIFY_FAILED` until you run
`/Applications/Python 3.x/Install Certificates.command` or install
`certifi`, which the scripts use when present. They never turn TLS
verification off.

## The daily and weekly loop

| When | Run | What happens |
|---|---|---|
| Daily | `/job-hunter:today` | Overdue and due follow-ups, interviews this week, stale rows, auto-cold candidates, contacts due; plus, when they apply, `Applications` (nothing logged yet or for 14 days; Claude asks what blocks the next one), `Growth due` (growth-plan rows due within a week), `Market pulse` (`market.md` missing, never refreshed or over 30 days old) and `Weekly review` (the last over 7 days ago). Claude drafts the follow-ups, asks before marking a row cold, asks for a one-line update on each growth row, and on `Market pulse` refreshes `market.md` and runs the position review |
| Daily | `/job-hunter:search [--days N]` | New postings only (`--days 2` for the daily digest), knockouts applied, fit reasoning and a referral path per row |
| Daily | `/job-hunter:search rank` | Batch-triage the unseen backlog into a ranked shortlist: every posting fetched, knockout pre-check, fit score, deal-breaker vetoes; pick a row and `/job-hunter:match` runs in full |
| On `Market pulse`, or when you ask "am I behind", "what should I learn" | Plain English (Strategist) | Refreshes `market.md` when it is over 30 days old, then the market position review: where your stack, level and pay sit against the postings you sampled, what is in your favour, a direction and a growth plan (two to four skills, each with a proof artifact and a due date). Saved to `reviews/position-<date>.md`; the plan lives in profile §9 |
| Per posting | `/job-hunter:match <posting>` | Saves the posting, runs the knockout pre-check, legitimacy check and fit score, gives an apply / stretch / skip verdict |
| Before applying | "Who can refer me at <company>?" (plain English, Networker) | Referral map (people searches as LinkedIn links), one outreach message, the touch logged in `contacts.md` |
| To apply | `/job-hunter:resume tailor <posting>`, `/job-hunter:resume cover <company and role>` | Resume: reads `market.md`, drafts inline, a reviewer pass, then on approval a claims audit, banned-phrase scan and 6-second lint, `build_resume.py` (the `.docx` master always, a PDF when wanted; send what the posting asks for) and `ats_check.py` on the file sent; the resume sent is recorded on the pipeline row. Cover letter: saved, claims-audited and scanned before you see it |
| As needed | `/job-hunter:resume base` | A base resume for no single posting, built from the demand table: only terms your profile supports reach the page, and the gaps go to the position review |
| Weekly | `/job-hunter:today week` | Sent → response → interview → offer by channel and source, the first leaking stage, one change for next week, the growth plan read back; writes `reviews/<date>.md` |
| As they come | `/job-hunter:interview [mock\|debrief]`, `/job-hunter:interview company <name>`, `/job-hunter:offer`, "I accepted — what now?" | Prep pack or mock, company dossier, offer read, post-offer steps |

Referral comes before application because a referral turns a ~3% cold
application into a ~40% interview chance (Ashby, 38M applications, 2025/26).
The weekly application cap and outreach target live in profile §8. For a
recurring digest, run `/loop 1d /job-hunter:search` in Claude Code.

## Windows

The scripts run through `sh skills/job-hunting/scripts/jh <script>.py …`. The
`jh` launcher picks the first working Python 3.10+ — `python3`, then
`python`, then `py -3` — and falls back to `uv run` when none of them starts.
A Windows Store `python` alias that exists but cannot start fails the version
probe and is skipped, so `jh` moves on to the next candidate. Run it from Git
Bash or another shell that provides `sh`.

- The default workspace is `$env:USERPROFILE\job-hunt`; to put it elsewhere,
  set `$env:JOB_HUNT_DIR = "D:\job-hunt"` for the session or
  `setx JOB_HUNT_DIR D:\job-hunt` for new shells.
- `.gitattributes` keeps `.py`, `.md`, `.html`, `.json` and `.yml` files LF,
  and the tests check that the checkout has no CRLF.

## Layout

| Path | What it is |
|---|---|
| `.claude-plugin/plugin.json` | Plugin manifest: name `job-hunter`, version |
| `.claude-plugin/marketplace.json` | The marketplace that lists the plugin, so `claude plugin marketplace add` works on this repo |
| `skills/job-hunting/SKILL.md` | The main skill: workspace setup, memory rules, the nine-role router, principles |
| `skills/job-hunting/references/` | One file per role or flow (including `interview-debrief.md`, `market-pulse.md` and `market-position.md`); `markets/` holds `my.md`, `sg.md` and `_template.md` for other countries |
| `skills/job-hunting/scripts/` | The scripts and their `jh` launcher, `_common.py`, `posting_terms.py` (the term reader `ats_check.py` and `market_demand.py` share) and `sources/` (one module per board) |
| `skills/job-hunting/assets/` | Workspace, profile and market (`market-template.md`) templates, `interview-*-template.md`, five resume HTML templates, `slop-phrases.txt`, `term-hints.txt` (names that look like everyday words, for `posting_terms.py`) |
| `skills/<verb>/SKILL.md` | The six command skills: `interview`, `match`, `offer`, `resume`, `search`, `today` |
| `build.py` | Validates the skill files (`--check`, which is also the default action) |
| `tests/` | pytest suites, `fixtures/` (including recorded board responses), `behavioral-scenarios.md` |
| `docs/backlog.md` | Open follow-up items carried over into this version |
| `docs/workflow.svg` | The animated diagram at the top of this README (no scripts; SVG/CSS animation only) |
| `docs/workflow.html` | Interactive three.js walkthrough of the whole workflow in 13 steps; open it in a browser |
| `.github/workflows/ci.yml` | Fast tests and `build.py` on Ubuntu and Windows; the `browser` tier in a separate Ubuntu job |

## Development

```sh
python -m pip install pytest
python -m pytest -q                     # fast tier: offline, no browser (the default)
python -m pip install pypdf playwright && python -m playwright install chromium
python -m pytest -q -m browser          # browser tier: prints real PDFs with Chromium
python -m pytest -q -m network          # live: a JobStreet search, a MyCareersFuture search, a JobStreet posting fetch
python build.py                         # validates the skills (same as --check)
claude plugin validate .                # plugin and marketplace manifests
```

`pytest.ini` excludes the `network` tier (three live tests) and the `browser`
tier by default; `-m network` and `-m browser` run them. A machine without
`pypdf` or Chromium skips the browser tier unless `JH_REQUIRE_BROWSER` is set.

The skill's content lives only under `skills/`. To release, set the same
version in `.claude-plugin/plugin.json`, the entry in
`.claude-plugin/marketplace.json` and `metadata.version` in
`skills/job-hunting/SKILL.md` — `tests/test_build.py` checks that the three
agree — and merge to `main`, the default branch. CI runs the fast tests and
`python build.py --check` on Ubuntu and Windows, and the `browser` tier
(with `JH_REQUIRE_BROWSER=1`) in a separate Ubuntu job; it never runs `network`.

Behaviour tests:
[`tests/behavioral-scenarios.md`](tests/behavioral-scenarios.md) holds
scenarios A–Y, run as fresh-agent sessions and graded against a checklist,
with results for rounds 1–5. V, W and X (a junior's resume with no metrics,
the first run, three knockouts on one requirement) cover the v7.1 flows and
have not been run yet; chat-mode lines in A–L and U are marked stale. In Round
4 (the v6 workspace-mode scenarios, 2026-09-27) M, N, O and P passed with
minor gaps and Q failed one checklist item: the references brief was
described, not drafted, and the `withdrawn` tracker commands were promised,
not shown. In Round 5 (the interview scenarios R–U, 2026-10-02) all four
passed, R and T with minor gaps, after one hardening pass.

## What it deliberately does not do

- **Auto-apply bots.** It drafts; you submit. `answers.md` keeps truthful
  screening answers ready to paste instead.
- **Live interview copilots.** Coaching happens before the interview, not
  during it.
- **Logging in to job boards.** The scripts use public board APIs and pages
  only; there is no login automation anywhere.
- **Scraping boards that block bots.** Glassdoor, Glints and NodeFlair are
  not scraped; salary data from them is read through live web search and
  cited.
- **Inventing facts.** No invented metrics, achievements, titles, competing
  offers or constraints. A missing number is asked for, and an estimate you
  supply is labelled as one. A skill or project your profile does not support
  never reaches a resume, however many postings ask for it.
- **Stating the market from memory.** Hiring trends are not written into the
  skill. Demand comes from sampling live postings (`market_demand.py`), and
  hiring practice, reports and pay bands from sources the agent cites with a
  date in `market.md`; a share is quoted with its sample size.