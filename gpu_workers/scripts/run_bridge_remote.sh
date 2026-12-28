#!/usr/bin/env bash
# Launch the M2 session bridge on GPU 1 inside the FlashHead conda env (remote GPU host).
# Defaults are relative to $HOME / the shared data symlink $HOME/data; override via environment.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CODE_DIR="${MUSE_WORKERS_DIR:-$(dirname "$SCRIPT_DIR")}"
DATA_ROOT="${MUSE_DATA_ROOT:-$HOME/data/Muse}"
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES_FLASHHEAD:-1}"
export PYTHONUNBUFFERED=1
export PYTHONUTF8=1
export RUNTIME_DIR="${RUNTIME_DIR:-$DATA_ROOT/runtime}"
export MINICPMO_MODEL_DIR="${MINICPMO_MODEL_DIR:-$DATA_ROOT/models/MiniCPM-o-4_5}"
export SOULX_FLASHHEAD_DIR="${SOULX_FLASHHEAD_DIR:-$DATA_ROOT/models/SoulX-FlashHead}"
export FLASHHEAD_WAV2VEC_DIR="${FLASHHEAD_WAV2VEC_DIR:-$DATA_ROOT/models/wav2vec2-base-960h}"
export FLASHHEAD_CODE_DIR="${FLASHHEAD_CODE_DIR:-$HOME/code/SoulX-FlashHead}"
export OMNI_BASE_URL="${OMNI_BASE_URL:-http://127.0.0.1:18090}"
export BRIDGE_HOST="${BRIDGE_HOST:-127.0.0.1}"
export BRIDGE_PORT="${BRIDGE_PORT:-18091}"
export FLASHHEAD_ENABLE_COMPILE="${FLASHHEAD_ENABLE_COMPILE:-0}"
export FLASHHEAD_ADD_WATERMARK="${FLASHHEAD_ADD_WATERMARK:-1}"
cd "$CODE_DIR"
exec "$HOME/conda-envs/flashhead/bin/python" -m services.session_bridge.main "$@"
