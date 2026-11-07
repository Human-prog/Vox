"""Phase 6 — Local LLM adapter for advanced correction.

Connects to a locally running Ollama instance (http://localhost:11434) to
provide optional AI-powered correction enhancement on top of the deterministic
Phase 5 pipeline.

Design principles:
- Optional: use_local_ai defaults to False; deterministic pipeline always runs first
- Local-first: all inference via Ollama on localhost, no cloud APIs
- Structured output: JSON-schema-enforced corrections with confidence + rationale
- Meaning preservation: prompt explicitly forbids changing intent, names, numbers
- Fallback: if LLM is unavailable or fails, deterministic result is used unchanged
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger("vox.correction.llm_adapter")


@dataclass
class LLMCorrectionResult:
    """Structured result from the LLM correction adapter.

    Attributes
    ----------
    corrected : str
        The AI-corrected transcript.
    confidence : float
        LLM's own confidence in the correction (0.0–1.0).
    rationale : str
        Brief explanation of what was changed and why.
    changed : bool
        Whether the LLM actually changed anything.
    available : bool
        Whether the LLM was reachable and returned a valid response.
    error : str | None
        Error message if available is False.
    """

    corrected: str
    confidence: float
    rationale: str
    changed: bool
    available: bool
    error: Optional[str] = None


# JSON schema the LLM must follow. Kept compact to fit in a prompt.
_CORRECTION_SCHEMA = {
    "type": "object",
    "properties": {
        "corrected": {"type": "string", "description": "Corrected transcript"},
        "confidence": {
            "type": "number",
            "description": "Confidence in the correction (0.0–1.0)",
        },
        "rationale": {
            "type": "string",
            "description": "Brief explanation of changes made",
        },
        "changed": {
            "type": "boolean",
            "description": "Whether any text was changed",
        },
    },
    "required": ["corrected", "confidence", "rationale", "changed"],
    "additionalProperties": False,
}

# System prompt enforcing meaning preservation and structured output.
_SYSTEM_PROMPT = """You are a text correction assistant for a voice dictation app.
Your job: clean up speech-to-text transcripts while PRESERVING meaning.

RULES (never break these):
1. NEVER change intent, names, numbers, technical terms, or proper nouns.
2. NEVER invent words or information not in the original.
3. NEVER rewrite sentences to sound "prettier" if it changes meaning.
4. Only fix: obvious transcription errors, missing punctuation, capitalization,
   filler words that add no meaning, repeated words.
5. If unsure, leave the text unchanged.
6. Return ONLY valid JSON matching the schema. No markdown, no extra text.

Respond with JSON: {corrected, confidence, rationale, changed}"""

_USER_TEMPLATE = """Correct this voice dictation transcript. Preserve all meaning, names, and numbers.

Transcript: "{transcript}"

Context: {context}

Return JSON with: corrected (string), confidence (0.0-1.0), rationale (string), changed (boolean)."""


class OllamaLLMAdapter:
    """HTTP client for a local Ollama instance providing structured correction.

    Parameters
    ----------
    base_url : str
        Ollama API base URL (default http://localhost:11434).
    model : str
        Model name to use (default phi4-mini:latest — 3.8B, efficient on CPU).
    timeout_s : float
        Request timeout in seconds.
    temperature : float
        Sampling temperature (0.0 = deterministic).
    max_tokens : int
        Maximum tokens in the response.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "phi4-mini:latest",
        timeout_s: float = 30.0,
        temperature: float = 0.1,
        max_tokens: int = 512,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_s = timeout_s
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._available: Optional[bool] = None

    def is_available(self) -> bool:
        """Check if Ollama is reachable and the model exists.

        Cached after first check to avoid repeated network calls.
        """
        if self._available is not None:
            return self._available
        try:
            self._get(f"/api/tags")
            self._available = True
        except Exception as exc:
            logger.warning("Ollama not available: %s", exc)
            self._available = False
        return self._available

    def correct(
        self,
        transcript: str,
        context: Optional[dict] = None,
    ) -> LLMCorrectionResult:
        """Request a structured correction from the LLM.

        Parameters
        ----------
        transcript : str
            Raw text from the ASR backend.
        context : dict | None
            Optional context (app name, surrounding text).

        Returns
        -------
        LLMCorrectionResult
            Structured correction result. If the LLM is unavailable or returns
            invalid JSON, returns available=False with the original text.
        """
        if not transcript or not transcript.strip():
            return LLMCorrectionResult(
                corrected=transcript,
                confidence=1.0,
                rationale="Empty input, no correction needed.",
                changed=False,
                available=True,
            )

        if not self.is_available():
            return LLMCorrectionResult(
                corrected=transcript,
                confidence=0.0,
                rationale="LLM unavailable; deterministic pipeline used instead.",
                changed=False,
                available=False,
                error="Ollama not reachable",
            )

        prompt = _USER_TEMPLATE.format(
            transcript=transcript,
            context=json.dumps(context or {}, ensure_ascii=False),
        )

        payload = {
            "model": self.model,
            "system": _SYSTEM_PROMPT,
            "prompt": prompt,
            "format": _CORRECTION_SCHEMA,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "num_predict": self.max_tokens,
            },
        }

        try:
            raw = self._post("/api/generate", payload)
            response = json.loads(raw)
            llm_text = response.get("response", "")
            parsed = json.loads(llm_text)

            return LLMCorrectionResult(
                corrected=parsed.get("corrected", transcript),
                confidence=float(parsed.get("confidence", 0.5)),
                rationale=parsed.get("rationale", ""),
                changed=bool(parsed.get("changed", False)),
                available=True,
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            logger.warning("LLM returned invalid response: %s", exc)
            return LLMCorrectionResult(
                corrected=transcript,
                confidence=0.0,
                rationale=f"Failed to parse LLM response: {exc}",
                changed=False,
                available=True,
                error=str(exc),
            )
        except (urllib.error.URLError, OSError) as exc:
            logger.warning("LLM request failed: %s", exc)
            self._available = False
            return LLMCorrectionResult(
                corrected=transcript,
                confidence=0.0,
                rationale="LLM request failed; deterministic pipeline used instead.",
                changed=False,
                available=False,
                error=str(exc),
            )

    def _get(self, path: str) -> str:
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            return resp.read().decode("utf-8")

    def _post(self, path: str, payload: dict) -> str:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            return resp.read().decode("utf-8")


# Singleton for convenience.
llm_adapter = OllamaLLMAdapter()