from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

LATENCY_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 5, 10)


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.active_sessions = Gauge(
            "soro_active_sessions", "Current WebSocket sessions", registry=self.registry
        )
        self.connection_attempts = Counter(
            "soro_connection_attempts_total",
            "WebSocket connection attempts",
            registry=self.registry,
        )
        self.reconnects = Counter(
            "soro_reconnects_total", "Sessions started with resume context", registry=self.registry
        )
        self.asr_partials = Counter(
            "soro_asr_partials_total", "ASR partial events", ["language"], registry=self.registry
        )
        self.asr_finals = Counter(
            "soro_asr_finals_total", "ASR final events", ["language"], registry=self.registry
        )
        self.translation_partials = Counter(
            "soro_translation_partials_total",
            "Translation partial events",
            ["direction"],
            registry=self.registry,
        )
        self.translation_finals = Counter(
            "soro_translation_finals_total",
            "Translation final events",
            ["direction"],
            registry=self.registry,
        )
        self.queue_overflows = Counter(
            "soro_queue_overflows_total",
            "Bounded queue overflows",
            ["queue"],
            registry=self.registry,
        )
        self.model_failures = Counter(
            "soro_model_failures_total", "Model failures", ["model", "code"], registry=self.registry
        )
        self.session_duration = Histogram(
            "soro_session_duration_seconds",
            "WebSocket session duration",
            buckets=(1, 5, 15, 30, 60, 120, 300, 600, 1200, 3600),
            registry=self.registry,
        )
        self.time_to_first_partial = Histogram(
            "soro_time_to_first_asr_partial_seconds",
            "Time to first ASR partial",
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.time_to_first_translation = Histogram(
            "soro_time_to_first_translation_seconds",
            "Time to first translation",
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.asr_latency = Histogram(
            "soro_asr_inference_seconds",
            "ASR model execution duration",
            ["language"],
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.translation_latency = Histogram(
            "soro_translation_inference_seconds",
            "Translation model execution duration",
            ["direction", "final"],
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.end_to_end_latency = Histogram(
            "soro_end_to_end_seconds",
            "Audio-to-event processing duration",
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.real_time_factor = Histogram(
            "soro_asr_real_time_factor",
            "ASR inference duration divided by audio duration",
            ["language"],
            buckets=(0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1, 1.5, 2, 4),
            registry=self.registry,
        )

    def render(self) -> bytes:
        return generate_latest(self.registry)
