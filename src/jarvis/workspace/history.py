"""Past Claude Code sessions. The SDK lists them and gives each conversation. The time of each
message is only in the transcript file, whose format is not a documented contract, so all
reading of it stays in this module."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import claude_agent_sdk

INTERACTIVE = "cli"  # the entrypoint of a session the operator ran in a terminal


def projects_dir() -> Path:
    home = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(home) if home else Path.home() / ".claude") / "projects"


def index() -> dict[str, Path]:
    """The transcript file of each session. Subagent transcripts sit deeper and are left out."""
    return {path.stem: path for path in projects_dir().glob("*/*.jsonl")}


def trash(session_id: str, folder: Path) -> Path | None:
    """Moves a session's transcript and its subagent files into the folder, so that Claude
    Code no longer lists it and the operator can put it back. Gives the new place, or None
    when the session has no transcript."""
    path = index().get(session_id)
    if path is None:
        return None
    place = folder / f"{datetime.now():%Y%m%d-%H%M%S}-{session_id}" / path.parent.name
    place.mkdir(parents=True, mode=0o700)
    shutil.move(path, place / path.name)
    beside = path.with_suffix("")  # subagent transcripts
    if beside.is_dir():
        shutil.move(beside, place / beside.name)
    return place


def records(path: Path) -> Iterable[dict[str, Any]]:
    """The records of one transcript. A file that cannot be read gives none."""
    try:
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    yield record
    except OSError:
        return


def is_message(record: Mapping[str, Any]) -> bool:
    """True for a message of the conversation itself."""
    hidden = ("isMeta", "isSidechain", "isCompactSummary", "isVisibleInTranscriptOnly")
    return record.get("type") in ("user", "assistant") and not any(record.get(k) for k in hidden)


def seconds(stamp: Any) -> float | None:
    if not isinstance(stamp, str):
        return None
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def activity(path: Path, since: float, until: float) -> tuple[int, float, str | None]:
    """The number of messages in [since, until), the time of the last of them, and the
    entrypoint that started the session."""
    count, last, entrypoint = 0, 0.0, None
    for record in records(path):
        entrypoint = entrypoint or record.get("entrypoint")
        at = seconds(record.get("timestamp"))
        if at is not None and since <= at < until and is_message(record):
            count, last = count + 1, max(last, at)
    return count, last, entrypoint


def sessions(
    since: float,
    until: float,
    *,
    automated: bool = False,
    own: frozenset[str] | set[str] = frozenset(),
    exclude: frozenset[str] | set[str] = frozenset(),
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Sessions with a message in [since, until), the latest first. Runs by scripts and the
    SDK are left out unless asked for; `own` are the sessions this app ran, which stay."""
    paths = index()
    found = []
    for info in claude_agent_sdk.list_sessions():
        path = paths.get(info.session_id)
        if path is None or info.session_id in exclude:
            continue
        if info.last_modified / 1000 < since:
            continue
        if info.created_at is not None and info.created_at / 1000 >= until:
            continue
        count, last, entrypoint = activity(path, since, until)
        if not count:
            continue
        if not (automated or entrypoint in (None, INTERACTIVE) or info.session_id in own):
            continue
        found.append(row(info, last) | {"messages": count})
    return sorted(found, key=lambda row: row["last"], reverse=True)[:limit]


TAIL_BYTES = 256_000
_glances: dict[Path, tuple[float, str | None, float | None]] = {}


def glance(path: Path) -> tuple[str | None, float | None]:
    """The entrypoint and the time of the last message, from the start and the end of the
    transcript, so that a list of all sessions stays fast. Cached until the file changes."""
    try:
        changed = path.stat().st_mtime
        held = _glances.get(path)
        if held and held[0] == changed:
            return held[1], held[2]
        entrypoint = next((r["entrypoint"] for r in records(path) if r.get("entrypoint")), None)
        with path.open("rb") as file:
            file.seek(max(0, path.stat().st_size - TAIL_BYTES))
            tail = file.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None, None
    last = None
    for line in reversed(tail):
        try:
            record = json.loads(line)
        except ValueError:
            continue  # also the cut first line of the tail
        if isinstance(record, dict) and is_message(record):
            last = seconds(record.get("timestamp"))
            if last is not None:
                break
    _glances[path] = (changed, entrypoint, last)
    return entrypoint, last


