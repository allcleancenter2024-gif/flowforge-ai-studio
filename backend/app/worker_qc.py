import os
import json
from datetime import datetime
from .media_guard import serialized_media
from .router_hybrid import call_local_lm
from .report_generator import generate_reports
from .qc_measurements import METRIC_KEYS, POLICY, correction_plan, entry, load_context, measure_video

OUTPUT_REPORTS_DIR = os.getenv("OUTPUT_REPORTS_DIR", "/app/outputs/reports")
QC_THRESHOLD = max(0, min(100, int(os.getenv("QC_THRESHOLD", "70"))))
MAX_RETRY_COUNT = max(0, min(3, int(os.getenv("MAX_RETRY_COUNT", "3"))))
LABELS = {
    "resolution_sharpness": "해상도·선명도", "frame_stability": "블랙·정지 구간",
    "audio_loudness": "음량·피크", "silence_residue": "잔여 무음",
    "subtitle_sync": "ASR 기준 자막 타이밍", "font_readability": "자막 표시·대비",
}


def probe_video_metrics(video_path):
    details, _ = measure_video(video_path)
    return {key: item["score"] for key, item in details.items()}


@serialized_media
def run_qc_check(project_id, video_path=None, override_metrics=None, retry_count=0,
                 automatic_retry=False, context=None):
    context = load_context(project_id) if context is None else context
    simulation = override_metrics is not None
    if simulation:
        if set(override_metrics) != set(METRIC_KEYS) or any(type(value) is not int or not 0 <= value <= 100 for value in override_metrics.values()):
            raise ValueError("Six integer QC scores from 0 to 100 are required")
        details = {key: entry(value, "simulation") for key, value in override_metrics.items()}
        errors = []
    else:
        details, errors = measure_video(video_path, context)
    metrics = {key: item["score"] for key, item in details.items()}
    failed = [key for key, value in metrics.items() if value is not None and value < QC_THRESHOLD]
    unverified = [key for key, value in metrics.items() if value is None]
    status = "FAIL" if failed else ("NEEDS_REVIEW" if unverified else "PASS")
    if simulation and status == "PASS":
        status = "SIMULATED"
    numeric = [value for value in metrics.values() if value is not None]
    score = round(sum(numeric)/len(numeric), 1) if numeric else None
    corrections = {} if simulation else correction_plan({key: details[key] for key in failed}, threshold=QC_THRESHOLD)
    eligible = bool(corrections) and status != "PASS" and retry_count < MAX_RETRY_COUNT
    causes = [f"{LABELS[key]} 측정 {metrics[key]}점 (기준 {QC_THRESHOLD})" for key in failed]
    causes += [f"{LABELS[key]} 확인 필요: {details[key]['evidence'].get('reason', 'measurement unavailable')}" for key in unverified]
    guide = "\n".join(causes) if causes else "모든 측정 항목이 설정한 기준을 통과했습니다."
    if corrections:
        guide += "\n자동 보정 후 재측정: " + ", ".join(corrections)
    if simulation:
        guide = "시뮬레이션 결과입니다. 실제 영상 통과 판정이나 자동 재생성을 실행하지 않습니다.\n" + guide
    if causes and os.getenv("QC_LOCAL_DIAGNOSIS", "0") == "1":
        guide += "\n로컬 모델 참고 의견:\n" + call_local_lm("측정된 QC 근거에 한해 해결 방법을 설명하세요.\n" + "\n".join(causes))
    result = {"project_id": project_id, "overall_status": status, "score": score,
              "threshold": QC_THRESHOLD, "retry_count": retry_count, "max_retries": MAX_RETRY_COUNT,
              "retry_triggered": eligible and automatic_retry, "retry_eligible": eligible,
              "checked_at": datetime.now().isoformat(timespec="seconds"), "measurement_mode": "simulation" if simulation else "measured",
              "policy": POLICY, "metrics": metrics, "measurements": details, "measurement_errors": errors,
              "failed_items": failed, "unverified_items": unverified, "root_causes": causes,
              "corrections": corrections, "applied_corrections": (context.get("render") or {}).get("applied_corrections", {}),
              "remediation_guide": guide}
    persist_qc_result(result)
    return result


def persist_qc_result(result):
    project_id = result["project_id"]
    os.makedirs(OUTPUT_REPORTS_DIR, exist_ok=True)
    destination = os.path.join(OUTPUT_REPORTS_DIR, f"{project_id}_qc.json")
    # Replace a complete snapshot so concurrent readers never see a partial document.
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=OUTPUT_REPORTS_DIR, delete=False) as temporary:
        json.dump(result, temporary, ensure_ascii=False, allow_nan=False, indent=2)
        temporary_path = temporary.name
    os.replace(temporary_path, destination)
    generate_reports(project_id, result)
    return result
