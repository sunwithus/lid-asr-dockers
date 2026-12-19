Qwen3-ASR-1.7B F16 / Shield ASR / audio.cpp 0.9.8-mr3-acemusic (CUDA 12)
=======================================================================

Same packaging as asr-gigaam-audiocpp-upstream.

  base       ghcr.io/0xshug0/audio.cpp:0.9.8-mr3-acemusic-full-cuda12
             (pinned by digest in Dockerfile)
  image      qwen3-asr-audiocpp:upstream
  container  asr-qwen3-audiocpp-upstream       GPU, host port 8000 (0.0.0.0)
  container  asr-qwen3-audiocpp-upstream-cpu   CPU, host port 8000 (0.0.0.0)

Weights are NOT baked into the image - models\qwen3-asr-1.7b-f16.gguf is mounted
read-only at /models. Chunking uses FireRed VAD inside the engine; there is no
forced aligner, so word_timestamps is ignored and only the transcript is
returned.

Contents
--------
  app\                            Shield ASR API (main.py, gen_config.py, engine_guard.py, shield_errors.py)
  static\                         Swagger UI assets
  vad\firered-vad-f32.gguf        FireRed VAD used by qwen3_asr chunking
  requirements.txt                Shield Python deps (installed into /opt/venv)
  scripts\docker-entrypoint.sh    PID 1: generates the engine JSON config, supervises audio.cpp
  scripts\run_container.cmd       start (GPU)
  scripts\run_container_cpu.cmd   start (CPU)
  scripts\build_image.cmd         build (the only build path, official base image)
  scripts\export_image.cmd        docker save -> docker\qwen3-asr-audiocpp-upstream.tar
  scripts\import_offline.cmd      docker load from the tar
  scripts\smoke_http.cmd          health + transcription on both ports
  scripts\diag.cmd                collect diagnostics
  models\                         F16 GGUF (mounted read-only)

Engine layout
-------------
Everything from audio.cpp lives in /app inside the image:

  /app/audiocpp_server            engine binary, supervised by the entrypoint
  /app/model_specs\               family contracts (--model-spec-override)
  /app\*.so                       engine libraries (LD_LIBRARY_PATH)
  /tmp/audiocpp_server.json       engine config, generated at every start by gen_config.py
  /opt/venv                       Python env for the Shield API
  /opt/shield                     app, static, entrypoint, VAD files

The container runs as the non-root `ubuntu` user (same user as the official
base image); only /tmp and /dev/shm are writable, /app and /models are not.

Build
-----
  scripts\build_image.cmd

It pulls the pinned audio.cpp base image (several GB, once) and adds one small
layer: Python venv (fastapi, uvicorn, httpx, numpy, python-multipart), app code,
static UI and the FireRed VAD. The base is pinned by tag AND digest (ARG BASE),
so the engine build cannot drift silently.

To move to the latest released engine build, pull the official image first:
  docker pull ghcr.io/0xshug0/audio.cpp:full-cuda12
then point the build at it:
  set BASE=ghcr.io/0xshug0/audio.cpp:full-cuda12
  scripts\build_image.cmd
The release-pinned tag is 0.9.8-mr3-acemusic-full-cuda12; immutable date tags
look like full-cuda12-20261215-43a0bee.

App code and the entrypoint are not bind-mounted: after editing anything under
app\ or scripts\, rebuild the image (scripts\build_image.cmd).

Export / import
---------------
  scripts\export_image.cmd        -> docker\qwen3-asr-audiocpp-upstream.tar
  scripts\import_offline.cmd      <- docker\qwen3-asr-audiocpp-upstream.tar

The tar contains the whole image (base + Shield layer; ~3 GB of compressed
OCI blobs, ~8 GB unpacked) and needs no network on the target host. With the
base image already present there, scripts\build_image.cmd only adds the small
Shield layer.

GPU driver requirement
----------------------
CUDA is inside the image (the base is the official audio.cpp image built on the
NVIDIA CUDA 12.9.2 runtime), so the host only needs a driver new enough for
CUDA 12.9: 575.51.03 or newer on Linux, 576.02 or newer on Windows/WSL2 (the
Windows driver is the one Docker Desktop uses, not anything inside WSL).

  nvidia-smi --query-gpu=driver_version --format=csv,noheader

