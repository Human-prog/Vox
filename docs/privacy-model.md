# Privacy Model

## Default behavior

- Local transcription only; local correction where practical
- No required cloud service, no automatic telemetry, no automatic upload
- No background audio collection; no hidden recording
- No permanent audio retention by default
- Optional transcript history, off by default

## Audio retention

Raw audio is held in memory during processing and released after completion whenever practical. Recordings are not saved to disk unless the user explicitly enables a feature requiring it.

## Transcript retention

Default: no permanent transcript history. Users may enable dictation history deliberately. History can be viewed, deleted per-entry, or cleared entirely.

## Context permissions

- No screenshots by default
- No unrestricted screen reading
- No hidden application monitoring
- No system-wide keylogging
- Explicit permission required to read surrounding text from the focused field (opt-in)
- Transparent recording indicator whenever the microphone is active

## Personalization

Personal dictionary and learned corrections stored locally, never uploaded, never used for external model training. Users can delete all personalization data and reset the application.

## Data accessed (documented)

1. Microphone audio (only during explicit dictation)
2. Foreground application identity (optional, for context profiles)
3. Surrounding text at the insertion point (opt-in only)
4. User settings, dictionary, optional history (all local)

## User controls

1. Process locally (always)
2. Save no transcripts (default)
3. Save optional dictation history
4. Enable/disable application detection
5. Enable/disable focused text context
6. Delete personalization data
7. Reset the application