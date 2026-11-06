# Model Evaluation

## Methodology

All claims about accuracy are measured on this machine (Ryzen 7 8840HS, 16 GB RAM, CPU inference). No benchmark numbers from other machines are adopted without local verification.

## Test dataset

Self-recorded or appropriately licensed speech, with reference transcripts, covering:
- Normal conversational speech
- Fast and slow speech
- Background noise
- Spoken corrections and filler words
- Repeated words
- Proper nouns, numbers, dates
- Technical and programming terminology

Personal recordings are protected; permission is obtained for any other speakers.

## Recognition metrics

- Word Error Rate (WER)
- Character Error Rate (CER)
- Proper noun accuracy
- Number accuracy
- Processing time; real-time factor (RTF = inference time / audio duration)
- Memory use

## Correction metrics

- Grammar correction accuracy
- Punctuation accuracy
- Self-correction recognition
- Filler removal accuracy
- Meaning preservation
- Unwanted rewriting rate
- Incorrect correction rate

## Results measured on this machine (2026-11-06)

Probe: faster-whisper tiny.int8, CPU, 16 kHz mono, 6.35 s read-aloud reference audio:

| Metric | Value |
|---|---|
| Word Error Rate | 0.000 |
| Audio duration | 6.35 s |
| Inference time | 0.74 s |
| Real-time factor | 0.116 |
| Model load (warm cache) | 1.07 s |
| Model load (cold, incl. ~80 MB download) | 15.32 s |
| Detected language | en (p = 1.00) |

Conclusion: tiny.int8 is comfortably real-time on this CPU. Next: benchmark base and small, then evaluate whisper.cpp on identical audio before selecting the Phase 4 backend.

## Regression suite

Every correction-engine change runs against the existing benchmark dataset. A model improvement must not silently break previously working correction behavior.

## Reporting

An accuracy report lists measured results, strengths, weaknesses, and known failure cases. No accuracy claim is published without this evidence.