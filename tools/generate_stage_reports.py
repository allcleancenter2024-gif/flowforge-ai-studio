"""Generate versioned stage reports and responsive dashboards from verification artifacts."""
from pathlib import Path
from html import escape
import json
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/reports/v1.3.0"
suite = ET.parse(OUT / "tests.xml").getroot().find("testsuite")
assert suite is not None and int(suite.get("failures", 0)) == 0 and int(suite.get("errors", 0)) == 0
count = int(suite.get("tests"))
assert int(suite.get("skipped", 0)) == 0
runtime = json.loads((OUT / "runtime-verification.json").read_text(encoding="utf-8"))
media = json.loads((OUT / "media-verification.json").read_text(encoding="utf-8"))
assert runtime["restart_persistence"] == "passed"
assert len(media) == 5
stages = [
    ("01-runtime", "실행 환경 및 교착 복구", [
        "FFmpeg stdout 진행률 소비 중 stderr 파이프가 차서 발생할 수 있는 교착을 임시 로그 파일로 제거했다.",
        "운영 Compose의 --reload를 제거하고 /health를 외부 AI 서비스에 의존하지 않는 생존 확인으로 변경했다. AI 연결 상태는 /api/ai/status에서 확인한다.",
        "컨테이너 pip check 통과. 기존 실제 FFmpeg 통합 테스트 8개 통과 후 최종 회귀 테스트에서도 정상이다."],
        "대량 stderr 300,000바이트 회귀 검증 통과. 서비스 3개 healthy 확인."),
    ("02-durable-queue", "영속 큐·동시 실행 제한·QC 재시도", [
        "SQLite에 render_resolution 및 retry_count를 추가하는 보존형 마이그레이션을 구현했다. 기존 v1.2 작업 행을 보존하며 반복 초기화도 통과했다.",
        "비동기 렌더를 DB에 등록하고 워커가 원자적으로 작업을 선점한다. 중복 등록은 409로 거부하고 재시작 시 중단된 렌더를 복구한다.",
        "공유 파일 잠금으로 API 렌더링·워커 렌더링·STT 실행을 직렬화했다. QC 재시도는 최초 실행 이후 최대 3회이며 설정을 낮추면 해당 상한을 따른다. 초과하면 needs_manual_review로 종료한다.",
        "성공 시 이전 error_message를 지우고 예외 발생 시 failed로 기록한다. 워커 heartbeat를 별도 스레드에서 갱신한다. 업스케일 요청도 실제 DB 큐에 연결했다."],
        "DB 재연결·선점·중복 거부·복구·프로세스 간 잠금·최대 재시도·낮춘 설정·예외 상태·동기 렌더 소유권 경쟁 회귀 테스트 통과."),
    ("03-live-review", "SSE 실시간 검수 연동", [
        "/api/jobs/stream에서 변경된 작업 스냅샷과 heartbeat를 전달하고 연결 해제를 감지한다. DB 읽기는 스레드풀로 넘겨 이벤트 루프의 블로킹을 줄였다.",
        "QC 및 review 화면에 공통 jobs-live.js를 연결했다. 진행률과 상태를 표시하고 EventSource의 자동 재연결 및 페이지 복귀를 처리한다.",
        "Nginx SSE 전용 경로의 버퍼링을 끄고 긴 연결을 허용했다. 작업 데이터와 원인 문구는 textContent로 출력한다."],
        "실제 Nginx 경로에서 text/event-stream과 queued → completed 상태 갱신 확인. 세 UI 페이지 및 JS는 HTTP 200. JS 문법 및 Nginx 설정 검사 통과."),
    ("04-regression", "기능·미디어·종속성 검증", [
        "존재하지 않거나 ffprobe로 확인할 수 없는 영상을 QC 0점으로 처리했다. 측정하지 않은 보고서는 NOT_RUN이다. 비어 있거나 범위를 벗어난 QC 입력을 거부한다.",
        "영상 Range의 suffix/open-ended 요청과 잘못된 범위의 416 응답을 처리했다. FCPXML 속성 특수문자 및 SRT 밀리초 반올림 오류를 수정했다.",
        "누락된 PWA 아이콘을 SVG로 제공하고 매니페스트 경로를 수정했다. 개발 의존성 파일은 운영 requirements.txt를 참조하도록 통일했다. 로컬 공용 Python의 누락 패키지는 프로젝트 검증 환경에 사용하지 않았다.",
        "실제 FFmpeg로 720p(1280×720), 1080p(1920×1080), 2K(2560×1440), 4K(3840×2160)를 출력하고 ffprobe로 확인했다.",
        "10분 합성 영상은 600.5초로 생성됐고 진행률 1, 7, 14, 22, 30, 38, 47, 54, 62, 68, 75, 82, 89, 96, 99%가 관측됐다."],
        f"최종 pytest {count}/{count} 통과. 28개 deprecation 경고는 기존 Starlette·HTTPX 테스트 연동에서 발생한다. pip check 통과는 패키지 호환성 검증 결과다."),
    ("05-operations", "운영 적용·버전·보고서 정합성", [
        "API 버전과 /health 응답을 공통 VERSION으로 통일하고 VERSION.txt를 1.3.0으로 갱신했다. API·워커·UI를 재생성해 운영에 적용했다.",
        "실제 검증 프로젝트를 DB 큐에 등록하고 워커 렌더링, SSE 갱신, MP4 Range 206을 확인했다. API와 워커 재시작 후 작업 상태가 보존됐다.",
        "단계별 Markdown/HTML 5쌍과 통합 완료 보고서·반응형 대시보드를 생성했다. 이전 v1.2 완료 보고서는 버전별 기록으로 보존했다.",
        "기존 .gitignore 및 pytest.ini 변경을 유지했다. 이번 변경은 작업 트리에 남아 있으며 새 Git 커밋·태그·원격 Push는 실행하지 않았다."],
        "Docker 세 서비스 healthy, Nginx 설정 정상, pip check 정상. runtime-verification.json·media-verification.json·tests.xml에 근거 보관.")
]
limitations = [
    "QC의 해상도·스트림 존재 외 프레임 안정성, 음량, 잔여 무음, 자막 싱크, 가독성 점수에는 아직 근사치가 포함된다. 실제 6개 지표 측정과 자동 파라미터 보정은 후속 구현 대상이다.",
    "10분 검증은 합성 영상 렌더링이다. 사용자 원본 영상의 무음 제거→STT→렌더링 전체 경로와 실제 발화 싱크를 확인하려면 해당 입력으로 별도 검증이 필요하다.",
    "Android 실기기 및 DaVinci Resolve 애플리케이션 가져오기는 직접 검증하지 않았다. 모바일 PWA 설치·오프라인 동작도 보증하지 않는다.",
    "DB 큐 복구는 새 영속 렌더 작업을 대상으로 한다. 처리 중 강제 종료 복구의 단위 검증 및 완료 이력의 실제 재시작 보존을 확인했다.",
    "워커는 같은 data 볼륨을 공유하는 단일 워커 운영을 기준으로 한다. 사용자별 인증과 인터넷 공개 운영은 이번 안정화 범위에 포함하지 않았다."
]
style = """*{box-sizing:border-box}body{margin:0;background:#0b1120;color:#e2e8f0;font:16px/1.75 system-ui,'Malgun Gothic',sans-serif}main{max-width:1140px;margin:auto;padding:clamp(16px,4vw,48px)}h1{font-size:clamp(26px,4vw,42px);line-height:1.25}h2{font-size:22px}a{color:#7dd3fc;overflow-wrap:anywhere}p,li{overflow-wrap:anywhere}.muted{color:#a8b6ca}.badge{display:inline-block;background:#14532d;color:#bbf7d0;padding:5px 14px;border-radius:30px;font-weight:700}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:16px;margin:24px 0}.card,.panel{background:#162033;border:1px solid #334155;border-radius:16px;padding:22px}.stat{font-size:30px;font-weight:800;color:#7dd3fc}.panel{margin:20px 0}.note{border-left:4px solid #fbbf24}nav{display:flex;flex-wrap:wrap;gap:12px}button{font:inherit;cursor:pointer;border:1px solid #64748b;background:#1e293b;color:#fff;border-radius:8px;padding:6px 14px}a:focus-visible,button:focus-visible{outline:3px solid #fbbf24;outline-offset:4px}@media print{body{background:white;color:black}.panel,.card{background:white;color:black;break-inside:avoid}button{display:none}a{color:#075985}}"""

