# Audio Pipeline

## Requirements

- Enumerate and select microphones; detect default device
- Monitor input device arrival/removal; handle failure gracefully
- Record, stop, cancel; manage in-memory buffers
- Normalize levels, resample, convert to mono, detect clipping and silence
- Original audio buffer remains available during processing
- No automatic disk storage of recordings

## Design (Windows)

Capture uses **WASAPI** through Python `sounddevice`, which presents Windows shared-mode endpoints. Device indices are resolved at runtime; the default input device is selected unless the user chooses another.

Observed devices on this machine (default input = index 1, "Microphone Array (AMD Audio Device)", 44.1 kHz, 2 channels):

| Index | Device | Channels | Default rate |
|---|---|---|---|
| 0 | Microsoft Sound Mapper - Input | 2 | 44100 |
| 1 | Microphone Array (AMD Audio Device) | 2 | 44100 |
| 5 | Primary Sound Capture Driver | 2 | 44100 |
| 6 | Microphone Array (AMD Audio Device) | 2 | 48000 |
| 20 | Microphone (Realtek HD Audio Mic input) | 2 | 44100 |
| 16 | Stereo Mix (Realtek HD Audio) | 2 | 48000 |
| ... | (and others) | | |

## Processing chain

1. Capture callback writes interleaved float32 PCM to a lock-free ring buffer.
2. Consumer reads chunks, downsamples channels to mono (average), resamples to 16 kHz (whisper-native rate) using a quality resampler.
3. Peak/RMS level computed per chunk for the input-level meter and clipping detection (sample magnitude ≥ 1.0 or sustained near-full-scale).
4. Silence gate feeds VAD; speech segments are padded by ~250 ms on each side to preserve word boundaries.
5. Segment audio is handed to the transcription engine as float32 numpy arrays at 16 kHz mono — never written to disk unless the user explicitly enables history/audio retention.

## Constraints for this hardware

- 16 kHz mono float32 = ~32 KB/s — trivial for 16 GB RAM
- Multi-minute recordings stay entirely in memory; long sessions buffer to rolling segments only
- Device changes mid-session: stop current stream, re-enumerate, prompt user to reselect

## Test scenarios (Phase 2)

Multiple microphones, microphone disconnection, no microphone present, silent input, very quiet input, clipped audio, long recordings, cancellation.