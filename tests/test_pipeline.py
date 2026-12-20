import os
import json
import pytest
from pathlib import Path
from fastapi.testclient import TestClient


def test_health_and_project_lifecycle(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "healthy"

    create = client.post(
        "/api/projects",
        json={"title": "테스트 영상", "script": "첫 번째 줄\n두 번째 줄", "target_resolution": "1080p"},
    )
    assert create.status_code == 200
    pid = create.json()["project_id"]

    subs = client.get(f"/api/projects/{pid}/subtitles").json()["subtitles"]
    assert len(subs) == 2

    upd_voice = client.put(
        f"/api/projects/{pid}/voices",
        json={"voices": [{"character_id": "hero", "name": "주인공", "voice_tone": "energetic", "speed": 1.1, "pitch": 1.0}]},
    )
    assert upd_voice.status_code == 200
    assert upd_voice.json()["voices"][0]["character_id"] == "hero"

    upd_ov = client.put(
        f"/api/projects/{pid}/overlays",
        json={"title_text": "오프닝", "caption_text": "핵심 요약", "position": "top"},
    )
    assert upd_ov.status_code == 200
    assert upd_ov.json()["overlay"]["position"] == "top"


def test_subtitle_sync_and_silence_parser():
    from app.worker_media import parse_silence_intervals, sync_subtitles_to_segments

    stderr = "silence_start: 2.0\nsilence_end: 4.0\n"
    kept = parse_silence_intervals(stderr, total_duration=10.0)
    assert kept == [(0.0, 2.0), (4.0, 10.0)]

    subs = [{"start": 5.0, "end": 7.0, "text": "무음 이후 발화"}]
    synced = sync_subtitles_to_segments(subs, kept_segments=kept)
    assert synced[0]["start"] == 3.0
    assert synced[0]["end"] == 5.0


def test_qc_70_threshold_and_reports(client):
    pid = client.post("/api/projects", json={"title": "QC 테스트", "script": "QC"}).json()["project_id"]
    fail_res = client.post(
        f"/api/qc/{pid}/run",
        json={
            "override_metrics": {
                "resolution_sharpness": 65,
                "frame_stability": 90,
                "audio_loudness": 88,
                "silence_residue": 92,
                "subtitle_sync": 91,
                "font_readability": 94,
            },
            "retry_count": 0,
        },
    )
    assert fail_res.status_code == 200
    data = fail_res.json()
    assert data["overall_status"] == "FAIL"
    assert data["retry_triggered"] is False
    assert data["measurement_mode"] == "simulation"
    assert "resolution_sharpness" in data["failed_items"]

    md_dl = client.get(f"/api/qc/{pid}/report/md")
    assert md_dl.status_code == 200
    assert "FAIL" in md_dl.text

    html_dl = client.get(f"/api/qc/{pid}/report/html")
    assert html_dl.status_code == 200
    assert "FlowForge AI Studio" in html_dl.text


def test_font_upload_and_resolve_export(client):
    res = client.post(
        "/api/fonts",
        files={"file": ("TestFont.ttf", b"dummy-ttf-content", "application/octet-stream")},
    )
    assert res.status_code == 200
    fonts = client.get("/api/fonts").json()["fonts"]
    assert "TestFont.ttf" in fonts

    resolve = client.get("/api/projects/sample/export/resolve")
    assert resolve.status_code == 200
    assert "<fcpxml" in resolve.text


def test_personal_gemini_config_and_status(client):
    st0 = client.get("/api/ai/status").json()
    assert st0["gemini"]["status"] in ("not_configured", "connected")

    cfg = client.post("/api/ai/gemini/config", json={"api_key": "AIzaTestFreeKey123456", "model": "gemini-2.5-flash"})
    assert cfg.status_code == 200
    assert cfg.json()["configured"] is True

    st1 = client.get("/api/ai/status").json()
    assert st1["gemini"]["status"] == "connected"
    assert st1["gemini"]["model"] == "gemini-2.5-flash"


def test_real_ffmpeg_render_and_stream(client):
    create = client.post(
        "/api/projects",
        json={"title": "렌더 테스트", "script": "실제 영상 생성 테스트", "target_resolution": "720p"},
    )
    pid = create.json()["project_id"]

    ren = client.post(f"/api/projects/{pid}/render?resolution=720p")
    assert ren.status_code == 200
    body = ren.json()
    assert body["render"]["success"] is True
    assert body["qc"]["overall_status"] != "PASS"
    assert "subtitle_sync" in body["qc"]["unverified_items"]

    meta = client.get(f"/api/review/{pid}/meta").json()
    assert meta["video_available"] is True
    assert meta["width"] == 1280 and meta["height"] == 720

    stream = client.get(f"/api/review/{pid}/stream", headers={"Range": "bytes=0-1023"})
    assert stream.status_code == 206
    assert len(stream.content) == 1024


def test_video_upload_and_audio_ducking_settings(client, tmp_path):
    import subprocess
    create = client.post(
        "/api/projects",
        json={"title": "덕킹 테스트", "script": "음성과 BGM 믹싱", "target_resolution": "720p"},
    )
    pid = create.json()["project_id"]

    # Save BGM ducking settings
    aud = client.put(
        f"/api/projects/{pid}/audio-settings",
        json={"ducking_enabled": True, "ducking_threshold": 0.04, "ducking_ratio": 8.0, "bgm_volume": 0.3},
    )
    assert aud.status_code == 200
    assert aud.json()["audio_settings"]["ducking_ratio"] == 8.0

    # Generate a tiny sample MP4 + BGM WAV in watch/music to exercise sidechaincompress
    sample_mp4 = tmp_path / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-t", "2", "-i", "color=c=0x1e293b:s=640x360:r=24",
            "-f", "lavfi", "-t", "2", "-i", "sine=frequency=440:sample_rate=44100",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(sample_mp4),
        ],
        check=True,
    )
    bgm_wav = tmp_path / "watch" / "music" / "bgm.wav"
    bgm_wav.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-t", "2", "-i", "sine=frequency=220:sample_rate=44100", str(bgm_wav)],
        check=True,
    )

    with open(sample_mp4, "rb") as f:
        up = client.post(
            f"/api/projects/{pid}/upload-video?auto_transcribe=false",
            files={"file": ("sample.mp4", f, "video/mp4")},
        )
    assert up.status_code == 200

    ren = client.post(f"/api/projects/{pid}/render?resolution=720p")
    assert ren.status_code == 200
    assert ren.json()["render"]["ducking_applied"] is True


