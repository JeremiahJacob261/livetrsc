from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import metadata
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from . import PROTOCOL_VERSION, __version__
from .config import Settings, get_settings
from .errors import ErrorCode, SoroError
from .lifespan import RuntimeState
from .logging import configure_logging, get_logger
from .models import FakeModelSet, UnreadyModelSet, runtime_metadata
from .protocol import SessionTokenRequest, SessionTokenResponse, StartMessage
from .security import (
    TokenError,
    issue_session_token,
    origin_allowed,
    validate_session_token,
)
from .streaming.session import StreamingSession

logger = get_logger(component="api")


def _package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _start_error(payload: Any) -> SoroError | None:
    if not isinstance(payload, dict) or payload.get("type") != "start":
        return SoroError(ErrorCode.INVALID_START, "The first message must be a start object.", 1008)
    if payload.get("protocol_version", PROTOCOL_VERSION) != PROTOCOL_VERSION:
        return SoroError(
            ErrorCode.UNSUPPORTED_PROTOCOL,
            f"Only protocol version {PROTOCOL_VERSION} is supported.",
            1008,
        )
    if (payload.get("source_lang"), payload.get("target_lang")) not in {
        ("en", "yo"),
        ("yo", "en"),
    }:
        return SoroError(
            ErrorCode.INVALID_LANGUAGE_PAIR,
            "The language pair must be English to Yorùbá or Yorùbá to English.",
            1008,
        )
    if payload.get("sample_rate") != 16_000 or payload.get("encoding") != "pcm_s16le":
        return SoroError(
            ErrorCode.UNSUPPORTED_AUDIO,
            "Only 16 kHz mono pcm_s16le audio is supported.",
            1008,
        )
    return None


async def _send_handshake_error(websocket: WebSocket, error: SoroError) -> None:
    try:
        await websocket.send_json(error.as_event(1))
        await websocket.close(code=error.close_code)
    except (RuntimeError, WebSocketDisconnect):
        return


async def _verify_turnstile(token: str, secret: str, remote_ip: str | None) -> bool:
    payload = {"secret": secret, "response": token}
    if remote_ip:
        payload["remoteip"] = remote_ip
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify", data=payload
        )
    response.raise_for_status()
    body = response.json()
    return bool(body.get("success"))


