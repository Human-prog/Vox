"""Phase 8 — application-aware formatting tests (Req #8).

Covers:
- classify_app / detect_foreground_app classification
- format_transcript section-prefix behavior per profile
- ContextualFormatter: default profile, overrides, auto_apply, suggestions
- Context-aware profile nudges from surrounding text (opt-in, ctypes only)
- TextContextReader: graceful empty-context fallback
"""

from __future__ import annotations

import sys

sys.path.insert(0, "src")

from vox.formatting.context_reader import TextContext, TextContextReader, text_context_reader
from vox.formatting.formatter import ContextualFormatter
from vox.formatting.interface import (
    APP_ALIASES,
    BUILTIN_PROFILES,
    DetectedApp,
    classify_app,
    detect_foreground_app,
    format_transcript,
)

PASS = 0
FAIL = 0


def check(name: str, cond: bool) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {name}")
    else:
        FAIL += 1
        print(f"FAIL - {name}")


# ---------------------------------------------------------------------------
# classify_app
# ---------------------------------------------------------------------------
print("\n== classify_app ==")

check("Slack -> chat", classify_app("Slack - Workspace", APP_ALIASES) == "chat")
check("Discord -> chat", classify_app("Discord", APP_ALIASES) == "chat")
check("Telegram -> chat (keyword)", classify_app("Telegram Desktop", APP_ALIASES) == "chat")
check("VS Code -> dev", classify_app("VS Code", APP_ALIASES) == "dev")
check("PyCharm -> dev", classify_app("PyCharm Community", APP_ALIASES) == "dev")
check("vim -> dev", classify_app("vim - README.md", APP_ALIASES) == "dev")
check("Microsoft Word -> office", classify_app("Microsoft Word", APP_ALIASES) == "office")
check("Outlook -> office", classify_app("Outlook", APP_ALIASES) == "office")
check("Calculator -> system", classify_app("Calculator", APP_ALIASES) == "system")
check("Notepad -> system", classify_app("Notepad", APP_ALIASES) == "system")
check("Chrome -> browsers", classify_app("Google Chrome", APP_ALIASES) == "browsers")
check("Firefox -> browsers", classify_app("Mozilla Firefox", APP_ALIASES) == "browsers")
check("Unknown app -> None", classify_app("UnknownAppFrobnicate", APP_ALIASES) is None)
check("Empty title -> None", classify_app("", APP_ALIASES) is None)


# ---------------------------------------------------------------------------
# format_transcript — section prefix per profile
# ---------------------------------------------------------------------------
print("\n== format_transcript ==")

chat = BUILTIN_PROFILES["chat"]
dev = BUILTIN_PROFILES["dev"]
plain = BUILTIN_PROFILES["default"]

check("chat prefixes heading lines",
      format_transcript("Meeting notes\nThis is a sentence.", chat)
      == "# Meeting notes\nThis is a sentence.")
check("chat does not prefix body sentences",
      "This is a sentence." in format_transcript("This is a sentence.", chat))
check("dev prefixes heading-like lines",
      format_transcript("main()\n    pass", dev) == "// main()\n        pass")
check("dev prefixes short header lines",
      format_transcript("x = 1", dev).strip() == "// x = 1")
check("dev keeps existing comment markers",
      format_transcript("// config\nx = 1", dev).splitlines()[0].strip() == "// config")
check("plain passes text through unchanged",
      format_transcript("Hello, world.\nSecond line.", plain)
      == "Hello, world.\nSecond line.")
check("empty text -> empty string", format_transcript("", plain) == "")
check("default profile is plain",
      BUILTIN_PROFILES["default"] is plain)


# ---------------------------------------------------------------------------
# ContextualFormatter
# ---------------------------------------------------------------------------
print("\n== ContextualFormatter ==")

