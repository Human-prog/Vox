# Performance

## Targets (to be set after benchmarking on this hardware)

- Start-to-recording latency
- End-of-speech detection latency
- Transcription time per segment (RTF target: under 1.0 for dictation responsiveness)
- Correction time
- Final insertion time
- Application startup time
- Model loading time
- Idle memory use

## Memory budget (16 GB machine)

- One transcription model resident at a time
- Optional local AI model (e.g. phi4-mini, 2.5 GB) loaded only on demand
- Audio held in memory only during processing
- Long dictation sessions use rolling segments, not growing buffers

## Measurements recorded per release

- Cold start time
- Model load time (tiny / base / small)
- Per-segment transcription RTF
- Peak RSS during dictation
- Idle RSS in tray

Targets are concrete numbers after Phase 4 benchmarks, not estimates.