With an older driver the NVIDIA container hook refuses to start any container
that asks for --gpus, before the image runs at all:

  docker: Error response from daemon: ... error running hook: exit status 1
  nvidia-container-cli: requirement error: unsatisfied condition: cuda>=12.9,
  please update your driver to a newer version, or use an earlier cuda container

run_container.cmd reads the host driver version first and stops with
instructions instead of that error. The ways out:

  A (recommended) install NVIDIA driver 575 or newer, then re-run the script.
  B set AC_ALLOW_OLD_DRIVER=1 before the script (1/true/yes/on enable it;
    0/false leave it off; or run it on a machine whose driver is new enough).
    The container then runs with
    NVIDIA_DISABLE_REQUIRE=true and uses the forward-compatibility CUDA
    libraries bundled in the image (/usr/local/cuda/compat, user-space driver
    575.57.08). This needs a host driver of 535 or newer and is not a
    combination NVIDIA supports or tests - update the driver when you can.
  C scripts\run_container_cpu.cmd runs on CPU with no GPU and no driver
    requirement at all (about 0.7x real time for a 14 s clip on 8 threads).
  D the previous image of this folder is kept as
    qwen3-asr-audiocpp:cuda126-legacy. It is built on CUDA 12.6 and needs only
    driver 560+, but carries the older engine build and none of the fixes in
    this package. Run it exactly like the current image, e.g.
      docker run ... qwen3-asr-audiocpp:cuda126-legacy

NVIDIA_DISABLE_REQUIRE=true is the documented switch that disables every
NVIDIA_REQUIRE_* constraint of an image.

Run
---
  scripts\run_container.cmd              -> http://localhost:8000/v1/audio/transcriptions
  scripts\run_container_cpu.cmd          -> http://localhost:8000/v1/audio/transcriptions
  scripts\smoke_http.cmd [audio.wav] [lang]
  scripts\diag.cmd

Network binding (required)
--------------------------
Both scripts publish on BIND=0.0.0.0 by default, and BIND=0.0.0.0 is REQUIRED
for every deployment: the API has no authentication and is reached from other
hosts on the network (Shield.Estimator and other clients), not only localhost.
Loopback-only publication (127.0.0.1) is NOT allowed - the service must be
reachable from other nodes. Do not change the default to 127.0.0.1.

  docker port asr-qwen3-audiocpp-upstream    ->  8118/tcp -> 0.0.0.0:8000
  netstat -ano | findstr :8000               ->  0.0.0.0:8000 LISTENING

The bind address can still be overridden explicitly when needed (e.g. a
specific host interface), as the first argument or via the environment:
  scripts\run_container.cmd <bind-address>
  scripts\run_container_cpu.cmd <bind-address>
  cmd.exe:       set BIND=0.0.0.0  (own line!)  then  scripts\run_container.cmd
  PowerShell:    $env:BIND="0.0.0.0"; .\scripts\run_container.cmd
In PowerShell "set BIND=0.0.0.0" is Set-Variable, not an environment variable,
so the script keeps its default. Writing "set BIND=0.0.0.0 && scripts\run_container.cmd"
on one line puts the space before && into the value; the scripts strip spaces
and quotes from BIND/PORT_N, so that no longer breaks the publish step.

GPU and CPU use different container names and both default to host port 8000,
so run one of them at a time. To run both at once, override PORT_N for one:
  set PORT_N=8001
  scripts\run_container_cpu.cmd
and point the clients (or PORT_GPU / PORT_CPU for smoke_http.cmd / diag.cmd)
at the matching port.

Overrides for a single run, without editing the scripts:
  set PORT_N=8001
  set AC_THREADS=16          (CPU)
  set AC_MAX_UPLOAD_MB=2048
  set AC_ALLOW_OLD_DRIVER=1  (GPU, old driver)
  scripts\run_container.cmd
run_*.cmd recreates the container, so env changes apply on the next start;
`docker start` keeps the env, ports and mounts a container was created with.

scripts\smoke_http.cmd and scripts\diag.cmd use PORT_GPU / PORT_CPU
(defaults 8000 / 8000; override them if a container runs on another port,
e.g. set PORT_CPU=8001).

