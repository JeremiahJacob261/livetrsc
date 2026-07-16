from __future__ import annotations

import argparse
import asyncio
import json
import time
import wave
from pathlib import Path
from uuid import uuid4

import websockets


def read_pcm16_mono(path: Path) -> bytes:
    with wave.open(str(path), "rb") as audio:
        if audio.getframerate() != 16_000 or audio.getnchannels() != 1 or audio.getsampwidth() != 2:
            raise ValueError("WAV input must be 16 kHz, mono, signed 16-bit PCM")
        return audio.readframes(audio.getnframes())


async def heartbeat(socket: websockets.ClientConnection) -> None:
    while True:
        await asyncio.sleep(10)
        await socket.send(json.dumps({"type": "ping", "timestamp": int(time.time() * 1000)}))


async def run(args: argparse.Namespace) -> None:
    source = args.source_lang
    target = "yo" if source == "en" else "en"
    audio = read_pcm16_mono(args.wav)
    session_id = args.session_id or str(uuid4())
    url = args.url
    if args.token:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}token={args.token}"

    async with websockets.connect(
        url,
        origin=args.origin,
        max_size=64 * 1024,
        ping_interval=None,
    ) as socket:
        await socket.send(
            json.dumps(
                {
                    "type": "start",
                    "protocol_version": 1,
                    "session_id": session_id,
                    "source_lang": source,
                    "target_lang": target,
                    "sample_rate": 16_000,
                    "encoding": "pcm_s16le",
                }
            )
        )
        ready = json.loads(await socket.recv())
        if ready.get("type") != "session.ready":
            raise RuntimeError(f"backend rejected session: {ready}")
        print(json.dumps(ready, ensure_ascii=False))

        heartbeat_task = asyncio.create_task(heartbeat(socket))

        async def send_audio() -> None:
            frame_bytes = 640
            for offset in range(0, len(audio), frame_bytes):
                frame = audio[offset : offset + frame_bytes]
                if len(frame) != frame_bytes:
                    break
                await socket.send(frame)
                await asyncio.sleep(0.02)
            await socket.send(json.dumps({"type": "stop"}))

        sender = asyncio.create_task(send_audio())
        try:
            async for raw in socket:
                if isinstance(raw, bytes):
                    continue
                event = json.loads(raw)
                print(json.dumps(event, ensure_ascii=False))
                if event.get("type") == "session.completed":
                    break
        finally:
            await sender
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stream a WAV file to The TRanslateProject")
    parser.add_argument("wav", type=Path)
    parser.add_argument("--url", required=True, help="wss://.../v1/stream")
    parser.add_argument("--source-lang", choices=("en", "yo"), default="en")
    parser.add_argument("--origin", default="http://localhost:5173")
    parser.add_argument("--token")
    parser.add_argument("--session-id")
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
