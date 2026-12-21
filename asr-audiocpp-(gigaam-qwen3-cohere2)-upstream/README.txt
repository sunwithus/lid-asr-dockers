GigaAM v4 / GigaAM Multilingual v2 / Qwen3-ASR-1.7B / Cohere Transcribe 2.0 / Shield ASR / audio.cpp
====================================================================================================

One common Docker image for four models, six container variants:

  base       ghcr.io/0xshug0/audio.cpp:0.9.8-mr3-acemusic-full-cuda12
             (pinned by digest in Dockerfile)
  image      asr-audiocpp:upstream

  GigaAM v4 RNN-T (GPU F16, CPU Q8_0):
    container  asr-gigaam-v4-audiocpp-upstream      GPU, host port 8014
    launcher   scripts\run_gigaam_v4.cmd
    CPU        scripts\run_gigaam_v4_cpu.cmd        (same container name/port)

  GigaAM Multilingual v2 RNN-T (GPU F16, CPU Q8_0):
    container  asr-gigaam-multi-v2-audiocpp-upstream  GPU, host port 8015
    launcher   scripts\run_gigaam_multi_v2.cmd
    CPU        scripts\run_gigaam_multi_v2_cpu.cmd    (same container name/port)

  Qwen3-ASR-1.7B (GPU F16, CPU Q8_0):
    container  asr-qwen3-audiocpp-upstream          GPU, host port 8000
    launcher   scripts\run_qwen3.cmd
    container  asr-qwen3-audiocpp-upstream-cpu      CPU, host port 8000
    launcher   scripts\run_qwen3_cpu.cmd

  Cohere Transcribe 2.0 2B (GPU BF16, CPU Q8_0):
    container  asr-cohere-audiocpp-upstream         GPU, host port 8024
    launcher   scripts\run_cohere_asr2.cmd
    container  asr-cohere-audiocpp-upstream-cpu     CPU, host port 8024
    launcher   scripts\run_cohere_asr2_cpu.cmd

Model-specific settings are passed as env by the run scripts; app code, static
files, VAD assets and the entrypoint are baked into the image. Models are NOT
baked in - they are mounted from models\ at run time. GPU launchers use F16 or
BF16 weights; the *_cpu.cmd launchers use Q8_0 weights. All GGUF variants can
live in models\ together; each launcher checks only the GGUF it needs.

This package merges asr-gigaam-audiocpp-upstream and
asr-qwen3-audiocpp-upstream and adds Cohere Transcribe 2.0. The API
implementation is shared: AC_FAMILY selects gigaam_asr (Python GigaAM VAD
long-form + GigaAM streaming), qwen3_asr (FireRed VAD chunking inside the
engine + fixed-window streaming) or cohere_asr2 (quiet-energy/VAD/fixed
chunking inside the engine + chunked streaming).

Contents
--------
  app\                            Shield ASR API (main.py, gen_config.py, ...)
    gigaam_vad.py                 GigaAM VAD ONNX front-end + segmentation policy
    longform.py                   GigaAM long-form token stitching helpers
    engine_guard.py               engine watchdog (kill hung audiocpp_server)
    shield_errors.py              Shield JSON error shape for all failures
  static\                         Swagger UI assets (+ favicon)
  vad\vad.onnx                    GigaAM VAD for long-form segmentation
  vad\silero_vad_16k.safetensors  streaming VAD used by GigaAM audio.cpp
  vad\firered-vad-f32.gguf        FireRed VAD used by Qwen3 chunking
  requirements.txt                Shield Python deps (installed into /opt/venv)
  scripts\docker-entrypoint.sh    PID 1: generates server JSON, supervises audio.cpp
  scripts\run_gigaam_v4.cmd       start GigaAM v4 (GPU F16, 8014)
  scripts\run_gigaam_v4_cpu.cmd   start GigaAM v4 (CPU Q8_0, 8014)
  scripts\run_gigaam_multi_v2.cmd start GigaAM multi-v2 (GPU F16, 8015)
  scripts\run_gigaam_multi_v2_cpu.cmd  start GigaAM multi-v2 (CPU Q8_0, 8015)
  scripts\run_qwen3.cmd           start Qwen3-ASR-1.7B (GPU F16, 8000)
  scripts\run_qwen3_cpu.cmd       start Qwen3-ASR-1.7B (CPU Q8_0, 8000)
  scripts\run_cohere_asr2.cmd     start Cohere Transcribe 2.0 2B (GPU BF16, 8024)
  scripts\run_cohere_asr2_cpu.cmd start Cohere Transcribe 2.0 2B (CPU Q8_0, 8024)
  scripts\smoke_http.cmd          health + test transcription on 8014/8015/8000/8024
  scripts\build.cmd               build (the only build path; official base image)
  scripts\export_image.cmd        docker save -> docker\asr-audiocpp-upstream.tar
  scripts\import_offline.cmd      docker load from the tar
  scripts\diag.cmd                collect diagnostics
  models\                         GGUF weights (mounted read-only)

