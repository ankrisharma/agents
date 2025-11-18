# LiveKit Filler‑Aware Interrupt Handler (Salescode Task)

This folder contains a framework‑agnostic implementation of the **filler vs. real interruption handler** described in the Salescode / LiveKit Agents challenge. You can drop the core module into a `feature/livekit-interrupt-handler-<yourname>` branch of your fork and wire it into the existing voice agent without touching LiveKit's VAD code.

---

## What Changed

- Added `interrupt_handler.py`:
  - `TranscriptionSegment` dataclass to represent minimal ASR output (`text`, `is_final`, `confidence`).
  - `InterruptType` enum to classify each segment as:
    - `BACKGROUND`
    - `FILLER_WHILE_AGENT_SPEAKING`
    - `REAL_INTERRUPT`
    - `NORMAL_SPEECH_WHILE_AGENT_QUIET`
  - `FillerInterruptHandler` class that:
    - Accepts a configurable `ignored_words` list (e.g. `["uh", "umm", "hmm", "haan"]`) and optional `ignored_phrases` list.
    - Uses a user‑supplied `agent_is_speaking()` callback so it acts as a thin extension layer on top of LiveKit's existing VAD / TTS logic.
    - Applies a `min_confidence` threshold to filter out low‑confidence background mumbling.
    - Is safe to update at runtime via `update_ignored_words()` / `update_ignored_phrases()` with a thread lock.
- Added `example_agent.py`:
  - Small, dependency‑free harness with a `MockTTS` class used to simulate the agent speaking or staying quiet.
  - Replays the example scenarios from the prompt (filler while speaking, real interruptions, mixed filler + commands, low‑confidence background) and logs the classification result for each.

---

## How to Integrate with LiveKit Agents

In your LiveKit Agents fork (inside the appropriate voice agent module), you can wire the handler into the transcription event loop roughly as follows:

```python
from interrupt_handler import (
    FillerInterruptHandler,
    InterruptType,
    TranscriptionSegment,
)

# Assume you already have some TTS engine that exposes `is_speaking()`.
tts_engine = ...

filler_handler = FillerInterruptHandler(
    ignored_words=["uh", "umm", "hmm", "haan"],
    ignored_phrases=["you know", "haan yeah"],
    agent_is_speaking=tts_engine.is_speaking,
    min_confidence=0.5,
)

async def on_transcription(asr_event) -> None:
    # Adapt this to your ASR / LiveKit event shape
    segment = TranscriptionSegment(
        text=asr_event.text,
        is_final=getattr(asr_event, "is_final", True),
        confidence=getattr(asr_event, "confidence", None),
    )

    classification = filler_handler.classify(segment)

    if classification is InterruptType.BACKGROUND:
        # Ignore noise entirely.
        return

    if classification is InterruptType.FILLER_WHILE_AGENT_SPEAKING:
        # Agent continues speaking; we do not cut TTS.
        return

    # For REAL_INTERRUPT (agent speaking) or NORMAL_SPEECH_WHILE_AGENT_QUIET,
    # route the text to your existing agent pipeline (NLP / tools / etc.)
    await handle_user_utterance(asr_event.text)
```

This approach keeps LiveKit's VAD untouched: your agent still subscribes to the same transcription stream, but inserts a classification layer before deciding whether to pause/stop TTS or to treat input as background.

---

## What Works (Manually Verified)

- Filler words like `"uh", "umm", "hmm", "haan"` spoken **while the agent is speaking** are ignored and do **not** trigger an interruption.
- The same fillers spoken **while the agent is quiet** are treated as normal user speech (`NORMAL_SPEECH_WHILE_AGENT_QUIET`), so the agent can still respond if you want it to.
- Mixed utterances such as `"umm okay stop"` while the agent is speaking are classified as `REAL_INTERRUPT` because there is at least one non‑filler token.
- A confidence gate via `min_confidence` lets you suppress low‑confidence background noise (e.g. `"hmm yeah"` mumbled in the background).
- You can update the ignore lists during runtime without restarting the agent by calling `update_ignored_words()` / `update_ignored_phrases()`.

---

## Known Issues / Edge Cases

- The example is intentionally decoupled from the LiveKit SDK; you still need to import the module into your LiveKit Agents branch and attach it to the actual transcription callback for a fully working agent.
- Phrase‑level filler handling is based on **exact normalized phrase matches** (e.g. `"you know"`). More advanced language‑specific heuristics (stemming, phonetic matching, etc.) are out of scope but can be layered on top.
- Multi‑language filler detection is supported via configuration (you can pass Hindi + English fillers into `ignored_words` / `ignored_phrases`), but there is no built‑in language detection—your ASR must already output the text in the script/language you care about.

---

## Steps to Test

1. Create / activate a Python environment (e.g. Python 3.10+).
2. From this folder, run:
   ```bash
   python example_agent.py
   ```
3. Inspect the log output:
   - Scenarios where the agent is *speaking* and the user says only fillers should log `FILLER_WHILE_AGENT_SPEAKING`.
   - Commands like `"wait one second"` or `"umm okay stop"` while speaking should log `REAL_INTERRUPT`.
   - Fillers while the agent is quiet should log `NORMAL_SPEECH_WHILE_AGENT_QUIET`.
   - Low‑confidence background segments should be logged as `BACKGROUND`.
4. In your LiveKit Agents fork, drop `interrupt_handler.py` into an appropriate package (for example under `livekit/agents/voice/`) and wire it into the transcription callback as shown above.
5. Run your existing agent example (e.g. a voice assistant) and verify that:
   - The agent keeps speaking through `"uh" / "umm" / "hmm"` from the user.
   - The agent **immediately stops** or pauses when genuine commands like `"stop"` / `"wait"` appear in the same stream.

---

## Environment Details

- Language: Python 3 (tested locally with 3.10+).
- Dependencies: Standard library only (`dataclasses`, `enum`, `logging`, `threading`, `typing`, `string`).
- No changes to LiveKit SDK or VAD internals are required—this module is an extension layer that can live entirely in your agent code.

