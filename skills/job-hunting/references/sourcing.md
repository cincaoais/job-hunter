# Sourcing — the Scout role

Find fresh openings continuously, filter hard, and hand every survivor to the
Qualifier with its referral path attached. Recruiters screen day-one
applicants first (Blind recruiter AMA, 2026 — one practitioner report, a
heuristic); a fresh posting is worth more than an old one. A market figure
here keeps its source and date; the user's `market.md` §3 wins when it
holds a newer one. Never count demand from titles or teasers: it needs fetched
descriptions and a stated sample size (`market-pulse.md`).

## 1. The fallback ladder — say which rung you used

Work down this ladder and state the rung in the first line of the shortlist
("Source: search_jobs.py, 3 boards, --days 2").

1. **`search_jobs.py`**. Reads profile §1–§3 (location,
   market, keywords, boards, salary, dealbreakers), queries
   JobStreet MY/SG, MyCareersFuture (SG) and LinkedIn guest search, dedupes
   against `seen-jobs.json`, applies knockouts, and ranks by freshness:

   ```
   sh ${CLAUDE_SKILL_DIR}/scripts/jh search_jobs.py --markdown --days 2
   sh ${CLAUDE_SKILL_DIR}/scripts/jh search_jobs.py --keywords "data engineer" --country SG --days 7
   ```

   Flags: `--keywords --location --country MY|SG --days --salary-min
   --sources --pages --limit N --all --no-seen --json`. Defaults come from
   the profile; `--days` defaults to 30; flags override; `--limit` caps the
   table, not the JSON. A second run the same day prints `0 new since last
   run` — add `--all`.
2. **Scoped web search** — `site:my.jobstreet.com <role> <city>`,
   `site:sg.jobstreet.com …`, `site:mycareersfuture.gov.sg …`,
   `site:linkedin.com/jobs …`, plus the niche boards in `markets/<cc>.md` §1
   the script does not cover (for a junior in MY: `site:hiredly.com`,
   `site:glints.com`). Web search sees public listing pages only, never a
   logged-in feed; say so. A board the Sources line reports as not searched
   is covered here the same way; a posting the user finds there goes through
   `fetch_posting.py` or paste.
3. **The user pastes** postings or URLs. Save each with
   `sh ${CLAUDE_SKILL_DIR}/scripts/jh fetch_posting.py <url> --save`
   so the Qualifier has the full text (a LinkedIn link copied from a results
   page, `…currentJobId=<id>`, works); `--stdin` accepts pasted text, and
   pasting the same text again overwrites the file; exit 3 means the page is
   blocked by a bot challenge or a login wall — ask for the text or suggest
   `pip install cloakbrowser`. Exit 4 with a message starting `unavailable:`
   means the board did not answer (try later or paste the text), while
   `not found:` means the job is gone.

Never answer from memory: listings and salaries change daily.

## 2. Reading the script's output

`search_jobs.py --markdown` prints:

- `## N new postings (M knocked out, S seen before)`; one result prints
  `## 1 new posting`, none prints `## 0 new since last run`, same tail, and
  the window follows as ` · last 30 days` (` · last day` for one day)
- the main table `# | Posted | Source | Company | Role | Location / mode |
  Salary | Link` — on-role titles first, neighbours after; in each, fresh
  first, then salary, then board priority, never fit: §6 adds the fit columns.
  Exact repeats show once. `Titles: rows 54-98 share only part of a keyword
  with the title.` marks where neighbours start; with `--limit` it adds
  `showing the first 10 of 98, the rest stay unseen (--limit raises the cap)`
