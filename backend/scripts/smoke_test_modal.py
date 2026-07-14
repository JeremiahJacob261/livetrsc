from __future__ import annotations

import argparse
import asyncio

import httpx


async def run(base_url: str) -> None:
    async with httpx.AsyncClient(timeout=30) as client:
        live = await client.get(f"{base_url.rstrip('/')}/health/live")
        ready = await client.get(f"{base_url.rstrip('/')}/health/ready")
        version = await client.get(f"{base_url.rstrip('/')}/version")
    live.raise_for_status()
    ready.raise_for_status()
    version.raise_for_status()
    if not ready.json().get("ready"):
        raise RuntimeError("deployed service is not ready")
    print({"live": live.json(), "ready": ready.json(), "version": version.json()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    arguments = parser.parse_args()
    asyncio.run(run(arguments.base_url))
