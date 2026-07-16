# Backend WebSocket protocol

The frontend uses the origin supplied through `VITE_MODAL_API_URL`. It first posts its UUID to `/v1/sessions`, then opens the short-lived `wss://` URL returned by the backend. The legacy `VITE_MODAL_WS_URL` setting remains accepted as an input, but is normalized to the HTTP origin before the session request. One socket represents one live session.

## Session lifecycle

Immediately after the socket opens, the client sends one JSON start message:

```json
{
  "type": "start",
  "protocol_version": 1,
  "session_id": "8ecbb05a-bf76-42ae-afdf-f150c095b831",
  "source_lang": "en",
  "target_lang": "yo",
  "sample_rate": 16000,
  "encoding": "pcm_s16le"
}
```

The backend must return `{ "type": "session.ready" }` before the client sends microphone audio. If readiness is not confirmed within 12 seconds, the client reconnects.

After readiness, audio is sent as binary WebSocket messages. Each message contains 20 ms (320 samples / 640 bytes) of mono, 16 kHz, signed 16-bit little-endian PCM. Audio is never wrapped in JSON or base64.

Client control messages are UTF-8 JSON text:

```json
{ "type": "pause" }
{ "type": "resume" }
{ "type": "stop" }
{ "type": "ping", "timestamp": 1752672000000 }
```

The client sends a ping every 10 seconds so silent sessions remain healthy.

## Server events

The backend sends JSON text messages matching these shapes:

```ts
type ServerEvent =
  | { type: 'session.ready' }
  | { type: 'asr.partial'; text: string; revision: number; latency_ms: number }
  | {
      type: 'asr.final'
      text: string
      segment_id: string
      start_ms: number
      end_ms: number
    }
  | { type: 'translation.partial'; text: string; revision: number }
  | { type: 'translation.final'; text: string; segment_id: string }
  | {
      type: 'metrics'
      network_ms: number
      asr_ms: number
      mt_ms: number
      total_ms: number
    }
  | { type: 'error'; code: string; message: string }
```

Partial revisions should increase within the current segment. A partial replaces the previous partial; it is not an append-only delta. A final event commits the segment and clears its corresponding partial.

`translation.final.segment_id` must equal the associated `asr.final.segment_id`. Segment IDs must remain stable if the same `session_id` reconnects. The frontend deduplicates replayed final events by segment ID, but the backend should ideally resume without replaying partial hypotheses.

## Reconnection expectations

The frontend reconnects with exponential backoff and jitter, up to five attempts. It sends the original start message, including the same `session_id`, after each reconnect. Audio produced while disconnected is dropped and is not replayed. The backend should therefore treat a repeated session ID as a continuation and preserve stable segment IDs.

## Security and deployment

The browser connects directly to Modal, so both the token endpoint and WebSocket endpoint must accept the Vercel application's exact origin. Session tokens are issued by the backend, kept only in memory, and never embedded in the frontend bundle. Configure TLS and return human-readable error messages without exposing internal stack traces.
