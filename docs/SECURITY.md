# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| 1.0.0   | ✅        |

## Reporting a Vulnerability

Project Vox is a local-first, privacy-first desktop application. No data leaves your machine
for core features, and no telemetry is collected. If you discover a security issue:

1. **Do not** create a public GitHub issue.
2. Email details to the project maintainer (see repository contact).
3. Include: affected version, steps to reproduce, and potential impact.

## Security Design

- **No network access for core features:** All transcription and correction run offline.
- **Microphone recording disabled by default:** Explicit user opt-in required via Admin Console.
- **Audio in memory only:** Audio buffers are zeroed immediately after processing; nothing is
  written to disk unless you explicitly enable transcript history.
- **Encryption at rest:** Voice data and personal dictionary stored locally are encrypted with
  Fernet keys managed under `%LOCALAPPDATA%\Project Vox\config\voice.key`.
- **No keylogging:** Only the registered global hotkey (e.g. `Ctrl+Shift+V`) is captured via
  Win32 `RegisterHotKey` — never all keystrokes.
- **No clipboard monitoring:** Clipboard is restored after text insertion; not continuously monitored.
