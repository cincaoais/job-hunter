# Shared mode

Shared mode lets one clone hold separate workspaces under `people/<slug>/` for several job seekers, instead of a single `~/job-hunt` folder. Each session binds to one person before reading or writing data, refuses commands when no person is selected, and blocks file-tool edits into another person's folder.

## Sub-features

- `people-add` creates a person workspace under `people/<slug>/`.
- `people-list` reports `mode: shared` and the existing slugs.
- `people-use` binds a session ID to one person and refuses switching to a second person.
- `resolver-guard` refuses commands with no person selected (`exit 2`), isolates rows per `JH_PERSON` or session binding, and denies cross-person edits via `session_hook.py guard`.

## How to get to it (user POV)

- Start Claude Code from the clone (`claude --plugin-dir .`): `SessionStart` injects the shared-mode context and `PreToolUse` runs `session_hook.py guard` on `Bash|Read|Edit|Write`.
- At session start, Claude runs `people.py list`, asks who the session is for, and binds it with `people.py use <slug>`.
- Directly: `sh skills/job-hunting/scripts/jh people.py <list|add|use>` and `JH_PERSON=<slug> sh skills/job-hunting/scripts/jh <script>.py ...`.

## Driving it with verify.sh

Preconditions:

- Do not run inside the real checkout or with `verify.sh`'s `JOB_HUNT_DIR` (rule 1 overrides shared mode, and `people.py add` writes to the main checkout). Use a throwaway `git clone` under a temp folder with a fake `HOME`.

- **Create a throwaway clone and fake HOME.** Run:
  `S=$(mktemp -d); CLONE="$S/repo"; FAKE_HOME="$S/home"; mkdir -p "$FAKE_HOME"; git clone . "$CLONE"; JH="$CLONE/skills/job-hunting/scripts/jh"`
- **Add two people.** Run:
  `env -u JOB_HUNT_DIR -u JH_PERSON -u CLAUDE_CODE_SESSION_ID HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" sh "$JH" people.py add "Alice"`
  `env -u JOB_HUNT_DIR -u JH_PERSON -u CLAUDE_CODE_SESSION_ID HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" sh "$JH" people.py add "Bob"`
  `env -u JOB_HUNT_DIR -u JH_PERSON -u CLAUDE_CODE_SESSION_ID HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" sh "$JH" people.py list`
  Exit 0, stdout lists `mode: shared`, `alice`, `bob`.
- **Refuse `tracker.py today` with no person selected.** Run:
  `env -u JOB_HUNT_DIR -u JH_PERSON -u CLAUDE_CODE_SESSION_ID HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" sh "$JH" tracker.py today --today 2026-12-01`
  Exit 2, stderr prints `people: alice, bob` and `no person selected: ask who this session is for`, and `$FAKE_HOME/job-hunt` does not exist.
- **Keep rows apart with `JH_PERSON`.** Run:
  `env -u JOB_HUNT_DIR -u CLAUDE_CODE_SESSION_ID HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" JH_PERSON=alice sh "$JH" tracker.py add --company Acme --role "Data Analyst" --source JobStreet --channel cold --stage saved --next Apply --due 2026-12-05 --today 2026-12-01`
  `env -u JOB_HUNT_DIR -u CLAUDE_CODE_SESSION_ID HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" JH_PERSON=bob sh "$JH" tracker.py add --company Bolt --role "Backend Engineer" --source LinkedIn --channel cold --stage saved --next Apply --due 2026-12-06 --today 2026-12-01`
  Run `tracker.py today --today 2026-12-06` under `JH_PERSON=alice` and `JH_PERSON=bob`: Alice sees only `Acme` and Bob sees only `Bolt`.
- **Bind a session and refuse a second person.** Run:
  `env -u JOB_HUNT_DIR -u JH_PERSON HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" sh "$JH" people.py use alice --session verify-s1` (exit 0, `Working for: alice (...)`).
  `env -u JOB_HUNT_DIR -u JH_PERSON HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" sh "$JH" people.py use bob --session verify-s1` (exit 2, `this session works for alice: start a new session for bob`).
- **Deny an `Edit` on the other person's profile.** Run:
  `CLONE_CWD=$(cygpath -m "$CLONE" 2>/dev/null || printf '%s' "$CLONE"); printf '{"session_id":"verify-s1","cwd":"%s","tool_name":"Edit","tool_input":{"file_path":"people/bob/profile.md"}}\n' "$CLONE_CWD" | env -u JOB_HUNT_DIR -u JH_PERSON HOME="$FAKE_HOME" USERPROFILE="$FAKE_HOME" sh "$JH" session_hook.py guard`
  Exit 0, stdout JSON has `"permissionDecision": "deny"` and `"permissionDecisionReason": "this session works for alice, and the path belongs to bob"`.
- **Clean up.** Run `rm -rf "$S"`.

## Gotchas

- Running `people.py add` from a linked worktree creates `people/` in the main checkout. Always use a throwaway `git clone` for testing.
- `JOB_HUNT_DIR` wins over shared mode; unset it when testing `people.py` or `JH_PERSON`.
- On Windows, pass both `HOME` and `USERPROFILE` for the fake home, and use a forward-slash `CLONE` path (e.g. from `cygpath -m` in Git Bash) when interpolating `$CLONE` into JSON.
