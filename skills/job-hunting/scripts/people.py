#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    list_people,
    main_checkout_root,
    people_root,
    person_dir,
    session_binding_path,
    slugify,
    use_utf8_output,
    write_text_atomic,
)
import workspace


def _has_filled_profile(target: Path) -> bool:
    profile = target / "profile.md"
    if not profile.is_file():
        return False
    tpl = (workspace.ASSETS / workspace.FILES["profile.md"]).read_text(encoding="utf-8").strip()
    current = profile.read_text(encoding="utf-8").strip()
    return bool(current) and current != tpl


def cmd_list() -> int:
    root = people_root()
    if root is None:
        print("mode: single")
        return 0
    print("mode: shared")
    for slug in list_people(root):
        print(slug)
    return 0


def cmd_add(name: str, from_dir: str | None) -> int:
    checkout = main_checkout_root()
    if checkout is None:
        print("people.py: script root is not a git checkout", file=sys.stderr)
        return 2
    if "/" in name or "\\" in name or ".." in name:
        print(f"people.py: invalid person name: {name}", file=sys.stderr)
        return 2
    slug = slugify(name)
    if not slug:
        print("people.py: person name produces an empty slug", file=sys.stderr)
        return 2
    root = checkout / "people"
    target = root / slug
    if target.exists() and not target.is_dir():
        print(f"people.py: {target} exists and is not a directory", file=sys.stderr)
        return 2
    if from_dir is not None:
        src = Path(from_dir).expanduser()
        if not src.is_dir() or not (src / "profile.md").is_file():
            print(f"people.py: --from folder has no profile.md: {src}", file=sys.stderr)
            return 2
        if target.exists() and src.resolve() == target.resolve():
            print("people.py: --from folder is the same as the target folder", file=sys.stderr)
            return 2
        if _has_filled_profile(target):
            print(f"people.py: {target} already holds a filled profile.md", file=sys.stderr)
            return 2
        root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, target, dirs_exist_ok=True)
        workspace.init(target)
        print(f"Added: {slug} ({target})")
        return 0
    if target.is_dir():
        print(f"Exists: {slug} ({target})")
        return 0
    root.mkdir(parents=True, exist_ok=True)
    workspace.init(target)
    print(f"Added: {slug} ({target})")
    return 0


def cmd_use(slug: str, session: str | None) -> int:
    root = people_root()
    if root is None:
        print("people.py: shared mode is off", file=sys.stderr)
        return 2
    if not slug or slug != slugify(slug):
        print(f"people.py: invalid person slug: {slug}", file=sys.stderr)
        return 2
    target = person_dir(slug, root=root)
    if target is None or not target.is_dir():
        print(f"people.py: unknown person: {slug}", file=sys.stderr)
        return 2
    session_id = session if session is not None else os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not session_id:
        print("people.py: no session id; pass --session <id> or prefix JH_PERSON=<slug>", file=sys.stderr)
        return 2
    binding = session_binding_path(session_id, root=root)
    if binding is None:
        print(f"people.py: invalid session id: {session_id}", file=sys.stderr)
        return 2
    if binding.is_file():
        lines = binding.read_text(encoding="utf-8").splitlines()
        current = lines[0].strip() if lines else ""
        if current == slug:
            return 0
        if current:
            print(f"this session works for {current}: start a new session for {slug}", file=sys.stderr)
            return 2
    sessions_dir = binding.parent
    sessions_dir.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - 30 * 86400
    for entry in sessions_dir.iterdir():
        if entry != binding and entry.is_file():
            try:
                if entry.stat().st_mtime < cutoff:
                    entry.unlink()
            except OSError:
                pass
    write_text_atomic(binding, slug + "\n")
    print(f"Working for: {slug} ({target})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="people.py")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("list", help="show mode and people slugs")
    a = sub.add_parser("add", help="create a person workspace")
    a.add_argument("name")
    a.add_argument("--from", dest="from_dir", metavar="FOLDER")
    u = sub.add_parser("use", help="bind a session to a person")
    u.add_argument("slug")
    u.add_argument("--session")
    return p


def main(argv=None) -> int:
    use_utf8_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd == "list":
        return cmd_list()
    if args.cmd == "add":
        return cmd_add(args.name, args.from_dir)
    if args.cmd == "use":
        return cmd_use(args.slug, args.session)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
