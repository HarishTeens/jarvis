"""The open tabs: their conversations, the workers that run them, and the approvals that
wait for the operator. Each change goes to every connected browser."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loguru import logger

from . import history
from .driver import Connection, Driver, Event, Images, Opening, WorkerTool

TITLE_CHARS = 80  # a tab shows a short name
MAX_WORKERS = 4
STOP_SECONDS = 20.0
QUESTION = "AskUserQuestion"
AFTER_STOP = (
    "[Workspace note: your previous turn is already stopped, at the operator's request. If the "
    "message below asks to stop that work, that is done: do not stop or kill anything for it. "
    "Work can be partly done, so check the current state before you retry anything.]\n\n"
)

Listener = Callable[[Event], Awaitable[None]]


class HubError(Exception):
    """A request the workspace refuses. Its text is shown to the operator."""


@dataclass(eq=False)
class Tab:
    id: str
    cwd: str
    title: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    busy: bool = False
    failed: str = ""
    readonly: bool = False  # the session runs in another process
    fresh: bool = False  # created here, with no transcript yet
    interrupted: bool = False
    draft: str = ""  # the assistant text that streams now
    connection: Connection | None = None
    used: float = field(default_factory=time.monotonic)
    model: str = ""  # the operator's choice; empty: no choice
    model_used: str = ""  # the model of the worker's last reply
    # what runs in the background of the worker: shells, monitors and the like
    tasks: list[dict[str, Any]] = field(default_factory=list)
    task_tools: dict[str, str] = field(default_factory=dict)  # task id: the tool use of it
    foreground: list[str] = field(default_factory=list)  # tool uses that can be moved back
    unsaved_title: str = ""  # a new name that waits for the transcript to exist
    asks: dict[str, tuple[dict[str, Any], asyncio.Future[dict[str, Any]]]] = field(
        default_factory=dict
    )
    idle: asyncio.Event = field(default_factory=asyncio.Event)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        self.idle.set()

    def state(self) -> str:
        if self.asks:
            return "needs_you"
        if self.busy:
            return "working"
        if self.failed:
            return "failed"
        return "idle"

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "cwd": self.cwd,
            "title": self.title,
            "model": self.model,
            "state": self.state(),
            "readonly": self.readonly,
            "live": self.connection is not None,
            "error": self.failed,
            "tasks": self.tasks,
            "takes_images": True,  # a page offers them only to a server that sends them on
            "takes_files": True,
            "can_discard": True,
            "foreground": self.foreground,
        }

    def full(self) -> dict[str, Any]:
        asks = [request for request, _ in self.asks.values()]
        return self.summary() | {"messages": self.messages, "asks": asks, "draft": self.draft}


class Hub:
    def __init__(
        self,
        driver: Driver,
        *,
        trusted: Callable[[Path], bool],
        declined: Callable[[Path], bool] = lambda folder: False,
        own: Path,
        max_workers: int = MAX_WORKERS,
        models: Path | None = None,  # where each session's model is kept between runs
        open_tabs: Path | None = None,  # where the open tabs are kept between runs
        attachments: Path | None = None,  # where files sent with a message are saved
    ) -> None:
        self.attachments = attachments
        # the app's own tools for a session, given its id; the orchestrator sets this
        self.worker_tools: Callable[[str], list[WorkerTool]] | None = None
        self.driver = driver
        self.tabs: dict[str, Tab] = {}
        self._trusted = trusted
        self._declined = declined
        self._told: set[str] = set()  # the folders the operator was told about
        self._own_file = own
        self._models_file = models
        self._tabs_file = open_tabs
        self._unrestored: list[dict[str, Any]] = []  # saved tabs that could not be read now
        self._chosen = self._read_models()  # session id: model
        self._max = max_workers
        self._listeners: set[Listener] = set()
        self._opening = asyncio.Lock()

    # browsers

    def listen(self, listener: Listener) -> None:
        self._listeners.add(listener)

    def drop(self, listener: Listener) -> None:
        self._listeners.discard(listener)

    async def _emit(self, event: Event) -> None:
        for listener in list(self._listeners):
            try:
                await listener(event)
            except Exception:  # a closed browser must not stop a worker
                self.drop(listener)

    async def broadcast(self, event: Event) -> None:
        await self._emit(event)

    async def focus(self, tab_id: str, *, show: bool = False) -> None:
        """Brings a tab forward in every browser. With show, which is for the operator's own
        request, its chat also comes up over the canvas; without, a canvas stays."""
        await self._emit({"type": "focus", "id": tab_id, "show": show})

    async def _changed(self, tab: Tab) -> None:
        await self._emit({"type": "state", "tab": tab.summary()})

    # sessions this app ran: history shows them although the SDK started them

    def own(self) -> set[str]:
        try:
            return set(json.loads(self._own_file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return set()

    def _remember(self, session_id: str) -> None:
        ids = self.own() | {session_id}
        self._own_file.parent.mkdir(parents=True, exist_ok=True)
        self._own_file.write_text(json.dumps(sorted(ids)), encoding="utf-8")

    # the open tabs, between runs

    def _keep_tabs(self) -> None:
        """Called when a tab opens, closes or changes. Stopping the app calls nothing
        here, so the tabs that were open stay saved."""
        if self._tabs_file is None:
            return
        kept = [
            {
                "id": tab.id,
                "cwd": tab.cwd,
                "title": tab.title,
                "fresh": tab.fresh,
                "unsaved_title": tab.unsaved_title,
            }
            for tab in self.tabs.values()
        ]
        kept += [each for each in self._unrestored if each["id"] not in self.tabs]
        try:
            self._tabs_file.parent.mkdir(parents=True, exist_ok=True)
            written = self._tabs_file.with_suffix(".new")
            written.write_text(json.dumps(kept), encoding="utf-8")
            written.replace(self._tabs_file)  # never half a list
        except OSError as error:  # the tabs still work
            logger.warning("workspace: the open tabs were not saved: {}", type(error).__name__)

    def _saved_tabs(self) -> list[dict[str, Any]]:
        if self._tabs_file is None:
            return []
        try:
            held = json.loads(self._tabs_file.read_text(encoding="utf-8"))
            return [e for e in held if isinstance(e, dict) and isinstance(e.get("id"), str)]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError) as error:
            logger.warning("workspace: the saved tabs were not read: {}", type(error).__name__)
            return []

    async def restore(self) -> None:
        """Opens the tabs of the last run, in their order. It starts no Claude process. A
        session that was deleted is left out; one that cannot be read now stays saved."""
        saved = self._saved_tabs()
        if not saved:
            return
        started = time.monotonic()
        try:
            elsewhere = await self.driver.elsewhere()
        except Exception as error:  # a send checks again
            logger.warning("workspace: other processes were not seen: {}", type(error).__name__)
            elsewhere = set()
        for entry in saved:
            try:
                tab = await asyncio.to_thread(self._restored, entry)
            except Exception as error:
                logger.warning("workspace: a tab was not restored: {}", type(error).__name__)
                self._unrestored.append(entry)
                continue
            if tab is not None:
                tab.readonly = not tab.fresh and tab.id in elsewhere
                self.tabs[tab.id] = tab
        self._keep_tabs()
        took = time.monotonic() - started
        logger.info(
            "workspace: restored {} of {} tabs in {:.1f}s", len(self.tabs), len(saved), took
        )

    def _restored(self, entry: dict[str, Any]) -> Tab | None:
        session_id, name = entry["id"], str(entry.get("title") or "")
        cwd = history.folder(session_id)
        if cwd:
            title = history.title(session_id) or name or Path(cwd).name
            tab = Tab(session_id, cwd, title, history.messages(session_id))
        else:  # no transcript: a new tab that has not run yet, else a deleted session
            cwd = str(entry.get("cwd") or "")
            if not entry.get("fresh") or not Path(cwd).is_dir():
                return None
            tab = Tab(session_id, cwd, name or Path(cwd).name, fresh=True)
        if waiting := str(entry.get("unsaved_title") or ""):
            tab.title = tab.unsaved_title = waiting
        tab.model = self.model_of(session_id)
        return tab

    # models

    def _read_models(self) -> dict[str, str]:
        if self._models_file is None:
            return {}
        try:
            held = json.loads(self._models_file.read_text(encoding="utf-8"))
            return {str(k): str(v) for k, v in held.items()}
        except (OSError, ValueError, AttributeError):
            return {}

    def _choose(self, session_id: str, model: str) -> None:
        if model:
            self._chosen[session_id] = model
        else:
            self._chosen.pop(session_id, None)
        if self._models_file is not None:
            self._models_file.parent.mkdir(parents=True, exist_ok=True)
            self._models_file.write_text(json.dumps(self._chosen), encoding="utf-8")

    def model_of(self, session_id: str) -> str:
        return self._chosen.get(session_id, "")

    async def set_model(self, session_id: str, wanted: str) -> dict[str, Any] | None:
        """Chooses the model of a session, by a name Claude Code offers. A running worker
        changes now, any other when it starts. "default" ends the choice, and gives None."""
        offered = await self.driver.models()
        name = " ".join(wanted.lower().split())
        entry = None
        if name != "default":
            keys = ("value", "resolvedModel", "displayName")
            entry = next(
                (m for m in offered if name in [str(m.get(k, "")).lower() for k in keys]), None
            )
            if entry is None:
                names = ", ".join(f"{m['value']} ({m.get('displayName')})" for m in offered)
                raise HubError(f"There is no model {wanted!r}. Claude Code offers: {names}.")
            if not entry.get("supportsAutoMode"):  # workers run in auto mode
                raise HubError(
                    f"{entry.get('displayName')} does not support auto mode, which the "
                    "sessions run in. Pick another model."
                )
        value = str(entry["value"]) if entry else ""
        tab = self.tabs.get(session_id)
        if tab is None:
            self._choose(session_id, value)
            return entry
        async with tab.lock:  # a worker must not start with the old choice meanwhile
            if tab.connection is not None:
                try:
                    await tab.connection.set_model(value or None)
                except Exception as error:
                    raise HubError(f"The model was not changed: {error}") from error
            self._choose(session_id, value)
            tab.model, tab.model_used = value, ""
        await self._changed(tab)
        return entry

    # tabs

    def tab(self, tab_id: str) -> Tab:
        if tab_id not in self.tabs:
            raise HubError("That tab is not open.")
        return self.tabs[tab_id]

    async def open(self, session_id: str, title: str = "") -> Tab:
        """Loads a past conversation. It starts no Claude process."""
        tab = self.tabs.get(session_id)
        if tab is None:
            cwd = await asyncio.to_thread(history.folder, session_id)
            messages = await asyncio.to_thread(history.messages, session_id)
            if not cwd:
                raise HubError("No folder is known for that session.")
            tab = self.tabs.get(session_id) or Tab(
                session_id, cwd, title or Path(cwd).name, messages
            )
            tab.model = self.model_of(session_id)
            self.tabs[session_id] = tab
            self._keep_tabs()
        if tab.connection is None:
            tab.readonly = session_id in await self.driver.elsewhere()
        await self._emit({"type": "tab", "tab": tab.full()})
        return tab

    async def new(self, folder: str) -> Tab:
        path = Path(folder).expanduser()
        if not path.is_dir():
            raise HubError(f"{folder} is not a folder.")
        self._check_trust(path)
        tab = Tab(str(uuid.uuid4()), str(path.resolve()), path.resolve().name, fresh=True)
        self.tabs[tab.id] = tab
        self._keep_tabs()
        await self._emit({"type": "tab", "tab": tab.full()})
        return tab

    async def rename(self, session_id: str, title: str) -> str:
        """Renames a session, with its tab if it is open. Gives the title as saved."""
        title = " ".join(title.split())
        if not title or len(title) > TITLE_CHARS:
            raise HubError(f"A title needs 1 to {TITLE_CHARS} characters.")
        tab = self.tabs.get(session_id)
        try:
            await asyncio.to_thread(history.rename, session_id, title)
        except FileNotFoundError:
            if tab is None or not tab.fresh:
                raise HubError("There is no saved session with that id.") from None
            tab.unsaved_title = title  # saved when the first turn ends
        except ValueError:
            raise HubError("There is no saved session with that id.") from None
        else:
            if tab:
                tab.unsaved_title = ""
        if tab:
            tab.title = title
            self._keep_tabs()
            await self._changed(tab)
        return title

    async def _save_title(self, tab: Tab) -> None:
        """Saves a name that waits, and keeps a saved one where it is still seen."""
        try:
            if tab.unsaved_title:
                await asyncio.to_thread(history.rename, tab.id, tab.unsaved_title)
                tab.unsaved_title = ""
            else:
                await asyncio.to_thread(history.keep_title, tab.id)
        except (OSError, ValueError) as error:  # tried again when the next turn ends
            logger.warning("workspace: a title was not saved: {}", type(error).__name__)

    async def fork(self, tab_id: str) -> Tab:
        """Continues a copy of a session, for one that runs in another process."""
        source = self.tab(tab_id)
        self._check_trust(Path(source.cwd))
        tab = Tab(str(uuid.uuid4()), source.cwd, f"{source.title} (copy)", list(source.messages))
        tab.model = source.model
        self._choose(tab.id, tab.model)
        self.tabs[tab.id] = tab
        await self._connect(tab, resume=source.id, fork=True)
        self._keep_tabs()
        await self._emit({"type": "tab", "tab": tab.full()})
        return tab

    async def close(self, tab_id: str) -> None:
        tab = self.tab(tab_id)
        await self._disconnect(tab)
        del self.tabs[tab_id]
        self._keep_tabs()
        await self._emit({"type": "closed", "id": tab_id})

    async def delete(self, session_id: str, trash: Path) -> None:
        """Moves a session to the trash folder and closes its tab. A session at work is
        refused, here or in another process."""
        tab = self.tabs.get(session_id)
        if tab and (tab.busy or tab.asks or tab.tasks):
            raise HubError("That session is working or waits for you. Stop it first.")
        ours = tab is not None and tab.connection is not None
        if not ours and session_id in await self.driver.elsewhere():
            raise HubError("That session is open in another process. Close it there first.")
        if tab:
            await self._disconnect(tab)
        try:
            place = await asyncio.to_thread(history.trash, session_id, trash)
        except OSError as error:
            raise HubError(f"Not deleted: {type(error).__name__}: {error}") from error
        if place is None and tab is None:
            raise HubError("No session has that id.")
        self.tabs.pop(session_id, None)
        self._unrestored = [e for e in self._unrestored if e["id"] != session_id]
        self._keep_tabs()
        await self._emit({"type": "closed", "id": session_id})

    async def shutdown(self) -> None:
        for tab in list(self.tabs.values()):
            await self._disconnect(tab)

    # work

    async def send(self, tab_id: str, text: str, images: Images = ()) -> None:
        tab = self.tab(tab_id)
        if not text.strip():
            if not images:
                return
            text = ""
        async with tab.lock:
            if tab.connection is None:
                resume = None if tab.fresh else tab.id
                started = time.monotonic()
                elsewhere = await self.driver.elsewhere() if resume else set()
                if resume:
                    took = time.monotonic() - started
                    logger.info("worker: check for another process took {:.2f}s", took)
                if tab.id in elsewhere:
                    tab.readonly = True
                    await self._changed(tab)
                    raise HubError(
                        "This session is open in another process. Close it there, or "
                        "continue in a copy."
                    )
                self._check_trust(Path(tab.cwd))
                await self._warn_declined(tab)
                started = time.monotonic()
                await self._connect(tab, resume=resume)
                logger.info(
                    "worker: session {} in {:.2f}s",
                    "resumed" if resume else "started",
                    time.monotonic() - started,
                )
            assert tab.connection is not None
            note, tab.interrupted = (AFTER_STOP if tab.interrupted else ""), False
            message = {
                "id": str(uuid.uuid4()),
                "role": "user",
                "blocks": [{"type": "image"} | each for each in images]
                + ([{"type": "text", "text": note + text}] if note + text else []),
                "at": time.time(),
            }
            was_busy = tab.busy
            if was_busy:
                message["delivery"] = "queued"  # until Claude reads it
            tab.busy, tab.failed, tab.used = True, "", time.monotonic()
            tab.idle.clear()
            started = time.monotonic()
            tab.messages.append(message)
            try:
                await tab.connection.send(note + text, message["id"], images)
                logger.info("worker: message handed over in {:.2f}s", time.monotonic() - started)
            except Exception as error:
                tab.busy, tab.interrupted = was_busy, bool(note)
                tab.messages.remove(message)
                if not was_busy:
                    tab.idle.set()
                raise HubError(f"Not sent: {type(error).__name__}: {error}") from error
            await self._emit({"type": "message", "id": tab.id, "message": message})
            await self._changed(tab)

    async def interrupt(self, tab_id: str) -> None:
        """Stops the turn that runs now, and returns when it ended."""
        tab = self.tab(tab_id)
        if tab.connection is None or not tab.busy:
            return
        tab.interrupted = True
        self._refuse(tab, "The operator stopped the turn.")
        await tab.connection.interrupt()
        try:
            await asyncio.wait_for(tab.idle.wait(), STOP_SECONDS)
        except TimeoutError:
            raise HubError("The turn did not stop in time.") from None

    async def discard(self, tab_id: str, message_id: str) -> None:
        """Takes back a queued message, so that Claude never reads it."""
        tab = self.tab(tab_id)
        if tab.connection is None or not self._queued(tab, message_id) or not message_id:
            return
        try:
            cancelled = await tab.connection.cancel(message_id)
        except Exception as error:
            raise HubError(f"Not discarded: {type(error).__name__}.") from None
        waiting = self._queued(tab, message_id)  # it may have been read meanwhile
        if not cancelled or not waiting:
            raise HubError("Too late to discard: Claude has already taken that message in.")
        tab.messages.remove(waiting[0])
        await self._emit({"type": "discarded", "id": tab.id, "message_id": message_id})

    async def background(self, tab_id: str, tool_id: str = "") -> None:
        """Moves a running command or agent to the background, so that the turn goes on.
        With no tool_id, all that can be."""
        tab = self.tab(tab_id)
        wanted = [each for each in tab.foreground if tool_id in ("", each)]
        if tab.connection is None or not wanted:
            return  # it ended meanwhile
        try:
            moved = await tab.connection.background(tool_id)
        except Exception as error:
            raise HubError(f"Not moved to the background: {type(error).__name__}.") from None
        if not moved:
            raise HubError("Claude Code could not move that to the background.")
        tab.foreground = [each for each in tab.foreground if each not in wanted]
        await self._changed(tab)

    async def send_now(self, tab_id: str, message_id: str) -> None:
        """Has Claude read a queued message at once: the turn that runs is stopped, and
        Claude Code starts the next one with what waits."""
        tab = self.tab(tab_id)
        if tab.connection is None or not tab.busy or not self._queued(tab, message_id):
            return  # it was read meanwhile, and a stop would cut off the work on it
        self._refuse(tab, "The operator sent a message to be read now.")
        await tab.connection.interrupt()

    def _task(self, tab: Tab, task_id: str, kind: str, description: str) -> dict[str, Any]:
        """A background task for the GUI. Claude Code calls a monitor a shell, so the tool
        that started it tells them apart, and holds the command."""
        tool_id = tab.task_tools.get(task_id)
        used = next(
            (b for m in tab.messages for b in m["blocks"] if tool_id and b.get("id") == tool_id),
            None,
        )
        given = used.get("input") if used else None
        label = {"local_bash": "shell", "local_agent": "agent"}.get(kind, "task")
        return {
            "id": task_id,
            "type": kind,
            "kind": "monitor" if used and used.get("name") == "Monitor" else label,
            "description": description,
            "command": str(given.get("command") or "") if isinstance(given, dict) else "",
        }

    def _queued(self, tab: Tab, message_id: str = "") -> list[dict[str, Any]]:
        return [
            m for m in tab.messages if m.get("delivery") == "queued" and message_id in ("", m["id"])
        ]

    async def _delivered(self, tab: Tab, message: dict[str, Any], delivery: str) -> None:
        message["delivery"] = delivery
        if delivery == "read":  # it goes where Claude read it, as in the transcript
            tab.messages.remove(message)
            tab.messages.append(message)
        event = {"type": "delivery", "id": tab.id, "message_id": message["id"]}
        await self._emit(event | {"delivery": delivery})

    async def stop_all(self) -> None:
        busy = [tab.id for tab in self.tabs.values() if tab.busy]
        results = await asyncio.gather(*map(self.interrupt, busy), return_exceptions=True)
        failed = [result for result in results if isinstance(result, Exception)]
        if failed:
            raise HubError(f"{len(failed)} of {len(busy)} turns did not stop.")

    async def decide(
        self,
        tab_id: str,
        request_id: str,
        *,
        allow: bool,
        answers: dict[str, Any] | None = None,
    ) -> None:
        """The operator's click on a permission or question card."""
        tab = self.tab(tab_id)
        if request_id not in tab.asks:
            raise HubError("That request no longer waits.")
        request, future = tab.asks.pop(request_id)
        updated = None
        if allow and request["tool"] == QUESTION:
            updated = request["input"] | {"answers": answers or {}}
        if not future.done():
            future.set_result({"allow": allow, "input": updated, "message": ""})
        await self._emit({"type": "answered", "id": tab.id, "request_id": request_id})
        await self._changed(tab)

    # workers

    async def _warn_declined(self, tab: Tab) -> None:
        """A folder that is listed as not trusted opens, but Claude Code then ignores its
        saved permission rules, and asks about what they allowed. Said once for a folder."""
        if tab.cwd in self._told or not self._declined(Path(tab.cwd)):
            return
        self._told.add(tab.cwd)
        await self._emit(
            {
                "type": "error",
                "text": (
                    f"Claude Code lists {tab.cwd} as not trusted, so it ignores that project's "
                    "saved permission rules and asks about more. Run `claude` in that folder "
                    "once and accept the prompt."
                ),
            }
        )

    def _check_trust(self, folder: Path) -> None:
        # the SDK shows no trust dialog, so the app must not enter an untrusted folder
        if not self._trusted(folder):
            raise HubError(
                f"Claude Code does not trust {folder} yet. Run `claude` there once, accept "
                "the prompt, then try again."
            )

    async def _connect(self, tab: Tab, *, resume: str | None, fork: bool = False) -> None:
        async with self._opening:
            await self._make_room()

            async def on_event(event: Event) -> None:
                await self._event(tab, event)

            async def ask(tool: str, data: dict[str, Any]) -> dict[str, Any]:
                return await self._ask(tab, tool, data)

            opening = Opening(
                cwd=tab.cwd,
                session_id=tab.id,
                resume=resume,
                fork=fork,
                model=tab.model or None,
                tools=self.worker_tools(tab.id) if self.worker_tools else [],
            )
            tab.connection = await self.driver.open(opening, on_event, ask)
            tab.readonly = False
        self._remember(tab.id)

    async def _make_room(self) -> None:
        live = [tab for tab in self.tabs.values() if tab.connection is not None]
        if len(live) < self._max:
            return
        # closing a worker ends what runs in its background, so that one is not idle
        idle = [t for t in live if not (t.busy or t.asks or t.tasks or self._queued(t))]
        if not idle:
            raise HubError(f"{self._max} workers are busy. Stop one or wait.")
        oldest = min(idle, key=lambda tab: tab.used)
        await self._disconnect(oldest)
        await self._changed(oldest)

    async def _disconnect(self, tab: Tab) -> None:
        self._refuse(tab, "The workspace closed this session.")
        connection, tab.connection = tab.connection, None
        tab.busy, tab.draft = False, ""
        tab.tasks, tab.task_tools, tab.foreground = [], {}, []
        tab.idle.set()
        for message in self._queued(tab):
            await self._delivered(tab, message, "dropped")
        if connection is not None:
            await connection.close()
            await self._save_title(tab)  # the worker writes as it closes

    def _refuse(self, tab: Tab, why: str) -> None:
        for _, future in tab.asks.values():
            if not future.done():
                future.set_result({"allow": False, "input": None, "message": why})
        tab.asks.clear()

    async def _ask(self, tab: Tab, tool: str, data: dict[str, Any]) -> dict[str, Any]:
        request_id = str(uuid.uuid4())
        request = {"request_id": request_id, "tool": tool, "input": data}
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        tab.asks[request_id] = (request, future)
        await self._emit({"type": "ask", "id": tab.id, "request": request})
        await self._changed(tab)
        try:
            return await future
        finally:
            tab.asks.pop(request_id, None)

    async def _event(self, tab: Tab, event: Event) -> None:
        kind = event["type"]
        tab.used = time.monotonic()
        if kind == "delta":
            tab.draft += event["text"]
            await self._emit({"type": "delta", "id": tab.id, "text": event["text"]})
        elif kind == "assistant":
            message = {
                "id": event.get("id") or str(uuid.uuid4()),
                "role": "assistant",
                "blocks": event["blocks"],
                "at": time.time(),
            }
            tab.draft = ""
            tab.messages.append(message)
            await self._emit({"type": "message", "id": tab.id, "message": message})
        elif kind == "model":
            tab.model_used = event["model"]
        elif kind == "tool_result":
            history.attach(tab.messages, event["id"], event["text"], event["error"])
            await self._emit(event | {"id": tab.id, "tool_id": event["id"]})
            if event["id"] in tab.foreground:  # it ended, or went to the background
                tab.foreground = [each for each in tab.foreground if each != event["id"]]
                await self._changed(tab)
        elif kind == "tasks":
            since = {task["id"]: task["since"] for task in tab.tasks}
            tab.tasks = [
                self._task(tab, each["id"], each["type"], each["description"])
                | {"since": since.get(each["id"], time.time())}
                for each in event["tasks"]
            ]
            await self._changed(tab)
        elif kind == "task_started":
            tab.task_tools[event["id"]] = event["tool_id"]
            if event.get("foreground"):
                tab.foreground = [*tab.foreground, event["tool_id"]]
                await self._changed(tab)
            for task in tab.tasks:
                if task["id"] == event["id"]:  # the list came first: now its tool is known
                    task |= self._task(tab, task["id"], task["type"], task["description"])
                    await self._changed(tab)
        elif kind == "picked_up":
            for message in self._queued(tab, str(event["id"])):
                await self._delivered(tab, message, "read")
        elif kind == "turn_start":
            tab.busy = True
            tab.idle.clear()
            await self._changed(tab)
        elif kind == "turn_end":
            tab.busy, tab.draft, tab.fresh = False, "", False
            tab.foreground = []
            tab.failed = event["error"]
            await self._save_title(tab)
            if tab.id in self.tabs:
                self._keep_tabs()  # a new session has a transcript now
            tab.idle.set()
            await self._emit(
                {
                    "type": "turn_end",
                    "id": tab.id,
                    "error": event["error"],
                    "interrupted": event["interrupted"],
                    "answer": event.get("answer", ""),
                }
            )
            await self._changed(tab)  # a reply moves no view: the GUI marks its tab
        elif kind == "closed":
            self._refuse(tab, "The session ended.")
            was_busy = tab.busy
            tab.connection, tab.busy, tab.draft = None, False, ""
            tab.tasks, tab.task_tools, tab.foreground = [], {}, []
            tab.failed = event["error"] or "The session ended."
            tab.idle.set()
            for message in self._queued(tab):
                await self._delivered(tab, message, "dropped")
            if was_busy:
                await self._emit(
                    {"type": "turn_end", "id": tab.id, "error": tab.failed, "interrupted": False}
                )
            await self._changed(tab)