def test_hybrid_router_lm_studio_failure_falls_back_to_gemini(client, monkeypatch):
    import app.router_hybrid as rh

    client.post("/api/ai/gemini/config", json={"api_key": "AIzaMockKey123", "model": "gemini-2.5-flash"})

    def fake_post(url, json=None, headers=None, timeout=None):
        class Resp:
            def __init__(self, code, data):
                self.status_code = code
                self._data = data
                self.text = str(data)

            def json(self):
                return self._data

        if "generativelanguage.googleapis.com" in url:
            return Resp(200, {"candidates": [{"content": {"parts": [{"text": "Gemini 폴백 응답 성공"}]}}]})
        raise ConnectionError("LM Studio down")

    monkeypatch.setattr(rh.requests, "post", fake_post)
    res = rh.call_hybrid_ai("테스트 프롬프트", provider="auto")
    assert res["provider"] == "gemini"
    assert res["fallback_used"] is True
    assert "Gemini 폴백 응답 성공" in res["text"]


def test_queue_persistence_claim_recovery_and_duplicate(client):
    import app.db as db
    pid = client.post("/api/projects", json={"title": "Queue", "script": "queue"}).json()["project_id"]
    assert client.post(f"/api/projects/{pid}/render?async_mode=true").json()["status"] == "queued"
    assert client.post(f"/api/projects/{pid}/render?async_mode=true").status_code == 409
    db.engine.dispose()
    db.init_db()
    assert db.get_job(pid)["status"] == "queued"
    assert db.claim_next_render()["id"] == pid
    assert db.claim_next_render() is None
    db.recover_interrupted_renders()
    assert db.get_job(pid)["status"] == "queued"
    assert db.claim_next_render()["id"] == pid


def test_clear_job_error(client):
    import app.db as db
    db.create_job("error_test", "test.mp4", error_message="old error")
    assert db.update_job("error_test", progress=30)["error_message"] == "old error"
    assert db.update_job("error_test", error_message=None)["error_message"] is None


def test_qc_retry_limit_and_exception_state(client, monkeypatch):
    import app.main as main
    import app.db as db
    pid = client.post("/api/projects", json={"title": "Retry", "script": "retry"}).json()["project_id"]
    attempts = []
    def render(*args, **kwargs):
        return {"success": True, "output_video": "test.mp4"}
    def qc(*args, **kwargs):
        attempts.append(kwargs["retry_count"])
        return {"overall_status": "FAIL"}
    monkeypatch.setattr(main, "render_project_video", render)
    monkeypatch.setattr(main, "run_qc_check", qc)
    assert client.post(f"/api/projects/{pid}/render").status_code == 200
    assert attempts == [0, 1, 2, 3]
    assert db.get_job(pid)["status"] == "needs_manual_review"
    assert db.get_job(pid)["retry_count"] == 3
    attempts.clear()
    monkeypatch.setattr(main, "MAX_RETRY_COUNT", 1)
    assert client.post(f"/api/projects/{pid}/render").status_code == 200
    assert attempts == [0, 1]
    def broken(*args, **kwargs):
        raise RuntimeError("encoder unavailable")
    monkeypatch.setattr(main, "render_project_video", broken)
    with pytest.raises(RuntimeError, match="encoder unavailable"):
        client.post(f"/api/projects/{pid}/render")
    assert db.get_job(pid)["status"] == "failed"


