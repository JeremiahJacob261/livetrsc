from __future__ import annotations

from soro_backend.asr.stability import PartialStabilityTracker, longest_common_prefix


def test_longest_common_prefix_is_token_based() -> None:
    assert longest_common_prefix(["ẹ", "kú", "àárọ̀"], ["ẹ", "kú", "alẹ́"]) == ["ẹ", "kú"]


def test_two_consecutive_hypotheses_become_stable() -> None:
    tracker = PartialStabilityTracker(stability_ms=700)
    first = tracker.update("ẹ kú àárọ̀", now=1.0)
    second = tracker.update("ẹ kú àárọ̀", now=1.1)
    assert first is not None and first.stable_text == ""
    assert second is not None and second.stable_text == "ẹ kú àárọ̀"
    assert second.revision > first.revision


def test_timer_stability_and_no_duplicate_final() -> None:
    tracker = PartialStabilityTracker(stability_ms=700)
    tracker.update("hello world", now=1.0)
    stable = tracker.update("hello world", now=1.8)
    assert stable is not None and stable.stable_text == "hello world"
    assert tracker.finalize() == "hello world"
    assert tracker.finalize() == ""
