# -*- coding: utf-8 -*-
"""Données partagées du film « LE GÉANT » : découpage, narration, sous-titres.

Ce module est du Python pur (aucune dépendance Blender) : il est importé par
les scripts audio, sous-titres et montage.
"""

FPS = 30
DURATION = 80.0
W, H = 1080, 1920

# Découpage en scènes (secondes)
SCENES = [
    (0.0, 8.0, "S1 - Le village et l'ombre"),
    (8.0, 18.0, "S2 - Révélation du géant"),
    (18.0, 30.0, "S3 - Le visage du géant"),
    (30.0, 43.0, "S4 - Léo s'approche"),
    (43.0, 58.0, "S5 - Le réveil"),
    (58.0, 70.0, "S6 - Le regard"),
    (70.0, 80.0, "S7 - Le rebondissement"),
]

# Coupes de plans (pour les transitions « punch » au montage)
CUTS = [3.6, 6.4, 8.0, 12.0, 13.3, 14.6, 18.0, 24.0, 26.8, 28.6, 30.0, 34.5,
        37.5, 40.0, 43.0, 47.0, 50.5, 54.5, 58.0, 61.0, 63.2, 64.6, 70.0,
        73.6, 75.4]
SCENE_STARTS = [s[0] for s in SCENES[1:]]

# Narration : (id, début, fin max, texte SSML-light, voix, vitesse, hauteur)
# voix : mb-fr1 (narrateur grave). La durée réelle est mesurée puis ajustée
# pour tenir dans la fenêtre [début, fin max].
NARRATION = [
    ("n01", 0.10, 2.20, "Personne ne s'attendait à ça...", 150, 38),
    ("n02", 2.25, 4.85, "Ce matin, notre petite ville était parfaitement calme.", 175, 45),
    ("n03", 4.95, 7.95, "Puis, une ombre gigantesque a recouvert la rue !", 165, 52),
    ("n04", 8.40, 10.40, "Quand on a levé les yeux...", 150, 40),
    ("n05", 10.55, 13.00, "Un géant est apparu dans notre ville !", 160, 58),
    ("n06", 13.20, 17.80, "Il flottait au-dessus des maisons, sans faire le moindre bruit.", 165, 42),
    ("n07", 18.40, 20.80, "On aurait dit qu'il dormait.", 140, 36),
    ("n08", 21.00, 24.20, "Il respirait lentement, comme une montagne vivante.", 150, 38),
    ("n09", 24.45, 26.75, "Mais le plus étrange... c'est son visage.", 150, 44),
    ("n10", 27.00, 29.90, "Sur son front, il avait la même étoile que Léo.", 160, 50),
    ("n11", 30.40, 34.30, "Léo n'avait pas peur. Il s'est approché, pas à pas.", 150, 42),
    ("n12", 34.60, 37.30, "Ses amis lui criaient de revenir !", 165, 55),
    ("n13", 37.80, 39.80, "Et soudain... attendez...", 140, 36),
    ("n14", 40.00, 42.80, "Il est en train de bouger !", 165, 62),
    ("n15", 43.40, 46.20, "Ses yeux se sont ouverts.", 140, 40),
    ("n16", 46.50, 49.20, "Le sol s'est mis à trembler !", 165, 55),
    ("n17", 49.50, 54.80, "Tout le monde a commencé à courir...", 165, 52),
    ("n18", 55.00, 57.70, "Tout le monde... sauf Léo.", 140, 38),
    ("n19", 58.40, 61.00, "Le géant a tourné la tête. Lentement.", 140, 38),
    ("n20", 61.20, 63.10, "Il regardait Léo.", 135, 34),
    ("n21", 64.70, 67.50, "Mais ce qu'il a fait ensuite était incroyable...", 160, 46),
    ("n22", 67.65, 69.90, "Il lui a tendu la main.", 145, 48),
    ("n23", 70.35, 73.45, "Léo est monté... et le géant l'a soulevé jusqu'au ciel !", 170, 52),
    ("n24", 73.60, 75.30, "Leurs étoiles se sont mises à briller.", 170, 50),
    ("n25", 75.45, 77.75, "Mais derrière les collines... d'autres yeux se sont ouverts.", 175, 36),
    ("n26", 77.85, 79.90, "La suite... est encore plus incroyable.", 165, 48),
]

# Cris des habitants (voix aiguës)
SHOUTS = [
    ("s01", 35.10, "Léo ! Reviens !", "mb-fr4", 175, 85),
    ("s02", 36.30, "Non, Léo !", "mb-fr1", 180, 75),
    ("s03", 50.40, "Courez !", "mb-fr1", 190, 80),
    ("s04", 51.60, "Au secours !", "mb-fr4", 190, 95),
    ("s05", 53.00, "Aaaah !", "mb-fr4", 160, 99),
]

# Sous-titres : (début, fin, texte, emoji, id narration pour la synchro mot à mot)
CAPTIONS = [
    (0.10, 4.85, "PERSONNE NE S'ATTENDAIT À ÇA…", "", "n01"),
    (4.95, 8.00, "UNE OMBRE GIGANTESQUE…", "😨", "n03"),
    (8.40, 10.45, "QUAND ON A LEVÉ LES YEUX…", "", "n04"),
    (10.50, 15.00, "UN GÉANT EST APPARU DANS NOTRE VILLE !", "😱", "n05"),
    (15.00, 18.00, "IL FLOTTAIT AU-DESSUS DES MAISONS", "", "n06"),
    (18.35, 24.30, "IL DORMAIT…", "😴", "n07"),
    (24.40, 26.95, "MAIS LE PLUS ÉTRANGE… C'EST SON VISAGE.", "", "n09"),
    (27.00, 30.00, "LA MÊME ÉTOILE QUE LÉO", "⭐", "n10"),
    (30.35, 34.50, "LÉO S'EST APPROCHÉ…", "", "n11"),
    (34.55, 37.70, "« REVIENS, LÉO ! »", "😰", "n12"),
    (37.75, 43.00, "ATTENDEZ… IL EST EN TRAIN DE BOUGER !", "😳", "n13+n14"),
    (43.35, 49.40, "SES YEUX SE SONT OUVERTS", "👀", "n15"),
    (49.45, 54.95, "TOUT LE MONDE A COMMENCÉ À COURIR…", "🏃", "n17"),
    (55.00, 58.00, "SAUF LÉO.", "", "n18"),
    (58.35, 63.20, "IL REGARDAIT LÉO…", "👁️", "n19+n20"),
    (64.65, 67.60, "MAIS CE QU'IL A FAIT ENSUITE ÉTAIT INCROYABLE…", "", "n21"),
    (67.60, 70.00, "IL LUI A TENDU LA MAIN", "🤚", "n22"),
    (70.30, 73.55, "IL L'A SOULEVÉ JUSQU'AU CIEL", "☁️", "n23"),
    (73.55, 75.40, "LEURS ÉTOILES BRILLAIENT", "✨", "n24"),
    (75.40, 77.80, "D'AUTRES YEUX SE SONT OUVERTS…", "😨", "n25"),
    (77.80, 80.00, "LA SUITE EST ENCORE PLUS INCROYABLE… PARTIE 2 ?", "🔥", "n26"),
]

TITLE = "LE GÉANT : CE QUI S'EST PASSÉ DANS NOTRE VILLE"

# Moments forts (impacts sonores + flash léger)
HITS = [5.00, 10.50, 43.60, 64.60, 75.40]
