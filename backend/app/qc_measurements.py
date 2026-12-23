"""Measured QC evidence. Missing references remain explicitly unverified."""
import json
import math
import os
import re
import subprocess
from statistics import median

from .media_guard import serialized_media
from .subtitle_renderer import filter_path

METRIC_KEYS = ("resolution_sharpness", "frame_stability", "audio_loudness", "silence_residue", "subtitle_sync", "font_readability")
DEFAULT_POLICY = {"target_lufs": -14.0, "max_true_peak_dbtp": -1.0, "silence_db": -35,
                  "silence_min_seconds": .4, "max_silence_ratio": .10,
                  "max_bad_frame_ratio": .05, "sync_tolerance_seconds": .3,
                  "min_laplacian_variance": 80.0, "min_text_contrast": 4.5}

POLICY_PRESETS = {
    "default": {
        "label": "표준 균형 (Default)",
        "description": "일반 유튜브·편집 영상용 기본 실측 임계값",
        "policy": dict(DEFAULT_POLICY),
    },
    "youtube_vlog": {
        "label": "유튜브 브이로그 (Vlog / 보케)",
        "description": "아웃포커싱 배경과 자연스러운 호흡을 허용하도록 선명도·무음 기준 완화",
        "policy": {**DEFAULT_POLICY, "min_laplacian_variance": 55.0, "silence_min_seconds": 0.55, "sync_tolerance_seconds": 0.35},
    },
    "lecture_slides": {
        "label": "PPT 강연 · 화면 녹화",
        "description": "정지 슬라이드 및 단색 화면 오탐 방지를 위해 정지 프레임·선명도·무음 기준 완화",
        "policy": {**DEFAULT_POLICY, "min_laplacian_variance": 40.0, "max_bad_frame_ratio": 0.25, "silence_db": -40, "silence_min_seconds": 0.7},
    },
    "shorts_podcast": {
        "label": "쇼츠 · 팟캐스트 (음성 중심)",
        "description": "타이트한 무음 컷과 팟캐스트/음성 기준 라우드니스(-16 LUFS) 적용",
        "policy": {**DEFAULT_POLICY, "target_lufs": -16.0, "silence_min_seconds": 0.35, "max_silence_ratio": 0.08, "min_text_contrast": 4.5},
    },
}


def get_policy_path(policy_path=None):
    return policy_path or os.getenv("QC_POLICY_PATH") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "config",
        "qc_policy.json",
    )


_POLICY_CACHE = {"key": None, "policy": None}


def load_policy(policy_path=None):
    candidate = get_policy_path(policy_path)
    if candidate and os.path.isfile(candidate):
        try:
            st = os.stat(candidate)
            cache_key = (candidate, st.st_mtime_ns, st.st_size)
            if _POLICY_CACHE["key"] == cache_key and _POLICY_CACHE["policy"] is not None:
                return dict(_POLICY_CACHE["policy"])
            policy = dict(DEFAULT_POLICY)
            with open(candidate, encoding="utf-8") as fh:
                overrides = json.load(fh)
            if isinstance(overrides, dict):
                for key, default_val in DEFAULT_POLICY.items():
                    if key in overrides and isinstance(overrides[key], (int, float)) and not isinstance(overrides[key], bool):
                        policy[key] = type(default_val)(overrides[key])
            _POLICY_CACHE["key"] = cache_key
            _POLICY_CACHE["policy"] = dict(policy)
            return policy
        except (OSError, ValueError):
            pass
    return dict(DEFAULT_POLICY)


def _detect_preset_name(policy):
    for name, item in POLICY_PRESETS.items():
        if all(policy.get(k) == v for k, v in item["policy"].items()):
            return name
    return "custom"


def get_active_policy_info(policy_path=None):
    loaded = load_policy(policy_path)
    POLICY.clear()
    POLICY.update(loaded)
    return {
        "preset": _detect_preset_name(loaded),
        "policy_path": get_policy_path(policy_path),
        "policy": dict(loaded),
    }


