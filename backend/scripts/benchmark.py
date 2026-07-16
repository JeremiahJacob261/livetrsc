from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
import wave
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import websockets


@dataclass(slots=True)
class RunMetrics:
    language: str
    audio_seconds: float
    connection_seconds: float
    first_asr_partial_ms: float | None = None
    stable_asr_ms: float | None = None
    first_translation_ms: float | None = None
    asr_inference_ms: list[float] = field(default_factory=list)
    translation_inference_ms: list[float] = field(default_factory=list)
    audio_lag_ms: list[float] = field(default_factory=list)
    real_time_factor: list[float] = field(default_factory=list)


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(quantile * len(ordered)) - 1))
    return round(ordered[index], 3)


def summary(values: list[float]) -> dict[str, float | None]:
    return {
        "p50": percentile(values, 0.50),
        "p90": percentile(values, 0.90),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
    }


def read_wav(path: Path) -> tuple[bytes, float]:
    with wave.open(str(path), "rb") as audio:
        if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16_000, 1, 2):
            raise ValueError(f"{path} must be 16 kHz mono PCM16 WAV")
        frames = audio.readframes(audio.getnframes())
    return frames, len(frames) / 32_000


async def benchmark_run(
    url: str,
    origin: str,
    path: Path,
    language: str,
    token: str | None,
    session_id: str | None,
) -> RunMetrics:
    audio, duration = read_wav(path)
    target = "yo" if language == "en" else "en"
    connected_at = time.perf_counter()
    sid = session_id or str(uuid4())
    if token:
        url = f"{url}{'&' if '?' in url else '?'}token={token}"
    async with websockets.connect(url, origin=origin, ping_interval=None, max_size=64 * 1024) as ws:
        await ws.send(
            json.dumps(
                {
                    "type": "start",
                    "protocol_version": 1,
                    "session_id": sid,
                    "source_lang": language,
                    "target_lang": target,
                    "sample_rate": 16_000,
                    "encoding": "pcm_s16le",
                }
            )
        )
        ready = json.loads(await ws.recv())
        if ready.get("type") != "session.ready":
            raise RuntimeError(f"session failed: {ready}")
        metrics = RunMetrics(language, duration, time.perf_counter() - connected_at)
        stream_started = time.perf_counter()

        async def sender() -> None:
            for offset in range(0, len(audio) - 639, 640):
                await ws.send(audio[offset : offset + 640])
                await asyncio.sleep(0.02)
            await ws.send(json.dumps({"type": "stop"}))

        send_task = asyncio.create_task(sender())
        async for raw in ws:
            if isinstance(raw, bytes):
                continue
            event: dict[str, Any] = json.loads(raw)
            elapsed_ms = (time.perf_counter() - stream_started) * 1000
            if event["type"] == "asr.partial":
                metrics.first_asr_partial_ms = metrics.first_asr_partial_ms or elapsed_ms
                if event.get("stable_text"):
                    metrics.stable_asr_ms = metrics.stable_asr_ms or elapsed_ms
            elif event["type"] in {"translation.partial", "translation.final"}:
                metrics.first_translation_ms = metrics.first_translation_ms or elapsed_ms
            elif event["type"] == "metrics":
                if value := event.get("asr_ms"):
                    metrics.asr_inference_ms.append(float(value))
                if value := event.get("mt_ms"):
                    metrics.translation_inference_ms.append(float(value))
                if value := event.get("audio_lag_ms"):
                    metrics.audio_lag_ms.append(float(value))
                if value := event.get("real_time_factor"):
                    metrics.real_time_factor.append(float(value))
            elif event["type"] == "session.completed":
                break
        await send_task
        return metrics


async def run(args: argparse.Namespace) -> None:
    health_url = (
        args.url.replace("wss://", "https://").replace("ws://", "http://").split("/v1/stream", 1)[0]
    )
    health_timings: list[float] = []
    async with httpx.AsyncClient(timeout=120) as client:
        for _ in range(2):
            started = time.perf_counter()
            response = await client.get(f"{health_url}/health/ready")
            response.raise_for_status()
            health_timings.append(time.perf_counter() - started)

    runs: list[RunMetrics] = []
    inputs = [("en", args.english), ("yo", args.yoruba)]
    for language, path in inputs:
        if path is None:
            continue
        for _ in range(args.repeat):
            runs.append(
                await benchmark_run(
                    args.url, args.origin, path, language, args.token, args.session_id
                )
            )

    report = {
        "generated_at_epoch": time.time(),
        "endpoint": args.url.split("?", 1)[0],
        "cold_health_request_ms": round(health_timings[0] * 1000, 3),
        "warm_health_request_ms": round(health_timings[1] * 1000, 3),
        "algorithmic_latency_configuration_ms": {"english_chunk_plus_right_context": 320},
        "note": "Algorithmic configuration latency is reported separately from measured end-to-end latency.",
        "runs": [asdict(item) for item in runs],
        "aggregate": {
            "first_asr_partial_ms": summary(
                [
                    item.first_asr_partial_ms
                    for item in runs
                    if item.first_asr_partial_ms is not None
                ]
            ),
            "stable_asr_ms": summary(
                [item.stable_asr_ms for item in runs if item.stable_asr_ms is not None]
            ),
            "first_translation_ms": summary(
                [
                    item.first_translation_ms
                    for item in runs
                    if item.first_translation_ms is not None
                ]
            ),
            "asr_inference_ms": summary(
                [value for item in runs for value in item.asr_inference_ms]
            ),
            "translation_inference_ms": summary(
                [value for item in runs for value in item.translation_inference_ms]
            ),
            "audio_lag_ms": summary([value for item in runs for value in item.audio_lag_ms]),
            "real_time_factor": summary(
                [value for item in runs for value in item.real_time_factor]
            ),
        },
    }
    args.json_output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    aggregate = report["aggregate"]
    lines = [
        "# The TRanslateProject benchmark",
        "",
        "> These are measured results from this run, not model guarantees.",
        "",
        f"- Cold health request: {report['cold_health_request_ms']} ms",
        f"- Warm health request: {report['warm_health_request_ms']} ms",
        f"- Completed sessions: {len(runs)}",
        "",
        "| Metric | p50 | p90 | p95 | p99 |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, values in aggregate.items():
        lines.append(
            f"| {name} | {values['p50']} | {values['p90']} | {values['p95']} | {values['p99']} |"
        )
    args.markdown_output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark a deployed The TRanslateProject endpoint")
    parser.add_argument("--url", required=True)
    parser.add_argument("--english", type=Path)
    parser.add_argument("--yoruba", type=Path)
    parser.add_argument("--origin", default="http://localhost:5173")
    parser.add_argument("--token")
    parser.add_argument("--session-id")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--json-output", type=Path, default=Path("benchmark-report.json"))
    parser.add_argument("--markdown-output", type=Path, default=Path("benchmark-report.md"))
    args = parser.parse_args()
    if args.english is None and args.yoruba is None:
        parser.error("provide --english and/or --yoruba WAV input")
    if bool(args.token) != bool(args.session_id):
        parser.error("--token and --session-id must be supplied together")
    return args


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
