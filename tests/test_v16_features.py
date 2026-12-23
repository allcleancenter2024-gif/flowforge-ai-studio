"""v1.6 feature tests: QC policy presets API/persistence and multi-worker concurrency."""
import json
import threading
import time


def test_qc_policy_presets_and_update_api(client, tmp_path, monkeypatch):
    from app import qc_measurements

    policy_file = tmp_path / "qc_policy.json"
    monkeypatch.setenv("QC_POLICY_PATH", str(policy_file))
    qc_measurements.get_active_policy_info(str(policy_file))

    res = client.get("/api/qc/presets")
    assert res.status_code == 200
    body = res.json()
    preset_ids = {p["id"] for p in body["presets"]}
    assert {"default", "youtube_vlog", "lecture_slides", "shorts_podcast"} <= preset_ids
    assert body["active_preset"] == "default"

    res = client.put("/api/qc/policy", json={"preset": "lecture_slides"})
    assert res.status_code == 200
    updated = res.json()
    assert updated["preset"] == "lecture_slides"
    assert updated["policy"]["max_bad_frame_ratio"] == 0.25
    assert updated["policy"]["min_laplacian_variance"] == 40.0
    assert qc_measurements.POLICY["max_bad_frame_ratio"] == 0.25
    assert policy_file.exists()
    persisted = json.loads(policy_file.read_text(encoding="utf-8"))
    assert persisted["_preset"] == "lecture_slides"

    res = client.put("/api/qc/policy", json={"overrides": {"min_laplacian_variance": 52.5}})
    assert res.status_code == 200
    custom = res.json()
    assert custom["preset"] == "custom"
    assert custom["policy"]["min_laplacian_variance"] == 52.5

    res = client.get("/api/qc/policy")
    assert res.status_code == 200
    assert res.json()["preset"] == "custom"

    bad_preset = client.put("/api/qc/policy", json={"preset": "nonexistent_preset"})
    assert bad_preset.status_code == 400

    bad_key = client.put("/api/qc/policy", json={"overrides": {"unknown_key": 1.0}})
    assert bad_key.status_code == 400


def test_media_slot_allows_different_projects_concurrently(tmp_path, monkeypatch):
    from app import media_guard

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FLOWFORGE_MAX_CONCURRENT_MEDIA", "2")

    entered = threading.Barrier(2, timeout=3.0)
    errors = []

    def worker(project_id):
        try:
            with media_guard.media_slot(lock_key=project_id):
                entered.wait()
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=worker, args=("proj_alpha",))
    t2 = threading.Thread(target=worker, args=("proj_beta",))
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)
    assert not errors


def test_media_slot_serializes_same_project_and_bounds_max_slots(tmp_path, monkeypatch):
    from app import media_guard

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FLOWFORGE_MAX_CONCURRENT_MEDIA", "2")

    active_same = 0
    max_same = 0
    guard = threading.Lock()

    def same_worker():
        nonlocal active_same, max_same
        with media_guard.media_slot(lock_key="proj_same"):
            with guard:
                active_same += 1
                max_same = max(max_same, active_same)
            time.sleep(0.15)
            with guard:
                active_same -= 1

    threads = [threading.Thread(target=same_worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)
    assert max_same == 1

    active_all = 0
    max_all = 0

    def bounded_worker(pid):
        nonlocal active_all, max_all
        with media_guard.media_slot(lock_key=pid):
            with guard:
                active_all += 1
                max_all = max(max_all, active_all)
            time.sleep(0.15)
            with guard:
                active_all -= 1

    threads = [threading.Thread(target=bounded_worker, args=(f"proj_{i}",)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)
    assert max_all <= 2


def test_db_multi_worker_claim_and_scoped_recovery(client):
    from app import db as db_mod

    db_mod.create_job("mw_proj_1", "a.mp4")
    db_mod.create_job("mw_proj_2", "b.mp4")
    db_mod.enqueue_render("mw_proj_1", "720p")
    db_mod.enqueue_render("mw_proj_2", "1080p")

    claimed_1 = db_mod.claim_next_render(worker_id="worker-A")
    claimed_2 = db_mod.claim_next_render(worker_id="worker-B")
    assert claimed_1 is not None and claimed_2 is not None
    assert claimed_1["id"] != claimed_2["id"]
    assert claimed_1["worker_id"] == "worker-A"
    assert claimed_2["worker_id"] == "worker-B"

    recovered = db_mod.recover_interrupted_renders(worker_id="worker-A")
    assert recovered >= 1
    assert db_mod.get_job(claimed_1["id"])["status"] == "queued"
    assert db_mod.get_job(claimed_1["id"])["worker_id"] is None
    assert db_mod.get_job(claimed_2["id"])["status"] == "processing"
    assert db_mod.get_job(claimed_2["id"])["worker_id"] == "worker-B"

    db_mod.recover_interrupted_renders()
    assert db_mod.get_job(claimed_2["id"])["status"] == "queued"


def test_system_dependencies_stt_and_runtime_diagnostics(client, monkeypatch):
    import sys
    from app import deps_manager

    res = client.get("/api/system/dependencies")
    assert res.status_code == 200
    data = res.json()
    assert data["runtime_mode"] == "python_or_docker"
    assert "stt" in data
    assert data["stt"]["mode"] in ("local_faster_whisper", "not_installed")
    assert isinstance(data["stt"]["guidance"], str) and len(data["stt"]["guidance"]) > 0
    assert data["max_concurrent_media"] >= 1
    assert data["qc_policy_path"].endswith("qc_policy.json")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    frozen_info = deps_manager.get_system_dependencies()
    assert frozen_info["runtime_mode"] == "standalone_exe"
    assert frozen_info["stt"]["installed"] is False
    assert frozen_info["stt"]["mode"] == "exe_external_required"
    assert "Docker" in frozen_info["stt"]["guidance"]


def test_v16_optimizations_indexes_cache_and_version(client, tmp_path, monkeypatch):
    from sqlalchemy import text
    from app import db as db_mod
    from app import qc_measurements
    from app.version import VERSION

    health = client.get("/health").json()
    assert health["version"] == VERSION

    with db_mod.engine.connect() as conn:
        indexes = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='index'")).fetchall()}
    assert "idx_jobs_queue_claim" in indexes
    assert "idx_jobs_created_desc" in indexes

    policy_file = tmp_path / "cached_policy.json"
    qc_measurements.save_policy(preset="youtube_vlog", policy_path=str(policy_file))
    p1 = qc_measurements.load_policy(str(policy_file))
    p2 = qc_measurements.load_policy(str(policy_file))
    assert p1 == p2
    assert p1["min_laplacian_variance"] == 55.0

    qc_measurements.save_policy(preset="default", policy_path=str(policy_file))
    p3 = qc_measurements.load_policy(str(policy_file))
    assert p3["min_laplacian_variance"] == 80.0
