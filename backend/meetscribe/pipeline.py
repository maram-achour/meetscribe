"""Enchaînement complet : conversion → débruitage → VAD → diarisation → transcription → analyse.

Chaque réunion vit dans data/meetings/<id>/ :
    meta.json      état, progression, options
    source.*       fichier importé tel quel
    original.wav   16 kHz mono
    clean.wav      après débruitage
    result.json    transcription + statistiques
    centroids.npy  empreinte moyenne de chaque intervenant (pour l'enrôlement a posteriori)
"""
from __future__ import annotations

import json
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import analytics, audio, denoise, prosody, speakers, transcribe, vad
from . import config as C

PALETTE = ["#2563eb", "#d97706", "#059669", "#db2777", "#7c3aed", "#0891b2", "#dc2626", "#65a30d"]

store = speakers.SpeakerStore()
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="meetscribe")
_meta_lock = threading.Lock()


# ---------------------------------------------------------------- stockage
def mdir(mid: str) -> Path:
    if not mid.isalnum():
        raise FileNotFoundError(mid)
    return C.MEETINGS_DIR / mid


def read_meta(mid: str) -> dict:
    return json.loads((mdir(mid) / "meta.json").read_text(encoding="utf-8"))


def write_meta(mid: str, **upd) -> dict:
    with _meta_lock:
        p = mdir(mid) / "meta.json"
        meta = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        meta.update(upd)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
        return meta


def read_result(mid: str) -> dict | None:
    p = mdir(mid) / "result.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _np_default(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o).__name__)


def write_result(mid: str, res: dict) -> None:
    p = mdir(mid) / "result.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False, default=_np_default), encoding="utf-8")
    tmp.replace(p)


def list_meetings() -> list[dict]:
    out = []
    for d in C.MEETINGS_DIR.iterdir():
        if (d / "meta.json").exists():
            try:
                out.append(read_meta(d.name))
            except Exception:  # noqa: BLE001
                continue
    return sorted(out, key=lambda m: -m.get("created", 0))


def delete_meeting(mid: str) -> None:
    shutil.rmtree(mdir(mid), ignore_errors=True)


def create_meeting(src_path: Path, filename: str, title: str, options: dict) -> dict:
    mid = uuid.uuid4().hex[:12]
    d = mdir(mid)
    d.mkdir(parents=True)
    ext = Path(filename).suffix.lower() or ".bin"
    shutil.move(str(src_path), d / f"source{ext}")
    meta = write_meta(mid, id=mid, title=title or Path(filename).stem, filename=filename,
                      created=time.time(), status="queued", step="En attente", progress=0.0,
                      options=options, error=None)
    _executor.submit(_run_safe, mid)
    return meta


def reprocess(mid: str, options: dict | None = None) -> dict:
    meta = read_meta(mid)
    opts = {**meta.get("options", {}), **(options or {})}
    meta = write_meta(mid, status="queued", step="En attente", progress=0.0, options=opts, error=None)
    _executor.submit(_run_safe, mid)
    return meta


def resume_pending() -> None:
    """Au démarrage, relance les traitements interrompus."""
    for m in list_meetings():
        if m.get("status") in ("queued", "processing"):
            _executor.submit(_run_safe, m["id"])


# ---------------------------------------------------------------- traitement
def _run_safe(mid: str) -> None:
    try:
        process(mid)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        write_meta(mid, status="error", step="Erreur", error=str(exc))


