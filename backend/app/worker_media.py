import os
import re
import time
import subprocess
import json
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


def remove_silence(input_video: str, output_video: str, noise_db: str = "-35dB", duration: float = 0.4) -> Dict[str, Any]:
    """Uses FFmpeg silencedetect to detect silence and trim silent segments."""
    cmd = [
        "ffmpeg", "-y", "-i", input_video,
        "-af", f"silencedetect=noise={noise_db}:d={duration}",
        "-f", "null", "-",
    ]
    result = subprocess.run(cmd, stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    dur_match = re.search(r"Duration:\s*(\d+):(\d+):([0-9.]+)", result.stderr or "")
    total_dur = 0.0
    if dur_match:
        h, m, s = int(dur_match.group(1)), int(dur_match.group(2)), float(dur_match.group(3))
        total_dur = h * 3600 + m * 60 + s

    kept = parse_silence_intervals(result.stderr or "", total_dur) if total_dur > 0 else []
    if len(kept) <= 1:
        subprocess.run(["ffmpeg", "-y", "-i", input_video, "-c", "copy", output_video], check=False)
    else:
        select_expr = "+".join(f"between(t,{s},{e})" for s, e in kept)
        vf = f"select='{select_expr}',setpts=N/FRAME_RATE/TB"
        af = f"aselect='{select_expr}',asetpts=N/SR/TB"
        subprocess.run(
            ["ffmpeg", "-y", "-i", input_video, "-vf", vf, "-af", af, "-c:v", "libx264", "-c:a", "aac", output_video],
            check=False,
        )
    return {"kept_segments": kept, "total_duration": total_dur}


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


def export_davinci_fcpxml(project_id: str, title: str, subtitles: List[Dict[str, Any]], resolution: str = "1080p") -> str:
    """Generates a DaVinci Resolve compatible FCPXML timeline string."""
    w, h = RESOLUTION_MAP.get(resolution, (1920, 1080))
    markers = []
    for idx, sub in enumerate(subtitles, 1):
        start = float(sub.get("start", 0.0))
        text = str(sub.get("text", "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        markers.append(f'      <marker start="{start:.2f}s" duration="0.1s" value="Sub {idx}: {text}"/>')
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
        <sequence format="r1">
          <spine>
            <gap name="Timeline" offset="0s" duration="60s">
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
    ms = int(round((seconds - int(seconds)) * 1000))
    total = int(seconds)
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


def transcribe_video_to_subtitles(
    video_path: str,
    model_size: str = "tiny",
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """Extracts subtitles from video/audio using local faster-whisper."""
    if not os.path.exists(video_path):
        return {"success": False, "subtitles": [], "error": "Video file not found"}
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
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
        return {"success": True, "subtitles": subs, "language": getattr(info, "language", language or "auto")}
    except Exception as e:
        return {"success": False, "subtitles": [], "error": str(e)}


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

    for attempt in range(max_retries):
        proc = subprocess.Popen(
            progress_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        last_update = 0.0
        if proc.stdout:
            for line in proc.stdout:
                line = line.strip()
                if line.startswith("out_time_us="):
                    try:
                        us = float(line.split("=", 1)[1])
                        pct = min(99, max(1, int((us / total_us) * 100)))
                        now = time.monotonic()
                        if now - last_update >= 1.0:
                            last_update = now
                            if on_progress:
                                on_progress(pct)
                            elif job_id:
                                from .db import update_job
                                update_job(job_id, status="processing", progress=pct)
                    except ValueError:
                        pass
        stderr_out = proc.stderr.read() if proc.stderr else ""
        rc = proc.wait()
        if rc == 0:
            if on_progress:
                on_progress(99)
            elif job_id:
                from .db import update_job
                update_job(job_id, status="processing", progress=99)
            return subprocess.CompletedProcess(progress_cmd, 0, stdout="", stderr=stderr_out)

        last_stderr = stderr_out
        if attempt < max_retries - 1:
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
) -> Dict[str, Any]:
    """Renders final MP4 video with uploaded/watch-folder clip, BGM sidechaincompress ducking, subtitles, and upscale."""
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

    srt_path = os.path.join(out_dir, f"{project_id}.srt")
    write_srt_file(subtitles, srt_path)

    srt_escaped = srt_path.replace("\\", "/").replace(":", "\\:")
    fonts_escaped = FONTS_DIR.replace("\\", "/").replace(":", "\\:")
    vf_parts = [f"scale=w={w}:h={h}:flags=lanczos"]
    if subtitles:
        vf_parts.append(f"subtitles='{srt_escaped}':fontsdir='{fonts_escaped}'")
    vf = ",".join(vf_parts)

    cmd = ["ffmpeg", "-y"]
    if primary_clip:
        cmd += ["-stream_loop", "-1", "-t", str(duration), "-i", primary_clip]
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

    cmd += [
        "-vf", vf,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest",
        output_video,
    ]
    proc = run_ffmpeg_with_progress(cmd, total_duration=duration, job_id=job_id or project_id)
    if proc.returncode != 0 and subtitles:
        cmd_fallback = [c if c != vf else f"scale=w={w}:h={h}:flags=lanczos" for c in cmd]
        proc = run_ffmpeg_with_progress(cmd_fallback, total_duration=duration, job_id=job_id or project_id)

    return {
        "project_id": project_id,
        "output_video": output_video,
        "resolution": resolution,
        "width": w,
        "height": h,
        "duration": duration,
        "ducking_applied": bool(source_has_audio and has_music and ducking_enabled),
        "success": proc.returncode == 0 and os.path.exists(output_video),
        "stderr": proc.stderr[-400:] if proc.returncode != 0 else "",
    }


if __name__ == "__main__":
    import time
    print("FlowForge Media Worker initialized and running...", flush=True)
    os.makedirs(WATCH_FLOW, exist_ok=True)
    os.makedirs(WATCH_MUSIC, exist_ok=True)
    os.makedirs(FONTS_DIR, exist_ok=True)
    os.makedirs(OUTPUT_VIDEOS, exist_ok=True)
    while True:
        scan_watch_folders()
        time.sleep(10)
