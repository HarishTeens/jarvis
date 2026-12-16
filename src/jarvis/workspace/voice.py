"""Hands-free voice: the browser's microphone to Whisper, the orchestrator's lines to Kokoro.
Both engines run on this computer. Turn detection is on the device too, so no model but the
orchestrator takes part."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import numpy as np
from loguru import logger
from pipecat.audio.turn.base_turn_analyzer import EndOfTurnState
from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InterruptionFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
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
from . import dictation, muting, noise, speaker
from . import stt as recognition
from .captions import Captions
from .cliplog import ClipLog, Recorder
from .hub import Hub
from .orchestrator import Orchestrator
from .speech import Speech

LOCAL = {"stt": ("whisper", "moonshine"), "tts": ("kokoro", "piper", "pocket")}
IDLE_SECONDS = 8 * 3600.0
PAUSE_SECONDS = 0.8  # a shorter silence never ends the operator's turn
# after that pause, this much more silence ends a turn the model took for unfinished
FALLBACK_SECONDS = 1.5
INSTALL = "uv sync --extra whisper --extra kokoro"


class VoiceError(Exception):
    pass


def service(stage: str, env: Mapping[str, str]) -> settings.Service:
    """The speech service of a stage. Only engines on this computer: the saved choice if it
    is one, else Whisper or Kokoro. Audio never leaves the computer."""
    name = f"JARVIS_{stage.upper()}"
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
                "models download from the settings page of jarvis."
            )


class LoggedTurn(LocalSmartTurnAnalyzerV3):
    """Smart-turn, with each decision on whether the operator is done in the log."""

    def append_audio(self, buffer: bytes, is_speech: bool) -> EndOfTurnState:
        state = super().append_audio(buffer, is_speech)
        if state == EndOfTurnState.COMPLETE:
            logger.info(
                "voice: end of turn by the fallback, after {}s more silence", self.params.stop_secs
            )
        return state

    def _process_speech_segment(self, audio_buffer: Any) -> Any:
        state, result = super()._process_speech_segment(audio_buffer)
        if result is not None:
            logger.info(
                "voice: end-of-turn model says {} (probability {:.2f}, took {:.2f}s)",
                "finished" if result.is_complete else "unfinished",
                result.probability,
                result.e2e_processing_time_ms / 1000,
            )
        return state, result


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
                self._timing.audio_started(speech.answering)
                await self._show("speaking")
            elif isinstance(frame, BotStoppedSpeakingFrame):
                speech.voice_stopped()
                await self._show("listening")
        if speech is not None and isinstance(frame, VADUserStartedSpeakingFrame):
            speech.speech_began(frame.start_secs)
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            self._timing.speech_ended(frame.stop_secs)
        await self.push_frame(frame, direction)


class Timing:
    def __init__(self) -> None:
        self._ended: float | None = None
        self._marked: set[str] = set()
        self._asked: float | None = None

    def speech_ended(self, silence: float) -> None:
        """Called once `silence` seconds have passed since the operator stopped talking."""
        self._ended, self._marked = time.monotonic() - silence, set()

    def line_sent(self) -> None:
        self._asked = time.monotonic()

    def audio_started(self, answering: bool) -> None:
        """Only audio that answers the operator is a reply: news of a session can come much
        later, with no new speech before it."""
        asked, self._asked = self._asked, None
        if asked is not None:
            took = time.monotonic() - asked
            kind = "reply" if answering else "session update"
            logger.info(
                "voice: audio started {:.2f}s after the voice engine got the line ({})", took, kind
            )
        if answering:
            self.mark("reply started")

    def mark(self, what: str) -> None:
        if self._ended is not None and what not in self._marked:
            self._marked.add(what)
            logger.info("voice: {} {:.1f}s after speech end", what, time.monotonic() - self._ended)


async def deliver(
    agent: Orchestrator,
    speech: Speech | None,
    recorder: Recorder | None,
    timing: Timing,
    text: str,
    began: float,
) -> None:
    """What voice heard in one turn goes to the orchestrator, unless it is not the operator's
    request. The audio log, when it is on, learns which of the two happened."""
    if not text:
        return
    timing.mark("transcript ready")
    clips = recorder.take(text) if recorder is not None else []

    def ignore(reason: str) -> None:
        if recorder is not None:
            recorder.dropped(clips, reason)

    words = agent.vocabulary
    if recognition.from_the_list(text, words.hint()):
        logger.info("voice: dropped a piece of the word list")
        ignore("a piece of the word list")
        return
    if recognition.lone_thanks(text):
        logger.info("voice: dropped a lone thank you")
        ignore("a lone thank you")
        return
    if speech is not None and (echo := speech.echo(text, began)):
        logger.info("voice: dropped an echo of the agent's own voice: {}", echo)
        ignore("an echo of Jarvis's own voice")
        return
    if agent.muted:
        own = speech is not None and speech.just_said("unmute", began)
        if muting.asks_to_unmute(text, muted=True) and not own:
            await agent.set_muted(False)
            ignore("the request to unmute")
        else:  # not logged and not sent: the operator is not talking to Jarvis
            ignore("Jarvis was muted")
        return
    if muting.asks_to_mute(text):
        await agent.set_muted(True)
        ignore("the request to mute")
        return
    if muting.asks_to_unmute(text, muted=False):
        ignore("a request to unmute, and Jarvis was not muted")
        return
    text, corrected = words.correct(text)
    if corrected:
        logger.info("voice: {} of your corrections applied", corrected)
    # signs for "slash" and "dash", digits for numbers, and the ticket format
    text = dictation.written(text, [e["word"] for e in words.entries])
    held = agent.collecting
    await agent.hear(text)
    if speech is not None and not held and not agent.collecting:
        speech.acknowledge(text)  # "okay, checking", before the model has thought
    if recorder is not None:
        recorder.shown(clips, text)


class Voice:
    """One voice connection at a time; a new one replaces the old."""

    def __init__(self, hub: Hub, agent: Orchestrator, clips: ClipLog | None = None) -> None:
        self._hub, self._agent, self._clips = hub, agent, clips
        self._telling: set[asyncio.Task[None]] = set()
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

    def _clips_changed(self) -> None:
        task = asyncio.create_task(self._hub.broadcast({"type": "clips_changed"}))
        self._telling.add(task)
        task.add_done_callback(self._telling.discard)

    async def stop(self) -> None:
        session, self._session = self._session, None
        if session is not None and not session.done():
            session.cancel()
            await asyncio.gather(session, return_exceptions=True)

    async def _run(self, connection: Any, env: Mapping[str, str]) -> None:
        speech: Speech | None = None
        recorder: Recorder | None = None
        captions: Captions | None = None
        try:
            transport = SmallWebRTCTransport(
                webrtc_connection=connection,
                params=TransportParams(
                    audio_in_enabled=True,
                    audio_out_enabled=True,
                    audio_in_filter=noise.live(settings.CONFIG_DIR),
                ),
            )
            words = self._agent.vocabulary
            stt = await asyncio.to_thread(recognition.create, service("stt", env), env, words.hint)
            matcher = await asyncio.to_thread(speaker.load, settings.CONFIG_DIR / "speaker")
            if matcher is not None:  # a test: it logs how well each voice matches
                stt = speaker.watched(stt, matcher)
            if self._clips is not None:  # it saves nothing while the audio log is off
                recorder = Recorder(self._clips, self._clips_changed)
                stt = recorder.tap(stt)
            if env.get("JARVIS_WORKSPACE_CAPTIONS") != "off" and recognition.use_mlx(env):

                def live_words(sound: np.ndarray) -> str:
                    hint = words.hint()
                    heard = recognition.transcribe(sound, False, hint)
                    junk = recognition.lone_thanks(heard) or recognition.from_the_list(heard, hint)
                    return "" if junk else heard

                async def caption(text: str) -> None:
                    await self._hub.broadcast({"type": "caption", "text": text})

                def captioning() -> bool:
                    return not self._agent.muted and not (speech and speech.sounding())

                captions = Captions(caption, live_words, captioning)
                stt = captions.tap(stt)
            tts = await asyncio.to_thread(services.tts, service("tts", env), speed=1.0)
            context = LLMContext()
            analyzer = LoggedTurn(params=SmartTurnParams(stop_secs=FALLBACK_SECONDS))
            hearing = noise.Settings.load(settings.CONFIG_DIR)
            turns = services.turn(PAUSE_SECONDS, analyzer, hearing.confidence, hearing.min_volume)
            user, _ = LLMContextAggregatorPair(context, user_params=turns)
            timing = Timing()

            async def show(activity: str) -> None:
                await self._hub.broadcast({"type": "voice", "activity": activity})

            watcher = Watcher(timing, show)
            pipeline = Pipeline([transport.input(), stt, user, watcher, tts, transport.output()])
            worker = PipelineWorker(
                pipeline, idle_timeout_secs=IDLE_SECONDS, enable_rtvi=False, params=PipelineParams()
            )

            async def speak(text: str) -> None:
                timing.line_sent()
                await worker.queue_frame(TTSSpeakFrame(text, append_to_context=False))

            speech = watcher.speech = Speech(speak, self._hub.focus)
            speech.acknowledges = env.get("JARVIS_WORKSPACE_ACK") != "off"

            async def cut() -> None:
                await watcher.push_frame(InterruptionFrame())  # the voice and the speaker only

            speech.cut = cut

            def interruptible(on: bool) -> None:
                for strategy in turns.user_turn_strategies.start:
                    strategy._enable_interruptions = on  # pipecat has no public switch

            speech.interruptible = interruptible

            @user.event_handler("on_user_turn_stopped")
            async def _on_operator(aggregator: Any, strategy: Any, message: Any) -> None:
                context.set_messages([])  # the orchestrator holds the conversation
                text = (message.content or "").strip()
                began = speech.take_onset() if speech is not None else 0.0
                try:
                    await deliver(self._agent, speech, recorder, timing, text, began)
                finally:
                    if captions is not None:  # the message is on the screen, or it was nothing
                        await captions.reset()

            @transport.event_handler("on_client_connected")
            async def _on_here(transport: object, client: object) -> None:
                speech.mic(self._agent.muted)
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
            if recorder is not None:
                recorder.close()
            if captions is not None:
                await captions.close()
            await self._hub.broadcast({"type": "voice", "activity": "off"})
            if speech is not None:
                speech.close()
                if self._agent.voice is speech:
                    self._agent.voice = None
            await connection.disconnect()
