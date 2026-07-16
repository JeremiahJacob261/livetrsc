# The TRanslateProject backend

Independent FastAPI/Modal backend for progressive English ↔ Yorùbá speech transcription and translation. One warm H100 container co-locates Parakeet, buffered SBPN Base, and AfriNLLB CTranslate2 FP16. The service accepts 16 kHz mono PCM16 binary WebSocket frames at `/v1/stream`; no hosted speech API is used.

## Compatibility pins

Production uses Python 3.11, Modal 1.5.2, CUDA 12.8.1, PyTorch 2.8.0 (`cu128`), NeMo 2.7.3, CTranslate2 4.6.0, NumPy 1.26.4, and SentencePiece 0.2.1. AnyIO 4.9.0 and Starlette 0.47.3 are pinned with FastAPI 0.116.1 to keep HTTP/WebSocket lifecycle behavior reproducible. `uv.lock` contains the complete CPU and optional GPU graph.

## Local development

Install Python 3.11 and [uv](https://docs.astral.sh/uv/), then:

```bash
cd backend
uv sync --extra dev
cp .env.example .env
APP_ENV=test USE_FAKE_MODELS=true uv run uvicorn soro_backend.api:app --reload
```

`USE_FAKE_MODELS=true` is deterministic and never loads production weights. Production fails readiness when real models have not loaded; it never substitutes fake output.

Run verification:

```bash
uv run ruff check .
uv run mypy src
uv run pytest
uv run pytest tests/unit
uv run pytest tests/integration tests/fault_injection
```

The fake suite needs no GPU. A real local GPU environment can be installed with `uv sync --extra dev --extra gpu`, but Modal is the supported production runtime.

## Modal setup and deployment

```bash
uv tool install modal==1.5.2
modal setup
modal secret create soro-live-secrets \
  ALLOWED_ORIGINS=https://your-app.vercel.app \
  AUTH_MODE=token \
  SESSION_SIGNING_SECRET="$(openssl rand -hex 32)" \
  PUBLIC_BASE_URL=https://YOUR-MODAL-ASGI-DOMAIN
modal run -m soro_backend.modal_app::download_models
MODAL_SECRET_NAME=soro-live-secrets modal deploy -m soro_backend.modal_app
modal app list
modal app logs soro-live-backend
```

Run these commands from `backend/`. The bootstrap command resolves exact Hugging Face commits, downloads all required artifacts into the `soro-live-model-cache` Volume, writes `/models/model-manifest.json`, validates it, and commits the Volume. Runtime containers use only those local artifacts.

The deployed ASGI URL appears in `modal deploy` output and in the Modal dashboard. Set the frontend API base to that HTTPS domain and its WebSocket URL to `wss://<domain>/v1/stream`. Do not put the signing secret in Vercel.

Roll back by selecting the previous deployment in the Modal dashboard, or redeploy the previously tagged source revision. Inspect deployment history first; model Volumes are persistent and are not rolled back with code. To update model revisions, review licenses/model cards, run `modal run -m soro_backend.modal_app::download_models --force`, inspect the new manifest, run GPU smoke tests, then deploy.

## Authentication and smoke tests

Production uses `POST /v1/sessions` to mint a five-minute HMAC token bound to a session UUID. The browser requests a token from the backend, uses the returned URL directly, and keeps the token in memory only. `AUTH_MODE=off` is rejected in production. Turnstile verification is enabled only when `TURNSTILE_SECRET` is configured.

Stream a licensed 16 kHz mono PCM16 WAV:

```bash
uv run python scripts/websocket_client.py sample-en.wav \
  --url wss://YOUR-DOMAIN/v1/stream --source-lang en \
  --origin https://your-app.vercel.app --token TOKEN
```

Run real H100 checks with short English and Yorùbá fixtures:

```bash
MODAL_SECRET_NAME=soro-live-secrets modal run -m soro_backend.modal_app::gpu_smoke_tests \
  --english-wav tests/fixtures/english.wav \
  --yoruba-wav tests/fixtures/yoruba.wav
uv run python scripts/smoke_test_modal.py --base-url https://YOUR-DOMAIN
```

No redistributable speech fixtures are bundled; supply recordings you are licensed to process.

## Benchmarks

```bash
uv run python scripts/benchmark.py \
  --url wss://YOUR-DOMAIN/v1/stream \
  --origin https://your-app.vercel.app \
  --english tests/fixtures/english.wav \
  --yoruba tests/fixtures/yoruba.wav --repeat 5 \
  --session-id SESSION_UUID --token TOKEN
```

The script writes JSON and Markdown reports with p50/p90/p95/p99 for first partial, stable text, first translation, model inference, audio lag, and real-time factor. It reports the 320 ms English chunk/right-context configuration separately from measured end-to-end time. It makes no unmeasured latency claim.

## Documentation

- [Protocol](docs/PROTOCOL.md)
- [Frontend integration](docs/FRONTEND_INTEGRATION.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Operations](docs/OPERATIONS.md)
- [Model licenses](LICENSES.md)
