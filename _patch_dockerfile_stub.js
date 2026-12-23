const fs = require('fs');
const p = 'D:/_Install/asr-whisper-cpp-install/Dockerfile';
let s = fs.readFileSync(p, 'utf8');

const oldEnv = '    LD_LIBRARY_PATH=/opt/shield/cuda:/usr/local/nvidia/lib64:/usr/local/nvidia/lib \\\n';
const newEnv = '    LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu:/usr/local/nvidia/lib64:/usr/local/nvidia/lib:/opt/shield/cuda:/opt/shield/cuda-stubs \\\n';
if (!s.includes(oldEnv)) { console.error('ENV line not found'); process.exit(1); }
s = s.replace(oldEnv, newEnv);

const anchor = 'COPY --from=builder /usr/lib/x86_64-linux-gnu/libnccl.so* /opt/shield/cuda/\n';
const add = anchor +
'# Stub libcuda.so.1 for CPU-only containers (started without --gpus): dlopen succeeds,\n' +
'# driver calls fail and ggml falls back to the CPU backend. Kept LAST in LD_LIBRARY_PATH\n' +
'# so the real driver lib (injected by nvidia-container-runtime) wins with --gpus all.\n' +
'COPY --from=builder /usr/local/cuda/lib64/stubs/libcuda.so /opt/shield/cuda-stubs/libcuda.so.1\n';
if (!s.includes(anchor)) { console.error('anchor not found'); process.exit(1); }
s = s.replace(anchor, add);

fs.writeFileSync(p, s);
console.log('patched OK');
