from __future__ import annotations
import os, urllib.request
from pathlib import Path
import numpy as np
import onnxruntime as ort
from vox.audio.processing import AudioProcessor
from vox.core.errors import ModelError
from vox.core.logging import get_logger
from vox.vad.interface import FrameResult, Segment, VoiceActivityDetector
logger = get_logger("vad.silero")
SILERO_VAD_URLS = [
    "https://github.com/snakers4/silero-vad/raw/master/files/silero_vad.onnx",
    "https://raw.githubusercontent.com/snakers4/silero-vad/master/files/silero_vad.onnx",
    "https://huggingface.co/runanywhere/silero-vad-v5/resolve/main/silero_vad.onnx",
]
SUPPORTED_FRAME_SIZES = (160, 320, 480, 640)
def _closest_frame_size(n):
    return min(SUPPORTED_FRAME_SIZES, key=lambda s: abs(s - n))

class SileroVAD:
    def __init__(self, model_path=None):
        self._session = None
        self._model_path = None
        self.sample_rate = 16000
        self.frame_samples = 512
        self._state = None
        if model_path is not None:
            self._model_path = Path(model_path)
    @property
    def model_path(self):
        return self._model_path
    def set_model_path(self, path):
        self._model_path = Path(path)
    def is_loaded(self):
        return self._session is not None
    def load_model(self, model_path=None):
        if model_path is not None:
            self._model_path = Path(model_path)
        if self._model_path is None:
            raise ModelError("No Silero VAD model path configured")
        if not self._model_path.exists():
            self._download_model(self._model_path)
        try:
            so = ort.SessionOptions()
            so.log_severity_level = 3
            self._session = ort.InferenceSession(
                str(self._model_path), sess_options=so, providers=["CPUExecutionProvider"]
            )
            self._state = np.zeros((1, 320), dtype=np.float32)
            logger.info("Silero VAD model loaded: %s", self._model_path)
        except Exception as exc:
            raise ModelError(f"Failed to load Silero VAD model: {exc}") from exc
    def _download_model(self, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        last_error = None
        for url in SILERO_VAD_URLS:
            try:
                logger.info("Downloading from %s", url)
                urllib.request.urlretrieve(url, str(dest))
                if dest.stat().st_size > 100_000:
                    logger.info("Downloaded: %s (%d bytes)", dest, dest.stat().st_size)
                    return
                dest.unlink(missing_ok=True)
            except Exception as exc:
                logger.warning("Failed from %s: %s", url, exc)
                last_error = exc
        raise ModelError(f"Could not download to {dest}: {last_error}")
    def classify_frame(self, samples, sample_rate):
        if self._session is None:
            raise ModelError("Silero VAD model not loaded")
        samples = np.asarray(samples, dtype=np.float32).ravel()
        if sample_rate != self.sample_rate:
            samples = AudioProcessor.resample(samples, sample_rate, self.sample_rate)
        if len(samples) < self.frame_samples:
            samples = np.pad(samples, (0, self.frame_samples - len(samples)))
        elif len(samples) > self.frame_samples:
            samples = samples[:self.frame_samples]
        audio_in = samples.reshape(1, 1, -1).astype(np.float32)
        state_in = self._state.astype(np.float32) if self._state is not None else np.zeros((1, 320), dtype=np.float32)
        try:
            outputs = self._session.run(None, {"audio_in": audio_in, "state_in": state_in})
        except Exception as exc:
            raise ModelError(f"Silero VAD inference failed: {exc}") from exc
        probability = float(outputs[0].item())
        self._state = outputs[1].astype(np.float32)
        is_speech = probability >= 0.5
        return FrameResult(is_speech=is_speech, confidence=probability, start_sample=0, duration_samples=self.frame_samples)
    def classify_stream(self, samples, sample_rate):
        samples = np.asarray(samples, dtype=np.float32).ravel()
        if sample_rate != self.sample_rate:
            samples = AudioProcessor.resample(samples, sample_rate, self.sample_rate)
        results = []
        offset = 0
        while offset + self.frame_samples <= len(samples):
            frame = samples[offset:offset + self.frame_samples]
            result = self.classify_frame(frame, self.sample_rate)
            result.start_sample = offset
            result.duration_samples = self.frame_samples
            results.append(result)
            offset += self.frame_samples
        if offset < len(samples):
            remaining = samples[offset:]
            if len(remaining) >= self.frame_samples // 2:
                result = self.classify_frame(remaining, self.sample_rate)
                result.start_sample = offset
                result.duration_samples = len(remaining)
                results.append(result)
        return results
    def find_speech_segments(self, samples, sample_rate, min_speech_s=0.25, min_silence_s=0.5):
        frames = self.classify_stream(samples, sample_rate)
        if not frames:
            return []
        frame_dur_s = self.frame_samples / self.sample_rate
        min_speech_frames = max(1, int(round(min_speech_s / frame_dur_s)))
        min_silence_frames = max(1, int(round(min_silence_s / frame_dur_s)))
        segments = []
        seg_start = None
        seg_confidences = []
        silent_run = 0
        for i, fr in enumerate(frames):
            if fr.is_speech:
                if seg_start is None:
                    seg_start = fr.start_sample
                    seg_confidences = []
                seg_confidences.append(fr.confidence)
                silent_run = 0
            else:
                if seg_start is not None:
                    silent_run += 1
                    if silent_run >= min_silence_frames:
                        seg_end = fr.start_sample
                        seg_dur_s = (seg_end - seg_start) / self.sample_rate
                        if seg_dur_s >= min_speech_s:
                            segments.append(Segment(start_sample=seg_start, end_sample=seg_end, start_seconds=seg_start / self.sample_rate, end_seconds=seg_end / self.sample_rate, avg_confidence=float(np.mean(seg_confidences))))
                        seg_start = None
                        seg_confidences = []
                        silent_run = 0
        if seg_start is not None:
            seg_end = len(samples)
            seg_dur_s = (seg_end - seg_start) / self.sample_rate
            if seg_dur_s >= min_speech_s:
                segments.append(Segment(start_sample=seg_start, end_sample=seg_end, start_seconds=seg_start / self.sample_rate, end_seconds=seg_end / self.sample_rate, avg_confidence=float(np.mean(seg_confidences))))
        return segments
