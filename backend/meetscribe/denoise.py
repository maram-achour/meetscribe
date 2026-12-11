"""Thème 8 — Débruitage.

1. Filtre passe-haut 80 Hz (ronflement secteur, bruits de table).
2. Réduction de bruit par soustraction spectrale stationnaire (noisereduce) :
   le profil de bruit est estimé sur les passages non vocaux détectés par le VAD
   (à défaut, sur les 10 % de trames les moins énergétiques).
3. Estimation du SNR avant / après pour le tableau de bord.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfiltfilt

from .config import SAMPLE_RATE


def highpass(y: np.ndarray, fc: float = 80.0) -> np.ndarray:
    sos = butter(4, fc, btype="highpass", fs=SAMPLE_RATE, output="sos")
    return sosfiltfilt(sos, y).astype(np.float32)


def _noise_mask(n: int, speech: list[tuple[float, float]]) -> np.ndarray:
    mask = np.ones(n, dtype=bool)
    for s, e in speech:
        mask[int(s * SAMPLE_RATE):int(e * SAMPLE_RATE)] = False
    return mask


def noise_clip(y: np.ndarray, speech: list[tuple[float, float]] | None) -> np.ndarray:
    """Échantillon de bruit seul servant de profil pour la soustraction spectrale."""
    if speech:
        mask = _noise_mask(len(y), speech)
        if mask.sum() > 0.5 * SAMPLE_RATE:
            return y[mask]
    frame = 512
    nf = len(y) // frame
    if nf < 4:
        return y
    frames = y[: nf * frame].reshape(nf, frame)
    energy = (frames ** 2).mean(axis=1)
    quiet = frames[energy <= np.quantile(energy, 0.10)]
    return quiet.reshape(-1)


def estimate_snr(y: np.ndarray, speech: list[tuple[float, float]]) -> float | None:
    """SNR (dB) = puissance des zones de parole / puissance des zones de silence."""
    if not speech:
        return None
    mask = _noise_mask(len(y), speech)
    if mask.sum() < 0.2 * SAMPLE_RATE or (~mask).sum() < 0.2 * SAMPLE_RATE:
        return None
    p_noise = float(np.mean(y[mask] ** 2)) + 1e-12
    p_speech = float(np.mean(y[~mask] ** 2)) + 1e-12
    p_signal = max(p_speech - p_noise, 1e-12)
    return round(10 * np.log10(p_signal / p_noise), 1)


def denoise(y: np.ndarray, speech: list[tuple[float, float]] | None = None,
            strength: float = 0.85) -> np.ndarray:
    import noisereduce as nr

    y = highpass(y)
    clip = noise_clip(y, speech)
    out = nr.reduce_noise(y=y, sr=SAMPLE_RATE, y_noise=clip, stationary=True,
                          prop_decrease=strength, n_fft=1024)
    return out.astype(np.float32)
