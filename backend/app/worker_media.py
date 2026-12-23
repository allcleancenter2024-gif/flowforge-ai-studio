import os
import re
import gc
import time
import subprocess
import json
import tempfile
from html import escape
from .media_guard import serialized_media
from typing import List, Tuple, Dict, Any, Optional, Callable

WATCH_FLOW = os.getenv("WATCH_FLOW_DIR", "/app/assets/watch/flow")
WATCH_MUSIC = os.getenv("WATCH_MUSIC_DIR", "/app/assets/watch/music")
FONTS_DIR = os.getenv("FONTS_DIR", "/app/assets/fonts")
OUTPUT_VIDEOS = os.getenv("OUTPUT_VIDEOS_DIR", "/app/outputs/videos")

RESOLUTION_MAP: Dict[str, Tuple[int, int]] = {
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "2K": (2560, 1440),
    "4K": (3840, 2160),
}


def parse_silence_intervals(stderr_text: str, total_duration: float) -> List[Tuple[float, float]]:
    """Parses FFmpeg silencedetect output and returns non-silent (kept) speech intervals."""
    starts = [float(m) for m in re.findall(r"silence_start:\s*([0-9.]+)", stderr_text)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*([0-9.]+)", stderr_text)]

    silences: List[Tuple[float, float]] = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else total_duration
        if e > s:
            silences.append((s, min(e, total_duration)))

    kept: List[Tuple[float, float]] = []
    cursor = 0.0
    for s, e in silences:
        if s > cursor:
            kept.append((round(cursor, 3), round(s, 3)))
        cursor = max(cursor, e)
    if cursor < total_duration:
        kept.append((round(cursor, 3), round(total_duration, 3)))
    return kept


def sync_subtitles_to_segments(
    subtitles: List[Dict[str, Any]],
    kept_segments: Optional[List[Tuple[float, float]]] = None,
    offset_seconds: float = 0.0,
) -> List[Dict[str, Any]]:
    """Re-aligns subtitle timecodes after silence removal or global offset adjustment."""
    if not kept_segments:
        synced = []
        for sub in subtitles:
            start = max(0.0, round(float(sub.get("start", 0.0)) + offset_seconds, 3))
            end = max(start + 0.2, round(float(sub.get("end", start + 2.0)) + offset_seconds, 3))
            synced.append({**sub, "start": start, "end": end})
        return synced

    # Map original timestamps onto concatenated timeline of kept_segments
    timeline_map: List[Tuple[float, float, float]] = []
    new_cursor = 0.0
    for seg_start, seg_end in kept_segments:
        timeline_map.append((seg_start, seg_end, new_cursor))
        new_cursor += seg_end - seg_start

    def map_time(t: float) -> float:
        for seg_start, seg_end, mapped_start in timeline_map:
            if seg_start <= t <= seg_end:
                return mapped_start + (t - seg_start)
            if t < seg_start:
                return mapped_start
        return new_cursor

    synced = []
    for sub in subtitles:
        orig_s = float(sub.get("start", 0.0))
        orig_e = float(sub.get("end", orig_s + 2.0))
        new_s = max(0.0, round(map_time(orig_s) + offset_seconds, 3))
        new_e = max(new_s + 0.2, round(map_time(orig_e) + offset_seconds, 3))
        synced.append({**sub, "start": new_s, "end": new_e})
    return synced


@serialized_media
def remove_silence(input_video: str, output_video: str, noise_db: str = "-35dB", duration: float = .4):
    analysis = subprocess.run(["ffmpeg", "-hide_banner", "-i", input_video, "-af",
        f"silencedetect=noise={noise_db}:d={duration}", "-f", "null", "-"], capture_output=True, text=True, timeout=120)
    if analysis.returncode:
        return {"success": False, "error": analysis.stderr[-500:], "kept_segments": []}
    total = float(json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", input_video], timeout=10))["format"]["duration"])
    kept = parse_silence_intervals(analysis.stderr, total)
    if not kept or len(kept) > 128:
        return {"success": False, "error": "No audible segments or too many cuts for automatic processing", "kept_segments": kept}
    os.makedirs(os.path.dirname(os.path.abspath(output_video)), exist_ok=True)
    if len(kept) == 1 and kept[0][0] == 0 and abs(kept[0][1]-total) < .01:
        command = ["ffmpeg", "-v", "error", "-y", "-i", input_video, "-c", "copy", output_video]
    else:
        filters, inputs = [], []
        for index, (start, end) in enumerate(kept):
            filters.append(f"[0:v]trim=start={start}:end={end},setpts=PTS-STARTPTS[v{index}]")
            filters.append(f"[0:a]atrim=start={start}:end={end},asetpts=PTS-STARTPTS,afade=t=in:d=0.01,afade=t=out:st={max(0,end-start-.01)}:d=0.01[a{index}]")
            inputs += [f"[v{index}]", f"[a{index}]"]
        filters.append("".join(inputs)+f"concat=n={len(kept)}:v=1:a=1[v][a]")
        command = ["ffmpeg", "-v", "error", "-y", "-i", input_video, "-filter_complex", ";".join(filters),
                   "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", output_video]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    return {"success": result.returncode == 0 and os.path.isfile(output_video), "error": result.stderr[-500:], "kept_segments": kept, "total_duration": total}


@serialized_media
def upscale_video(input_video: str, output_video: str, resolution: str = "1080p") -> str:
    """Upscales video using FFmpeg lanczos filter to 720p, 1080p, 2K, or 4K."""
    w, h = RESOLUTION_MAP.get(resolution, (1920, 1080))
    cmd = [
        "ffmpeg", "-y", "-i", input_video,
        "-vf", f"scale=w={w}:h={h}:flags=lanczos",
        "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac",
        output_video,
    ]
    subprocess.run(cmd, check=False)
    return output_video


def scan_watch_folders() -> Dict[str, List[str]]:
    """Scans Google Flow and Flow Music watch folders for newly generated assets."""
    os.makedirs(WATCH_FLOW, exist_ok=True)
    os.makedirs(WATCH_MUSIC, exist_ok=True)
    flow_files = sorted(
        f for f in os.listdir(WATCH_FLOW) if f.lower().endswith((".mp4", ".mov", ".webm", ".mkv"))
    )
    music_files = sorted(
        f for f in os.listdir(WATCH_MUSIC) if f.lower().endswith((".mp3", ".wav", ".aac", ".m4a", ".flac"))
    )
    return {"flow_clips": flow_files, "music_tracks": music_files}


def _clamp_subtitles_to_duration(subtitles: List[Dict[str, Any]], max_duration: float) -> List[Dict[str, Any]]:
    """Clamps subtitle timestamps to [0, max_duration] while preserving start < end."""
    if max_duration <= 0.1:
        return [dict(sub) for sub in subtitles]
    limit = round(float(max_duration), 3)
    clamped = []
    for sub in subtitles:
        start = max(0.0, float(sub.get("start", 0.0)))
        end = float(sub.get("end", start + 0.2))
        end = min(end, limit)
        if start >= end:
            start = max(0.0, round(end - 0.1, 3))
        clamped.append({**sub, "start": round(start, 3), "end": round(end, 3)})
    return clamped


def _probe_min_duration(video_path: str, fallback: float) -> float:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=duration:format=duration", "-of", "json", video_path],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if probe.returncode:
        return fallback
    data = json.loads(probe.stdout)
    candidates = []
    fmt_dur = data.get("format", {}).get("duration")
    if fmt_dur:
        candidates.append(float(fmt_dur))
    for stream in data.get("streams", []):
        if stream.get("duration"):
            candidates.append(float(stream["duration"]))
    return min(candidates) if candidates else fallback


def _fcpxml_rational(seconds: float, fps: int = 30) -> str:
    """Formats seconds as a frame-aligned FCPXML rational time string (100/3000s base)."""
    frames = max(0, int(round(float(seconds) * fps)))
    return f"{frames * 100}/{fps * 100}s"


def export_davinci_fcpxml(project_id: str, title: str, subtitles: List[Dict[str, Any]], resolution: str = "1080p") -> str:
    """Generates a DaVinci Resolve compatible FCPXML 1.9 timeline string."""
    w, h = RESOLUTION_MAP.get(resolution, (1920, 1080))
    title = escape(title, quote=True)
    project_id = escape(project_id, quote=True)
    markers = []
    max_sec = 60.0
    for idx, sub in enumerate(subtitles, 1):
        start = max(0.0, float(sub.get("start", 0.0)))
        end = max(start + 0.1, float(sub.get("end", start + 1.0)))
        max_sec = max(max_sec, end + 1.0)
        text = escape(str(sub.get("text", "")), quote=True)
        markers.append(
            f'      <marker start="{_fcpxml_rational(start)}" duration="100/3000s" value="Sub {idx}: {text}"/>'
        )
    timeline_dur = _fcpxml_rational(max_sec)
    markers_xml = "\n".join(markers)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9">
  <resources>
    <format id="r1" name="FFVideoFormat{resolution}" width="{w}" height="{h}" frameDuration="100/3000s"/>
  </resources>
  <library>
    <event name="FlowForge_{project_id}">
      <project name="{title}">
        <sequence format="r1" duration="{timeline_dur}">
          <spine>
            <gap name="Timeline" offset="0s" duration="{timeline_dur}">
{markers_xml}
            </gap>
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>
"""


def _format_srt_time(seconds: float) -> str:
    total, ms = divmod(max(0, int(round(seconds * 1000))), 1000)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt_file(subtitles: List[Dict[str, Any]], srt_path: str) -> str:
    """Writes subtitles list to an SRT file."""
    lines = []
    for idx, sub in enumerate(subtitles, 1):
        start = _format_srt_time(float(sub.get("start", 0.0)))
        end = _format_srt_time(float(sub.get("end", 2.0)))
        text = str(sub.get("text", "")).strip()
        lines.append(f"{idx}\n{start} --> {end}\n{text}\n")
    os.makedirs(os.path.dirname(srt_path), exist_ok=True)
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return srt_path


def _has_audio_stream(video_path: str) -> bool:
    """Checks via ffprobe whether the media file contains an audio stream."""
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "json", video_path],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10,
        )
        info = json.loads(proc.stdout or "{}")
        return len(info.get("streams", [])) > 0
    except Exception:
        return False


ALLOWED_WHISPER_MODELS = ("tiny", "base", "small")


def resolve_whisper_model(model_size: Optional[str] = None) -> str:
    chosen = (model_size or os.getenv("WHISPER_MODEL_SIZE", "tiny")).strip().lower()
    if chosen not in ALLOWED_WHISPER_MODELS:
        raise ValueError(f"Unsupported Whisper model_size '{chosen}'. Allowed: {', '.join(ALLOWED_WHISPER_MODELS)}")
    return chosen


@serialized_media
def transcribe_video_to_subtitles(
    video_path: str,
    model_size: Optional[str] = None,
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """Extracts subtitles from video/audio using local faster-whisper."""
    if not os.path.exists(video_path):
        return {"success": False, "subtitles": [], "error": "Video file not found"}
    resolved_model = resolve_whisper_model(model_size)
    model = None
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(resolved_model, device="cpu", compute_type="int8")
        segments, info = model.transcribe(video_path, language=language, vad_filter=True)
        subs = []
        for idx, seg in enumerate(segments, 1):
            text = (seg.text or "").strip()
            if text:
                subs.append({
                    "id": idx,
                    "start": round(float(seg.start), 2),
                    "end": round(float(seg.end), 2),
                    "text": text,
                    "speaker": "narrator",
                })
        return {
            "success": True,
            "subtitles": subs,
            "model_size": resolved_model,
            "language": getattr(info, "language", language or "auto"),
        }
    except Exception as e:
        return {"success": False, "subtitles": [], "model_size": resolved_model, "error": str(e)}
    finally:
        if model is not None:
            del model
        gc.collect()


def run_ffmpeg_with_progress(
    cmd: List[str],
    total_duration: float,
    job_id: Optional[str] = None,
    max_retries: int = 3,
    on_progress: Optional[Callable[[int], None]] = None,
) -> subprocess.CompletedProcess:
    """Runs FFmpeg with -progress pipe:1 parsing (0-100%) and exponential backoff retries (1s, 2s, 4s)."""
    # Insert global progress flags right after ["ffmpeg", "-y"]
    progress_cmd = cmd[:2] + ["-progress", "pipe:1", "-nostats"] + cmd[2:]
    total_us = max(1.0, total_duration * 1_000_000.0)
    last_stderr = ""

    for attempt in range(max_retries + 1):
        # A file avoids stderr pipe backpressure while stdout streams progress.
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as error_log:
            proc = subprocess.Popen(
                progress_cmd, stdout=subprocess.PIPE, stderr=error_log,
                text=True, bufsize=1,
            )
            last_update = 0.0
            try:
                if proc.stdout:
                    for line in proc.stdout:
                        if line.startswith("out_time_us="):
                            try:
                                us = float(line.split("=", 1)[1])
                            except ValueError:
                                continue
                            pct = min(99, max(1, int((us / total_us) * 100)))
                            now = time.monotonic()
                            if now - last_update >= 1.0:
                                last_update = now
                                if on_progress:
                                    on_progress(pct)
                                elif job_id:
                                    from .db import update_job
                                    update_job(job_id, status="processing", progress=pct)
                rc = proc.wait()
            except BaseException:
                proc.kill()
                proc.wait()
                raise
            finally:
                if proc.stdout:
                    proc.stdout.close()
            error_log.seek(0)
            stderr_out = error_log.read()
        if rc == 0:
            if on_progress:
                on_progress(99)
            elif job_id:
                from .db import update_job
                update_job(job_id, status="processing", progress=99)
            return subprocess.CompletedProcess(progress_cmd, 0, stdout="", stderr=stderr_out)

        last_stderr = stderr_out
        if attempt < max_retries:
            time.sleep(2 ** attempt)  # 1s, 2s exponential backoff

    return subprocess.CompletedProcess(progress_cmd, 1, stdout="", stderr=last_stderr)


def render_project_video(
    project_id: str,
    subtitles: List[Dict[str, Any]],
    overlay: Optional[Dict[str, Any]] = None,
    resolution: str = "1080p",
    output_dir: Optional[str] = None,
    source_video_path: Optional[str] = None,
    ducking_enabled: bool = True,
    ducking_threshold: float = 0.03,
    ducking_ratio: float = 6.0,
    bgm_volume: float = 0.35,
    job_id: Optional[str] = None,
    corrections: Optional[Dict[str, Any]] = None,
    reference: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Renders final MP4 video with uploaded/watch-folder clip, BGM sidechaincompress ducking, subtitles, and upscale."""
    corrections = corrections or {}
    reference = reference or {}
    subtitles = [dict(sub) for sub in subtitles]
    if corrections.get("resync_subtitles") and reference.get("subtitles"):
        refs = reference["subtitles"]
        if len(refs) == len(subtitles) and all(str(a.get("text", "")).strip() == str(b.get("text", "")).strip() for a,b in zip(subtitles, refs)):
            subtitles = [{**sub, "start": ref["start"], "end": ref["end"]} for sub, ref in zip(subtitles, refs)]
    out_dir = output_dir or OUTPUT_VIDEOS
    os.makedirs(out_dir, exist_ok=True)
    output_video = os.path.join(out_dir, f"{project_id}.mp4")
    w, h = RESOLUTION_MAP.get(resolution, (1920, 1080))

    max_end = max((float(s.get("end", 2.0)) for s in subtitles), default=5.0)
    duration = max(5.0, round(max_end + 0.5, 2))

    watch = scan_watch_folders()
    if source_video_path and os.path.exists(source_video_path):
        primary_clip = source_video_path
    elif watch["flow_clips"]:
        primary_clip = os.path.join(WATCH_FLOW, watch["flow_clips"][0])
    else:
        primary_clip = None

    has_music = len(watch["music_tracks"]) > 0
    source_has_audio = bool(primary_clip and _has_audio_stream(primary_clip))

    if primary_clip:
        if corrections.get("remove_silence") and source_has_audio:
            normalized_source = primary_clip
            if corrections.get("normalize_audio"):
                normalized_source = os.path.join(out_dir, f"{project_id}_pre_normalized.mp4")
                normalized = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", primary_clip, "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1:LRA=11", "-c:a", "aac", normalized_source], capture_output=True, text=True, timeout=120)
                if normalized.returncode:
                    return {"success": False, "stderr": normalized.stderr[-500:]}
            trimmed_path = os.path.join(out_dir, f"{project_id}_trimmed.mp4")
            trimmed = remove_silence(normalized_source, trimmed_path)
            if not trimmed["success"]:
                return {"success": False, "stderr": trimmed["error"]}
            primary_clip = trimmed_path
            subtitles = sync_subtitles_to_segments(subtitles, trimmed["kept_segments"])
            if reference.get("subtitles"):
                reference = {**reference, "subtitles": sync_subtitles_to_segments(reference["subtitles"], trimmed["kept_segments"])}
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", primary_clip], capture_output=True, text=True, timeout=10)
        if probe.returncode:
            return {"success": False, "stderr": probe.stderr[-500:]}
        duration = float(json.loads(probe.stdout)["format"]["duration"])
        if corrections.get("remove_silence"):
            duration = _probe_min_duration(primary_clip, duration)
            subtitles = _clamp_subtitles_to_duration(subtitles, duration)
            if reference.get("subtitles"):
                reference = {**reference, "subtitles": _clamp_subtitles_to_duration(reference["subtitles"], duration)}

    srt_path = os.path.join(out_dir, f"{project_id}.srt")
    write_srt_file(subtitles, srt_path)

    from .subtitle_renderer import write_ass, filter_path
    ass_path = os.path.join(out_dir, f"{project_id}.ass")
    layout = write_ass(ass_path, subtitles, overlay, w, h, FONTS_DIR, safe=bool(corrections.get("safe_subtitles")), duration=duration)
    vf_parts = [f"scale=w={w}:h={h}:flags=lanczos"]
    if layout["event_count"]:
        vf_parts.append(f"ass=filename='{filter_path(ass_path)}':fontsdir='{filter_path(FONTS_DIR)}'")
    vf = ",".join(vf_parts)

    cmd = ["ffmpeg", "-y"]
    if primary_clip:
        cmd += ["-t", str(duration), "-i", primary_clip]
    else:
        cmd += ["-f", "lavfi", "-t", str(duration), "-i", f"color=c=0x0f172a:s={w}x{h}:r=30"]

    if has_music:
        music_path = os.path.join(WATCH_MUSIC, watch["music_tracks"][0])
        cmd += ["-stream_loop", "-1", "-t", str(duration), "-i", music_path]
    else:
        cmd += ["-f", "lavfi", "-t", str(duration), "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]

    if source_has_audio and has_music and ducking_enabled:
        fc = (
            f"[1:a]volume={bgm_volume}[bgm];"
            f"[0:a]asplit=2[voice][sc];"
            f"[bgm][sc]sidechaincompress=threshold={ducking_threshold}:ratio={ducking_ratio}:attack=20:release=250[ducked];"
            f"[voice][ducked]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        )
        cmd += ["-filter_complex", fc, "-map", "0:v:0", "-map", "[aout]"]
    elif source_has_audio and has_music:
        fc = f"[1:a]volume={bgm_volume}[bgm];[0:a][bgm]amix=inputs=2:duration=first[aout]"
        cmd += ["-filter_complex", fc, "-map", "0:v:0", "-map", "[aout]"]
    elif source_has_audio:
        cmd += ["-map", "0:v:0", "-map", "0:a:0"]
    else:
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]

    if corrections.get("normalize_audio"):
        normalizer = "loudnorm=I=-14:TP=-1:LRA=11"
        if "-filter_complex" in cmd:
            index = cmd.index("-filter_complex") + 1
            cmd[index] = cmd[index].replace("[aout]", "[pre_normalize]") + f";[pre_normalize]{normalizer}[aout]"
        else:
            cmd += ["-af", normalizer]
    cmd += [
        "-vf", vf,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest",
        output_video,
    ]
    proc = run_ffmpeg_with_progress(cmd, total_duration=duration, job_id=job_id)
    render_ok = proc.returncode == 0 and os.path.exists(output_video)
    if render_ok and corrections.get("remove_silence"):
        actual_duration = _probe_min_duration(output_video, duration)
        duration = actual_duration
        subtitles = _clamp_subtitles_to_duration(subtitles, actual_duration)
        if reference.get("subtitles"):
            reference = {**reference, "subtitles": _clamp_subtitles_to_duration(reference["subtitles"], actual_duration)}

    return {
        **layout,
        "effective_subtitles": subtitles,
        "effective_reference": reference,
        "applied_corrections": dict(corrections),
        "placeholder_source": primary_clip is None,
        "project_id": project_id,
        "output_video": output_video,
        "resolution": resolution,
        "width": w,
        "height": h,
        "duration": duration,
        "ducking_applied": bool(source_has_audio and has_music and ducking_enabled),
        "success": render_ok,
        "stderr": proc.stderr[-400:] if proc.returncode != 0 else "",
    }


def _run_worker_slot(worker_id: str, stop_event):
    from .db import claim_next_render, update_job
    from .main import _execute_render_task
    from .media_guard import media_slot
    while not stop_event.is_set():
        job = claim_next_render(worker_id=worker_id)
        if not job:
            stop_event.wait(1.0)
            continue
        with media_slot(lock_key=job["id"]):
            try:
                _execute_render_task(job["id"], job["render_resolution"])
            except Exception as error:
                update_job(job["id"], status="failed", progress=100, error_message=str(error))


def worker_loop():
    import socket
    import threading
    from .db import init_db, recover_interrupted_renders
    from .media_guard import media_slot, get_max_concurrent_media
    init_db()
    with media_slot():
        recover_interrupted_renders()
    try:
        concurrency = max(1, min(get_max_concurrent_media(), int(os.getenv("FLOWFORGE_WORKER_CONCURRENCY", "2"))))
    except (TypeError, ValueError):
        concurrency = 1
    host = socket.gethostname()[:24]
    print(f"FlowForge durable media worker running (concurrency={concurrency}, host={host})", flush=True)
    heartbeat = os.path.join(os.getenv("DATA_DIR", "/app/data"), "worker.heartbeat")
    stop_event = threading.Event()

    def pulse():
        while not stop_event.is_set():
            with open(heartbeat, "w", encoding="utf-8") as marker:
                marker.write(str(time.time()))
            scan_watch_folders()
            stop_event.wait(5.0)

    threading.Thread(target=pulse, daemon=True).start()
    threads = []
    for idx in range(concurrency):
        wid = f"{host}-{os.getpid()}-w{idx}"
        t = threading.Thread(target=_run_worker_slot, args=(wid, stop_event), daemon=True, name=wid)
        t.start()
        threads.append(t)
    try:
        while not stop_event.is_set():
            time.sleep(1.0)
    except KeyboardInterrupt:
        stop_event.set()
        for t in threads:
            t.join(timeout=5.0)


if __name__ == "__main__":
    worker_loop()
