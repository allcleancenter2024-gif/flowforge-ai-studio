"""Real local TTS -> Whisper -> intentional timing error -> corrected render QC."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "docs/reports/v1.4.0/speech-pipeline.json"
with tempfile.TemporaryDirectory(prefix="flowforge-speech-") as work:
    root = Path(work)
    for key, name in (("DATA_DIR","data"),("OUTPUT_VIDEOS_DIR","videos"),("OUTPUT_REPORTS_DIR","reports"),
                      ("PROJECTS_DIR","projects"),("FONTS_DIR","fonts"),("WATCH_FLOW_DIR","flow"),("WATCH_MUSIC_DIR","music")):
        os.environ[key] = str(root / name)
    os.environ["DATABASE_URL"] = "sqlite:///" + str(root / "data/verification.db")
    os.environ["QC_LOCAL_DIAGNOSIS"] = "0"
    from fastapi.testclient import TestClient
    import app.main as main
    import app.db as db
    from app.qc_measurements import load_context
    from app.worker_media import render_project_video
    from app.worker_qc import run_qc_check
    text = "Hello. This is a local video quality check. We measure the real sound level and subtitle timing. The automatic correction should improve this video without changing the spoken words."
    audio, video = root / "speech.wav", root / "speech.mp4"
    print("Generating local speech and moving video fixture", flush=True)
    subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"flite=text='{text}':voice=slt","-af","volume=0.12",str(audio)], check=True, timeout=30)
    subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","testsrc2=size=1280x720:rate=24","-i",str(audio),"-shortest","-c:v","libx264","-preset","ultrafast","-c:a","aac",str(video)],check=True,timeout=30)
    with TestClient(main.app) as client:
        pid = client.post("/api/projects",json={"title":"Local speech verification","script":text,"target_resolution":"720p"}).json()["project_id"]
        print("Running local Whisper tiny transcription (first run may download model)",flush=True)
        with video.open("rb") as source:
            uploaded = client.post(f"/api/projects/{pid}/upload-video?model_size=tiny&language=en",files={"file":("speech.mp4",source,"video/mp4")}).json()
        transcription = uploaded.get("transcription",{})
        if not transcription.get("success") or not transcription.get("subtitles"):
            ARTIFACT.write_text(json.dumps({"status":"blocked","stage":"local_whisper_transcription","reason":"Model loading or transcription unavailable","source":"locally synthesized English speech"},indent=2)+"\n")
            print("Local Whisper transcription unavailable; no acceptance PASS claimed",flush=True)
            raise SystemExit(2)
        reference = load_context(pid)["reference"]
        shifted = [{**item,"start":round(item["start"]+.8,2),"end":round(item["end"]+.8,2)} for item in transcription["subtitles"]]
        assert client.put(f"/api/projects/{pid}/subtitles",json={"subtitles":shifted}).status_code == 200
        print("Measuring intentionally quiet audio and delayed subtitles",flush=True)
        before_render = render_project_video("baseline_" + pid, shifted, overlay=main.get_overlays(pid),resolution="720p",source_video_path=uploaded["video_path"],reference=reference)
        assert before_render["success"], before_render
        before = run_qc_check(pid,before_render["output_video"],context={"subtitles":shifted,"reference":reference,"render":before_render})
        assert before["metrics"]["audio_loudness"] < 70
        assert before["metrics"]["subtitle_sync"] < 70
        print("Running cause-specific correction and remeasurement",flush=True)
        rendered = client.post(f"/api/projects/{pid}/render")
        assert rendered.status_code == 200, rendered.text
        outcome = rendered.json()
        after = outcome["qc"]
        result = {"status":"passed" if after["overall_status"] == "PASS" else "needs_review",
                  "source":"locally synthesized English speech and moving test pattern; not user footage",
                  "asr_engine":"faster-whisper tiny CPU int8", "asr_segments":len(transcription["subtitles"]),
                  "intentional_subtitle_delay_seconds":.8,"before":before,"after":after,
                  "job":db.get_job(pid),"measurement_limitations":["ASR timing is an estimate, not phonetic ground truth","Font QC samples up to 8 event midpoints"]}
        ARTIFACT.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        print(json.dumps({"status":result["status"],"segments":result["asr_segments"],"before_metrics":before["metrics"],"after_metrics":after["metrics"],"corrections":after["applied_corrections"],"job_status":result["job"]["status"]},ensure_ascii=False,indent=2),flush=True)
        assert after["overall_status"] == "PASS", "Speech pipeline requires review; evidence saved"
    db.engine.dispose()
