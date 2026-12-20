"""v1.5 T3 Windows EXE Acceptance Verification Harness.

Verifies `dist/FlowForgeAIStudio_v1.4.0.exe` (or latest versioned EXE):
1. `--check` self-test (frozen imports, frontend bundle, FFmpeg detection)
2. Live server startup on custom port (`--no-browser --port 8299`)
3. Health, UI pages (`/`, `/qc.html`, `/review.html`), and `/api/system/dependencies`
4. Korean subtitle synchronous render & QC font legibility check on the EXE server
5. Docker UI download route (`/api/system/download-exe`) check
"""

from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import httpx

ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"
REPORT_DIR = ROOT / "docs" / "reports" / "v1.5.0"
VERSION = (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip()


def _find_exe() -> Path:
    versioned = DIST_DIR / f"FlowForgeAIStudio_v{VERSION}.exe"
    if versioned.exists():
        return versioned
    fallback = DIST_DIR / "FlowForgeAIStudio.exe"
    if fallback.exists():
        return fallback
    raise FileNotFoundError(f"No EXE found in {DIST_DIR}")


def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    exe_path = _find_exe()
    port = 8299
    base = f"http://127.0.0.1:{port}"
    report: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "exe_path": str(exe_path),
        "exe_size_mb": round(exe_path.stat().st_size / (1024 * 1024), 2),
        "test_port": port,
    }

    # 1. --check self-test
    t0 = time.monotonic()
    chk = subprocess.run([str(exe_path), "--check"], capture_output=True, text=True, timeout=60)
    report["check_command"] = {
        "returncode": chk.returncode,
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "stdout": chk.stdout.strip(),
        "stderr": chk.stderr.strip(),
    }

    # 2. Launch EXE server
    proc = subprocess.Popen(
        [str(exe_path), "--no-browser", "--port", str(port)],
        cwd=str(exe_path.parent),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        with httpx.Client(timeout=30) as client:
            started = time.monotonic()
            health = None
            for _ in range(45):
                try:
                    r = client.get(f"{base}/health")
                    if r.status_code == 200:
                        health = r.json()
                        break
                except Exception:
                    pass
                time.sleep(1)
            if not health:
                raise RuntimeError("EXE server did not become healthy within 45s")
            report["startup_seconds"] = round(time.monotonic() - started, 2)
            report["health"] = health

            # 3. UI pages & dependencies
            pages = {}
            for p in ("/", "/qc.html", "/review.html", "/jobs-live.js"):
                pr = client.get(f"{base}{p}")
                pages[p] = pr.status_code
            report["ui_pages"] = pages

            deps = client.get(f"{base}/api/system/dependencies").json()
            report["system_dependencies"] = deps

            # 4. Korean subtitle render test on EXE
            proj = client.post(
                f"{base}/api/projects",
                json={
                    "title": "v1.5 T3 EXE 한글 폰트 검증",
                    "script": "안녕하세요. 윈도우 단독 실행 파일 한글 자막 렌더링 검증입니다.",
                    "target_resolution": "720p",
                },
            ).json()
            pid = proj["project_id"]
            subs = [
                {"start": 0.3, "end": 2.6, "text": "안녕하세요. FlowForge 한글 폰트 검증입니다."},
                {"start": 2.8, "end": 4.8, "text": "윈도우 단독 실행 파일 렌더링 테스트 완료"},
            ]
            client.put(f"{base}/api/projects/{pid}/subtitles", json={"subtitles": subs}).raise_for_status()

            t_ren = time.monotonic()
            ren_resp = client.post(f"{base}/api/projects/{pid}/render", timeout=180)
            ren_elapsed = round(time.monotonic() - t_ren, 2)
            ren_json = ren_resp.json() if ren_resp.status_code == 200 else {"error": ren_resp.text}
            qc_data = ren_json.get("qc") or {}
            font_meas = (qc_data.get("measurements") or {}).get("font_readability", {})
            report["korean_render_test"] = {
                "project_id": pid,
                "http_status": ren_resp.status_code,
                "elapsed_seconds": ren_elapsed,
                "render_success": bool(ren_json.get("render", {}).get("success")),
                "qc_overall_status": qc_data.get("overall_status"),
                "qc_score": qc_data.get("score"),
                "qc_metrics": qc_data.get("metrics"),
                "font_readability_evidence": font_meas,
            }

            # 5. Download route check (both EXE itself and Docker UI on 3100 if running)
            dl_results: Dict[str, Any] = {}
            for name, url in (("exe_local", f"{base}/api/system/download-exe"), ("docker_ui", "http://127.0.0.1:3100/api/system/download-exe")):
                try:
                    with client.stream("GET", url, timeout=15) as sr:
                        first_chunk = next(sr.iter_bytes(chunk_size=1024), b"")
                        dl_results[name] = {
                            "http_status": sr.status_code,
                            "content_disposition": sr.headers.get("content-disposition"),
                            "content_length": sr.headers.get("content-length"),
                            "pe_header_mz": first_chunk[:2] == b"MZ",
                        }
                except Exception as exc:
                    dl_results[name] = {"error": str(exc)}
            report["download_route_check"] = dl_results
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    out_path = REPORT_DIR / "02-windows-exe-results.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "exe": report["exe_path"],
        "size_mb": report["exe_size_mb"],
        "check_rc": report["check_command"]["returncode"],
        "startup_s": report.get("startup_seconds"),
        "ffmpeg_installed": report.get("system_dependencies", {}).get("ffmpeg", {}).get("installed"),
        "korean_render_http": report["korean_render_test"]["http_status"],
        "korean_font_score": (report["korean_render_test"]["qc_metrics"] or {}).get("font_readability"),
        "download_docker": report["download_route_check"].get("docker_ui"),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
