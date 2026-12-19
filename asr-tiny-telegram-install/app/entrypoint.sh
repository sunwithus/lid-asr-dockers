#!/bin/bash
# Выбор сервиса внутри одного образа:
#   SERVICE=asr  (по умолчанию) — Shield ASR API  (tinyasr), порт $PORT, обычно 9004
#   SERVICE=lid                 — Shield LID API  (tinylid), порт $PORT, обычно 8012
#   SERVICE=both                — оба API: $PORT_ASR (9004) + $PORT_LID (8012)
set -e

UVICORN=/app/.venv/bin/uvicorn
ASR_DIR=/opt/tiny/asr
LID_DIR=/opt/tiny/lid

SERVICE="$(printf '%s' "${SERVICE:-asr}" | tr '[:upper:]' '[:lower:]')"

start_asr() {
    cd "$ASR_DIR"
    exec "$UVICORN" main:app --host 0.0.0.0 --port "$1" --loop asyncio
}

start_lid() {
    cd "$LID_DIR"
    exec "$UVICORN" main:app --host 0.0.0.0 --port "$1" --loop asyncio
}

case "$SERVICE" in
    asr|transcribe)
        start_asr "${PORT:-${PORT_ASR:-9004}}"
        ;;
    lid|langid)
        start_lid "${PORT:-${PORT_LID:-8012}}"
        ;;
    both|all)
        PORT_ASR="${PORT_ASR:-9004}"
        PORT_LID="${PORT_LID:-8012}"
        pids=()

        cleanup() {
            trap - INT TERM
            for p in "${pids[@]}"; do kill -TERM "$p" 2>/dev/null || true; done
            wait 2>/dev/null || true
        }

        trap 'cleanup; exit 0' INT TERM

        ( cd "$ASR_DIR" && exec "$UVICORN" main:app --host 0.0.0.0 --port "$PORT_ASR" --loop asyncio ) &
        pids+=($!)
        ( cd "$LID_DIR" && exec "$UVICORN" main:app --host 0.0.0.0 --port "$PORT_LID" --loop asyncio ) &
        pids+=($!)

        # wait -n: ждём ЛЮБОЙ дочерний процесс. Если один API упал — гасим второй
        # и выходим с ошибкой, чтобы Docker перезапустил контейнер целиком
        # (иначе контейнер остаётся «полуживым»: один API жив, второй мёртв).
        code=0
        wait -n || code=$?
        echo "ERROR: сервис завершился (код $code) — останавливаю контейнер для перезапуска" >&2
        cleanup
        [ "$code" -eq 0 ] && code=1
        exit "$code"
        ;;
    *)
        echo "ERROR: SERVICE must be asr, lid or both (got '$SERVICE')" >&2
        exit 2
        ;;
esac
