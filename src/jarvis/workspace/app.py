"""The workspace server: the built GUI and one WebSocket, on this computer only."""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger

from .. import settings, terminal
from ..calibration import QUIET_PEAK, RATE
from ..routes import LocalOnly
from . import attachments, history, images
from . import stt as recognition
from . import voice as voices
from .cliplog import ClipError, ClipLog
from .driver import SdkDriver
from .hub import Hub, HubError
from .orchestrator import MODEL, Orchestrator, SdkBrain
from .vocabulary import Vocabulary
from .voice import Voice, VoiceError

PORT = 7861
TOKEN_HEADER = "x-jarvis"
STATIC = Path(__file__).parent / "static"
AUTH_SECONDS = 5.0
TAKE_CHARS = 450_000  # of a take in base64: about 10 s of sound
CLIPS_SHOWN = 100
CLIPS_PRUNE_SECONDS = 3600.0
UNBUILT = "The GUI is not built. Run: cd ui && npm install && npm run build"
POLICY = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)


async def teach(vocabulary: Vocabulary, word: str, sound: str) -> dict[str, str]:
    """One take of a word: what is heard now, and with the word in the hint. The sound is
    16-bit mono at 16 kHz, in base64. It is kept nowhere."""
    word = vocabulary.check(word)
    try:
        if len(sound) > TAKE_CHARS:
            raise ValueError("long")
        clip = np.frombuffer(base64.b64decode(sound, validate=True), dtype=np.int16)
    except ValueError:
        raise HubError("The recording was too long or was not understood.") from None
    # not clip_problem: the browser's noise suppression makes true silence between words
    if clip.size < RATE // 4 or np.abs(clip.astype(np.int32)).max() < QUIET_PEAK:
        raise HubError("Nothing was heard. Check the microphone and say it again.")
    env = settings.environment()
    engine = voices.service("stt", env)
    audio = clip.astype(np.float32) / 32768
    heard = {}
    try:
        for name, hint in (("now", vocabulary.hint()), ("with_word", vocabulary.hint(word))):
            heard[name] = await asyncio.to_thread(recognition.hear, audio, engine, env, hint)
    except Exception as error:
        logger.exception("workspace: a take was not transcribed")
        raise HubError(f"Speech recognition failed: {type(error).__name__}: {error}") from None
    return heard


async def clips_command(hub: Hub, clips: ClipLog, data: dict[str, Any], reply: Any) -> None:
    """One request of the GUI about the audio log. Every one answers with the same id."""
    request = str(data.get("request") or "")
    answer: dict[str, Any] = {"type": "clips_done", "request": request}
    try:
        match data.get("type"):
            case "clips_list":
                limit = int(data.get("limit") or CLIPS_SHOWN)
                rows, total, used = await asyncio.to_thread(clips.list, limit)
                answer = {"type": "clips_listed", "request": request, "clips": rows}
                answer |= {"total": total, "bytes": used} | clips.status()
            case "clips_set":
                clips.set(data.get("on") is True, int(data["days"]))
                await hub.broadcast({"type": "clips_status"} | clips.status())
            case "clips_label":
                clips.label(str(data["id"]), str(data["label"]))
            case "clips_fix":
                text = data.get("text")
                clips.fix(str(data["id"]), None if text is None else str(text))
            case "clips_delete":
                clips.delete(str(data["id"]))
            case "clips_delete_all":
                await asyncio.to_thread(clips.delete_all)
            case "clips_audio":
                sound = await asyncio.to_thread(clips.audio, str(data["id"]))
                answer = {"type": "clips_sound", "request": request}
                answer["sound"] = base64.b64encode(sound).decode("ascii")
            case other:
                raise HubError(f"Unknown request: {other}")
    except (ClipError, OSError, KeyError, ValueError, TypeError) as error:
        if not isinstance(error, ClipError):
            logger.warning("workspace: a request of the audio log failed: {}", type(error).__name__)
            error = ClipError(f"That did not work: {type(error).__name__}.")
        answer = {"type": "clips_error", "request": request, "error": str(error)}
    await reply(answer)


