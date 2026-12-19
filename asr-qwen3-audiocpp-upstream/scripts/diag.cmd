@echo off
rem Collect everything needed to explain "container runs but does not work".
rem Run on the problem PC and send the output.
setlocal EnableExtensions
cd /d "%~dp0.."
if not defined IMAGE set "IMAGE=qwen3-asr-audiocpp:upstream"
if not defined PORT_GPU set "PORT_GPU=8000"
if not defined PORT_CPU set "PORT_CPU=8000"
echo === docker ===
docker version --format "client {{.Client.Version}} / server {{.Server.Version}}" 2>&1
echo === image ===
docker image inspect %IMAGE% --format "{{.Id}} {{.Created}} {{.Size}}" 2>&1
echo === nvidia-smi (host) ===
where nvidia-smi >nul 2>nul && nvidia-smi -L 2>&1 || echo nvidia-smi not found on host
for /f "tokens=1 delims=." %%V in ('nvidia-smi --query-gpu^=driver_version --format^=csv^,noheader 2^>nul') do echo driver version: %%V.x  ^(CUDA 12.9 image needs 575.51.03 or newer^)
echo === gpu passthrough (docker) ===
docker run --rm --gpus all --entrypoint /bin/true %IMAGE% 2>&1 | findstr /i /c:"requirement error" /c:"cuda>=" || echo gpu hook OK
echo === models ===
dir /b models\*.gguf 2>&1
echo === containers ===
docker ps -a --filter name=asr-qwen3 --format "{{.Names}} | {{.Image}} | {{.Status}} | {{.Ports}}" 2>&1
for %%C in (asr-qwen3-audiocpp-upstream asr-qwen3-audiocpp-upstream-cpu) do (
    echo.
    echo === %%C ===
    docker inspect %%C --format "image={{.Config.Image}} id={{.Image}}" 2>&1
    docker inspect %%C --format "entry={{.Path}} args={{.Args}} ports={{json .HostConfig.PortBindings}} gpu={{json .HostConfig.DeviceRequests}}" 2>&1
    docker inspect %%C --format "{{range .Config.Env}}{{println .}}{{end}}" 2>&1 | findstr /b "AC_ PORT="
    echo --- server.json (engine config) ---
    docker exec %%C sh -c "cat /tmp/audiocpp_server.json 2>/dev/null | head -60" 2>&1
    echo --- logs ---
    docker logs --tail 60 %%C 2>&1
    echo --- health inside container ---
    docker exec %%C sh -c "curl -s -m 5 http://127.0.0.1:$PORT/health" 2>&1
    echo.
    echo --- published ---
    docker port %%C 2>&1
    for /f %%P in ('docker inspect %%C --format "{{range .NetworkSettings.Ports}}{{range .}}{{.HostPort}} {{end}}{{end}}" 2^>nul') do (
        echo --- health from host on %%P ---
        curl.exe -s -m 5 http://127.0.0.1:%%P/health
        echo.
    )
)
echo === health from host ===
curl.exe -s -m 5 http://127.0.0.1:%PORT_GPU%/health
echo.
curl.exe -s -m 5 http://127.0.0.1:%PORT_CPU%/health
echo.
