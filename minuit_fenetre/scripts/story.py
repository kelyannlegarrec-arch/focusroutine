# -*- coding: utf-8 -*-
"""Données partagées du film « DANS CETTE VILLE, PERSONNE NE DOIT REGARDER PAR LA FENÊTRE À MINUIT ! ».

Python pur (aucune dépendance Blender) : importé par scene_minuit.py (temps), audio.py et compose.py.
Tous les temps sont en secondes.
"""

FPS = 30
DURATION = 80.0
W, H = 1080, 1920

SCENES = [
    (0.0, 8.0, "S1 - Le hook : la ville"),
    (8.0, 19.0, "S2 - La règle (tombée de la nuit)"),
    (19.0, 31.0, "S3 - Le nouveau"),
    (31.0, 44.0, "S4 - Minuit"),
    (44.0, 57.0, "S5 - La découverte"),
    (57.0, 70.0, "S6 - Le danger"),
    (70.0, 80.0, "S7 - Le cliffhanger"),
]
SCENE_STARTS = [s[0] for s in SCENES[1:]]

MIDNIGHT = 36.5          # le réveil passe de 23:59 à 00:00, les lumières s'éteignent
KNOCKS = [37.55, 38.25, 38.95]   # TOC… TOC… TOC…
LIGHT_ON = 70.6          # la lumière se rallume : le double est derrière le lit
MORNING = 73.75          # le lendemain matin

# Lignes parlées : (id, début, fin max, texte, voix) ; voix : narr, mere, hugo, tim, double
# Les mots en CAPITALES sont accentués.
LINES = [
    ("n01", 0.30, 4.75, "Dans cette ville… il était STRICTEMENT interdit de regarder par la fenêtre après MINUIT…", "narr"),
    ("n02", 5.00, 7.85, "Et personne ne savait vraiment POURQUOI…", "narr"),
    ("n03", 8.30, 12.55, "Chaque soir… tous les habitants respectaient cette règle, sans jamais poser de questions…", "narr"),
    ("d01", 12.80, 16.55, "Peu importe ce que tu entends cette nuit… ne regarde surtout pas dehors !", "mere"),
    ("n04", 16.80, 18.90, "Volets FERMÉS… lumières ÉTEINTES…", "narr"),
    ("n05", 19.30, 21.85, "Un jour… un NOUVEAU garçon arriva en ville.", "narr"),
    ("d02", 22.10, 24.00, "Sérieux ? C'est complètement ridicule !", "hugo"),
    ("d03", 24.20, 27.60, "Tu ne comprends pas… la dernière personne qui a regardé dehors a disparu !", "tim"),
    ("n06", 27.80, 30.90, "Mais le nouveau garçon ne croyait ABSOLUMENT PAS à cette histoire…", "narr"),
    ("n07", 31.30, 35.00, "Il était seul dans sa chambre… et il était presque MINUIT.", "narr"),
    ("n08", 39.60, 43.30, "Mais cette nuit-là… quelque chose a frappé directement à sa FENÊTRE…", "narr"),
    ("n09", 44.30, 47.45, "Il s'approcha lentement… et écarta le rideau…", "narr"),
    ("n10", 48.60, 52.65, "Et lorsqu'il regarda dehors… il vit quelque chose qu'il n'aurait JAMAIS dû voir…", "narr"),
    ("n11", 54.80, 56.90, "C'était son propre DOUBLE !", "narr"),
    ("n12", 59.20, 62.35, "Un message… envoyé depuis son PROPRE numéro…", "narr"),
    ("d04", 64.60, 67.00, "Tu m'as enfin laissé entrer…", "double"),
    ("n13", 67.10, 69.95, "Mais le pire… c'est que la silhouette n'était plus DEHORS…", "narr"),
    ("n14", 73.90, 77.60, "Le lendemain matin… ses parents retrouvèrent DEUX garçons dans sa chambre…", "narr"),
    ("n15", 77.80, 79.70, "Mais lequel… était le VRAI ?", "narr"),
]

# Sous-titres : (début, fin, texte, emoji, synchro mot à mot)
# - « id@a-b » : seulement la fraction [a, b] de la ligne parlée ; « @t0-t1 » : absolu
# - un mot entre *astérisques* est affiché en très grand
CAPTIONS = [
    (0.30, 1.95, "DANS CETTE VILLE…", "", "n01@0-0.2"),
    (1.95, 4.85, "NE REGARDE JAMAIS DEHORS À *MINUIT* !", "😨", "n01@0.2-1"),
    (5.00, 7.95, "PERSONNE NE SAVAIT *POURQUOI*…", "", "n02"),
    (8.30, 12.65, "CHAQUE SOIR, TOUT LE MONDE RESPECTAIT LA *RÈGLE*…", "", "n03"),
    (12.80, 14.60, "« PEU IMPORTE CE QUE TU ENTENDS… »", "", "d01@0-0.45"),
    (14.60, 16.65, "« NE REGARDE SURTOUT PAS *DEHORS* ! »", "", "d01@0.45-1"),
    (16.80, 19.00, "PERSONNE NE DEVAIT REGARDER *DEHORS* !", "🚫", "n04"),
    (19.30, 21.95, "UN JOUR, UN *NOUVEAU* ARRIVA…", "", "n05"),
    (22.10, 24.10, "« C'EST COMPLÈTEMENT *RIDICULE* ! »", "😂", "d02"),
    (24.20, 25.80, "« TU NE COMPRENDS PAS… »", "", "d03@0-0.32"),
    (25.80, 27.70, "« LE DERNIER QUI A REGARDÉ A *DISPARU* ! »", "😨", "d03@0.32-1"),
    (27.80, 31.00, "IL PENSAIT QUE C'ÉTAIT UNE *BLAGUE*…", "", "n06"),
    (31.30, 35.10, "IL ÉTAIT PRESQUE *MINUIT*…", "🕛", "n07"),
    (37.45, 39.45, "TOC… TOC… *TOC*…", "", "@37.55-38.95"),
    (39.60, 43.40, "QUELQU'UN ÉTAIT *DEHORS*…", "😨", "n08"),
    (44.30, 47.55, "IL ÉCARTA LENTEMENT LE *RIDEAU*…", "", "n09"),
    (48.60, 52.75, "IL VIT CE QU'IL N'AURAIT *JAMAIS* DÛ VOIR…", "", "n10"),
    (54.80, 57.00, "C'ÉTAIT SON PROPRE *DOUBLE* !", "😱", "n11"),
    (59.20, 62.45, "UN MESSAGE DE SON *PROPRE* NUMÉRO…", "📱", "n12"),
    (64.60, 67.05, "« TU M'AS ENFIN LAISSÉ *ENTRER*… »", "", "d04"),
    (67.10, 70.05, "ELLE ÉTAIT DÉJÀ DANS SA *CHAMBRE* !", "😱", "n13"),
    (73.90, 77.70, "SES PARENTS RETROUVÈRENT *DEUX* GARÇONS…", "", "n14"),
    (77.80, 80.00, "MAIS LEQUEL ÉTAIT LE *VRAI* ?", "😨", "n15"),
]

TITLE = "DANS CETTE VILLE, PERSONNE NE DOIT REGARDER PAR LA FENÊTRE À MINUIT !"
SERIES = "LA RÈGLE DE MINUIT • PARTIE 1"
PART2_T = 78.4           # apparition de « PARTIE 2 ? »

# Coups de théâtre : impact sonore (+ flash blanc si dans FLASHES)
HITS = [2.00, 36.50, 53.00, 54.45, 59.65, 64.60, 70.60, 72.55, 78.30]
FLASHES = [70.60]
