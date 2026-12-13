# LE GÉANT : CE QUI S'EST PASSÉ DANS NOTRE VILLE — Partie 1

Vidéo TikTok 3D (80 s, 1080×1920, 30 fps, H.264/AAC), entièrement générée par code :
modèles 3D, animation, caméra, musique, bruitages, narration, sous-titres et montage.

Fichier final : `LE_GEANT_PARTIE_1.mp4`

## Histoire (résumé)
Une petite ville calme. Une ombre gigantesque recouvre la rue : un géant au corps gris massif
et à la tête verte apparaît, endormi, flottant au-dessus des maisons. Sur son front : la même
étoile que sur le t-shirt de Léo. Léo s'approche, ses amis crient, le géant ouvre les yeux, le sol
tremble, tout le monde fuit… sauf Léo. Le géant le regarde, lui tend la main et le soulève
jusqu'au ciel ; leurs étoiles s'illuminent. Rebondissement : le ciel s'assombrit et, derrière les
collines, d'autres géants ouvrent leurs yeux lumineux. « PARTIE 2 ? »

## Structure
```
le_geant/
├── scripts/
│   ├── story.py         # découpage, narration, sous-titres (données partagées)
│   ├── scene_giant.py   # Blender : modèles, matériaux, village, géant, habitants, animation, caméras, rendu
│   ├── render_all.sh    # rendu final des 2400 images (3 processus parallèles, reprise possible)
│   ├── preview.sh       # aperçus basse résolution
│   ├── contact.py       # planche contact d'aperçus
│   ├── audio.py         # narration (Piper TTS), cris, musique, bruitages, mixage
│   └── compose.py       # sous-titres TikTok, titre, transitions, flashs, export MP4 (FFmpeg)
├── assets/fonts/        # Luckiest Guy (Apache 2.0), Anton (OFL)
├── audio/               # voix/*.wav, music/music.wav, sfx/sfx.wav, mix_final.wav
├── models/              # LE_GEANT_scene.blend (scène 3D complète, posée à t=20 s)
├── renders/frames/      # images rendues (non versionnées)
└── LE_GEANT_PARTIE_1.mp4
```

## Reproduire
Prérequis (Ubuntu) : `blender` (4.0), `xvfb`, `ffmpeg`, `pip install piper-tts pyworld`, voix Piper
`fr_FR-tom-medium`, `fr_FR-siwis-medium`, `fr_FR-upmc-medium` dans `models/voices/` (rhasspy/piper-voices sur Hugging Face), `fonts-noto-color-emoji`, Python 3 avec `numpy`, `scipy`, `pillow`.

```bash
cd le_geant
blender -b --factory-startup -P scripts/scene_giant.py -- dump build/events.json   # pas des personnages
python3 scripts/audio.py .                                                         # bande son
scripts/render_all.sh                                                              # images 3D (long)
python3 scripts/compose.py .                                                       # montage + export MP4
```

## Choix techniques
- **3D** : Blender 4.0 / EEVEE, piloté en Python. Tous les objets sont construits par code
  (primitives arrondies, matériaux brillants doux type jeu vidéo). L'animation est une fonction
  du temps : chaque image est indépendante, ce qui permet le rendu parallèle.
- **Lumière** : soleil avec ombres douces en cascade, lumière d'appoint, occlusion ambiante,
  bloom, ciel en dégradé ; passage au crépuscule pour la fin.
- **Personnages** : 12 habitants à grosse tête (Léo : cheveux orange en pics, sweat rouge,
  étoile jaune), marche/course procédurales, regards, clignements, expressions (surprise, peur,
  joie…). Le géant (~55 m de haut, ~10× les maisons) : paupières animées, pupilles, sourcils,
  bouche, respiration, bras en cinématique inverse.
- **Audio** : narration française en voix neuronale Piper re-synthétisée avec le vocodeur WORLD (`pyworld`) : intonation amplifiée, débit rapide, timbre légèrement éclairci (narrateur `tom`, cris `siwis` et `upmc`), musique et
  bruitages 100 % synthétisés en Python (aucun son externe). Les pas sont synchronisés sur le
  cycle de marche exporté depuis l'animation. Loudness normalisée à −14 LUFS.
- **Sous-titres** : police Luckiest Guy, jaune vif, contour noir épais, ombre portée, apparition
  mot à mot synchronisée sur la durée réelle de chaque réplique, emojis Noto Color Emoji.
