"""Record each verified stage and generate accessible, responsive local reports."""
import json
from pathlib import Path
from html import escape
import sys
import xml.etree.ElementTree as ET

REPORT_DATE = "2026-12-21"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/reports/v1.4.0"
OUT.mkdir(parents=True, exist_ok=True)
STAGES = {
"01-measurement-engine": ("QC 실제 측정 엔진", "01-measurements.xml", [
"FFprobe의 실제 해상도와 OpenCV의 중앙 영역 Laplacian 분산, FFmpeg의 블랙·정지 구간, EBU R128 LUFS·true peak 및 -35dB/0.4초 무음 구간을 측정한다.",
"자막 싱크는 별도 보관한 faster-whisper 분절의 동일 텍스트·분절 기준과 비교한다. ASR 타이밍은 추정치이고 음소 수준의 독립 정답은 아니다. 기준이 없거나 텍스트가 달라지면 확인 필요다.",
"자막 표시는 실제 렌더에 사용한 ASS의 글리프 마스크와 인코딩된 영상의 대비·가장자리·폰트 크기를 표본 측정한다. 최대 8개 이벤트 중간 시점을 검사하며 OCR·의미 가독성 판정은 제공하지 않는다.",
"원본 누락·손상은 실패, 측정 실행 실패나 타이밍 기준 부재는 확인 불가로 기록한다. 모든 항목의 근거가 있어야 PASS다. 측정 정책의 임계값은 휴리스틱이며 의도된 정지 장면에는 수동 검수가 필요하다."]),
"02-correction-pipeline": ("실패 원인별 렌더 보정 및 재측정", "02-corrections.xml", [
"LUFS·피크 실패에는 loudnorm, 잔여 무음에는 비디오·오디오 동시 trim/concat, 기준 타이밍 불일치에는 ASR 시간 재정렬, 표시·대비 실패에는 안전한 글자 크기·색상·테두리 보정을 적용하고 결과 영상을 다시 측정한다.",
"한 구간만 남는 무음 제거가 생략되던 오류를 수정하고 완전 무음은 자동으로 성공 처리하지 않는다. 컷마다 짧은 오디오 페이드를 적용하며 자막·ASR 기준도 동일한 시간 매핑으로 정렬한다.",
"자막 렌더 실패 후 자막을 제거하고 성공 처리하던 폴백을 제거했다. 제목·캡션·사용자 폰트를 공통 ASS 경로에 연결하고 한글용 Noto CJK 폰트를 이미지에 포함했다.",
"시뮬레이션 점수는 별도 모드로 표시하고 실제 PASS·렌더 큐 등록에 사용하지 않는다. 자동 수정이 불가능한 블랙·정지·선명도 문제나 확인 불가 상태는 수동 검수로 종료한다. 최대 재시도는 기존 3회 상한을 유지하고 복구된 재시도의 보정 설정을 보존한다. 저수준 렌더 함수의 작업 상태 갱신은 job_id를 명시한 호출에만 적용한다."]),
"03-review-evidence": ("측정 근거 UI·다운로드 보고서", "03-full-suite.xml", [
"QC 화면과 다운로드 Markdown/HTML에서 실제 측정·시뮬레이션·확인 불가 상태를 구분한다. 측정 방법, 원시 근거, 정책, 오류, 적용 보정 내역을 표시한다.",
"확인 불가 점수는 null로 보존하며 0점이나 통과로 바꾸지 않는다. 평균은 실제 측정된 항목의 평균임을 명시한다. 구버전 보고서는 확인 전의 기록으로 표시한다.",
"측정 결과와 보고서는 임시 파일을 완성한 뒤 교체한다. UI는 측정 근거를 textContent로 출력한다. Docker에서는 비동기 큐→QC 화면으로 이동하고 워커 없는 실행 환경에서는 동기 렌더를 사용한다. QC·검수 화면은 사용자 지정 포트에서도 같은 서버를 사용한다."]),
"04-acceptance-operations": ("자동 인수 검증 및 운영 적용", "03-full-suite.xml", [
"단위·통합 테스트와 실제 합성 영상의 측정·보정 전후 근거를 보관한다. 운영 서비스는 v1.4.0으로 적용하고 컨테이너 상태·SSE·영상 Range·재시작 후 작업 보존을 확인한다.",
"사용자 실제 원본 영상, Android 실기기 및 Resolve 애플리케이션 가져오기는 해당 자료와 기기 환경이 제공되어야 완료할 수 있다. 자동 검증 완료와 실기기 인수 완료를 구분한다."])
}
CSS = "*{box-sizing:border-box}body{margin:0;background:#0b1120;color:#e2e8f0;font:16px/1.75 system-ui,'Malgun Gothic',sans-serif}main{max-width:1120px;margin:auto;padding:clamp(14px,4vw,46px)}h1{font-size:clamp(25px,4vw,40px);line-height:1.3}h2{font-size:22px}a{color:#7dd3fc;overflow-wrap:anywhere}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:18px;margin:24px 0}.card,.panel{border:1px solid #334155;background:#172033;border-radius:16px;padding:22px}.panel{margin:22px 0}.badge{border-radius:24px;background:#14532d;color:#bbf7d0;display:inline-block;padding:4px 14px}.pending{background:#78350f;color:#fde68a}.number{font-size:30px;color:#7dd3fc;font-weight:800}.muted{color:#b0bdd1}li,p{overflow-wrap:anywhere}nav{display:flex;flex-wrap:wrap;gap:14px}button{font:inherit;padding:8px 14px;border-radius:8px;background:#1e293b;color:#fff;border:1px solid #64748b;cursor:pointer}a:focus-visible,button:focus-visible{outline:3px solid #fbbf24;outline-offset:4px}@media print{body{background:white;color:black}.card,.panel{background:white;color:black;break-inside:avoid}button{display:none}}"