def create_app(runtime: RuntimeState, settings: Settings) -> FastAPI:
    runtime.configure_slots(settings.MAX_SESSIONS_PER_CONTAINER)
    configure_logging(settings.LOG_LEVEL)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await runtime.begin_draining()
        runtime.inference.close()

    api = FastAPI(
        title="The TRanslateProject Backend",
        version=__version__,
        docs_url="/docs" if settings.APP_ENV != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @api.get("/health/live")
    async def health_live() -> dict[str, Any]:
        return {"alive": True, "protocol_version": PROTOCOL_VERSION}

    @api.get("/health/ready")
    async def health_ready(response: Response) -> dict[str, Any]:
        ready = bool(runtime.accepting and runtime.models.ready)
        if not ready:
            response.status_code = 503
        return {
            "ready": ready,
            "accepting_sessions": runtime.accepting,
            "models": runtime.models.model_revisions,
            "cuda_available": runtime.models.gpu_type is not None,
            "gpu_type": runtime.models.gpu_type,
            "startup_duration_seconds": runtime.models.startup_duration_seconds,
            "protocol_version": PROTOCOL_VERSION,
        }

    @api.get("/version")
    async def version() -> dict[str, Any]:
        return {
            "application_version": __version__,
            "git_commit": runtime_metadata()["git_commit"],
            "protocol_version": PROTOCOL_VERSION,
            "build_timestamp": runtime.build_timestamp,
            "modal_version": _package_version("modal"),
            "nemo_version": _package_version("nemo-toolkit"),
            "torch_version": _package_version("torch"),
            "ctranslate2_version": _package_version("ctranslate2"),
        }

    @api.get("/metrics")
    async def metrics(authorization: str | None = Header(default=None)) -> Response:
        if not settings.METRICS_ENABLED:
            raise HTTPException(status_code=404, detail="Metrics are disabled")
        required = settings.METRICS_TOKEN
        if required is not None:
            supplied = authorization.removeprefix("Bearer ") if authorization else ""
            import hmac

            if not hmac.compare_digest(supplied, required.get_secret_value()):
                raise HTTPException(status_code=401, detail="Unauthorized")
        return Response(runtime.metrics.render(), media_type="text/plain; version=0.0.4")

    @api.post("/v1/sessions", response_model=SessionTokenResponse)
    async def create_session(request: Request, body: SessionTokenRequest) -> SessionTokenResponse:
        if settings.AUTH_MODE != "token":
            raise HTTPException(status_code=409, detail="Session-token auth is disabled")
        turnstile_secret = settings.TURNSTILE_SECRET
        if turnstile_secret is not None:
            if not body.turnstile_token:
                raise HTTPException(status_code=400, detail="Turnstile verification is required")
            try:
                verified = await _verify_turnstile(
                    body.turnstile_token,
                    turnstile_secret.get_secret_value(),
                    request.client.host if request.client else None,
                )
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("turnstile_unavailable", exception_type=type(exc).__name__)
                raise HTTPException(
                    status_code=503, detail="Verification service unavailable"
                ) from exc
            if not verified:
                raise HTTPException(status_code=403, detail="Turnstile verification failed")
        issued = issue_session_token(settings, body.session_id)
        base = (
            settings.PUBLIC_BASE_URL.rstrip("/")
            .replace("https://", "wss://")
            .replace("http://", "ws://")
        )
        return SessionTokenResponse(
            session_id=issued.session_id,
            token=issued.token,
            expires_at=issued.expires_at,
            websocket_url=f"{base}/v1/stream?token={quote(issued.token)}",
        )

    @api.websocket("/v1/stream")
    async def websocket_stream(websocket: WebSocket) -> None:
        if not origin_allowed(websocket.headers.get("origin"), settings):
            await websocket.close(code=1008, reason="Origin not allowed")
            return
        if not runtime.accepting or not runtime.models.ready:
            await websocket.accept()
            await _send_handshake_error(
                websocket,
                SoroError(
                    ErrorCode.MODEL_NOT_READY, "The inference service is not ready.", 1013, True
                ),
            )
            return

        await websocket.accept()
        token_session = None
        if settings.AUTH_MODE == "token":
            token = websocket.query_params.get("token")
            if not token:
                await _send_handshake_error(
                    websocket,
                    SoroError(ErrorCode.UNAUTHORIZED, "A session token is required.", 1008),
                )
                return
            try:
                token_session = validate_session_token(settings, token)
            except TokenError:
                await _send_handshake_error(
                    websocket,
                    SoroError(ErrorCode.UNAUTHORIZED, "The session token is invalid.", 1008),
                )
                return

        try:
            first = await asyncio.wait_for(
                websocket.receive(), timeout=settings.INITIAL_MESSAGE_TIMEOUT_SECONDS
            )
        except TimeoutError:
            await _send_handshake_error(
                websocket,
                SoroError(
                    ErrorCode.INVALID_START, "The start message was not received in time.", 1008
                ),
            )
            return
        except WebSocketDisconnect:
            return
        if first.get("bytes") is not None:
            await _send_handshake_error(
                websocket,
                SoroError(ErrorCode.INVALID_START, "Send a JSON start message before audio.", 1008),
            )
            return
        first_text = first.get("text")
        if first_text is None or len(first_text.encode("utf-8")) > settings.MAX_JSON_MESSAGE_BYTES:
            await _send_handshake_error(
                websocket, SoroError(ErrorCode.INVALID_START, "The start message is invalid.", 1008)
            )
            return
        try:
            payload = json.loads(first_text)
        except json.JSONDecodeError:
            await _send_handshake_error(
                websocket,
                SoroError(ErrorCode.INVALID_START, "The start message is not valid JSON.", 1008),
            )
            return
        if error := _start_error(payload):
            await _send_handshake_error(websocket, error)
            return
        try:
            start = StartMessage.model_validate(payload)
        except ValidationError:
            await _send_handshake_error(
                websocket, SoroError(ErrorCode.INVALID_START, "The start message is invalid.", 1008)
            )
            return
        if token_session is not None and token_session != start.session_id:
            await _send_handshake_error(
                websocket,
                SoroError(ErrorCode.UNAUTHORIZED, "The token belongs to another session.", 1008),
            )
            return

        slots = runtime.session_slots
        if slots is None:
            await _send_handshake_error(
                websocket, SoroError(ErrorCode.INTERNAL_ERROR, "Session capacity is unavailable.")
            )
            return
        try:
            await asyncio.wait_for(slots.acquire(), timeout=0.05)
        except TimeoutError:
            await _send_handshake_error(
                websocket,
                SoroError(
                    ErrorCode.RATE_LIMITED, "This worker is at capacity. Please retry.", 1013, True
                ),
            )
            return
        try:
            await StreamingSession(websocket, start, settings, runtime).run()
        finally:
            slots.release()

    return api


def build_local_app() -> FastAPI:
    settings = get_settings()
    models = FakeModelSet() if settings.USE_FAKE_MODELS else UnreadyModelSet()
    return create_app(RuntimeState(models=models), settings)


app = build_local_app()
