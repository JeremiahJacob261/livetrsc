from __future__ import annotations

import json
import os
import platform
import time
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np

from .asr.base import ASRAdapter
from .asr.fake import DeterministicFakeASR
from .asr.parakeet import ParakeetStreamingAdapter
from .asr.sbpn import SBPNStreamingAdapter
from .config import Settings
from .model_catalog import MODEL_IDS
from .translation.afrinllb import (
    AfriNLLBTranslator,
    DeterministicFakeTranslator,
    TranslatorAdapter,
)


class FakeModelSet:
    def __init__(
        self,
        *,
        asr_fail_after: int | None = None,
        translator: TranslatorAdapter | None = None,
    ) -> None:
        self.ready = True
        self.startup_duration_seconds: float | None = 0.0
        self.gpu_type: str | None = None
        self.model_revisions = {name: "fake-test-revision" for name in MODEL_IDS}
        self.asr_fail_after = asr_fail_after
        self._translator = translator or DeterministicFakeTranslator()

    def create_asr(self, source_lang: str) -> ASRAdapter:
        return DeterministicFakeASR(source_lang, fail_after=self.asr_fail_after)

    @property
    def translator(self) -> TranslatorAdapter:
        return self._translator


class UnreadyModelSet(FakeModelSet):
    def __init__(self) -> None:
        super().__init__()
        self.ready = False
        self.model_revisions = {}