def save_policy(preset=None, overrides=None, policy_path=None):
    if preset is not None and preset not in POLICY_PRESETS:
        raise ValueError(f"Unknown QC policy preset: {preset}")
    base = dict(POLICY_PRESETS[preset]["policy"]) if preset else load_policy(policy_path)
    if overrides:
        if not isinstance(overrides, dict):
            raise ValueError("overrides must be a mapping")
        for key, value in overrides.items():
            if key not in DEFAULT_POLICY:
                raise ValueError(f"Unknown QC policy key: {key}")
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
                raise ValueError(f"Invalid numeric value for {key}")
            base[key] = type(DEFAULT_POLICY[key])(value)
    target_path = get_policy_path(policy_path)
    parent = os.path.dirname(target_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    detected = _detect_preset_name(base)
    payload = {
        "_comment": "FlowForge AI Studio QC policy thresholds (v1.6). Override path via QC_POLICY_PATH env var.",
        "_preset": detected,
        **base,
    }
    tmp_path = target_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp_path, target_path)
    POLICY.clear()
    POLICY.update(base)
    return {"preset": detected, "policy_path": target_path, "policy": dict(base)}


POLICY = load_policy()


def run(command, timeout=120, binary=False):
    result = subprocess.run(command, capture_output=True, text=not binary, timeout=timeout)
    if result.returncode:
        error = result.stderr.decode(errors="replace") if binary else result.stderr
        raise RuntimeError(error[-1200:])
    return result


def intervals(log, start_key, end_key, duration):
    active = None
    spans = []
    pattern = rf"(?:{re.escape(start_key)}|{re.escape(end_key)})\s*[:=]\s*(-?[0-9.]+)"
    for match in re.finditer(pattern, log):
        value = max(0., min(duration, float(match.group(1))))
        if match.group(0).startswith(start_key):
            active = value
        elif active is not None:
            if value > active:
                spans.append((active, value))
            active = None
    if active is not None and active < duration:
        spans.append((active, duration))
    return spans


def union_seconds(spans):
    result = []
    for start, end in sorted(spans):
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return sum(end - start for start, end in result)


def grade_ratio(value, limit):
    return round(max(0, 100 - 30 * value / limit))


def entry(score, method, **evidence):
    return {"score": score, "status": "unverified" if score is None else "measured",
            "method": method, "evidence": evidence}


def load_context(project_id):
    output = os.getenv("OUTPUT_VIDEOS_DIR", "/app/outputs/videos")
    root = os.getenv("PROJECTS_DIR", os.path.join(os.path.dirname(output), "projects"))
    project_dir = os.path.join(root, project_id)
    def read(name):
        try:
            with open(os.path.join(project_dir, name), encoding="utf-8") as source:
                return json.load(source)
        except (OSError, ValueError):
            return {}
    reference = read("transcription_reference.json")
    if reference:
        try:
            source_stat = os.stat(reference["source_path"])
            if source_stat.st_size != reference["source_size"] or source_stat.st_mtime_ns != reference["source_mtime_ns"]:
                reference = {}
        except (OSError, KeyError):
            reference = {}
    return {"target_resolution": read("meta.json").get("target_resolution"),
            "subtitles": read("subtitles.json").get("subtitles", []),
            "reference": reference, "render": read("render_manifest.json")}


def subtitle_timing(subtitles, reference, duration):
    if not subtitles:
        return entry(None, "asr_reference", reason="no_subtitles")
    refs = reference.get("subtitles", []) if reference else []
    if not refs or reference.get("origin") != "faster-whisper":
        return entry(None, "asr_reference", reason="independent_asr_timing_required")
    if len(subtitles) != len(refs) or any(str(a.get("text", "")).strip() != str(b.get("text", "")).strip() for a, b in zip(subtitles, refs)):
        return entry(None, "asr_reference", reason="reference_text_or_segment_mismatch")
    errors = []
    for sub, ref in zip(subtitles, refs):
        start, end = float(sub["start"]), float(sub["end"])
        if not 0 <= start < end <= duration + .1:
            return entry(0, "asr_reference", reason="invalid_or_out_of_video_timing")
        errors.extend((abs(start-float(ref["start"])), abs(end-float(ref["end"]))))
    mean_error = sum(errors) / len(errors)
    return entry(grade_ratio(mean_error, POLICY["sync_tolerance_seconds"]), "asr_reference",
                 mean_boundary_error_seconds=round(mean_error, 4), reference_segments=len(refs),
                 limitation="ASR timing estimate; not independently verified phonetic ground truth")


