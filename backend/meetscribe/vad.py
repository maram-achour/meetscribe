"""Thème 12 — Détection d'activité vocale avec Silero VAD (réseau de neurones, 16 kHz)."""
from __future__ import annotations

import threading

import numpy as np

from . import config as C

_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    with _lock:
        if _model is None:
            from silero_vad import load_silero_vad
            _model = load_silero_vad()
    return _model


def speech_segments(y: np.ndarray) -> list[tuple[float, float]]:
    """Retourne la liste des segments de parole [(début_s, fin_s), …]."""
    import torch
    from silero_vad import get_speech_timestamps

    if len(y) < C.SAMPLE_RATE // 4:
        return []
    model = _get_model()
    with _lock:
        ts = get_speech_timestamps(
            torch.from_numpy(np.ascontiguousarray(y)), model,
            sampling_rate=C.SAMPLE_RATE,
            threshold=C.VAD_THRESHOLD,
            min_speech_duration_ms=C.VAD_MIN_SPEECH_MS,
            min_silence_duration_ms=C.VAD_MIN_SILENCE_MS,
            speech_pad_ms=C.VAD_PAD_MS,
        )
    return [(t["start"] / C.SAMPLE_RATE, t["end"] / C.SAMPLE_RATE) for t in ts]


def merge_for_asr(segs: list[tuple[float, float]], max_gap: float = 1.0,
                  max_len: float = 28.0) -> list[tuple[float, float]]:
    """Regroupe les segments proches en blocs de ≤ 28 s pour la transcription."""
    out: list[list[float]] = []
    for s, e in segs:
        if out and s - out[-1][1] <= max_gap and e - out[-1][0] <= max_len:
            out[-1][1] = e
        else:
            out.append([s, e])
    # un segment isolé > max_len est découpé en tranches
    final: list[tuple[float, float]] = []
    for s, e in out:
        while e - s > max_len:
            final.append((s, s + max_len))
            s += max_len
        final.append((s, e))
    return final


def silences(segs: list[tuple[float, float]], duration: float,
             min_len: float = C.LONG_SILENCE_S) -> list[dict]:
    out = []
    prev = 0.0
    for s, e in segs:
        if s - prev >= min_len:
            out.append({"start": round(prev, 2), "end": round(s, 2), "duration": round(s - prev, 2)})
        prev = e
    if duration - prev >= min_len:
        out.append({"start": round(prev, 2), "end": round(duration, 2), "duration": round(duration - prev, 2)})
    return out
