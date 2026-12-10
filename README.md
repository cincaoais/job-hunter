# job-hunter

<p align="center">
  <img src="docs/workflow.svg" width="100%"
       alt="How job-hunter works: a weekly loop of roles (Scout, Qualifier, Networker, Writer, you submit with /job-hunter:apply, Coach, Operations) around the ~/job-hunt workspace, with Strategist (market refresh, review, growth plan) feeding the loop, growth items due returning from Operations, and an offer branching to Negotiator and Onboarder">
</p>

A Claude Code plugin that works as a job-search agent and career coach for tech and other white-collar roles,
starting with Malaysia and Singapore (JobStreet, MyCareersFuture, LinkedIn). Your profile, pipeline and contacts
are Markdown files in `~/job-hunt`. Bundled Python scripts search the boards, fetch postings, track applications
and build resumes. For an interactive walkthrough, open [`docs/workflow.html`](docs/workflow.html) in a browser.

## Install

Needs Claude Code, `git`, and Python 3.10+ (or `uv`).

```sh
claude plugin marketplace add cincaoais/job-hunter
claude plugin install job-hunter@job-hunter
```

The repository is private, so `git` needs read access with your stored GitHub credentials.

## Use

| Command | What it does |
|---|---|
| `/job-hunter:today [week]` | Today's follow-ups, or the weekly review |
| `/job-hunter:search [rank] [--days N]` | New postings that match your profile |
| `/job-hunter:match <posting>` | Fit check: apply, stretch or skip |
| `/job-hunter:resume [tailor\|base\|revamp\|score\|cover]` | Resume and cover letter |
| `/job-hunter:apply <company> [--role R]` | Paste-ready application packet and submit log |
| `/job-hunter:interview [mock\|debrief\|company <name>]` | Interview prep |
| `/job-hunter:offer` | Offer review and negotiation |

Anything else, ask in plain English. The first `/job-hunter:today` offers to create the workspace.

## Shared clone

Run job-hunter for yourself and friends from one clone:

```sh
sh skills/job-hunting/scripts/jh people.py add "Alice"
sh skills/job-hunting/scripts/jh people.py add "Your Name" --from ~/job-hunt
claude --plugin-dir .
```

Each person's data lives in gitignored `people/<slug>/`.

## Develop

```sh
python -m pip install pytest hypothesis
python -m pytest -q        # offline tests
python build.py            # validates the skill files
```

Scripts run through `sh skills/job-hunting/scripts/jh <script>.py --help`.
