#!/usr/bin/env bash
# Launch llama-omni-server on GPU 0 with the MiniCPM-o 4.5 GGUF bundle (remote GPU host).
set -euo pipefail
DATA_ROOT="${MUSE_DATA_ROOT:-$HOME/data/Muse}"
BUILD_ENV="${MUSE_BUILD_ENV:-$HOME/conda-envs/muse-build}"
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES_OMNI:-0}"
export LD_LIBRARY_PATH="$BUILD_ENV/lib:$BUILD_ENV/targets/x86_64-linux/lib:$HOME/code/llama.cpp-omni/build/bin:${LD_LIBRARY_PATH:-}"
BIN="${LLAMA_OMNI_SERVER_BIN:-$HOME/code/llama.cpp-omni/build/bin/llama-omni-server}"
MODEL="${MINICPMO_GGUF:-$DATA_ROOT/models/MiniCPM-o-4_5/MiniCPM-o-4_5-Q4_K_M.gguf}"
exec "$BIN" --host "${OMNI_SERVER_HOST:-127.0.0.1}" --port "${OMNI_SERVER_PORT:-18090}" \
  --model "$MODEL" --ctx-size "${OMNI_CTX_SIZE:-8192}" -ngl "${OMNI_N_GPU_LAYERS:-99}"
