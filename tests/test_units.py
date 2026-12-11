"""Tests rapides (sans les gros modèles) : VAD utilitaires, débruitage, analyse, exports, API."""
import numpy as np
import pytest

from meetscribe import analytics, denoise, export, speakers, vad
from meetscribe.config import SAMPLE_RATE


class FakeDiar:
    def __init__(self, spans):
        self.spans = spans  # [(start, end, label)]

    def label_at(self, t):
        return next((l for s, e, l in self.spans if s <= t < e), 0)


def W(start, end, word, prob=0.9):
    return {"start": start, "end": end, "word": word, "prob": prob}


def test_merge_for_asr_respects_max_len():
    segs = [(0, 5), (5.5, 12), (12.3, 40), (45, 46)]
    chunks = vad.merge_for_asr(segs, max_gap=1.0, max_len=28.0)
    assert all(e - s <= 28.0 + 1e-6 for s, e in chunks)
    assert chunks[0][0] == 0 and chunks[-1] == (45, 46)


def test_silences():
    sil = vad.silences([(1, 3), (6, 8)], duration=12, min_len=2.0)
    assert [(s["start"], s["end"]) for s in sil] == [(3, 6), (8, 12)]


def test_denoise_improves_snr():
    rng = np.random.default_rng(0)
    t = np.arange(4 * SAMPLE_RATE) / SAMPLE_RATE
    speech = [(1.0, 3.0)]
    clean = np.where((t >= 1) & (t < 3), 0.5 * np.sin(2 * np.pi * 220 * t), 0).astype(np.float32)
    noisy = clean + 0.05 * rng.standard_normal(len(t)).astype(np.float32)
    before = denoise.estimate_snr(noisy, speech)
    after = denoise.estimate_snr(denoise.denoise(noisy, speech), speech)
    assert after > before + 5


def test_sliding_windows_cover_segments():
    wins = speakers.sliding_windows([(0, 4.0), (5, 5.3), (6, 7)])
    assert wins[0] == (0, 1.5) and wins[-1] == (6, 7)
    assert all(e - s <= 1.5 + 1e-9 for s, e in wins)
    assert not any(s >= 5 and e <= 5.3 for s, e in wins)  # segment trop court ignoré


def test_anchored_clusters_names_enrolled_and_unknown():
    rng = np.random.default_rng(1)
    base = speakers._l2(rng.standard_normal((3, 192)))
    X = np.vstack([speakers._l2(base[i] + 0.35 * rng.standard_normal((20, 192)) / np.sqrt(192) * 10)
                   for i in range(3)])
    enrolled = [({"id": "a", "name": "Ana"}, base[0]), ({"id": "b", "name": "Bob"}, base[1])]
    lab, match = speakers._anchored_clusters(X, enrolled, None)
    names = {c: p["name"] for c, (p, _) in match.items()}
    assert sorted(names.values()) == ["Ana", "Bob"]
    assert len(set(lab[40:])) == 1 and lab[40] not in match  # 3e voix = inconnue, un seul groupe


def test_utterances_interruptions_and_items():
    words = [W(0.0, 0.4, "On"), W(0.4, 0.8, " a"), W(0.8, 1.2, " décidé"), W(1.2, 1.5, " de"),
             W(1.5, 2.0, " partir."), W(2.1, 2.4, " Et"), W(2.4, 2.8, " je"), W(2.8, 3.0, " pense"),
             W(3.05, 3.4, "Attends"), W(3.4, 3.8, ","), W(3.8, 4.2, " je"), W(4.2, 4.6, " vais"),
             W(4.6, 5.0, " envoyer"), W(5.0, 5.4, " le"), W(5.4, 5.9, " rapport.")]
    diar = FakeDiar([(0, 3.02, 0), (3.02, 9, 1)])
    utts = analytics.utterances(words, diar)
    assert [u["speaker"] for u in utts] == [0, 1]
    assert utts[1]["text"] == "Attends, je vais envoyer le rapport."
    inter = analytics.detect_interruptions(utts)
    assert len(inter) == 1 and inter[0]["by"] == 1 and inter[0]["victim"] == 0
    items = analytics.extract_items(utts, {0: "Ana", 1: "Bob"})
    assert items["decisions"][0]["speaker"] == "Ana"
    assert items["actions"][0]["speaker"] == "Bob"


def test_no_interruption_after_finished_sentence_or_ellipsis():
    a = {"speaker": 0, "start": 0, "end": 2, "text": "C'est fini."}
    b = {"speaker": 1, "start": 2.1, "end": 3, "text": "Oui."}
    assert analytics.detect_interruptions([a, b]) == []
    a["text"] = "et je pense que..."
    assert len(analytics.detect_interruptions([a, b])) == 1


def _fake_result():
    words = [W(0, 0.5, "Bonjour"), W(0.5, 1, " à"), W(1, 1.6, " tous."), W(2, 2.5, "Il"), W(2.5, 3, " faut"),
             W(3, 3.6, " finir.")]
    utts = analytics.utterances(words, FakeDiar([(0, 1.8, 0), (1.8, 9, 1)]))
    spk = [{"label": 0, "name": "Ana", "color": "#2563eb", "enrolled_id": None, "similarity": None},
           {"label": 1, "name": "Bob", "color": "#d97706", "enrolled_id": None, "similarity": None}]
    turns = [{"speaker": 0, "start": 0, "end": 1.6}, {"speaker": 1, "start": 2, "end": 3.6}]
    st = analytics.stats(utts, turns, spk, 5.0, [(0, 1.6), (2, 3.6)], [])
    return {"id": "x", "title": "Test", "created": 1.7e9, "duration": 5.0, "speakers": spk, "utterances": utts,
            "turns": turns, "stats": st, "keywords": [], "items": analytics.extract_items(utts, {0: "Ana", 1: "Bob"})}


def test_stats_and_exports():
    res = _fake_result()
    per = {p["label"]: p for p in res["stats"]["per_speaker"]}
    assert per[0]["talk_time"] == 1.6 and per[1]["share"] == 50.0
    assert export.to_pdf(res)[:4] == b"%PDF"
    assert export.to_docx(res)[:2] == b"PK"
    assert "Bob : Il faut finir." in export.to_txt(res)


def test_api_basics():
    from fastapi.testclient import TestClient
    from meetscribe.api import app

    c = TestClient(app)
    assert c.get("/api/health").json()["ok"]
    assert c.get("/api/speakers").json() == []
    assert c.get("/api/meetings").json() == []
    assert c.get("/api/meetings/inconnu").status_code == 404
    r = c.post("/api/speakers", data={"name": "  "}, files={"file": ("a.wav", b"123", "audio/wav")})
    assert r.status_code == 400
