@echo off
rem Load the common merged image on a target host. Weights are mounted, not in
rem the tar.
setlocal EnableExtensions
cd /d "%~dp0.."
if not defined TAR set "TAR=docker\asr-audiocpp-upstream.tar"
docker load -i "%TAR%"
if errorlevel 1 exit /b 1
if not exist "models\gigaam-v4-rnnt-f16.gguf" (
    echo WARNING: models\gigaam-v4-rnnt-f16.gguf not found - copy GGUF before run_gigaam_v4.cmd
)
if not exist "models\gigaam-multilingual-v2-rnnt-f16.gguf" (
    echo WARNING: models\gigaam-multilingual-v2-rnnt-f16.gguf not found - copy GGUF before run_gigaam_multi_v2.cmd
)
if not exist "models\qwen3-asr-1.7b-f16.gguf" (
    echo WARNING: models\qwen3-asr-1.7b-f16.gguf not found - copy GGUF before run_qwen3.cmd
)
if not exist "models\cohere-transcribe-2.0-bf16.gguf" (
    echo WARNING: models\cohere-transcribe-2.0-bf16.gguf not found - copy GGUF before run_cohere_asr2.cmd
)
if not exist "models\gigaam-v4-rnnt-q8_0.gguf" (
    echo WARNING: models\gigaam-v4-rnnt-q8_0.gguf not found - copy GGUF before run_gigaam_v4_cpu.cmd
)
if not exist "models\gigaam-multilingual-v2-rnnt-q8_0.gguf" (
    echo WARNING: models\gigaam-multilingual-v2-rnnt-q8_0.gguf not found - copy GGUF before run_gigaam_multi_v2_cpu.cmd
)
if not exist "models\qwen3-asr-1.7b-q8_0.gguf" (
    echo WARNING: models\qwen3-asr-1.7b-q8_0.gguf not found - copy GGUF before run_qwen3_cpu.cmd
)
if not exist "models\cohere-transcribe-2.0-q8_0.gguf" (
    echo WARNING: models\cohere-transcribe-2.0-q8_0.gguf not found - copy GGUF before run_cohere_asr2_cpu.cmd
)
echo OK. Start: scripts\run_gigaam_v4.cmd / scripts\run_gigaam_multi_v2.cmd / scripts\run_qwen3.cmd / scripts\run_cohere_asr2.cmd
echo CPU variants: scripts\run_gigaam_v4_cpu.cmd / scripts\run_gigaam_multi_v2_cpu.cmd / scripts\run_qwen3_cpu.cmd / scripts\run_cohere_asr2_cpu.cmd
