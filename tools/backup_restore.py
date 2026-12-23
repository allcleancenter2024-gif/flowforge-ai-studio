"""SQLite WAL online backup & verified restore CLI for FlowForge AI Studio."""
import argparse
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any


def _verify_sqlite_integrity(db_path: Path) -> str:
    with sqlite3.connect(str(db_path)) as conn:
        row = conn.execute("PRAGMA integrity_check;").fetchone()
        return str(row[0]) if row else "unknown"


def backup_workspace(root_dir: Path, dest_dir: Path) -> Dict[str, Any]:
    root = Path(root_dir).resolve()
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)

    result: Dict[str, Any] = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "root_dir": str(root),
        "dest_dir": str(dest),
        "db_backed_up": False,
        "db_integrity": None,
        "copied": [],
    }

    db_src = root / "data" / "flowforge.db"
    if db_src.is_file():
        db_dst = dest / "flowforge.db"
        src_conn = sqlite3.connect(str(db_src))
        dst_conn = sqlite3.connect(str(db_dst))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        integrity = _verify_sqlite_integrity(db_dst)
        if integrity != "ok":
            raise RuntimeError(f"Backup SQLite integrity check failed: {integrity}")
        result["db_backed_up"] = True
        result["db_integrity"] = integrity
        result["copied"].append("flowforge.db")

    policy_src = root / "config" / "qc_policy.json"
    if policy_src.is_file():
        shutil.copy2(policy_src, dest / "qc_policy.json")
        result["copied"].append("qc_policy.json")

    for rel in ("outputs/projects", "outputs/reports"):
        src_tree = root / rel
        if src_tree.is_dir():
            dst_tree = dest / rel
            shutil.copytree(src_tree, dst_tree, dirs_exist_ok=True)
            result["copied"].append(rel)

    manifest_path = dest / "backup_manifest.json"
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def restore_workspace(src_dir: Path, root_dir: Path) -> Dict[str, Any]:
    src = Path(src_dir).resolve()
    root = Path(root_dir).resolve()
    if not src.is_dir():
        raise FileNotFoundError(f"Backup directory not found: {src}")

    restored = []
    db_bak = src / "flowforge.db"
    if db_bak.is_file():
        integrity = _verify_sqlite_integrity(db_bak)
        if integrity != "ok":
            raise RuntimeError(f"Refusing to restore corrupt SQLite backup: {integrity}")
        data_dir = root / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            stale = data_dir / f"flowforge.db{suffix}"
            if stale.exists():
                stale.unlink()
        shutil.copy2(db_bak, data_dir / "flowforge.db")
        restored.append("data/flowforge.db")

    policy_bak = src / "qc_policy.json"
    if policy_bak.is_file():
        cfg_dir = root / "config"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(policy_bak, cfg_dir / "qc_policy.json")
        restored.append("config/qc_policy.json")

    for rel in ("outputs/projects", "outputs/reports"):
        bak_tree = src / rel
        if bak_tree.is_dir():
            shutil.copytree(bak_tree, root / rel, dirs_exist_ok=True)
            restored.append(rel)

    return {"src_dir": str(src), "root_dir": str(root), "restored": restored}


def main() -> None:
    parser = argparse.ArgumentParser(description="FlowForge AI Studio backup & restore CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_bak = sub.add_parser("backup", help="Create WAL-safe online backup")
    p_bak.add_argument("--root", default=".", help="Workspace root directory")
    p_bak.add_argument("--dest", required=True, help="Destination backup directory")

    p_res = sub.add_parser("restore", help="Verify and restore from backup")
    p_res.add_argument("--src", required=True, help="Source backup directory")
    p_res.add_argument("--root", default=".", help="Workspace root directory")

    args = parser.parse_args()
    if args.command == "backup":
        out = backup_workspace(Path(args.root), Path(args.dest))
    else:
        out = restore_workspace(Path(args.src), Path(args.root))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
