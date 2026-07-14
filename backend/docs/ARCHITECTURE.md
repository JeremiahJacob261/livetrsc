# Architecture

## Runtime topology

Modal runs one class-based `SoroGPUService` per H100 container. `@modal.enter` loads all three artifacts from the read-only `/models` Volume, places NeMo models on CUDA, disables gradients, warms both ASR paths and both translation directions, and only then marks readiness true. The class uses one target input, at most two concurrent WebSocket inputs, a warm minimum of one container, one buffered container, a configurable maximum (10 by default), and a 1,200-second scale-down window.

Each accepted session owns bounded audio, ASR, translation, and outbound queues. A structured `asyncio.TaskGroup` supervises receiver, VAD, ASR, translation, sender, and heartbeat tasks. Blocking GPU calls run in a fixed worker executor behind per-model async locks. Cancellation waits for already-launched inference, preventing orphaned model calls.

## Audio and ASR

Audio is raw 16 kHz mono signed PCM16 little-endian. WebRTC VAD consumes 20 ms frames with configurable confirmation, pre-roll, 600 ms final silence, and a 15-second hard phrase boundary. VAD controls finalization without deleting the rolling phrase audio used by ASR.

Parakeet uses NeMo's chunked-limited-right-context configuration (80 ms chunk, 240 ms right, 5.6 s left) and greedy label-looping RNN-T decoding. NeMo's public batch-oriented path recomputes a bounded rolling window; the adapter intentionally reports `native_streaming = false` rather than claiming cache-aware session decoding.

SBPN Base is also honest buffered inference: a 5-second overlapping context, CTC greedy decoding, and an 800 ms default cadence. Language tags are removed while Yorùbá Unicode and diacritics are retained.

## Stability and translation

ASR hypotheses are normalized only for whitespace. Token longest-common-prefix tracking makes tokens stable after two unchanged hypotheses or the configured 700 ms stability interval. Revisions increase monotonically; stale partials are ignored and final segment IDs are guarded against duplication.

AfriNLLB runs through CTranslate2 on CUDA FP16 with `eng_Latn` and `yor_Latn`. Interim work uses beam 1, at most one replaceable request per session, at least four new stable tokens, and a 500 ms default throttle. Finals use beam 3, are never silently dropped, and reuse the ASR `segment_id`. At most two prior committed sentences and 256 source tokens are retained as bounded context.

## Failure model

Audio overflow sends `AUDIO_BACKPRESSURE` and closes with 1013. Replaceable outbound events are coalesced; finals, errors, draining, and completion events are protected. Fatal CUDA failures mark readiness false, expose sanitized errors, capture memory telemetry, and terminate the Modal container after notification. Disconnect cleanup closes adapters, drains in-memory audio, cancels siblings, releases the capacity slot, and never stores raw audio for resume.