def html_page(title, content, nav=""):
    return f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title><style>{style}</style></head><body><main><p class="muted">FLOWFORGE AI STUDIO · v1.3.0 · 2026-12-20</p><h1>{escape(title)}</h1><nav>{nav}</nav>{content}<p class="muted">검증 범위와 후속 작업을 함께 기록한 로컬 보고서입니다.</p><button onclick="window.print()">인쇄 / PDF 저장</button></main></body></html>'

for index, (slug, title, changes, evidence) in enumerate(stages, 1):
    md = f"# 단계별 완료 보고서 — {index:02d}. {title}\n\n- 버전: 1.3.0\n- 일자: 2026-12-20\n- 상태: 완료(해당 안정화 범위)\n\n## 변경 내용\n\n" + "\n\n".join(changes) + f"\n\n## 검증 결과\n\n{evidence}\n\n## 범위와 후속 작업\n\n" + "\n".join("- " + item for item in limitations) + "\n"
    (OUT / f"{slug}.md").write_text(md, encoding="utf-8")
    content = '<p><span class="badge">해당 단계 완료</span></p><section class="panel"><h2>변경 내용</h2>' + ''.join(f'<p>{escape(item)}</p>' for item in changes) + '</section><section class="panel"><h2>검증 결과</h2><p>' + escape(evidence) + '</p></section><section class="panel note"><h2>범위와 후속 작업</h2><ul>' + ''.join(f'<li>{escape(item)}</li>' for item in limitations) + '</ul></section>'
    (OUT / f"{slug}.html").write_text(html_page(f"{index:02d}. {title}", content, f'<a href="{slug}.md">Markdown</a><a href="../../../단계별 완료 보고서.html">통합 대시보드</a>'), encoding="utf-8")

