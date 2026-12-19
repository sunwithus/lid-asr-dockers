#!/bin/sh
set -e
# pip nvidia-* wheels (ONNX Runtime GPU): библиотеки не в системном PATH
SITE="$(python -c 'import site; print(site.getsitepackages()[0])' 2>/dev/null || true)"
if [ -n "$SITE" ] && [ -d "$SITE/nvidia" ]; then
  NVIDIA_LIBS="$(find "$SITE/nvidia" -type d -name lib 2>/dev/null | paste -sd: -)"
  if [ -n "$NVIDIA_LIBS" ]; then
    export LD_LIBRARY_PATH="${NVIDIA_LIBS}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  fi
fi
cd /app/app
exec "$@"
