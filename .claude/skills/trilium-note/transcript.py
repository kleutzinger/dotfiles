#!/usr/bin/env python3
"""Render the current Claude Code session transcript as plain text.

Usage: transcript.py [SESSION_ID]   (defaults to $CLAUDE_CODE_SESSION_ID)
Prints user prompts and assistant text replies in order; skips tool calls,
tool results, system reminders, and sidechain (subagent) messages.
"""
import glob, json, os, re, sys

sid = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("CLAUDE_CODE_SESSION_ID")
if not sid:
    sys.exit("no session id")
paths = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl"))
if not paths:
    sys.exit(f"transcript for {sid} not found")

STRIP = re.compile(r"<(system-reminder|command-[a-z-]+|local-command-[a-z-]+)>.*?</\1>", re.S)

def text_of(content):
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            out.append(b.get("text", ""))
    return "\n".join(out)

turns = []  # (role, text)
for line in open(paths[0], encoding="utf-8"):
    try:
        d = json.loads(line)
    except ValueError:
        continue
    if d.get("type") not in ("user", "assistant") or d.get("isSidechain") or d.get("isMeta"):
        continue
    msg = d.get("message") or {}
    t = STRIP.sub("", text_of(msg.get("content"))).strip()
    if not t:
        continue
    role = "User" if d["type"] == "user" else "Claude"
    if turns and turns[-1][0] == role:
        turns[-1] = (role, turns[-1][1] + "\n\n" + t)
    else:
        turns.append((role, t))

print("\n\n".join(f"## {r}\n\n{t}" for r, t in turns))
