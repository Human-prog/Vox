"""Phase 8 — Context-aware formatting: app detection, text context, formatting profiles.

Detects the foreground Windows application so dictation can apply
appropriate formatting (Markdown for chat apps, code formatting for IDEs,
plain text elsewhere). All detection is local and opt-in — nothing
leaves the machine without explicit user consent.
"""

from __future__ import annotations

import ctypes
import re
from dataclasses import dataclass, field
from typing import Optional

from vox.core.logging import get_logger

logger = get_logger("formatting")

# Windows app ID mapping for well-known applications.
# Keys are short identifiers; values are full display names.
APP_ALIASES: dict[str, str] = {
    "notepad": "Notepad",
    "wordpad": "WordPad",
    "explorer": "File Explorer",
    "calc": "Calculator",
    "paint": "Paint",
    "gedit": "GNOME Text Editor",
    "code": "VS Code",
    "sublime": "Sublime Text",
    "vim": "Vim",
    "emacs": "Emacs",
    "idea": "IntelliJ IDEA",
    "pycharm": "PyCharm",
    "intellij": "IntelliJ IDEA",
    "visualstudio": "Visual Studio",
    "vs2019": "Visual Studio 2019",
    "vs2022": "Visual Studio 2022",
    "vscode": "VS Code",
    "slack": "Slack",
    "discord": "Discord",
    "teams": "Microsoft Teams",
    "outlook": "Outlook",
    "onedrive": "OneDrive",
    "powerpoint": "PowerPoint",
    "excel": "Excel",
    "word": "Microsoft Word",
    "browser": "Google Chrome",
    "edge": "Microsoft Edge",
    "firefox": "Mozilla Firefox",
    "thunderbird": "Mozilla Thunderbird",
    "winword": "Microsoft Word",
    "wpp": "PowerPoint",
    "et": "Excel",
}

# Category labels for grouping apps into formatting profiles
CATEGORY_LABELS: dict[str, str] = {
    "chat": "Chat & Social",
    "dev": "Development Tools",
    "office": "Office & Productivity",
    "system": "System Utilities",
    "browsers": "Web Browsers",
}


def classify_app(window_title: str, app_aliases: dict[str, str]) -> Optional[str]:
    """Classify a window title into one of five categories.

    Returns one of: 'chat', 'dev', 'office', 'system', 'browsers',
    or None if unrecognized.
    """
    title_lower = window_title.lower()

    # Chat & social apps
    for key, label in [("slack", "chat"), ("discord", "chat"), ("teams", "chat"),
                        ("slack", "chat")]:
        if key in title_lower:
            return "chat"
    # Generic chat keywords
    chat_keywords = ["slack", "discord", "telegram", "signal", "mattermost"]
    for kw in chat_keywords:
        if kw in title_lower:
            return "chat"

    # Development tools
    dev_keys = ["code", "sublime", "vim", "emacs", "idea", "pycharm", "intellij",
                "visualstudio", "vs2019", "vs2022", "vscode", "jetbrains",
                "neovim", "nvim", "atom", "gedit", "notepad++", "notepad+"]
    for kw in dev_keys:
        if kw in title_lower:
            return "dev"

    # Office & productivity
    office_keys = ["word", "powerpoint", "excel", "outlook", "wpsoffice",
                  "libreoffice", "wpp", "et", "winword", "excel",
                  "mail", "onedrive", "cloud"]
    for kw in office_keys:
        if kw in title_lower:
            return "office"

    # System utilities
    system_keys = ["explorer", "calc", "paint", "msPaint", "taskmgr", "regedit",
                   "msconfig", "eventvwr", "notepad", "sidebar"]
    for kw in system_keys:
        if kw in title_lower:
            return "system"

    # Web browsers
    browser_keys = ["chrome", "edge", "firefox", "safari", "brave", "opera",
                    "yandex", "vivaldi"]
    for kw in browser_keys:
        if kw in title_lower:
            return "browsers"

    return None


@dataclass
class FormattingProfile:
    """A set of formatting rules to apply to dictation output.

    Attributes
    ----------
    name : str
        Profile name (e.g. 'markdown', 'code', 'plain').
    category : str
        Detected app category ('chat', 'dev', 'office', 'system', 'browsers').
    prefix : str | None
        Optional text prefix before each line (e.g. '# ' for markdown headings).
    suffix : str | None
        Optional suffix after each line.
    wrap_lines : bool
        Whether to wrap lines at word boundaries.
    indent_block : int
        Number of leading spaces for multi-line blocks.
    prefix_section : str | None
        Prefix added to section headers (lines containing first-level headings).
    """

    name: str
    category: str = "general"
    prefix: str = ""
    suffix: str = ""
    wrap_lines: bool = False
    indent_block: int = 0
    prefix_section: str = ""


