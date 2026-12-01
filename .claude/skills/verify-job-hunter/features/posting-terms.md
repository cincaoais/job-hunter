# Posting terms

Posting terms reads a saved job posting and labels each line as a must-have, nice-to-have, duty or skipped line, then extracts the terms. Fit scoring and resume tailoring use this to decide which requirements a profile covers.

## Sub-features

- `terms-blocks` labels each posting line (`must`, `nice`, `duty`, `skip`).
- `terms-json` prints the result as JSON for other scripts.

## How to get to it (user POV)

- `/job-hunter:match <posting>`: Claude saves the posting and runs `posting_terms.py` for the knockout pre-check and fit score.
- `/job-hunter:resume tailor <posting>` reads the same terms.
- Directly: `sh skills/job-hunting/scripts/jh posting_terms.py postings/<slug>.md [--json]`.

## Driving it with verify.sh

Preconditions:

- Baseline from [README.md](./README.md).
- Seed: `sh $V seed $R tests/fixtures/sample-jd.md postings`. Use the printed path as `<posting.md>`.

- **Classify lines.** Run `sh $V jh $R posting_terms.py <posting.md>`. Exit 0, stdout starts `terms version 1`, then a `Blocks` list where `- Strong Go in production` and `- Production Kubernetes experience (we run EKS)` are labelled `must`.
- **Terms line.** The same stdout ends with `Terms: Go, gRPC, Kubernetes, EKS, PostgreSQL, English, AWS` (baseline at commit 1cc4650).
- **JSON output.** Run `sh $V jh $R posting_terms.py <posting.md> --json 2>/dev/null | python -c "import json,sys; d=json.load(sys.stdin); print(sorted(d))"`. It prints `['blocks', 'phrases', 'terms', 'terms_version']`.
- **Other markets and roles.** Repeat with `tests/fixtures/posting-accountant.md` and `tests/fixtures/posting-marketing.md` when the change touches non-tech handling.

## Gotchas

- The script reads a saved file, not a URL. Fetching a URL is `fetch_posting.py`, which hits the network.
- A relative `postings/<slug>.md` resolves in the workspace only when the file is not found from the current directory. Pass the absolute path that `seed` printed.
