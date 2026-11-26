# Backlog

Known open issues in the plugin as of the 7.1.0 working tree. Some carry over from the v6.0.1 follow-ups list; most were found
by the acceptance runs and audits since. Each is small and none blocks use. Each line names the file to change; line numbers are approximate.

## Scripts

- [ ] `_common.read_table` / `_section_bounds` docstrings: say that `heading` includes its `#` prefix (`## Offers`, not `Offers`) — `_common.py`.
- [ ] LinkedIn guest-search regexes depend on attribute order and a bare `<li>`; a drift now prints a "cards found but none parsed" warning, but the parser itself is still brittle — `sources/linkedin.py`.
- [ ] LinkedIn `_DETAIL_URL_RE` takes the first `/jobs/view/` link, which may belong to a "similar jobs" card; its `detail()` `posted` / `salary_label` are unverified against a live page — `sources/linkedin.py`.
- [ ] `_TAG_RE` does not handle HTML comments (a `>` inside `<!-- -->` leaks text) — `_common.py`.
- [ ] `cloakbrowser.launch()` has no timeout of its own; only `goto` is bounded — `fetch_posting.py`.
- [ ] Generic extraction's last-resort fallback can leak `<title>` text into the description when a page has no `<head>` — `fetch_posting.py`.
- [ ] When plain HTTP already returned an unblocked short posting, keep it even if the browser render is also thin — `fetch_posting.py` `fetch`.
- [ ] Browser-path challenge markers checked in the first 2,000 characters can reject a real JD that mentions "access denied" early; consider title-only markers for generic phrases — `fetch_posting.py`.
- [ ] `search_jobs.py` maps a country it does not know to the first two letters of its name, so "Indonesia" becomes `IN`, which is India's code (Indonesia is `ID`); no board serves either, so the run only warns — `search_jobs.py` `_country_of`. `tests/test_search_jobs.py` pins today's behaviour (`COUNTRY_CASES`).
- [ ] Everyday-word tools (Spring, Swift, Rust, Express, Rails …) still count as keywords when capitalised mid-sentence ("our Spring bonus"), and after `;` (a list separator, not a sentence start). Only sentence-initial use is filtered — `posting_terms.py`, hint list `assets/term-hints.txt` (`*` marks an everyday word).
- [ ] Keywords: a person's name in a recruiter footer, an unrecognised benefits heading and single capitalised nouns in role summaries can still come out as technical terms; `opencode` (lowercase, no signal) and company-boilerplate terms are missed — `posting_terms.py` `candidate_terms`.
- [ ] A short bare number after a capitalised word reads as a version, so "Built Python 3 scripts" counts as a count, not a measure of the work — `posting_terms.py` / `ats_check.py`.
- [ ] Prose keywords are cut to fit `MAX_KEYWORDS` (25) after every technical term is kept, so a posting with 25 or more technical terms shows no prose phrase ("distributed systems", "fraud detection") — `posting_terms.py`.
- [ ] `ats_check.py` lint messages: `FAIL date` names no remedy and passes on a year in a Summary; `FAIL title: "Junior"` conflicts with the facts policy when the user has not held the title; the empty-text-layer line names no remedy.
- [ ] `ats_check.py --help` says the first-bullet check "never FAILs", but it prints `FAIL first-bullet` when the lead Experience or Projects section has no bullet — `ats_check.py`.
- [ ] `ats_check.py` `ok length: 300 words (limit 900, about 2 pages)` goes to an early-career user whose rule is one page (`resume-builder.md`); print the limit for the user's level.
- [ ] `ats_check.py` does not check that a resume's links resolve or scan for hidden text; the policy rests on the user's confirmation and the claims audit.
- [ ] Two pipeline rows that both slug to an empty name share `interviews/interview/`; `postings/` and `interviews/` entries saved under an older ASCII-only slug keep it until re-saved — `_common.interview_slug`.
- [ ] A Growth plan row with a blank or unrecognised Status is neither listed nor reported by `tracker.py today`; a 7.0.0 profile's `Soft skills development` rows stay invisible to `Growth due` until migrated (the one-line "Profile upgrade" signal is the only prompt) — `tracker.py`.
- [ ] The Growth plan has no hours or progress column; progress lives as free text in profile §10, which the re-date rule reads back — `assets/profile-template.md`, `tracker.py`, `market-position.md` §8.
- [ ] `fetch_posting.py`, `search_jobs.py` and `market_demand.py` share no back-off: a LinkedIn 429 from one script is not read by the others, which keep calling and lose a board mid-run (the demand sample came back JobStreet only). `market_demand.py` already writes `market/cache/blocked-<date>-<board>.json`; all three should read and write that one marker — `fetch_posting.py`, `search_jobs.py`. `fetch_posting.py` answered LinkedIn 429 on the first detail fetch after one search and wrote no marker, so no later script could know.
- [ ] `--today` is honoured only by `tracker.py` and `interview.py`; `market_demand.py` and `search_jobs.py` use the real date, so the 30-day nudge and freshness cannot be replayed (`skills/today/SKILL.md` documents `--today`).
- [ ] `search_jobs.py --limit` caps the table, not the JSON output — `search_jobs.py`.
- [ ] The PDF build has no fallback to a system Chrome `--print-to-pdf` when Playwright's browser is missing — `build_resume.py`.
- [ ] `tracker.py today`: two fallbacks of the `Applications` line (the market position date and the profile's Last updated date) have no test — `tracker.py`, `tests/test_tracker.py`.
- [ ] `fetch_posting.py` writes `posted:` and `salary:` empty for LinkedIn pages although the search row carried the date; JobStreet pages carry both.

## Resume builder

- [ ] The `TypeError` retry around `cloak.launch(stealth_args=False)` can mask an unrelated `TypeError` — `build_resume.py`.
- [ ] `_skill_groups` is all-or-nothing: one unlabeled item drops the whole line's skills from the JSON Resume export — `build_resume.py`.
- [ ] `--json` has no field for `publications`, `interests` or `references` (it names them on stderr), and Template B proof lines land in `skills[].keywords` as a sentence — `build_resume.py`.
- [ ] `**Label:**` lines under a bullet merge into the bullet (lazy continuation) — exempt them — `build_resume.py`.
- [ ] Temp-HTML cleanup after PDF rendering uses `unlink(missing_ok=True)`, which covers a missing file but not an `OSError` such as a locked file on Windows — `build_resume.py`.
- [ ] The colon in the skills line of two templates is a transparent `.skill-colon` span: text extraction from the PDF shows a stray space after the label or the colon on its own line — `assets/templates/accent-band.html`, `assets/templates/creative-sidebar.html`.
- [ ] The five templates each carry their own copy of the shared rules (for example `.skill-group`, `.skill-colon`, `.sep`); move them into one base stylesheet — `assets/templates/`.
- [ ] Template cosmetics: creative-sidebar weight 700, executive date alignment, empty Contact heading; these two templates were not re-rendered after the last template edits — `assets/templates/`.
- [ ] `docx_text` reads a nested paragraph (e.g. in a text box) twice — `_common.py`.
- [ ] No direct test for `_safe_href`; the link tests cover it only indirectly — `build_resume.py`, `tests/test_build_resume.py`.
- [ ] Template B has no Projects section — `references/resume-builder.md`.

## References

- [ ] `markets/my.md` legal accuracy: the "not to complain" wording vs EA s.69F; the §8 bonus-contribution item; the contributions table header vs the EPF Act; "EPF Act 1991" attribution unhedged.
- [ ] `markets/my.md` Benchmarks line still gives the fresh-graduate median RM 3,085 and Kuala Lumpur RM 3,435, which are not on the page it names; the "unverified" tag sits after the next figure, so these two read as sourced.
- [ ] `networking.md`: give the dated new-contact sequence directly under the two search links, and list the alumni search link first.
- [ ] Dated percentages sit in standing files and not in `market.md`: cold ~3% / referral ~40% / Ashby, the 82–108-day fallback, Huntr, Pin and Easy Apply figures — `pipeline.md`, `strategy.md`, `networking.md`, `sourcing.md`, `post-offer.md`, `README.md`. `tracker.py` `BENCHMARKS` is now dated and defers to a newer `market.md` §3 figure; the files above do not.
- [ ] Sources without a date or an expansion: the Pin figures in `networking.md`, the Easy Apply figure in `sourcing.md`, "HRO" in `markets/sg.md`, the closed-board history in `markets/_template.md`; the Workday row in `answer-bank.md` §5 and the photo matrix in `resume-revamp.md` carry none and are labelled as habits to confirm.
- [ ] No prep for AI-assisted or live-pairing interview rounds — `interview-prep.md`, `interview-coach.md`.
- [ ] Hours a week live in profile §1 Urgency; a field of its own would be cleaner (`assets/profile-template.md`, `strategy.md` §1, `tracker.py` would change together). `tests/fixtures/` profiles are on the old template on purpose, so scenarios R and T still say "soft-skills table"; say so in `tests/behavioral-scenarios.md`.
- [ ] `docs/workflow.html`: on the Operations step the hot tile labels `contacts.md` and `pipeline.md` overlap (present before the diagram update too).

## Market scan

- [ ] Terms come from shape and capitalisation, so lowercase names appear only as phrases from requirement lines (`requirement_phrases`) and are missed elsewhere ("continuous integration" in prose), a name in a longer capitalised run is joined ("Microsoft Visual C++"), and fragments (`MS` from "MS SQL", `CI`) and spoken languages appear as rows; the join rule is in `posting_terms.candidate_terms` — `market_demand.py`.
- [ ] Some phrase rows are generic ("time management", "full set") — `posting_terms.requirement_phrases`, shown by `market_demand.py`.
- [ ] Variants fold only by case, spacing, hyphens, dots, `.js` and acronym plurals; `APIs` / `REST APIs`, `Spring` / `Spring Boot`, `AI` / `AI-assisted` and `Frontend` / `Front End` stay separate rows — `market_demand.py`.
- [ ] The demand table has no Category column: the agent labels each row from its own knowledge, and one concept can sit in several rows — `market_demand.py`, `assets/market-template.md`.
- [ ] Role match reads titles only: a real role whose title shares no word with the keywords is never read when the profile lists one phrase. The `Titles left out:` line shows what was skipped; the agent must add variants — `market_demand.py` `RoleMatcher`.
- [ ] Rows come from at most 3 pages a board (`MAX_PAGES`; the sources restart at page 1), so on-role rows can run out below `--sample`; the sample spans about five days of a large board, not the whole window — `market_demand.py` `collect_rows`.
- [ ] Left-out titles merge by text only: "Frontend Developer" and "Front End Developer" are two entries, and titles that differ beyond level words or a tail stay separate — `market_demand.py` `left_out_titles`.
- [ ] `market_demand.py` `_title_head` and the `search_jobs.py` seniority filter keep separate level-word tables.
- [ ] A mention counts the same whether required or nice-to-have; there is no required/nice split — `market_demand.py`.
- [ ] Duplicates are text copies only (3-word shingles, 0.8 overlap); one employer posting several different roles counts as several postings in the denominator — `market_demand.py`.
- [ ] Entry-level is read from title and text; "Software Engineer I", "Associate …" and years written in other words are misjudged — `market_demand.py`.
- [ ] "New" in the trend means the earlier run lacks the term (0 or 1 posting), so a term at one posting last time shows as new when it reaches the floor; history is keyed by role slug and country, so changed keywords start a new history, and a changed `TERMS_VERSION` shows no trend. Trend is proven by a unit test with injected dates, not by a live two-day run — `market_demand.py`.
- [ ] `market/cache/post-*.json` is never pruned; one LinkedIn refusal blocks LinkedIn for every role and country that day. LinkedIn returned no posting in the recorded live runs; its success path is covered only by stubs — `market_demand.py`.
- [ ] The skills block does not fold a bare product word into the product's full name when the table has no rule for it ("SQL" and "SQL Accounting" stay two lines) — `market_demand.py`.
- [ ] Profile skills match as whole phrases ("x86 Assembly" does not match a posting that says "Assembly") — `market_demand.py`.

## Tests and CI

- [ ] Re-run behaviour scenarios O and Q against the v7 commands, and run V, W, X and Y; walk the base-resume flow again with `market_demand.py` output — `tests/behavioral-scenarios.md`. V–Y have no persona files, scenario X names a `market.md` fixture that is not in the repo, and no pass rule or Results round in the repo; `/job-hunter:search rank`, the offer flow and `today week` have no scenario.
- [ ] The certifi branch of `_ssl_context` is covered by no test (certifi is not installed in the test venv) — `_common.py`, `tests/test_common.py`.
- [ ] CI runs Python 3.12 only, so the stated 3.10 floor (`README.md`) is never run; `build.py` does not check that `§N` cross-references or files named in prose exist, or that the plugin JSON parses — `.github/workflows/ci.yml`, `build.py`.

## Not verified

- [ ] The fixes made after the third acceptance run (accounts executive, Malaysia) have not been replayed by a full run.
- [ ] The plugin has had no full acceptance run for a Singapore user: MyCareersFuture, `--country SG` and `markets/sg.md` were not exercised by either acceptance run (every persona was Malaysian) — `sources/mcf.py`, `markets/sg.md`.
- [ ] Not reached by any acceptance run: a tailored resume from a posting, cover letter, `/job-hunter:match` end to end, interview prep and debrief, offer, networking, a user with three or more pipeline rows, a senior user, a non-tech user, a country other than MY or SG, Templates A and B.
- [ ] The `.docx` hyperlinks are unchecked in Word; page counts are measured with macOS fonts only (Charter, Helvetica Neue and Avenir Next fall back elsewhere); the `jh` launcher's `py -3` and `uv run` branches are untested on Windows — `build_resume.py`, `scripts/jh`.
