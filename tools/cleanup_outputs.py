"""Safe disk cleanup CLI for stale temporary files and orphaned lock files."""
import argparse
import json
import time
from pathlib import Path
from typing import Dict, Any, List


def cleanup_workspace(root_dir: Path, days: int = 30, apply: bool = False) -> Dict[str, Any]:
    root = Path(root_dir).resolve()
    cutoff = time.time() - max(0, int(days)) * 86400
    candidates: List[Dict[str, Any]] = []
    deleted: List[str] = []

    scan_targets = [
        (root / "outputs", (".tmp",)),
        (root / "config", (".tmp",)),
        (root / "data" / "locks", (".lock",)),
    ]

    for base_dir, suffixes in scan_targets:
        if not base_dir.is_dir():
            continue
        for item in base_dir.rglob("*"):
            if not item.is_file():
                continue
            if item.suffix.lower() not in suffixes:
                continue
            try:
                st = item.stat()
            except OSError:
                continue
            if st.st_mtime <= cutoff:
                candidates.append({"path": str(item), "size_bytes": st.st_size})
                if apply:
                    try:
                        item.unlink()
                        deleted.append(str(item))
                    except OSError:
                        pass

    return {
        "root_dir": str(root),
        "days": days,
        "mode": "apply" if apply else "dry_run",
        "candidate_count": len(candidates),
        "deleted_count": len(deleted),
        "total_bytes": sum(c["size_bytes"] for c in candidates),
        "candidates": candidates,
        "deleted": deleted,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean up stale temporary and lock files (dry-run by default)")
    parser.add_argument("--root", default=".", help="Workspace root directory")
    parser.add_argument("--days", type=int, default=30, help="Age threshold in days (default: 30)")
    parser.add_argument("--apply", action="store_true", help="Actually delete files (omit for dry-run)")
    args = parser.parse_args()
    report = cleanup_workspace(Path(args.root), days=args.days, apply=args.apply)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
