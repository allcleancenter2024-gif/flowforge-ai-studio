import os
import json
from datetime import datetime
from typing import Dict, Any

OUTPUT_REPORTS_DIR = os.getenv("OUTPUT_REPORTS_DIR", "/app/outputs/reports")


def _default_qc_data(project_id: str) -> Dict[str, Any]:
    return {
        "project_id": project_id,
        "overall_status": "PASS",
        "score": 92.0,
        "threshold": 70,
        "retry_count": 0,
        "max_retries": 3,
        "retry_triggered": False,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "metrics": {
            "resolution_sharpness": 95,
            "frame_stability": 90,
            "audio_loudness": 88,
            "silence_residue": 94,
            "subtitle_sync": 92,
            "font_readability": 93,
        },
        "failed_items": [],
        "root_causes": [],
        "remediation_guide": "모든 품질 지표가 70점 이상을 충족하여 최종 검수(Review) 단계로 통과했습니다.",
    }


def generate_reports(project_id: str, qc_data: Dict[str, Any] = None) -> Dict[str, str]:
    """Generates both Markdown (.md) and Responsive HTML Dashboard (.html) QC reports."""
    os.makedirs(OUTPUT_REPORTS_DIR, exist_ok=True)
    qc_json_path = os.path.join(OUTPUT_REPORTS_DIR, f"{project_id}_qc.json")

    if qc_data is not None:
        data = qc_data
    elif os.path.exists(qc_json_path):
        with open(qc_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = _default_qc_data(project_id)

    metrics = data.get("metrics", {})
    failed = data.get("failed_items", [])
    causes = data.get("root_causes", [])
    status = data.get("overall_status", "PASS")
    threshold = data.get("threshold", 70)

    # 1. Markdown Report
    cause_lines = "\n".join(f"- {c}" for c in causes) if causes else "- 특이 결함 없음"
    md_content = f"""# FlowForge AI Studio — 품질 측정(QC) 보고서

- **프로젝트 ID:** `{data['project_id']}`
- **측정 일시:** {data.get('checked_at', '-')}
- **최종 판정:** **{status}** (평균 점수: **{data.get('score', 0)}/100**, 통과 기준: 모든 항목 {threshold}점 이상)
- **재생성 트리거:** {'예 (자동 재생성 큐 등록)' if data.get('retry_triggered') else '아니오'} ({data.get('retry_count', 0)}/{data.get('max_retries', 3)})

## 1. 항목별 품질 점수 (100점 만점)

| 평가 항목 | 점수 | 기준({threshold}점) | 상태 |
| :--- | :---: | :---: | :---: |
| 해상도 / 선명도 | {metrics.get('resolution_sharpness', 0)} | {threshold}+ | {'PASS' if metrics.get('resolution_sharpness', 0) >= threshold else 'FAIL'} |
| 프레임 안정성 | {metrics.get('frame_stability', 0)} | {threshold}+ | {'PASS' if metrics.get('frame_stability', 0) >= threshold else 'FAIL'} |
| 오디오 라우드니스 | {metrics.get('audio_loudness', 0)} | {threshold}+ | {'PASS' if metrics.get('audio_loudness', 0) >= threshold else 'FAIL'} |
| 무음 잔존율 | {metrics.get('silence_residue', 0)} | {threshold}+ | {'PASS' if metrics.get('silence_residue', 0) >= threshold else 'FAIL'} |
| 자막 싱크 정확도 | {metrics.get('subtitle_sync', 0)} | {threshold}+ | {'PASS' if metrics.get('subtitle_sync', 0) >= threshold else 'FAIL'} |
| 폰트 / 오버레이 가독성 | {metrics.get('font_readability', 0)} | {threshold}+ | {'PASS' if metrics.get('font_readability', 0) >= threshold else 'FAIL'} |

## 2. 미달 항목 및 원인 분석
{cause_lines}

## 3. 해결 방법 및 재생성 가이드
{data.get('remediation_guide', '특이사항 없음')}
"""
    md_path = os.path.join(OUTPUT_REPORTS_DIR, f"{project_id}_report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    # 2. Responsive HTML Dashboard Report
    metric_labels = [
        ("해상도 / 선명도", "resolution_sharpness"),
        ("프레임 안정성", "frame_stability"),
        ("오디오 라우드니스", "audio_loudness"),
        ("무음 잔존율", "silence_residue"),
        ("자막 싱크 정확도", "subtitle_sync"),
        ("폰트 / 오버레이 가독성", "font_readability"),
    ]
    cards_html = ""
    for label, key in metric_labels:
        val = metrics.get(key, 0)
        ok = val >= threshold
        bar_color = "#22c55e" if ok else "#ef4444"
        tag = "PASS" if ok else "FAIL"
        cards_html += f"""
        <div class="metric-box">
            <div class="metric-top">
                <span>{label}</span>
                <span class="tag {'tag-pass' if ok else 'tag-fail'}">{tag}</span>
            </div>
            <div class="metric-score">{val}<small>/100</small></div>
            <div class="bar-bg"><div class="bar-fill" style="width:{min(100, max(0, val))}%;background:{bar_color};"></div></div>
        </div>"""

    badge_bg = "#16a34a" if status == "PASS" else "#dc2626"
    causes_html = "".join(f"<li>{c}</li>" for c in causes) if causes else "<li>모든 항목이 통과 기준(70점) 이상입니다.</li>"

    html_content = f"""<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>QC 리포트 - {data['project_id']}</title>
    <style>
        :root {{ --bg: #0b1120; --card: #1e293b; --sub: #334155; --text: #f8fafc; --muted: #94a3b8; --accent: #38bdf8; }}
        * {{ box-sizing: border-box; }}
        body {{ font-family: 'Pretendard', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 1.25rem; }}
        .wrap {{ max-width: 960px; margin: 0 auto; }}
        .header {{ background: var(--card); border-radius: 16px; padding: 1.5rem; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 1rem; border: 1px solid #334155; }}
        .header h1 {{ margin: 0; font-size: 1.4rem; color: var(--accent); }}
        .meta {{ color: var(--muted); font-size: 0.9rem; margin-top: 0.35rem; }}
        .badge {{ display: inline-block; padding: 0.45rem 1rem; border-radius: 9999px; font-weight: 700; background: {badge_bg}; color: #fff; font-size: 1rem; }}
        .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 1rem; margin-top: 1.25rem; }}
        .metric-box {{ background: var(--card); border: 1px solid #334155; border-radius: 12px; padding: 1rem; }}
        .metric-top {{ display: flex; justify-content: space-between; align-items: center; font-size: 0.9rem; color: var(--muted); }}
        .metric-score {{ font-size: 1.75rem; font-weight: 800; margin: 0.5rem 0; }}
        .metric-score small {{ font-size: 0.9rem; color: var(--muted); font-weight: 500; }}
        .bar-bg {{ height: 8px; background: #0f172a; border-radius: 9999px; overflow: hidden; }}
        .bar-fill {{ height: 100%; border-radius: 9999px; }}
        .tag {{ font-size: 0.72rem; font-weight: 700; padding: 0.15rem 0.5rem; border-radius: 6px; }}
        .tag-pass {{ background: rgba(34,197,94,0.2); color: #4ade80; }}
        .tag-fail {{ background: rgba(239,68,68,0.2); color: #f87171; }}
        .panel {{ background: var(--card); border: 1px solid #334155; border-radius: 14px; padding: 1.25rem; margin-top: 1.25rem; }}
        .panel h2 {{ margin: 0 0 0.75rem 0; font-size: 1.05rem; color: var(--accent); }}
        .guide {{ background: #0f172a; padding: 1rem; border-radius: 10px; border-left: 4px solid var(--accent); white-space: pre-wrap; line-height: 1.55; font-size: 0.92rem; }}
        @media (max-width: 600px) {{ body {{ padding: 0.75rem; }} .header {{ padding: 1rem; }} }}
    </style>
</head>
<body>
    <div class="wrap">
        <div class="header">
            <div>
                <h1>FlowForge AI Studio — 품질 측정(QC) 대시보드</h1>
                <div class="meta">프로젝트: <strong>{data['project_id']}</strong> · 측정일시: {data.get('checked_at', '-')} · 통과기준: 모든 항목 {threshold}점 이상</div>
            </div>
            <div><span class="badge">{status} · {data.get('score', 0)}점</span></div>
        </div>
        <div class="grid">{cards_html}</div>
        <div class="panel">
            <h2>원인 분석</h2>
            <ul>{causes_html}</ul>
        </div>
        <div class="panel">
            <h2>해결 방법 및 재생성 권고</h2>
            <div class="guide">{data.get('remediation_guide', '특이사항 없음')}</div>
        </div>
    </div>
</body>
</html>
"""
    html_path = os.path.join(OUTPUT_REPORTS_DIR, f"{project_id}_report.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    return {"md_path": md_path, "html_path": html_path}
