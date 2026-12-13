#!/bin/bash
# Rendu final : 2400 images 1080x1920 en 3 processus parallèles (reprise possible : images existantes ignorées)
cd "$(dirname "$0")/.."
OUT=renders/frames; mkdir -p $OUT logs
SAMPLES=${SAMPLES:-6}
for r in "0 800" "800 1600" "1600 2400"; do
  set -- $r
  nohup xvfb-run -a -s "-screen 0 1280x1024x24" blender -b --factory-startup -P scripts/scene_giant.py -- render $1 $2 $OUT 1.0 1 $SAMPLES > logs/render_$1.log 2>&1 &
done
wait
