# Resume build and ATS check

The user turns a resume markdown file into an ATS-safe `.docx` master (and optionally a designed PDF), then checks what a parser reads from that file and which posting keywords it covers.

## Sub-features

- `resume-docx` builds `<name>.docx` next to the markdown, standard library only.
- `resume-pdf` renders a presentation PDF from a template (`chicago`, `executive`, `corporate-sidebar`, `accent-band`, `creative-sidebar`). Needs playwright + Chromium, or an installed Chrome, Edge or Chromium.
- `ats-keywords` reports must-have and nice-to-have keyword coverage against a saved posting.
- `ats-lint` runs the 6-second lint and banned-phrase scan (`--lint`, `--slop`).

## How to get to it (user POV)

- `/job-hunter:resume tailor <posting>`, `/job-hunter:resume base`, `/job-hunter:resume revamp`: on approval Claude runs `build_resume.py` then `ats_check.py` on the file sent.
- `/job-hunter:resume score`: runs `ats_check.py` on an existing file.
- Directly: `sh skills/job-hunting/scripts/jh build_resume.py <md> --docx` and `jh ats_check.py <file> --posting <posting.md>`.

## Driving it with verify.sh

Preconditions:

- Baseline from [README.md](./README.md).
- Seed: `sh $V seed $R tests/fixtures/resume-sample.md resumes` and `sh $V seed $R tests/fixtures/sample-jd.md postings`. Use the printed paths below as `<resume.md>` and `<posting.md>`.

- **Build the master.** Run `sh $V jh $R build_resume.py <resume.md> --docx`. Exit 0, stdout is the path of `resumes/resume-sample.docx`.
- **Confirm the file.** Run `ls "$(sh $V ws $R)/resumes"`. It lists `resume-sample.docx`.
- **Keyword check.** Run `sh $V jh $R ats_check.py "$(sh $V ws $R)/resumes/resume-sample.docx" --posting <posting.md>`. Stdout has `**Method:** docx-xml` and `**Keywords (must-have):** 4/10 present`, missing `gRPC, Kubernetes, EKS, English, schema design, query tuning` (baseline at commit 1cc4650; a changed count is a behavior change to explain, not a failure by itself).
- **Lint.** Run `sh $V jh $R ats_check.py "$(sh $V ws $R)/resumes/resume-sample.docx" --lint --slop --target-title "Backend Engineer"`. Exit 0 and a lint section in stdout.
- **PDF (only when playwright or an installed Chrome/Edge is available).** Run `sh $V jh $R build_resume.py <resume.md> --pdf --template chicago`. Stdout has `PDF: N page(s)`. With no renderer it prints `PDF skipped`: report that as an unmet precondition.

## Gotchas

- `ats_check.py` reads `.docx` text from `word/document.xml`; checking the `.md` draft is a different method (`**Method:**` line changes). Check the file that would be sent.
- On this machine pypdf is not installed, so PDF ATS checks are unreachable until the owner installs it; PDF rendering itself falls back to the installed Chrome or Edge.
- `--posting` and `--keywords` are mutually exclusive.
