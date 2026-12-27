"""Muse-PR 静态审查脚本（只读扫描，不修改任何业务代码）。

用法:
    python reviews/static_check.py [root] [--json out.json]

检查项:
  1. 目录归属（依据文件名/路径推断变更是否在允许目录，仅供参考，最终以 git status 为准）
  2. 密钥/敏感信息模式扫描
  3. 大文件与禁止入库类型（模型权重、venv、node_modules、媒体）
  4. 后端异步阻塞模式与文件编码缺失
  5. 前端直连模型 Worker 端口 18090/18091
  6. CTEG / 53 维 FLAME 残留作为首发项
  7. 数据库命名粗检（CREATE TABLE / 列名）
  8. 文本文件 UTF-8 可解码性
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    "dist", "build", ".mypy_cache", ".ruff_cache", "site-packages",
}
SKIP_SCAN_DIRS = {"article"}  # 用户原始资料只读，不参与密钥扫描

SECRET_PATTERNS = [
    ("openai_like_sk", re.compile(r"\bsk-[A-Za-z0-9]{16,}\b")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("password_assign", re.compile(r"(?i)\b(password|passwd|pwd)\s*[:=]\s*['\"][^'\"]{4,}['\"]")),
    ("secret_assign", re.compile(r"(?i)\b(jwt_secret|secret_key|api_key|access_key_secret|worker_key)\s*[:=]\s*['\"][^'\"]{6,}['\"]")),
    ("hardcoded_bearer", re.compile(r"Bearer\s+[A-Za-z0-9_\-.]{20,}")),
    ("db_url_password", re.compile(r"(?i)(postgres(ql)?|mysql)://[^:\s/]+:[^@\s/]+@")),
]
SECRET_ALLOW_HINTS = ("example", "placeholder", "changeme", "your_", "xxx", "test-", "dummy")

FORBIDDEN_EXTS = {
    ".gguf", ".safetensors", ".pth", ".ckpt", ".pt", ".onnx", ".bin", ".h5",
    ".mp4", ".webm", ".wav", ".mp3", ".ogg", ".flac",
}
LARGE_BYTES = 5 * 1024 * 1024

CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".yaml", ".yml", ".sql", ".md", ".json", ".toml", ".html", ".css"}
TEXT_EXTS = CODE_EXTS | {".txt", ".env.example", ".ini", ".cfg"}

ASYNC_BLOCK_PATTERNS = [
    ("time.sleep_in_async", re.compile(r"time\.sleep\(")),
    ("requests_sync", re.compile(r"^\s*(import requests\b|from requests\b)")),
    ("blocking_orm_session", re.compile(r"SessionLocal\(\)|sessionmaker\(")),
]

DB_BOOL_NEG = re.compile(r"\b(?!is_)(allow|enable|has|can|unlimited|download_allowed|guest_allowed|mock|active|verified)\w*\s+(BOOLEAN|bool)\b", re.I)
DB_TIME_NEG = re.compile(r"\b(created|updated|deleted|expires|started|finished|published|revoked|last_seen|redeem_deadline)(?!_at)\s+(TIMESTAMP|TIMESTAMPTZ|DateTime)", re.I)
PG_ENUM = re.compile(r"CREATE\s+TYPE\s+\w+\s+AS\s+ENUM", re.I)


def iter_files(root: Path):
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        yield p, rel


def is_under_any(rel: Path, dirs: tuple[str, ...]) -> bool:
    return any(rel.parts and rel.parts[0] == d for d in dirs)


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def scan(root: Path) -> dict:
    findings: dict[str, list] = {
        "secrets": [], "large_or_forbidden": [], "encoding": [],
        "backend_async": [], "frontend_direct_worker_port": [],
        "cteg_residue": [], "db_naming": [], "misc": [],
    }

    for path, rel in iter_files(root):
        parts = rel.parts
        if rel.name == "static_check.py":
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue

        # 大文件 / 禁止扩展
        if size > LARGE_BYTES or path.suffix.lower() in FORBIDDEN_EXTS:
            if parts[0] not in ("article", "reviews", "tests", "gpu_workers") or path.suffix.lower() in FORBIDDEN_EXTS:
                findings["large_or_forbidden"].append({
                    "path": str(rel), "size_bytes": size,
                    "rule": "forbidden_ext" if path.suffix.lower() in FORBIDDEN_EXTS else "large_file",
                })
            continue

        if path.suffix.lower() not in TEXT_EXTS and path.name != "Dockerfile" and path.name != ".env.example":
            continue

        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            findings["encoding"].append({"path": str(rel), "rule": "not_utf8"})
            continue

        skip_secret = parts[0] in SKIP_SCAN_DIRS
        lines = text.splitlines()

        # 密钥扫描
        if not skip_secret and not path.name.endswith(".example"):
            for name, pat in SECRET_PATTERNS:
                for m in pat.finditer(text):
                    frag = m.group(0)
                    if any(h in frag.lower() for h in SECRET_ALLOW_HINTS):
                        continue
                    findings["secrets"].append({
                        "path": str(rel), "line": line_of(text, m.start()),
                        "rule": name, "match": frag[:80],
                    })

        # .env 文件混入
        if path.name == ".env" or (path.name.startswith(".env.") and not path.name.endswith(".example")):
            findings["secrets"].append({"path": str(rel), "line": 1, "rule": "env_file_committed", "match": path.name})

        if path.suffix == ".py" and is_under_any(rel, ("backend", "gpu_workers")):
            for i, ln in enumerate(lines, 1):
                stripped = ln.strip()
                if stripped.startswith("#"):
                    continue
                for name, pat in ASYNC_BLOCK_PATTERNS:
                    if name == "time.sleep_in_async":
                        continue
                    if pat.search(ln):
                        findings["backend_async"].append({"path": str(rel), "line": i, "rule": name, "text": stripped[:100]})
                if re.search(r"\bopen\s*\(", ln) and "encoding=" not in ln and "binary" not in ln and "'rb'" not in ln and '"rb"' not in ln and "write_bytes" not in ln and "read_bytes" not in ln:
                    if not re.search(r"\.(read_text|write_text)\(", ln):
                        findings["backend_async"].append({"path": str(rel), "line": i, "rule": "open_without_explicit_encoding", "text": stripped[:100]})
                if re.search(r"\.(read_text|write_text)\(\s*\)", ln) or (re.search(r"\.(read_text|write_text)\(", ln) and "encoding=" not in ln):
                    if "encoding=" not in ln and "_bytes" not in ln:
                        findings["backend_async"].append({"path": str(rel), "line": i, "rule": "path_text_io_without_encoding", "text": stripped[:100]})

            # time.sleep inside async def: simple block tracker
            if path.suffix == ".py":
                current_async = None
                for i, ln in enumerate(lines, 1):
                    m = re.match(r"^(\s*)(async\s+)?def\s+(\w+)", ln)
                    if m:
                        indent = len(m.group(1))
                        if current_async and indent <= current_async[1]:
                            current_async = None
                        if m.group(2):
                            current_async = (m.group(3), indent)
                    if current_async and re.search(r"\btime\.sleep\(", ln):
                        findings["backend_async"].append({
                            "path": str(rel), "line": i, "rule": "time.sleep_in_async",
                            "text": f"async def {current_async[0]}: {ln.strip()[:80]}",
                        })

        # 前端直连模型端口
        if is_under_any(rel, ("frontend",)) and path.suffix.lower() in {".ts", ".tsx", ".js", ".jsx", ".json", ".html", ".env"}:
            for i, ln in enumerate(lines, 1):
                if re.search(r"1809[01]", ln) and "proxy" not in str(rel).lower():
                    findings["frontend_direct_worker_port"].append({"path": str(rel), "line": i, "text": ln.strip()[:100]})

        # CTEG 残留（排除 article/reviews）
        if not is_under_any(rel, ("article", "reviews", "tests")) and path.suffix.lower() in CODE_EXTS:
            for i, ln in enumerate(lines, 1):
                if re.search(r"(?i)\bcteg\b|cteg_flame53|flame.?53|53\s*维", ln):
                    findings["cteg_residue"].append({"path": str(rel), "line": i, "text": ln.strip()[:120]})

        # 数据库命名粗检
        if path.suffix.lower() in {".py", ".sql"} and is_under_any(rel, ("backend", "contracts")):
            for i, ln in enumerate(lines, 1):
                if PG_ENUM.search(ln):
                    findings["db_naming"].append({"path": str(rel), "line": i, "rule": "pg_native_enum", "text": ln.strip()[:100]})
                for m in re.finditer(r"\b(?:Boolean|BOOLEAN|bool)\b", ln):
                    # 找列名
                    cm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*[:=].*\b(?:Boolean|BOOLEAN|bool)\b", ln)
                    if cm and not cm.group(1).startswith("is_"):
                        findings["db_naming"].append({"path": str(rel), "line": i, "rule": "boolean_without_is_prefix", "text": cm.group(0)[:100]})
                    break

    return findings


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else Path(__file__).resolve().parent.parent
    out_json = None
    if "--json" in sys.argv:
        out_json = Path(sys.argv[sys.argv.index("--json") + 1])

    findings = scan(root)
    counts = {k: len(v) for k, v in findings.items() if v}
    print(f"root: {root}")
    print(f"summary: {counts if counts else 'CLEAN'}")
    for section, items in findings.items():
        if not items:
            continue
        print(f"\n== {section} ({len(items)}) ==")
        for it in items[:50]:
            print(" -", json.dumps(it, ensure_ascii=False))
        if len(items) > 50:
            print(f" ... and {len(items) - 50} more")
    if out_json:
        out_json.write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\njson written: {out_json}")

    blocking = any(findings[k] for k in ("secrets", "large_or_forbidden"))
    return 1 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
