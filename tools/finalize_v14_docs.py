# Finalize docs only after successful automated acceptance evidence.
import json
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/reports/v1.4.0'
suite = ET.parse(OUT / '03-full-suite.xml').getroot().find('testsuite')
assert suite is not None and all(int(suite.get(key, 0)) == 0 for key in ('failures','errors','skipped'))
count = int(suite.get('tests'))
speech = json.loads((OUT / 'speech-pipeline.json').read_text(encoding='utf-8'))
runtime = json.loads((OUT / 'runtime-verification.json').read_text(encoding='utf-8'))
ui = json.loads((OUT / 'ui-verification.json').read_text(encoding='utf-8'))
assert speech['status'] == 'passed' and runtime['restart_persistence'] == 'passed' and ui['status'] == 'passed'
block = f'''<!-- QC_V14_BEGIN -->
## v1.4.0 QC 실제 측정·보정 (2026-12-21)

실제 측정 기반 QC와 원인별 자동 보정을 적용했다. 모든 항목이 기준을 넘고 확인 불가 항목이 없어야 PASS다. 시뮬레이션 결과는 실제 PASS나 자동 렌더 큐 등록에 사용하지 않는다.

| 항목 | 실제 근거 | 보정 및 한계 |
| --- | --- | --- |
| 해상도·선명도 | FFprobe 크기·최대 30개 중앙 영역 Laplacian 표본 | 내용에 따라 임계값 조정이 필요한 휴리스틱 |
| 블랙·정지 구간 | blackdetect/freezedetect 구간 비율 | 의도된 정지 장면은 수동 검수 |
| 음량·피크 | EBU R128 LUFS·true peak | loudnorm 적용 후 재측정 |
| 잔여 무음 | -35dB·0.4초 이상 구간 | 동시 영상·음성 컷 및 자막 시간 매핑 |
| 자막 타이밍 | 별도 보존한 실제 Whisper 분절 | 동일 텍스트·분절 참조가 없으면 확인 필요 |
| 자막 표시·대비 | 공통 ASS의 글리프·영상 대비·경계·크기 | 최대 8개 이벤트 중간 표본; OCR·의미 평가 아님 |

최종 테스트 **{count}개 통과**, UI 상태 계약 **{ui['checks']}개 통과**. 로컬 합성 영어 음성을 실제 Whisper tiny로 전사한 사례에서 저음량과 의도적인 0.8초 자막 지연을 보정했다. 음량 **0→95**, 자막 타이밍 **0→100**을 확인했다. 해당 수치는 이 합성 사례의 결과다.

[단계별 완료 보고서](단계별%20완료%20보고서.md) · [반응형 대시보드](단계별%20완료%20보고서.html) · [v1.4 검증 자료](docs/reports/v1.4.0/) · [인수 검증 항목](docs/ACCEPTANCE_v1.4.md)

자동 재시도는 최대 3회이며 복구된 재시도는 보정 설정을 보존한다. Docker는 비동기 렌더 큐와 실시간 QC 화면을 사용하고, 워커 없는 실행 환경은 동기 렌더를 사용한다. QC·검수 화면은 사용자 지정 포트에서도 같은 서버에 접속한다.

Docker 이미지에 Noto CJK를 포함했고 ASR 모델은 최초 사용 시 data/models/huggingface에 내려받아 보관한다. 이번 QC 검증에는 유료 AI API를 사용하지 않았다. 로컬 모델의 추가 설명은 QC_LOCAL_DIAGNOSIS=1일 때만 실행한다.

사용자 원본 영상, Android·Resolve 실기기와 Windows EXE 실행·폰트 환경은 별도 인수 검증 대상이다. ASR 타이밍은 음소 수준의 독립 정답이 아니며 정책 점수는 휴리스틱이다.
<!-- QC_V14_END -->
'''
p = ROOT / 'README.md'
s = p.read_text(encoding='utf-8')
first, rest = s.split('\n',1)
first = first.replace('v1.3.0','v1.4.0')
if '<!-- QC_V14_BEGIN -->' in rest:
    a,b = rest.index('<!-- QC_V14_BEGIN -->'),rest.index('<!-- QC_V14_END -->')+len('<!-- QC_V14_END -->')
    rest = rest[:a]+rest[b:]
