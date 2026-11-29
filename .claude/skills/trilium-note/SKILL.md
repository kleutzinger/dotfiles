---
name: trilium-note
description: >-
  Save Claude's output into Trilium as a child note of today's (or the most
  recent) day note. Use when the user says "put this in trilium", "save to
  trilium", "trilium this", "note this", "/trilium-note", or asks to add more
  output to the Trilium note made earlier ("add this to the note", "append
  that too"). Modes: last reply verbatim (default), whole conversation
  verbatim, or a summary.
---

# Trilium note: save output under today's day note

The goal is a **Markdown code note** (`type: code`, `mime: text/x-markdown`)
holding the output, created as a child of the day note, and set to open in
the rendered preview by default (`#displayMode=preview`).
## 1. Pick the mode from the user's words (args or message)

| Mode | Triggers | Content |
|---|---|---|
| **last** (default) | nothing said, "this", "that", "the output" | Claude's most recent substantive reply, **verbatim**: exact text, no rewording, no added preamble. Skip meta replies like "Done, saved to Trilium". |
| **all** | "whole convo", "entire conversation", "all", "transcript" | Run `python3 ~/.claude/skills/trilium-note/transcript.py`. It prints the current session's user and Claude messages, with tool calls and system reminders removed. Use its stdout verbatim. |
| **summary** | "summary", "summarize", "tl;dr" | A concise summary you write of the conversation (or of whatever the user names): key findings, decisions, commands and next steps. Plain text or light Markdown. |

If the user names something specific ("the BIOS steps", "the last two
answers"), copy that span verbatim instead.

## 2. Create or append

**Append** when the user says add, append, "this too", "also put", or "to
that note", *and* a note was already created or targeted earlier in this
conversation. Remember its noteId. Then call
`mcp__trilium__append_to_note` with the new content, starting with a separator:

```
\n\n---\n\n<content>
```

The user can also name a note ID or title to append to. Search for it if they
give a title.

**Otherwise create a new note:**

1. Find the day note with the user's `todayish` endpoint, which already
   applies their day-rollover hour offset:
   ```
   curl -s -m 5 http://127.0.0.1:37840/custom/todayish \
     || curl -s -m 8 https://tril.kevbot.xyz/custom/todayish
   ```
   It returns JSON like
   `{"todayish":"2026-11-29","hourOffset":5,"noteId":"bdRSvwlc71hk",...}`.
   Use `noteId` as the parent. Use the local URL first; the public one is
   only a fallback. If both fail, fall back to `mcp__trilium__search_notes`
   with query `#dateNote orderBy #dateNote desc`, `limit: 1`,
   `fastSearch: true`. Don't create day notes yourself.
2. Name the note: a short descriptive title of 2 to 6 words, lowercase is
   fine. Describe the content, e.g. `enable EXPO in MSI BIOS`, `trilium
   upgrade steps`. For the all and summary modes, prefix the title with
   `convo: ` or `summary: `. If the user gives a name, use it.
3. Call `mcp__trilium__create_note` with `parentNoteId`=<day note id>,
   `type: "code"`, `mime: "text/x-markdown"`, the title, and the content.
   Write the content as Markdown; verbatim output is usually Markdown already.
4. Call `mcp__trilium__set_attribute` on the new note with `type: "label"`,
   `name: "displayMode"` and `value: "preview"`, so it opens in the rendered
   view instead of the source editor.
5. Remember the returned noteId for later appends in this conversation.

## 3. Report

Answer in one line: the title, the noteId, the parent day note, and the mode.
For example: `Saved "enable EXPO in MSI BIOS" (abc123XYZ) under 2026-11-29 - Sun — last reply, verbatim. Say "add this" to append more.`
Don't echo the content back.
