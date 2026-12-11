"""Construction de la transcription par locuteur, statistiques du tableau de bord,
et extraction (par règles) des décisions, actions et mots-clés pour le compte-rendu."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from . import config as C
from .speakers import Diarization


# ---------------------------------------------------------------- transcription par locuteur
def utterances(words: list[dict], diar: Diarization, max_gap: float = 1.5) -> list[dict]:
    """Regroupe les mots consécutifs d'un même locuteur en interventions."""
    out: list[dict] = []
    for w in words:
        if out and not re.search(r"\w", w["word"]):
            # ponctuation isolée (« ? », « . ») : elle termine la phrase précédente
            w["speaker"] = out[-1]["speaker"]
            out[-1]["words"].append(w)
            continue
        spk = diar.label_at((w["start"] + w["end"]) / 2)
        w["speaker"] = spk
        if out and out[-1]["speaker"] == spk and w["start"] - out[-1]["end"] <= max_gap:
            u = out[-1]
            u["end"] = w["end"]
            u["words"].append(w)
        else:
            out.append({"speaker": spk, "start": w["start"], "end": w["end"], "words": [w]})
    for i, u in enumerate(out):
        u["id"] = i
        u["text"] = _join(u["words"])
        u["confidence"] = round(sum(w["prob"] for w in u["words"]) / len(u["words"]), 3)
    return out


def _join(words: list[dict]) -> str:
    # chaque mot Whisper porte son espace de tête : il suffit de concaténer
    txt = "".join(w["word"] for w in words)
    return re.sub(r"\s{2,}", " ", txt).strip()


# ---------------------------------------------------------------- statistiques
def stats(utts: list[dict], turns: list[dict], speakers: list[dict], duration: float,
          speech: list[tuple[float, float]], silences: list[dict]) -> dict:
    per: dict[int, dict] = {s["label"]: {"label": s["label"], "talk_time": 0.0, "turns": 0,
                                          "words": 0, "interruptions_made": 0,
                                          "interruptions_received": 0, "longest_turn": 0.0,
                                          "animated": 0, "utterances": 0}
                            for s in speakers}
    for t in turns:
        p = per.setdefault(t["speaker"], {"label": t["speaker"], "talk_time": 0.0, "turns": 0, "words": 0,
                                          "interruptions_made": 0, "interruptions_received": 0,
                                          "longest_turn": 0.0, "animated": 0, "utterances": 0})
        d = t["end"] - t["start"]
        p["talk_time"] += d
        p["turns"] += 1
        p["longest_turn"] = max(p["longest_turn"], d)
    for u in utts:
        if u["speaker"] in per:
            per[u["speaker"]]["words"] += len(u["words"])
            per[u["speaker"]]["utterances"] += 1
            if u.get("mood") == "animé":
                per[u["speaker"]]["animated"] += 1

    interruptions = detect_interruptions(utts)
    for it in interruptions:
        per[it["by"]]["interruptions_made"] += 1
        per[it["victim"]]["interruptions_received"] += 1

    total_talk = sum(p["talk_time"] for p in per.values()) or 1.0
    for p in per.values():
        p["share"] = round(100 * p["talk_time"] / total_talk, 1)
        p["wpm"] = round(60 * p["words"] / p["talk_time"], 0) if p["talk_time"] > 1 else 0
        p["talk_time"] = round(p["talk_time"], 1)
        p["longest_turn"] = round(p["longest_turn"], 1)

    speech_time = sum(e - s for s, e in speech)
    changes = sum(1 for a, b in zip(turns, turns[1:]) if a["speaker"] != b["speaker"])
    return {
        "duration": round(duration, 1),
        "speech_time": round(speech_time, 1),
        "silence_time": round(max(duration - speech_time, 0), 1),
        "speech_ratio": round(100 * speech_time / duration, 1) if duration else 0,
        "speaker_changes": changes,
        "long_silences": silences,
        "interruptions": interruptions,
        "per_speaker": sorted(per.values(), key=lambda p: -p["talk_time"]),
    }


