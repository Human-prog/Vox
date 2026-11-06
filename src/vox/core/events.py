"""In-process event bus.

Loosely couples the audio engine, transcription engine, correction engine, and
UI. Publishers post typed events; subscribers register callbacks for event
types they care about. This keeps the major systems independent (a core
architectural requirement of Project Vox).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable

from vox.core.logging import get_logger

logger = get_logger("events")

EventHandler = Callable[["Event"], None]


@dataclass
class Event:
    """Base event type. Subclass for domain-specific events."""
    type: str
    payload: dict[str, Any] | None = None


class EventBus:
    """Simple synchronous event bus."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)

    def subscribe(self, event_type: str, handler: EventHandler) -> None:
        self._handlers[event_type].append(handler)
        logger.debug("Subscribed to %s: %s", event_type, getattr(handler, "__name__", handler))

    def unsubscribe(self, event_type: str, handler: EventHandler) -> None:
        handlers = self._handlers.get(event_type, [])
        if handler in handlers:
            handlers.remove(handler)

    def publish(self, event: Event) -> None:
        logger.debug("Event: %s payload=%s", event.type, event.payload)
        for handler in list(self._handlers.get(event.type, [])):
            try:
                handler(event)
            except Exception as exc:  # pragma: no cover - defensive
                logger.exception("Event handler for %s raised: %s", event.type, exc)
