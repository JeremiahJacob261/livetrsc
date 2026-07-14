from __future__ import annotations

import json
import os
import time
import wave
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import modal

from .model_catalog import MODEL_IDS

APP_NAME = "soro-live-backend"
MODEL_VOLUME_NAME = "soro-live-model-cache"
MODEL_ROOT = Path("/models")
MANIFEST_PATH = MODEL_ROOT / "model-manifest.json"

app = modal.App(APP_NAME)
bootstrap_app = modal.App(f"{APP_NAME}-bootstrap")
model_volume = modal.Volume.from_name(MODEL_VOLUME_NAME, create_if_missing=True)

CUDA_IMAGE = "nvidia/cuda:12.8.1-devel-ubuntu22.04"

_secret_name = os.getenv("MODAL_SECRET_NAME")
SERVICE_SECRETS = [modal.Secret.from_name(_secret_name)] if _secret_name else []

bootstrap_image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("huggingface-hub[hf_xet]==0.34.4")
    .env(
        {
            "HF_HOME": str(MODEL_ROOT),
            "HF_HUB_CACHE": str(MODEL_ROOT / "hub"),
            "HF_XET_HIGH_PERFORMANCE": "1",
        }
    )
)

gpu_image = (
    modal.Image.from_registry(CUDA_IMAGE, add_python="3.11")
    .entrypoint([])
    .apt_install(
        "ffmpeg",
        "libsndfile1",
        "libsox-fmt-all",
        "libopenmpi-dev",
        "build-essential",
    )
    .uv_sync(".", extras=["gpu"], frozen=True, uv_version="0.8.3")
    .add_local_dir(Path(__file__).resolve().parent, remote_path="/root/soro_backend")
    .env(
        {
            "PYTHONPATH": "/root",
            "HF_HOME": str(MODEL_ROOT),
            "HF_HUB_CACHE": str(MODEL_ROOT / "hub"),
            "HF_XET_HIGH_PERFORMANCE": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "APP_ENV": "production",
            "AUTH_MODE": "token",
        }
    )
)


def _select_nemo_file(snapshot: Path, model_name: str) -> Path:
    candidates = sorted(
        snapshot.rglob("*.nemo"), key=lambda path: path.stat().st_size, reverse=True
    )
    if not candidates:
        raise FileNotFoundError(f"{model_name} snapshot contains no .nemo checkpoint")
    return candidates[0]


def _validate_manifest(manifest: dict[str, Any]) -> None:
    if manifest.get("schema_version") != 1:
        raise ValueError("unsupported model manifest schema")
    models = manifest.get("models")
    if not isinstance(models, dict):
        raise ValueError("model manifest has no models object")
    for name in ("parakeet", "sbpn"):
        artifact = Path(models[name]["model_file"])
        if not artifact.is_file() or artifact.suffix != ".nemo":
            raise FileNotFoundError(f"missing NeMo checkpoint for {name}")
    ct2_path = Path(models["afrinllb"]["ct2_path"])
    for filename in ("model.bin", "config.json", "sentencepiece.bpe.model"):
        if not (ct2_path / filename).is_file():
            raise FileNotFoundError(f"AfriNLLB artifact is absent: {filename}")
    for model in models.values():
        revision = model.get("revision")
        if not isinstance(revision, str) or len(revision) < 7:
            raise ValueError("every model revision must be an exact commit")


@bootstrap_app.function(
    image=bootstrap_image,
    volumes={str(MODEL_ROOT): model_volume},
    timeout=3 * 60 * 60,
    cpu=4,
    memory=16_384,
)
def download_models(force: bool = False) -> dict[str, Any]:
    """Resolve exact revisions, download required artifacts, validate, and commit the Volume."""

    from huggingface_hub import hf_hub_download, model_info, snapshot_download

    model_volume.reload()
    if MANIFEST_PATH.is_file() and not force:
        existing = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        _validate_manifest(existing)
        return {
            "status": "already_present",
            "revisions": {name: data["revision"] for name, data in existing["models"].items()},
        }

    revisions = {name: model_info(repo_id).sha for name, repo_id in MODEL_IDS.items()}
    if not all(revisions.values()):
        raise RuntimeError("Hugging Face did not resolve every model revision")

    parakeet_snapshot = Path(
        snapshot_download(
            MODEL_IDS["parakeet"],
            revision=revisions["parakeet"],
            allow_patterns=["*.nemo"],
            local_files_only=False,
        )
    )
    sbpn_snapshot = Path(
        snapshot_download(
            MODEL_IDS["sbpn"],
            revision=revisions["sbpn"],
            allow_patterns=["*.nemo"],
            local_files_only=False,
        )
    )
    afrinllb_snapshot = Path(
        snapshot_download(
            MODEL_IDS["afrinllb"],
            revision=revisions["afrinllb"],
            allow_patterns=["ct2-fp16/**"],
            local_files_only=False,
        )
    )
    ct2_path = afrinllb_snapshot / "ct2-fp16"
    if not (ct2_path / "sentencepiece.bpe.model").is_file():
        hf_hub_download(
            repo_id=MODEL_IDS["sentencepiece"],
            revision=revisions["sentencepiece"],
            filename="sentencepiece.bpe.model",
            local_dir=ct2_path,
        )

    manifest = {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "models": {
            "parakeet": {
                "repo_id": MODEL_IDS["parakeet"],
                "revision": revisions["parakeet"],
                "model_file": str(_select_nemo_file(parakeet_snapshot, "parakeet")),
            },
            "sbpn": {
                "repo_id": MODEL_IDS["sbpn"],
                "revision": revisions["sbpn"],
                "model_file": str(_select_nemo_file(sbpn_snapshot, "sbpn")),
            },
            "afrinllb": {
                "repo_id": MODEL_IDS["afrinllb"],
                "revision": revisions["afrinllb"],
                "ct2_path": str(ct2_path),
            },
            "sentencepiece": {
                "repo_id": MODEL_IDS["sentencepiece"],
                "revision": revisions["sentencepiece"],
                "model_file": str(ct2_path / "sentencepiece.bpe.model"),
            },
        },
    }
    _validate_manifest(manifest)
    temporary_manifest = MANIFEST_PATH.with_suffix(".json.tmp")
    temporary_manifest.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary_manifest.replace(MANIFEST_PATH)
    model_volume.commit()
    return {"status": "downloaded", "revisions": revisions}


