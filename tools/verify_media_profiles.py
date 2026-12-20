"""Optional real FFmpeg profile and long-duration smoke verification."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

with tempfile.TemporaryDirectory(prefix="flowforge-profiles-") as work:
    for key, name in (("DATA_DIR", "data"), ("OUTPUT_VIDEOS_DIR", "videos"),
                      ("OUTPUT_REPORTS_DIR", "reports"), ("FONTS_DIR", "fonts"),
                      ("WATCH_FLOW_DIR", "flow"), ("WATCH_MUSIC_DIR", "music")):
        os.environ[key] = str(Path(work, name))
    import app.db as db
    import app.worker_media as media
    from app.media_guard import media_slot
    progress = []
    db.update_job = lambda job_id, **values: progress.append({"job": job_id, **values})
    results = []
    with media_slot():
        for resolution in media.RESOLUTION_MAP:
            started = time.monotonic()
            result = media.render_project_video("profile_" + resolution, [], resolution=resolution, job_id="profile_" + resolution)
            assert result["success"], result
            data = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", result["output_video"]]))
            video = next(stream for stream in data["streams"] if stream["codec_type"] == "video")
            assert (video["width"], video["height"]) == media.RESOLUTION_MAP[resolution]
            results.append({"resolution": resolution, "dimensions": [video["width"], video["height"]], "elapsed_seconds": round(time.monotonic()-started, 2)})
        started = time.monotonic()
        long_video = media.render_project_video("long_720p", [{"start":0,"end":600,"text":"10 minute synthetic progress verification"}], resolution="720p", job_id="long_720p")
        assert long_video["success"], long_video
        probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-of", "json", long_video["output_video"]]))
        duration = float(probe["format"]["duration"])
        assert duration >= 600
        updates = [item["progress"] for item in progress if item["job"] == "long_720p"]
        assert any(1 < value < 99 for value in updates), updates
        results.append({"scenario":"synthetic 10 minute 720p", "duration_seconds":duration, "elapsed_seconds":round(time.monotonic()-started,2), "progress_updates":updates})
    version = (Path(__file__).resolve().parents[1] / "VERSION.txt").read_text().strip()
    artifact = Path("docs/reports") / ("v"+version) / "media-verification.json"
    artifact.write_text(json.dumps(results, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