Engine layout
-------------
Everything from audio.cpp lives in /app inside the image:

  /app/audiocpp_server            engine binary, supervised by the entrypoint
  /app/model_specs\               family contracts (--model-spec-override)
  /app/server.json                fallback config path; the image uses /tmp
  /app\*.so                       engine libraries (LD_LIBRARY_PATH)
  /tmp/audiocpp_server.json       engine config, generated at every start
  /opt/venv                       Python env for the Shield API
  /opt/shield                     app, static, entrypoint, VAD files

The container runs as the non-root `ubuntu` user (same user as the official
base image); only /tmp and /dev/shm are writable, /app and /models are not.

Build
-----
  scripts\build.cmd

It pulls the pinned audio.cpp base image (several GB, once) and adds one small
layer: Python venv (fastapi, uvicorn, httpx, numpy, onnxruntime,
python-multipart), app code, static UI, VAD files and the entrypoint. The base
is pinned by tag AND digest (ARG BASE), so the engine build cannot drift
silently.

To move to the latest released engine build, pull the official image first:
  docker pull ghcr.io/0xshug0/audio.cpp:full-cuda12
then point the build at it:
  set BASE=ghcr.io/0xshug0/audio.cpp:full-cuda12
  scripts\build.cmd
The release-pinned tag is 0.9.8-mr3-acemusic-full-cuda12; immutable date tags
look like full-cuda12-20261215-43a0bee.

App code and the entrypoint are not bind-mounted: after editing anything under
app\ or scripts\, rebuild the image (scripts\build.cmd).

Export / import
---------------
  scripts\export_image.cmd        -> docker\asr-audiocpp-upstream.tar
  scripts\import_offline.cmd      <- docker\asr-audiocpp-upstream.tar

The tar contains the whole image (base + Shield layer; ~3 GB compressed tar,
~8 GB unpacked). With the base image already pulled on the target host,
scripts\build.cmd is faster than shipping the tar.

GPU driver requirement
----------------------
CUDA is inside the image (the base is the official audio.cpp image built on the
NVIDIA CUDA 12.9.2 runtime), so the host only needs a driver new enough for
CUDA 12.9: 575.51.03 or newer on Linux, 576.02 or newer on Windows/WSL2 (the
Windows driver is the one Docker Desktop uses, not anything inside WSL).

  nvidia-smi --query-gpu=driver_version --format=csv,noheader

With an older driver the NVIDIA container hook refuses to start *any*
container that asks for --gpus, before the image runs at all:

  docker: Error response from daemon: ... error running hook: exit status 1
  nvidia-container-cli: requirement error: unsatisfied condition: cuda>=12.9,
  please update your driver to a newer version, or use an earlier cuda container

The GPU launchers read the host driver version first and stop with
instructions instead of that error. Three ways out:

  A (recommended) install NVIDIA driver 575 or newer, then re-run the script.
  B set AC_ALLOW_OLD_DRIVER=1 before the script. The container then runs with
    NVIDIA_DISABLE_REQUIRE=true and uses the forward-compatibility CUDA
    libraries bundled in the image (/usr/local/cuda/compat, user-space driver
    575.57.08). This needs a host driver of 535 or newer and is not a
    combination NVIDIA supports or tests - update the driver when you can.
  C use *_cpu.cmd scripts: no GPU and no driver requirement at all.

run_gigaam_multi_v2.cmd keeps the legacy default AC_ALLOW_OLD_DRIVER=1;
set AC_ALLOW_OLD_DRIVER=0 to require a current driver for that launcher too.

The previous qwen3 package also kept qwen3-asr-audiocpp:cuda126-legacy (CUDA
12.6, needs only driver 560+, older engine build). It is not part of the
merged image; use it only if a host cannot reach driver 575.

