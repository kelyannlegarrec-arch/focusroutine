#!/bin/bash
# Rendu d'aperçu basse résolution pour une liste d'images
OUT=$1; shift
for f in "$@"; do
  xvfb-run -a -s "-screen 0 1280x1024x24" blender -b --factory-startup -P scripts/scene_giant.py -- render $f $((f+1)) $OUT 0.4 2>&1 | grep -E "FRAME|Error|Traceback|line [0-9]+" | head -20
done
