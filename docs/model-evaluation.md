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

## Model comparison plan

Compare faster-whisper (tiny / base / small, int8) and whisper.cpp (quantized GGML) on identical audio samples, measuring WER, RTF, and peak RAM on this CPU. Select the model/backend that meets real-time dictation latency within the 16 GB memory budget — not the largest model.

## Regression suite

Every correction-engine change runs against the existing benchmark dataset. A model improvement must not silently break previously working correction behavior.

## Reporting

An accuracy report lists measured results, strengths, weaknesses, and known failure cases. No accuracy claim is published without this evidence.