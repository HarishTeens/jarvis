"""Hands-free voice: the browser's microphone to Whisper, the orchestrator's lines to Kokoro.
Both engines run on this computer. Turn detection is on the device too, so no model but the
orchestrator takes part."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.request_handler import (
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.workers.runner import WorkerRunner

from .. import engines, services, settings
from . import stt as recognition
from .hub import Hub
from .orchestrator import Orchestrator
from .speech import Speech

LOCAL = {"stt": ("whisper", "moonshine"), "tts": ("kokoro", "piper", "pocket")}
IDLE_SECONDS = 8 * 3600.0
PAUSE_SECONDS = 0.8  # a shorter silence never ends the operator's turn
INSTALL = "uv sync --extra whisper --extra kokoro"


class VoiceError(Exception):
    pass


def service(stage: str, env: Mapping[str, str]) -> settings.Service:
    """The speech service of a stage. Only engines on this computer: the saved choice if it
    is one, else Whisper or Kokoro. Audio never leaves the computer."""
    name = f"VOICE_RELAY_{stage.upper()}"
    chosen = env.get(name, "")
    own = chosen in LOCAL[stage]
    provider = chosen if own else LOCAL[stage][0]

    def field(suffix: str) -> str:
        return env.get(f"{name}_{suffix}", "") if own else ""

    return settings.Service(
        provider=provider,
        model=field("MODEL"),
        language=field("LANGUAGE") or ("en" if stage == "stt" and not own else ""),
        voice=field("VOICE") or ("" if stage == "stt" else engines.DEFAULTS[provider]),
    )


def check(env: Mapping[str, str]) -> None:
    """Raises VoiceError when an engine or its model is not on this computer."""
    for stage in LOCAL:
        provider = service(stage, env).provider
        if not engines.ready(provider, engines.variant(provider, env)):
            raise VoiceError(
                f"The {provider} engine or its model is missing. For the defaults run `{INSTALL}`; "
                "models download from the settings page of voice-relay."
            )


class Watcher(FrameProcessor):
    """Tells the speech queue and the GUI who talks, and logs the delay from the end of the
    operator's speech to the first sound of the reply."""

    def __init__(self, timing: Timing, show: Callable[[str], Awaitable[None]]) -> None:
        super().__init__()
        self.speech: Speech | None = None
        self._timing, self._show = timing, show

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        speech = self.speech
        if speech is not None:
            if isinstance(frame, UserStartedSpeakingFrame):
                speech.operator_started()
                await self._show("hearing")
            elif isinstance(frame, UserStoppedSpeakingFrame):
                speech.operator_stopped()
                await self._show("listening")
            elif isinstance(frame, BotStartedSpeakingFrame):
                speech.voice_started()
                self._timing.mark("reply started")
                await self._show("speaking")
            elif isinstance(frame, BotStoppedSpeakingFrame):
                speech.voice_stopped()
                await self._show("listening")
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            self._timing.speech_ended()
        await self.push_frame(frame, direction)


class Timing:
    def __init__(self) -> None:
        self._ended: float | None = None
        self._marked: set[str] = set()

    def speech_ended(self) -> None:
        self._ended, self._marked = time.monotonic(), set()

    def mark(self, what: str) -> None:
        if self._ended is not None and what not in self._marked:
            self._marked.add(what)
            logger.info("voice: {} {:.1f}s after speech end", what, time.monotonic() - self._ended)


class Voice:
    """One voice connection at a time; a new one replaces the old."""

    def __init__(self, hub: Hub, agent: Orchestrator) -> None:
        self._hub, self._agent = hub, agent
        self._requests = SmallWebRTCRequestHandler()
        self._session: asyncio.Task[None] | None = None

    async def offer(self, body: dict[str, Any]) -> dict[str, str] | None:
        env = settings.environment()
        await asyncio.to_thread(check, env)

        async def connected(connection: Any) -> None:
            await self.stop()
            self._session = asyncio.create_task(self._run(connection, env))

        request = SmallWebRTCRequest.from_dict(dict(body))
        return await self._requests.handle_web_request(request, connected)

    async def stop(self) -> None:
        session, self._session = self._session, None
        if session is not None and not session.done():
            session.cancel()
            await asyncio.gather(session, return_exceptions=True)

    async def _run(self, connection: Any, env: Mapping[str, str]) -> None:
        speech: Speech | None = None
        try:
            transport = SmallWebRTCTransport(
                webrtc_connection=connection,
                params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
            )
            stt = await asyncio.to_thread(recognition.create, service("stt", env), env)
            tts = await asyncio.to_thread(services.tts, service("tts", env), speed=1.0)
            context = LLMContext()
            user, _ = LLMContextAggregatorPair(context, user_params=services.turn(PAUSE_SECONDS))
            timing = Timing()

            async def show(activity: str) -> None:
                await self._hub.broadcast({"type": "voice", "activity": activity})

            watcher = Watcher(timing, show)
            pipeline = Pipeline([transport.input(), stt, user, watcher, tts, transport.output()])
            worker = PipelineWorker(
                pipeline, idle_timeout_secs=IDLE_SECONDS, enable_rtvi=False, params=PipelineParams()
            )

            async def speak(text: str) -> None:
                await worker.queue_frame(TTSSpeakFrame(text, append_to_context=False))

            speech = watcher.speech = Speech(speak, self._hub.focus)

            @user.event_handler("on_user_turn_stopped")
            async def _on_operator(aggregator: Any, strategy: Any, message: Any) -> None:
                context.set_messages([])  # the orchestrator holds the conversation
                text = (message.content or "").strip()
                if not text:
                    return
                timing.mark("transcript ready")
                if recognition.from_the_list(text):
                    logger.info("voice: dropped a piece of the word list")
                    return
                if speech is not None and speech.is_echo(text):
                    logger.info("voice: dropped an echo of the agent's own voice")
                    return
                await self._agent.hear(text)

            @transport.event_handler("on_client_connected")
            async def _on_here(transport: object, client: object) -> None:
                self._agent.voice = speech
                await show("listening")

            runner = WorkerRunner(handle_sigint=False)

            @transport.event_handler("on_client_disconnected")
            async def _on_gone(transport: object, client: object) -> None:
                await runner.cancel()

            await runner.add_workers(worker)
            await runner.run()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.exception("voice: the session failed")
            await self._hub.broadcast(
                {"type": "error", "text": f"Voice failed: {type(error).__name__}: {error}"}
            )
        finally:
            await self._hub.broadcast({"type": "voice", "activity": "off"})
            if speech is not None:
                speech.close()
                if self._agent.voice is speech:
                    self._agent.voice = None
            await connection.disconnect()