NVIDIA_DISABLE_REQUIRE=true is the documented switch that disables every
NVIDIA_REQUIRE_* constraint of an image; the CUDA 12.9 runtime and the engine
binary are unaffected by it.

Run
---
  scripts\run_gigaam_v4.cmd        -> http://localhost:8014/v1/audio/transcriptions
  scripts\run_gigaam_multi_v2.cmd  -> http://localhost:8015/v1/audio/transcriptions
  scripts\run_qwen3.cmd            -> http://localhost:8000/v1/audio/transcriptions
  scripts\run_cohere_asr2.cmd      -> http://localhost:8024/v1/audio/transcriptions
  CPU variants: scripts\run_*_cpu.cmd (same container names/ports as GPU)

  scripts\smoke_http.cmd [audio.wav] [lang]   health + test transcription
  scripts\diag.cmd                            collect diagnostics

Network binding
---------------
All launchers publish on BIND=0.0.0.0 by default, and BIND=0.0.0.0 is required
for deployment: the API has no authentication and must be reachable from other
hosts (Shield.Estimator and other clients), not only localhost. Do not change
the default to 127.0.0.1.

The bind address can be overridden explicitly when needed, as the first argument
or via the environment:
  scripts\run_qwen3.cmd 127.0.0.1
  cmd.exe:       set BIND=0.0.0.0  (own line!)  then  scripts\run_qwen3.cmd
  PowerShell:    $env:BIND="0.0.0.0"; .\scripts\run_qwen3.cmd
In PowerShell "set BIND=0.0.0.0" is Set-Variable, not an environment variable,
so the script keeps its default. Writing "set BIND=0.0.0.0 && scripts\run_qwen3.cmd"
on one line puts the space before && into the value; the scripts strip spaces
and quotes from BIND/PORT_N, so that no longer breaks the publish step.

After the start, check what was actually published:
  docker port asr-gigaam-v4-audiocpp-upstream      ->  8114/tcp -> 0.0.0.0:8014
  netstat -ano | findstr :8014                     ->  0.0.0.0:8014 LISTENING
Everything else (still 127.0.0.1, wrong host IP, blocked port) is a host or
network problem, not the container: the API listens on 0.0.0.0:8114 inside the
container either way, and -p decides what the host exposes.

