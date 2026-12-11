"""Thème 13 (option) — Indice d'animation / émotion à partir de la prosodie.

Pour chaque intervention : F0 moyenne (autocorrélation), énergie (dB RMS) et débit (mots/s).
Chaque grandeur est comparée à la voix « habituelle » du même locuteur pendant la réunion
(score z). Un score combiné > 1 → « animé », < −1 → « posé », sinon « neutre ».
Ce n'est pas une reconnaissance d'émotion catégorielle : c'est un indicateur d'activation
(arousal), robuste et explicable.
"""
from __future__ import annotations

import numpy as np

from .config import SAMPLE_RATE


def f0_autocorr(x: np.ndarray, fmin: float = 70, fmax: float = 400) -> float | None:
    """F0 médiane (Hz) d'un extrait, trames de 40 ms, autocorrélation normalisée."""
    frame, hop = int(0.04 * SAMPLE_RATE), int(0.02 * SAMPLE_RATE)
    lmin, lmax = int(SAMPLE_RATE / fmax), int(SAMPLE_RATE / fmin)
    if len(x) < frame:
        return None
    rms_all = np.sqrt(np.mean(x ** 2)) + 1e-9
    f0s = []
    for i in range(0, len(x) - frame, hop):
        fr = x[i:i + frame] - x[i:i + frame].mean()
        if np.sqrt(np.mean(fr ** 2)) < 0.5 * rms_all:
            continue
        ac = np.correlate(fr, fr, "full")[frame - 1:]
        if ac[0] <= 0:
            continue
        ac = ac / ac[0]
        seg = ac[lmin:lmax]
        if len(seg) == 0:
            continue
        k = int(np.argmax(seg))
        if seg[k] > 0.45:
            f0s.append(SAMPLE_RATE / (lmin + k))
    return float(np.median(f0s)) if len(f0s) >= 3 else None


def features(y: np.ndarray, start: float, end: float, n_words: int) -> dict:
    x = y[int(start * SAMPLE_RATE):int(end * SAMPLE_RATE)]
    dur = max(end - start, 1e-3)
    rms = float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0
    # on limite le calcul de F0 à 4 s pour rester rapide
    f0 = f0_autocorr(x[: 4 * SAMPLE_RATE]) if len(x) > 0.3 * SAMPLE_RATE else None
    return {"f0": f0, "energy_db": 20 * np.log10(rms + 1e-9), "rate": n_words / dur}


def annotate(y: np.ndarray, utterances: list[dict]) -> None:
    """Ajoute 'arousal' (score) et 'mood' à chaque intervention, en place."""
    feats = [features(y, u["start"], u["end"], len(u["text"].split())) for u in utterances]
    by_spk: dict[int, list[int]] = {}
    for i, u in enumerate(utterances):
        by_spk.setdefault(u["speaker"], []).append(i)
    for spk, idx in by_spk.items():
        def z(key):
            vals = np.array([feats[i][key] if feats[i][key] is not None else np.nan for i in idx], float)
            mu, sd = np.nanmedian(vals) if np.isfinite(vals).any() else 0, np.nanstd(vals)
            sd = sd if np.isfinite(sd) and sd > 1e-6 else 1.0
            return (vals - mu) / sd
        zs = np.vstack([z("f0"), z("energy_db"), z("rate")])
        w = np.array([[0.4], [0.4], [0.2]])
        mask = np.isfinite(zs)
        score = np.where(mask, zs * w, 0).sum(0) / np.maximum((mask * w).sum(0), 1e-6)
        for j, i in enumerate(idx):
            u = utterances[i]
            s = float(score[j]) if len(idx) >= 3 else 0.0
            u["arousal"] = round(s, 2)
            u["mood"] = "animé" if s > 1.0 else ("posé" if s < -1.0 else "neutre")
            u["f0"] = round(feats[i]["f0"], 1) if feats[i]["f0"] else None