async def command(hub: Hub, agent: Orchestrator, data: dict[str, Any], reply: Any) -> None:
    """One request of the GUI. Changes reach every browser through the hub."""
    match data.get("type"):
        case "list":
            rows = await asyncio.to_thread(
                history.recent, automated=bool(data.get("automated")), own=hub.own()
            )
            await reply({"type": "sessions", "key": data.get("key"), "sessions": rows})
        case "open":
            tab = await hub.open(str(data["id"]), str(data.get("title") or ""))
            await reply({"type": "focus", "id": tab.id, "show": True})
        case "new":
            tab = await hub.new(str(data["folder"]))
            await reply({"type": "focus", "id": tab.id, "show": True})
        case "fork":
            tab = await hub.fork(str(data["id"]))
            await reply({"type": "focus", "id": tab.id, "show": True})
        case "send":
            tab_id, text = str(data["id"]), str(data["text"])
            attached = images.parse(data.get("images"))
            if files := attachments.parse(data.get("files")):
                hub.tab(tab_id)  # nothing is saved for a tab that is gone
                if hub.attachments is None:
                    raise HubError("Not sent: this server cannot take files.")
                paths = await asyncio.to_thread(attachments.save, hub.attachments, files)
                await hub.send(tab_id, attachments.message(text, paths), attached)
            else:
                await hub.send(tab_id, text, attached)
            agent.typed(tab_id, text)
        case "agent":
            await agent.hear(str(data["text"]))
        case "background":
            await hub.background(str(data["id"]), str(data.get("tool_id") or ""))
        case "discard":
            await hub.discard(str(data["id"]), str(data["message_id"]))
        case "send_now":
            await hub.send_now(str(data["id"]), str(data["message_id"]))
        case "agent_decide":
            agent.decide(str(data["request_id"]), data.get("allow") is True)
        case "agent_bunch_start":
            await agent.start_bunch()
        case "agent_bunch_finish":
            await agent.finish_bunch()
        case "agent_bunch_discard":
            await agent.discard_bunch()
        case "agent_relay_cancel":
            await agent.drop_relay(str(data["id"]))
        case "agent_unmute":
            await agent.set_muted(False)
        case "interrupt":
            await hub.interrupt(str(data["id"]))
        case "stop_all":
            await hub.stop_all()
        case "decide":
            await hub.decide(
                str(data["id"]),
                str(data["request_id"]),
                allow=data.get("allow") is True,
                answers=data.get("answers"),
            )
        case "canvas_ready":
            await agent.boards.ready(reply)
        case "canvas_library":
            agent.boards.keep_library(list(data["items"]))
        case "canvas_open":
            await agent.boards.open(str(data["board"]))
        case "canvas_change":
            await agent.boards.change(
                str(data["board"]), list(data["elements"]), list(data.get("selected", [])), reply
            )
        case "canvas_result":
            agent.boards.result(str(data["request_id"]), data)
        case "canvas_gone":
            agent.boards.drop(reply)
        case "viewing":
            agent.pages.viewing(reply, data.get("tab"), data.get("view"))
        case "todo_added":
            agent.pages.answered(reply, data.get("request"), data.get("saved"))
        case "notes_sync":
            agent.notes.keep(reply, data.get("notes"))
        case "words_list" | "words_save" | "words_remove" | "words_take" as kind:
            request = str(data.get("request") or "")
            vocabulary = agent.vocabulary
            try:
                if kind == "words_take":
                    heard = await teach(vocabulary, str(data["word"]), str(data["sound"]))
                    await reply({"type": "words_heard", "request": request} | heard)
                    return
                if kind == "words_save":
                    vocabulary.save(str(data["word"]), [str(h) for h in data["heard"]])
                elif kind == "words_remove":
                    vocabulary.remove(str(data["word"]))
                listed = {"type": "words_listed", "words": vocabulary.entries}
                await reply(listed | {"request": request})
            except HubError as error:
                await reply({"type": "words_error", "request": request, "error": str(error)})
        case "table_save" | "table_cell" as kind:
            asked = {"id": str(data["id"]), "request": str(data["request"])}
            try:
                if kind == "table_save":
                    await agent.save_table(asked["id"], str(data["digest"]), list(data["edits"]))
                    await reply(asked | {"type": "table_saved"})
                else:
                    value = await agent.table_cell(
                        asked["id"], str(data["digest"]), int(data["row"]), int(data["column"])
                    )
                    await reply(asked | {"type": "table_value", "value": value})
            except HubError as error:  # said beside the table, where the changes still wait
                await reply(asked | {"type": "table_error", "error": str(error)})
        case "close":
            await hub.close(str(data["id"]))
        case other:
            raise HubError(f"Unknown request: {other}")


