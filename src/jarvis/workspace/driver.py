"""How the app runs a Claude Code session. All session control goes through `Driver`, so the
Agent SDK can be swapped for another way of running Claude Code."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    SystemMessage,
    UserMessage,
    create_sdk_mcp_server,
    tool,
)
from claude_agent_sdk.types import StreamEvent, TextBlock, ToolResultBlock, ToolUseBlock

from .history import result_text

Event = dict[str, Any]
Images = Sequence[dict[str, str]]
# of one line from Claude Code: a message with images comes back whole
LINE_BYTES = 32 * 1024 * 1024
OnEvent = Callable[[Event], Awaitable[None]]
# (tool, input) -> {"allow": bool, "message": str, "input": dict | None}
Ask = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


# a tool the app gives a session: name, description, input schema, and what it does
WorkerTool = tuple[str, str, dict[str, Any], Callable[[dict[str, Any]], Awaitable[str]]]
WORKER_SERVER = "jarvis"
WORKER_NOTE = (
    "You run inside Jarvis, a workspace for Claude Code sessions. Claude Code's /rename does "
    "not exist here: to rename this session, call rename_this_session. To make a page, diagram "
    "or document the operator can look at beside the chats, call create_artifact, and "
    "update_artifact to change it. They never need a file, a command or a permission. "
    "Artifacts published on claude.ai are another thing: to read or change one, use the "
    "claude-artifacts tools, which you find with ToolSearch."
)
# Claude Code leaves its claude.ai artifact tools out of a session the SDK starts unless this
# is set
ARTIFACT_ENV = {"CLAUDE_CODE_ARTIFACT": "1"}


@dataclass
class Opening:
    cwd: str
    session_id: str
    resume: str | None = None
    fork: bool = False
    model: str | None = None  # the operator's choice for this session
    tools: list[WorkerTool] = field(default_factory=list)  # the app's own, for this session


class Connection(Protocol):
    async def send(self, text: str, message_id: str, images: Images = ()) -> None:
        """images: each {media_type, data in base64}. message_id: a UUID, which a picked_up
        event gives back when Claude reads the message. One sent during a turn waits until
        then."""
        ...

    async def interrupt(self) -> None: ...
    async def cancel(self, message_id: str) -> bool:
        """Takes back a message that waits to be read. False when it no longer waits."""
        ...

    async def background(self, tool_id: str) -> bool:
        """Moves what the turn waits for to the background: that of one tool use, or with
        "" all of it. False when nothing was moved."""
        ...

    async def set_model(self, model: str | None) -> None:
        """None: the model a session has with no choice."""
        ...

    async def close(self) -> None: ...


class Driver(Protocol):
    async def open(self, opening: Opening, on_event: OnEvent, ask: Ask) -> Connection: ...
    async def models(self) -> list[dict[str, Any]]:
        """The models Claude Code offers: value, displayName, resolvedModel, supportsAutoMode."""
        ...

    async def elsewhere(self) -> set[str]:
        """The ids of the sessions that run now. The hub asks only about sessions it has no
        connection to, so each of these runs in another process."""
        ...


def events(message: Any) -> list[Event]:
    """One SDK message as app events. Subagent messages are left out."""
    if getattr(message, "parent_tool_use_id", None) is not None:
        return []
    if isinstance(message, StreamEvent):
        delta = message.event.get("delta", {})
        if message.event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
            return [{"type": "delta", "text": delta["text"]}]
        return []
    if isinstance(message, SystemMessage):
        data = message.data
        if message.subtype == "init":
            return [{"type": "turn_start"}]
        if message.subtype == "background_tasks_changed":  # all that run now
            tasks = [
                {
                    "id": str(each["task_id"]),
                    "type": str(each.get("task_type") or ""),
                    "description": str(each.get("description") or ""),
                }
                for each in data.get("tasks") or []
                if isinstance(each, dict) and each.get("task_id")
            ]
            return [{"type": "tasks", "tasks": tasks}]
        if message.subtype == "task_started" and data.get("tool_use_id"):
            started: Event = {"type": "task_started", "id": str(data.get("task_id"))}
            started["tool_id"] = str(data["tool_use_id"])
            if data.get("is_backgrounded") is False:  # the turn waits for it
                started["foreground"] = True
            return [started]
        return []
    if isinstance(message, AssistantMessage):
        used = (
            [{"type": "model", "model": message.model}]
            if str(message.model).startswith("claude")
            else []
        )
        shown: list[dict[str, Any]] = []
        for block in message.content:
            if isinstance(block, TextBlock):
                shown.append({"type": "text", "text": block.text})
            elif isinstance(block, ToolUseBlock):
                shown.append(
                    {"type": "tool", "id": block.id, "name": block.name, "input": block.input}
                )
        if not shown:
            return used
        return [*used, {"type": "assistant", "id": message.uuid, "blocks": shown}]
    if isinstance(message, UserMessage):
        # Claude Code gives each message back, with its id, when Claude reads it
        read = [{"type": "picked_up", "id": message.uuid}] if message.uuid else []
        if not isinstance(message.content, list):
            return read
        return read + [
            {
                "type": "tool_result",
                "id": block.tool_use_id,
                "text": result_text(block.content),
                "error": bool(block.is_error),
            }
            for block in message.content
            if isinstance(block, ToolResultBlock)
        ]
    if isinstance(message, ResultMessage):
        interrupted = str(message.terminal_reason or "").startswith("aborted")
        return [
            {
                "type": "turn_end",
                "interrupted": interrupted,
                "error": "" if interrupted or not message.is_error else str(message.subtype),
                "answer": message.result or "",
                "cost": message.total_cost_usd,
            }
        ]
    return []


class SdkConnection:
    def __init__(
        self, client: ClaudeSDKClient, on_event: OnEvent, model: str | None = None
    ) -> None:
        self._default = model
        self._client = client
        self._on_event = on_event
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        try:
            async for message in self._client.receive_messages():
                for event in events(message):
                    await self._on_event(event)
            await self._on_event({"type": "closed", "error": ""})
        except asyncio.CancelledError:
            raise
        except Exception as error:  # the process can die in many ways; the tab must say so
            await self._on_event({"type": "closed", "error": f"{type(error).__name__}: {error}"})

    async def send(self, text: str, message_id: str, images: Images = ()) -> None:
        content: str | list[dict[str, Any]] = text
        if images:  # the pictures first, then what is said about them
            content = [{"type": "image", "source": {"type": "base64"} | each} for each in images]
            if text:
                content.append({"type": "text", "text": text})

        async def one() -> AsyncIterator[dict[str, Any]]:
            yield {
                "type": "user",
                "uuid": message_id,
                "session_id": "default",
                "parent_tool_use_id": None,
                "message": {"role": "user", "content": content},
            }

        await self._client.query(one())

    async def interrupt(self) -> None:
        await self._client.interrupt()

    async def cancel(self, message_id: str) -> bool:
        # no method in the SDK either: see background()
        request = {"subtype": "cancel_async_message", "message_uuid": message_id}
        answer = await self._client._query._send_control_request(request)
        return (answer or {}).get("cancelled") is True

    async def background(self, tool_id: str) -> bool:
        # Ctrl+B of Claude Code. The SDK has no method for it yet, so its request is sent
        # as the SDK sends its own.
        request: dict[str, Any] = {"subtype": "background_tasks"}
        if tool_id:
            request["tool_use_id"] = tool_id
        answer = await self._client._query._send_control_request(request)
        return (answer or {}).get("backgrounded", True) is not False

    async def set_model(self, model: str | None) -> None:
        await self._client.set_model(model or self._default)

    async def close(self) -> None:
        self._reader.cancel()
        await self._client.disconnect()


class SdkDriver:
    def __init__(self, *, model: str | None = None) -> None:
        self.cli = shutil.which("claude")
        self.model = model
        self._offered: list[dict[str, Any]] = []

    async def open(self, opening: Opening, on_event: OnEvent, ask: Ask) -> SdkConnection:
        async def can_use_tool(name: str, data: dict[str, Any], context: Any) -> Any:
            decision = await ask(name, data)
            if decision["allow"]:
                return PermissionResultAllow(updated_input=decision.get("input"))
            return PermissionResultDeny(message=decision.get("message") or "The operator said no.")

        new = opening.resume is None or opening.fork
        client = ClaudeSDKClient(
            ClaudeAgentOptions(
                cwd=opening.cwd,
                cli_path=self.cli,
                model=opening.model or self.model,
                resume=opening.resume,
                fork_session=opening.fork,
                session_id=opening.session_id if new else None,
                # set here so no bypass mode comes from the settings; what auto mode does not
                # decide itself reaches the GUI
                permission_mode="auto",
                can_use_tool=can_use_tool,
                include_partial_messages=True,
                max_buffer_size=LINE_BYTES,
                extra_args={"replay-user-messages": None},  # says when a message is read
                system_prompt={"type": "preset", "preset": "claude_code", "append": WORKER_NOTE},
                **self._app_tools(opening.tools),
                env={"JARVIS_LINK": "0"} | ARTIFACT_ENV,
            )
        )
        await client.connect()
        info = await client.get_server_info()
        self._offered = (info or {}).get("models") or self._offered
        return SdkConnection(client, on_event, self.model)

    @staticmethod
    def _app_tools(tools: list[WorkerTool]) -> dict[str, Any]:
        """The options that give a session the app's tools, as one in-process MCP server."""
        if not tools:
            return {}

        def build(spec: WorkerTool) -> Any:
            name, description, schema, handler = spec

            async def run(args: dict[str, Any]) -> dict[str, Any]:
                try:
                    return {"content": [{"type": "text", "text": await handler(args)}]}
                except Exception as error:  # the session must hear why a tool failed
                    return {"content": [{"type": "text", "text": str(error)}], "is_error": True}

            return tool(name, description, schema)(run)

        server = create_sdk_mcp_server(WORKER_SERVER, tools=[build(each) for each in tools])
        return {
            "mcp_servers": {WORKER_SERVER: server | {"alwaysLoad": True}},
            "allowed_tools": [f"mcp__{WORKER_SERVER}__{each[0]}" for each in tools],
        }

    async def models(self) -> list[dict[str, Any]]:
        if not self._offered:  # no worker has run yet: ask a client that sends nothing
            options = ClaudeAgentOptions(
                cli_path=self.cli, extra_args={"no-session-persistence": None}
            )
            async with ClaudeSDKClient(options) as client:
                info = await client.get_server_info()
            self._offered = (info or {}).get("models") or []
        return self._offered

    async def elsewhere(self) -> set[str]:
        if self.cli is None:
            return set()

        def listed() -> set[str]:
            out = subprocess.run(
                [self.cli, "agents", "--json"], capture_output=True, text=True, timeout=15
            )
            rows = json.loads(out.stdout)
            return {r["sessionId"] for r in rows}

        return await asyncio.to_thread(listed)