def page(title, body):
    return f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title><style>{CSS}</style></head><body><main><p class="muted">FLOWFORGE AI STUDIO · v1.4.0 · {REPORT_DATE}</p><h1>{escape(title)}</h1>{body}<button onclick="window.print()">인쇄 / PDF 저장</button></main></body></html>'

slug = sys.argv[1]
assert slug in STAGES
name, evidence_file, paragraphs = STAGES[slug]
evidence = OUT / evidence_file
suite = ET.parse(evidence).getroot().find("testsuite")
assert suite is not None and all(int(suite.get(item, 0)) == 0 for item in ("failures", "errors", "skipped"))
count = int(suite.get("tests"))
ui_path = OUT / "ui-verification.json"
if slug in {"03-review-evidence", "04-acceptance-operations"}:
    ui = json.loads(ui_path.read_text(encoding="utf-8"))
    assert ui["status"] == "passed"

if slug == "04-acceptance-operations":
    runtime = json.loads((OUT / "runtime-verification.json").read_text(encoding="utf-8"))
    assert runtime["restart_persistence"] == "passed"
    assert json.loads((OUT / "environment-verification.json").read_text(encoding="utf-8"))["status"] == "passed"
    speech = json.loads((OUT / "speech-pipeline.json").read_text(encoding="utf-8"))
    assert speech["status"] == "passed" and speech["after"]["overall_status"] == "PASS"

state_path = OUT / "stages.json"
state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
state[slug] = {"name": name, "tests": count, "evidence": evidence_file, "status": "completed"}
state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
limitations = ["임계값과 선명도·정지 장면 판정은 내용에 따라 조정이 필요한 휴리스틱 정책이다.", "ASR 기준은 발화 시점 추정이다. 글리프 대비 검사는 표본 검사이며 OCR·음소·의미 평가를 대체하지 않는다.", "사용자 원본·Android 실기기·Resolve 실제 가져오기는 아직 인수 검증 대기다."]
md = f"# 단계별 완료 보고서 — {name}\n\n- 버전: 1.4.0\n- 최종 검증 기준일: {REPORT_DATE}\n- 상태: 해당 자동화 범위 완료\n- 검증: {count}개 테스트 통과\n- 근거: [{evidence_file}]({evidence_file})\n\n## 구현 및 검증 내용\n\n" + "\n\n".join(paragraphs) + "\n\n## 적용 범위\n\n" + "\n".join("- "+item for item in limitations) + "\n"
(OUT / (slug + ".md")).write_text(md, encoding="utf-8")
body = f'<p class="badge">자동화 범위 완료 · {count}개 테스트 통과</p><nav><a href="{slug}.md">Markdown</a><a href="{evidence_file}">검증 원본</a><a href="../../../단계별 완료 보고서.html">통합 대시보드</a></nav><section class="panel"><h2>구현 및 검증 내용</h2>' + ''.join('<p>'+escape(item)+'</p>' for item in paragraphs) + '</section><section class="panel"><h2>적용 범위</h2><ul>'+''.join('<li>'+escape(item)+'</li>' for item in limitations)+'</ul></section>'
if slug == "04-acceptance-operations":
    rows = "".join(f"<tr><td>{escape(key)}</td><td>{speech['before']['metrics'][key]}</td><td>{speech['after']['metrics'][key]}</td></tr>" for key in speech["before"]["metrics"])
    body += '<section class="panel"><h2>실제 로컬 음성 보정 전후</h2><p>로컬 합성 영어 음성을 실제 Whisper tiny로 전사하고 자막을 0.8초 지연시켰다. 사용자 원본 영상은 아니다.</p><div style="overflow-x:auto"><table style="width:100%;text-align:left"><thead><tr><th>항목</th><th>보정 전</th><th>보정 후</th></tr></thead><tbody>' + rows + '</tbody></table></div><p><a href="speech-pipeline.json">원본 측정 근거</a></p></section>'
