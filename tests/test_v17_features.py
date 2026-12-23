"""v1.7 feature tests: Whisper model selection, backup/restore CLI, cleanup CLI, and optimization checks."""
import os
import sqlite3
import sys
from pathlib import Path


def test_whisper_model_size_validation(client, monkeypatch):
    from app import worker_media

    assert worker_media.resolve_whisper_model("tiny") == "tiny"
    assert worker_media.resolve_whisper_model("BASE") == "base"
    assert worker_media.resolve_whisper_model("small") == "small"

    monkeypatch.setenv("WHISPER_MODEL_SIZE", "base")
    assert worker_media.resolve_whisper_model(None) == "base"

    pid = client.post("/api/projects", json={"title": "STT model test", "script": "hello"}).json()["project_id"]
    bad = client.post(f"/api/projects/{pid}/transcribe?model_size=large-v99")
    assert bad.status_code == 400
    assert "Unsupported Whisper model_size" in bad.json()["detail"]


def test_backup_restore_cli_roundtrip(tmp_path):
    tools_dir = str(Path(__file__).resolve().parents[1] / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import backup_restore

    workspace = tmp_path / "ws"
    (workspace / "data").mkdir(parents=True)
    (workspace / "config").mkdir(parents=True)
    (workspace / "outputs" / "projects" / "p1").mkdir(parents=True)

    db_file = workspace / "data" / "flowforge.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, status TEXT)")
        conn.execute("INSERT INTO jobs VALUES ('job_1', 'completed')")
        conn.commit()
    (workspace / "config" / "qc_policy.json").write_text('{"target_lufs": -14.0}\n', encoding="utf-8")
    (workspace / "outputs" / "projects" / "p1" / "meta.json").write_text('{"id": "p1"}\n', encoding="utf-8")

    bak_dir = tmp_path / "backup"
    bak_info = backup_restore.backup_workspace(workspace, bak_dir)
    assert bak_info["db_backed_up"] is True
    assert bak_info["db_integrity"] == "ok"
    assert (bak_dir / "backup_manifest.json").exists()

    restored_ws = tmp_path / "restored_ws"
    res_info = backup_restore.restore_workspace(bak_dir, restored_ws)
    assert "data/flowforge.db" in res_info["restored"]
    assert (restored_ws / "config" / "qc_policy.json").exists()
    with sqlite3.connect(str(restored_ws / "data" / "flowforge.db")) as conn:
        row = conn.execute("SELECT id, status FROM jobs").fetchone()
        assert row == ("job_1", "completed")


def test_cleanup_outputs_dry_run_and_apply(tmp_path):
    tools_dir = str(Path(__file__).resolve().parents[1] / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import cleanup_outputs

    ws = tmp_path / "ws"
    (ws / "outputs").mkdir(parents=True)
    (ws / "data" / "locks").mkdir(parents=True)
    old_tmp = ws / "outputs" / "stale.tmp"
    old_lock = ws / "data" / "locks" / "project_old.lock"
    keep_mp4 = ws / "outputs" / "keep.mp4"
    for p in (old_tmp, old_lock, keep_mp4):
        p.write_bytes(b"1234")
        os.utime(p, (1000000, 1000000))

    dry = cleanup_outputs.cleanup_workspace(ws, days=1, apply=False)
    assert dry["mode"] == "dry_run"
    assert dry["candidate_count"] == 2
    assert dry["deleted_count"] == 0
    assert old_tmp.exists() and old_lock.exists() and keep_mp4.exists()

    applied = cleanup_outputs.cleanup_workspace(ws, days=1, apply=True)
    assert applied["mode"] == "apply"
    assert applied["deleted_count"] == 2
    assert not old_tmp.exists() and not old_lock.exists()
    assert keep_mp4.exists()


def test_v17_sqlite_query_plan_uses_composite_index(client):
    from sqlalchemy import text
    from app import db as db_mod
    from app.version import VERSION

    assert client.get("/health").json()["version"] == VERSION == "1.7.0"
    with db_mod.engine.connect() as conn:
        plan_rows = conn.execute(
            text("EXPLAIN QUERY PLAN SELECT id FROM jobs WHERE status = 'queued' AND render_resolution IS NOT NULL ORDER BY updated_at")
        ).fetchall()
    plan_text = " ".join(str(r) for r in plan_rows)
    assert "idx_jobs_queue_claim" in plan_text