Per-model env set by the run scripts
------------------------------------
  GigaAM v4:
    AC_FAMILY=gigaam_asr           AC_MODEL_ID=gigaam-v4
    AC_MODEL_NAME=gigaam-v4-rnnt-f16
    AC_MODEL_PATH=/models/gigaam-v4-rnnt-f16.gguf
    AC_MODEL_STREAM_ID=gigaam-v4-stream
    AC_DEFAULT_LANGUAGE=ru         AC_SOFT_GAIN=1
    AC_LONGFORM=gigaam_vad         AC_VAD_ONNX=/opt/shield/vad/vad.onnx
    AC_STREAM_VAD_PATH=/opt/shield/vad/silero_vad_16k.safetensors
    AC_STREAM_FUTURE_CONTEXT_MS=640
    AC_HEAD=e2e  AC_FORCED_SPLIT=max  AC_VAD_NEG_THRESHOLD=0.30
    AC_SPLIT_CONTEXT=0.0
    AC_INFER_TIMEOUT_SEC=90  AC_BUSY_TIMEOUT_MS=90000  AC_QUEUE_TIMEOUT_SEC=120
    CPU variant: AC_MODEL_NAME=gigaam-v4-rnnt-q8_0,
      AC_MODEL_PATH=/models/gigaam-v4-rnnt-q8_0.gguf, AC_BACKEND=cpu

  GigaAM Multilingual v2:
    AC_FAMILY=gigaam_asr           AC_MODEL_ID=gigaam-multi-v2
    AC_MODEL_NAME=gigaam-multilingual-v2-rnnt-f16
    AC_MODEL_PATH=/models/gigaam-multilingual-v2-rnnt-f16.gguf
    AC_MODEL_STREAM_ID=gigaam-multi-v2-stream
    AC_DEFAULT_LANGUAGE=auto       AC_SOFT_GAIN=1
    (other GigaAM settings as for v4)
    AC_INFER_TIMEOUT_SEC=90  AC_BUSY_TIMEOUT_MS=90000  AC_QUEUE_TIMEOUT_SEC=120
    CPU variant: AC_MODEL_NAME=gigaam-multilingual-v2-rnnt-q8_0,
      AC_MODEL_PATH=/models/gigaam-multilingual-v2-rnnt-q8_0.gguf,
      AC_BACKEND=cpu

  Qwen3-ASR-1.7B (GPU):
    AC_FAMILY=qwen3_asr            AC_MODEL_ID=qwen3-asr
    AC_MODEL_NAME=Qwen3-ASR-1.7B
    AC_MODEL_PATH=/models/qwen3-asr-1.7b-f16.gguf
    AC_MODEL_STREAM_ID=qwen3-asr-stream
    AC_DEFAULT_LANGUAGE=auto       AC_SOFT_GAIN=0
    AC_PERF_MODE=off               AC_CHUNK_MODE=vad
    AC_CHUNK_MODE_NO_VAD=fixed     AC_CHUNK_SECONDS=90
    AC_STREAM_CHUNK_SECONDS=30     AC_STREAM_ENABLED=1
    AC_VAD_PATH=/opt/shield/vad/firered-vad-f32.gguf
    AC_INFER_TIMEOUT_SEC=600  AC_BUSY_TIMEOUT_MS=600000  AC_QUEUE_TIMEOUT_SEC=300

  Qwen3-ASR-1.7B (CPU Q8_0):
    same as Qwen3 GPU, except:
    AC_MODEL_NAME=Qwen3-ASR-1.7B-Q8_0
    AC_MODEL_PATH=/models/qwen3-asr-1.7b-q8_0.gguf
    AC_BACKEND=cpu  AC_THREADS=8 (override via set AC_THREADS=16)
    AC_INFER_TIMEOUT_SEC=3000  AC_BUSY_TIMEOUT_MS=3000000  AC_QUEUE_TIMEOUT_SEC=600

  Cohere Transcribe 2.0 2B (GPU BF16):
    AC_FAMILY=cohere_asr2          AC_MODEL_ID=cohere-asr2
    AC_MODEL_NAME=Cohere-Transcribe-2.0-2B
    AC_MODEL_PATH=/models/cohere-transcribe-2.0-bf16.gguf
    AC_MODEL_STREAM_ID=cohere-asr2-stream
    AC_DEFAULT_LANGUAGE=auto       AC_SOFT_GAIN=0
    AC_CHUNK_MODE=quiet_energy     AC_CHUNK_MODE_NO_VAD=fixed
    AC_CHUNK_SECONDS=35            AC_STREAM_CHUNK_MODE=quiet_energy
    AC_STREAM_CHUNK_SECONDS=15     AC_TRANSCRIPT_MODE=verbatim
    AC_MAX_TOKENS=512              AC_NUM_BEAMS=1
    AC_LENGTH_PENALTY=1.0          AC_STREAM_ENABLED=1
    AC_VAD_PATH=/opt/shield/vad/silero_vad_16k.safetensors
    AC_INFER_TIMEOUT_SEC=600  AC_BUSY_TIMEOUT_MS=600000  AC_QUEUE_TIMEOUT_SEC=300

  Cohere Transcribe 2.0 2B (CPU Q8_0):
    same as Cohere GPU, except:
    AC_MODEL_NAME=Cohere-Transcribe-2.0-2B-Q8_0
    AC_MODEL_PATH=/models/cohere-transcribe-2.0-q8_0.gguf
    AC_BACKEND=cpu  AC_THREADS=8 (override via set AC_THREADS=16)
    AC_INFER_TIMEOUT_SEC=3000  AC_BUSY_TIMEOUT_MS=3000000  AC_QUEUE_TIMEOUT_SEC=600

Shared defaults baked into the image
------------------------------------
  PORT=8114 (container-side API port), AC_PORT=8081 (engine),
  AC_MAX_PARALLEL=1, AC_BACKEND=cuda, AC_THREADS=8, AC_TMP_DIR=/dev/shm,
  AC_MAX_UPLOAD_MB=512 (request body cap; 0 disables),
  AC_MAX_AUDIO_SECONDS=3600 (duration cap after decode; 0 disables),
  AC_ENGINE_RECYCLE_SEC=43200, AC_ENGINE_READY_SEC=600,
  AC_DECODE_TIMEOUT_SEC=900, AC_TRANSCRIPT_MODE=verbatim,
  AC_STREAM_CHUNK_MODE=quiet_energy.

