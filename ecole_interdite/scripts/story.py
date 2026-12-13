# -*- coding: utf-8 -*-
"""Données partagées du film « DANS CETTE VILLE, L'ÉCOLE EST INTERDITE ! ».

Python pur (aucune dépendance Blender) : importé par audio.py et compose.py.
Tous les temps sont en secondes.
"""

FPS = 30
DURATION = 80.0
W, H = 1080, 1920

SCENES = [
    (0.0, 8.0, "S1 - Le hook : la ville"),
    (8.0, 19.0, "S2 - La règle"),
    (19.0, 31.0, "S3 - Le nouveau"),
    (31.0, 44.0, "S4 - La découverte (nuit)"),
    (44.0, 57.0, "S5 - L'entrée"),
    (57.0, 70.0, "S6 - Le secret"),
    (70.0, 80.0, "S7 - Le rebondissement"),
]
SCENE_STARTS = [s[0] for s in SCENES[1:]]

# Moments de nuit (l'éclairage bascule) et noir total
NIGHT = (31.0, 75.9)
BLACKOUT = 73.2

# Lignes parlées : (id, début, fin max, texte, voix)
# voix : narr (narrateur), mia, papy, noa, tom, whisper, teacher
LINES = [
    ("n01", 0.25, 4.35, "Dans cette ville… l'école était STRICTEMENT INTERDITE !", "narr"),
    ("n02", 4.55, 7.85, "Et personne ne savait POURQUOI…", "narr"),
    ("d01", 8.35, 10.15, "Pourquoi personne ne va à l'école ?", "mia"),
    ("d02", 10.35, 14.00, "Si tu entres dans l'école… tu ne reviendras jamais comme avant.", "papy"),
    ("n03", 14.15, 17.15, "Un terrible SECRET se cachait derrière ses portes…", "narr"),
    ("n04", 17.25, 18.95, "Personne n'avait le droit d'y ENTRER.", "narr"),
    ("n05", 19.15, 21.20, "Jusqu'au jour où un NOUVEAU est arrivé.", "narr"),
    ("d03", 21.40, 23.30, "Pourquoi vous n'allez jamais en cours ?", "noa"),
    ("d04", 24.55, 27.65, "Si tu veux rester ici… ne t'approche jamais de cette école.", "tom"),
    ("n06", 27.85, 30.95, "Mais lui… il voulait connaître la VÉRITÉ !", "narr"),
    ("n07", 31.20, 35.90, "Cette nuit-là, il a décidé de découvrir ce qui se passait VRAIMENT dans cette école…", "narr"),
    ("w01", 39.40, 41.20, "Entre… entre…", "whisper"),
    ("n08", 41.50, 43.95, "Mais quelqu'un était à l'INTÉRIEUR…", "narr"),
    ("n09", 44.80, 47.30, "Il a poussé lentement la grande porte…", "narr"),
    ("n10", 48.00, 50.70, "Il n'aurait JAMAIS dû entrer…", "narr"),
    ("n11", 53.50, 56.90, "La cloche sonnait… alors qu'il n'y avait PERSONNE !", "narr"),
    ("n12", 57.20, 59.60, "Et là… une porte s'est ouverte TOUTE SEULE…", "narr"),
    ("d05", 64.10, 66.80, "Tu es en retard… pour ton premier cours.", "teacher"),
    ("n13", 66.95, 69.95, "Ce n'était PAS un professeur normal…", "narr"),
    ("d06", 73.45, 75.85, "Maintenant… tu fais partie de notre classe.", "teacher"),
    ("n14", 76.05, 77.75, "Le lendemain… il avait DISPARU.", "narr"),
    ("n15", 77.90, 79.85, "Et si c'était à TON tour ?", "narr"),
]

