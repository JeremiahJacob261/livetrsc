from __future__ import annotations

import asyncio
import json
import os
import signal
import time
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from ..asr.base import ASRAdapter, ASRResult
from ..asr.stability import PartialStabilityTracker, normalize_text
from ..audio.pcm import (
    SAMPLE_RATE,
    pcm16le_to_float32,
    pcm_duration_ms,
    split_vad_frames,
    validate_pcm_message,
)
from ..audio.ring_buffer import ByteRingBuffer
from ..audio.vad import VADSegmenter
from ..config import Settings
from ..errors import ErrorCode, SoroError
from ..lifespan import RuntimeState
from ..logging import get_logger
from ..protocol import StartMessage, parse_control
from ..security import hash_session_id
from ..translation.afrinllb import TranslationResult
from ..translation.context import TranslationContext
from .events import EventSequencer
from .queues import ASRJob, ASRQueue, OutboundQueue, TranslationJob, TranslationQueue


class ClientDisconnected(Exception):
    """Internal structured-concurrency signal for a closed client socket."""


class SessionAbort(Exception):
    """Internal TaskGroup cancellation signal; the public failure is stored on the session."""


@dataclass(frozen=True, slots=True)
class AudioFrame:
    data: bytes
    received_at: float


@dataclass(frozen=True, slots=True)
class AudioControl:
    kind: str


InboundItem = AudioFrame | AudioControl


