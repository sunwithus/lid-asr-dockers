GigaAM ASR / Shield ASR / audio.cpp 0.9.8-mr3-acemusic (CUDA 12)
================================================================

One common Docker image for two models, two containers:

  base       ghcr.io/0xshug0/audio.cpp:0.9.8-mr3-acemusic-full-cuda12
             (pinned by digest in Dockerfile)
  image      gigaam-audiocpp:upstream
  container  asr-gigaam-v4-audiocpp-upstream         host port 8014
  container  asr-gigaam-multi-v2-audiocpp-upstream   host port 8015

Model-specific settings are passed as env by the run scripts; app code, static
files, VAD and the entrypoint are baked into the image. Models are NOT baked in
- they are mounted from models\ at run time.

Contents
--------
  app\                            Shield ASR API (main.py, gen_config.py, ...)
  static\                         Swagger UI assets
  vad\vad.onnx                    GigaAM VAD for long-form segmentation
  vad\silero_vad_16k.safetensors  streaming VAD used by audio.cpp
  requirements.txt                Shield Python deps (installed into /opt/venv)
  scripts\docker-entrypoint.sh    PID 1: generates server.json, supervises audio.cpp
  scripts\run_v4.cmd              start v4 (GPU)
  scripts\run_v4_cpu.cmd          start v4 (CPU)
  scripts\run_multi_v2.cmd        start multi-v2 (GPU)
  scripts\run_multi_v2_cpu.cmd    start multi-v2 (CPU)
  scripts\run_all.cmd             start both (GPU)
  scripts\smoke_http.cmd          curl /health + test transcription on both ports
  scripts\build.cmd               build (the only build path; official base image)
  scripts\export_image.cmd        docker save -> docker\gigaam-audiocpp.tar
  scripts\import_offline.cmd      docker load from the tar
  scripts\diag.cmd                collect diagnostics
  models\                         GGUF weights (mounted read-only)

Engine layout
-------------
Everything from audio.cpp lives in /app inside the image:

  /app/audiocpp_server            engine binary, supervised by the entrypoint
  /app/model_specs\               family contracts (--model-spec-override)
  /app/server.json                generated at every start by gen_config.py
  /app\*.so                       engine libraries (LD_LIBRARY_PATH)
  /opt/venv                       Python env for the Shield API
  /opt/shield                     app, static, entrypoint, VAD files

GET /health on the Shield port also reports the audio.cpp build version and
git revision of the base image.

Build
-----
  scripts\build.cmd

It pulls the pinned audio.cpp base image (several GB, once) and adds one small
layer: Python venv (fastapi, uvicorn, httpx, numpy, onnxruntime,
python-multipart), app code, static UI and the VAD files. The base is pinned
by tag AND digest (ARG BASE) so the engine build cannot drift silently.

To move to the latest released engine build, build the official image first:
  docker pull ghcr.io/0xshug0/audio.cpp:full-cuda12
then point the build at it:
  set BASE=ghcr.io/0xshug0/audio.cpp:full-cuda12
  scripts\build.cmd
Immutable date tags look like full-cuda12-20261215-43a0bee. The release-pinned
tag is 0.9.8-mr3-acemusic-full-cuda12.

There is no slim/seed path: the image is a normal build on top of the official
one, so `docker run -p` always publishes the port given in the run script and
no desktop.docker.io labels are involved.

App code and the entrypoint are not bind-mounted: after editing anything under
app\ or scripts\, rebuild the image (scripts\build.cmd).

Export / import
---------------
  scripts\export_image.cmd        -> docker\gigaam-audiocpp.tar
  scripts\import_offline.cmd      <- docker\gigaam-audiocpp.tar

The tar contains the whole image (base + Shield layer). On a target host with
the base image already pulled, scripts\build.cmd is faster than a 3+ GB tar.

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

run_v4.cmd and run_multi_v2.cmd read the host driver version first and stop
with instructions instead of that error. Three ways out:

  A (recommended) install NVIDIA driver 575 or newer, then re-run the script.
  B set AC_ALLOW_OLD_DRIVER=1 before the script. The container then runs with
    NVIDIA_DISABLE_REQUIRE=true and uses the forward-compatibility CUDA
    libraries bundled in the image (/usr/local/cuda/compat, user-space driver
    575.57.08). This needs a host driver of 535 or newer and is not a
    combination NVIDIA supports or tests - update the driver when you can.
  C scripts\run_v4_cpu.cmd / scripts\run_multi_v2_cpu.cmd run on CPU with no
    GPU and no driver requirement at all.

NVIDIA_DISABLE_REQUIRE=true is the documented switch that disables every
NVIDIA_REQUIRE_* constraint of an image; the CUDA 12.9 runtime and the engine
binary are unaffected by it.

Run
---
  scripts\run_v4.cmd              -> http://localhost:8014/v1/audio/transcriptions
  scripts\run_multi_v2.cmd        -> http://localhost:8015/v1/audio/transcriptions
  scripts\run_all.cmd             -> both
  scripts\smoke_http.cmd          -> health + a 1 s test transcription of both

Containers bind the host port to 0.0.0.0 by default (Shield API packaging
rule; no authentication is served by the API). To restrict one to loopback,
pass 127.0.0.1 as the first argument:
  scripts\run_v4.cmd 127.0.0.1
The environment variable works too, but it must really reach the process:
  cmd.exe:       set BIND=0.0.0.0  (own line!)  then  scripts\run_v4.cmd
  PowerShell:    $env:BIND="0.0.0.0"; .\scripts\run_v4.cmd