def test_missing_video_and_unmeasured_reports_do_not_pass(client):
    from app.worker_qc import probe_video_metrics
    assert all(value == 0 for value in probe_video_metrics(None).values())
    response = client.get("/api/qc/unmeasured/report/md")
    assert "NOT_RUN" in response.text
    assert client.get("/api/qc/missing").json()["overall_status"] == "FAIL"
    assert client.get("/api/qc/missing").json()["retry_triggered"] is False


@pytest.mark.parametrize("payload", [
    {"override_metrics": {}}, {"override_metrics": {"fake": 100}}, {"retry_count": -1}, {"retry_count": 4},
])
def test_invalid_qc_input(client, payload):
    assert client.post("/api/qc/test/run", json=payload).status_code == 422


@pytest.mark.parametrize("header,code,expected", [
    ("bytes=-4", 206, b"6789"), ("bytes=3-", 206, b"3456789"),
    ("bytes=99-", 416, b""), ("bytes=8-2", 416, b""),
    ("nonsense", 416, b""), ("bytes=-0", 416, b""), ("items=0-3", 416, b""),
])
def test_video_range_edge_cases(client, header, code, expected):
    from pathlib import Path
    import app.main as main
    Path(main.OUTPUT_VIDEOS_DIR, "range_test.mp4").write_bytes(b"0123456789")
    response = client.get("/api/review/range_test/stream", headers={"Range": header})
    assert response.status_code == code
    assert response.content == expected


def test_sse_snapshot_disconnect_and_route(client):
    import asyncio
    import app.main as main
    assert any(route.path == "/api/jobs/stream" for route in main.app.routes)
    class Request:
        count = 0
        async def is_disconnected(self):
            self.count += 1
            return self.count > 1
    async def scenario():
        request = Request()
        events = main.job_events(request)
        message = await events.__anext__()
        assert message.startswith("event: jobs\ndata: ")
        assert "jobs" in json.loads(message.split("data: ")[1])
        with pytest.raises(StopAsyncIteration):
            await events.__anext__()
    asyncio.run(scenario())


def test_ffmpeg_large_stderr_does_not_deadlock(client):
    import subprocess
    import sys
    script = "import sys; sys.stderr.write('x'*300000); sys.stderr.flush(); print('out_time_us=1000000',flush=True)"
    # Outer timeout makes the regression fail instead of hanging the test runner.
    program = "import app.worker_media as wm; import sys; original=wm.subprocess.Popen; wm.subprocess.Popen=lambda cmd,**kwargs: original([sys.executable,'-u','-c',sys.argv[1]],**kwargs); r=wm.run_ffmpeg_with_progress(['ffmpeg','-y'],1,max_retries=0); assert r.returncode==0; assert len(r.stderr)==300000"
    subprocess.run([sys.executable, "-c", program, script], timeout=10, check=True)


def test_srt_rounding_and_xml_attributes():
    import xml.etree.ElementTree as ET
    from app.worker_media import _format_srt_time, export_davinci_fcpxml
    assert _format_srt_time(1.9999) == "00:00:02,000"
    xml = export_davinci_fcpxml(
        "test",
        'Title "A" & B',
        [
            {"start": 0, "end": 2.5, "text": 'Say "hello" & <bye>'},
            {"start": 595.0, "end": 604.5, "text": "Long form marker"},
        ],
    )
    root = ET.fromstring(xml)
    gap = root.find(".//gap")
    markers = root.findall(".//marker")
    assert gap is not None and "/" in gap.attrib["duration"]
    gap_num, gap_den = gap.attrib["duration"].rstrip("s").split("/")
    gap_sec = int(gap_num) / int(gap_den)
    assert gap_sec >= 605.0
    assert len(markers) == 2
    for m in markers:
        assert m.attrib["duration"] == "100/3000s"
        num, den = m.attrib["start"].rstrip("s").split("/")
        assert int(num) / int(den) <= gap_sec


