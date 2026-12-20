"""v1.5 T2 End-to-End Verification Harness (User Footage + Synthesized Rehearsal).

Automatically scans `data/input/` for user source videos (mp4/mov/mkv/webm) and
runs the full upload -> Whisper STT -> async render (silence trim + loudnorm +
subtitles) -> QC measurement & auto-correction -> review Range stream pipeline
against the running FlowForge stack.

When `data/input/` does not yet cover the 3 baseline T2 scenarios
(speech+silence, speech+BGM, 10m+ long-form), synthesized FFmpeg+flite fixtures
are generated in a temporary directory and explicitly labeled
`source_type="synthesized_rehearsal"` so user-footage acceptance remains
transparent.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import httpx

ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = ROOT / "data" / "input"
REPORT_DIR = ROOT / "docs" / "reports" / "v1.5.0"
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        text=True,
        timeout=30,
    ).strip()
    return round(float(out), 2)


def _generate_rehearsal_fixtures(work_dir: Path) -> List[Dict[str, Any]]:
    fixtures: List[Dict[str, Any]] = []

    # 1. Speech-focused video with intentional 2.0s silence gap in the middle
    speech_p1 = work_dir / "s1_p1.wav"
    speech_p2 = work_dir / "s1_p2.wav"
    silence_2s = work_dir / "s1_sil.wav"
    speech_wav = work_dir / "speech_silence.wav"
    speech_mp4 = work_dir / "01_speech_with_silence.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "flite=text='Welcome to FlowForge AI Studio quality verification. This first clip tests speech transcription and silence removal.':voice=slt",
            "-ar", "44100", "-ac", "1", str(speech_p1),
        ],
        check=True, timeout=60,
    )
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "2.0",
            str(silence_2s),
        ],
        check=True, timeout=30,
    )
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "flite=text='After a two second pause, speech resumes clearly so silence trimming and subtitle resync can be verified.':voice=slt",
            "-ar", "44100", "-ac", "1", str(speech_p2),
        ],
        check=True, timeout=60,
    )
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-i", str(speech_p1), "-i", str(silence_2s), "-i", str(speech_p2),
            "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[a]",
            "-map", "[a]", str(speech_wav),
        ],
        check=True, timeout=60,
    )
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=24",
            "-i", str(speech_wav), "-shortest",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", str(speech_mp4),
        ],
        check=True, timeout=90,
    )
    fixtures.append({
        "scenario": "speech_with_silence",
        "label": "말 위주 + 무음 2초 구간 (합성 리허설)",
        "source_type": "synthesized_rehearsal",
        "path": speech_mp4,
        "language": "en",
    })

    # 2. Speech + BGM mixed (quiet overall loudness to trigger loudnorm auto-correction)
    bgm_speech = work_dir / "s2_speech.wav"
    bgm_mp4 = work_dir / "02_speech_with_bgm.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "flite=text='This second clip mixes spoken narration with continuous background music at low volume to verify loudness normalization and speech recognition.':voice=slt",
            "-ar", "44100", "-ac", "2", str(bgm_speech),
        ],
        check=True, timeout=60,
    )
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=24",
            "-i", str(bgm_speech),
            "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100",
            "-filter_complex", "[1:a]volume=0.22[v];[2:a]volume=0.04[b];[v][b]amix=inputs=2:duration=first[a]",
            "-map", "0:v", "-map", "[a]", "-shortest",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", str(bgm_mp4),
        ],
        check=True, timeout=90,
    )
    fixtures.append({
        "scenario": "speech_with_bgm",
        "label": "음성 + BGM 혼합·저음량 (합성 리허설)",
        "source_type": "synthesized_rehearsal",
        "path": bgm_mp4,
        "language": "en",
    })

    # 3. 10-minute+ long-form video (605s) with periodic speech segments
    long_phrase = work_dir / "s3_phrase.wav"
    long_mp4 = work_dir / "03_longform_10min.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "flite=text='Long form video segment check. FlowForge Studio processes ten minute timelines reliably with measured quality control.':voice=slt",
            "-ar", "44100", "-ac", "1", str(long_phrase),
        ],
        check=True, timeout=60,
    )
    # Loop the spoken phrase seamlessly to 605 seconds (no long silence gap, tests 10m+ STT + render + QC)
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=24:duration=605",
            "-stream_loop", "-1", "-i", str(long_phrase),
            "-t", "605",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "32", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", str(long_mp4),
        ],
        check=True, timeout=300,
    )
    fixtures.append({
        "scenario": "longform_10min",
        "label": "10분 이상 장편 605초 (합성 리허설)",
        "source_type": "synthesized_rehearsal",
        "path": long_mp4,
        "language": "en",
    })

    return fixtures


def _discover_user_videos() -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    if not INPUT_DIR.exists():
        return found
    for p in sorted(INPUT_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in VIDEO_EXTS:
            found.append({
                "scenario": f"user_{p.stem}",
                "label": f"사용자 원본: {p.name}",
                "source_type": "user_footage",
                "path": p,
                "language": None,
            })
    return found


def _run_one_sample(client: httpx.Client, base_url: str, sample: Dict[str, Any], poll_timeout: int) -> Dict[str, Any]:
    path: Path = sample["path"]
    duration = _probe_duration(path)
    t_total_start = time.monotonic()

    # 1. Create project
    resp = client.post(
        f"{base_url}/api/projects",
        json={
            "title": f"v1.5 E2E [{sample['scenario']}] {path.name}",
            "script": f"E2E verification for {sample['label']}",
            "target_resolution": "720p",
        },
        timeout=30,
    )
    resp.raise_for_status()
    pid = resp.json()["project_id"]

    # 2. Upload video + Whisper STT
    t_upload_start = time.monotonic()
    params: Dict[str, Any] = {"auto_transcribe": "true", "model_size": "tiny"}
    if sample.get("language"):
        params["language"] = sample["language"]
    with path.open("rb") as fh:
        up_resp = client.post(
            f"{base_url}/api/projects/{pid}/upload-video",
            params=params,
            files={"file": (path.name, fh, "video/mp4")},
            timeout=1200,
        )
    up_resp.raise_for_status()
    up_data = up_resp.json()
    upload_stt_sec = round(time.monotonic() - t_upload_start, 2)
    transcription = up_data.get("transcription", {})
    asr_segments = len(transcription.get("subtitles") or [])

    # 3. Queue async render (real worker + QC + auto-correction retries)
    t_render_start = time.monotonic()
    ren_resp = client.post(
        f"{base_url}/api/projects/{pid}/render",
        params={"async_mode": "true"},
        json={},
        timeout=60,
    )
    ren_resp.raise_for_status()

    # 4. Poll job until terminal state
    terminal = {"completed", "needs_manual_review", "failed"}
    job: Dict[str, Any] = {}
    status_trace: List[Dict[str, Any]] = []
    last_key = None
    deadline = time.monotonic() + poll_timeout
    while time.monotonic() < deadline:
        j_resp = client.get(f"{base_url}/api/jobs/{pid}", timeout=30)
        j_resp.raise_for_status()
        job = j_resp.json()
        key = (job.get("status"), job.get("progress"))
        if key != last_key:
            status_trace.append({"status": job.get("status"), "progress": job.get("progress")})
            last_key = key
        if job.get("status") in terminal:
            break
        time.sleep(2)
    else:
        raise TimeoutError(f"Job {pid} ({sample['scenario']}) timed out after {poll_timeout}s")

    render_qc_sec = round(time.monotonic() - t_render_start, 2)
    total_sec = round(time.monotonic() - t_total_start, 2)

    # 5. Fetch QC report
    qc_resp = client.get(f"{base_url}/api/qc/{pid}", timeout=30)
    qc_data = qc_resp.json() if qc_resp.status_code == 200 else {"error": qc_resp.text}

    # 6. Verify Review Range streaming (206 Partial Content)
    range_status = None
    if job.get("status") in ("completed", "needs_manual_review"):
        r_resp = client.get(
            f"{base_url}/api/review/{pid}/stream",
            headers={"Range": "bytes=0-1023"},
            timeout=30,
        )
        range_status = r_resp.status_code

    return {
        "scenario": sample["scenario"],
        "label": sample["label"],
        "source_type": sample["source_type"],
        "file_name": path.name,
        "file_size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        "input_duration_seconds": duration,
        "project_id": pid,
        "upload_and_stt_seconds": upload_stt_sec,
        "render_and_qc_seconds": render_qc_sec,
        "total_seconds": total_sec,
        "asr_success": bool(transcription.get("success")),
        "asr_segments": asr_segments,
        "final_job_status": job.get("status"),
        "retry_count": job.get("retry_count", 0),
        "error_message": job.get("error_message"),
        "qc_overall_status": qc_data.get("overall_status"),
        "qc_score": qc_data.get("score"),
        "qc_metrics": qc_data.get("metrics", {}),
        "unverified_items": qc_data.get("unverified_items", []),
        "applied_corrections": qc_data.get("applied_corrections", []),
        "manual_review_reason": qc_data.get("summary") or job.get("error_message") if job.get("status") == "needs_manual_review" else None,
        "review_range_status": range_status,
        "status_trace": status_trace,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="FlowForge v1.5 T2 E2E verification")
    parser.add_argument("--base-url", default="http://127.0.0.1:3100")
    parser.add_argument("--skip-rehearsal", action="store_true", help="Run only user videos in data/input/")
    parser.add_argument("--poll-timeout", type=int, default=900)
    args = parser.parse_args()

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    user_samples = _discover_user_videos()

    with tempfile.TemporaryDirectory(prefix="flowforge-e2e-v15-") as tmp:
        work_dir = Path(tmp)
        samples = list(user_samples)
        if not args.skip_rehearsal:
            print("Generating 3 synthesized rehearsal fixtures (speech+silence, speech+BGM, 10m+ long-form)...", flush=True)
            samples.extend(_generate_rehearsal_fixtures(work_dir))

        if not samples:
            print("No samples found to verify.", flush=True)
            return 1

        results: List[Dict[str, Any]] = []
        with httpx.Client() as client:
            health = client.get(f"{args.base_url}/health", timeout=10).json()
            print(f"Connected to FlowForge {health.get('version')} at {args.base_url}", flush=True)

            for idx, sample in enumerate(samples, 1):
                print(f"\n[{idx}/{len(samples)}] Running {sample['scenario']} ({sample['source_type']})...", flush=True)
                res = _run_one_sample(client, args.base_url, sample, args.poll_timeout)
                results.append(res)
                print(
                    f"  -> job={res['final_job_status']} qc={res['qc_overall_status']} "
                    f"score={res['qc_score']} retries={res['retry_count']} "
                    f"asr={res['asr_segments']}segs time={res['total_seconds']}s",
                    flush=True,
                )

        summary = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "base_url": args.base_url,
            "api_version": health.get("version"),
            "user_footage_count": len(user_samples),
            "rehearsal_count": len(samples) - len(user_samples),
            "all_terminal_valid": all(
                r["final_job_status"] in ("completed", "needs_manual_review")
                and (r["qc_overall_status"] == "PASS" or bool(r["manual_review_reason"] or r["unverified_items"]))
                for r in results
            ),
            "results": results,
        }
        out_json = REPORT_DIR / "01-e2e-results.json"
        out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nSaved E2E results to {out_json}", flush=True)
        return 0 if summary["all_terminal_valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
