"""Paramètres globaux de MeetScribe (modifiables par variables d'environnement)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # dossier meetscribe/
DATA_DIR = Path(os.environ.get("MEETSCRIBE_DATA", ROOT / "data"))
MEETINGS_DIR = DATA_DIR / "meetings"
SPEAKERS_DIR = DATA_DIR / "speakers"
MODELS_DIR = DATA_DIR / "models"
FRONTEND_DIST = ROOT / "frontend" / "dist"

for d in (MEETINGS_DIR, SPEAKERS_DIR, MODELS_DIR):
    d.mkdir(parents=True, exist_ok=True)

SAMPLE_RATE = 16_000

# Transcription (faster-whisper) : tiny / base / small / medium / large-v3
WHISPER_MODEL = os.environ.get("MEETSCRIBE_WHISPER", "small")
WHISPER_DEVICE = os.environ.get("MEETSCRIBE_DEVICE", "cpu")
WHISPER_COMPUTE = os.environ.get("MEETSCRIBE_COMPUTE", "int8")
DEFAULT_LANGUAGE = os.environ.get("MEETSCRIBE_LANG", "fr")

# VAD (Silero)
VAD_THRESHOLD = 0.5
VAD_MIN_SPEECH_MS = 250
VAD_MIN_SILENCE_MS = 300
VAD_PAD_MS = 60
LONG_SILENCE_S = 2.0           # silence signalé dans le tableau de bord

# Diarisation (ECAPA)
EMB_WINDOW_S = 1.5             # fenêtre d'analyse pour une empreinte vocale
EMB_HOP_S = 0.75
EMB_MIN_S = 0.5                # en dessous, le segment hérite du voisin
MAX_SPEAKERS = 8
ENROLL_MATCH_THRESHOLD = 0.35  # similarité cosinus minimale cluster ↔ participant enrôlé

# Interruptions
INTERRUPT_MAX_GAP_S = 0.25