def test_media_slot_serializes_processes(client, tmp_path):
    import subprocess
    import sys
    import time
    marker = tmp_path / "locked"
    code = "from app.media_guard import media_slot; import pathlib,sys,time;\nwith media_slot():\n pathlib.Path(sys.argv[1]).write_text('locked'); time.sleep(1)"
    contender = "from app.media_guard import media_slot;\nwith media_slot(): pass"
    child = subprocess.Popen([sys.executable, "-c", code, str(marker)])
    try:
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.exists()
        started = time.monotonic()
        subprocess.run([sys.executable, "-c", contender], check=True, timeout=5)
        assert time.monotonic() - started > 0.5
        assert child.wait(timeout=5) == 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


def test_legacy_database_migration_preserves_data(client, tmp_path):
    import sqlite3
    import subprocess
    import sys
    legacy = tmp_path / "legacy.db"
    with sqlite3.connect(legacy) as connection:
        connection.execute("CREATE TABLE jobs (id VARCHAR(64) PRIMARY KEY, filename VARCHAR(512) NOT NULL, status VARCHAR(32) NOT NULL, progress INTEGER NOT NULL, llm_provider VARCHAR(64) NOT NULL, error_message TEXT, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)")
        connection.execute("INSERT INTO jobs VALUES ('legacy','legacy.mp4','completed',100,'auto',NULL,'2026-12-20 00:00:00','2026-12-20 00:00:00')")
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{legacy.as_posix()}")
    code = "from app.db import init_db,get_job; init_db(); init_db(); job=get_job('legacy'); assert job['status']=='completed'; assert job['retry_count']==0; assert job['render_resolution'] is None"
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=10)


def test_sync_render_reservation_holds_media_slot(client, monkeypatch):
    import app.main as main
    import app.media_guard as guard
    import app.db as db
    pid = client.post("/api/projects", json={"title": "Sync ownership", "script": "test"}).json()["project_id"]
    enqueue = main.enqueue_render
    def reserve(*args, **kwargs):
        assert getattr(guard._local, "active", False), "worker can steal an unlocked synchronous reservation"
        return enqueue(*args, **kwargs)
    def render(*args, **kwargs):
        db.update_job(pid, status="completed", progress=100)
        return {"success": True, "render": {"success": True}, "qc": {"overall_status": "PASS"}}
    monkeypatch.setattr(main, "enqueue_render", reserve)
    monkeypatch.setattr(main, "_execute_render_task", render)
    result = client.post(f"/api/projects/{pid}/render")
    assert result.status_code == 200
    assert result.json()["render"]["success"] is True


def test_sqlite_wal_mode_and_busy_timeout(client):
    import app.db as db_mod
    from sqlalchemy import text

    with db_mod.engine.connect() as conn:
        journal = conn.execute(text("PRAGMA journal_mode;")).scalar()
        busy = conn.execute(text("PRAGMA busy_timeout;")).scalar()
    assert str(journal).lower() == "wal"
    assert int(busy) == 30000


def test_whisper_int8_gc_and_api_non_blocking(client, tmp_path, monkeypatch):
    import sys
    import types
    import threading
    import time
    import app.worker_media as wm
    from app.media_guard import media_slot

    sample_file = tmp_path / "dummy.mp4"
    sample_file.write_bytes(b"00")

    called = {"compute_type": None, "gc": 0}

    class FakeModel:
        def __init__(self, model_size, device="cpu", compute_type="int8"):
            called["compute_type"] = compute_type

        def transcribe(self, path, language=None, vad_filter=True):
            class Seg:
                start = 0.0
                end = 1.5
                text = "테스트 자막"

            class Info:
                language = "ko"

            return [Seg()], Info()

    fake_mod = types.SimpleNamespace(WhisperModel=FakeModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", fake_mod)
    orig_gc = wm.gc.collect
    monkeypatch.setattr(wm.gc, "collect", lambda: (called.__setitem__("gc", called["gc"] + 1) or orig_gc()))

    res = wm.transcribe_video_to_subtitles(str(sample_file))
    assert res["success"] is True
    assert called["compute_type"] == "int8"
    assert called["gc"] >= 1

    # Verify /health stays non-blocking while a media slot is occupied
    entered = threading.Event()
    release = threading.Event()

    def hold_slot():
        with media_slot():
            entered.set()
            release.wait(timeout=2)

    t = threading.Thread(target=hold_slot)
    t.start()
    assert entered.wait(timeout=2)
    t0 = time.perf_counter()
    h = client.get("/health")
    elapsed = time.perf_counter() - t0
    release.set()
    t.join(timeout=2)
    assert h.status_code == 200
    assert elapsed < 1.5
