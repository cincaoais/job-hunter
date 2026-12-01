#!/bin/sh
# Verification harness for job-hunter. Run from the repo root:
#   sh .claude/skills/verify-job-hunter/verify.sh launch            -> prints RUN_ID
#   sh .claude/skills/verify-job-hunter/verify.sh doctor  <RUN_ID>
#   sh .claude/skills/verify-job-hunter/verify.sh ws      <RUN_ID>  -> prints the scratch workspace path
#   sh .claude/skills/verify-job-hunter/verify.sh jh      <RUN_ID> <script>.py [args]
#   sh .claude/skills/verify-job-hunter/verify.sh seed    <RUN_ID> <fixture-path> <workspace-subdir>
#   sh .claude/skills/verify-job-hunter/verify.sh snap    <RUN_ID> <workspace-relative-file>
#   sh .claude/skills/verify-job-hunter/verify.sh cleanup <RUN_ID>
# Evidence lives in .verify-evidence/<RUN_ID>/ and survives cleanup.
set -u
ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "verify: run inside the job-hunter checkout" >&2; exit 2; }
JH="$ROOT/skills/job-hunting/scripts/jh"
EVROOT="$ROOT/.verify-evidence"
SCRATCH_ROOT="${TMPDIR:-/tmp}"

die() { echo "verify: $*" >&2; exit 2; }
need_run() {
  [ -n "${1:-}" ] || die "missing RUN_ID"
  EV="$EVROOT/$1"
  [ -f "$EV/run.env" ] || die "unknown RUN_ID $1 (no $EV/run.env)"
  . "$EV/run.env"
}
next_n() { printf '%02d' "$(ls "$EV" 2>/dev/null | grep -c '^[0-9][0-9]-')"; }

cmd=${1:-}
[ $# -gt 0 ] && shift
case "$cmd" in
  launch)
    RUN_ID="$(date +%Y%m%d-%H%M%S)-$$"
    WS="$SCRATCH_ROOT/jh-verify-$RUN_ID/job-hunt"
    EV="$EVROOT/$RUN_ID"
    mkdir -p "$EV" || die "cannot create $EV"
    printf 'JOB_HUNT_DIR=%s\nSCRATCH=%s\n' "'$WS'" "'$SCRATCH_ROOT/jh-verify-$RUN_ID'" > "$EV/run.env"
    printf 'run %s\nrev %s\nstarted %s\n' "$RUN_ID" "$(git -C "$ROOT" rev-parse --short HEAD)$(git -C "$ROOT" diff --quiet || echo '+dirty')" "$(date)" > "$EV/meta.txt"
    out=$(JOB_HUNT_DIR="$WS" sh "$JH" workspace.py init 2>&1) || { echo "$out" >&2; die "workspace init failed"; }
    echo "$out" > "$EV/00-launch.txt"
    case "$out" in *"Created: profile.md"*) ;; *) echo "$out" >&2; die "init did not create a fresh workspace";; esac
    echo "$RUN_ID"
    ;;
  doctor)
    need_run "${1:-}"
    ok=0
    v=$(sh "$JH" workspace.py where 2>/dev/null </dev/null) || { echo "FAIL python: jh found no working Python 3.10+"; ok=1; }
    where=$(JOB_HUNT_DIR="$JOB_HUNT_DIR" sh "$JH" workspace.py where 2>/dev/null)
    case "$where" in
      *jh-verify-*) echo "ok   workspace resolves to scratch: $where" ;;
      *) echo "FAIL workspace resolves to $where, not the scratch dir"; ok=1 ;;
    esac
    for f in profile.md pipeline.md contacts.md seen-jobs.json; do
      [ -f "$JOB_HUNT_DIR/$f" ] && echo "ok   $f present" || { echo "FAIL $f missing"; ok=1; }
    done
    echo "info rev $(sed -n 2p "$EV/meta.txt" | cut -d' ' -f2)  evidence $EV"
    [ "$ok" = 0 ] && echo "DOCTOR OK" || echo "DOCTOR FAILED"
    exit "$ok"
    ;;
  ws)
    need_run "${1:-}"; echo "$JOB_HUNT_DIR" ;;
  jh)
    need_run "${1:-}"; shift
    [ $# -gt 0 ] || die "usage: jh <RUN_ID> <script>.py [args]"
    f="$EV/$(next_n)-$(basename "$1" .py).txt"
    JOB_HUNT_DIR="$JOB_HUNT_DIR" sh "$JH" "$@" > "$EV/.out" 2> "$EV/.err"
    code=$?
    { echo "\$ JOB_HUNT_DIR=<scratch> sh jh $*"; echo "--- stdout"; cat "$EV/.out"; echo "--- stderr"; cat "$EV/.err"; echo "--- exit $code"; } > "$f"
    cat "$EV/.out"; cat "$EV/.err" >&2; rm -f "$EV/.out" "$EV/.err"
    echo "[evidence: $f, exit $code]" >&2
    exit "$code"
    ;;
  seed)
    need_run "${1:-}"
    [ $# -eq 3 ] || die "usage: seed <RUN_ID> <fixture-path> <workspace-subdir>"
    src="$2"; case "$src" in /*) ;; *) src="$ROOT/$src";; esac
    mkdir -p "$JOB_HUNT_DIR/$3" && cp "$src" "$JOB_HUNT_DIR/$3/" || die "seed failed"
    echo "$JOB_HUNT_DIR/$3/$(basename "$src")"
    ;;
  snap)
    need_run "${1:-}"
    [ $# -eq 2 ] || die "usage: snap <RUN_ID> <workspace-relative-file>"
    [ -f "$JOB_HUNT_DIR/$2" ] || die "no such file in workspace: $2"
    f="$EV/$(next_n)-snap-$(echo "$2" | tr '/' '_')"
    cp "$JOB_HUNT_DIR/$2" "$f" && echo "[evidence: $f]"
    ;;
  cleanup)
    need_run "${1:-}"
    case "$SCRATCH" in *jh-verify-*) rm -rf "$SCRATCH" ;; *) die "refusing to remove $SCRATCH";; esac
    echo "finished $(date)" >> "$EV/meta.txt"
    echo "removed $SCRATCH; evidence kept in $EV"
    ;;
  *)
    sed -n '2,10p' "$0"; exit 2 ;;
esac
