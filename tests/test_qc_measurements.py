import json
import os
import subprocess
from pathlib import Path

import pytest

from app.qc_measurements import intervals, union_seconds, subtitle_timing, measure_video, correction_plan


def make_video(path, video="testsrc2=size=320x180:rate=24", audio="sine=frequency=440:sample_rate=48000", filters=None):
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", video, "-f", "lavfi", "-i", audio,
               "-t", "3", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac"]
    if filters:
        command += filters
    subprocess.run(command + [str(path)], check=True, timeout=20)
    return str(path)


def test_interval_eof_and_union():
    log = "silence_start: 0\nsilence_end: 1\nsilence_start: 2"
    assert intervals(log, "silence_start", "silence_end", 3) == [(0, 1), (2, 3)]
    assert union_seconds([(0, 2), (1, 3), (4, 5)]) == 4


def test_asr_reference_sync_and_missing_ground_truth():
    subs = [{"start": .5, "end": 1.5, "text": "hello"}]
    reference = {"origin": "faster-whisper", "subtitles": subs}
    assert subtitle_timing(subs, reference, 3)["score"] == 100
    shifted = [{"start": 1.5, "end": 2.5, "text": "hello"}]
    assert subtitle_timing(shifted, reference, 3)["score"] == 0
    assert subtitle_timing(subs, {}, 3)["score"] is None
    assert subtitle_timing([dict(subs[0], text="changed")], reference, 3)["score"] is None


def test_actual_audio_and_sharpness_evidence(client, tmp_path):
    path = make_video(tmp_path / "quiet.mp4", filters=["-af", "volume=0.05"])
    details, errors = measure_video(path)
    assert not errors
    assert details["resolution_sharpness"]["evidence"]["laplacian_variance"] > 0
    assert details["audio_loudness"]["evidence"]["integrated_lufs"] < -30
    assert details["audio_loudness"]["score"] < 70
    assert details["silence_residue"]["evidence"]["silence_ratio"] > .9
    assert details["subtitle_sync"]["status"] == "unverified"
    assert details["font_readability"]["status"] == "unverified"
    assert correction_plan(details)["normalize_audio"] is True


def test_silent_frozen_video_cannot_pass(client, tmp_path):
    path = make_video(tmp_path / "still.mp4", video="color=black:size=320x180:rate=24", audio="anullsrc=r=48000:cl=mono")
    details, errors = measure_video(path)
    assert not errors
    assert details["frame_stability"]["score"] == 0
    assert details["audio_loudness"]["score"] == 0
    assert details["silence_residue"]["score"] == 0
    assert details["audio_loudness"]["evidence"]["integrated_lufs"] is None
    json.dumps(details, allow_nan=False)


def test_loudnorm_improves_measured_loudness(client, tmp_path):
    quiet = make_video(tmp_path / "quiet.mp4", filters=["-af", "volume=0.1"])
    normalized = tmp_path / "normalized.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", quiet, "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1:LRA=11", "-c:a", "aac", str(normalized)], check=True, timeout=20)
    before, _ = measure_video(quiet)
    after, errors = measure_video(str(normalized))
    assert not errors
    assert after["audio_loudness"]["score"] >= 70
    assert after["audio_loudness"]["score"] > before["audio_loudness"]["score"]


def test_target_dimensions_and_blur_are_measured(client, tmp_path):
    sharp = make_video(tmp_path / "sharp.mp4")
    blurred = make_video(tmp_path / "blur.mp4", filters=["-vf", "gblur=sigma=12"])
    a, _ = measure_video(sharp)
    b, _ = measure_video(blurred, {"target_resolution": "720p"})
    assert b["resolution_sharpness"]["score"] == 0
    assert b["resolution_sharpness"]["evidence"]["expected_dimensions"] == [1280, 720]
    assert b["resolution_sharpness"]["evidence"]["laplacian_variance"] < a["resolution_sharpness"]["evidence"]["laplacian_variance"]