def process(mid: str) -> dict:
    d = mdir(mid)
    meta = read_meta(mid)
    opts = meta.get("options", {})
    t0 = time.time()

    def step(label: str, p: float):
        write_meta(mid, status="processing", step=label, progress=round(p, 3))

    # 1. conversion
    step("Conversion en 16 kHz mono", 0.02)
    src = next(d.glob("source.*"))
    raw_path = d / "original.wav"
    if not raw_path.exists():
        audio.to_wav16k(src, raw_path)
    y_raw = audio.load(raw_path)
    duration = len(y_raw) / C.SAMPLE_RATE
    if duration < 1.0:
        raise ValueError("Enregistrement trop court (moins d'une seconde).")

    # 2. VAD sur le signal brut (profil de bruit + SNR initial)
    step("Détection de la parole (Silero VAD)", 0.06)
    speech_raw = vad.speech_segments(audio.normalize(y_raw))
    snr_before = denoise.estimate_snr(y_raw, speech_raw)

    # 3. débruitage
    if opts.get("denoise", True):
        step("Débruitage (filtre + soustraction spectrale)", 0.10)
        y = audio.normalize(denoise.denoise(y_raw, speech_raw, strength=float(opts.get("denoise_strength", 0.85))))
    else:
        y = audio.normalize(y_raw)
    audio.save(d / "clean.wav", y)

    # 4. VAD sur le signal propre
    step("Découpage parole / silence", 0.16)
    speech = vad.speech_segments(y)
    snr_after = denoise.estimate_snr(y, speech) if opts.get("denoise", True) else snr_before
    if not speech:
        raise ValueError("Aucune parole détectée dans l'enregistrement.")

    # 5. diarisation + reconnaissance des voix enrôlées
    step("Qui parle quand ? (ECAPA)", 0.22)
    participant_ids = [p for p in opts.get("participants", []) if p]
    enrolled = store.all_embeddings(participant_ids or None)
    num = opts.get("num_speakers") or None
    diar = speakers.diarize(y, speech, num_speakers=int(num) if num else None, enrolled=enrolled,
                            progress=lambda msg: step(msg, 0.26))
    np.save(d / "centroids.npy", {k: v for k, v in diar.centroids.items()}, allow_pickle=True)

    # 6. transcription
    step("Transcription (faster-whisper)", 0.35)
    lang = opts.get("language") or C.DEFAULT_LANGUAGE
    lang = None if lang == "auto" else lang
    chunks = vad.merge_for_asr(speech)
    words, detected = transcribe.transcribe(
        y, chunks, lang, progress=lambda msg, f: step(msg, 0.35 + 0.5 * f))

    # 7. analyse
    step("Analyse et compte-rendu", 0.90)
    utts = analytics.utterances(words, diar)
    if opts.get("emotions", True) and utts:
        prosody.annotate(y, utts)
    turns = diar.turns()
    spk = diar.speakers
    for i, s in enumerate(spk):
        s["color"] = PALETTE[i % len(PALETTE)]
    silences = vad.silences(speech, duration)
    st = analytics.stats(utts, turns, spk, duration, speech, silences)
    names = {s["label"]: s["name"] for s in spk}

    result = {
        "id": mid,
        "title": meta["title"],
        "created": meta["created"],
        "language": detected,
        "duration": round(duration, 2),
        "denoised": bool(opts.get("denoise", True)),
        "snr_before": snr_before,
        "snr_after": snr_after,
        "speakers": spk,
        "speech_segments": [[round(s, 2), round(e, 2)] for s, e in speech],
        "turns": turns,
        "utterances": utts,
        "stats": st,
        "keywords": analytics.keywords(utts),
        "items": analytics.extract_items(utts, names),
        "processing_time": round(time.time() - t0, 1),
        "models": {"asr": f"faster-whisper {C.WHISPER_MODEL}", "vad": "Silero VAD v5",
                   "speaker": "SpeechBrain ECAPA-TDNN (VoxCeleb)", "denoise": "noisereduce"},
    }
    write_result(mid, result)
    write_meta(mid, status="done", step="Terminé", progress=1.0, duration=round(duration, 1),
               n_speakers=len(spk), speakers=[s["name"] for s in spk], processing_time=result["processing_time"])
    return result


# ---------------------------------------------------------------- édition après coup
def refresh_names(res: dict) -> None:
    names = {s["label"]: s["name"] for s in res["speakers"]}
    res["items"] = analytics.extract_items(res["utterances"], names)
    write_meta(res["id"], speakers=[s["name"] for s in res["speakers"]])


def rename_speaker(mid: str, label: int, name: str, enroll: bool = False) -> dict:
    res = read_result(mid)
    if res is None:
        raise FileNotFoundError(mid)
    spk = next((s for s in res["speakers"] if s["label"] == label), None)
    if spk is None:
        raise KeyError(label)
    spk["name"] = name.strip() or spk["name"]
    if enroll:
        cents = np.load(mdir(mid) / "centroids.npy", allow_pickle=True).item()
        emb = cents.get(label)
        if emb is None:
            raise KeyError("pas d'empreinte pour cet intervenant")
        talk = next((p["talk_time"] for p in res["stats"]["per_speaker"] if p["label"] == label), 0.0)
        person = store.add_sample(spk["name"], emb, talk, sid=spk.get("enrolled_id"))
        spk["enrolled_id"] = person["id"]
        spk["similarity"] = 1.0
    refresh_names(res)
    write_result(mid, res)
    return res


def merge_speakers(mid: str, src: int, dst: int) -> dict:
    """Fusionne l'intervenant src dans dst (correction manuelle de la diarisation)."""
    res = read_result(mid)
    if res is None:
        raise FileNotFoundError(mid)
    for u in res["utterances"]:
        if u["speaker"] == src:
            u["speaker"] = dst
            for w in u["words"]:
                w["speaker"] = dst
    for t in res["turns"]:
        if t["speaker"] == src:
            t["speaker"] = dst
    # re-fusion des interventions / tours consécutifs
    merged = []
    for u in res["utterances"]:
        if merged and merged[-1]["speaker"] == u["speaker"] and u["start"] - merged[-1]["end"] <= 1.5:
            m = merged[-1]
            m["end"] = u["end"]
            m["words"] += u["words"]
            m["text"] = analytics._join(m["words"])
        else:
            merged.append(u)
    for i, u in enumerate(merged):
        u["id"] = i
    res["utterances"] = merged
    turns = []
    for t in res["turns"]:
        if turns and turns[-1]["speaker"] == t["speaker"] and t["start"] - turns[-1]["end"] <= 0.5:
            turns[-1]["end"] = t["end"]
        else:
            turns.append(t)
    res["turns"] = turns
    res["speakers"] = [s for s in res["speakers"] if s["label"] != src]
    speech = [tuple(x) for x in res["speech_segments"]]
    res["stats"] = analytics.stats(merged, turns, res["speakers"], res["duration"], speech,
                                   res["stats"]["long_silences"])
    refresh_names(res)
    write_meta(mid, n_speakers=len(res["speakers"]))
    write_result(mid, res)
    return res
