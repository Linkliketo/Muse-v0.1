#!/usr/bin/env python3
"""Parallel range downloader for muse model manifest (resume from .part, multi-connection)."""
from __future__ import annotations
import argparse, concurrent.futures, json, os, shutil, subprocess, sys, time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from download_models import load_manifest, build_url, human_size  # type: ignore

def curl_range(url: str, start: int, end: int, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    expected = end - start + 1
    if out.exists() and out.stat().st_size == expected:
        return
    cmd = ["curl", "--ssl-no-revoke", "-sSL", "--fail", "--retry", "4", "--retry-delay", "2", "--connect-timeout", "20", "-r", f"{start}-{end}", "-o", str(out), url]
    tmp = out.with_name(out.name + f".{os.getpid()}.{int(time.time()*1000)}.tmp")
    cmd[cmd.index(str(out))] = str(tmp)
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not tmp.exists() or tmp.stat().st_size != expected:
        raise RuntimeError(f"range {start}-{end} failed rc={proc.returncode}: {proc.stderr[:200]}")
    tmp.replace(out)

def download_one(url: str, dest: Path, expected: int, chunk_size: int, workers: int) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size == expected:
        print(f"SKIP {dest} ({human_size(expected)})", flush=True); return
    part = dest.with_suffix(dest.suffix + ".part")
    prefix = part.stat().st_size if part.exists() else 0
    if prefix > expected:
        part.unlink(); prefix = 0
    if prefix == expected:
        if dest.exists(): dest.unlink()
        part.replace(dest); print(f"DONE(prefix) {dest}", flush=True); return
    chunk_dir = dest.parent / (dest.name + ".chunks")
    chunk_dir.mkdir(parents=True, exist_ok=True)
    chunks = []
    pos = prefix
    idx = 0
    while pos < expected:
        end = min(expected - 1, pos + chunk_size - 1)
        chunks.append((idx, pos, end))
        pos = end + 1; idx += 1
    print(f"DL {dest.name}: prefix={human_size(prefix)} remaining={human_size(expected-prefix)} chunks={len(chunks)} workers={workers}", flush=True)
    t0 = time.time(); done_bytes = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {}
        for i, s, e in chunks:
            futs[ex.submit(curl_range, url, s, e, chunk_dir / f"part_{i:04d}")] = (i, s, e)
        for fut in concurrent.futures.as_completed(futs):
            i, s, e = futs[fut]
            fut.result()
            done_bytes += e - s + 1
            sp = done_bytes / max(0.1, time.time() - t0)
            print(f"  {dest.name} {done_bytes}/{expected-prefix} ({human_size(int(sp))}/s)", flush=True)
    out_tmp = dest.with_suffix(dest.suffix + ".assembling")
    with out_tmp.open("wb") as w:
        if prefix and part.exists():
            with part.open("rb") as r:
                shutil.copyfileobj(r, w, length=8 * 1024 * 1024)
        for i, s, e in chunks:
            with (chunk_dir / f"part_{i:04d}").open("rb") as r:
                shutil.copyfileobj(r, w, length=8 * 1024 * 1024)
    if out_tmp.stat().st_size != expected:
        raise RuntimeError(f"assembled size mismatch {out_tmp.stat().st_size} != {expected}")
    if dest.exists(): dest.unlink()
    out_tmp.replace(dest)
    if part.exists(): part.unlink()
    shutil.rmtree(chunk_dir, ignore_errors=True)
    print(f"DONE {dest} ({human_size(expected)}) in {time.time()-t0:.1f}s", flush=True)

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models-root", type=Path, default=Path("D:/Sentiluna/models"))
    ap.add_argument("--source", default="modelscope")
    ap.add_argument("--only", default="omni,flashhead")
    ap.add_argument("--chunk-mb", type=int, default=64)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    manifest = load_manifest()
    groups = args.only.split(",")
    for g in groups:
        grp = manifest["groups"][g]
        src_key = "hf" if args.source == "hf-mirror" else args.source
        src = grp["source"][src_key]
        dest_root = args.models_root / grp["dest"]
        for entry in grp["files"]:
            rel = entry["path"]
            size = int(entry["size"])
            dest = dest_root / rel
            if rel.startswith("vision/") and os.environ.get("MUSE_SKIP_VISION", "1") == "1":
                print(f"SKIP_VISION {dest} (audio-only media_type=1; server needs zero-byte placeholder)", flush=True); continue
            if dest.exists() and dest.stat().st_size == size:
                print(f"SKIP {dest}", flush=True); continue
            url = build_url(args.source, src["repo"], src["revision"], rel)
            download_one(url, dest, size, args.chunk_mb * 1024 * 1024, args.workers)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
