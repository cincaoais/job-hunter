# Strategy — the Strategist role

Decide what to aim for before anything is searched or written: an honest level, one positioning
line, a direction, a cadence from the user's hours and 15–25 target companies with a referral path
each. §1 is the first session, start to finish; §2–§6 are the rules its steps use; §7 says when to
revisit. Record it all in profile §1, §2 and §8. Every claim follows `facts-policy.md`.

## 1. The first session — one procedure

Entered from SKILL.md's first-run check. Say once, first: about 15 to 20 minutes, three rounds of
questions, some waiting on searches. The user answers at most three rounds: step 2, then the two
inside step 5 (the folder offer in SKILL.md is a yes or no, not a round). Write each answer to the
profile as it arrives, with `_Last updated:` set to today; ask nothing it already holds. Steps run
in order and read only what an earlier step wrote.

1. **Ingest.** Reads: the resume, LinkedIn export or posting in reach (`sh
   ${CLAUDE_SKILL_DIR}/scripts/jh ats_check.py <file> --text` reads .docx and .pdf). Writes: pasted
   resume text to `resumes/original-<date>.md`, named in profile §7 `Resume file / version`; name,
   title, employers and dates, degree, contact and links to §1, §5, §6. A tool, version, number,
   course or claim only the resume carries is held back for step 2; only confirmed ones reach the
   profile. Done when the held-back list exists.
2. **Intake — one batch** (round 1). Reads: profile, held-back list. One message, options for
   choices, free text last:
   - the held-back details, as confirm or drop;
   - place and market, work authorization, availability, phone and email, salary expectation,
     dealbreakers;
   - area(s) (offer the two or three §4 rows that fit their work, with their Gap; a person can span
     two), a lean toward or away from a specialization, main tools and systems, the seniority they want
     (their choice, not a verdict), dream companies or industries and anyone they know there;
   - hours a week for search and learning; runway (months of pay without a job: under 3 / 3–6 / over
     6; an employed user gives the date they want a role by);
   - how they work (tools, workflows, what they check by hand); each project, if any (who uses it,
     their part, a count or scope); each employer's city and what it does; what is unusual;
   - three to five title variants in the boards' wording, proposed from the resume and §4, for a
     yes; none names a tool or a seniority word (`market-pulse.md` §2).
   Writes each answer under its template label in §1–§5 and §8: §1 Location is one place (a note
   goes to §3); §1 Urgency takes runway or date and hours ("role by 2027-02 — 8 h/week"); §2 `Search
   keywords / title variants` takes variants only, as the scan searches the whole line (a note goes
   to §10; `search_jobs.py` exits 2 without it); a `Project —` block per project; confirmed details to §4–§6. A skipped field stays `TBD`, asked when a task
   needs it. Done when the variants line is written.
3. **Market refresh.** Reads: `market-pulse.md`, profile §1–§2. Say first that it takes a few
   minutes (a posting sample, then published reports). Follow `market-pulse.md` end to end, by hand
   when the scan cannot run. Writes: `market.md`, `market/`. Done when `_Last refreshed:` is today;
   nothing later in the session refreshes it. A title the scan left out that is the user's role goes
   in step 5's gather batch, not a round of its own; an answer that adds one means one more scan
   before the read.
4. **Level check and positioning line.** Reads: profile §5, §1 Years of experience, §2 Target
   seniority, 5–10 postings (§3). Writes: §8 One-line identity (§2). Done when the verdict and its
   evidence line are stated and the line is written; step 5 records the verdict.
5. **Market position review** (rounds 2 and 3): follow `market-position.md` — gather (§3), read and
   recommend (§4–§5, ending on the direction question), then, once the user picks, plan and save
   (§6–§7). Reads: profile, `market.md` as step 3 left it, the step 4 verdict. Writes:
   `reviews/position-<date>.md`, §8 Market position, §9 Growth plan. A direction that changes the
   target role updates §2 Desired role(s), `Search keywords / title variants` (state the new ones in
   the reply) and the positioning line's [X] before the plan rows are written, and step 6 builds the
   target list from it (a list already on file is rebuilt, §6); `market.md` measures the old role
   until its next refresh. Done when those are saved and the role, variants and line agree with the
   direction.
6. **Cadence and target list.** Reads: profile §1 Urgency, §2 role, Dream companies and Target
   industries, §3, `market.md` §3, the people named in step 2. Show the result; the user changes a
   number by saying so. Writes: §8 Weekly application cap and Weekly outreach target, the pacing
   note in §1 Urgency (§5); §2 Target list (§6). Done when both lines and the list are written.