BUILTIN_PROFILES: dict[str, FormattingProfile] = {
    # Chat & social: Markdown formatting
    "chat": FormattingProfile(
        name="chat",
        category="chat",
        prefix="",
        suffix="",
        wrap_lines=False,
        indent_block=0,
        prefix_section="# ",
    ),
    # Development: code formatting with syntax-friendly indentation
    "dev": FormattingProfile(
        name="code",
        category="dev",
        prefix="",
        suffix="",
        wrap_lines=False,
        indent_block=4,
        prefix_section="// ",
    ),
    # Office & productivity: Clean professional text
    "office": FormattingProfile(
        name="office",
        category="office",
        prefix="",
        suffix="",
        wrap_lines=True,
        indent_block=0,
        prefix_section="",
    ),
    # System utilities: Minimal formatting
    "system": FormattingProfile(
        name="system",
        category="system",
        prefix="",
        suffix="",
        wrap_lines=True,
        indent_block=0,
        prefix_section="",
    ),
    # Web browsers: Standard clean text
    "browsers": FormattingProfile(
        name="web",
        category="browsers",
        prefix="",
        suffix="",
        wrap_lines=True,
        indent_block=0,
        prefix_section="",
    ),
    # Default profile for unknown apps
    "default": FormattingProfile(
        name="plain",
        category="general",
        prefix="",
        suffix="",
        wrap_lines=True,
        indent_block=0,
        prefix_section="",
    ),
}


@dataclass
class DetectedApp:
    """Result of app detection.

    Attributes
    ----------
    title : str
        Window title of the foreground window.
    category : str | None
        Classified category ('chat', 'dev', 'office', 'system',
        'browsers', or None).
    profile : FormattingProfile | None
        The active formatting profile based on classification.
    """

    title: str
    category: Optional[str] = None
    profile: Optional[FormattingProfile] = None


def detect_foreground_app() -> DetectedApp:
    """Detect the foreground Windows application.

    Uses GetForegroundWindow + GetWindowTextW to determine the active
    application, then classifies it into a formatting category.

    Returns a DetectedApp with the window title, category, and matching
    FormattingProfile. If detection fails or the app is unknown, returns
    a default profile.
    """
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if hwnd == 0:
            return DetectedApp(title="", category=None, profile=BUILTIN_PROFILES["default"])

        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return DetectedApp(title="", category=None, profile=BUILTIN_PROFILES["default"])

        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value

        category = classify_app(title, APP_ALIASES)
        profile = BUILTIN_PROFILES.get(category or "default",
                                        BUILTIN_PROFILES["default"])

        logger.debug("Detected foreground app: '%s' -> %s", title[:60], category)
        return DetectedApp(title=title, category=category, profile=profile)

    except Exception as exc:
        logger.warning("Failed to detect foreground app: %s", exc)
        return DetectedApp(title="", category=None, profile=BUILTIN_PROFILES["default"])


def format_transcript(text: str, profile: FormattingProfile) -> str:
    """Apply a formatting profile to transcribed text.

    Parameters
    ----------
    text : str
        Raw transcribed text (pre-correction).
    profile : FormattingProfile
        Formatting rules to apply.

    Returns
    -------
    str
        Formatted text with prefixes, indentation, and optional wrapping.
    """
    if not text:
        return ""

    result_lines: list[str] = []
    for line in text.split("\n"):
        # Apply block indentation
        indented = " " * profile.indent_block + line if profile.indent_block > 0 else line

        # Apply section prefix if this looks like a section header
        stripped = line.strip()
        if profile.prefix_section and stripped:
            marker = profile.prefix_section.strip()
            is_header = stripped.startswith(
                ("# ", "// ", "/* ", "- ")
            ) or (
                line == stripped
                and len(stripped) <= 60
                and not any(ch in stripped for ch in ".!?:;")
                and any(ch.isalpha() for ch in stripped)
            )
            if is_header and not stripped.startswith(marker):
                indented = profile.prefix_section + indented.lstrip()

        # Add inline prefix/suffix
        formatted_line = indented
        if profile.prefix:
            # Only add prefix at end of line if not already there
            if not stripped.startswith(profile.prefix):
                formatted_line = profile.prefix + formatted_line.lstrip()
        if profile.suffix:
            formatted_line += profile.suffix

        result_lines.append(formatted_line)

    return "\n".join(result_lines)