class RealModelSet:
    """Co-located, locally loaded NeMo and CTranslate2 models."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.ready = False
        self.startup_duration_seconds: float | None = None
        self.gpu_type: str | None = None
        self.model_revisions: dict[str, str] = {}
        self._parakeet: Any = None
        self._sbpn: Any = None
        self._translator: TranslatorAdapter | None = None
        self._parakeet_lock = Lock()
        self._sbpn_lock = Lock()

    def load_and_warm(self) -> None:
        import torch
        from nemo.collections.asr.models import ASRModel

        started = time.perf_counter()
        self.ready = False
        manifest_path = self.settings.HF_HOME / "model-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.model_revisions = {
            key: str(value["revision"]) for key, value in manifest["models"].items()
        }
        parakeet_path = self._required_path(manifest, "parakeet", "model_file")
        sbpn_path = self._required_path(manifest, "sbpn", "model_file")
        ct2_path = self._required_path(manifest, "afrinllb", "ct2_path")

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is required for the production model set")
        torch.cuda.reset_peak_memory_stats()
        self._parakeet = ASRModel.restore_from(str(parakeet_path), map_location="cuda")
        sbpn_config = ASRModel.restore_from(str(sbpn_path), return_config=True)
        if getattr(getattr(sbpn_config, "loss", None), "loss_name", None) == "graph_rnnt":
            # The checkpoint's graph_rnnt loss is a training concern and requires k2.
            # Streaming inference uses the CTC decoder below, so instantiate with the
            # built-in PyTorch RNNT loss instead of carrying k2 in the runtime image.
            from omegaconf import open_dict

            with open_dict(sbpn_config.loss):
                sbpn_config.loss.loss_name = "pytorch"
        self._sbpn = ASRModel.restore_from(
            str(sbpn_path), override_config_path=sbpn_config, map_location="cuda"
        )
        self._parakeet.eval().cuda()
        self._sbpn.eval().cuda()
        self._configure_parakeet_streaming()
        self._sbpn.change_decoding_strategy(decoder_type="ctc")
        for model in (self._parakeet, self._sbpn):
            model.freeze()
        self._translator = AfriNLLBTranslator(ct2_path)

        english = self.create_asr("en")
        yoruba = self.create_asr("yo")
        warm_audio = np.zeros(16_000, dtype=np.float32)
        english.infer(warm_audio, final=True)
        yoruba.infer(warm_audio, final=True)
        self._translator.translate("Hello.", "en", "yo", beam_size=1)
        self._translator.translate("Ẹ kú àárọ̀.", "yo", "en", beam_size=1)
        torch.cuda.synchronize()
        self.gpu_type = torch.cuda.get_device_name(0)
        self.startup_duration_seconds = time.perf_counter() - started
        self.ready = True

    def _configure_parakeet_streaming(self) -> None:
        """Apply NeMo's documented unified-model chunk and greedy RNN-T settings."""

        from omegaconf import open_dict

        decoding = self._parakeet.cfg.decoding
        with open_dict(decoding):
            decoding.strategy = "greedy_batch"
            decoding.greedy.loop_labels = True
            decoding.greedy.preserve_alignments = False
            decoding.fused_batch_size = -1
        self._parakeet.change_decoding_strategy(decoding)

        encoder_cfg = self._parakeet.cfg.encoder
        if getattr(encoder_cfg, "att_context_style", None) != "chunked_limited_with_rc":
            raise RuntimeError("Parakeet checkpoint does not expose unified chunked attention")
        feature_stride = float(self._parakeet.cfg.preprocessor.window_stride)
        features_per_second = 1.0 / feature_stride
        subsampling = int(self._parakeet.encoder.subsampling_factor)
        contexts = [
            int(self.settings.ENGLISH_LEFT_CONTEXT_SECONDS * features_per_second / subsampling),
            int(self.settings.ENGLISH_CHUNK_SECONDS * features_per_second / subsampling),
            int(self.settings.ENGLISH_RIGHT_CONTEXT_SECONDS * features_per_second / subsampling),
        ]
        if min(contexts) < 1:
            raise RuntimeError("Parakeet streaming contexts round below one encoder frame")
        self._parakeet.encoder.set_default_att_context_size(att_context_size=contexts)

    def _required_path(self, manifest: dict[str, Any], model: str, key: str) -> Path:
        path = Path(manifest["models"][model][key])
        if not path.exists() or self.settings.HF_HOME not in path.parents:
            raise FileNotFoundError(f"manifest artifact missing for {model}:{key}")
        return path

    def create_asr(self, source_lang: str) -> ASRAdapter:
        if not self.ready and self._parakeet is None:
            raise RuntimeError("models have not been loaded")
        if source_lang == "en":
            return ParakeetStreamingAdapter(
                self._parakeet,
                self._parakeet_lock,
                chunk_seconds=self.settings.ENGLISH_CHUNK_SECONDS,
                right_context_seconds=self.settings.ENGLISH_RIGHT_CONTEXT_SECONDS,
                left_context_seconds=self.settings.ENGLISH_LEFT_CONTEXT_SECONDS,
            )
        return SBPNStreamingAdapter(
            self._sbpn,
            self._sbpn_lock,
            inference_interval_ms=self.settings.YORUBA_INFERENCE_INTERVAL_MS,
            context_seconds=self.settings.YORUBA_CONTEXT_SECONDS,
        )

    @property
    def translator(self) -> TranslatorAdapter:
        if self._translator is None:
            raise RuntimeError("translation model has not been loaded")
        return self._translator

    def gpu_memory(self) -> dict[str, int | str | None]:
        try:
            import torch

            return {
                "gpu_type": self.gpu_type,
                "allocated_bytes": torch.cuda.memory_allocated(),
                "reserved_bytes": torch.cuda.memory_reserved(),
                "max_allocated_bytes": torch.cuda.max_memory_allocated(),
            }
        except (ImportError, RuntimeError):
            return {"gpu_type": self.gpu_type}

    def close(self) -> None:
        self.ready = False
        if self._translator is not None:
            self._translator.close()
        self._translator = None
        self._parakeet = None
        self._sbpn = None
        try:
            import torch

            torch.cuda.empty_cache()
        except (ImportError, RuntimeError):
            pass


def runtime_metadata() -> dict[str, str | None]:
    return {
        "container_id": os.getenv("MODAL_CONTAINER_ID") or platform.node(),
        "git_commit": os.getenv("GIT_COMMIT"),
    }