def font_pixels(video_path, manifest, width, height, duration):
    import cv2
    import numpy as np
    if not manifest.get("ass_path") or not os.path.isfile(manifest["ass_path"]):
        return entry(None, "rendered_glyph_mask", reason="render_manifest_required")
    if not manifest.get("event_count"):
        return entry(None, "rendered_glyph_mask", reason="no_text_events")
    if manifest.get("layout_issues"):
        return entry(0, "rendered_glyph_mask", issues=manifest["layout_issues"])
    size = manifest.get("font_size", 0)
    scores = [min(100, round(100 * size / max(18, height * .025)))]
    samples = []
    times = [point for point in manifest.get("sample_times", []) if 0 <= point < duration]
    if not times:
        return entry(0, "rendered_glyph_mask", reason="text_outside_video_duration")
    capture = cv2.VideoCapture(video_path)
    try:
        for point in times[:8]:
            graph = (f"setpts=PTS+{point}/TB,subtitles=filename='{filter_path(manifest['ass_path'])}'"
                     f":fontsdir='{filter_path(manifest['fonts_dir'])}':force_style='PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H00000000'")
            result = run(["ffmpeg", "-hide_banner", "-threads", "1", "-filter_threads", "1", "-f", "lavfi", "-i", f"color=black:s={width}x{height}:d=0.04", "-vf", graph,
                          "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"], timeout=15, binary=True)
            logs = result.stderr.decode(errors="replace")
            if re.search(r"failed to find any fallback|fontselect:.*failed|Glyph .*not found", logs, re.I):
                return entry(None, "rendered_glyph_mask", reason="font_glyph_coverage_unverified")
            if len(result.stdout) != width * height:
                raise RuntimeError("incomplete glyph mask")
            mask = np.frombuffer(result.stdout, dtype=np.uint8).reshape(height, width) > 180
            ys, xs = np.where(mask)
            if not len(xs):
                scores.append(0)
                continue
            capture.set(cv2.CAP_PROP_POS_MSEC, point * 1000)
            ok, frame = capture.read()
            if not ok:
                raise RuntimeError("text sample frame decode failed")
            # Sample actual glyph interiors and adjacent pixels in the encoded frame.
            ring = (cv2.dilate(mask.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & ~mask
            rgb = frame[:, :, ::-1].astype(np.float32) / 255.
            linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
            luma = linear @ np.array([.2126, .7152, .0722])
            foreground = float(np.median(luma[mask]))
            background = float(np.median(luma[ring])) if ring.any() else foreground
            contrast = (max(foreground, background)+.05)/(min(foreground, background)+.05)
            edge = min(int(xs.min()), width-1-int(xs.max()), int(ys.min()), height-1-int(ys.max()))
            score = min(100, round(70 * contrast / POLICY["min_text_contrast"]))
            if edge < 2:
                score = 0
            scores.append(score)
            samples.append({"time": point, "contrast_ratio": round(contrast, 3), "edge_margin_pixels": edge,
                            "glyph_pixels": len(xs)})
    finally:
        capture.release()
    return entry(min(scores), "rendered_glyph_mask", samples=samples, font_size=size,
                 limitation="Samples up to 8 text-event midpoints; geometry/contrast, not semantic readability or OCR")


@serialized_media
def measure_video(video_path, context=None):
    context = context or {}
    details = {key: entry(None, "unavailable", reason="measurement_not_run") for key in METRIC_KEYS}
    errors = []
    if not video_path or not os.path.isfile(video_path):
        return {key: entry(0, "file_probe", reason="video_missing") for key in METRIC_KEYS}, ["video_missing"]
    try:
        info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", video_path], timeout=10).stdout)
        videos = [item for item in info.get("streams", []) if item.get("codec_type") == "video"]
        audios = [item for item in info.get("streams", []) if item.get("codec_type") == "audio"]
        if not videos:
            raise ValueError("video_stream_missing")
        duration = float(info.get("format", {}).get("duration", 0))
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("invalid_duration")
        width, height = int(videos[0]["width"]), int(videos[0]["height"])
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.TimeoutExpired) as error:
        return {key: entry(0, "file_probe", reason="invalid_video") for key in METRIC_KEYS}, [str(error)]
    try:
        import cv2
        samples = []
        capture = cv2.VideoCapture(video_path)
        try:
            for index in range(min(30, max(1, math.ceil(duration)))):
                capture.set(cv2.CAP_PROP_POS_MSEC, duration * (index+.5) / min(30, max(1, math.ceil(duration))) * 1000)
                ok, frame = capture.read()
                if not ok:
                    continue
                crop = frame[height//6:height*4//5, width//10:width*9//10]
                if crop.shape[1] > 1280:
                    crop = cv2.resize(crop, (1280, round(crop.shape[0]*1280/crop.shape[1])))
                samples.append(float(cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()))
        finally:
            capture.release()
        if not samples:
            raise ValueError("no_decodable_samples")
        from .worker_media import RESOLUTION_MAP
        expected = RESOLUTION_MAP.get((context.get("render") or {}).get("resolution") or context.get("target_resolution"))
        sharpness = median(samples)
        score = min(100, round(100 * sharpness / POLICY["min_laplacian_variance"]))
        if expected and (width, height) != expected:
            score = 0
        details["resolution_sharpness"] = entry(score, "ffprobe_and_laplacian", width=width, height=height,
            expected_dimensions=list(expected) if expected else None, laplacian_variance=round(sharpness, 4), sampled_frames=len(samples),
            limitation="Content-dependent sharpness threshold; sampled center excludes top/bottom text bands")
    except (ImportError, RuntimeError, ValueError, OSError) as error:
        errors.append("sharpness: " + str(error))
    try:
        log = run(["ffmpeg", "-hide_banner", "-i", video_path, "-map", "0:v:0", "-vf",
                   "blackdetect=d=0.1:pix_th=0.10,freezedetect=n=-50dB:d=1", "-an", "-f", "null", "-"]).stderr
        black = intervals(log, "black_start", "black_end", duration)
        freeze = intervals(log, "freeze_start", "freeze_end", duration)
        ratio = union_seconds(black+freeze)/duration
        details["frame_stability"] = entry(grade_ratio(ratio, POLICY["max_bad_frame_ratio"]), "blackdetect_and_freezedetect",
            black_intervals=black, freeze_intervals=freeze, bad_frame_duration_ratio=round(ratio, 5), duration_seconds=duration,
            limitation="Intentional still scenes also trigger freeze detection; dropped-frame reconstruction is not inferred")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        errors.append("frames: " + str(error))
    if not audios:
        details["audio_loudness"] = entry(0, "stream_probe", reason="audio_stream_missing")
        details["silence_residue"] = entry(0, "stream_probe", reason="audio_stream_missing")
    else:
        try:
            log = run(["ffmpeg", "-hide_banner", "-i", video_path, "-map", "0:a:0", "-af",
                "silencedetect=noise=-35dB:d=0.4,loudnorm=I=-14:TP=-1:LRA=11:print_format=json", "-vn", "-f", "null", "-"]).stderr
            match = re.search(r'\{\s*"input_i".*?\}', log, re.S)
            if not match:
                raise ValueError("loudnorm_measurement_missing")
            loudness = json.loads(match.group())
            integrated, peak = float(loudness["input_i"]), float(loudness["input_tp"])
            if not math.isfinite(integrated) or not math.isfinite(peak):
                details["audio_loudness"] = entry(0, "ebu_r128_loudnorm", reason="silent_or_unmeasurable_audio", integrated_lufs=None, true_peak_dbtp=None)
            else:
                deviation = abs(integrated - POLICY["target_lufs"])
                score = min(grade_ratio(deviation, 3), grade_ratio(max(0, peak+1), 1))
                details["audio_loudness"] = entry(score, "ebu_r128_loudnorm", integrated_lufs=integrated, true_peak_dbtp=peak, deviation_lu=round(deviation, 3))
            silence = intervals(log, "silence_start", "silence_end", duration)
            ratio = union_seconds(silence)/duration
            details["silence_residue"] = entry(grade_ratio(ratio, POLICY["max_silence_ratio"]), "silencedetect",
                silence_intervals=silence, silence_ratio=round(ratio, 5), duration_seconds=duration)
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            errors.append("audio: " + str(error))
    manifest = context.get("render") or {}
    subtitles = manifest.get("effective_subtitles", context.get("subtitles", []))
    reference = manifest.get("effective_reference", context.get("reference", {}))
    try:
        details["subtitle_sync"] = subtitle_timing(subtitles, reference, duration)
    except (TypeError, ValueError, KeyError) as error:
        errors.append("subtitles: " + str(error))
    try:
        details["font_readability"] = font_pixels(video_path, manifest, width, height, duration)
    except (ImportError, OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        errors.append("font: " + str(error))
    return details, errors


def correction_plan(details, threshold=70):
    corrections = {}
    for key, item in details.items():
        if item["score"] is None or item["score"] >= threshold:
            continue
        evidence = item["evidence"]
        if key == "audio_loudness" and evidence.get("integrated_lufs") is not None:
            corrections["normalize_audio"] = True
        elif key == "silence_residue" and 0 < evidence.get("silence_ratio", 0) < .95:
            corrections["remove_silence"] = True
        elif key == "subtitle_sync" and item["method"] == "asr_reference":
            corrections["resync_subtitles"] = True
        elif key == "font_readability" and evidence.get("samples"):
            corrections["safe_subtitles"] = True
    return corrections
