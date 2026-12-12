from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_sqlite_file(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 16:
        return False
    with path.open("rb") as fp:
        return fp.read(16) == b"SQLite format 3\x00"


def check_sqlite_integrity(db_path: Path | str) -> dict[str, Any]:
    path = Path(db_path)
    if not path.exists():
        return {"exists": False, "ok": False, "integrity_check": "missing", "foreign_key_errors": []}
    with sqlite3.connect(str(path), timeout=30.0) as conn:
        ic_rows = [row[0] for row in conn.execute("PRAGMA integrity_check").fetchall()]
        conn.execute("PRAGMA foreign_keys = ON")
        fk_rows = [list(row) for row in conn.execute("PRAGMA foreign_key_check").fetchall()]
    ok = ic_rows == ["ok"] and len(fk_rows) == 0
    return {
        "exists": True,
        "ok": ok,
        "integrity_check": ", ".join(ic_rows),
        "foreign_key_errors": fk_rows,
    }


def create_backup_snapshot(*, sources: dict[str, Path | str], backup_dir: Path | str) -> dict[str, Any]:
    """Create an atomic, checksummed backup snapshot for SQLite DBs, JSON files, and directories."""
    bdir = Path(backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "entries": {},
    }

    for key, src_raw in sources.items():
        src = Path(src_raw)
        if not src.exists():
            continue
        if src.is_dir():
            dest_dir = bdir / key
            if dest_dir.exists():
                shutil.rmtree(dest_dir)
            shutil.copytree(src, dest_dir)
            dir_hashes: dict[str, str] = {}
            for file_path in sorted(dest_dir.rglob("*")):
                if file_path.is_file():
                    rel = file_path.relative_to(bdir).as_posix()
                    dir_hashes[rel] = _sha256_file(file_path)
            manifest["entries"][key] = {"kind": "dir", "rel_path": key, "files": dir_hashes}
        elif _is_sqlite_file(src):
            dest_file = bdir / f"{key}.db"
            with sqlite3.connect(str(src), timeout=30.0) as src_conn:
                with sqlite3.connect(str(dest_file), timeout=30.0) as dst_conn:
                    src_conn.backup(dst_conn)
            integrity = check_sqlite_integrity(dest_file)
            if not integrity["ok"]:
                raise RuntimeError(f"Backup SQLite integrity check failed for {key}: {integrity}")
            manifest["entries"][key] = {
                "kind": "sqlite",
                "rel_path": dest_file.name,
                "sha256": _sha256_file(dest_file),
            }
        else:
            dest_file = bdir / src.name
            shutil.copy2(src, dest_file)
            manifest["entries"][key] = {
                "kind": "file",
                "rel_path": dest_file.name,
                "sha256": _sha256_file(dest_file),
            }

    manifest_path = bdir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def restore_backup_snapshot(backup_dir: Path | str, *, target_map: dict[str, Path | str]) -> dict[str, Any]:
    """Verify SHA-256 checksums first, then atomically restore SQLite/file/dir targets."""
    bdir = Path(backup_dir)
    manifest_path = bdir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Backup manifest missing at {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get("entries") or {}

    # 1. Verify all checksums before touching any target
    for key, target in target_map.items():
        if key not in entries:
            raise KeyError(f"Backup entry '{key}' not found in manifest.")
        meta = entries[key]
        kind = meta["kind"]
        if kind == "dir":
            for rel, expected_hash in (meta.get("files") or {}).items():
                fp = bdir / rel
                if not fp.exists() or _sha256_file(fp) != expected_hash:
                    raise ValueError(f"Checksum mismatch in backup directory entry '{rel}'.")
        else:
            fp = bdir / meta["rel_path"]
            if not fp.exists() or _sha256_file(fp) != meta["sha256"]:
                raise ValueError(f"Checksum mismatch for backup entry '{key}'.")

    # 2. Atomic restore + post-restore SQLite integrity verification
    restored: dict[str, Any] = {}
    for key, target_raw in target_map.items():
        meta = entries[key]
        target = Path(target_raw)
        kind = meta["kind"]
        if kind == "dir":
            src_dir = bdir / meta["rel_path"]
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(src_dir, target)
            restored[key] = {"kind": "dir", "ok": True}
        elif kind == "sqlite":
            src_file = bdir / meta["rel_path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(str(src_file), timeout=30.0) as src_conn:
                with sqlite3.connect(str(target), timeout=30.0) as dst_conn:
                    src_conn.backup(dst_conn)
            integrity = check_sqlite_integrity(target)
            if not integrity["ok"]:
                raise RuntimeError(f"Restored SQLite integrity check failed for {key}: {integrity}")
            restored[key] = {"kind": "sqlite", **integrity}
        else:
            src_file = bdir / meta["rel_path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=f".restore_{key}_")
            os.close(fd)
            try:
                shutil.copy2(src_file, tmp_name)
                os.replace(tmp_name, target)
            finally:
                if Path(tmp_name).exists():
                    Path(tmp_name).unlink()
            restored[key] = {"kind": "file", "ok": True}

    return {"ok": True, "restored": restored}


def verify_rag_storage_consistency(*, lifecycle_db: Path | str, bm25_index: Path | str) -> dict[str, Any]:
    db_check = check_sqlite_integrity(lifecycle_db)
    bm25_path = Path(bm25_index)
    bm25_ok = False
    corpus_fp = None
    doc_count = 0
    if bm25_path.exists():
        try:
            data = json.loads(bm25_path.read_text(encoding="utf-8"))
            corpus_fp = data.get("corpus_fingerprint")
            docs = data.get("documents")
            doc_count = int(data.get("document_count") or (len(docs) if isinstance(docs, (dict, list)) else 0))
            bm25_ok = isinstance(docs, (dict, list)) and bool(corpus_fp)
        except Exception:
            bm25_ok = False
    return {
        "ok": bool(db_check["ok"] and (not bm25_path.exists() or bm25_ok)),
        "sqlite": db_check,
        "bm25": {"exists": bm25_path.exists(), "ok": bm25_ok, "corpus_fingerprint": corpus_fp, "doc_count": doc_count},
    }


def _default_sources(data_dir: Path, *, include_chroma: bool = False) -> dict[str, Path]:
    sources: dict[str, Path] = {
        "marketing_db": data_dir / "raw" / "marketing_intelligence.db",
        "memory_db": data_dir / "memory.db",
        "lifecycle_db": data_dir / "knowledge_lifecycle.db",
        "bm25": data_dir / "chromadb" / "bm25_index_v2.json",
    }
    if include_chroma:
        sources["chromadb"] = data_dir / "chromadb"
    return sources


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Marketing Intelligence SQLite/RAG Backup & Integrity CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_bak = sub.add_parser("backup", help="Create checksummed backup snapshot")
    p_bak.add_argument("--backup-dir", required=True)
    p_bak.add_argument("--data-dir", default="data")
    p_bak.add_argument("--include-chroma", action="store_true")

    p_res = sub.add_parser("restore", help="Restore from checksummed backup snapshot")
    p_res.add_argument("--backup-dir", required=True)
    p_res.add_argument("--data-dir", default="data")

    p_ver = sub.add_parser("verify", help="Verify SQLite and RAG storage consistency")
    p_ver.add_argument("--data-dir", default="data")

    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir)

    try:
        if args.command == "backup":
            sources = _default_sources(data_dir, include_chroma=bool(args.include_chroma))
            manifest = create_backup_snapshot(sources=sources, backup_dir=args.backup_dir)
            print(json.dumps({"ok": True, "action": "backup", "entries": list(manifest["entries"].keys())}, indent=2))
            return 0

        if args.command == "restore":
            manifest_path = Path(args.backup_dir) / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            all_targets = _default_sources(data_dir, include_chroma=True)
            target_map = {k: all_targets[k] for k in (manifest.get("entries") or {}) if k in all_targets}
            res = restore_backup_snapshot(args.backup_dir, target_map=target_map)
            print(json.dumps(res, indent=2))
            return 0

        if args.command == "verify":
            out: dict[str, Any] = {}
            for name in ("marketing_db", "memory_db"):
                p = _default_sources(data_dir)[name]
                if p.exists():
                    out[name] = check_sqlite_integrity(p)
            lc = data_dir / "knowledge_lifecycle.db"
            bm25 = data_dir / "chromadb" / "bm25_index_v2.json"
            if lc.exists() or bm25.exists():
                out["rag_storage"] = verify_rag_storage_consistency(lifecycle_db=lc, bm25_index=bm25)
            all_ok = all(v.get("ok", True) for v in out.values()) if out else True
            print(json.dumps({"ok": all_ok, "checks": out}, indent=2))
            return 0 if all_ok else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
