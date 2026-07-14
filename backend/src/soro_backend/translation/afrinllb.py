from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Any

LANGUAGE_CODES = {"en": "eng_Latn", "yo": "yor_Latn"}


@dataclass(frozen=True, slots=True)
class TranslationResult:
    text: str
    inference_ms: float


class TranslatorAdapter(ABC):
    @abstractmethod
    def translate(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        *,
        beam_size: int,
        context: tuple[str, ...] = (),
    ) -> TranslationResult: ...

    def close(self) -> None:
        return None


class AfriNLLBTranslator(TranslatorAdapter):
    def __init__(self, model_dir: Path, *, device: str = "cuda") -> None:
        import ctranslate2
        import sentencepiece as spm

        sp_path = model_dir / "sentencepiece.bpe.model"
        if not sp_path.is_file():
            raise FileNotFoundError(f"SentencePiece model is absent: {sp_path.name}")
        self._sp = spm.SentencePieceProcessor(model_file=str(sp_path))
        self._translator = ctranslate2.Translator(
            str(model_dir),
            device=device,
            device_index=0,
            compute_type="float16",
            inter_threads=1,
            intra_threads=1,
        )
        self._lock = Lock()

    def translate(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        *,
        beam_size: int,
        context: tuple[str, ...] = (),
    ) -> TranslationResult:
        source_code = LANGUAGE_CODES[source_lang]
        target_code = LANGUAGE_CODES[target_lang]
        combined = " ".join((*context, text)) if context else text
        inputs = [combined]
        if context:
            inputs.append(" ".join(context))
        encoded = [[source_code, *self._sp.encode(item, out_type=str), "</s>"] for item in inputs]
        started = perf_counter()
        with self._lock:
            outputs: list[Any] = self._translator.translate_batch(
                encoded,
                target_prefix=[[target_code]] * len(encoded),
                beam_size=beam_size,
                max_decoding_length=256,
            )
        hypotheses = [list(output.hypotheses[0]) for output in outputs]
        for tokens in hypotheses:
            if tokens and tokens[0] == target_code:
                tokens.pop(0)
        current_tokens = hypotheses[0]
        if len(hypotheses) == 2:
            context_tokens = hypotheses[1]
            common = 0
            for combined_token, context_token in zip(current_tokens, context_tokens, strict=False):
                if combined_token != context_token:
                    break
                common += 1
            current_tokens = current_tokens[common:]
        translated = self._sp.decode(current_tokens).strip()
        return TranslationResult(translated, (perf_counter() - started) * 1000)

    def close(self) -> None:
        self._translator.unload_model()


class DeterministicFakeTranslator(TranslatorAdapter):
    def __init__(self, *, fail_interim: bool = False, fail_final_once: bool = False) -> None:
        self.fail_interim = fail_interim
        self.fail_final_once = fail_final_once
        self.calls = 0

    def translate(
        self,
        text: str,
        source_lang: str,
        target_lang: str,
        *,
        beam_size: int,
        context: tuple[str, ...] = (),
    ) -> TranslationResult:
        self.calls += 1
        if beam_size == 1 and self.fail_interim:
            raise RuntimeError("injected interim translation failure")
        if beam_size > 1 and self.fail_final_once:
            self.fail_final_once = False
            raise RuntimeError("injected final translation failure")
        prefix = "YO" if target_lang == "yo" else "EN"
        return TranslationResult(f"{prefix}: {text}", 0.1)
