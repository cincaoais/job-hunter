#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import list_people, people_root, person_dir, session_binding_path, use_utf8_output

_PEOPLE_REF_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])people[/\\]([^/\\\s\"';&|)]+)",
    re.IGNORECASE if os.name == "nt" else 0,
)
_JH_CALL_RE = re.compile(r"(?:^|[\s\"'=/\\])scripts[/\\]jh(?:[\"']|\s|$)")
_SEGMENT_SPLIT_RE = re.compile(r"&&|\|\||[;\n|]")


def _case_key(s: str) -> str:
    return s.casefold() if os.name == "nt" else s


def _norm_path(p: Path) -> Path:
    s = os.path.normcase(str(p))
    if os.name == "nt":
        if s.startswith("\\\\?\\unc\\"):
            s = "\\\\" + s[8:]
        elif s.startswith("\\\\?\\"):
            s = s[4:]
    return Path(s)


def _split_tokens(text: str) -> list[str]:
    normalized = text.replace("\\", "/")
    try:
        return shlex.split(normalized)
    except ValueError:
        return normalized.split()


def _bound_slug(root: Path, payload: dict) -> str | None:
    session_id = payload.get("session_id") or os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not isinstance(session_id, str) or not session_id:
        return None
    binding = session_binding_path(session_id, root=root)
    if binding is None or not binding.is_file():
        return None
    try:
        text = binding.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    lines = text.splitlines()
    slug = lines[0].strip() if lines else ""
    if not slug:
        return None
    folder = person_dir(slug, root=root)
    if folder is None or not folder.is_dir():
        return None
    return slug


def decide(
    tool_name: str,
    tool_input: dict,
    people_root: Path | None,
    bound_slug: str | None,
    cwd: Path | str | None = None,
) -> tuple[bool, str]:
    if people_root is None:
        return True, ""
    tool_input = tool_input if isinstance(tool_input, dict) else {}

    if tool_name in ("Read", "Edit", "Write"):
        raw_path = tool_input.get("file_path")
        if not raw_path or not isinstance(raw_path, str):
            return True, ""
        if os.name != "nt":
            raw_path = raw_path.replace("\\", "/")
        base_cwd = Path(cwd) if cwd else Path.cwd()
        target = Path(raw_path)
        if not target.is_absolute():
            target = base_cwd / target
        norm_target = _norm_path(target.resolve())
        norm_root = _norm_path(Path(people_root).resolve())
        try:
            rel = norm_target.relative_to(norm_root)
        except ValueError:
            return True, ""
        parts = rel.parts
        if parts and _case_key(parts[0]) == ".sessions":
            return False, "cannot access session bindings under people/.sessions/"
        if not bound_slug:
            return False, "no person selected: ask who this session is for"
        if not parts:
            return False, f"this session works for {bound_slug}, and the path is not inside people/{bound_slug}/"
        target_slug = parts[0]
        if _case_key(target_slug) == _case_key(bound_slug):
            return True, ""
        return False, f"this session works for {bound_slug}, and the path belongs to {target_slug}"

    if tool_name == "Bash":
        cmd = tool_input.get("command")
        if not cmd or not isinstance(cmd, str):
            return True, ""
        existing = {_case_key(p) for p in list_people(Path(people_root))}
        bound_key = _case_key(bound_slug) if bound_slug else None
        for match in _PEOPLE_REF_RE.finditer(cmd):
            mentioned = _case_key(match.group(1))
            if mentioned == ".sessions":
                return False, "cannot access session bindings under people/.sessions/"
            if bound_key and mentioned != bound_key and mentioned in existing:
                return False, f"this session works for {bound_slug}, and the command names people/{mentioned}/"
        for seg in _SEGMENT_SPLIT_RE.split(cmd):
            m = _JH_CALL_RE.search(seg)
            if not m:
                continue
            tokens = _split_tokens(seg[m.end():])
            script_name = Path(tokens[0].strip("\"'")).name if tokens else ""
            subcmd = tokens[1].strip("\"'") if len(tokens) >= 2 else ""
            if script_name == "people.py" and subcmd in ("list", "add", "use"):
                continue
            if not bound_slug:
                return False, "no person selected: ask who this session is for"
        return True, ""

    return True, ""


def _read_stdin_json() -> dict:
    stream = getattr(sys.stdin, "buffer", None)
    raw = stream.read().decode("utf-8") if stream is not None else sys.stdin.read()
    if not raw.strip():
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def cmd_start() -> int:
    root = people_root()
    if root is None:
        return 0
    payload = _read_stdin_json()
    people = list_people(root)
    count = len(people)
    noun = "person" if count == 1 else "people"
    names = f" ({', '.join(people)})" if people else ""
    bound = _bound_slug(root, payload)
    if bound:
        ctx = f"job-hunter shared mode: {count} {noun}{names}. Working for: {bound} (people/{bound})."
    else:
        ctx = (
            f"job-hunter shared mode: {count} {noun}{names}. "
            "No person selected. Ask who this session is for before any other step."
        )
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": ctx,
        }
    }))
    return 0


def cmd_guard() -> int:
    root = people_root()
    if root is None:
        return 0
    payload = _read_stdin_json()
    tool_name = payload.get("tool_name") or ""
    tool_input = payload.get("tool_input") or {}
    cwd = payload.get("cwd")
    bound = _bound_slug(root, payload)
    allow, reason = decide(tool_name, tool_input, root, bound, cwd=cwd)
    if allow:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="session_hook.py")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("start", help="emit SessionStart context in shared mode")
    sub.add_parser("guard", help="check PreToolUse access in shared mode")
    return p


def main(argv=None) -> int:
    use_utf8_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.cmd == "start":
            return cmd_start()
        if args.cmd == "guard":
            return cmd_guard()
    except Exception:
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
