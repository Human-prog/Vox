"""Microphone device enumeration and selection (Phase 2).

Wraps sounddevice's PortAudio query to list input devices, detect the system
default, and monitor device availability. All device handling is Windows
(WASAPI) compatible through sounddevice's default host API.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import sounddevice as sd

from vox.core.errors import AudioDeviceError
from vox.core.logging import get_logger

logger = get_logger("audio.devices")


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    host_api: str
    max_input_channels: int
    default_sample_rate: float
    is_default: bool = False


def list_input_devices() -> list[AudioDevice]:
    """Return all available input (microphone) devices.

    Raises ``AudioDeviceError`` if PortAudio cannot be queried or no input
    devices exist.
    """
    try:
        devices = sd.query_devices()
        host_apis = sd.query_hostapis()
    except Exception as exc:  # PortAudio not available or misconfigured
        raise AudioDeviceError(
            "Unable to query audio devices. Ensure a microphone is connected "
            "and audio drivers are installed."
        ) from exc

    inputs: list[AudioDevice] = []
    default_device = sd.default.device[0]  # default input index
    for idx, dev in enumerate(devices):
        if dev.get("max_input_channels", 0) <= 0:
            continue
        try:
            host_api = host_apis[dev["hostapi"]]["name"]
        except (IndexError, KeyError):
            host_api = "unknown"
        inputs.append(
            AudioDevice(
                index=idx,
                name=dev["name"],
                host_api=host_api,
                max_input_channels=int(dev["max_input_channels"]),
                default_sample_rate=float(dev["default_samplerate"]),
                is_default=(idx == default_device),
            )
        )

    if not inputs:
        raise AudioDeviceError(
            "No microphone input devices found. Plug in a microphone and try again."
        )

    logger.info("Found %d input device(s)", len(inputs))
    for d in inputs:
        logger.debug("  [%d] %s (%s, %d ch, %.0f Hz)%s",
                     d.index, d.name, d.host_api, d.max_input_channels,
                     d.default_sample_rate, " [DEFAULT]" if d.is_default else "")
    return inputs


def get_default_input_device() -> Optional[AudioDevice]:
    """Return the system default input device, or None if unavailable."""
    try:
        for d in list_input_devices():
            if d.is_default:
                return d
    except AudioDeviceError:
        return None
    return None


def device_by_index(index: int) -> Optional[AudioDevice]:
    """Look up a device by its sounddevice index."""
    try:
        for d in list_input_devices():
            if d.index == index:
                return d
    except AudioDeviceError:
        return None
    return None
