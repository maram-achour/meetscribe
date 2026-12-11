"""Thème 2 — Transcription de la parole avec faster-whisper (Whisper réimplémenté en CTranslate2).

Le VAD Silero découpe l'audio en blocs de parole de ≤ 28 s : seuls ces blocs sont transcrits
(gain de temps, et Whisper n'« hallucine » pas de texte sur les silences). Les mots sont
horodatés puis recalés sur la chronologie de la réunion.
"""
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
            from faster_whisper import WhisperModel
            _model = WhisperModel(C.WHISPER_MODEL, device=C.WHISPER_DEVICE,
                                  compute_type=C.WHISPER_COMPUTE)
    return _model


def transcribe(y: np.ndarray, chunks: list[tuple[float, float]], language: str | None,
               progress=None) -> tuple[list[dict], str | None]:
    """Retourne (mots, langue détectée). Chaque mot : {start, end, word, prob}."""
    model = _get_model()
    words: list[dict] = []
    detected = language
    prompt = None
    total = sum(e - s for s, e in chunks) or 1.0
    done = 0.0
    for s, e in chunks:
        clip = y[int(s * C.SAMPLE_RATE):int(e * C.SAMPLE_RATE)]
        if len(clip) < C.SAMPLE_RATE * 0.3:
            done += e - s
            continue
        with _lock:
            segments, info = model.transcribe(
                clip, language=language, beam_size=5, word_timestamps=True,
                vad_filter=False, condition_on_previous_text=False,
                initial_prompt=prompt, temperature=(0.0, 0.2, 0.4),
                no_speech_threshold=0.6,
            )
            segments = list(segments)
        if detected is None:
            detected = info.language
            language = detected  # on garde la même langue pour les blocs suivants
        texts = []
        for seg in segments:
            if seg.no_speech_prob > 0.8 and seg.avg_logprob < -1.0:
                continue
            texts.append(seg.text)
            for w in seg.words or []:
                if not w.word.strip():
                    continue
                words.append({"start": round(s + w.start, 2), "end": round(s + w.end, 2),
                              # on garde l'espace de tête fourni par Whisper : il indique
                              # si le mot est collé au précédent (« l'», « -ce »…)
                              "word": w.word if words else w.word.lstrip(),
                              "prob": round(w.probability, 3)})
        prompt = " ".join(texts)[-200:] or None
        done += e - s
        if progress:
            progress(f"Transcription {int(100 * done / total)} %", done / total)
    words.sort(key=lambda w: w["start"])
    return words, detected
