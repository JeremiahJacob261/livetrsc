# Frontend integration

Configure the Vite client with the deployed stream endpoint:

```dotenv
VITE_MODAL_WS_URL=wss://YOUR-MODAL-ASGI-DOMAIN/v1/stream
```

The earlier frontend contract remains compatible for transcript fields, but production integration must add `protocol_version: 1`, use `/v1/stream`, send application heartbeats, handle nullable `network_ms`, and preserve resume context. Production token mode also requires the session-token request before opening the socket.

## Token flow

1. Generate a UUID in memory.
2. `POST https://<modal-domain>/v1/sessions` with `{"session_id":"UUID"}` (and `turnstile_token` only when configured).
3. Open the returned `websocket_url`; its HMAC token is short-lived and bound to that UUID.
4. Send the start object using the same UUID.
5. Keep the token in component/session memory—never `localStorage`, logs, analytics, or the Vercel bundle.

Allow the exact Vercel origin in `ALLOWED_ORIGINS`. Do not expose `SESSION_SIGNING_SECRET` to Vite.

## TypeScript contract

```ts
type Language = "en" | "yo";

interface ResumeContext {
  last_event_id: number;
  last_committed_source?: string;
  last_committed_translation?: string;
}
interface StartMessage {
  type: "start";
  protocol_version: 1;
  session_id: string;
  source_lang: Language;
  target_lang: Language;
  sample_rate: 16000;
  encoding: "pcm_s16le";
  resume?: ResumeContext;
}
type ClientMessage =
  | { type: "pause" }
  | { type: "resume" }
  | { type: "stop" }
  | { type: "ping"; timestamp: number }
  | { type: "client.context"; last_event_id: number };

interface BaseEvent { event_id: number }
interface SessionReady extends BaseEvent {
  type: "session.ready";
  session_id: string;
  protocol_version: 1;
  resumed: boolean;
  configuration: { source_lang: Language; target_lang: Language; sample_rate: 16000 };
}
interface SessionResumed extends BaseEvent {
  type: "session.resumed";
  session_id?: string;
  audio_recovery?: "unacknowledged_audio_may_be_lost";
  reason?: "client_resume";
}
interface SessionPaused extends BaseEvent { type: "session.paused" }
interface AsrPartial extends BaseEvent {
  type: "asr.partial"; revision: number; text: string; stable_text: string; latency_ms: number;
}
interface AsrFinal extends BaseEvent {
  type: "asr.final"; segment_id: string; text: string; start_ms: number; end_ms: number;
}
interface TranslationPartial extends BaseEvent {
  type: "translation.partial"; revision: number; source_segment_id: string; text: string;
}
interface TranslationFinal extends BaseEvent {
  type: "translation.final"; segment_id: string; text: string;
}
interface Metrics extends BaseEvent {
  type: "metrics"; network_ms: null; queue_ms: number; asr_ms: number; mt_ms: number;
  total_ms: number; audio_lag_ms: number; real_time_factor: number | null;
}
interface FlowControl extends BaseEvent {
  type: "flow_control"; action: "slow_down" | "audio_discarded_while_paused"; buffered_ms: number;
}
interface Pong extends BaseEvent { type: "pong"; timestamp: number }
interface Draining extends BaseEvent { type: "server.draining"; reconnect: true }
interface ErrorEvent extends BaseEvent {
  type: "error"; code: string; message: string; retryable: boolean;
}
interface Completed extends BaseEvent {
  type: "session.completed"; session_id: string; reason: "client_stop";
}
type ServerEvent = SessionReady | SessionResumed | SessionPaused | AsrPartial | AsrFinal |
  TranslationPartial | TranslationFinal | Metrics | FlowControl | Pong | Draining |
  ErrorEvent | Completed;
```

## Audio and state rules

After `session.ready`, send raw binary frames only: 16 kHz, mono, signed 16-bit little-endian PCM. Prefer one or two 20 ms frames per message (640 or 1,280 bytes). Never JSON/base64-encode audio. Stop capture immediately on backpressure close, and release `MediaStream`, `AudioWorkletNode`, and `AudioContext` resources.

Track committed ASR/translation segments separately from each replaceable partial. Accept a partial only when its revision is newer for that stream/segment. Dedupe final source and translation maps by `segment_id`; render source finals chronologically and attach final translations to the same ID.

Send a ping every 10 seconds even during silence. On `slow_down`, reduce batching/production where possible; on `AUDIO_BACKPRESSURE` or close 1013, stop sending to the old socket and reconnect with exponential backoff plus jitter, capped at five attempts.

Reconnect with the same `session_id`, the last received `event_id`, and only the last one or two committed source/translation sentences. Start a fresh microphone transport only after the new `session.ready`/`session.resumed`. Do not replay finals received before disconnect, and do not imply that unacknowledged audio was recovered.
