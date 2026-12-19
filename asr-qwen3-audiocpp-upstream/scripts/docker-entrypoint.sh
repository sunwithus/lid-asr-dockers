#!/usr/bin/env bash
# PID 1. audiocpp_server is supervised here so a Shield watchdog SIGKILL
# (stuck CUDA call — /health stays green) comes back without recreating
# the container. uvicorn stays up across that restart.
set -u
# Engine layout of the official audio.cpp image: binaries, shared libraries and
# model_specs live in /app. AC_ENGINE_DIR only exists so a custom base image can
# be used without editing this script.
ENGINE_DIR="${AC_ENGINE_DIR:-/app}"
ENGINE_BIN="${ENGINE_DIR}/audiocpp_server"
ENGINE_CONFIG="${AC_SERVER_JSON:-${ENGINE_DIR}/server.json}"
ENGINE_SPECS="${ENGINE_DIR}/model_specs"
export LD_LIBRARY_PATH="${ENGINE_DIR}:${LD_LIBRARY_PATH:-}"
# CPU-only runs (no --gpus): the nvidia toolkit does not inject libcuda.so.1,
# which audiocpp_server links against. When the image carries a forward-compat
# copy under /usr/local/cuda/compat, add it to the search path only if no GPU
# device is usable; GPU runs keep the injected driver library.
# Do not test /dev/nvidia0 alone: under WSL2 the GPU is exposed as /dev/dxg and
# there is no /dev/nvidia0, so the compat libcuda can hide the real driver and
# CUDA init fails with "no CUDA-capable device is detected".
gpu_visible=0
for dev in /dev/nvidia0 /dev/nvidiactl /dev/dxg; do
  if [ -e "$dev" ]; then
    gpu_visible=1
    break
  fi
done
if [ "$gpu_visible" -eq 0 ] && command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
  gpu_visible=1
fi
if [ "$gpu_visible" -eq 0 ] && [ -d /usr/local/cuda/compat ] && [ "${AC_BACKEND:-cuda}" = "cuda" ]; then
  export LD_LIBRARY_PATH="${LD_LIBRARY_PATH}:/usr/local/cuda/compat"
fi

echo "[entrypoint] generating audio.cpp server config in ${ENGINE_CONFIG}"
if ! AC_ENGINE_DIR="$ENGINE_DIR" AC_SERVER_JSON="$ENGINE_CONFIG" \
  /opt/venv/bin/python /opt/shield/app/gen_config.py; then
  echo "[entrypoint] failed to generate ${ENGINE_CONFIG}" >&2
  exit 1
fi

AC_PORT="${AC_PORT:-8081}"
PIDFILE="${AC_PIDFILE:-/tmp/audiocpp_server.pid}"
READY_BUDGET="${AC_ENGINE_READY_SEC:-600}"
case "$READY_BUDGET" in
  ''|*[!0-9]*) echo "[entrypoint] invalid AC_ENGINE_READY_SEC='${READY_BUDGET}', using 600" >&2
               READY_BUDGET=600 ;;
esac
SERVER_PID=""
UVICORN_PID=""

server_alive() {
  # kill -0 is true for a zombie. The shell is PID 1, so a SIGKILL from the
  # API leaves audiocpp_server as a zombie until we wait on it — and a zombie
  # must not count as a running server or the supervisor never restarts it.
  local pid="$1"
  local rest state
  [[ -n "$pid" ]] || return 1
  [[ -r "/proc/${pid}/stat" ]] || return 1
  rest=$(sed -n 's/.*) //p' "/proc/${pid}/stat" 2>/dev/null) || return 1
  state=${rest%% *}
  [[ -n "$state" && "$state" != "Z" ]]
}

start_server() {
  # Run the engine with its own directory as CWD and pin the family spec by
  # absolute path: supervisor restarts happen after `cd /opt/shield`, and a
  # relative model_specs/ lookup would then miss and silently fall back to the
  # contract embedded in the GGUF. --model-spec-override makes spec resolution
  # CWD-independent anyway.
  (
    cd "$ENGINE_DIR" || exit 1
    exec "$ENGINE_BIN" --config "$ENGINE_CONFIG" --model-spec-override "$ENGINE_SPECS"
  ) &
  SERVER_PID=$!
  echo "$SERVER_PID" > "$PIDFILE"
  echo "[entrypoint] audiocpp_server pid ${SERVER_PID}"
}

stop_server() {
  if [[ -n "${SERVER_PID}" ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill -KILL "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  SERVER_PID=""
}

wait_healthy() {
  # readiness budget in seconds. Every curl has its own -m so a server that
  # accepts the connection but never answers cannot hold this loop, and the
  # budget is also wall-clock limited (not just a count of ticks).
  local budget_sec="$1"
  local pid="$SERVER_PID"
  local deadline=$(( $(date +%s) + budget_sec ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if curl -sf -m 3 "http://127.0.0.1:${AC_PORT}/health" >/dev/null 2>&1; then
      echo "[entrypoint] audio.cpp server ready"
      return 0
    fi
    if ! server_alive "$pid"; then
      echo "[entrypoint] audio.cpp server exited during startup" >&2
      wait "$pid" 2>/dev/null || true
      return 1
    fi
    sleep 1
  done
  echo "[entrypoint] audio.cpp server health timeout" >&2
  return 1
}

shutdown() {
  echo "[entrypoint] shutting down"
  if [[ -n "${UVICORN_PID}" ]]; then
    kill -TERM "$UVICORN_PID" 2>/dev/null || true
  fi
  stop_server
  if [[ -n "${UVICORN_PID}" ]]; then
    wait "$UVICORN_PID" 2>/dev/null || true
  fi
  exit 0
}
trap shutdown TERM INT

start_server
# A cold 4 GB F16 GGUF can take minutes to load, so give the engine a real
# budget. Docker HEALTHCHECK gives the same 900 s start-period.
if ! wait_healthy 900; then
  stop_server
  exit 1
fi

echo "[entrypoint] starting Shield ASR API on port ${PORT:-8118}"
cd /opt/shield
/opt/venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8118}" --workers 1 --timeout-keep-alive 30 &
UVICORN_PID=$!

fails=0
while server_alive "$UVICORN_PID"; do
  if ! server_alive "$SERVER_PID"; then
    if [[ -n "${SERVER_PID}" ]]; then
      wait "$SERVER_PID" 2>/dev/null || true
    fi
    echo "[entrypoint] audiocpp_server stopped; restarting"
    start_server
    if wait_healthy "$READY_BUDGET"; then
      fails=0
    else
      fails=$((fails + 1))
      echo "[entrypoint] audio.cpp not healthy after restart (${fails})" >&2
      stop_server
      if [[ "$fails" -ge 3 ]]; then
        echo "[entrypoint] audio.cpp failed to recover; stopping API" >&2
        kill -TERM "$UVICORN_PID" 2>/dev/null || true
        wait "$UVICORN_PID" 2>/dev/null || true
        exit 1
      fi
      sleep $((fails * 2))
    fi
  fi
  sleep 1
done

wait "$UVICORN_PID" 2>/dev/null
status=$?
stop_server
exit "$status"
