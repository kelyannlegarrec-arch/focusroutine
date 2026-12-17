#!/bin/bash
# Rendu complet en 3 processus parallèles (reprend là où il s'est arrêté).
cd "$(dirname "$0")/.."
SAMPLES=${SAMPLES:-6}
mkdir -p renders/frames logs
for s in 0 800 1600; do
  e=$((s+800))
  nohup xvfb-run -a -s "-screen 0 640x480x24" blender -b --factory-startup -P scripts/scene_minuit.py -- \
    render $s $e renders/frames 1.0 1 $SAMPLES > logs/render_$s.log 2>&1 &
done
echo "rendu lancé"
