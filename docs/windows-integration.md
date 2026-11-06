# Windows Integration

## Goals

- Configurable global hotkey (push-to-talk first, optional toggle later)
- Floating recording indicator (ready / recording / processing / completed / error)
- Text insertion into the active field of any Windows application
- Focus preservation: text goes to the intended field, never elsewhere
- Undo of the most recent insertion where possible

## Global hotkey

Registered via documented Windows hotkey registration (`RegisterHotKey`). No system-wide keyboard recording or keylogging. Hotkey configurable in settings.

## Floating overlay

Small always-on-top indicator showing recording state. State is unmistakable; positionable and disableable by the user.

## Text insertion approaches evaluated

| Approach | Pros | Cons | Verdict |
|---|---|---|---|
| **TSF (Text Services Framework)** | Microsoft-recommended API; used by Voice Access / Win+H; clean insertion into TSF-aware apps | Requires an in-process COM text service (TIP) loaded in every target app — a separate, signed, per-architecture DLL project | Researched; not Phase 1 |
| **SendInput (keyboard simulation)** | Simple, works in most editable fields | Blocked by UIPI into elevated/admin windows; modifier-key state can corrupt output; no undo integration | Primary candidate for Phase 1 with honest failure reporting |
| **Clipboard + restore** | Works broadly; no injection complexity | Transiently disturbs clipboard; race with target app paste behavior | Fallback with clipboard restoration |

Phase 1 insertion: clipboard-based insertion with clipboard restoration, with SendInput as a documented alternative. The app never continually monitors or stores clipboard contents.

## Focus preservation

Captures the foreground window handle before dictation, verifies focus has not changed before inserting, handles cursor position, selected text, Unicode, multiline content, and unsupported fields gracefully. Never sends text to a different application because focus changed mid-dictation.

## Compatibility testing (Phase 9)

Notepad, browser text fields, word processors, messaging apps, code editors, terminals. Limitations documented.

## Privacy

Application identity collected only by default. Surrounding-text reading via UI Automation is opt-in. No screenshots by default. No system-wide keylogging.