- `### Knocked out` — `Company — Role: reason`, where the reason is
  `dealbreaker: <phrase>` (a phrase after "no", "not", "non", "without" or
  "never" does not count: "no 6-day work week" stays), `salary below floor`
  (the floor is profile §3 `Search salary floor`, else the low end of the
  salary expectation; checked only against pay in its currency — the
  profile's, else the market's), `seniority: <word>` (the title's level word
  is two or more steps from profile §2 `Target seniority`; a level word in the
  user's own keywords is part of the role name and is not counted) or
  `off-role title` (a wanted role here → tell the user to add that variant).
  Postings older than `--days` are dropped silently before this step and
  never listed. Knocked-out rows are not remembered as seen, so they
  reappear if the criteria change.
- `Sources: jobstreet 42 · mcf 10 · linkedin 12 (HTTP 429 at page 2,
  stopped) · mcf skipped: SG only` — count first, warnings in parentheses.
  A `no rows for location` warning → make profile §1 Location one place, no
  note, and run again.
  Read this line every time; a board that stopped early means the shortlist
  is partial. `(unsupported country XX)` beside a board means it
  has no search for that market. A source line that says "cards found but none parsed — the
  page format may have changed" means that board's results are missing this
  run; tell the user rather than reporting a quiet market. `<board> not
  searched: no script source` (a board named in profile §2) → run rung 2 for
  that board's public pages and apply at the direct channel (§4).

## 3. Freshness and cadence

- Daily: `--days 2`. Weekly sweep: `--days 7`. The default window is 30
  days; postings under 48 hours old go first; anything older than 30 days is
  a repost until proven otherwise (this tool's rules of thumb, not measured
  data).
- Optional: a recurring digest with Claude Code's
  `/loop 1d /job-hunter:search` or a `/schedule` routine; each run shows
  only what is new since the last.
- Weekly cap: the hours rule in `strategy.md` §5; the rest goes to outreach
  (`networking.md`).
- One shot per company: never apply twice to the same company within 90
  days; re-applying to the same company halves the response rate (Huntr,
  Q1 2026, as of 2026-Q1). Check `pipeline.md` first.

## 4. Route to the direct channel

A board listing is often a mirror of the company's own careers page. Before
applying, find the direct posting (career page, Greenhouse/Lever/Workday
link) and apply there: direct applications beat Easy Apply. Log `Source` as the place the application actually went (`career
page`, not `LinkedIn`).

Agencies are a real channel in MY/SG — which agencies: `markets/my.md`,
`markets/sg.md`; how to work with them: `networking.md` §6.

## 5. Legitimacy — flag it, never present it clean

Check every shortlist row; a hit goes in the Red flags column, and a scam
stays off the shortlist entirely.

**Cap signals** (the Qualifier caps the verdict at stretch, `jd-match.md`
§2): reposted for more than 30 days; "always hiring" evergreen wording; the
same ad across many cities. **Notes only** (common on legitimate ads, no
cap): vague team or scope; no named hiring manager or team. Scam signals: pay far above market for vague work;
off-platform contact (WhatsApp/Telegram first); requests for personal or
banking details before an interview; upfront fees for training, kit or
"processing"; pressure to decide today. A MyCareersFuture applicant count
above 200 is a competition signal (a rule of thumb), not a ghost signal —
mention it, do not drop the row.

## 6. Present the shortlist

Add the judgment columns to the script's table and keep it short — a
high-fit dozen beats a noisy fifty, with one or two stretch targets:

| # | Posted | Source | Company | Role | Location / mode | Salary | Fit /10 | Why it matches | Red flags | Link |

- `Fit /10` scores against §2/§3; `Why it matches` names the must-haves
  hit and any stretch; `Red flags` holds §5 findings or "—". A row whose
  visible years ask 3 or more above profile §5, or whose location or work
  pass fails §3, is marked ⚠ and gets no referral path: the Qualifier will
  knock it out (`jd-match.md` §1.5).
- For every other row scoring 7+, give the referral path (`networking.md`): two
  LinkedIn people-search links the user opens themselves —
  `https://www.linkedin.com/search/results/people/?keywords=<Company>%20recruiter`
  (talent acquisition — the referral ask) and the same URL with
  `<Company>%20<role keyword>` (likely teammates — the warm intro), keywords
  URL-encoded. These are searches, not found people: never claim a specific
  person was found and never fetch the result pages.
- Offer to save chosen rows (`tracker.py add --company X --role Y --source S
  --channel cold --stage saved --next "<action>" --due YYYY-MM-DD`) and to fetch the full posting for the
  Qualifier (`sh ${CLAUDE_SKILL_DIR}/scripts/jh fetch_posting.py <url>
  --save`).

## 7. Feed forward

- Saved rows go to `jd-match.md` for the knockout pre-check before anything
  is drafted.
- Every high-fit row gets a referral attempt logged in `contacts.md` before
  the application goes out (`networking.md`).
- A search that keeps returning the same knockouts or an empty main table is
  a targeting signal — hand it to `strategy.md`, not to more searching.
- Keep politeness: every host is rate-limited to about one request per
  second. LinkedIn additionally pauses 2.5 s between pages and stops at 3
  pages, so `--pages` above 3 has no effect there. Board APIs and a
  posting's first fetch attempt identify as `job-hunter-skill`; LinkedIn's
  guest pages and the generic-page retry send a browser User-Agent, because
  those pages return nothing to a non-browser client.