@app.cls(
    image=gpu_image,
    gpu="H100",
    volumes={str(MODEL_ROOT): model_volume.read_only()},
    secrets=SERVICE_SECRETS,
    min_containers=1,
    buffer_containers=1,
    max_containers=int(os.getenv("MAX_CONTAINERS", "10")),
    scaledown_window=1200,
    timeout=3900,
    startup_timeout=1800,
    routing_region="eu-west",
)
@modal.concurrent(target_inputs=1, max_inputs=2)
class SoroGPUService:
    @modal.enter()
    def load_models(self) -> None:
        from .config import Settings
        from .lifespan import RuntimeState
        from .logging import configure_logging, get_logger
        from .models import RealModelSet

        self.settings = Settings()
        configure_logging(self.settings.LOG_LEVEL)
        self.log = get_logger(component="modal_service")
        started = time.perf_counter()
        self.models = RealModelSet(self.settings)
        self.models.load_and_warm()
        self.runtime = RuntimeState(models=self.models)
        self.runtime.configure_slots(self.settings.MAX_SESSIONS_PER_CONTAINER)
        self.log.info(
            "container_ready",
            startup_duration_seconds=round(time.perf_counter() - started, 3),
            gpu_memory=self.models.gpu_memory(),
            model_revisions=self.models.model_revisions,
        )

    @modal.asgi_app()
    def web(self) -> Any:
        from .api import create_app

        return create_app(self.runtime, self.settings)

    @modal.method()
    def gpu_smoke_test(self, english_wav: bytes, yoruba_wav: bytes) -> dict[str, Any]:
        """Run real-model checks using caller-supplied, licensed short fixtures."""

        import numpy as np
        import torch
        from numpy.typing import NDArray

        def decode_wav(data: bytes) -> NDArray[np.float32]:
            with wave.open(BytesIO(data), "rb") as audio:
                if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (
                    16_000,
                    1,
                    2,
                ):
                    raise ValueError("GPU smoke fixtures must be 16 kHz mono PCM16 WAV")
                if audio.getnframes() > 60 * 16_000:
                    raise ValueError("GPU smoke fixtures must be no longer than 60 seconds")
                pcm = audio.readframes(audio.getnframes())
            return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0

        english_audio = decode_wav(english_wav)
        yoruba_audio = decode_wav(yoruba_wav)
        english_asr = self.models.create_asr("en")
        yoruba_asr = self.models.create_asr("yo")
        english_partial = english_asr.infer(english_audio[: min(english_audio.size, 16_000)])
        english_final = english_asr.infer(english_audio, final=True)
        yoruba_partial = yoruba_asr.infer(yoruba_audio[: min(yoruba_audio.size, 16_000)])
        yoruba_final = yoruba_asr.infer(yoruba_audio, final=True)
        en_to_yo = self.models.translator.translate(english_final.text, "en", "yo", beam_size=3)
        yo_to_en = self.models.translator.translate(yoruba_final.text, "yo", "en", beam_size=3)
        outputs = (
            english_partial.text,
            english_final.text,
            yoruba_partial.text,
            yoruba_final.text,
            en_to_yo.text,
            yo_to_en.text,
        )
        if not all(output.strip() for output in outputs):
            raise RuntimeError("one or more GPU smoke outputs were empty")
        if not any(ord(character) > 127 for character in f"{yoruba_final.text}{en_to_yo.text}"):
            raise RuntimeError("Yorùbá smoke output contained no Unicode diacritics")
        torch.cuda.synchronize()
        return {
            "english_partial": english_partial.text,
            "english_final": english_final.text,
            "yoruba_partial": yoruba_partial.text,
            "yoruba_final": yoruba_final.text,
            "english_to_yoruba": en_to_yo.text,
            "yoruba_to_english": yo_to_en.text,
            "peak_gpu_memory_bytes": torch.cuda.max_memory_allocated(),
            "model_revisions": self.models.model_revisions,
        }

    @modal.exit()
    async def shutdown(self) -> None:
        self.runtime.accepting = False
        self.models.ready = False
        await self.runtime.begin_draining()
        deadline = time.monotonic() + 20
        while self.runtime.active_sessions and time.monotonic() < deadline:
            await __import__("asyncio").sleep(0.1)
        self.models.close()
        self.runtime.inference.close()
        self.log.info("container_shutdown", remaining_sessions=len(self.runtime.active_sessions))


@app.local_entrypoint()
def gpu_smoke_tests(english_wav: str, yoruba_wav: str) -> None:
    """Upload two short fixtures and execute the real-model smoke suite on H100."""

    result = SoroGPUService().gpu_smoke_test.remote(
        Path(english_wav).read_bytes(), Path(yoruba_wav).read_bytes()
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
