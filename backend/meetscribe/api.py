"""API REST (FastAPI) de MeetScribe."""
from __future__ import annotations

import os
import re
import tempfile
import threading
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import audio, export, pipeline, speakers, vad
from . import config as C

app = FastAPI(title="MeetScribe", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

MAX_UPLOAD = 1024 * 1024 * 1024  # 1 Go


@app.on_event("startup")
def _startup() -> None:
    pipeline.resume_pending()
    # préchargement des modèles en tâche de fond : la première analyse démarre plus vite
    def warm():
        try:
            vad._get_model()
            speakers._get_encoder()
            from . import transcribe
            transcribe._get_model()
        except Exception as exc:  # noqa: BLE001
            print("[MeetScribe] préchargement des modèles impossible :", exc)
    threading.Thread(target=warm, daemon=True).start()


async def _save_upload(f: UploadFile) -> Path:
    suffix = Path(f.filename or "audio").suffix or ".bin"
    fd, name = tempfile.mkstemp(suffix=suffix, dir=C.DATA_DIR)
    os.close(fd)
    tmp = Path(name)
    size = 0
    with tmp.open("wb") as out:
        while chunk := await f.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD:
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, "Fichier trop volumineux (1 Go maximum).")
            out.write(chunk)
    if size == 0:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "Le fichier audio est vide.")
    return tmp


def _result_or_404(mid: str) -> dict:
    try:
        res = pipeline.read_result(mid)
    except FileNotFoundError:
        res = None
    if res is None:
        raise HTTPException(404, "Réunion introuvable ou pas encore analysée.")
    return res


def _safe_name(s: str) -> str:
    return re.sub(r"[^\w\-]+", "_", s, flags=re.UNICODE).strip("_")[:60] or "reunion"


def _voice_of(src: Path, wav: Path):
    """Conversion + VAD + empreinte vocale d'un extrait (exécuté dans un thread)."""
    audio.to_wav16k(src, wav)
    y = audio.normalize(audio.load(wav))
    segs = vad.speech_segments(y)
    emb = speakers.voiceprint(y, segs) if segs else None
    return y, segs, emb


@app.get("/api/health")
def health():
    return {"ok": True, "whisper": C.WHISPER_MODEL, "language": C.DEFAULT_LANGUAGE}


# ---------------------------------------------------------------- participants (enrôlement)
@app.get("/api/speakers")
def list_speakers():
    return pipeline.store.list()


@app.post("/api/speakers")
async def enroll(name: str = Form(...), file: UploadFile = File(...), speaker_id: str | None = Form(None)):
    name = name.strip()
    if not name:
        raise HTTPException(400, "Indiquez le nom du participant.")
    tmp = await _save_upload(file)
    wav = tmp.parent / (tmp.stem + "_16k.wav")
    try:
        y, segs, emb = await run_in_threadpool(_voice_of, tmp, wav)
        speech = sum(e - s for s, e in segs)
        if speech < 3.0:
            raise HTTPException(400, f"Seulement {speech:.1f} s de parole détectée : parlez au moins 5 secondes.")
        if emb is None:
            raise HTTPException(400, "Impossible de calculer l'empreinte vocale.")
        # avertissement si la voix ressemble déjà fortement à un autre participant
        similar = []
        for person, e in pipeline.store.all_embeddings():
            sim = float(e @ emb)
            if sim > 0.6 and person["name"].lower() != name.lower() and person["id"] != speaker_id:
                similar.append({"name": person["name"], "similarity": round(sim, 2)})
        person = pipeline.store.add_sample(name, emb, speech, sid=speaker_id)
        return {**person, "speech_seconds": round(speech, 1), "similar": similar}
    except audio.AudioError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        tmp.unlink(missing_ok=True)
        wav.unlink(missing_ok=True)


@app.post("/api/speakers/identify")
async def identify(file: UploadFile = File(...)):
    """Test d'identification : qui parle dans cet extrait ?"""
    tmp = await _save_upload(file)
    wav = tmp.parent / (tmp.stem + "_16k.wav")
    try:
        _, _, emb = await run_in_threadpool(_voice_of, tmp, wav)
        if emb is None:
            raise HTTPException(400, "Pas assez de parole dans l'extrait.")
        scores = sorted(({"id": p["id"], "name": p["name"], "similarity": round(float(e @ emb), 3)}
                         for p, e in pipeline.store.all_embeddings()), key=lambda s: -s["similarity"])
        best = scores[0] if scores and scores[0]["similarity"] >= C.ENROLL_MATCH_THRESHOLD else None
        return {"best": best, "scores": scores, "threshold": C.ENROLL_MATCH_THRESHOLD}
    except audio.AudioError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        tmp.unlink(missing_ok=True)
        wav.unlink(missing_ok=True)