(OUT / (slug + ".html")).write_text(page(name, body), encoding="utf-8")
# Preserve the preceding release overview once before updating the current one.
for suffix in ("md", "html"):
    current = ROOT / f"단계별 완료 보고서.{suffix}"
    backup = ROOT / f"docs/reports/v1.3.0/completion.{suffix}"
    if current.exists() and not backup.exists():
        backup.write_bytes(current.read_bytes())
summary = f"# FlowForge AI Studio — 단계별 완료 보고서 (v1.4.0)\n\n- 완료한 자동화 단계: {len(state)}/4\n- 실제 사용자 영상·Android·Resolve 인수 검증: 대기\n\n| 단계 | 상태 | 보고서 |\n| --- | --- | --- |\n"
cards = ''
for key, (title, _, _) in STAGES.items():
    done = key in state
    label = "완료" if done else "진행 대기"
    summary += f"| {title} | {label} | " + (f"[Markdown](docs/reports/v1.4.0/{key}.md) · [HTML](docs/reports/v1.4.0/{key}.html)" if done else "준비 중") + " |\n"
    cards += f'<section class="card"><span class="badge {"" if done else "pending"}">{label}</span><h2>{escape(title)}</h2>' + (f'<p>{state[key]["tests"]}개 테스트 통과</p><a href="{{prefix}}docs/reports/v1.4.0/{key}.html">단계 HTML</a> · <a href="{{prefix}}docs/reports/v1.4.0/{key}.md">Markdown</a>' if done else '<p>후속 검증이 남아 있습니다.</p>') + '</section>'
evidence_names = ("environment-verification.json", "03-full-suite.xml", "ui-verification.json", "speech-pipeline.json", "runtime-verification.json", "media-verification.json")
summary += "\n## 검증 자료\n\n" + "\n".join(f"- [{name}](docs/reports/v1.4.0/{name})" for name in evidence_names if (OUT/name).exists()) + "\n"
summary += "\n## 남은 인수 검증\n\n"+"\n".join("- "+item for item in limitations)+"\n\n이 작업에서 별도의 Git 커밋·태그·원격 Push는 실행하지 않았다.\n"
(ROOT / "단계별 완료 보고서.md").write_text(summary, encoding="utf-8")
for target, prefix in ((ROOT / "단계별 완료 보고서.html", ""), (ROOT / "docs/progress-dashboard.html", "../")):
    body = f'<p>QC 측정·보정 고도화와 자동 검증의 진행 기록</p><div class="grid"><div class="card"><div class="number">{len(state)} / 4</div>자동화 단계 완료</div><div class="card"><div class="number">인수 대기</div>실제 사용자 영상 · Android · Resolve</div></div><nav><a href="{prefix}단계별 완료 보고서.md">통합 Markdown</a><a href="http://localhost:3100/">스튜디오</a></nav><div class="grid">' + cards.replace('{prefix}', prefix) + '</div><section class="panel"><h2>검증 범위와 남은 항목</h2><ul>'+''.join('<li>'+escape(item)+'</li>' for item in limitations)+'</ul><p>전체 제품의 실기기 인수 완료를 의미하지 않습니다. 새 커밋·태그·원격 Push는 실행하지 않았습니다.</p></section>'
    body += '<section class="panel"><h2>검증 원본</h2><nav>' + ''.join(f'<a href="{prefix}docs/reports/v1.4.0/{name}">{name}</a>' for name in evidence_names if (OUT/name).exists()) + '</nav></section>'
    target.write_text(page("단계별 완료 대시보드", body), encoding="utf-8")
print(f"Recorded {slug}: {count} tests passed; {len(state)}/4 stages complete")
