"""Test de bout en bout sans serveur : enrôle les 3 voix de démo puis analyse demo/reunion_demo.wav."""
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from meetscribe import audio, export, pipeline, speakers, vad  # noqa: E402

DEMO = Path(__file__).resolve().parents[1] / "demo"
for n in ["Paul", "Julie", "Sarah"]:
    y = audio.normalize(audio.load(DEMO / f"enrolement_{n}.wav"))
    segs = vad.speech_segments(y)
    pipeline.store.add_sample(n, speakers.voiceprint(y, segs), sum(e - s for s, e in segs))
tmp = Path(tempfile.mktemp(suffix=".wav"))
shutil.copy(DEMO / "reunion_demo.wav", tmp)
mid = pipeline.create_meeting(tmp, "reunion_demo.wav", "Démo", {"denoise": True, "emotions": True, "language": "fr"})["id"]
while (m := pipeline.read_meta(mid))["status"] not in ("done", "error"):
    time.sleep(2)
print(m["status"], m.get("error"), m.get("processing_time"), "s")
r = pipeline.read_result(mid)
print("SNR", r["snr_before"], "->", r["snr_after"])
print("intervenants", [(s["name"], s["similarity"]) for s in r["speakers"]])
names = {s["label"]: s["name"] for s in r["speakers"]}
for u in r["utterances"]:
    print(f'{u["start"]:6.1f} {names.get(u["speaker"]):8s} {u.get("mood", ""):7s} {u["text"]}')
st = r["stats"]
print("interruptions", [(i["time"], names[i["by"]], names[i["victim"]]) for i in st["interruptions"]])
print("silences", st["long_silences"])
for p in st["per_speaker"]:
    print(names[p["label"]], p["talk_time"], "s", p["share"], "%", p["turns"], "tours")
for k, v in r["items"].items():
    print(k, [f'{i["speaker"]}: {i["text"]}' for i in v])
print("mots-clés", [k["word"] for k in r["keywords"]])
out = Path(pipeline.C.DATA_DIR)
(out / "cr.pdf").write_bytes(export.to_pdf(r))
(out / "cr.docx").write_bytes(export.to_docx(r))
print("exports :", out / "cr.pdf", out / "cr.docx")
