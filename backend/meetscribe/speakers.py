"""Thème 14 — Identification du locuteur.

* Empreintes vocales ECAPA-TDNN (SpeechBrain, entraîné sur VoxCeleb) : vecteur de 192 dimensions.
* Enrôlement : chaque participant lit ~10 s de texte, on stocke la moyenne de ses empreintes.
* Diarisation (« qui parle quand ») :
    1. fenêtres glissantes de 1,5 s (pas 0,75 s) dans les zones de parole du VAD ;
    2. une empreinte par fenêtre ;
    3. regroupement hiérarchique (distance cosinus), nombre de locuteurs choisi
       par l'utilisateur ou estimé par le score de silhouette ;
    4. chaque groupe est comparé aux participants enrôlés → nom réel si similarité ≥ seuil ;
    5. vote sur une grille de 100 ms puis lissage → tours de parole.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import config as C

_encoder = None
_lock = threading.Lock()
FRAME = 0.1  # résolution de la grille de vote (s)


# ---------------------------------------------------------------- empreintes
def _get_encoder():
    global _encoder
    with _lock:
        if _encoder is None:
            from speechbrain.inference.speaker import EncoderClassifier
            kwargs = {}
            try:  # Windows : éviter les liens symboliques (droits administrateur)
                from speechbrain.utils.fetching import LocalStrategy
                kwargs["local_strategy"] = LocalStrategy.COPY
            except Exception:  # noqa: BLE001
                pass
            _encoder = EncoderClassifier.from_hparams(
                source="speechbrain/spkrec-ecapa-voxceleb",
                savedir=str(C.MODELS_DIR / "spkrec-ecapa-voxceleb"),
                run_opts={"device": "cpu"},
                **kwargs,
            )
    return _encoder


def _l2(x: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.maximum(n, 1e-9)


def embed_chunks(y: np.ndarray, spans: list[tuple[float, float]], batch: int = 32) -> np.ndarray:
    """Une empreinte normalisée (192,) par intervalle [début, fin]."""
    import torch

    if not spans:
        return np.zeros((0, 192), dtype=np.float32)
    enc = _get_encoder()
    out = []
    for i in range(0, len(spans), batch):
        part = spans[i:i + batch]
        clips = [y[int(s * C.SAMPLE_RATE):int(e * C.SAMPLE_RATE)] for s, e in part]
        L = max(len(c) for c in clips)
        wavs = np.zeros((len(clips), L), dtype=np.float32)
        lens = np.zeros(len(clips), dtype=np.float32)
        for j, c in enumerate(clips):
            wavs[j, :len(c)] = c
            lens[j] = len(c) / L
        with _lock, torch.no_grad():
            e = enc.encode_batch(torch.from_numpy(wavs), torch.from_numpy(lens))
        out.append(e.squeeze(1).cpu().numpy())
    return _l2(np.concatenate(out).astype(np.float32))


def sliding_windows(segs: list[tuple[float, float]]) -> list[tuple[float, float]]:
    wins = []
    W, H = C.EMB_WINDOW_S, C.EMB_HOP_S
    for s, e in segs:
        if e - s < C.EMB_MIN_S:
            continue
        if e - s <= W:
            wins.append((s, e))
            continue
        t = s
        while t + W <= e:
            wins.append((t, t + W))
            t += H
        if wins[-1][1] < e - 0.2:
            wins.append((e - W, e))
    return wins


def voiceprint(y: np.ndarray, segs: list[tuple[float, float]]) -> np.ndarray | None:
    """Empreinte moyenne d'un enregistrement (pour l'enrôlement)."""
    wins = sliding_windows(segs) or ([(0.0, len(y) / C.SAMPLE_RATE)] if len(y) > C.SAMPLE_RATE else [])
    if not wins:
        return None
    emb = embed_chunks(y, wins)
    return _l2(emb.mean(axis=0))


# ---------------------------------------------------------------- annuaire des voix enrôlées
class SpeakerStore:
    def __init__(self, root: Path = C.SPEAKERS_DIR):
        self.root = root
        self.index_path = root / "index.json"
        self._lock = threading.Lock()

    def _read(self) -> list[dict]:
        if not self.index_path.exists():
            return []
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def _write(self, items: list[dict]) -> None:
        self.index_path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    def list(self) -> list[dict]:
        return self._read()

    def get(self, sid: str) -> dict | None:
        return next((s for s in self._read() if s["id"] == sid), None)

    def embedding(self, sid: str) -> np.ndarray | None:
        p = self.root / f"{sid}.npy"
        return np.load(p) if p.exists() else None

    def all_embeddings(self, ids: list[str] | None = None) -> list[tuple[dict, np.ndarray]]:
        out = []
        for s in self._read():
            if ids and s["id"] not in ids:
                continue
            e = self.embedding(s["id"])
            if e is not None:
                out.append((s, _l2(e)))
        return out

    def add_sample(self, name: str, emb: np.ndarray, duration: float, sid: str | None = None) -> dict:
        """Crée un participant ou ajoute un échantillon (moyenne pondérée des empreintes)."""
        with self._lock:
            items = self._read()
            cur = next((s for s in items if s["id"] == sid), None) if sid else None
            if cur is None:
                cur = next((s for s in items if s["name"].strip().lower() == name.strip().lower()), None)
            if cur is None:
                cur = {"id": uuid.uuid4().hex[:10], "name": name.strip(), "samples": 0,
                       "duration": 0.0, "created": time.time()}
                items.append(cur)
                old = None
            else:
                old = self.embedding(cur["id"])
            n = cur["samples"]
            new = emb if old is None else _l2(old * n + emb)
            np.save(self.root / f"{cur['id']}.npy", new.astype(np.float32))
            cur["samples"] = n + 1
            cur["duration"] = round(cur["duration"] + duration, 1)
            cur["updated"] = time.time()
            self._write(items)
            return cur

    def rename(self, sid: str, name: str) -> dict | None:
        with self._lock:
            items = self._read()
            for s in items:
                if s["id"] == sid:
                    s["name"] = name.strip()
                    self._write(items)
                    return s
        return None

    def delete(self, sid: str) -> bool:
        with self._lock:
            items = self._read()
            keep = [s for s in items if s["id"] != sid]
            if len(keep) == len(items):
                return False
            self._write(keep)
            (self.root / f"{sid}.npy").unlink(missing_ok=True)
            return True


# ---------------------------------------------------------------- diarisation
@dataclass
class Diarization:
    frames: np.ndarray                 # étiquette par trame de 100 ms (-1 = pas de parole)
    speakers: list[dict] = field(default_factory=list)
    centroids: dict[int, np.ndarray] = field(default_factory=dict)

    def label_at(self, t: float) -> int:
        if len(self.frames) == 0:
            return -1
        i = min(max(int(t / FRAME), 0), len(self.frames) - 1)
        if self.frames[i] >= 0:
            return int(self.frames[i])
        # trame sans parole : on prend la trame étiquetée la plus proche
        for d in range(1, 30):
            for j in (i - d, i + d):
                if 0 <= j < len(self.frames) and self.frames[j] >= 0:
                    return int(self.frames[j])
        return int(self.frames[self.frames >= 0][0]) if (self.frames >= 0).any() else -1

    def turns(self, min_gap: float = 0.5) -> list[dict]:
        out: list[dict] = []
        cur, start = -1, 0
        for i, lab in enumerate(list(self.frames) + [-1]):
            if lab != cur:
                if cur >= 0:
                    out.append({"speaker": cur, "start": start * FRAME, "end": i * FRAME})
                cur, start = lab, i
        merged: list[dict] = []
        for t in out:
            if merged and merged[-1]["speaker"] == t["speaker"] and t["start"] - merged[-1]["end"] <= min_gap:
                merged[-1]["end"] = t["end"]
            else:
                merged.append(dict(t))
        for t in merged:
            t["start"], t["end"] = round(t["start"], 2), round(t["end"], 2)
        return merged


def _choose_k(X: np.ndarray, max_k: int) -> int:
    from sklearn.cluster import AgglomerativeClustering
    from sklearn.metrics import silhouette_score

    n = len(X)
    if n < 4:
        return 1
    # Si toutes les fenêtres se ressemblent fortement → un seul locuteur.
    sim = X @ X.T
    if np.median(sim[np.triu_indices(n, 1)]) > 0.65:
        return 1
    best_k, best_s = 1, 0.08
    for k in range(2, min(max_k, n - 1) + 1):
        lab = AgglomerativeClustering(n_clusters=k, metric="cosine", linkage="average").fit_predict(X)
        if len(set(lab)) < 2:
            continue
        s = silhouette_score(X, lab, metric="cosine")
        if s > best_s + 0.01:   # préférence pour le plus petit k à score égal
            best_k, best_s = k, s
    return best_k


WIN_MATCH = 0.25  # similarité minimale fenêtre ↔ voix enrôlée


def _anchored_clusters(X: np.ndarray, enrolled: list[tuple[dict, np.ndarray]],
                       num_speakers: int | None):
    """Diarisation guidée par les voix enrôlées.

    Les empreintes des participants présents servent de centres initiaux ; les fenêtres
    qui ne ressemblent à aucun d'eux sont regroupées à part (personnes non enrôlées).
    Retourne (étiquettes, {groupe: (participant, similarité)}) ou None si aucun
    participant enrôlé n'est reconnu dans la réunion.
    """
    E = np.stack([e for _, e in enrolled])
    S = X @ E.T
    best, best_sim = S.argmax(1), S.max(1)
    n = len(X)
    min_count = max(3, int(0.04 * n))
    counts = [(int(((best == j) & (best_sim >= WIN_MATCH)).sum()), j) for j in range(len(enrolled))]
    present = [j for c, j in sorted(counts, reverse=True) if c >= min_count]
    if not present:
        return None
    if num_speakers:
        present = present[:num_speakers]

    # voix inconnues : fenêtres trop éloignées de tous les participants présents
    unknown = S[:, present].max(1) < WIN_MATCH
    extra: list[np.ndarray] = []
    n_extra = None
    if num_speakers:
        n_extra = max(0, num_speakers - len(present))
    elif unknown.sum() >= max(4, int(0.08 * n)):
        n_extra = _choose_k(X[unknown], C.MAX_SPEAKERS - len(present))
    if n_extra and unknown.sum() >= n_extra:
        sub = _cluster(X[unknown], n_extra)
        extra = [_l2(X[unknown][sub == c].mean(0)) for c in range(n_extra) if (sub == c).any()]

    anchors = [E[j] for j in present]
    cents = np.stack(anchors + extra)
    for _ in range(4):
        lab = np.argmax(X @ cents.T, axis=1)
        new = []
        for c in range(len(cents)):
            members = X[lab == c]
            if len(members) == 0:
                new.append(cents[c])
            elif c < len(anchors):  # le centre reste « accroché » à l'empreinte enrôlée
                new.append(_l2(0.5 * anchors[c] + 0.5 * _l2(members.mean(0))))
            else:
                new.append(_l2(members.mean(0)))
        cents = np.stack(new)
    lab = np.argmax(X @ cents.T, axis=1)
    match = {}
    for c, j in enumerate(present):
        if (lab == c).any():
            match[c] = (enrolled[j][0], float(_l2(X[lab == c].mean(0)) @ E[j]))
    return lab, match


def _cluster(X: np.ndarray, k: int) -> np.ndarray:
    from sklearn.cluster import AgglomerativeClustering
    if k <= 1 or len(X) < 2:
        return np.zeros(len(X), dtype=int)
    k = min(k, len(X))
    lab = AgglomerativeClustering(n_clusters=k, metric="cosine", linkage="average").fit_predict(X)
    # Raffinement : réaffectation au centroïde le plus proche (2 itérations type k-means).
    for _ in range(2):
        cents = np.stack([_l2(X[lab == c].mean(0)) for c in range(k) if (lab == c).any()])
        lab = np.argmax(X @ cents.T, axis=1)
    return lab


def diarize(y: np.ndarray, segs: list[tuple[float, float]], *,
            num_speakers: int | None = None,
            enrolled: list[tuple[dict, np.ndarray]] | None = None,
            progress=None) -> Diarization:
    duration = len(y) / C.SAMPLE_RATE
    n_frames = int(np.ceil(duration / FRAME)) + 1
    frames = np.full(n_frames, -1, dtype=int)
    wins = sliding_windows(segs)
    if not wins:
        # Trop peu de parole pour une empreinte : un seul locuteur.
        for s, e in segs:
            frames[int(s / FRAME):int(np.ceil(e / FRAME))] = 0
        d = Diarization(frames=frames)
        d.speakers = [{"label": 0, "name": "Intervenant 1", "enrolled_id": None, "similarity": None}] if segs else []
        return d

    if progress:
        progress(f"Empreintes vocales ECAPA ({len(wins)} fenêtres)")
    X = embed_chunks(y, wins)

    anchored = _anchored_clusters(X, enrolled, num_speakers) if enrolled else None
    if anchored is not None:
        lab, match = anchored
    else:
        k = num_speakers or _choose_k(X, C.MAX_SPEAKERS)
        lab = _cluster(X, k)
        match = {}

    # --- association aux voix enrôlées
    clusters = sorted(set(lab.tolist()))
    cents = {c: _l2(X[lab == c].mean(0)) for c in clusters}
    if enrolled and anchored is None:
        E = np.stack([e for _, e in enrolled])
        for c in clusters:
            sims = E @ cents[c]
            j = int(np.argmax(sims))
            if sims[j] >= C.ENROLL_MATCH_THRESHOLD:
                match[c] = (enrolled[j][0], float(sims[j]))
        # deux groupes reconnus comme la même personne → fusion
        by_person: dict[str, int] = {}
        for c in clusters:
            if c in match:
                pid = match[c][0]["id"]
                if pid in by_person:
                    keep = by_person[pid]
                    lab[lab == c] = keep
                    if match[c][1] > match[keep][1]:
                        match[keep] = match[c]
                    del match[c]
                else:
                    by_person[pid] = c
        clusters = sorted(set(lab.tolist()))
        cents = {c: _l2(X[lab == c].mean(0)) for c in clusters}

    # --- vote sur la grille de 100 ms
    votes = np.zeros((n_frames, max(clusters) + 1), dtype=np.float32)
    for (s, e), l in zip(wins, lab):
        a, b = int(s / FRAME), int(np.ceil(e / FRAME))
        mid = (a + b) / 2
        idx = np.arange(a, min(b, n_frames))
        votes[idx, l] += 1.0 - 0.5 * np.abs(idx - mid) / max(b - a, 1)  # poids plus fort au centre
    in_speech = np.zeros(n_frames, dtype=bool)
    for s, e in segs:
        in_speech[int(s / FRAME):int(np.ceil(e / FRAME))] = True
    has_vote = votes.sum(1) > 0
    frames[in_speech & has_vote] = np.argmax(votes[in_speech & has_vote], axis=1)
    # segments trop courts : étiquette de la trame voisine
    d = Diarization(frames=frames)
    for i in np.where(in_speech & ~has_vote)[0]:
        frames[i] = d.label_at(i * FRAME) if (frames >= 0).any() else 0
    # lissage : supprime les changements de locuteur de moins de 0,4 s
    frames = _smooth(frames, min_run=4)

    # --- renumérotation par ordre d'apparition
    order: list[int] = []
    for l in frames:
        if l >= 0 and l not in order:
            order.append(int(l))
    remap = {old: new for new, old in enumerate(order)}
    frames = np.array([remap.get(int(l), -1) if l >= 0 else -1 for l in frames], dtype=int)

    speakers, centroids, unknown = [], {}, 0
    for old in order:
        new = remap[old]
        if old in match:
            person, sim = match[old]
            speakers.append({"label": new, "name": person["name"], "enrolled_id": person["id"],
                             "similarity": round(sim, 3)})
        else:
            unknown += 1
            best = None
            if enrolled:
                sims = np.stack([e for _, e in enrolled]) @ cents[old]
                best = round(float(sims.max()), 3)
            speakers.append({"label": new, "name": f"Intervenant {unknown}", "enrolled_id": None,
                             "similarity": best})
        centroids[new] = cents[old]
    return Diarization(frames=frames, speakers=speakers, centroids=centroids)


def _smooth(frames: np.ndarray, min_run: int) -> np.ndarray:
    f = frames.copy()
    i, n = 0, len(f)
    while i < n:
        j = i
        while j < n and f[j] == f[i]:
            j += 1
        if f[i] >= 0 and j - i < min_run:
            left = f[i - 1] if i > 0 else -1
            right = f[j] if j < n else -1
            repl = left if left >= 0 else right
            if repl >= 0:
                f[i:j] = repl
        i = j
    return f