def test_single_kept_interval_is_actually_trimmed(client, tmp_path):
    from app.worker_media import remove_silence, sync_subtitles_to_segments
    source = make_video(tmp_path / "middle.mp4", audio="aevalsrc=if(between(t\\,1\\,2)\\,0.2*sin(2*PI*440*t)\\,0):s=48000")
    output = tmp_path / "cut.mp4"
    result = remove_silence(source, str(output))
    assert result["success"], result
    assert len(result["kept_segments"]) == 1
    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-of", "json", str(output)]))
    assert .9 < float(probe["format"]["duration"]) < 1.2
    synced = sync_subtitles_to_segments([{"start":1.2,"end":1.8,"text":"speech"}], result["kept_segments"])
    assert .15 < synced[0]["start"] < .25


def test_render_pipeline_applies_audio_correction(client, tmp_path):
    import app.main as main
    import app.db as db
    source = make_video(tmp_path / "low.mp4", video="testsrc2=size=1280x720:rate=24", filters=["-af", "volume=0.1"])
    pid = client.post("/api/projects", json={"title":"Audio correction", "script":"hello", "target_resolution":"720p"}).json()["project_id"]
    with open(source, "rb") as handle:
        assert client.post(f"/api/projects/{pid}/upload-video?auto_transcribe=false", files={"file":("low.mp4",handle,"video/mp4")}).status_code == 200
    response = client.post(f"/api/projects/{pid}/render")
    assert response.status_code == 200
    result = response.json()
    assert result["render"]["applied_corrections"]["normalize_audio"]
    assert result["qc"]["measurements"]["audio_loudness"]["score"] >= 70
    assert db.get_job(pid)["status"] == "needs_manual_review"
    assert "subtitle_sync" in result["qc"]["unverified_items"]
    assert 1 <= db.get_job(pid)["retry_count"] <= 3


def test_actual_font_pixels_and_safe_layout_correction(client, tmp_path):
    import app.worker_media as media
    source = make_video(tmp_path / "font.mp4", video="testsrc2=size=1280x720:rate=24")
    subs = [{"start":.3, "end":2.7, "text":"Readable captions"}]
    before = media.render_project_video("tiny_font", subs, overlay={"font_size":8}, resolution="720p", source_video_path=source)
    assert before["success"], before
    a, errors = measure_video(before["output_video"], {"subtitles":subs,"render":before})
    assert not errors
    assert a["font_readability"]["score"] is not None, a["font_readability"]
    assert a["font_readability"]["score"] < 70
    after = media.render_project_video("safe_font", subs, overlay={"font_size":8}, resolution="720p", source_video_path=source, corrections={"safe_subtitles":True})
    assert after["success"], after
    b, errors = measure_video(after["output_video"], {"subtitles":subs,"render":after})
    assert not errors
    assert b["font_readability"]["score"] >= 70, b["font_readability"]
    assert b["font_readability"]["evidence"]["samples"][0]["contrast_ratio"] >= 4.5


def test_subtitle_failure_is_not_silently_removed(client, monkeypatch):
    import app.worker_media as media
    calls = []
    def fail(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="libass failure")
    monkeypatch.setattr(media, "run_ffmpeg_with_progress", fail)
    result = media.render_project_video("broken_ass", [{"start":0,"end":1,"text":"must remain"}], resolution="720p")
    assert not result["success"]
    assert len(calls) == 1
    assert "ass=" in calls[0][calls[0].index("-vf")+1]


def test_asr_reference_is_separate_and_invalidates_on_source_change(client, monkeypatch):
    import app.main as main
    from app.qc_measurements import load_context
    timing = [{"start":0,"end":1,"text":"hello"}]
    monkeypatch.setattr(main, "transcribe_video_to_subtitles", lambda *args, **kwargs: {"success":True,"subtitles":timing})
    pid = client.post("/api/projects", json={"title":"ASR reference","script":"hello"}).json()["project_id"]
    response = client.post(f"/api/projects/{pid}/upload-video", files={"file":("sample.mp4",b"fixture-video","video/mp4")})
    assert response.status_code == 200
    client.put(f"/api/projects/{pid}/subtitles", json={"subtitles":[{"start":1,"end":2,"text":"hello"}]})
    context = load_context(pid)
    assert context["reference"]["subtitles"][0]["start"] == 0
    assert context["subtitles"][0]["start"] == 1
    Path(context["reference"]["source_path"]).write_bytes(b"replacement-video")
    assert not load_context(pid)["reference"]


