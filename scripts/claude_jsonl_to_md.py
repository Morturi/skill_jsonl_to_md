#!/usr/bin/env python3
"""Convert one Claude Code session JSONL file into Markdown."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


TOOL_RESULT_LINE_LIMIT = 50
TOOL_RESULT_HEAD_LINES = 25


def normalize_timestamp(value: str | None) -> str:
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return dt.strftime("%Y-%m-%d %H:%M UTC")


def json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def encoded_path_variants(path_text: str) -> list[str]:
    text = path_text.replace("\\", "/").rstrip("/")
    if not text:
        return []

    raw = text.replace("/", "-").replace("\\", "-")
    colon_replaced = raw.replace(":", "-")
    drive_removed = re.sub(r"^[A-Za-z]-", "", colon_replaced)

    variants = {
        raw,
        colon_replaced,
        drive_removed,
        re.sub(r"-{2,}", "-", raw),
        re.sub(r"-{2,}", "-", colon_replaced),
        re.sub(r"-{2,}", "-", drive_removed),
    }

    if text.startswith("/"):
        variants.add("-" + text.lstrip("/").replace("/", "-"))

    return sorted({item for item in variants if item}, key=len, reverse=True)


class PathSanitizer:
    def __init__(
        self,
        workspace: Path,
        extra_roots: list[str] | None = None,
        extra_homes: list[str] | None = None,
    ) -> None:
        self.workspace = workspace.resolve()
        self.extra_roots = extra_roots or []
        self.extra_homes = extra_homes or []
        self.replacements = self._build_replacements()

    def _string_variants(self, raw_path: str) -> set[str]:
        raw = raw_path.strip()
        if not raw:
            return set()
        posix = raw.replace("\\", "/")
        return {
            raw,
            posix,
            posix.replace("/", "\\"),
            raw.replace("/", "\\"),
            posix,
        }

    def _add_root_replacements(self, replacements: dict[str, str], raw_path: str) -> None:
        for variant in self._string_variants(raw_path):
            replacements[variant] = "."
            trimmed = variant.rstrip("/\\")
            if trimmed:
                replacements[trimmed + "/"] = "./"
                replacements[trimmed + "\\"] = ".\\"

        for variant in encoded_path_variants(raw_path):
            replacements[variant] = "workspace"

    def _add_home_replacements(self, replacements: dict[str, str], raw_path: str) -> None:
        for variant in self._string_variants(raw_path):
            replacements.setdefault(variant, "~")
            trimmed = variant.rstrip("/\\")
            if trimmed:
                replacements.setdefault(trimmed + "/", "~/")
                replacements.setdefault(trimmed + "\\", "~\\")

    def _build_replacements(self) -> list[tuple[str, str]]:
        replacements: dict[str, str] = {}

        self._add_root_replacements(replacements, str(self.workspace))

        for raw_path in self.extra_roots:
            self._add_root_replacements(replacements, raw_path)

        self._add_home_replacements(replacements, str(Path.home().resolve()))

        for raw_path in self.extra_homes:
            self._add_home_replacements(replacements, raw_path)

        return sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True)

    def sanitize(self, text: str) -> str:
        result = text
        for source, target in self.replacements:
            result = result.replace(source, target)
        return result


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                records.append(item)
    return records


def detect_session_root(records: list[dict[str, Any]]) -> str | None:
    for record in records:
        cwd = record.get("cwd")
        if isinstance(cwd, str) and cwd.strip():
            return cwd.strip()
    return None


def detect_home_root(path_text: str | None) -> str | None:
    if not path_text:
        return None

    normalized = path_text.replace("\\", "/").strip()
    patterns = [
        r"^(/Users/[^/]+)",
        r"^(/home/[^/]+)",
        r"^([A-Za-z]:/Users/[^/]+)",
    ]

    for pattern in patterns:
        match = re.match(pattern, normalized)
        if match:
            return match.group(1)
    return None


def relative_display_path(path: Path, workspace: Path) -> str:
    try:
        rel = path.resolve().relative_to(workspace.resolve())
    except ValueError:
        return path.name
    text = rel.as_posix()
    return text or "."


def extract_tag(text: str, tag_name: str) -> str | None:
    match = re.search(rf"<{tag_name}>(.*?)</{tag_name}>", text, flags=re.DOTALL)
    if not match:
        return None
    value = match.group(1).strip()
    return value or None


def format_special_text(text: str, sanitizer: PathSanitizer) -> str | None:
    command_name = extract_tag(text, "command-name")
    command_message = extract_tag(text, "command-message")
    command_args = extract_tag(text, "command-args")
    local_stdout = extract_tag(text, "local-command-stdout")

    if command_name or command_message or command_args:
        lines = ["**Local command**"]
        if command_name:
            lines.append(f"- Name: `{sanitizer.sanitize(command_name)}`")
        if command_message and command_message != command_name:
            lines.append(f"- Message: {sanitizer.sanitize(command_message)}")
        if command_args:
            lines.append(f"- Args: `{sanitizer.sanitize(command_args)}`")
        return "\n".join(lines)

    if local_stdout is not None:
        return (
            "**Local command output**\n\n"
            f"```\n{sanitizer.sanitize(local_stdout)}\n```"
        )

    return None


def format_text(text: str, sanitizer: PathSanitizer) -> str:
    special = format_special_text(text, sanitizer)
    if special:
        return special

    cleaned = re.sub(
        r"<ide_opened_file>.*?</ide_opened_file>",
        "",
        text,
        flags=re.DOTALL,
    )
    cleaned = re.sub(
        r"<system-reminder>.*?</system-reminder>",
        "",
        cleaned,
        flags=re.DOTALL,
    )
    cleaned = cleaned.strip()
    if not cleaned:
        return ""
    return sanitizer.sanitize(cleaned)


def format_tool_use(block: dict[str, Any], sanitizer: PathSanitizer) -> str:
    name = block.get("name", "Unknown")
    tool_input = block.get("input", {})
    lines = [f"**Tool: {name}**"]

    if name == "Bash":
        description = sanitizer.sanitize(str(tool_input.get("description", ""))).strip()
        command = sanitizer.sanitize(str(tool_input.get("command", "")))
        if description:
            lines.append(f"*{description}*")
        lines.append(f"```bash\n{command}\n```")
    elif name == "LS":
        path = sanitizer.sanitize(str(tool_input.get("path", ".")))
        lines.append(f"Listing `{path}`")
    elif name == "Read":
        path = sanitizer.sanitize(str(tool_input.get("file_path", "")))
        lines.append(f"Reading `{path}`")
    elif name == "Write":
        path = sanitizer.sanitize(str(tool_input.get("file_path", "")))
        content = sanitizer.sanitize(str(tool_input.get("content", "")))
        lines.append(f"Writing `{path}`")
        if content:
            ext = Path(path).suffix.lstrip(".")
            fence = ext or "text"
            lines.append(f"```{fence}\n{content}\n```")
    elif name == "Edit":
        path = sanitizer.sanitize(str(tool_input.get("file_path", "")))
        old = sanitizer.sanitize(str(tool_input.get("old_string", "")))
        new = sanitizer.sanitize(str(tool_input.get("new_string", "")))
        lines.append(f"Editing `{path}`")
        if old or new:
            diff_lines = ["```diff"]
            diff_lines.extend(f"- {line}" for line in old.splitlines())
            diff_lines.extend(f"+ {line}" for line in new.splitlines())
            diff_lines.append("```")
            lines.append("\n".join(diff_lines))
    elif name == "Grep":
        pattern = sanitizer.sanitize(str(tool_input.get("pattern", "")))
        path = sanitizer.sanitize(str(tool_input.get("path", ".")))
        lines.append(f"Searching for `{pattern}` in `{path}`")
    elif name == "Glob":
        pattern = sanitizer.sanitize(str(tool_input.get("pattern", "")))
        lines.append(f"Finding files matching `{pattern}`")
    elif name == "Agent":
        description = sanitizer.sanitize(str(tool_input.get("description", "")))
        subtype = sanitizer.sanitize(str(tool_input.get("subagent_type", "general-purpose")))
        lines.append(f"Spawning **{subtype}** agent")
        if description:
            lines.append(f"*{description}*")
        prompt = sanitizer.sanitize(str(tool_input.get("prompt", ""))).strip()
        if prompt:
            if len(prompt) > 500:
                prompt = prompt[:500] + "..."
            lines.append(f"> {prompt}")
    elif name in {"WebSearch", "WebFetch"}:
        query = sanitizer.sanitize(str(tool_input.get("query") or tool_input.get("url") or ""))
        if query:
            lines.append(f"`{query}`")
    elif tool_input:
        lines.append(f"```json\n{sanitizer.sanitize(json_dump(tool_input))}\n```")

    return "\n".join(lines)


def format_tool_result(block: dict[str, Any], sanitizer: PathSanitizer) -> str:
    content = block.get("content", "")
    is_error = bool(block.get("is_error", False))

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif isinstance(item, dict) and item.get("type") == "image":
                parts.append("[image]")
            else:
                parts.append(str(item))
        content = "\n".join(parts)

    text = sanitizer.sanitize(str(content)).strip()
    if not text:
        return ""

    lines = text.splitlines()
    if len(lines) > TOOL_RESULT_LINE_LIMIT:
        omitted = len(lines) - (TOOL_RESULT_HEAD_LINES * 2)
        text = "\n".join(lines[:TOOL_RESULT_HEAD_LINES])
        text += f"\n\n... ({omitted} lines omitted) ...\n\n"
        text += "\n".join(lines[-TOOL_RESULT_HEAD_LINES:])

    prefix = "**Error:**\n" if is_error else ""
    return f"{prefix}```\n{text}\n```"


def format_content(content: Any, sanitizer: PathSanitizer) -> str:
    if isinstance(content, str):
        return format_text(content, sanitizer)

    if not isinstance(content, list):
        return ""

    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            formatted = format_text(block, sanitizer)
        elif not isinstance(block, dict):
            formatted = ""
        else:
            block_type = block.get("type")
            if block_type == "text":
                formatted = format_text(str(block.get("text", "")), sanitizer)
            elif block_type == "tool_use":
                formatted = format_tool_use(block, sanitizer)
            elif block_type == "tool_result":
                formatted = format_tool_result(block, sanitizer)
            else:
                formatted = ""

        if formatted:
            parts.append(formatted)

    return "\n\n".join(parts)


def convert_records(records: list[dict[str, Any]], source_path: Path, workspace: Path) -> str:
    session_root = detect_session_root(records)
    session_home = detect_home_root(session_root)
    sanitizer = PathSanitizer(
        workspace,
        extra_roots=[session_root] if session_root else [],
        extra_homes=[session_home] if session_home else [],
    )
    session_id = ""
    started_at = ""

    for record in records:
        if not session_id:
            session_id = str(record.get("sessionId", "")).strip()
        if not started_at:
            started_at = normalize_timestamp(record.get("timestamp"))
        if session_id and started_at:
            break

    lines = ["# Claude History", ""]
    lines.append(f"**Source:** `{relative_display_path(source_path, workspace)}`  ")
    if session_id:
        lines.append(f"**Session:** `{session_id}`  ")
    if started_at:
        lines.append(f"**Started:** {started_at}  ")
    lines.append("")
    lines.append("---")
    lines.append("")

    for record in records:
        record_type = record.get("type")
        if record_type not in {"user", "assistant"}:
            continue
        if record.get("isMeta"):
            continue

        message = record.get("message", {})
        if not isinstance(message, dict):
            continue

        formatted = format_content(message.get("content", ""), sanitizer).strip()
        if not formatted:
            continue

        if record_type == "user":
            content = message.get("content", "")
            if (
                isinstance(content, list)
                and content
                and all(isinstance(item, dict) and item.get("type") == "tool_result" for item in content)
            ):
                lines.append(
                    "<details><summary>Tool Result</summary>\n\n"
                    f"{formatted}\n\n"
                    "</details>\n"
                )
                continue

            lines.append(f"## User\n\n{formatted}\n")
            continue

        lines.append(f"## Assistant\n\n{formatted}\n")

    return "\n".join(lines).rstrip() + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert a Claude Code session JSONL file into Markdown.",
    )
    parser.add_argument("jsonl_path", help="Path to the Claude Code session JSONL file")
    parser.add_argument(
        "--workspace",
        default=".",
        help="Workspace root used for relative-path display and sanitization",
    )
    parser.add_argument(
        "--output",
        default="claude-history.md",
        help="Markdown output path",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    workspace = Path(args.workspace).resolve()
    jsonl_path = Path(args.jsonl_path).resolve()
    output_path = Path(args.output).resolve()

    if not jsonl_path.is_file():
        print(f"JSONL file not found: {args.jsonl_path}", file=sys.stderr)
        return 1

    try:
        jsonl_path.relative_to(workspace)
    except ValueError:
        print("JSONL file must be inside the specified workspace.", file=sys.stderr)
        return 1

    records = read_jsonl(jsonl_path)
    markdown = convert_records(records, jsonl_path, workspace)
    output_path.write_text(markdown, encoding="utf-8")
    print(f"Wrote {relative_display_path(output_path, workspace)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
