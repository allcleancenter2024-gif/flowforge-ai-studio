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
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}")

    import importlib
    import app.db as db_mod
    import app.router_hybrid as rh
    import app.report_generator as rg
    import app.worker_qc as wq
    import app.worker_media as wm
    import app.main as main_mod

    importlib.reload(db_mod)
    db_mod.init_db()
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