class StreamingSession:
    """One bounded, supervised WebSocket inference pipeline."""

    def __init__(
        self,
        websocket: WebSocket,
        start: StartMessage,
        settings: Settings,
        runtime: RuntimeState,
    ) -> None:
        self.websocket = websocket
        self.start = start
        self.settings = settings
        self.runtime = runtime
        self.session_hash = hash_session_id(start.session_id)
        self.log = get_logger(
            component="streaming_session",
            session_id_hash=self.session_hash,
            source_language=start.source_lang,
        )
        self.asr: ASRAdapter = runtime.models.create_asr(start.source_lang)
        self.sequencer = EventSequencer(start.resume.last_event_id if start.resume else 0)
        self.audio_queue: asyncio.Queue[InboundItem] = asyncio.Queue(
            maxsize=settings.audio_queue_frames
        )
        self.asr_queue = ASRQueue(final_maxsize=4)
        self.translation_queue = TranslationQueue(settings.FINAL_TRANSLATION_QUEUE_SIZE)
        self.outbound = OutboundQueue(settings.OUTBOUND_QUEUE_SIZE)
        self.translation_context = TranslationContext(
            settings.TRANSLATION_CONTEXT_SENTENCES,
            settings.TRANSLATION_MAX_INPUT_TOKENS,
        )
        if start.resume:
            self.translation_context.seed(
                start.resume.last_committed_source,
                start.resume.last_committed_translation,
            )

        self._emit_lock = asyncio.Lock()
        self._state_lock = asyncio.Lock()
        self._started_at = time.monotonic()
        self._last_client_activity = self._started_at
        self._paused = False
        self._stop_requested = False
        self._pipeline_completed = asyncio.Event()
        self._flow_warning_sent = False
        self._heartbeat_warning_sent = False
        self._failure: SoroError | None = None
        self._disconnected = False
        self._fatal_cuda = False
        self._latest_translation_revision: dict[str, int] = {}
        self._final_source_segments: set[str] = set()
        self._final_translation_segments: set[str] = set()
        self._first_partial_recorded = False
        self._first_translation_recorded = False
        self._direction = f"{start.source_lang}_{start.target_lang}"

    async def run(self) -> None:
        self.runtime.active_sessions.add(self)
        self.runtime.metrics.active_sessions.inc()
        self.runtime.metrics.connection_attempts.inc()
        if self.start.resume is not None:
            self.runtime.metrics.reconnects.inc()
        self.log.info("session_started", resumed=self.start.resume is not None)

        try:
            try:
                async with asyncio.TaskGroup() as tasks:
                    tasks.create_task(self._guard(self._sender()), name="outbound-sender")
                    tasks.create_task(self._guard(self._receiver()), name="websocket-receiver")
                    tasks.create_task(self._guard(self._audio_processor()), name="vad-audio")
                    tasks.create_task(self._guard(self._asr_worker()), name="asr-inference")
                    tasks.create_task(
                        self._guard(self._translation_worker()), name="translation-inference"
                    )
                    tasks.create_task(self._guard(self._heartbeat()), name="heartbeat")

                    await self._emit(
                        {
                            "type": "session.ready",
                            "session_id": str(self.start.session_id),
                            "protocol_version": self.start.protocol_version,
                            "resumed": self.start.resume is not None,
                            "configuration": {
                                "source_lang": self.start.source_lang,
                                "target_lang": self.start.target_lang,
                                "sample_rate": SAMPLE_RATE,
                            },
                        }
                    )
                    if self.start.resume is not None:
                        await self._emit(
                            {
                                "type": "session.resumed",
                                "session_id": str(self.start.session_id),
                                "audio_recovery": "unacknowledged_audio_may_be_lost",
                            }
                        )
            except* SessionAbort:
                pass
        finally:
            await self._finish()

    async def _guard(self, coroutine: Coroutine[Any, Any, None]) -> None:
        try:
            await coroutine
        except asyncio.CancelledError:
            raise
        except ClientDisconnected as exc:
            self._disconnected = True
            raise SessionAbort from exc
        except SoroError as exc:
            self._failure = exc
            raise SessionAbort from exc
        except Exception as exc:
            current_task = asyncio.current_task()
            self.log.exception(
                "session_task_failed",
                task=current_task.get_name() if current_task else "unknown",
                exception_type=type(exc).__name__,
            )
            self._failure = self._classify_inference_error(exc)
            raise SessionAbort from exc

    async def _finish(self) -> None:
        try:
            if self._failure is not None and not self._disconnected:
                await self._send_error_direct(self._failure)
            if (
                not self._disconnected
                and self.websocket.application_state == WebSocketState.CONNECTED
            ):
                close_code = self._failure.close_code if self._failure else 1000
                await self.websocket.close(code=close_code)
        except (RuntimeError, WebSocketDisconnect):
            self._disconnected = True
        finally:
            self.asr.close()
            await self.asr_queue.close()
            await self.translation_queue.close()
            await self.outbound.close()
            while not self.audio_queue.empty():
                try:
                    self.audio_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            duration = time.monotonic() - self._started_at
            self.runtime.metrics.session_duration.observe(duration)
            self.runtime.metrics.active_sessions.dec()
            self.runtime.active_sessions.discard(self)
            self.log.info(
                "session_closed",
                duration_seconds=round(duration, 3),
                disconnected=self._disconnected,
                error_code=self._failure.code.value if self._failure else None,
            )
            if self._fatal_cuda and os.getenv("MODAL_CONTAINER_ID"):
                # CUDA may be poisoned after OOM/fatal launch errors. Exit after notifying
                # this client so Modal replaces the unhealthy container.
                asyncio.get_running_loop().call_later(0.2, os.kill, os.getpid(), signal.SIGTERM)

    async def _receiver(self) -> None:
        while not self._stop_requested:
            try:
                message = await self.websocket.receive()
            except WebSocketDisconnect as exc:
                raise ClientDisconnected from exc
            message_type = message.get("type")
            if message_type == "websocket.disconnect":
                raise ClientDisconnected
            self._last_client_activity = time.monotonic()

            data = message.get("bytes")
            if data is not None:
                await self._receive_audio(data)
                continue

            text = message.get("text")
            if text is None:
                continue
            if len(text.encode("utf-8")) > self.settings.MAX_JSON_MESSAGE_BYTES:
                raise SoroError(
                    ErrorCode.INVALID_START,
                    "The control message exceeds the configured size limit.",
                    close_code=1009,
                )
            try:
                payload = json.loads(text)
                control = parse_control(payload)
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                raise SoroError(
                    ErrorCode.INVALID_START,
                    "The control message is invalid.",
                    close_code=1008,
                    detail=type(exc).__name__,
                ) from exc

            if control.type == "ping":
                await self._emit({"type": "pong", "timestamp": control.timestamp})
            elif control.type == "client.context":
                # Client acknowledgement is advisory; event IDs remain server-authoritative.
                continue
            elif control.type == "pause":
                async with self._state_lock:
                    if not self._paused:
                        self._paused = True
                        await self.audio_queue.put(AudioControl("pause"))
            elif control.type == "resume":
                async with self._state_lock:
                    if self._paused:
                        self._paused = False
                        await self.audio_queue.put(AudioControl("resume"))
            elif control.type == "stop":
                self._stop_requested = True
                await self.audio_queue.put(AudioControl("stop"))
                return

    async def _receive_audio(self, data: bytes) -> None:
        if self._paused:
            await self._emit(
                {
                    "type": "flow_control",
                    "action": "audio_discarded_while_paused",
                    "buffered_ms": self.audio_queue.qsize() * 20,
                }
            )
            return
        validate_pcm_message(data, max_bytes=self.settings.MAX_BINARY_FRAME_BYTES)
        frames = split_vad_frames(data)
        if self.audio_queue.qsize() + len(frames) > self.audio_queue.maxsize:
            self.runtime.metrics.queue_overflows.labels(queue="audio").inc()
            raise SoroError(
                ErrorCode.AUDIO_BACKPRESSURE,
                "Audio arrived faster than this session could process it.",
                close_code=1013,
                retryable=True,
            )
        received_at = time.monotonic()
        for frame in frames:
            self.audio_queue.put_nowait(AudioFrame(frame, received_at))
        occupancy = self.audio_queue.qsize() / self.audio_queue.maxsize
        if occupancy >= 0.8 and not self._flow_warning_sent:
            self._flow_warning_sent = True
            await self._emit(
                {
                    "type": "flow_control",
                    "action": "slow_down",
                    "buffered_ms": self.audio_queue.qsize() * 20,
                }
            )

    async def _audio_processor(self) -> None:
        detector = self.runtime.vad_detector_factory(self.settings.VAD_MODE)
        vad = VADSegmenter(
            detector,
            speech_start_ms=self.settings.VAD_SPEECH_START_MS,
            final_silence_ms=self.settings.VAD_FINAL_SILENCE_MS,
            max_segment_seconds=self.settings.VAD_MAX_SEGMENT_SECONDS,
            min_speech_ms=self.settings.VAD_MIN_SPEECH_MS,
            preroll_ms=self.settings.VAD_PREROLL_MS,
        )
        capacity = int((self.settings.VAD_MAX_SEGMENT_SECONDS + 1) * SAMPLE_RATE * 2)
        phrase = ByteRingBuffer(capacity)
        segment_id: str | None = None
        segment_start_ms = 0
        audio_clock_ms = 0
        last_inference_ms = 0
        first_received_at = time.monotonic()
        minimum_first_ms = (
            round(
                (self.settings.ENGLISH_CHUNK_SECONDS + self.settings.ENGLISH_RIGHT_CONTEXT_SECONDS)
                * 1000
            )
            if self.start.source_lang == "en"
            else self.settings.YORUBA_INFERENCE_INTERVAL_MS
        )

        async def finalize_phrase(reason: str) -> None:
            nonlocal segment_id, last_inference_ms
            result = vad.finalize()
            if result.useful and segment_id and len(phrase):
                await self.asr_queue.put_final(
                    ASRJob(
                        phrase.bytes(),
                        segment_id,
                        segment_start_ms,
                        audio_clock_ms,
                        first_received_at,
                        True,
                    )
                )
            else:
                self.log.debug("speech_segment_discarded", reason=reason)
            phrase.clear()
            segment_id = None
            last_inference_ms = 0

        while True:
            item = await self.audio_queue.get()
            if self._flow_warning_sent and self.audio_queue.qsize() < self.audio_queue.maxsize / 2:
                self._flow_warning_sent = False
            if isinstance(item, AudioControl):
                if item.kind == "pause":
                    await finalize_phrase("pause")
                    await self._emit({"type": "session.paused"})
                    continue
                if item.kind == "resume":
                    vad.reset()
                    phrase.clear()
                    await self._emit({"type": "session.resumed", "reason": "client_resume"})
                    continue
                if item.kind == "stop":
                    await finalize_phrase("client_stop")
                    await self.asr_queue.close()
                    return
                continue

            audio_clock_ms += 20
            result = vad.process(item.data)
            if result.speech_started:
                segment_id = f"segment-{uuid4().hex[:16]}"
                segment_start_ms = max(0, audio_clock_ms - len(result.frames) * 20)
                first_received_at = item.received_at
            for frame in result.frames:
                phrase.append(frame)

            phrase_ms = pcm_duration_ms(phrase.bytes()) if len(phrase) else 0
            if (
                vad.active
                and segment_id
                and phrase_ms >= minimum_first_ms
                and phrase_ms - last_inference_ms >= self.asr.inference_interval_ms
            ):
                await self.asr_queue.put_partial(
                    ASRJob(
                        phrase.bytes(),
                        segment_id,
                        segment_start_ms,
                        audio_clock_ms,
                        first_received_at,
                        False,
                    )
                )
                last_inference_ms = phrase_ms

            if result.phrase_ended:
                if result.useful and segment_id and len(phrase):
                    await self.asr_queue.put_final(
                        ASRJob(
                            phrase.bytes(),
                            segment_id,
                            segment_start_ms,
                            audio_clock_ms,
                            first_received_at,
                            True,
                        )
                    )
                phrase.clear()
                segment_id = None
                last_inference_ms = 0

    async def _asr_worker(self) -> None:
        trackers: dict[str, PartialStabilityTracker] = {}
        last_translation_tokens: dict[str, int] = {}
        last_translation_at: dict[str, float] = {}
        while (job := await self.asr_queue.get()) is not None:
            tracker = trackers.setdefault(
                job.segment_id, PartialStabilityTracker(self.settings.STABILITY_MS)
            )
            audio = pcm16le_to_float32(job.audio)
            job_final = job.final

            def infer_asr(
                audio_snapshot: Any = audio, final_snapshot: bool = job_final
            ) -> ASRResult:
                return self.asr.infer(audio_snapshot, final=final_snapshot)

            try:
                result, queue_ms = await self.runtime.inference.call(
                    self.runtime.inference.asr_locks[self.start.source_lang],
                    infer_asr,
                    timeout_seconds=self.settings.INFERENCE_TIMEOUT_SECONDS,
                )
            except TimeoutError as exc:
                raise SoroError(
                    ErrorCode.MODEL_TIMEOUT,
                    "Speech recognition timed out.",
                    retryable=True,
                ) from exc
            except Exception as exc:
                raise self._classify_inference_error(exc) from exc

            self._record_asr_metrics(result, queue_ms)
            if job.final:
                final_text = normalize_text(tracker.finalize(result.text))
                if final_text and job.segment_id not in self._final_source_segments:
                    self._final_source_segments.add(job.segment_id)
                    await self._emit(
                        {
                            "type": "asr.final",
                            "segment_id": job.segment_id,
                            "text": final_text,
                            "start_ms": job.start_ms,
                            "end_ms": job.end_ms,
                        }
                    )
                    self.runtime.metrics.asr_finals.labels(language=self.start.source_lang).inc()
                    await self.translation_queue.put_final(
                        TranslationJob(
                            final_text,
                            self.start.source_lang,
                            self.start.target_lang,
                            job.segment_id,
                            tracker.revision,
                            True,
                            source_text=final_text,
                            received_at=job.received_at,
                        )
                    )
                trackers.pop(job.segment_id, None)
                last_translation_tokens.pop(job.segment_id, None)
                last_translation_at.pop(job.segment_id, None)
                self.asr.reset_phrase()
                await self._emit_metrics(result, queue_ms, 0.0, job.received_at)
                continue

            update = tracker.update(result.text)
            if update is None or not update.text:
                continue
            await self._emit(
                {
                    "type": "asr.partial",
                    "revision": update.revision,
                    "text": update.text,
                    "stable_text": update.stable_text,
                    "latency_ms": round((time.monotonic() - job.received_at) * 1000),
                }
            )
            self.runtime.metrics.asr_partials.labels(language=self.start.source_lang).inc()
            if not self._first_partial_recorded:
                self._first_partial_recorded = True
                self.runtime.metrics.time_to_first_partial.observe(
                    time.monotonic() - self._started_at
                )

            stable_count = len(update.stable_text.split())
            previous_count = last_translation_tokens.get(job.segment_id, 0)
            now = time.monotonic()
            elapsed_ms = (now - last_translation_at.get(job.segment_id, 0.0)) * 1000
            if (
                update.stable_text
                and stable_count - previous_count >= self.settings.TRANSLATION_MIN_NEW_TOKENS
                and elapsed_ms >= self.settings.TRANSLATION_MIN_INTERVAL_MS
            ):
                self._latest_translation_revision[job.segment_id] = update.revision
                await self.translation_queue.put_interim(
                    TranslationJob(
                        update.stable_text,
                        self.start.source_lang,
                        self.start.target_lang,
                        job.segment_id,
                        update.revision,
                        False,
                        received_at=job.received_at,
                    )
                )
                last_translation_tokens[job.segment_id] = stable_count
                last_translation_at[job.segment_id] = now
            await self._emit_metrics(result, queue_ms, 0.0, job.received_at)

        await self.translation_queue.close()

    async def _translation_worker(self) -> None:
        while (job := await self.translation_queue.get()) is not None:
            translation_job: TranslationJob = job
            context = self.translation_context.bounded_source_context(job.text)
            attempts = 2 if job.final else 1
            translated = None
            queue_ms = 0.0
            for attempt in range(attempts):
                try:

                    def infer_translation(
                        job_snapshot: TranslationJob = translation_job,
                        context_snapshot: tuple[str, ...] = context,
                    ) -> TranslationResult:
                        return self.runtime.models.translator.translate(
                            job_snapshot.text,
                            job_snapshot.source_lang,
                            job_snapshot.target_lang,
                            beam_size=3 if job_snapshot.final else 1,
                            context=context_snapshot,
                        )

                    translated, queue_ms = await self.runtime.inference.call(
                        self.runtime.inference.translation_lock,
                        infer_translation,
                        timeout_seconds=self.settings.INFERENCE_TIMEOUT_SECONDS,
                    )
                    break
                except TimeoutError:
                    if attempt + 1 >= attempts:
                        await self._emit_translation_error(ErrorCode.MODEL_TIMEOUT)
                except Exception as exc:
                    if self._is_cuda_fatal(exc):
                        raise self._classify_inference_error(exc) from exc
                    if attempt + 1 >= attempts:
                        await self._emit_translation_error(ErrorCode.TRANSLATION_FAILED)
            if translated is None:
                continue

            self.runtime.metrics.translation_latency.labels(
                direction=self._direction, final=str(job.final).lower()
            ).observe(translated.inference_ms / 1000)
            if job.final:
                if job.segment_id in self._final_translation_segments:
                    continue
                self._final_translation_segments.add(job.segment_id)
                await self._emit(
                    {
                        "type": "translation.final",
                        "segment_id": job.segment_id,
                        "text": translated.text,
                    }
                )
                self.translation_context.commit(job.source_text, translated.text)
                self.runtime.metrics.translation_finals.labels(direction=self._direction).inc()
            else:
                if self._latest_translation_revision.get(job.segment_id) != job.revision:
                    continue
                await self._emit(
                    {
                        "type": "translation.partial",
                        "revision": job.revision,
                        "source_segment_id": job.segment_id,
                        "text": translated.text,
                    }
                )
                self.runtime.metrics.translation_partials.labels(direction=self._direction).inc()
            if not self._first_translation_recorded:
                self._first_translation_recorded = True
                self.runtime.metrics.time_to_first_translation.observe(
                    time.monotonic() - self._started_at
                )
            await self._emit_metrics(None, queue_ms, translated.inference_ms, job.received_at)

        await self._emit(
            {
                "type": "session.completed",
                "session_id": str(self.start.session_id),
                "reason": "client_stop",
            }
        )
        self._pipeline_completed.set()
        await self.outbound.close()

    async def _sender(self) -> None:
        while (event := await self.outbound.get()) is not None:
            try:
                await self.websocket.send_json(event)
            except (RuntimeError, WebSocketDisconnect) as exc:
                raise ClientDisconnected from exc

    async def _heartbeat(self) -> None:
        while not self._pipeline_completed.is_set():
            await asyncio.sleep(self.settings.HEARTBEAT_INTERVAL_SECONDS)
            if self._pipeline_completed.is_set():
                return
            now = time.monotonic()
            session_age = now - self._started_at
            inactivity = now - self._last_client_activity
            if session_age >= self.settings.MAX_SESSION_SECONDS:
                raise SoroError(
                    ErrorCode.SESSION_TIMEOUT,
                    "The maximum session duration was reached.",
                    close_code=1000,
                )
            if inactivity >= self.settings.HEARTBEAT_TIMEOUT_SECONDS:
                raise SoroError(
                    ErrorCode.HEARTBEAT_TIMEOUT,
                    "The client heartbeat timed out.",
                    close_code=1001,
                    retryable=True,
                )
            if (
                inactivity >= self.settings.CLIENT_INACTIVITY_WARNING_SECONDS
                and not self._heartbeat_warning_sent
            ):
                self._heartbeat_warning_sent = True
                await self._emit(
                    {"type": "flow_control", "action": "heartbeat_required", "buffered_ms": 0}
                )
            elif inactivity < self.settings.CLIENT_INACTIVITY_WARNING_SECONDS:
                self._heartbeat_warning_sent = False
            await self._emit(
                {"type": "pong", "timestamp": int(time.time() * 1000), "heartbeat": True}
            )

    async def _emit(self, event: dict[str, Any]) -> None:
        async with self._emit_lock:
            sequenced = await self.sequencer.assign(event)
            queued = await self.outbound.put(sequenced)
            if not queued and event.get("type") not in {"metrics", "flow_control"}:
                self.runtime.metrics.queue_overflows.labels(queue="outbound").inc()

    async def _send_error_direct(self, error: SoroError) -> None:
        try:
            event = await self.sequencer.assign(error.as_event(0))
            await self.websocket.send_json(event)
        except (RuntimeError, WebSocketDisconnect):
            self._disconnected = True

    async def _emit_translation_error(self, code: ErrorCode) -> None:
        self.runtime.metrics.model_failures.labels(model="translation", code=code.value).inc()
        await self._emit(
            {
                "type": "error",
                "code": code.value,
                "message": "Translation is temporarily unavailable; the source transcript is preserved.",
                "retryable": True,
            }
        )

    def _record_asr_metrics(self, result: ASRResult, queue_ms: float) -> None:
        self.runtime.metrics.asr_latency.labels(language=self.start.source_lang).observe(
            result.inference_ms / 1000
        )
        if result.audio_seconds > 0:
            self.runtime.metrics.real_time_factor.labels(language=self.start.source_lang).observe(
                (result.inference_ms / 1000) / result.audio_seconds
            )
        self.log.debug(
            "asr_inference_completed",
            queue_ms=round(queue_ms, 3),
            asr_ms=round(result.inference_ms, 3),
            audio_seconds=round(result.audio_seconds, 3),
            real_time_factor=round((result.inference_ms / 1000) / result.audio_seconds, 4)
            if result.audio_seconds
            else None,
        )

    async def _emit_metrics(
        self,
        asr_result: ASRResult | None,
        queue_ms: float,
        mt_ms: float,
        received_at: float,
    ) -> None:
        now = time.monotonic()
        total_ms = max(0.0, (now - received_at) * 1000) if received_at else 0.0
        if received_at:
            self.runtime.metrics.end_to_end_latency.observe(total_ms / 1000)
        await self._emit(
            {
                "type": "metrics",
                "network_ms": None,
                "queue_ms": round(queue_ms, 2),
                "asr_ms": round(asr_result.inference_ms, 2) if asr_result else 0.0,
                "mt_ms": round(mt_ms, 2),
                "total_ms": round(total_ms, 2),
                "audio_lag_ms": round(total_ms, 2),
                "real_time_factor": round(
                    (asr_result.inference_ms / 1000) / asr_result.audio_seconds, 4
                )
                if asr_result and asr_result.audio_seconds
                else None,
            }
        )

    def _classify_inference_error(self, error: Exception) -> SoroError:
        if self._is_cuda_fatal(error):
            self._fatal_cuda = True
            self.runtime.accepting = False
            self.runtime.models.ready = False
            self.runtime.metrics.model_failures.labels(
                model="gpu", code=ErrorCode.CUDA_OUT_OF_MEMORY.value
            ).inc()
            gpu_memory: dict[str, float] = getattr(self.runtime.models, "gpu_memory", lambda: {})()
            self.log.error(
                "fatal_cuda_error",
                exception_type=type(error).__name__,
                gpu_memory=gpu_memory,
            )
            return SoroError(
                ErrorCode.CUDA_OUT_OF_MEMORY,
                "The GPU worker became unhealthy. Please reconnect.",
                close_code=1011,
                retryable=True,
            )
        self.runtime.metrics.model_failures.labels(
            model="asr", code=ErrorCode.MODEL_INFERENCE_FAILED.value
        ).inc()
        return SoroError(
            ErrorCode.MODEL_INFERENCE_FAILED,
            "Speech recognition failed. Please reconnect and try again.",
            close_code=1011,
            retryable=True,
            detail=type(error).__name__,
        )

    @staticmethod
    def _is_cuda_fatal(error: Exception) -> bool:
        name = type(error).__name__.lower()
        message = str(error).lower()
        return "outofmemory" in name or (
            "cuda" in message
            and (
                "out of memory" in message
                or "illegal memory" in message
                or "launch failure" in message
            )
        )

    async def notify_draining(self) -> None:
        if self._pipeline_completed.is_set():
            return
        try:
            await self._emit(
                {
                    "type": "server.draining",
                    "message": "This worker is shutting down. Reconnect to continue.",
                }
            )
        except (SoroError, RuntimeError):
            return