AC_QUEUE_TIMEOUT_SEC is how long a request may wait for the single inference
slot (AC_MAX_PARALLEL=1) before answering 503 queue_timeout. The per-engine
busy_timeout_ms only applies inside audiocpp_server.

Overrides for a single run, without editing the scripts:
  set PORT_N=8016
  set AC_MAX_UPLOAD_MB=2048
  set AC_VAD_PAD=0.5
  set BIND=0.0.0.0
  set AC_ALLOW_OLD_DRIVER=1
  scripts\run_gigaam_multi_v2.cmd
run_*.cmd recreates the container, so env changes apply on the next start;
`docker start` keeps the env, ports and mounts a container was created with.

Uploads are written to AC_TMP_DIR (/dev/shm, --shm-size=2g). AC_MAX_UPLOAD_MB
stops one big POST from filling it before the duration check runs. Raise both
the cap and --shm-size together for very long recordings.

Model behaviour notes
---------------------
GigaAM (AC_FAMILY=gigaam_asr):
  Offline audio is segmented by the ONNX GigaAM VAD in Python (AC_LONGFORM=
  gigaam_vad; one pass for <=30 s, merged/padded segments otherwise) and each
  segment is decoded by audio.cpp with word-level timestamps; word_timestamps
  fills words[] and segments[]. vad_filter is accepted but long-form VAD is
  controlled by AC_LONGFORM. Streaming uses the model's Zapformer entry
  (AC_STREAM_FUTURE_CONTEXT_MS, endpoint_silence_ms; the engine's own streaming
  VAD is AC_STREAM_VAD_PATH).

Qwen3-ASR (AC_FAMILY=qwen3_asr):
  Offline audio is chunked inside the engine by FireRed VAD (AC_CHUNK_MODE=vad,
  AC_CHUNK_SECONDS=90; vad_filter=false switches to fixed windows), mono 16 kHz,
  AC_SOFT_GAIN=0, soxr precision 28. Streaming uses fixed windows
  (AC_STREAM_CHUNK_SECONDS=30) and rejects endpoint_silence_ms != 0 with 400
  not_supported. There is no forced aligner: word_timestamps=true returns
  words: [] plus meta.extra.words_unavailable. vad_parameters and segmentation
  are accepted for Shield contract compatibility and echoed in meta.extra.

Cohere Transcribe 2.0 2B (AC_FAMILY=cohere_asr2):
  Multilingual ASR (en fr de es it pt nl pl el ar ja zh vi ko; language=auto
  detects). Offline audio is chunked inside the engine by quiet-energy
  splitting by default (AC_CHUNK_MODE=quiet_energy, <=35 s chunks;
  vad_filter=false uses AC_CHUNK_MODE, "vad" falls back to
  AC_CHUNK_MODE_NO_VAD=fixed). vad_filter=true switches to Silero VAD via the
  session option cohere_asr2.vad_model_path, pointed at the baked
  /opt/shield/vad/silero_vad_16k.safetensors (AC_VAD_PATH; the engine's
  default relative assets\framework\... path is not present in the image).
  Options: request "language" (supported code or auto; unsupported -> 400
  bad_request), AC_TRANSCRIPT_MODE=verbatim|clean, AC_MAX_TOKENS=512,
  AC_NUM_BEAMS=1, AC_LENGTH_PENALTY=1.0. word_timestamps=true enables the
  checkpoint's boundary head (10 ms resolution; CJK returns tokenizer pieces):
  words[] is filled from start_sample/end_sample with meta.extra.sample_rate;
  segments[] falls back to one {0, duration, text} span. Note: the engine does
  not report a detected language for language=auto on this checkpoint, so the
  response then has language.code "unknown" (source "unknown"); pass an
  explicit supported code to get language.code/source "requested". Streaming uses chunks
  cut by AC_STREAM_CHUNK_MODE=quiet_energy at most AC_STREAM_CHUNK_SECONDS=15
  long (max 35) on a second model entry and rejects endpoint_silence_ms != 0
  with 400 not_supported; X-Shield-Stream-Chunk-Mode/-Seconds headers describe
  it. max_loaded_models=1: offline/streaming swap loads a ~4.3 GB BF16 GGUF.
  vad_parameters and segmentation are accepted for Shield contract
  compatibility and echoed in meta.extra.