fmt = ContextualFormatter()  # disabled by default
r = fmt.format("hello world")
check("disabled formatter passes text through", r.formatted_text == "hello world")
check("disabled formatter reports plain profile", r.profile_applied == "plain")
check("original/corrected echoed", r.original_transcript == "hello world"
      and r.corrected_text == "hello world")

# profile override still applies formatting when formatter is enabled
fmt.enabled = True
r = fmt.format("Meeting notes", profile_override=chat)
check("profile override applies", r.formatted_text == "# Meeting notes")
check("profile override reported", r.profile_applied == "chat")

# auto_apply => no suggestions
fmt.auto_apply = True
check("auto_apply suppresses suggestions", fmt.should_show_suggestion(r) is False)

# auto_apply off => suggestion when output changes
fmt.auto_apply = False
check("suggestion when formatting changes output",
      fmt.should_show_suggestion(r) is True)
check("no suggestion when output unchanged",
      fmt.should_show_suggestion(fmt.format("Hello, world.", plain)) is False)

# detect_foreground_app never crashes; always returns a profile
app = detect_foreground_app()
check("detect_foreground_app returns DetectedApp",
      isinstance(app, DetectedApp) and app.profile is not None)


# ---------------------------------------------------------------------------
# Context-aware profile nudges from surrounding text
# ---------------------------------------------------------------------------
print("\n== context nudges ==")


class FakeReader(TextContextReader):
    def __init__(self, context: TextContext) -> None:
        self._context = context

    def read_context(self) -> TextContext:  # type: ignore[override]
        return self._context


# Fenced code block nearby -> dev profile
reader = FakeReader(TextContext(surrounding_before="```python\nprint(1)\n```"))
fmt2 = ContextualFormatter(reader=reader, read_surrounding_text=True)
r = fmt2.format("x = 1")
check("code fence nudges to dev profile", r.profile_applied == "code")
check("code fence nudges dev category", r.category_applied == "dev")

# Markdown heading nearby -> chat profile
reader = FakeReader(TextContext(surrounding_before="# Notes\n"))
fmt3 = ContextualFormatter(reader=reader, read_surrounding_text=True)
r = fmt3.format("Meeting notes")
check("markdown heading nudges to chat profile", r.profile_applied == "chat")

# Explicit override beats context nudge
reader = FakeReader(TextContext(surrounding_before="```python\n"))
fmt4 = ContextualFormatter(reader=reader, read_surrounding_text=True)
r = fmt4.format("x = 1", profile_override=chat)
check("override beats context nudge", r.formatted_text == "# x = 1")

# Surrounding text disabled -> no reader call, default profile
calls = []
reader = FakeReader(TextContext(surrounding_before="```python\n"))
fmt5 = ContextualFormatter(reader=reader, read_surrounding_text=False)
r = fmt5.format("x = 1")
check("read_surrounding_text off keeps default profile", r.profile_applied == "plain")

# Reader failure is swallowed
class BrokenReader(TextContextReader):
    def read_context(self) -> TextContext:  # type: ignore[override]
        raise RuntimeError("COM exploded")

fmt6 = ContextualFormatter(reader=BrokenReader(), read_surrounding_text=True)
r = fmt6.format("x = 1")
check("broken reader does not break formatting", r.formatted_text == "x = 1")

# Empty context -> no nudge
fmt7 = ContextualFormatter(reader=text_context_reader, read_surrounding_text=True)
r = fmt7.format("plain sentence here.")
check("empty context keeps default profile", r.profile_applied == "plain")


# ---------------------------------------------------------------------------
# TextContext / reader
# ---------------------------------------------------------------------------
print("\n== TextContext ==")

check("empty context has no context", not TextContext().has_context)
check("context with text is detected",
      TextContext(surrounding_before="hello").has_context)
check("total_length sums all parts", TextContext(
    surrounding_before="ab", surrounding_after="cd", selected_text="ef"
).total_length == 6)
check("reader returns TextContext by default",
      isinstance(text_context_reader.read_context(), TextContext))

print(f"\nPhase 8 results: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
