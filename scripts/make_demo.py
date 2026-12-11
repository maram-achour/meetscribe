"""Génère une réunion de démonstration à 3 voix (synthèse vocale Windows) + bruit de fond,
ainsi qu'un extrait d'enrôlement par participant.

    .venv\\Scripts\\python.exe scripts\\make_demo.py

Sortie : demo/reunion_demo.wav, demo/enrolement_<nom>.wav
Nécessite les voix françaises Windows « Paul », « Julie » et « Hortense » (OneCore).
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo"
PS1 = Path(__file__).with_name("tts_winrt.ps1")
SR = 16_000

VOICES = {"Paul": "Paul", "Julie": "Julie", "Sarah": "Hortense"}

ENROL = {
    "Paul": "Bonjour, je suis Paul, chef de projet. Je m'occupe du planning et du suivi des équipes. "
            "Le traitement du signal audio permet de reconnaître une voix à partir de son timbre.",
    "Julie": "Bonjour, je m'appelle Julie et je suis développeuse. Je travaille sur l'application mobile "
             "et sur l'interface web. Un, deux, trois, quatre, cinq, six, sept, huit.",
    "Sarah": "Bonjour, ici Sarah, responsable qualité. Je prépare les tests et la recette du produit. "
             "La reconnaissance du locuteur utilise une empreinte vocale de la personne.",
}

# (locuteur, texte, pause avant en secondes ; négatif = chevauchement → interruption)
DIALOGUE = [
    ("Paul", "Bonjour à tous. On fait le point sur le projet de l'application de réservation.", 0.5),
    ("Julie", "Bonjour Paul. Côté développement, l'écran de paiement est terminé depuis hier.", 0.6),
    ("Sarah", "Super. Est-ce que tu as pu corriger le bug sur la page de connexion ?", 0.5),
    ("Julie", "Oui, c'est corrigé. Il reste encore un problème d'affichage sur les petits écrans, et je pense que", 0.4),
    ("Paul", "Attends, on en parle juste après. D'abord le planning.", -0.15),
    ("Paul", "La démo client est prévue le vingt novembre. Il faut que la version de test soit prête avant vendredi.", 0.4),
    ("Sarah", "Je vais préparer le plan de tests cette semaine et je vous l'envoie jeudi.", 0.6),
    ("Julie", "Et pour l'hébergement, on reste sur le serveur actuel ou on passe sur le cloud ?", 0.5),
    ("Paul", "On a décidé de rester sur le serveur actuel jusqu'à la démo. On verra la migration en décembre.", 0.7),
    ("Sarah", "D'accord, ça me va.", 3.2),
    ("Julie", "Pour l'affichage sur mobile, je m'en occupe demain matin.", 0.5),
    ("Paul", "Parfait. Sarah, tu peux aussi vérifier l'accessibilité des formulaires ?", 0.5),
    ("Sarah", "Oui, je regarde ça. On valide aussi la nouvelle charte graphique ?", 0.5),
    ("Paul", "Oui, c'est validé. Merci à toutes les deux, on se retrouve vendredi pour la revue.", 0.6),
]


def tts(voice: str, text: str) -> np.ndarray:
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "t.wav"
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1),
                        "-Voice", voice, "-Text", text, "-Out", str(out)], check=True)
        y, sr = sf.read(out, dtype="float32", always_2d=True)
    y = y.mean(1)
    if sr != SR:
        from scipy.signal import resample_poly
        g = np.gcd(sr, SR)
        y = resample_poly(y, SR // g, sr // g).astype(np.float32)
    # retire les silences de début / fin produits par la synthèse
    idx = np.where(np.abs(y) > 0.01)[0]
    return y[idx[0]:idx[-1] + 1] if len(idx) else y


def room(y: np.ndarray, seed: int) -> np.ndarray:
    """Petite réverbération + gain propre à chaque personne (distance au micro)."""
    rng = np.random.default_rng(seed)
    ir_len = int(0.18 * SR)
    ir = rng.standard_normal(ir_len) * np.exp(-np.linspace(0, 9, ir_len))
    ir[0] = 1.0
    wet = np.convolve(y, ir * 0.18)[: len(y)]
    return (wet * rng.uniform(0.6, 1.0)).astype(np.float32)


def noise(n: int, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n)
    f = np.fft.rfftfreq(n, 1 / SR)
    pink = np.fft.irfft(np.fft.rfft(white) / np.sqrt(np.maximum(f, 20)), n)
    pink /= np.std(pink)
    t = np.arange(n) / SR
    hum = 0.3 * np.sin(2 * np.pi * 50 * t) + 0.15 * np.sin(2 * np.pi * 100 * t)  # ronflement secteur
    return (pink + hum).astype(np.float32)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, voice in VOICES.items():
        y = tts(voice, ENROL[name])
        sf.write(OUT / f"enrolement_{name}.wav", y / np.max(np.abs(y)) * 0.8, SR)
        print("enrôlement", name, f"{len(y) / SR:.1f} s")

    seeds = {n: i for i, n in enumerate(VOICES)}
    parts, t = [], 0.5
    for who, text, gap in DIALOGUE:
        y = room(tts(VOICES[who], text), seeds[who])
        t = max(t + gap, 0)
        parts.append((t, y))
        t += len(y) / SR
        print(f"{t:6.1f}s  {who}: {text[:50]}")
    total = int((t + 1.0) * SR)
    mix = np.zeros(total, dtype=np.float32)
    for start, y in parts:
        a = int(start * SR)
        mix[a:a + len(y)] += y[: total - a]
    mix /= np.max(np.abs(mix))
    sig_pow = np.mean(mix[np.abs(mix) > 0.02] ** 2)
    n = noise(total)
    snr_db = 12
    mix = mix + n * np.sqrt(sig_pow / 10 ** (snr_db / 10)) / np.sqrt(np.mean(n ** 2))
    mix = mix / np.max(np.abs(mix)) * 0.9
    sf.write(OUT / "reunion_demo.wav", mix, SR)
    print(f"→ {OUT / 'reunion_demo.wav'}  ({total / SR:.1f} s, SNR ≈ {snr_db} dB)")


if __name__ == "__main__":
    if sys.platform != "win32":
        sys.exit("Ce script utilise les voix de synthèse Windows.")
    main()
