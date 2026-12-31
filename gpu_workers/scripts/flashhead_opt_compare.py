#!/usr/bin/env python3
"""Standalone FlashHead slice optimization/quality comparison (run on node-3 flashhead env, GPU1)."""
from __future__ import annotations

import argparse
import json
import sys
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.session_bridge.flashhead_engine import FlashHeadEngine, FlashHeadSettings  # noqa: E402


def set_timesteps(engine: FlashHeadEngine, steps: int) -> None:
    import torch
    p = engine.pipeline
    if steps == 2:
        ts = [1000.0, 500.0]
    elif steps == 4:
        ts = [1000.0, 750.0, 500.0, 250.0]
    else:
        ts = list(np.linspace(1000.0, 1.0, steps, dtype=np.float32))
    ts.append(0.0)
    # replicate timestep_transform(shift=5,num_timesteps=1000)
    out = []
    for t in ts:
        x = torch.tensor([float(t)], device=p.device)
        x = x / p.num_timesteps
        x = 5.0 * x / (1.0 + (5.0 - 1.0) * x)
        x = x * p.num_timesteps
        out.append(x)
    p.timesteps = out


def run_variant(engine: FlashHeadEngine, slices: list[np.ndarray], *, fast: bool, steps: int, embed_bf16: bool, cudnn: bool, label: str):
    import torch
    engine.settings.fast_path = fast
    engine.settings.embed_bf16 = embed_bf16
    torch.backends.cudnn.benchmark = cudnn
    torch.backends.cuda.matmul.allow_tf32 = cudnn
    set_timesteps(engine, steps)
    engine.start_generation(engine.current_session_id)
    times = []
    stages = []
    frames = []
    for sl in slices:
        t0 = time.perf_counter()
        f, st = engine.generate_slice(sl)
        times.append(round((time.perf_counter() - t0) * 1000.0, 1))
        stages.append(st)
        frames.append(f)
    return {"label": label, "times": times, "median": float(np.median(times)), "stages": stages, "frames": frames}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--portrait", default=str(Path.home() / "data" / "Muse" / "testdata" / "portrait.png"))
    ap.add_argument("--audio", default="")
    ap.add_argument("--slices", type=int, default=3)
    ap.add_argument("--json-out", default="")
    args = ap.parse_args()
    import torch
    print("cuda", torch.cuda.is_available(), "free/total MB", [round(x / 1024**2, 1) for x in torch.cuda.mem_get_info()], flush=True)
    settings = FlashHeadSettings(
        code_dir=Path.home() / "code" / "SoulX-FlashHead",
        ckpt_dir=Path.home() / "data" / "Muse" / "models" / "SoulX-FlashHead",
        wav2vec_dir=Path.home() / "data" / "Muse" / "models" / "wav2vec2-base-960h",
        runtime_dir=Path.home() / "data" / "Muse" / "runtime",
        fast_path=True, cudnn_benchmark=True, sampling_steps=4,
    )
    engine = FlashHeadEngine(settings)
    # avoid mediapipe issues same as bridge
    engine._install_mediapipe_stub_if_missing()
    t0 = time.perf_counter()
    engine.load()
    print("load_ms", int((time.perf_counter() - t0) * 1000), flush=True)
    # audio slices: use a real TTS-like speech wav (first N*15360 samples)
    audio_path = Path(args.audio) if args.audio else (Path.home() / "data" / "Muse" / "testdata" / "ref_8s.wav")
    from services.session_bridge.audio_utils import read_wav_s16, resample_pcm16
    sr, pcm = read_wav_s16(audio_path)
    if sr != 16000:
        pcm = resample_pcm16(pcm, sr, 16000)
    need = args.slices * 15360
    if len(pcm) < need:
        pcm = np.concatenate([pcm, np.zeros(need - len(pcm), dtype=np.int16)])
    slices = [pcm[i * 15360 : (i + 1) * 15360] for i in range(args.slices)]
    engine.prepare_session("compare", Path(args.portrait), cache_key="compare")
    # warm GPU
    engine.start_generation("compare")
    engine.generate_slice(slices[0])
    variants = []
    baseline = run_variant(engine, slices, fast=False, steps=4, embed_bf16=False, cudnn=False, label="baseline_orig_4step")
    variants.append({k: v for k, v in baseline.items() if k != "frames"})
    fast4 = run_variant(engine, slices, fast=True, steps=4, embed_bf16=False, cudnn=True, label="fast_4step")
    variants.append({k: v for k, v in fast4.items() if k != "frames"})
    fast4_nc = run_variant(engine, slices, fast=True, steps=4, embed_bf16=False, cudnn=False, label="fast_4step_nocudnn")
    variants.append({k: v for k, v in fast4_nc.items() if k != "frames"})
    fast4_e = run_variant(engine, slices, fast=True, steps=4, embed_bf16=True, cudnn=True, label="fast_4step_embed_bf16")
    variants.append({k: v for k, v in fast4_e.items() if k != "frames"})
    fast3 = run_variant(engine, slices, fast=True, steps=3, embed_bf16=False, cudnn=True, label="fast_3step")
    variants.append({k: v for k, v in fast3.items() if k != "frames"})
    # diffs vs baseline
    for var in [fast4, fast4_nc, fast4_e, fast3]:
        diffs = []
        for i, (a, b) in enumerate(zip(baseline["frames"], var["frames"])):
            d = np.abs(a.astype(np.int16) - b.astype(np.int16))
            diffs.append({"slice": i, "mean_abs": round(float(d.mean()), 3), "max_abs": int(d.max()), "pct_gt8": round(float((d > 8).mean() * 100), 2)})
        for v in variants:
            if v["label"] == var["label"]:
                v["diff_vs_baseline"] = diffs
    out = {"variants": variants}
    print(json.dumps(out, ensure_ascii=False, indent=2)[:6000])
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