7. **Hand-off.** Reply with the cap, touches and list in a few lines, offer the base resume next
   (`/job-hunter:resume base`; not a round), and end with the `saved:` line.

## 2. Positioning through-line

One line: **"a [X] who does [Y] and delivers [Z]"** — X is the target title at the level §3
supports; Y the domain or problem type the target postings share; Z an outcome proven in profile §5.
Example: "a logistics coordinator who plans multi-stop routes and cuts late deliveries". Record it
in §8 One-line identity; it opens the resume summary, the LinkedIn headline and About
(`profile-optimizer.md`), "tell me about yourself" and every outreach message. A claims audit that
softens it (`facts-policy.md` §4) rewrites §8. No sourced Z → use a scope or a project from §5, mark
Z `TBD` and ask for a result before the next resume; never invent one.

## 3. Level check

1. Sum dated experience from profile §5 conservatively: overlapping roles count once; internships
   and part-time work are listed apart. A disagreeing §1 "Years of experience": flag it, use the lower.
2. Read the years asked and the responsibilities in 5–10 postings for the target role at the target
   level or one above, from three employers or more: saved `postings/` or pasted text; else the
   descriptions the scan cached (`market/cache/post-*.json`, field `text`, no title); else
   `search_jobs.py --keywords "<variants>" --days 30 --all --no-seen`, rows saved with
   `fetch_posting.py --save`. Under five → ask for five pasted postings once; none → the verdict is
   `unchecked` and says so. Never run the check on titles alone.
3. Verdict, comparing scope (team size, ownership, design decisions, on-call, stakeholders), not
   titles: **on-level** (years and scope met) · **stretch** (the postings ask 1–2 years more than §5
   shows, or one or two scope gaps) · **reach** (3 or more years more, or scope clearly short) → aim
   one level down (for a junior, an associate, trainee or graduate track) or go through a bridge
   role from §4.

State the verdict with its evidence line (`asks <x> years, §5 shows <y>`); `market-position.md`
records it in §8 `Market position`. §2 Target seniority stays the user's choice.

## 4. Career map — adjacent roles and the bridge

Use it for step 2's area question and to find the next role in a pivot. **Gap**: **S** = reposition
only (reframe resume and LinkedIn) · **M** = one proof needed (a piece of work, an internal move
or a certification) · **L** = new fundamentals (plan a bridge role first). The column is the usual
case; recompute it from profile §4 and §5: every capability shown → S, some → M, none → L (a profile
skill counts when it instances the capability). The Bridge column names capabilities, never
products: the tools carrying each one this year are in the user's `market.md` §1 and §2, and a row
with few entry-level postings there is a long bridge whatever its Gap.

| Role | Adjacent roles | Bridge capabilities | Gap |
|---|---|---|---|
| Frontend / mobile | Full-stack, design engineer, backend | API design, one backend service, shared component libraries | M |
| Backend | Full-stack, data engineer, platform / DevOps, SRE | data pipelines, infrastructure as code with CI/CD, observability | M |
| Full-stack | Frontend, backend, solutions / forward-deployed engineer | depth in one layer, system design, customer demos | S |
| Systems / embedded / game | Backend (performance-critical), security engineer, graphics | a memory-safe systems language, threat modelling, web graphics | M |
| Data analyst | Analytics engineer, data scientist, product manager | data modelling, statistics in a scripting language, experiment design | M |
| Analytics / data engineer | Data analyst, ML engineer, backend, platform | workflow orchestration, distributed processing, model serving, CI/CD | S |
| Data / research scientist | ML engineer, data analyst, AI / LLM engineer | production code and tests, model deployment | M |
| ML / MLOps / AI-LLM engineer | Data scientist, platform / DevOps, backend, forward-deployed engineer | serving and monitoring, model evaluation, retrieval over documents, infrastructure as code | S |
| DevOps / platform / SRE / cloud | MLOps, solutions architect, cloud security | on-call and observability, infrastructure as code, service ownership, a cloud certification | S |
| Security engineer | Cloud security, SRE, backend (appsec) | cloud access management, secure code review, incident response | M |
| Product manager | TPM, solutions engineer | delivery planning, querying data, technical demos | S |
| Product / UX designer or researcher | Product manager, design engineer, data analyst | research methods, prioritisation, front-end prototyping, querying data | M |
| QA / test / SDET | Backend, DevOps (CI), SRE | production code in the product's language, CI/CD | M |
| Engineering manager / tech lead / TPM | Staff engineer (back to IC), product manager | people management, stakeholder management, portfolio planning | M |
| Solutions / implementation / support engineer | Product manager, QA, SRE, backend, AI / LLM engineer | product discovery, scripting and automation, production code | M |
| DevRel / technical writer | Product manager, solutions engineer, UX writer | code samples, roadmap input, customer discovery | S |
| IT / systems administrator | Cloud engineer, DevOps, security (SOC) | scripting and infrastructure as code, a cloud certification, security fundamentals | M |
| Accounts payable / receivable, general accounting | Accounting executive, credit control, payroll, audit associate, FP&A analyst | month-end close and reconciliations, one ledger or ERP end to end, a professional qualification | M |
| Tax / audit / compliance | Accounts, internal audit, risk, advisory | statutory filing, audit sampling and working papers, a professional qualification | M |
| FP&A / financial analyst | Accountant, business analyst, treasury, data analyst | budgeting and forecasting, variance analysis, a model in a spreadsheet or BI tool | M |
| Digital / performance marketing | CRM and email, content, marketing analyst, product marketing | campaign reporting, audience segmentation, experiment design | S |
| Content / brand / communications | Social media, PR, copywriter, product marketing | an editorial calendar, audience analytics, campaign briefs | S |
| Sales / business development | Account manager, customer success, sales operations, partnerships | pipeline management, discovery calls, account planning | S |
| Account / customer success manager | Sales, support lead, operations, implementation | renewal and expansion tracking, onboarding delivery, usage data | S |
| HR generalist / recruiter | HR business partner, talent acquisition, learning and development, payroll, HR operations | employment-law basics, structured interviewing, reporting from an HR system | M |
| Operations / admin / executive assistant | Office manager, project coordinator, procurement, customer service, HR operations | process documentation, vendor and budget handling, project tracking | S |
| Supply chain / logistics / procurement | Operations analyst, planner, buyer, warehouse manager | demand planning, supplier negotiation, inventory data analysis | M |
| Project / operations manager | Programme manager, product manager, business analyst | budget ownership, stakeholder reporting, a project-management qualification | M |

