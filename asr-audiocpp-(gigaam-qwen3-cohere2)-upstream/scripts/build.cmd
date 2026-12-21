@echo off
rem One build entry point for the merged GigaAM + Qwen3 + Cohere audio.cpp image.
rem The base is the official audio.cpp image from ghcr.io, pinned (tag + digest)
rem in the Dockerfile; no local seed image is involved.
rem Optional: set IMAGE=...  set BASE=image:tag[ @sha256:...]
setlocal EnableExtensions
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=asr-audiocpp:upstream"

set "BASE_ARG="
if defined BASE set "BASE_ARG=--build-arg BASE=%BASE%"

echo Building %IMAGE%
if defined BASE echo Base override: %BASE%
set DOCKER_BUILDKIT=1
docker build %BASE_ARG% -f Dockerfile -t "%IMAGE%" .
if errorlevel 1 (
    echo BUILD FAILED - see output above
    exit /b 1
)
echo OK: %IMAGE%
echo Start one of: scripts\run_gigaam_v4.cmd ^(8014^)
echo               scripts\run_gigaam_multi_v2.cmd ^(8015^)
echo               scripts\run_qwen3.cmd ^(8000^)
echo               scripts\run_cohere_asr2.cmd ^(8024^)
echo CPU variants: *_cpu.cmd
