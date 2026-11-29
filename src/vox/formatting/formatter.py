"""Phase 8 — Context-aware text formatter.

Combines foreground app detection, formatting profiles, and the
correction pipeline to produce contextually-appropriate dictation output.

Design principles:
- Opt-in: app detection and text context reading are disabled by default
- Privacy: nothing leaves the process; no cloud APIs, no telemetry
- Local-first: all detection runs on-device via Windows API calls
- Fallback: if app detection fails, uses default profile without error
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from vox.correction.engine import CorrectionEngineImpl
from vox.core.logging import get_logger
from vox.formatting.context_reader import (
    TextContext,
    TextContextReader,
    text_context_reader,
)
from vox.formatting.interface import (
    DetectedApp,
    FormattingProfile,
    BUILTIN_PROFILES,
    detect_foreground_app,
    format_transcript,
)

logger = get_logger("formatting")


@dataclass
class FormattingResult:
    """Result of context-aware formatting.

    Attributes
    ----------
    formatted_text : str
        The final formatted text ready for insertion.
    original_transcript : str
        Raw text from ASR.
    corrected_text : str
        Text after correction (if correction engine ran).
    profile_applied : str | None
        Name of the formatting profile used.
    category_applied : str | None
        App category that triggered the profile.
    app_title : str | None
        Detected foreground window title.
    """

    formatted_text: str
    original_transcript: str
    corrected_text: str
    profile_applied: Optional[str] = None
    category_applied: Optional[str] = None
    app_title: Optional[str] = None


class ContextualFormatter:
    """Applies context-aware formatting to dictation output.

    Detects the foreground application, selects a matching formatting
    profile, and applies it to corrected text.

    Parameters
    ----------
    correction_engine : CorrectionEngineImpl | None
        Correction engine for deterministic preprocessing. If None,
        text passes through formatting without correction.
    reader : TextContextReader | None
        Text context reader for opt-in surrounding text. If None,
        context reading is disabled.
    enabled : bool
        Whether context-aware formatting is active.
    app_detection_enabled : bool
        Whether foreground app detection is active.
    read_surrounding_text : bool
        Whether to read surrounding text (opt-in, privacy-gated) to nudge
        profile selection based on the current document context.
    default_profile : FormattingProfile
        Fallback profile when no app matches.
    auto_apply : bool
        Whether to auto-apply formatting without user review.
    """

    def __init__(
        self,
        correction_engine: Optional[CorrectionEngineImpl] = None,
        reader: Optional[TextContextReader] = None,
        enabled: bool = False,
        app_detection_enabled: bool = False,
        read_surrounding_text: bool = False,
        default_profile: FormattingProfile | None = None,
        auto_apply: bool = False,
    ) -> None:
        self._correction_engine = correction_engine
        self._reader = reader or text_context_reader
        self.enabled = enabled
        self.app_detection_enabled = app_detection_enabled
        self.read_surrounding_text = read_surrounding_text
        self.auto_apply = auto_apply
        self._default_profile = default_profile or BUILTIN_PROFILES["default"]

    def format(
        self,
        transcript: str,
        profile_override: Optional[FormattingProfile] = None,
        apply_correction: bool = True,
    ) -> FormattingResult:
        """Format a transcript with context-aware rules.

        Parameters
        ----------
        transcript : str
            Raw transcript from ASR (or already-corrected text when
            ``apply_correction`` is False).
        profile_override : FormattingProfile | None
            Force a specific profile instead of auto-detection.
        apply_correction : bool
            Run the deterministic correction pipeline on ``transcript``
            first. Set False when the caller already corrected the text
            (e.g. the dictation manager corrects before formatting) to
            avoid double-correction and duplicate history records.

        Returns
        -------
        FormattingResult
            Formatted text plus metadata about what was applied.
        """
        if not transcript:
            return FormattingResult(
                formatted_text="",
                original_transcript="",
                corrected_text="",
            )

        # Step 1: Run deterministic correction (Phase 5 pipeline)
        corrected_text = transcript
        if apply_correction and self._correction_engine is not None:
            try:
                corr_result = self._correction_engine.correct(transcript)
                corrected_text = corr_result.corrected
            except Exception as exc:
                logger.warning("Correction failed during formatting: %s", exc)
                corrected_text = transcript

        # Step 2: Detect app + profile
        detected_app: Optional[DetectedApp] = None
        profile: FormattingProfile = profile_override or self._default_profile
        auto_selected = profile_override is None

        if self.enabled and self.app_detection_enabled:
            try:
                detected_app = detect_foreground_app()
                if detected_app.profile is not None:
                    profile = detected_app.profile
                elif profile_override is None:
                    profile = self._default_profile
            except Exception as exc:
                logger.warning("App detection failed: %s", exc)

        # Step 2.5: Context-aware profile nudge from surrounding text.
        # Only applies when no explicit profile override was given.
        context: Optional[TextContext] = None
        if auto_selected and self.read_surrounding_text:
            try:
                context = self._reader.read_context()
            except Exception as exc:
                # Context reading is best-effort and opt-in; never fail
                # formatting because of it.
                logger.warning("Context reading failed: %s", exc)
                context = None
        if context is not None:
            nudged = self._nudge_profile(profile, context.surrounding_before)
            if nudged is not None:
                profile = nudged
                logger.debug(
                    "Context nudge applied: %s -> %s",
                    profile.name if profile else None,
                    nudged.name,
                )

        # Step 3: Apply formatting profile
        formatted_text = format_transcript(corrected_text, profile)

        return FormattingResult(
            formatted_text=formatted_text,
            original_transcript=transcript,
            corrected_text=corrected_text,
            profile_applied=profile.name,
            category_applied=profile.category if profile else None,
            app_title=detected_app.title if detected_app else None,
        )

    def should_show_suggestion(self, result: FormattingResult) -> bool:
        """Return True if a formatting suggestion should be shown to the user.

        Returns False when auto_apply is True (formatting applied silently).
        Returns True when formatting would change the output.
        """
        if self.auto_apply:
            return False
        return result.formatted_text.strip() != result.corrected_text.strip()

    @staticmethod
    def _nudge_profile(
        profile: FormattingProfile, surrounding: str
    ) -> Optional[FormattingProfile]:
        """Nudge the auto-selected profile based on surrounding text.

        Best-effort structural signals only — never keyword-based, so natural
        language is never misread as code. Returns None when no nudge
        applies. Privacy note: surrounding text is read from the foreground
        control only when ``read_surrounding_text`` is enabled and never
        leaves the process.
        """
        text = surrounding or ""
        # Fenced code block nearby → dev profile
        if "```" in text:
            return BUILTIN_PROFILES.get("dev")
        lines = text.splitlines()
        recent = [line.lstrip() for line in lines[-5:] if line.strip()]
        # Markdown heading context → chat profile
        if any(line.startswith("# ") for line in recent):
            return BUILTIN_PROFILES.get("chat")
        # Comment-heavy context → dev profile
        if any(line.startswith(("//", "/*", "*")) for line in recent):
            return BUILTIN_PROFILES.get("dev")
        return None


# Singleton instance (disabled by default — opt-in feature).
contextual_formatter = ContextualFormatter()