def test_measurement_error_cannot_become_pass(client, tmp_path, monkeypatch):
    import app.qc_measurements as measured
    from app.worker_qc import run_qc_check
    source = make_video(tmp_path / "timeout.mp4")
    original = measured.run
    def fail_audio(command, **kwargs):
        if "-af" in command:
            raise subprocess.TimeoutExpired(command, 120)
        return original(command, **kwargs)
    monkeypatch.setattr(measured, "run", fail_audio)
    result = run_qc_check("audio_timeout", video_path=source, context={})
    assert result["overall_status"] != "PASS"
    assert result["metrics"]["audio_loudness"] is None
    assert result["measurement_errors"]


def test_simulated_pass_cannot_queue_or_certify_real_video(client):
    from app.qc_measurements import METRIC_KEYS
    pid = client.post("/api/projects", json={"title":"Simulation","script":"test"}).json()["project_id"]
    result = client.post(f"/api/qc/{pid}/run", json={"override_metrics":dict.fromkeys(METRIC_KEYS,100)}).json()
    assert result["overall_status"] == "SIMULATED"
    assert result["measurement_mode"] == "simulation"
    assert result["retry_triggered"] is False
    assert client.get(f"/api/jobs/{pid}").json()["status"] == "initialized"


def test_all_six_measured_metrics_can_pass_with_synthetic_timing_reference(client, tmp_path):
    import app.worker_media as media
    from app.worker_qc import run_qc_check
    source = make_video(tmp_path / "all_metrics.mp4", video="testsrc2=size=1280x720:rate=24")
    subs = [{"start":.3,"end":2.7,"text":"Measured captions"}]
    reference = {"origin":"faster-whisper", "subtitles":subs}
    rendered = media.render_project_video("all_metrics", subs, overlay={"font_size":36}, resolution="720p", source_video_path=source, corrections={"normalize_audio":True}, reference=reference)
    assert rendered["success"], rendered
    result = run_qc_check("all_metrics", rendered["output_video"], context={"subtitles":subs,"reference":reference,"render":rendered})
    assert result["overall_status"] == "PASS", result
    assert not result["unverified_items"]
    assert len(result["measurements"]) == 6
    assert all(item["status"] == "measured" and item["score"] >= 70 for item in result["measurements"].values())


def test_legacy_record_requires_remeasurement(client):
    import app.main as main
    path = Path(main.OUTPUT_REPORTS_DIR, "legacy_qc.json")
    path.write_text(json.dumps({"project_id":"legacy", "overall_status":"PASS", "score":99, "metrics":{}}))
    response = client.get("/api/qc/legacy").json()
    assert response["overall_status"] == "NEEDS_REVIEW"
    assert response["legacy_overall_status"] == "PASS"
    assert response["measurement_mode"] == "legacy_unverified"
    report = client.get("/api/qc/legacy/report/html").text
    assert "NEEDS_REVIEW" in report


def test_download_reports_preserve_unknown_and_escape_evidence(client):
    from app.report_generator import generate_reports
    from app.qc_measurements import METRIC_KEYS
    paths = generate_reports("unknown", {"project_id":"unknown","overall_status":"NEEDS_REVIEW","measurement_mode":"measured",
        "score":None,"metrics":dict.fromkeys(METRIC_KEYS,None),"remediation_guide":"<script>alert(1)</script>"})
    html = Path(paths["html_path"]).read_text()
    md = Path(paths["md_path"]).read_text()
    assert "확인 필요" in html and "확인 필요" in md
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_low_level_render_without_job_id_preserves_queue_state(client):
    import app.worker_media as media
    import app.db as db
    pid = client.post("/api/projects", json={"title":"Baseline render","script":"test","target_resolution":"720p"}).json()["project_id"]
    rendered = media.render_project_video(pid, [], resolution="720p")
    assert rendered["success"]
    assert db.get_job(pid)["status"] == "initialized"
    assert client.post(f"/api/projects/{pid}/render?async_mode=true").status_code == 200