def create(
    hub: Hub, agent: Orchestrator, *, token: str, port: int, clips: ClipLog | None = None
) -> FastAPI:
    voice = Voice(hub, agent, clips)

    async def expire(log: ClipLog) -> None:
        while True:  # old clips go also while the log is off and nobody looks
            await asyncio.sleep(CLIPS_PRUNE_SECONDS)
            log.prune()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> Any:
        await hub.restore()  # the tabs of the last run, before a browser asks for them
        expiring = asyncio.create_task(expire(clips)) if clips is not None else None
        yield
        if expiring is not None:
            expiring.cancel()
        await voice.stop()
        await agent.close()
        await hub.shutdown()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly, port=port)

    @app.get("/")
    async def page() -> HTMLResponse:
        index = STATIC / "index.html"
        if not index.exists():
            return HTMLResponse(UNBUILT, status_code=503)
        html = index.read_text(encoding="utf-8").replace("{{TOKEN}}", token)
        return HTMLResponse(html, headers={"content-security-policy": POLICY})

    @app.post("/api/offer")
    async def offer(request: Request) -> Response:
        given = request.headers.get(TOKEN_HEADER, "")
        if not hmac.compare_digest(given.encode(), token.encode()):
            raise HTTPException(403, "voice: expected the page token")
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "voice: expected a JSON object")
        try:
            return JSONResponse(await voice.offer(body))
        except VoiceError as error:
            raise HTTPException(503, str(error)) from None

    app.mount("/assets", StaticFiles(directory=STATIC / "assets", check_dir=False))

    @app.websocket("/ws")
    async def socket(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            first = await asyncio.wait_for(websocket.receive_json(), AUTH_SECONDS)
            given = str(first.get("token", ""))
        except (TimeoutError, ValueError, AttributeError, WebSocketDisconnect):
            given = ""
        if not hmac.compare_digest(given.encode(), token.encode()):
            await websocket.close(code=1008)
            return
        writing = asyncio.Lock()

        async def reply(event: dict[str, Any]) -> None:
            async with writing:
                await websocket.send_text(json.dumps(event, default=str))

        async def run(data: dict[str, Any]) -> None:
            try:
                if clips is not None and str(data.get("type")).startswith("clips_"):
                    await clips_command(hub, clips, data, reply)
                else:
                    await command(hub, agent, data, reply)
            except HubError as error:
                await reply({"type": "error", "text": str(error)})
            except Exception as error:
                logger.exception("workspace: a request failed")
                await reply({"type": "error", "text": f"{type(error).__name__}: {error}"})

        # each request is its own task: a stop must not wait behind a slow request
        tasks: set[asyncio.Task[None]] = set()
        hub.listen(reply)
        try:
            tabs = [t.full() for t in hub.tabs.values()]
            state = {"log": agent.log, "busy": agent.busy, "muted": agent.muted}
            state["asks"], state["bunch"] = agent.asks, agent.bunch
            state["relays"] = agent.relays
            pad = agent.scratch.items
            await reply({"type": "snapshot", "tabs": tabs, "agent": state, "scratch": pad})
            if clips is not None:
                await reply({"type": "clips_status"} | clips.status())
            # a page tells an older server nothing it would not understand
            await reply({"type": "screen_wanted"})
            while True:
                data = await websocket.receive_json()
                if isinstance(data, dict):
                    task = asyncio.create_task(run(data))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            hub.drop(reply)
            agent.boards.drop(reply)
            agent.notes.drop(reply)
            agent.pages.drop(reply)

    return app


def serve() -> None:
    import uvicorn

    port = int(os.environ.get("JARVIS_WORKSPACE_PORT") or PORT)
    hub = Hub(
        SdkDriver(model=os.environ.get("JARVIS_WORKSPACE_MODEL") or None),
        trusted=terminal.trusted,
        declined=terminal.declined,
        own=settings.CONFIG_DIR / "workspace-sessions.json",
        models=settings.CONFIG_DIR / "workspace-models.json",
        open_tabs=settings.CONFIG_DIR / "workspace-tabs.json",
        attachments=settings.CONFIG_DIR / "attachments",
    )
    attachments.prune(settings.CONFIG_DIR / "attachments")
    model = os.environ.get("JARVIS_ORCHESTRATOR_MODEL") or MODEL

    async def brain(orchestrator: Orchestrator) -> SdkBrain:
        folder = settings.CONFIG_DIR / "orchestrator"
        return await SdkBrain.start(orchestrator, model=model, folder=folder)

    agent = Orchestrator(
        hub,
        brain,
        chat=settings.CONFIG_DIR / "workspace-chat.json",
        notify=settings.CONFIG_DIR / "workspace-notify.json",
        scratch=settings.CONFIG_DIR / "workspace-scratch.json",
        vocabulary=settings.CONFIG_DIR / "workspace-vocabulary.json",
    )
    clips = ClipLog(settings.CONFIG_DIR / "clips")
    app = create(hub, agent, token=settings.token(), port=port, clips=clips)
    print(f"Jarvis workspace: http://{settings.HOST}:{port}/")
    uvicorn.run(app, host=settings.HOST, port=port)