Defaults baked into the image
-----------------------------
  AC_PERF_MODE=off, AC_CHUNK_MODE=vad, AC_CHUNK_MODE_NO_VAD=fixed,
  AC_CHUNK_SECONDS=90, AC_STREAM_CHUNK_SECONDS=30, AC_STREAM_ENABLED=1,
  AC_DEFAULT_LANGUAGE=auto, AC_THREADS=8, AC_SOFT_GAIN=0,
  AC_VAD_PATH=/opt/shield/vad/firered-vad-f32.gguf,
  AC_MAX_UPLOAD_MB=512 (request body cap; 0 disables),
  AC_MAX_AUDIO_SECONDS=3600 (duration cap after decode; 0 disables),
  AC_ENGINE_READY_SEC=600, AC_DECODE_TIMEOUT_SEC=900,
  AC_SERVER_JSON=/tmp/audiocpp_server.json (engine config path).

Quality defaults (perf_mode=off, native F16 math, sweep 2026-12-05):
  API      vad_filter=true by default (FireRed inside the engine)
  offline  AC_CHUNK_MODE=vad, AC_CHUNK_SECONDS=90, AC_CHUNK_MODE_NO_VAD=fixed
           vad_filter=false uses fixed windows (not silent VAD), up to 90 s
  stream   AC_STREAM_CHUNK_SECONDS=30; endpoint_silence_ms must be 0
  decode   mono 16 kHz, AC_SOFT_GAIN=0; soxr precision 28 (the base image's
           ffmpeg ships libsoxr, verified), plain aresample as fallback if a
           future base drops it. meta.extra.decode reports what actually ran.
  params   vad_parameters and segmentation are accepted for Shield contract
           compatibility but not applied by qwen3_asr (FireRed VAD is
           configured inside the engine); they are echoed in meta.extra.
           word_timestamps=true returns words: [] plus extra.words_unavailable.

Timeouts and recovery
---------------------
  AC_QUEUE_TIMEOUT_SEC   how long a request may wait for the single inference
                         slot (AC_MAX_PARALLEL=1) before 503 queue_timeout.
                         300 s on GPU, 600 s on CPU.
  AC_INFER_TIMEOUT_SEC   inference watchdog: a backend call that never returns
                         is killed and the entrypoint starts the engine again
                         without recreating the container. 600 s on GPU,
                         3000 s on CPU (run_container_cpu.cmd). It is the TOTAL
                         offline inference budget for one request, not an idle
                         timer: keep it above AC_MAX_AUDIO_SECONDS x expected
                         RTF, otherwise a long but healthy file is killed with
                         504 timeout. 3000 s covers the full 3600 s cap at
                         ~0.8x real time; a slower CPU (or lower AC_THREADS)
                         may need more - or lower AC_MAX_AUDIO_SECONDS.
  AC_BUSY_TIMEOUT_MS     ceiling for callers waiting on the engine's model lock
                         (set in server.json as well).
  AC_ENGINE_READY_SEC    how long the API waits for audio.cpp to answer again
                         after a restart before 503 engine_unavailable. 600 s,
                         matching the supervisor's own restart budget.
  AC_ENGINE_RECYCLE_SEC  idle recycle of the engine process (12 h).
The API answers /health with 200 "degraded" while the engine is being
restarted, so Docker does not recreate the container underneath that restart.

VRAM: one resident model (max_loaded_models=1). Offline loads at start; the
stream entry loads on the first stream request and evicts the offline one. Do
not run a second GPU ASR beside this on an 8 GB card.

Troubleshooting
---------------
"image not found": run scripts\build_image.cmd (needs network for the base image
the first time) or scripts\import_offline.cmd.

"unsatisfied condition: cuda>=12.9" and the container is never created: the host
NVIDIA driver is older than the CUDA 12.9 runtime. See "GPU driver requirement".

API answers on the host but not from another PC:
  1. docker port <container> must show 0.0.0.0:8000 (or the chosen port). If it
     shows 127.0.0.1:<port>, the container was published loopback-only - remove
     it and start it again with scripts\run_container.cmd (BIND=0.0.0.0).
  2. Use the host address the other PC can route to (ipconfig), not localhost.
  3. Firewall on the host: allow TCP 8000 (or the overridden port) if the
     active profile blocks inbound (Windows: New-NetFirewallRule -DisplayName
     "Qwen3 ASR" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow).
  4. VPN clients and "public" Wi-Fi often isolate clients from each other.

Container runs but the API does not answer - collect diagnostics:
  scripts\diag.cmd
Common causes: stale container with old env/mounts, GGUF missing in models\,
or a GPU container started without --gpus all (use scripts\run_container.cmd).

Streaming (SSE): POST /v1/audio/transcriptions/stream
Docs: http://localhost:<port>/docs