# phrase terminée : « . », « ? » ou « ! » final — mais pas « ... » / « … » (phrase en suspens)
_END = re.compile(r"(?<!\.)[.?!]$")


def detect_interruptions(utts: list[dict]) -> list[dict]:
    """Interruption = B prend la parole moins de 0,25 s après A (ou en chevauchement)
    alors que la phrase de A n'est pas terminée (pas de ponctuation finale)."""
    out = []
    for a, b in zip(utts, utts[1:]):
        if a["speaker"] == b["speaker"] or a["speaker"] < 0 or b["speaker"] < 0:
            continue
        gap = b["start"] - a["end"]
        if gap <= C.INTERRUPT_MAX_GAP_S and not _END.search(a["text"]):
            out.append({"time": round(b["start"], 2), "by": b["speaker"], "victim": a["speaker"],
                        "gap": round(gap, 2), "context": a["text"][-60:]})
    return out


# ---------------------------------------------------------------- compte-rendu (règles)
_ACTION = re.compile(
    r"\b(je vais|je m'en occupe|je m'occupe|on va|il faut|il faudrait|faudra|on doit|tu peux|vous pouvez|"
    r"pourrais-tu|pourriez-vous|à faire|prochaine étape|d'ici|avant (lundi|mardi|mercredi|jeudi|vendredi|"
    r"samedi|dimanche|demain|la fin|le \d+)|deadline|échéance|je te l'envoie|je vous l'envoie|"
    r"i will|i'll|we need to|we should|action item|next step|by (monday|tuesday|wednesday|thursday|friday|tomorrow))\b",
    re.I)
_DECISION = re.compile(
    r"\b(on a décidé|c'est décidé|on part sur|on valide|validé|c'est validé|on retient|on garde|on choisit|"
    r"d'accord pour|on est d'accord|ok pour|adopté|on fait comme ça|décision|"
    r"we decided|let's go with|agreed|approved)\b", re.I)
_QUESTION = re.compile(r"\?\s*$")

_STOP = set("""
a à ai aie ainsi alors après as au aucun aussi autre aux avais avait avant avec avez avoir avons bah ben bien
bon c ça car ce ceci cela celle celui ces cet cette chez ci comme comment d dans de des deux dire dit do donc
dont du elle elles en encore enfin est et était été être eu eux fait faire faut fois font hein hum il ils
j je juste l la là le les leur leurs lui m ma mais me même mes moi moins mon n ne ni non nos notre nous o oh
on ont ou où oui ouais par parce pas peu peut peux plus pour pourquoi qu quand que quel quelle quelque qui
quoi s sa sans se ses si sien soit son sont sous suis sur t ta te tes toi ton tous tout toute toutes très tu
un une va vais vas voilà vos votre vous vu y euh truc chose choses ok okay alors voir veux vraiment rien
the and to of a in is it that you for on with this be are was we i have not so but just they at do what
like yeah well there can if or my your all about know think one get go really right
""".split())


def _norm(w: str) -> str:
    w = w.strip().lower().strip(".,;:!?…\"'«»()[]-–— ")
    w = re.sub(r"^[ldjmnstcq]['’]", "", w)
    return w


def keywords(utts: list[dict], n: int = 12) -> list[dict]:
    c: Counter = Counter()
    for u in utts:
        for w in u["words"]:
            t = _norm(w["word"])
            if len(t) >= 4 and t not in _STOP and not t.isdigit():
                c[t] += 1
    return [{"word": w, "count": k} for w, k in c.most_common(n) if k >= 2]


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.?!…])\s+", text) if len(s.strip()) > 3]


def extract_items(utts: list[dict], names: dict[int, str]) -> dict:
    actions, decisions, questions = [], [], []
    for u in utts:
        who = names.get(u["speaker"], "?")
        for s in _sentences(u["text"]):
            item = {"speaker": who, "time": u["start"], "text": s}
            if _DECISION.search(s):
                decisions.append(item)
            elif _ACTION.search(s):
                actions.append(item)
            elif _QUESTION.search(s) and len(s.split()) >= 5:
                questions.append(item)
    return {"actions": actions[:25], "decisions": decisions[:25], "questions": questions[:15]}


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
