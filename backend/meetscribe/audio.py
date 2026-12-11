"""Lecture / conversion des fichiers audio (tous formats via ffmpeg) en 16 kHz mono float32."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from .config import SAMPLE_RATE


class AudioError(RuntimeError):
    pass


def to_wav16k(src: Path, dst: Path) -> None:
    """Convertit n'importe quel fichier (webm, m4a, mp3, mp4, wav…) en WAV 16 kHz mono."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(src),
               "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise AudioError(f"ffmpeg n'a pas pu lire le fichier : {proc.stderr.strip()[:300]}")
        return
    # Sans ffmpeg : seuls les formats lus par libsndfile (wav, flac, ogg) sont acceptés.
    try:
        y, sr = sf.read(str(src), dtype="float32", always_2d=True)
    except Exception as exc:  # noqa: BLE001
        raise AudioError("Format non lu sans ffmpeg : installez ffmpeg ou importez un WAV/FLAC.") from exc
    y = y.mean(axis=1)
    if sr != SAMPLE_RATE:
        from scipy.signal import resample_poly
        g = np.gcd(sr, SAMPLE_RATE)
        y = resample_poly(y, SAMPLE_RATE // g, sr // g).astype(np.float32)
    sf.write(str(dst), y, SAMPLE_RATE, subtype="PCM_16")


def load(path: Path) -> np.ndarray:
    y, sr = sf.read(str(path), dtype="float32", always_2d=True)
    y = y.mean(axis=1)
    if sr != SAMPLE_RATE:
        raise AudioError(f"{path.name} : {sr} Hz attendu {SAMPLE_RATE} Hz")
    return y


def save(path: Path, y: np.ndarray) -> None:
    sf.write(str(path), np.clip(y, -1.0, 1.0), SAMPLE_RATE, subtype="PCM_16")


def normalize(y: np.ndarray, peak: float = 0.95) -> np.ndarray:
    m = float(np.max(np.abs(y))) if y.size else 0.0
    return y if m < 1e-6 else (y * (peak / m)).astype(np.float32)
