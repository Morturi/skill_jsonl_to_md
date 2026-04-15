---
name: claude-jsonl-to-md
description: Convert a user-specified Claude Code session `.jsonl` file inside the current workspace into a readable Markdown transcript, usually `claude-history.md`. Use when Codex needs to export, archive, inspect, or share a Claude Code conversation log while keeping displayed paths relative or sanitized for GitHub-safe output.
---

# Claude JSONL To MD

Use the bundled script instead of rewriting a converter in the thread.

## Workflow

1. Verify the target `.jsonl` file is inside the current workspace.
2. Run `scripts/claude_jsonl_to_md.py` from the workspace root.
3. Write the result to `claude-history.md` unless the user asks for a different output path.
4. Spot-check the generated Markdown header and a few turns before finishing.

## Command

Run:

```bash
python scripts/claude_jsonl_to_md.py path/to/session.jsonl --workspace . --output claude-history.md
```

## Output Rules

- Prefer relative paths in user-facing descriptions and command examples.
- Keep the source path shown in the Markdown relative to the workspace.
- Let the script sanitize workspace absolute paths to `.`-relative paths and rewrite home-directory paths to `~`.
- If the user wants a different Markdown filename, pass `--output`.

## Notes

- The script keeps user, assistant, tool use, and tool result records.
- The script skips noisy meta/system/summary records that do not belong in the readable transcript.
- The script is designed for a single user-selected session file, not bulk export.
