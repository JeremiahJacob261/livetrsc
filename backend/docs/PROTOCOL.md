# Streaming protocol v1

Endpoint: `wss://<modal-domain>/v1/stream`. The first message must arrive within five seconds and be JSON. All later audio is binary; base64 audio is rejected. Every server event carries a session-scoped monotonically increasing `event_id`.

## Start and controls

```json
{"type":"start","protocol_version":1,"session_id":"UUID","source_lang":"en","target_lang":"yo","sample_rate":16000,"encoding":"pcm_s16le","resume":{"last_event_id":22,"last_committed_source":"bounded text","last_committed_translation":"bounded text"}}
```

`resume` is optional. Valid controls are `pause`, `resume`, `stop`, `{"type":"ping","timestamp":123}`, and `{"type":"client.context","last_event_id":18}`. Pause/resume are acknowledged with `session.paused`/`session.resumed`; ping receives `pong` with the same timestamp.

The ready response contains `session_id`, protocol version, resumed state, event ID, and effective language/sample-rate configuration. A resumed session starts numbering after the supplied event ID, seeds bounded translation context, resets acoustic state, and explicitly reports that unacknowledged audio may have been lost.

## Transcript events

```json
{"type":"asr.partial","event_id":14,"revision":7,"text":"replaceable hypothesis","stable_text":"stable prefix","latency_ms":365}
{"type":"asr.final","event_id":15,"segment_id":"segment-id","text":"committed text","start_ms":3200,"end_ms":6800}
{"type":"translation.partial","event_id":16,"revision":7,"source_segment_id":"segment-id","text":"replaceable translation"}
{"type":"translation.final","event_id":17,"segment_id":"segment-id","text":"committed translation"}
```

Replace a partial when a higher revision arrives; never append every partial. Finals are chronological and idempotent. `translation.final.segment_id` is the same logical ID as its `asr.final`. The browser remains authoritative for already displayed committed segments after reconnect.

Metrics include `network_ms: null` (the server cannot measure it accurately), queue, ASR, translation, total, audio-lag, and real-time-factor values. Flow-control events request `slow_down` and report buffered milliseconds. `server.draining`, typed `error`, and `session.completed` are never intentionally dropped.

## Limits and close codes

- `1000`: normal completion.
- `1008`: invalid protocol, auth, language pair, JSON, or audio declaration.
- `1009`: message/frame too large.
- `1011`: model/internal failure.
- `1013`: overload, backpressure, or retryable capacity failure.

Stable error codes are `INVALID_START`, `UNSUPPORTED_PROTOCOL`, `UNSUPPORTED_AUDIO`, `INVALID_LANGUAGE_PAIR`, `FRAME_TOO_LARGE`, `AUDIO_BACKPRESSURE`, `CLIENT_TOO_SLOW`, `MODEL_NOT_READY`, `MODEL_INFERENCE_FAILED`, `MODEL_TIMEOUT`, `CUDA_OUT_OF_MEMORY`, `TRANSLATION_FAILED`, `SESSION_TIMEOUT`, `HEARTBEAT_TIMEOUT`, `RATE_LIMITED`, `UNAUTHORIZED`, and `INTERNAL_ERROR`. Client-facing errors contain no stack traces.

Clients should send an application ping every 10 seconds. Silence is allowed; lack of all client activity reaches warning at 20 seconds and timeout at 30 seconds. Sessions end after at most 60 minutes.