The adjacent roles are a seed. For a measured bridge, and for a profile in a field the map does not
cover (current function → two to four adjacent functions, never another field's rows), run
`market_demand.py --role "<adjacent role>"` and take the terms and phrases in at least five of its
postings that the profile lacks; gap by the same rule.

## 5. Cadence contract — record it in profile §8

Show each with its arithmetic, then write it on the profile §8 lines "Weekly application cap:" and
"Weekly outreach target:". The 60/40 split and the per-item times are planning defaults; the user's
own figures replace them.

- **Cap** = search hours a week × 0.4 (the applications share of the 60/40 split) ÷ 0.75 h per
  targeted application, rounded, at least 1. Evidence: 11–20 applications → ~9% interview rate, 100+
  → ~2.6% (Huntr, 140k applications, as of 2026-Q1); a guide, not a law, and `market.md` §3 wins
  when it has a newer figure.
- **Outreach target**: touches = outreach hours (search hours × 0.6) ÷ 0.5 h per touch, rounded, as
  `networking.md` says.
- **Pacing**: the median-search expectation (`market.md` §3, else `pipeline.md` §6), batch-and-rest,
  rest weeks, runway-aware urgency.
- **One shot per company** per 90 days (`sourcing.md` §3).

## 6. Target list — 15–25 companies

1. Gather candidates: profile §2 Dream companies and Target industries, §3 company size, employers
   that recur in the postings read in step 4 and in the Scout's shortlists once it has run. On a
   first run, the employers in the scan's rows.
2. Drop any that fail §3 dealbreakers. The legitimacy checks (`sourcing.md` §5) run on a posting when
   it is saved, not on the list. Under 15 left is fine; never pad.
3. Tier them: **dream** (a reach on level or brand) · **realistic** (on-level, most of the list) ·
   **fallback** (on-level, lower bar, still passes §3). Attach a referral-path note from the referral
   map (`networking.md` §2): "alumni ×2", "ex-colleague [name]", "TA search only"; people found go to
   contacts (`networking.md` §4).
4. Record on the profile §2 "Target list:" line in three tiers — `Dream: …`, `Realistic: …`,
   `Fallback: …` — each company with its note in parentheses. The weekly outreach target goes to
   listed companies before they post.

## 7. When to revisit

- The funnel shows the **targeting** leak (`tracker.py funnel`).
- The Scout keeps returning the same knockouts or an empty main table (`sourcing.md` §7), or the
  user rejects most shortlisted rows.
- Runway drops under 3 months, new evidence changes the level check, or three `Missing:` notes
  in profile §10 name one requirement.

Re-run §3 and §4, then the target list; a changed role updates the role, the title variants and the
list together. Change one thing and let a week of numbers test it. Edit `profile.md` in place.