def recent(
    *, automated: bool = False, own: frozenset[str] | set[str] = frozenset()
) -> list[dict[str, Any]]:
    """All sessions, the one with the latest message first. Hides what `sessions` hides."""
    paths = index()
    found = []
    for info in claude_agent_sdk.list_sessions():
        path = paths.get(info.session_id)
        if path is None:
            continue
        entrypoint, last = glance(path)
        if not (automated or entrypoint in (None, INTERACTIVE) or info.session_id in own):
            continue
        found.append(row(info, last or info.last_modified / 1000))
    return sorted(found, key=lambda each: each["last"], reverse=True)


def row(info: Any, last: float) -> dict[str, Any]:
    return {
        "id": info.session_id,
        "title": info.custom_title or info.summary or info.first_prompt or "session",
        "cwd": info.cwd or recorded_folder(info.session_id),
        "branch": info.git_branch or "",
        "last": last,
    }


def blocks(content: Any) -> list[dict[str, Any]]:
    """Message content in the shape the GUI shows. Thinking is left out."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content.strip() else []
    shown: list[dict[str, Any]] = []
    for block in content if isinstance(content, list) else []:
        if block.get("type") == "text" and block.get("text", "").strip():
            shown.append({"type": "text", "text": block["text"]})
        elif block.get("type") == "image" and block.get("source", {}).get("type") == "base64":
            source = block["source"]
            image = {"type": "image", "media_type": source.get("media_type", "")}
            shown.append(image | {"data": source.get("data", "")})
        elif block.get("type") == "tool_use":
            shown.append(
                {"type": "tool", "id": block["id"], "name": block["name"], "input": block["input"]}
            )
    return shown


def result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    parts = content if isinstance(content, list) else []
    return "\n".join(part.get("text", "") for part in parts if isinstance(part, dict))


def attach(messages: list[dict[str, Any]], tool_id: str, text: str, error: bool) -> None:
    """Puts a tool result on the tool call it answers."""
    for message in reversed(messages):
        for block in message["blocks"]:
            if block["type"] == "tool" and block["id"] == tool_id:
                block["result"], block["error"] = text[:20_000], error
                return


def conversation(rows: Iterable[tuple[str, str, Any, float | None]]) -> list[dict[str, Any]]:
    """Builds GUI messages from (id, role, message content, time) rows."""
    messages: list[dict[str, Any]] = []
    for uid, role, content, at in rows:
        if role == "user" and isinstance(content, list):
            for block in content:
                if block.get("type") == "tool_result":
                    text = result_text(block.get("content"))
                    attach(messages, block["tool_use_id"], text, bool(block.get("is_error")))
        shown = blocks(content)
        if shown:
            messages.append({"id": uid, "role": role, "blocks": shown, "at": at})
    return messages


def messages(session_id: str) -> list[dict[str, Any]]:
    path = index().get(session_id)
    kept = {} if path is None else {r["uuid"]: r for r in records(path) if "uuid" in r}
    rows = []
    for row in claude_agent_sdk.get_session_messages(session_id):
        record = kept.get(row.uuid, {})
        if (record and not is_message(record)) or row.parent_tool_use_id is not None:
            continue
        content = row.message.get("content") if isinstance(row.message, dict) else None
        rows.append((row.uuid, row.type, content, seconds(record.get("timestamp"))))
    return conversation(rows)


def title(session_id: str) -> str:
    info = claude_agent_sdk.get_session_info(session_id)
    return (info.custom_title or info.summary or "") if info else ""


def rename(session_id: str, title: str) -> None:
    """Saves the title in the transcript, where Claude Code reads it too. Raises
    FileNotFoundError for a session with no transcript."""
    claude_agent_sdk.rename_session(session_id, title)


def keep_title(session_id: str) -> None:
    """Writes a chosen name at the end of the transcript again when it is no longer seen.
    The SDK looks for titles only near the start and the end of the file, so after a long
    turn an automatic title would take the place of the name."""
    path = index().get(session_id)
    if path is None:
        return
    chosen = ""
    with path.open(encoding="utf-8", errors="replace") as file:
        for line in file:
            if '"custom-title"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("type") == "custom-title":  # the latest one counts, whoever set it
                chosen = record.get("customTitle") or chosen
    if chosen and title(session_id) != chosen:
        rename(session_id, chosen)


def folder(session_id: str) -> str:
    """The folder a session runs in."""
    info = claude_agent_sdk.get_session_info(session_id)
    if info is None:
        return ""
    return info.cwd or recorded_folder(session_id)


def recorded_folder(session_id: str) -> str:
    """The folder from anywhere in the transcript. The SDK looks only at its start, so a
    session whose first message comes after large records, such as snapshots of edited
    files, has no folder there."""
    path = index().get(session_id)
    return next((r["cwd"] for r in records(path) if r.get("cwd")), "") if path else ""