Timeouts and recovery
---------------------
  AC_QUEUE_TIMEOUT_SEC   how long a request may wait for the single inference
                         slot (AC_MAX_PARALLEL=1) before 503 queue_timeout.
                         120 s GigaAM, 300 s Qwen3/Cohere GPU, 600 s Qwen3/Cohere CPU.
  AC_INFER_TIMEOUT_SEC   inference watchdog: a backend call that never returns
                         is killed and the entrypoint starts the engine again
                         without recreating the container. 90 s GigaAM,
                         600 s Qwen3/Cohere GPU, 3000 s Qwen3/Cohere CPU. It is
                         the TOTAL offline inference budget for one request,
                         not an idle timer: keep it above AC_MAX_AUDIO_SECONDS x
                         expected RTF, otherwise a long but healthy file is
                         killed with 504 timeout.
  AC_BUSY_TIMEOUT_MS     ceiling for callers waiting on the engine's model lock
                         (set in /tmp/audiocpp_server.json as well).
  AC_ENGINE_READY_SEC    how long the API waits for audio.cpp to answer again
                         after a restart before 503 engine_unavailable. 600 s,
                         matching the supervisor's own restart budget.
  AC_ENGINE_RECYCLE_SEC  idle recycle of the engine process (12 h).
The API answers /health with 200 "degraded" while the engine is being
restarted, so Docker does not recreate the container underneath that restart.

VRAM: each container keeps one resident model. GigaAM v4/multi-v2 keep offline
and streaming entries resident (max_loaded_models=0, 0.5-1.6 GB GGUFs); Qwen3
uses max_loaded_models=1 (a 4 GB F16 GGUF; streaming evicts offline); Cohere
Transcribe 2.0 2B BF16 also uses max_loaded_models=1 (a 4.34 GB BF16 GGUF;
streaming and offline swap loads), so it leaves little headroom beside other
GPU workloads on an 8 GB card. Do not run several GPU ASR containers beside
each other on an 8 GB card.

Troubleshooting
---------------
"image not found": run scripts\build.cmd (needs network for the base image the
first time) or scripts\import_offline.cmd.

"docker start" keeps the port and mounts a container was created with. If the
container was made by an older package (e.g. wrapper name gigaam-audiocpp:
upstream or qwen3-asr-audiocpp:upstream, shows wrong port, or mounts a path
from another folder), recreate it instead:
  docker rm -f asr-gigaam-v4-audiocpp-upstream
  scripts\run_gigaam_v4.cmd

"unsatisfied condition: cuda>=12.9" and the container is never created: the
host NVIDIA driver is older than the CUDA 12.9 runtime. See "GPU driver
requirement" above.

API answers on the host but not from another PC:
  1. docker port <container> must show 0.0.0.0:<port> (or the chosen port). If
     it shows 127.0.0.1:<port>, the container was published loopback-only -
     remove it and start it again with the run script (BIND=0.0.0.0).
  2. Use the host address the other PC can route to (ipconfig), not localhost.
  3. Firewall on the host: allow TCP 8014, 8015, 8000, 8024 if the active
     profile blocks inbound (Windows: New-NetFirewallRule -DisplayName "ASR audio.cpp"
     -Direction Inbound -Protocol TCP -LocalPort 8014,8015,8000,8024 -Action Allow).
  4. VPN clients and "public" Wi-Fi often isolate clients from each other.

Container runs but the API does not answer - collect diagnostics:
  scripts\diag.cmd
Common causes: no NVIDIA driver/GPU in Docker (use *_cpu.cmd), GGUF missing in
models\, stale container with old env/mounts, or a GPU container started
without --gpus all.

Qwen3 CPU note: about 0.7x real time for a 14 s clip on 8 threads; streaming is
not practical on CPU; use GPU for production.
Cohere Transcribe 2.0 2B CPU note: Q8_0 file (2.37 GB), still slower than the
1.7B Qwen3; use offline only, streaming is not practical on CPU.
Cohere 2B BF16 note: 4.34 GB GGUF; if a GPU container fails to allocate with
CUDA OOM on an 8 GB card, stop other GPU containers first. The older
asr-cohere-arabic-transcribecpp-upstream package (transcribe.cpp, port 8022)
is separate and untouched.

Streaming (SSE): POST /v1/audio/transcriptions/stream
Docs: http://localhost:<port>/docs
