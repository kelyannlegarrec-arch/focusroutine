# DANS CETTE VILLE, L'ÉCOLE EST INTERDITE ! — vidéo TikTok 3D (Partie 1)

Vidéo animée en 3D de 80 secondes, au format vertical 1080×1920 à 30 images/s, exportée en MP4 H.264 + AAC.
Fichier final : `DANS_CETTE_VILLE_ECOLE_INTERDITE.mp4`.

## L'histoire (7 scènes)

| Temps | Scène | Ce qu'on voit |
|---|---|---|
| 0–8 s | Le hook | Survol rapide de la ville colorée, des enfants jouent au ballon, l'école clôturée au loin |
| 8–19 s | La règle | Mia demande pourquoi personne ne va à l'école ; le vieil habitant énonce la règle ; zoom sur l'école |
| 19–31 s | Le nouveau | Le nouveau (cheveux bouclés, sweat jaune, sac rouge) arrive ; les enfants se figent ; Tom le met en garde |
| 31–44 s | La découverte | La nuit, il sort de chez lui, traverse les rues désertes ; les fenêtres de l'école s'allument ; « Entre… » |
| 44–57 s | L'entrée | La grande porte grince, couloir sombre, néons qui clignotent, la sonnerie retentit, la porte claque |
| 57–70 s | Le secret | La porte de classe s'ouvre seule, les élèves aux yeux lumineux se retournent, le professeur révèle son visage |
| 70–80 s | Le rebondissement | Le professeur se lève (son cou s'allonge), noir total ; le lendemain, le nouveau apparaît à une fenêtre de l'école |

## Structure du projet

```
ecole_interdite/
├── DANS_CETTE_VILLE_ECOLE_INTERDITE.mp4   # livrable final
├── README.md
├── scripts/
│   ├── story.py          # découpage, répliques, sous-titres, coups de théâtre (données partagées)
│   ├── scene_ecole.py    # Blender : ville, école, couloir, classe, personnages, animation, caméra, rendu
│   ├── audio.py          # voix (Piper + WORLD), musique originale, bruitages, mixage
│   ├── compose.py        # sous-titres TikTok, transitions, export MP4
│   ├── render_all.sh     # rendu en 3 processus parallèles (reprend là où il s'est arrêté)
│   └── contact.py        # planches contact d'aperçu
├── assets/fonts/         # Luckiest Guy (sous-titres), Anton
├── audio/                # voice/*.wav (une par réplique), music/, sfx/, mix_final.wav
├── models/               # ECOLE_scene.blend (scène complète), voices -> modèles Piper
├── renders/frames/       # 2400 images PNG (non versionnées)
├── build/                # fichiers intermédiaires (non versionnés)
└── logs/                 # journaux de rendu (non versionnés)
```

## Reproduire

Prérequis : `blender` 4.0, `xvfb`, `ffmpeg`, `fonts-noto-color-emoji`, Python 3 avec `numpy`, `scipy`,
`pillow`, `pip install piper-tts pyworld`, et les voix Piper `fr_FR-tom-medium`, `fr_FR-siwis-medium`,
`fr_FR-upmc-medium` (rhasspy/piper-voices sur Hugging Face) dans `models/voices/`.

```bash
cd ecole_interdite
./scripts/render_all.sh                                    # rendu 3D (≈ 4 h sur 4 cœurs CPU)
xvfb-run -a blender -b --factory-startup -P scripts/scene_ecole.py -- dump build/events.json
python3 scripts/audio.py .                                 # voix, musique, bruitages, mixage
python3 scripts/compose.py .                               # sous-titres + export MP4
```

## Choix techniques

- **3D** : tout est généré par code dans Blender (EEVEE) : personnages à grosse tête en bloc arrondi,
  cheveux volumineux, maisons colorées, école avec clôture, tour d'horloge, couloir à casiers, classe
  avec tableau couvert d'écritures étranges. Chaque image est une fonction pure du temps, ce qui
  permet le rendu en parallèle.
- **Animation** : marche, course, sauts, ballon, regards, expressions (yeux, sourcils, bouche qui parle),
  portes qui s'ouvrent, néons qui clignotent, sonnerie qui vibre, têtes des élèves qui se retournent,
  professeur qui se lève et dont le cou s'allonge, passage jour → nuit → matin, caméra en mouvement
  sur chaque plan (travellings, zooms, plans de dos, gros plans avec profondeur de champ).
- **Voix** : Piper TTS (voix neuronales libres) re-synthétisées avec le vocodeur WORLD. Le narrateur est
  généré segment par segment (pauses courtes sur « … », mots en MAJUSCULES accentués : plus aigus et plus
  forts, montée sur les révélations), sans écho, volume constant ; réglé sur la hauteur (≈ 170 Hz), le débit
  et l'intonation mesurés sur la vidéo de référence, sans cloner de voix. Les autres voix donnent à
  chaque personnage son timbre (narrateur jeune et expressif, enfants, vieil habitant, chuchotement,
  professeur grave doublé à l'octave).
- **Musique et bruitages** : 100 % synthétisés en Python (aucun son externe) : boîte à musique,
  nappes, drones, « braams », sonnerie d'école, grincements de portes, porte qui claque, grillons,
  chouette, battements de cœur, chuchotements, pas synchronisés sur l'animation. Silences dramatiques
  à 23,3 s et 72,4 s. Volume normalisé à −14 LUFS.
- **Sous-titres** : police Luckiest Guy, jaune vif, contour noir épais, ombre portée, apparition mot à mot
  synchronisée sur les voix, mots importants affichés en très grand, emojis Noto Color Emoji.