history = ROOT / "docs/reports/v1.2.0"
history.mkdir(exist_ok=True)
for suffix in ("md", "html"):
    old = ROOT / f"단계별 완료 보고서.{suffix}"
    backup = history / f"completion.{suffix}"
    if old.exists() and not backup.exists():
        backup.write_bytes(old.read_bytes())
summary = f"# FlowForge AI Studio — 단계별 완료 보고서 (v1.3.0)\n\n- 기준일: 2026-12-20\n- 범위: 실행 안정화·영속 렌더 큐·SSE·회귀 검증·운영 적용\n- 상태: 해당 안정화 단계 5/5 완료\n- 최종 검증: pytest {count}/{count} 통과, Docker 3개 서비스 healthy, pip check 정상, Nginx 설정 정상\n- 운영 접속: http://localhost:3100/ · API http://localhost:8100/docs\n\n"
summary += "| 단계 | 완료 내용 | 보고서 |\n| --- | --- | --- |\n"
for index, (slug, title, changes, evidence) in enumerate(stages, 1):
    summary += f"| {index:02d} | {title} | [Markdown](docs/reports/v1.3.0/{slug}.md) · [HTML](docs/reports/v1.3.0/{slug}.html) |\n"
summary += "\n## 핵심 검증 근거\n\n- [JUnit 결과](docs/reports/v1.3.0/tests.xml)\n- [실제 서비스·SSE·재시작 검증](docs/reports/v1.3.0/runtime-verification.json)\n- [4개 해상도·10분 합성 영상 검증](docs/reports/v1.3.0/media-verification.json)\n\n## 남은 검증 및 기능 범위\n\n" + "\n".join("- " + item for item in limitations)
summary += "\n\n## 다음 단계\n\n실제 사용자 영상과 Android·Resolve 실기기 인수 검증 및 QC 실제 측정·보정 고도화. 전체 제품의 원래 작업 지시서 완료 여부는 해당 후속 항목의 검증 후 판정한다. 현재 변경은 새 커밋·태그·원격 Push 없이 작업 트리에 유지했다.\n"
(ROOT / "단계별 완료 보고서.md").write_text(summary, encoding="utf-8")

for target, prefix in ((ROOT / "단계별 완료 보고서.html", ""), (ROOT / "docs/progress-dashboard.html", "../")):
    cards = '<div class="grid"><div class="card"><div class="stat">5 / 5</div>안정화 단계 완료</div><div class="card"><div class="stat">' + str(count) + ' / ' + str(count) + '</div>회귀 테스트 통과</div><div class="card"><div class="stat">3 / 3</div>Docker healthy</div><div class="card"><div class="stat">600.5초</div>합성 영상 진행률 검증</div></div>'
    content = '<p class="muted">범위: 실행 안정화 · 영속 렌더 큐 · 실시간 검수 · 회귀 검증 · 운영 적용</p>' + cards
    content += '<h2>단계별 완료 현황</h2><div class="grid">'
    for index, (slug, title, changes, evidence) in enumerate(stages, 1):
        content += f'<section class="card"><span class="badge">{index:02d} 완료</span><h2>{escape(title)}</h2><p>{escape(evidence)}</p><a href="{prefix}docs/reports/v1.3.0/{slug}.html">HTML 보고서</a> · <a href="{prefix}docs/reports/v1.3.0/{slug}.md">Markdown</a></section>'
    content += '</div><section class="panel note"><h2>남은 검증 및 후속 기능</h2><ul>' + ''.join(f'<li>{escape(item)}</li>' for item in limitations) + '</ul></section>'
    content += f'<section class="panel"><h2>원본 검증 결과</h2><nav><a href="{prefix}docs/reports/v1.3.0/tests.xml">JUnit {count}개 테스트</a><a href="{prefix}docs/reports/v1.3.0/runtime-verification.json">운영·SSE·재시작</a><a href="{prefix}docs/reports/v1.3.0/media-verification.json">해상도·10분 미디어</a></nav><p>Git 변경은 작업 트리에 유지되며 새 태그 및 원격 Push는 실행하지 않았습니다.</p></section>'
    target.write_text(html_page("단계별 완료 대시보드", content, f'<a href="{prefix}단계별 완료 보고서.md">통합 Markdown</a><a href="http://localhost:3100/">스튜디오 열기</a>'), encoding="utf-8")
print(f"Generated 5 Markdown/HTML pairs and overview dashboards; {count} tests passed")
