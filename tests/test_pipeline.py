import os
import json
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FONTS_DIR", str(tmp_path / "fonts"))
    monkeypatch.setenv("OUTPUT_VIDEOS_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("OUTPUT_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setenv("WATCH_FLOW_DIR", str(tmp_path / "watch" / "flow"))
    monkeypatch.setenv("WATCH_MUSIC_DIR", str(tmp_path / "watch" / "music"))
    monkeypatch.setenv("LM_STUDIO_API_BASE", "http://127.0.0.1:12345/v1")

    import importlib
    import app.router_hybrid as rh
    import app.report_generator as rg
    import app.worker_qc as wq
    import app.worker_media as wm
    import app.main as main_mod

    importlib.reload(rh)

    importlib.reload(rg)
    importlib.reload(wq)
    importlib.reload(wm)
    importlib.reload(main_mod)
    return TestClient(main_mod.app)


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
    pid = "qc_test_proj"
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
    assert data["retry_triggered"] is True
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
    assert body["qc"]["overall_status"] == "PASS"

    meta = client.get(f"/api/review/{pid}/meta").json()
    assert meta["video_available"] is True
    assert meta["width"] == 1280 and meta["height"] == 720

    stream = client.get(f"/api/review/{pid}/stream", headers={"Range": "bytes=0-1023"})
    assert stream.status_code == 206
    assert len(stream.content) == 1024