s = first+'\n\n'+block+'\n'+rest.lstrip('\n')
s = s.replace('QC의 일부 점수는 근사치이며 실제 6개 품질 지표 측정과 파라미터 자동 보정은 후속 구현 대상이다.','v1.3의 고정·근사 점수는 v1.4의 실제 측정 근거 및 확인 불가 상태로 교체했다.')
s = s.replace('docs/reports/v1.3.0/runtime-verification.json','docs/reports/v<version>/runtime-verification.json')
s = s.replace('`python tools/generate_stage_reports.py`를 실행하면 버전별 보고서를 다시 생성한다.','`python tools/report_v14.py <단계명>`을 실행하면 v1.4 단계 보고서를 다시 생성한다. 단계명: 01-measurement-engine, 02-correction-pipeline, 03-review-evidence, 04-acceptance-operations.')
p.write_text(s,encoding='utf-8')
work = f'''# WORK_ORDER_v1.4 — QC 실제 측정·보정 및 자동 검증

- 최종 검증 기준일: 2026-12-21
- 버전: 1.4.0
- 자동화 범위: 4/4 완료
- 전체 테스트: {count}개 통과
- UI 상태 계약: {ui['checks']}개 통과 (브라우저 시각 검증은 아님)

| 단계 | 상태 | 검증 |
| --- | --- | --- |
| 측정 엔진 | 완료 | 실제 영상·음량·무음·ASR 기준·글리프 표본 |
| 원인별 보정 | 완료 | 정규화·동시 컷·자막 시간·안전 레이아웃·재측정·복구 |
| 검수 UI·보고서 | 완료 | 근거·정책·오류·보정·확인 불가·시뮬레이션 구분 |
| 자동 인수·운영 | 완료 | 실제 Whisper 합성 음성 경로·Docker 큐·SSE·Range·재시작 |

[통합 보고서](../단계별%20완료%20보고서.md) · [대시보드](progress-dashboard.html) · [실제 음성 근거](reports/v1.4.0/speech-pipeline.json)

음량 0→95, 자막 타이밍 0→100은 실제 로컬 합성 음성 사례에서 확인한 값이다. 최대 재시도는 3회이고 보정 불가·확인 불가 항목은 수동 검수로 종료한다.

사용자 원본과 Android·Resolve·Windows EXE 실제 인수는 [남은 인수 항목](ACCEPTANCE_v1.4.md)을 따른다. 이 작업에서 별도의 Git 커밋·태그·원격 Push는 실행하지 않았다. 기존 Windows 실행 파일·SQLite WAL·Whisper 메모리 정리 변경은 보존했다.
'''
(ROOT / 'docs/WORK_ORDER_v1.4.md').write_text(work,encoding='utf-8')
acceptance = '''# v1.4 실제 입력·기기 인수 검증

기준일: 2026-12-21. 아래 항목은 자동 검증과 구분하는 미완료 인수 항목이다.

- [ ] 지정한 사용자 원본으로 업로드·Whisper 전사·자막 편집·렌더·QC·검수 재생을 실행하고 발화·문맥·컷 손실을 비교한다.
- [ ] Android Chrome에서 같은 LAN의 http://<PC_IP>:3100/ 에 접속해 QC·SSE 재연결·자막·가로/세로·탐색을 확인한다. PWA 설치·오프라인 동작은 별도 확인한다.
- [ ] Resolve에서 FCPXML의 마커·한글·타임코드를 확인한다. 현재 내보내기는 기본 gap 타임라인과 자막 마커이며 실제 미디어 연결은 별도 확인한다.
- [ ] Windows EXE는 최신 소스의 바이너리 실행·FFmpeg/libass·폰트·모델 캐시·QC·사용자 지정 포트를 별도로 검증한다. Docker Noto/fontconfig 환경과 Windows 폰트 환경은 다르다.

합성 영어 음성은 실제 Whisper tiny로 전사했지만 사용자 한국어 영상의 인식률·발화 검증을 대체하지 않는다. 확인 불가 항목에는 PASS를 부여하지 않는다.
'''
(ROOT / 'docs/ACCEPTANCE_v1.4.md').write_text(acceptance,encoding='utf-8')
for name in ('docs/next_work_order.md','docs/work_orders/next_work_order.md'):
    p = ROOT/name
    text = p.read_text(encoding='utf-8')
    link = 'WORK_ORDER_v1.4.md' if name == 'docs/next_work_order.md' else '../WORK_ORDER_v1.4.md'
    if not text.startswith('> 최신 상태:'):
        p.write_text(f'> 최신 상태: [v1.4 작업 기록]({link})과 실기기 인수 항목을 참조하세요.\n\n'+text,encoding='utf-8')
p = ROOT/'.env.example'
text = p.read_text(encoding='utf-8')
if 'QC_LOCAL_DIAGNOSIS=' not in text:
    p.write_text(text+'\n# Optional local QC explanation; measured QC does not require an LLM\nQC_LOCAL_DIAGNOSIS=0\n# Docker caches ASR models in data/models/huggingface\n',encoding='utf-8')
print(f'Finalized v1.4 docs: {count} tests, {ui["checks"]} UI contracts')
