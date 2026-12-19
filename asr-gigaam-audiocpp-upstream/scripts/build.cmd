@echo off
rem One build entry point. The base is the official audio.cpp image from
rem ghcr.io, pinned (tag + digest) in the Dockerfile; no local seed image is
rem involved.
rem Optional: set IMAGE=...  set BASE=image:tag[ @sha256:...]
setlocal EnableExtensions
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=gigaam-audiocpp:upstream"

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
echo Start: scripts\run_v4.cmd and/or scripts\run_multi_v2.cmd
