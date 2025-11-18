from __future__ import annotations

"""
Filler‑aware interrupt handler for real‑time speech agents.

This module is intentionally framework‑agnostic so it can be dropped
into a LiveKit Agents branch and wired into the transcription / TTS
event loop without touching LiveKit's core VAD logic.
"""

from dataclasses import dataclass
from enum import Enum, auto
from threading import RLock
from typing import Callable, Iterable, List, Optional, Sequence, Set
import logging
import string


log = logging.getLogger(__name__)


class InterruptType(Enum):
    """Classification returned by the handler."""

    BACKGROUND = auto()
    FILLER_WHILE_AGENT_SPEAKING = auto()
    REAL_INTERRUPT = auto()
    NORMAL_SPEECH_WHILE_AGENT_QUIET = auto()


@dataclass
class TranscriptionSegment:
    """
    Minimal transcription segment the handler needs.

    Adapt this to your ASR event structure in LiveKit, e.g.:
      - text: recognized text for this segment
      - is_final: whether the ASR engine marked this as final
      - confidence: aggregate confidence for the segment (0–1)
    """

    text: str
    is_final: bool = True
    confidence: Optional[float] = None


class FillerInterruptHandler:
    """
    Distinguish filler noise from meaningful user interruptions.

    Key behaviors:
    - When the agent *is speaking*:
        * Segments that contain only configured filler words / phrases
          above the confidence threshold are ignored.
        * Segments that contain at least one non‑filler token are
          treated as real interruptions.
    - When the agent is *quiet*:
        * All speech above the confidence threshold is passed through
          as normal user speech, even if it consists only of fillers.
    """

    def __init__(
        self,
        *,
        ignored_words: Sequence[str] | None = None,
        ignored_phrases: Sequence[str] | None = None,
        agent_is_speaking: Callable[[], bool],
        min_confidence: float = 0.5,
    ) -> None:
        """
        Args:
            ignored_words:
                Individual words (e.g. ["uh", "umm", "hmm", "haan"])
                that should be ignored *only while the agent speaks*.
            ignored_phrases:
                Full phrases treated as fillers, e.g. ["you know"].
            agent_is_speaking:
                Callback that must return True while the agent's TTS
                audio is playing and False otherwise.
            min_confidence:
                Segments below this ASR confidence are treated as
                background noise and ignored.
        """

        if agent_is_speaking is None:
            raise ValueError("agent_is_speaking callback is required")

        self._agent_is_speaking = agent_is_speaking
        self._min_confidence = float(min_confidence)
        self._lock = RLock()

        self._ignored_words: Set[str] = set()
        self._ignored_phrases: Set[str] = set()

        if ignored_words:
            self.update_ignored_words(ignored_words)
        if ignored_phrases:
            self.update_ignored_phrases(ignored_phrases)

    # ------------------------------------------------------------------
    # Configuration (thread‑safe)
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize(text: str) -> str:
        """Lowercase and strip punctuation / extra whitespace."""

        text = text.lower()
        table = str.maketrans({ch: " " for ch in string.punctuation})
        text = text.translate(table)
        return " ".join(text.split())

    def update_ignored_words(self, words: Iterable[str]) -> None:
        """Replace the set of filler words at runtime."""

        normalized = {self._normalize(w) for w in words if w.strip()}
        with self._lock:
            self._ignored_words = normalized
        log.info("Updated ignored filler words: %s", sorted(normalized))

    def update_ignored_phrases(self, phrases: Iterable[str]) -> None:
        """Replace the set of filler phrases at runtime."""

        normalized = {self._normalize(p) for p in phrases if p.strip()}
        with self._lock:
            self._ignored_phrases = normalized
        log.info("Updated ignored filler phrases: %s", sorted(normalized))

    # ------------------------------------------------------------------
    # Core classification
    # ------------------------------------------------------------------

    def classify(self, segment: TranscriptionSegment) -> InterruptType:
        """
        Classify a transcription segment.

        This function is synchronous and cheap so it can be called
        directly from LiveKit's transcription callback.
        """

        confidence = 1.0 if segment.confidence is None else segment.confidence
        if confidence < self._min_confidence:
            log.debug(
                "Ignoring low‑confidence segment: %.2f '%s'",
                confidence,
                segment.text,
            )
            return InterruptType.BACKGROUND

        normalized = self._normalize(segment.text)
        if not normalized:
            return InterruptType.BACKGROUND

        tokens: List[str] = normalized.split()

        # Agent quiet → treat everything as user speech
        if not self._agent_is_speaking():
            log.debug("Agent quiet; normal user speech: '%s'", segment.text)
            return InterruptType.NORMAL_SPEECH_WHILE_AGENT_QUIET

        # Agent speaking: decide whether this is filler or a real interrupt
        with self._lock:
            ignored_words = set(self._ignored_words)
            ignored_phrases = set(self._ignored_phrases)

        # Phrase‑level check first
        if normalized in ignored_phrases:
            log.info("Ignored filler phrase while speaking: '%s'", segment.text)
            return InterruptType.FILLER_WHILE_AGENT_SPEAKING

        # Word‑level check: if *all* tokens are in the ignored set,
        # treat as filler‑only.
        non_filler_tokens = [t for t in tokens if t not in ignored_words]

        if not non_filler_tokens:
            log.info("Ignored filler words while speaking: '%s'", segment.text)
            return InterruptType.FILLER_WHILE_AGENT_SPEAKING

        # Mixed filler + real content → real interruption
        log.info("Valid interruption detected: '%s'", segment.text)
        return InterruptType.REAL_INTERRUPT


__all__ = ["InterruptType", "TranscriptionSegment", "FillerInterruptHandler"]