# Sous-titres : (début, fin, texte, emoji, lignes pour la synchro mot à mot)
# - « id@a-b » : seulement la fraction [a, b] de la ligne parlée
# - un mot entre *astérisques* est affiché en très grand
CAPTIONS = [
    (0.25, 1.70, "DANS CETTE VILLE…", "", "n01@0-0.33"),
    (1.70, 4.45, "L'ÉCOLE ÉTAIT *STRICTEMENT* *INTERDITE* !", "😨", "n01@0.33-1"),
    (4.55, 7.95, "ET PERSONNE NE SAVAIT *POURQUOI*…", "", "n02"),
    (8.35, 10.25, "« POURQUOI PERSONNE NE VA À L'ÉCOLE ? »", "🤔", "d01"),
    (10.35, 12.00, "« SI TU ENTRES DANS L'ÉCOLE… »", "", "d02@0-0.42"),
    (12.00, 14.10, "« TU NE REVIENDRAS *JAMAIS* COMME AVANT. »", "", "d02@0.42-1"),
    (14.15, 17.20, "UN TERRIBLE *SECRET* SE CACHAIT DERRIÈRE SES PORTES…", "🤫", "n03"),
    (17.20, 19.00, "PERSONNE N'AVAIT LE DROIT D'Y ENTRER.", "🚫", "n04"),
    (19.15, 21.30, "JUSQU'AU JOUR OÙ UN *NOUVEAU* EST ARRIVÉ…", "", "n05"),
    (21.40, 23.40, "« POURQUOI VOUS N'ALLEZ JAMAIS EN COURS ? »", "", "d03"),
    (24.55, 26.00, "« SI TU VEUX RESTER ICI… »", "", "d04@0-0.38"),
    (26.00, 27.75, "« NE T'APPROCHE *JAMAIS* DE CETTE ÉCOLE. »", "😰", "d04@0.38-1"),
    (27.85, 31.00, "IL VOULAIT CONNAÎTRE LA *VÉRITÉ*…", "🔍", "n06"),
    (31.20, 33.40, "CETTE NUIT-LÀ…", "🌙", "n07@0-0.3"),
    (33.40, 36.00, "IL A DÉCIDÉ DE DÉCOUVRIR CE QUI SE PASSAIT *VRAIMENT*…", "", "n07@0.3-1"),
    (39.40, 41.30, "« ENTRE… »", "", "w01"),
    (41.50, 44.00, "MAIS QUELQU'UN ÉTAIT À L'*INTÉRIEUR*…", "😨", "n08"),
    (44.80, 47.40, "IL A POUSSÉ LA GRANDE PORTE…", "🚪", "n09"),
    (48.00, 50.80, "IL N'AURAIT *JAMAIS* DÛ ENTRER…", "", "n10"),
    (51.20, 53.30, "*DRIIING* !", "🔔", "@51.25-51.6"),
    (53.50, 57.00, "ALORS QU'IL N'Y AVAIT *PERSONNE*…", "😱", "n11@0.35-1"),
    (57.20, 60.05, "UNE PORTE S'EST OUVERTE *TOUTE* *SEULE*…", "", "n12"),
    (64.10, 66.90, "« TU ES EN RETARD POUR TON PREMIER COURS… »", "", "d05"),
    (66.95, 70.35, "CE N'ÉTAIT *PAS* UN PROFESSEUR NORMAL…", "😨", "n13"),
    (73.45, 75.90, "« MAINTENANT, TU FAIS PARTIE DE NOTRE *CLASSE*. »", "", "d06"),
    (76.05, 77.80, "LE LENDEMAIN, IL AVAIT *DISPARU*…", "", "n14"),
    (77.90, 80.00, "ET SI C'ÉTAIT À *TON* TOUR ?", "😨", "n15"),
]

TITLE = "DANS CETTE VILLE, L'ÉCOLE EST INTERDITE !"
SERIES = "L'ÉCOLE INTERDITE • PARTIE 1"

# Coups de théâtre : impact sonore (+ flash blanc si dans FLASHES)
HITS = [2.30, 23.30, 39.40, 51.20, 52.10, 60.40, 66.80, 73.20, 78.30]
FLASHES = [2.30, 51.20, 66.80]
