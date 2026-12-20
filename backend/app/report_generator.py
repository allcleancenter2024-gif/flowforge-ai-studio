import json
import os
from datetime import datetime
from html import escape
from .version import VERSION

OUTPUT_REPORTS_DIR = os.getenv("OUTPUT_REPORTS_DIR", "/app/outputs/reports")
LABELS = {"resolution_sharpness": "해상도 / 선명도", "frame_stability": "블랙 / 정지 구간",
          "audio_loudness": "음량 / 피크", "silence_residue": "잔여 무음", "subtitle_sync": "ASR 기준 자막 타이밍",
          "font_readability": "자막 표시 / 대비"}


def generate_reports(project_id, qc_data=None):
    os.makedirs(OUTPUT_REPORTS_DIR, exist_ok=True)
    path = os.path.join(OUTPUT_REPORTS_DIR, f"{project_id}_qc.json")
    if qc_data is not None:
        data = qc_data
    elif os.path.exists(path):
        with open(path, encoding="utf-8") as source:
            data = json.load(source)
    else:
        data = {"project_id": project_id, "overall_status": "NOT_RUN", "score": None, "metrics": {},
                "measurement_mode": "not_run", "checked_at": datetime.now().isoformat(timespec="seconds"),
                "remediation_guide": "QC 측정 이력이 없습니다. 렌더링 및 QC를 실행하세요."}
    status = data.get("overall_status", "NOT_RUN")
    threshold = data.get("threshold", 70)
    metrics = data.get("metrics", {})
    measurements = data.get("measurements", {})
    def number(value):
        return "확인 필요" if value is None else str(value)
    mode = data.get("measurement_mode", "legacy_unverified")
    if mode == "legacy_unverified":
        status = "NEEDS_REVIEW"
    rows, cards = [], []
    for key, label in LABELS.items():
        value = metrics.get(key)
        state = "확인 필요" if value is None else ("PASS" if value >= threshold else "FAIL")
        if mode in {"simulation", "not_run", "legacy_unverified"}:
            state = "시뮬레이션" if mode == "simulation" else "확인 필요"
        item = measurements.get(key, {})
        evidence = json.dumps(item.get("evidence", {}), ensure_ascii=False, allow_nan=False, indent=2)
        method = item.get("method", "unverified")
        rows.append(f"| {label} | {number(value)} | {state} | {method} |")
        color = "#16a34a" if state == "PASS" else ("#dc2626" if state == "FAIL" else "#b45309")
        percent = 0 if value is None else min(100, max(0, value))
        cards.append(f'<article class="card"><div class="metric-head">{escape(label)} <span style="color:{color}">{escape(state)}</span></div><p class="score">{escape(number(value))}</p><progress max="100" value="{percent}" aria-label="{escape(label)}"></progress><p>측정 방법: {escape(method)}</p><details><summary>측정 근거</summary><pre>{escape(evidence)}</pre></details></article>')
    guide = data.get("remediation_guide", "측정 근거를 확인하세요.")
    causes = data.get("root_causes", [])
    corrections = data.get("applied_corrections", {})
    error_text = json.dumps(data.get("measurement_errors", []), ensure_ascii=False)
    policy_text = json.dumps(data.get("policy", {}), ensure_ascii=False, indent=2)
    notices = ["측정 정책과 표본 범위는 휴리스틱 품질 기준입니다. ASR 참조는 발화 시점 추정치이며 의미·발음 일치의 독립 검증은 아닙니다.",
               "확인 불가 항목이 있으면 최종 PASS를 부여하지 않습니다. 정지 장면이 의도된 영상은 수동 검수가 필요할 수 있습니다."]
    if mode != "measured":
        notices.insert(0, "실제 영상의 측정 완료 판정이 아닙니다. 모드: " + mode)
    md = f"# FlowForge AI Studio — 품질 측정(QC) 보고서\n\n- 버전: {VERSION}\n- 프로젝트: `{project_id}`\n- 최종 판정: **{status}**\n- 평균 점수(측정된 항목): {number(data.get('score'))}\n- 측정 모드: {mode}\n- 측정 일시: {data.get('checked_at', '-')}\n- 재시도: {data.get('retry_count', 0)}/{data.get('max_retries', 3)}\n- 재시도 예약: {bool(data.get('retry_triggered'))}\n\n"
    md += "| 항목 | 점수 | 상태 | 방법 |\n| --- | --- | --- | --- |\n" + "\n".join(rows)
    md += "\n\n## 원인 및 조치\n\n" + guide + "\n\n## 적용한 보정\n\n```json\n" + json.dumps(corrections, ensure_ascii=False, indent=2) + "\n```\n\n## 측정 정책\n\n```json\n" + policy_text + "\n```\n\n## 측정 근거\n\n```json\n" + json.dumps(measurements, ensure_ascii=False, indent=2, allow_nan=False) + "\n```\n\n## 측정 오류\n\n" + error_text + "\n\n## 측정 범위\n\n" + "\n".join("- " + item for item in notices) + "\n"
    badge = "#14532d" if status == "PASS" and mode == "measured" else "#78350f"
    css = "*{box-sizing:border-box}body{margin:0;background:#0b1120;color:#e2e8f0;font:16px/1.65 system-ui,'Malgun Gothic',sans-serif}main{max-width:1100px;margin:auto;padding:clamp(14px,4vw,40px)}h1{font-size:clamp(24px,4vw,36px)}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:16px}.card,.panel{background:#172033;border:1px solid #334155;border-radius:14px;padding:20px;margin-bottom:16px}.score{font-size:26px;font-weight:bold}progress{width:100%}.metric-head{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}.badge{padding:8px 18px;border-radius:30px;display:inline-block}summary{cursor:pointer}p,li{overflow-wrap:anywhere}"
    html = f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QC · {escape(project_id)}</title><style>{css}</style></head><body><main><h1>FlowForge AI Studio — QC 측정 대시보드</h1><p>v{VERSION} · {escape(project_id)} · {escape(mode)}</p><p class="badge" style="background:{badge}">{escape(status)} · {escape(number(data.get("score")))}</p><section class="panel"><h2>판정 범위</h2><ul>' + ''.join(f'<li>{escape(item)}</li>' for item in notices) + '</ul></section><div class="grid">' + ''.join(cards) + '</div><section class="panel"><h2>원인 및 자동 조치</h2><pre>' + escape(guide) + '</pre><h3>적용한 보정</h3><pre>' + escape(json.dumps(corrections, ensure_ascii=False, indent=2)) + '</pre></section><section class="panel"><h2>측정 정책</h2><pre>' + escape(policy_text) + '</pre><h3>측정 오류</h3><pre>' + escape(error_text) + '</pre></section></main></body></html>'
    paths = {}
    import tempfile
    for suffix, content in (("md", md), ("html", html)):
        destination = os.path.join(OUTPUT_REPORTS_DIR, f"{project_id}_report.{suffix}")
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=OUTPUT_REPORTS_DIR, delete=False) as temporary:
            temporary.write(content)
            temporary_path = temporary.name
        os.replace(temporary_path, destination)
        paths[suffix + "_path"] = destination
    return paths