class RenameBody(BaseModel):
    name: str


@app.patch("/api/speakers/{sid}")
def rename_person(sid: str, body: RenameBody):
    p = pipeline.store.rename(sid, body.name)
    if not p:
        raise HTTPException(404, "Participant introuvable.")
    return p


@app.delete("/api/speakers/{sid}")
def delete_person(sid: str):
    if not pipeline.store.delete(sid):
        raise HTTPException(404, "Participant introuvable.")
    return {"ok": True}


# ---------------------------------------------------------------- réunions
@app.get("/api/meetings")
def meetings():
    return pipeline.list_meetings()


@app.post("/api/meetings")
async def new_meeting(file: UploadFile = File(...), title: str = Form(""),
                      num_speakers: int | None = Form(None), participants: str = Form(""),
                      language: str = Form(C.DEFAULT_LANGUAGE), denoise: bool = Form(True),
                      emotions: bool = Form(True)):
    tmp = await _save_upload(file)
    opts = {"num_speakers": num_speakers if num_speakers and num_speakers > 0 else None,
            "participants": [p for p in participants.split(",") if p.strip()],
            "language": language, "denoise": denoise, "emotions": emotions}
    return pipeline.create_meeting(tmp, file.filename or "enregistrement.webm", title.strip(), opts)


@app.get("/api/meetings/{mid}")
def meeting(mid: str):
    try:
        meta = pipeline.read_meta(mid)
    except (FileNotFoundError, OSError) as exc:
        raise HTTPException(404, "Réunion introuvable.") from exc
    return {"meta": meta, "result": pipeline.read_result(mid) if meta["status"] == "done" else None}


@app.delete("/api/meetings/{mid}")
def remove_meeting(mid: str):
    pipeline.delete_meeting(mid)
    return {"ok": True}


class ReprocessBody(BaseModel):
    num_speakers: int | None = None
    participants: list[str] | None = None
    denoise: bool | None = None
    language: str | None = None


@app.post("/api/meetings/{mid}/reprocess")
def reprocess(mid: str, body: ReprocessBody):
    opts = {k: v for k, v in body.model_dump().items() if v is not None}
    if body.num_speakers == 0:
        opts["num_speakers"] = None
    return pipeline.reprocess(mid, opts)


class TitleBody(BaseModel):
    title: str


@app.patch("/api/meetings/{mid}")
def retitle(mid: str, body: TitleBody):
    res = _result_or_404(mid)
    res["title"] = body.title.strip() or res["title"]
    pipeline.write_result(mid, res)
    pipeline.write_meta(mid, title=res["title"])
    return res


class SpeakerEdit(BaseModel):
    name: str
    enroll: bool = False


@app.patch("/api/meetings/{mid}/speakers/{label}")
def edit_speaker(mid: str, label: int, body: SpeakerEdit):
    try:
        return pipeline.rename_speaker(mid, label, body.name, body.enroll)
    except (FileNotFoundError, KeyError) as exc:
        raise HTTPException(404, str(exc)) from exc


class MergeBody(BaseModel):
    into: int


@app.post("/api/meetings/{mid}/speakers/{label}/merge")
def merge(mid: str, label: int, body: MergeBody):
    if label == body.into:
        raise HTTPException(400, "Choisissez un autre intervenant.")
    try:
        return pipeline.merge_speakers(mid, label, body.into)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/meetings/{mid}/audio")
def meeting_audio(mid: str, version: str = "clean"):
    name = "clean.wav" if version == "clean" else "original.wav"
    try:
        p = pipeline.mdir(mid) / name
    except FileNotFoundError as exc:
        raise HTTPException(404) from exc
    if not p.exists():
        raise HTTPException(404, "Audio indisponible.")
    return FileResponse(p, media_type="audio/wav")


@app.get("/api/meetings/{mid}/export.{fmt}")
def export_report(mid: str, fmt: str):
    res = _result_or_404(mid)
    base = _safe_name(res["title"])
    if fmt == "pdf":
        return Response(export.to_pdf(res), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{base}.pdf"'})
    if fmt == "docx":
        return Response(export.to_docx(res),
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="{base}.docx"'})
    if fmt == "txt":
        return PlainTextResponse(export.to_txt(res),
                                 headers={"Content-Disposition": f'attachment; filename="{base}.txt"'})
    raise HTTPException(400, "Format inconnu (pdf, docx ou txt).")


# ---------------------------------------------------------------- frontend compilé
if C.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=C.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = C.FRONTEND_DIST / path
        if path and f.is_file() and C.FRONTEND_DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(C.FRONTEND_DIST / "index.html")