In PowerShell "set BIND=0.0.0.0" is Set-Variable, not an environment variable,
so the script keeps its default. Writing "set BIND=0.0.0.0 && scripts\run_v4.cmd"
on one line puts the space before && into the value; the scripts strip spaces
and quotes from BIND/PORT_N, so that no longer breaks the publish step.
All run_*.cmd scripts default to BIND=0.0.0.0 (GPU and CPU).

After the start, check what was actually published:
  docker port asr-gigaam-v4-audiocpp-upstream      ->  8114/tcp -> 0.0.0.0:8014
  netstat -ano | findstr :8014                     ->  0.0.0.0:8014 LISTENING
Everything else (still 127.0.0.1, wrong host IP, blocked port) is a host or
network problem, not the container: the API listens on 0.0.0.0:8114 inside the
container either way, and -p decides what the host exposes.

Per-model env set by the run scripts
------------------------------------
  v4        AC_MODEL_ID=gigaam-v4
            AC_MODEL_NAME=gigaam-v4-rnnt-f16
            AC_MODEL_PATH=/models/gigaam-v4-rnnt-f16.gguf
            AC_DEFAULT_LANGUAGE=ru
            AC_MODEL_STREAM_ID=gigaam-v4-stream
  multi-v2  AC_MODEL_ID=gigaam-multi-v2
            AC_MODEL_NAME=gigaam-multilingual-v2-rnnt-f16
            AC_MODEL_PATH=/models/gigaam-multilingual-v2-rnnt-f16.gguf
            AC_DEFAULT_LANGUAGE=auto
            AC_MODEL_STREAM_ID=gigaam-multi-v2-stream

Shared defaults baked into the image
------------------------------------
  AC_BACKEND=cuda, AC_HEAD=e2e, AC_LONGFORM=gigaam_vad,
  merge_gap=2.0 pad=0.4 strict_limit=25.0,
  forced_split=max split_context=0.0 neg_threshold=0.30, AC_THREADS=8,
  AC_INFER_TIMEOUT_SEC=90, AC_ENGINE_RECYCLE_SEC=43200,
  AC_STREAM_FUTURE_CONTEXT_MS=640,
  AC_MAX_UPLOAD_MB=512 (request body cap; 0 disables),
  AC_MAX_AUDIO_SECONDS=3600 (duration cap after decode; 0 disables).

AC_QUEUE_TIMEOUT_SEC (default 120) is how long a request may wait for the
single inference slot (AC_MAX_PARALLEL=1) before answering 503 queue_timeout.
The per-engine busy_timeout_ms only applies inside audiocpp_server.

Overrides for a single run, without editing the scripts:
  set AC_MAX_UPLOAD_MB=2048
  set AC_VAD_PAD=0.5
  set BIND=0.0.0.0
  set AC_ALLOW_OLD_DRIVER=1
  scripts\run_multi_v2.cmd
Note that run_*.cmd recreates the container, so env changes apply on the next
start; `docker start` keeps the env a container was created with.

Uploads are written to AC_TMP_DIR (/dev/shm, --shm-size=2g). AC_MAX_UPLOAD_MB
stops one big POST from filling it before the duration check runs. Raise both
the cap and --shm-size together for very long recordings.

Troubleshooting
---------------
Host ports come only from -p in the run script; the image just EXPOSEs 8114.
run_v4.cmd = 8014, run_multi_v2.cmd = 8015. Override if needed:
  set PORT_N=8016 && scripts\run_multi_v2.cmd
Check the actual mapping with: docker port <container>

"image not found": run scripts\build.cmd (needs network for the base image the
first time) or scripts\import_offline.cmd.

"docker start" keeps the port and mounts a container was created with. If the
container was made by an older package (e.g. shows 8016:8114 or mounts a path
from another folder), recreate it instead:
  docker rm -f asr-gigaam-multi-v2-audiocpp-upstream
  scripts\run_multi_v2.cmd

Container runs but API does not answer - collect diagnostics:
  scripts\diag.cmd
Common causes: no NVIDIA driver/GPU in Docker (use *_cpu.cmd), GGUF missing in
models\, stale container with old env/mounts, or a base image that was built
without the backend you ask for (CUDA images need --gpus all).

"unsatisfied condition: cuda>=12.9" in the docker error (the container is
never created): the host NVIDIA driver is older than the CUDA 12.9 runtime in
the image. Update the driver to 575.51.03 or newer, or use
  set AC_ALLOW_OLD_DRIVER=1
as described in "GPU driver requirement" above.

API answers on the host but not from another PC:
  1. docker port <container> - if it says 127.0.0.1:8014, the port is published
     on loopback only. Re-run the script with the bind address (see "Run"); a
     container created earlier keeps its mapping, and `docker start` does not
     change ports or mounts.
  2. Use the host address the other PC can route to. This PC has several
     (192.168.0.181, 192.168.0.191, 192.168.2.191, 10.0.0.191); localhost or
     127.0.0.1 from a phone or another PC means that other device itself.
     ipconfig shows them; the port must not be blocked on the way there.
  3. Firewall on the host: Docker Desktop publishes through its own backend
     process; if the active profile blocks inbound, allow TCP 8014/8015 for it
     (Windows: New-NetFirewallRule -DisplayName "GigaAM ASR" -Direction Inbound
     -Protocol TCP -LocalPort 8014,8015 -Action Allow). A disabled Windows
     Firewall (all profiles Enabled=False) never blocks it.
  4. VPN clients and "public" Wi-Fi often isolate clients from each other.

Streaming (SSE): POST /v1/audio/transcriptions/stream
Docs: http://localhost:<port>/docs
