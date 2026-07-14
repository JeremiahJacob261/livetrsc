# Operations

## Health and readiness

`GET /health/live` confirms the process/event loop is serving. `GET /health/ready` returns 200 only after every model and warm-up succeeds and the container is accepting sessions; otherwise it returns 503. `GET /version` records application/protocol/build and installed Modal, NeMo, PyTorch, and CTranslate2 versions. `/metrics` is Prometheus text and can be disabled or protected with `METRICS_TOKEN`.

Alert on readiness failures, `CUDA_OUT_OF_MEMORY`, model failures, queue overflows, elevated 1013 closes, real-time factor above 1, and p95 ASR/translation latency regressions. Logs are structured JSON keyed by hashed session ID and contain no transcript, translation, token, or audio payloads.

## Capacity and overload

The starting limit is two connected sessions per H100, with only controlled model work entering GPU locks. Horizontal scaling begins beyond that point. At 80% audio queue occupancy the service emits `flow_control: slow_down`; overflow is explicit and reconnectable. A public metrics endpoint is unsuitable when it leaks operational capacity—disable it or require a bearer token.

## Draining and incidents

Modal exit marks readiness false, emits `server.draining`, allows a short completion grace period, then cancels remaining work and clears buffers. Clients should reconnect with the same logical session ID and bounded committed text context. Audio not acknowledged before failure may be lost; the service never claims otherwise.

For a CUDA incident, inspect `modal app logs soro-live-backend`, GPU memory fields, model revisions, and recent latency/RTF. The process deliberately does not retry a poisoned CUDA context. For translation-only failures, source finals remain authoritative and final translation retries once under the segment idempotency guard.

## Model updates

Run the bootstrap with `--force`, save the resulting exact revisions, execute both real-language GPU fixtures and one end-to-end WebSocket session, compare benchmark reports, and only then deploy. Keep the previous code deployment available for rollback. Because `/models` is persistent, restoring old code alone does not restore old artifacts; retain the previous manifest/revisions and rerun a revision-pinned bootstrap when rollback requires model restoration.
