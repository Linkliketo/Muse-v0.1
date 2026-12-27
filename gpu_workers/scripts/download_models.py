#!/usr/bin/env python3
"""Muse-v0.1 model weight downloader (manifest driven, resumable, UTF-8 safe).

Reads scripts/download_manifest.json and downloads only the declared files to a
directory outside the git repository (default: D:/Sentiluna/models).

Examples (Windows PowerShell / CMD / Git Bash):
    python scripts/download_models.py --source modelscope --dry-run
    python scripts/download_models.py --source modelscope --check-urls
    python scripts/download_models.py --source modelscope --only omni,flashhead,wav2vec
    python scripts/download_models.py --source hf-mirror --only omni
    python scripts/download_models.py --verify-only
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = SCRIPT_DIR / "download_manifest.json"
DEFAULT_MODELS_ROOT = Path("D:/Sentiluna/models")


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def build_url(source: str, repo: str, revision: str, rel_path: str) -> str:
    rel_path = rel_path.replace("\\", "/")
    if source == "modelscope":
        return f"https://www.modelscope.cn/models/{repo}/resolve/{revision}/{rel_path}"
    if source == "hf-mirror":
        return f"https://hf-mirror.com/{repo}/resolve/{revision}/{rel_path}"
    if source == "hf":
        return f"https://huggingface.co/{repo}/resolve/{revision}/{rel_path}"
    raise ValueError(f"unknown source: {source}")


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f}{unit}"
        value /= 1024
    return f"{value:.1f}TB"


def find_curl() -> str | None:
    return shutil.which("curl")


def run_curl(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def check_url(curl: str, url: str, env: dict[str, str]) -> tuple[int, str]:
    """Range GET 0-0: returns HTTP status and effective content-range/error hint."""
    proc = run_curl(
        [
            curl,
            "-sS",
            "-L",
            "--max-time",
            "40",
            "-r",
            "0-0",
            "-o",
            os.devnull,
            "-w",
            "%{http_code}",
            url,
        ],
        env,
    )
    return proc.returncode, (proc.stdout.strip() or proc.stderr.strip()[:160])


def download_file(curl: str, url: str, dest: Path, expected_size: int, env: dict[str, str]) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    args = [
        curl,
        "-L",
        "--fail",
        "--retry",
        "5",
        "--retry-delay",
        "3",
        "--connect-timeout",
        "30",
        "-C",
        "-",
        "-o",
        str(tmp),
        url,
    ]
    print(f"  downloading: {url}")
    proc = subprocess.run(args, env=env)
    if proc.returncode != 0:
        print(f"  ERROR: curl exited with {proc.returncode}, partial kept at {tmp}")
        return False
    if not tmp.exists():
        if dest.exists():
            tmp = dest
        else:
            print("  ERROR: download finished but no file was written")
            return False
    actual = tmp.stat().st_size
    if expected_size and actual != expected_size:
        print(f"  ERROR: size mismatch for {dest.name}: got {actual}, expected {expected_size}")
        print(f"         partial/complete file kept at {tmp}; try another --source or remove it")
        return False
    if tmp != dest:
        if dest.exists():
            dest.unlink()
        tmp.replace(dest)
    print(f"  OK {dest} ({human_size(actual)})")
    return True


def iter_group_entries(group: dict, include_optional: bool) -> list[dict]:
    entries = list(group.get("files", []))
    if include_optional:
        entries.extend(group.get("optional_files", []))
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description="Download Muse-v0.1 model weights from a manifest.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--models-root", type=Path, default=DEFAULT_MODELS_ROOT)
    parser.add_argument(
        "--source",
        choices=("modelscope", "hf", "hf-mirror"),
        default="modelscope",
        help="download source; modelscope and hf-mirror are preferred inside China",
    )
    parser.add_argument("--only", default="", help="comma separated groups: omni,flashhead,wav2vec")
    parser.add_argument("--with-optional", action="store_true", help="also download optional quant variants (F16/Q8_0)")
    parser.add_argument("--dry-run", action="store_true", help="print the plan without downloading")
    parser.add_argument("--check-urls", action="store_true", help="probe every URL with a 1-byte range request")
    parser.add_argument("--verify-only", action="store_true", help="only verify already downloaded files by size")
    parser.add_argument("--force", action="store_true", help="re-download even if a complete file exists")
    args = parser.parse_args()

    manifest = load_manifest(args.manifest)
    groups = manifest["groups"]
    selected = [g.strip() for g in args.only.split(",") if g.strip()] or list(groups.keys())
    unknown = [g for g in selected if g not in groups]
    if unknown:
        print(f"ERROR: unknown group(s): {', '.join(unknown)}", file=sys.stderr)
        return 2

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    curl = find_curl()
    if not curl and not args.dry_run:
        print("ERROR: curl executable not found in PATH (Windows 10+ ships curl.exe)", file=sys.stderr)
        return 2

    if args.check_urls and not curl:
        print("ERROR: curl executable not found in PATH", file=sys.stderr)
        return 2

    planned_bytes = 0
    downloaded = 0
    skipped = 0
    failed = 0

    for group_name in selected:
        group = groups[group_name]
        source_key = "hf" if args.source == "hf-mirror" else args.source
        src = group["source"][source_key]
        dest_root = args.models_root / group["dest"]
        entries = iter_group_entries(group, args.with_optional)
        print(f"\n[{group_name}] {group.get('description', '')}")
        print(f"  repo={src['repo']} rev={src['revision']} dest={dest_root}")

        for entry in entries:
            rel_path = entry["path"]
            expected = int(entry.get("size", 0))
            dest = dest_root / Path(rel_path)
            url = build_url(args.source, src["repo"], src["revision"], rel_path)
            planned_bytes += expected

            if args.check_urls:
                rc, status = check_url(curl, url, env)
                ok = rc == 0 and status.startswith("2")
                print(f"  {'OK' if ok else 'FAIL'} HTTP {status} {rel_path}")
                if not ok:
                    failed += 1
                continue

            if args.dry_run:
                state = "exists" if dest.exists() else "missing"
                print(f"  {state:7s} {human_size(expected):>9s}  {rel_path}")
                continue

            if dest.exists() and dest.stat().st_size == expected and not args.force:
                skipped += 1
                print(f"  skip (verified) {rel_path}")
                continue

            if args.verify_only:
                actual = dest.stat().st_size if dest.exists() else 0
                failed += 1
                print(f"  MISSING/INCOMPLETE {rel_path} (actual={actual}, expected={expected})")
                continue

            if download_file(curl, url, dest, expected, env):
                downloaded += 1
            else:
                failed += 1

    if args.check_urls:
        print(f"\nURL check done: failed={failed}")
        return 1 if failed else 0

    if args.dry_run:
        print(f"\nDry run total (selected groups, optional={args.with_optional}): {human_size(planned_bytes)} ({planned_bytes} bytes)")
        return 0

    if args.verify_only:
        print(f"\nVerify done: failed={failed}, groups={len(selected)}")
        return 1 if failed else 0

    print(f"\nDone: downloaded={downloaded}, skipped={skipped}, failed={failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
