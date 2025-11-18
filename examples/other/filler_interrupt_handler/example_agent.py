"""
Demonstration script for the filler‑aware interrupt handler.

This is **not** a full LiveKit agent; instead it shows how to plug
`FillerInterruptHandler` into a speech loop and validates the logic
against the scenarios described in the salescode prompt.

You can run this file directly:

    python example_agent.py
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable, List

from interrupt_handler import (
    FillerInterruptHandler,
    InterruptType,
    TranscriptionSegment,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("example_agent")


class MockTTS:
    """Minimal stand‑in for a TTS engine with a speaking flag."""

    def __init__(self) -> None:
        self._speaking: bool = False

    def start(self) -> None:
        self._speaking = True

    def stop(self) -> None:
        self._speaking = False

    def is_speaking(self) -> bool:
        return self._speaking


@dataclass
class Scenario:
    description: str
    agent_speaking: bool
    text: str
    confidence: float
    expected: InterruptType


def run_scenarios() -> None:
    tts = MockTTS()
    handler = FillerInterruptHandler(
        ignored_words=["uh", "umm", "hmm", "haan"],
        agent_is_speaking=tts.is_speaking,
        min_confidence=0.5,
    )

    scenarios: List[Scenario] = [
        Scenario(
            description="User filler while agent speaks → ignore",
            agent_speaking=True,
            text="uh hmm umm",
            confidence=0.9,
            expected=InterruptType.FILLER_WHILE_AGENT_SPEAKING,
        ),
        Scenario(
            description="Real interruption while agent speaks → stop",
            agent_speaking=True,
            text="wait one second",
            confidence=0.95,
            expected=InterruptType.REAL_INTERRUPT,
        ),
        Scenario(
            description="Mixed filler + command while speaking → stop",
            agent_speaking=True,
            text="umm okay stop",
            confidence=0.95,
            expected=InterruptType.REAL_INTERRUPT,
        ),
        Scenario(
            description="Filler while agent quiet → normal speech",
            agent_speaking=False,
            text="umm",
            confidence=0.9,
            expected=InterruptType.NORMAL_SPEECH_WHILE_AGENT_QUIET,
        ),
        Scenario(
            description="Low‑confidence mumble → background",
            agent_speaking=True,
            text="hmm yeah",
            confidence=0.2,
            expected=InterruptType.BACKGROUND,
        ),
    ]

    for idx, s in enumerate(scenarios, start=1):
        if s.agent_speaking:
            tts.start()
        else:
            tts.stop()

        seg = TranscriptionSegment(text=s.text, confidence=s.confidence)
        result = handler.classify(seg)

        outcome = "OK" if result is s.expected else "MISMATCH"
        log.info(
            "Scenario %d: %s\n"
            "  agent_speaking=%s text=%r conf=%.2f\n"
            "  expected=%s, got=%s → %s",
            idx,
            s.description,
            s.agent_speaking,
            s.text,
            s.confidence,
            s.expected.name,
            result.name,
            outcome,
        )


if __name__ == "__main__":
    run_scenarios()