def test_recovered_retry_restores_corrections_but_fresh_render_starts_clean(client, monkeypatch):
    import app.main as main
    import app.db as db
    pid = client.post("/api/projects", json={"title":"Recovery","script":"test","target_resolution":"720p"}).json()["project_id"]
    Path(main._project_path(pid,"render_manifest.json")).write_text(json.dumps({"applied_corrections":{"normalize_audio":True}}))
    Path(main.OUTPUT_REPORTS_DIR,f"{pid}_qc.json").write_text(json.dumps({"measurement_mode":"measured","corrections":{"safe_subtitles":True}}))
    db.enqueue_render(pid,"720p")
    db.update_job(pid,status="processing",retry_count=1)
    seen=[]
    def render(*args, **kwargs):
        seen.append(dict(kwargs["corrections"]))
        return {"success":True,"output_video":"fixture.mp4","applied_corrections":dict(kwargs["corrections"])}
    monkeypatch.setattr(main,"render_project_video",render)
    monkeypatch.setattr(main,"run_qc_check",lambda *args, **kwargs:{"overall_status":"PASS"})
    main._execute_render_task(pid,"720p")
    assert seen[-1] == {"normalize_audio":True,"safe_subtitles":True}
    db.enqueue_render(pid,"720p")
    main._execute_render_task(pid,"720p")
    assert seen[-1] == {}


def test_health_worker_hint_does_not_require_ai_or_network(client):
    import time
    heartbeat = Path(os.environ["DATA_DIR"],"worker.heartbeat")
    assert client.get("/health").json()["media_worker_available"] is False
    heartbeat.touch()
    assert client.get("/health").json()["media_worker_available"] is True
    os.utime(heartbeat,(time.time()-60,time.time()-60))


def test_qc_policy_external_config_override(tmp_path):
    from app.qc_measurements import DEFAULT_POLICY, load_policy
    cfg = tmp_path / "qc_policy.json"
    cfg.write_text(json.dumps({"min_laplacian_variance": 55.0, "target_lufs": "invalid", "silence_db": -38}), encoding="utf-8")
    loaded = load_policy(str(cfg))
    assert loaded["min_laplacian_variance"] == 55.0
    assert loaded["silence_db"] == -38
    assert loaded["target_lufs"] == DEFAULT_POLICY["target_lufs"]


def test_remove_silence_clamps_subtitle_timing_within_rendered_duration(client, tmp_path):
    import app.worker_media as media
    from app.worker_qc import run_qc_check
    src = tmp_path / "speech_gap.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=24:duration=6",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2",
            "-f", "lavfi", "-i", "sine=frequency=520:duration=2",
            "-filter_complex", "[1:a][2:a][3:a]concat=n=3:v=0:a=1[a]",
            "-map", "0:v", "-map", "[a]", "-shortest",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src),
        ],
        check=True,
        timeout=30,
    )
    subs = [
        {"start": 0.0, "end": 2.0, "text": "First spoken segment"},
        {"start": 4.0, "end": 6.1, "text": "Second spoken segment"},
    ]
    reference = {"origin": "faster-whisper", "subtitles": subs}
    rendered = media.render_project_video(
        "silence_clamp",
        subs,
        overlay={"font_size": 36},
        resolution="720p",
        source_video_path=str(src),
        corrections={"remove_silence": True, "normalize_audio": True},
        reference=reference,
    )
    assert rendered["success"], rendered
    qc = run_qc_check(
        "silence_clamp",
        rendered["output_video"],
        context={
            "subtitles": rendered["effective_subtitles"],
            "reference": rendered["effective_reference"],
            "render": rendered,
        },
    )
    assert qc["metrics"]["silence_residue"] >= 70, qc
    assert qc["metrics"]["subtitle_sync"] >= 70, qc
    assert qc["overall_status"] == "PASS", qc
    assert client.get("/health").json()["media_worker_available"] is False
