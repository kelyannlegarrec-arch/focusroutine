# -*- coding: utf-8 -*-
"""Données partagées du film « DANS CETTE VILLE, ON VIT DANS UN SAPIN DE NOËL ! ».

Python pur (aucune dépendance Blender) : importé par audio.py, compose.py et xtts_narr.py.
Tous les temps sont en secondes.
"""

FPS = 30
DURATION = 80.0
W, H = 1080, 1920

SCENES = [
    (0.0, 9.0, "S1 - Le hook : la ville des sapins"),
    (9.0, 20.0, "S2 - La vie dans les sapins"),
    (20.0, 31.0, "S3 - Le sapin interdit"),
    (31.0, 44.0, "S4 - Le mystère (nuit)"),
    (44.0, 57.0, "S5 - L'ascension"),
    (57.0, 70.0, "S6 - La révélation"),
    (70.0, 80.0, "S7 - Le rebondissement"),
]
SCENE_STARTS = [s[0] for s in SCENES[1:]]

DUSK = (31.0, 33.2)      # le soir tombe (accéléré)
BLACKOUT = 74.0          # toutes les lumières du village s'éteignent

# Lignes parlées : (id, début, fin max, texte, voix) ; voix : narr, papy, gardien
# Les mots en CAPITALES sont accentués.
LINES = [
    ("n01", 0.30, 4.60, "Dans cette ville… absolument TOUT LE MONDE vivait dans des SAPINS DE NOËL !", "narr"),
    ("n02", 4.85, 8.70, "Pas à côté… pas devant… mais vraiment DEDANS !", "narr"),
    ("n03", 9.20, 14.60, "Chaque famille avait son propre sapin… avec des chambres, une cuisine… et même une salle de bain !", "narr"),
    ("n04", 14.90, 19.70, "Et à l'intérieur… c'était Noël TOUTE L'ANNÉE !", "narr"),
    ("n05", 20.20, 23.95, "Mais au centre de la ville… se dressait un sapin GÉANT.", "narr"),
    ("d01", 24.30, 27.20, "Ne monte jamais tout en haut de cet arbre !", "papy"),
    ("n06", 27.40, 30.85, "Un sapin dont personne n'avait le droit de s'approcher…", "narr"),
    ("n07", 31.30, 35.60, "Une nuit… il remarqua quelque chose d'ÉTRANGE au sommet du sapin…", "narr"),
    ("n08", 36.00, 38.70, "L'étoile clignotait… TOUTE SEULE.", "narr"),
    ("n09", 40.70, 43.85, "Mais quelqu'un était LÀ-HAUT…", "narr"),
    ("n10", 44.30, 49.30, "Il décida alors de monter EN SECRET… pour découvrir ce qu'on lui cachait.", "narr"),
    ("n11", 49.70, 52.20, "Plus il montait… plus c'était BIZARRE.", "narr"),
    ("n12", 52.60, 56.80, "Des portes… des étages secrets… que PERSONNE n'avait jamais vus !", "narr"),
    ("n13", 57.30, 61.30, "Mais ce qu'il trouva au sommet… était complètement INCROYABLE…", "narr"),
    ("d02", 64.40, 67.70, "Tu n'aurais jamais dû découvrir cet endroit…", "gardien"),
    ("n14", 67.90, 69.95, "Ce n'était PAS un simple sapin !", "narr"),
    ("d03", 70.30, 73.75, "Ce sapin… c'est lui qui a fait pousser tous les autres.", "gardien"),
    ("n15", 75.00, 78.70, "Et à cet instant… tous les sapins commencèrent à S'OUVRIR…", "narr"),
]

# Sous-titres : (début, fin, texte, emoji, synchro mot à mot)
# - « id@a-b » : seulement la fraction [a, b] de la ligne parlée ; « @t0-t1 » : absolu
# - un mot entre *astérisques* est affiché en très grand
CAPTIONS = [
    (0.30, 1.75, "DANS CETTE VILLE…", "", "n01@0-0.22"),
    (1.75, 4.70, "ILS VIVENT DANS DES *SAPINS* !", "🎄😱", "n01@0.22-1"),
    (4.85, 8.80, "PAS À CÔTÉ… MAIS VRAIMENT *DEDANS* !", "", "n02"),
    (9.20, 12.00, "CHAQUE FAMILLE AVAIT SON PROPRE *SAPIN*…", "", "n03@0-0.42"),
    (12.00, 14.70, "DES CHAMBRES, UNE CUISINE… ET MÊME UNE SALLE DE BAIN !", "🛁", "n03@0.42-1"),
    (14.90, 19.80, "LEURS MAISONS ÉTAIENT DES *SAPINS* !", "🎄", "n04"),
    (20.20, 24.05, "AU CENTRE DE LA VILLE… UN SAPIN *GÉANT*.", "", "n05"),
    (24.30, 27.30, "« NE MONTE *JAMAIS* TOUT EN HAUT DE CET ARBRE ! »", "⚠️", "d01"),
    (27.40, 30.95, "PERSONNE NE DEVAIT Y *MONTER* !", "🚫", "n06"),
    (31.30, 35.70, "UNE NUIT… QUELQUE CHOSE D'*ÉTRANGE*…", "🌙", "n07"),
    (36.00, 38.80, "L'ÉTOILE CLIGNOTAIT *TOUTE* *SEULE*…", "⭐", "n08"),
    (40.70, 43.95, "MAIS QUELQU'UN ÉTAIT *LÀ-HAUT*…", "😨", "n09"),
    (44.30, 46.90, "IL DÉCIDA DE MONTER *EN* *SECRET*…", "🤫", "n10@0-0.5"),
    (46.90, 49.40, "IL ALLAIT DÉCOUVRIR LA *VÉRITÉ* !", "", "n10@0.5-1"),
    (49.70, 52.30, "PLUS IL MONTAIT… PLUS C'ÉTAIT *BIZARRE*.", "", "n11"),
    (52.60, 56.90, "DES ÉTAGES SECRETS QUE *PERSONNE* N'AVAIT VUS !", "🚪", "n12"),
    (57.30, 61.40, "CE QU'IL TROUVA ÉTAIT *INCROYABLE*…", "😱", "n13"),
    (64.40, 67.80, "« TU N'AURAIS *JAMAIS* DÛ DÉCOUVRIR CET ENDROIT… »", "", "d02"),
    (67.90, 70.05, "CE N'ÉTAIT *PAS* UN SIMPLE SAPIN !", "😨", "n14"),
    (70.30, 73.85, "« C'EST LUI QUI A FAIT POUSSER *TOUS* LES AUTRES. »", "", "d03"),
    (75.00, 78.80, "TOUS LES SAPINS COMMENCÈRENT À *S'OUVRIR*…", "😱", "n15"),
    (78.85, 80.00, "TU VEUX VOIR CE QU'IL Y A À L'*INTÉRIEUR* ?", "🎄😱", "@78.9-79.6"),
]

TITLE = "DANS CETTE VILLE, ON VIT DANS UN SAPIN DE NOËL !"
SERIES = "LA VILLE DES SAPINS • PARTIE 1"

# Coups de théâtre : impact sonore (+ flash blanc si dans FLASHES)
HITS = [2.60, 20.60, 36.10, 40.70, 57.40, 63.80, 67.90, 74.00, 78.85]
FLASHES = [2.60, 57.40, 74.00]
