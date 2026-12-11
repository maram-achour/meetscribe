# MeetScribe — assistant intelligent de réunion

**En entreprise, on perd des heures à rédiger des comptes-rendus et à retrouver qui a dit quoi.**
MeetScribe enregistre (ou importe) une réunion, la débruite, repère **qui parle quand**, reconnaît
les participants **par leur voix**, transcrit chaque intervention et produit un **compte-rendu
structuré** (décisions, actions, questions) exportable en **PDF** ou **Word**.

Tout tourne **en local, hors ligne** : aucun enregistrement ne quitte le poste.

Mini-projet *Traitement et codage audio*.

## Les thèmes du cours utilisés

| Thème | Rôle dans MeetScribe | Outil | Fichier |
|---|---|---|---|
| **8. Débruitage** | passe-haut 80 Hz (ronflement) + soustraction spectrale ; le profil de bruit est appris sur les silences trouvés par le VAD ; SNR mesuré avant/après | scipy + noisereduce | `backend/meetscribe/denoise.py` |
| **12. Détection d'activité vocale** | découpage parole / silence, longs silences, blocs envoyés à Whisper (pas de texte « halluciné » sur les silences) | Silero VAD | `backend/meetscribe/vad.py` |
| **14. Identification du locuteur** | empreinte vocale 192 dim. par fenêtre de 1,5 s ; enrôlement des participants ; diarisation guidée par les voix enrôlées, regroupement hiérarchique pour les inconnus | SpeechBrain ECAPA-TDNN | `backend/meetscribe/speakers.py` |
| **2. Transcription** | mots horodatés, recalés sur la chronologie et attribués au locuteur | faster-whisper (`small`, int8) | `backend/meetscribe/transcribe.py` |
| **13. Émotions** *(option)* | indice d'animation par intervention : F0 (autocorrélation), énergie, débit, comparés à la voix habituelle du locuteur | numpy | `backend/meetscribe/prosody.py` |

Le reste : `analytics.py` (temps de parole, interruptions, décisions/actions par règles),
`export.py` (PDF/Word), `pipeline.py` (enchaînement), `api.py` (FastAPI), `frontend/` (React).

## Comment ça marche

```
fichier / micro ─► ffmpeg 16 kHz mono ─► VAD (signal brut) ─► débruitage ─► VAD (signal propre)
                                                                   │
              ┌────────────────────────────────────────────────────┤
              ▼                                                    ▼
   fenêtres 1,5 s ► ECAPA ► groupes ► noms          blocs de parole ≤ 28 s ► faster-whisper
              └───────────────► grille 100 ms ◄─────── mots horodatés
                                      │
                 interventions par locuteur ► prosodie ► statistiques ► compte-rendu PDF / Word
```

**Diarisation.** Si des participants sont enrôlés, leurs empreintes servent de centres de départ :
chaque fenêtre va vers la voix enrôlée la plus proche (similarité cosinus), les fenêtres qui ne
ressemblent à personne (< 0,25) forment des groupes « Intervenant N » (nombre choisi par le score
de silhouette). Sans enrôlement : regroupement hiérarchique (lien moyen, distance cosinus).
Les étiquettes sont ensuite votées sur une grille de 100 ms et lissées (pas de changement de
locuteur de moins de 0,4 s).

**Interruption.** B prend la parole moins de 0,25 s après A alors que la phrase de A n'est pas
finie (pas de « . ? ! » final, ou « … »).

**Compte-rendu.** Décisions (« on a décidé », « c'est validé », « on part sur »…), actions
(« je vais », « il faut », « avant vendredi », « tu peux »…), questions ouvertes, mots-clés.

## Lancer l'application

```bash
.venv\Scripts\python.exe app.py
```

Le navigateur s'ouvre sur **http://127.0.0.1:8030**. Le premier lancement charge les modèles (~10 s).

### Installation sur un autre PC (Windows, Python 3.12)

```bash
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend && npm install && npm run build
```

`ffmpeg` doit être dans le PATH pour lire les enregistrements du navigateur (webm), les MP3, M4A, MP4.
Au premier lancement, les modèles Whisper `small` (~480 Mo) et ECAPA (~80 Mo) sont téléchargés depuis
Hugging Face ; ensuite tout fonctionne hors ligne.

Variables d'environnement utiles : `MEETSCRIBE_WHISPER=medium` (plus précis, plus lent),
`MEETSCRIBE_DEVICE=cuda` + `MEETSCRIBE_COMPUTE=float16` (GPU NVIDIA), `MEETSCRIBE_PORT`.

### Développement du frontend

```bash
.venv\Scripts\python.exe app.py --no-browser
cd frontend && npm run dev      # http://localhost:5173, l'API est relayée vers le port 8030
```

## Démo devant le professeur

1. **Participants** → chaque membre du groupe saisit son nom et lit le texte affiché (~15 s).
   Vérifier avec **« Qui parle ? »** : chacun dit une phrase, son nom doit s'afficher.
2. **Nouvelle réunion** → **Démarrer l'enregistrement**, ordinateur au centre de la table.
   Tenir une vraie réunion de 2-3 minutes : se répartir des tâches (« je vais… avant vendredi »),
   prendre une décision (« on part sur… »), se couper la parole une fois, laisser un silence.
3. **Analyser la réunion** (≈ 0,6 × la durée de l'enregistrement sur un CPU portable).
4. Montrer : la chronologie qui parle quand, la transcription qui défile pendant la lecture,
   l'audio **Original / Débruité**, le **tableau de bord**, puis **Exporter en PDF**.
5. Si une voix est « Intervenant 1 » : onglet **Intervenants** → saisir le nom →
   **Enrôler cette voix** (elle sera reconnue la prochaine fois).

### Réunion de démonstration fournie

```bash
.venv\Scripts\python.exe scripts\make_demo.py     # régénère demo\ avec les voix Windows
.venv\Scripts\python.exe scripts\smoke_test.py    # test de bout en bout sans serveur
```

`demo/reunion_demo.wav` : réunion synthétique de 73 s, 3 voix (Paul, Julie, Sarah), bruit rose +
ronflement 50 Hz à 12 dB de SNR, une interruption, un silence de 3 s. Enrôler les trois fichiers
`demo/enrolement_*.wav` dans **Participants** (saisir le nom puis **Importer un fichier audio**),
puis importer la réunion dans **Nouvelle réunion → Importer un fichier**.

Résultat attendu : 3 participants nommés, SNR 9,9 → 22 dB, 1 interruption (Paul coupe Julie à 0:23),
1 silence de 3 s, 3 décisions, 4 actions, 1 question.

## Tests

```bash
.venv\Scripts\python.exe -m pytest -q
```

## Limites connues

- La parole superposée est attribuée à un seul locuteur.
- Deux voix très proches (même sexe, même âge) se séparent bien mieux si elles sont enrôlées.
- Décisions et actions sont repérées par des règles linguistiques : à relire.
- L'indice d'animation mesure l'activation de la voix (hauteur, volume, débit), pas une émotion précise.

## Arborescence

```
meetscribe/
├── app.py                    lancement (uvicorn + ouverture du navigateur)
├── backend/
│   ├── requirements.txt
│   └── meetscribe/           audio, denoise, vad, speakers, transcribe, prosody,
│                             analytics, export, pipeline, api, config
├── frontend/                 React + Vite (pages Réunions, Nouvelle réunion, Participants, Réunion)
├── scripts/                  make_demo.py, tts_winrt.ps1, smoke_test.py
├── tests/
├── demo/                     réunion de démonstration + extraits d'enrôlement
└── data/                     créé à l'exécution : réunions, voix enrôlées, modèles
```
