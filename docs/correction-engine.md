# Correction Engine

## Design principle

The correction engine is a separate module from the speech recognition engine. It receives a plain transcript and returns a corrected transcript with an audit trail. Changing the ASR backend never requires changes here.

## Pipeline (deterministic layers)

```
Raw Transcript
      |
      v
Normalization
      |
      v
Speech Disfluency Analysis
      |
      v
Self-Correction Detection
      |
      v
Grammar and Punctuation
      |
      v
Contextual Validation
      |
      v
Final Transcript
```

Every transformation is identifiable: original segment, applied rule, changed span, confidence.

## Layer 1 — Normalization

Whitespace collapse, quote/apostrophe normalization, digit styling per profile, artifact removal from ASR output (repeated header tokens, etc.).

## Layer 2 — Filler-word detection

Configurable removal of: um, uh, like (filler use), you know, basically (unnecessary). Not removed when they carry meaning or emphasis. User-selectable per word.

## Layer 3 — Repetition handling

Accidental repetitions corrected: "that that" -> "that", "can can" -> "can". Meaningful repetition (rhetorical, poetic, emphasis) preserved.

## Layer 4 — Spoken self-correction detection

Recognizes replacement intent:

- "Schedule the meeting for Tuesday. Actually, make that Wednesday." -> "Schedule the meeting for Wednesday."
- "The project is due on Monday, no, Thursday." -> "The project is due on Thursday."
- Trigger phrases: actually, I mean, no wait, change that to, scratch that, let me rephrase, rather than that, I meant to say

Safeguards: the replaced span must be identifiable nearby; "actually" used as emphasis ("actually, I agree") is not treated as correction intent. Contextual safeguards prevent blind deletion.

## Layer 5 — Grammar and punctuation

Subject-verb agreement, sentence structure, punctuation, capitalization, missing/misplaced punctuation. Writing style is not changed unless the user selects a profile that requests it.

## Layer 6 — Sentence reconstruction

Limited reconstruction of fragmented spoken speech. Preserves meaning, names, numbers, dates, technical terms, intent. Never invents information.

## Correction safety

Confidence system: each change scored. When uncertain:
- Preserve original wording
- Avoid aggressive rewriting
- Flag questionable sections
- Never silently replace uncertain names, numbers, or technical terminology

## Comparison with AI correction (Phase 6)

Deterministic output vs local-AI output compared; system selects the safest version. If the local model is unavailable, deterministic correction alone still works fully.