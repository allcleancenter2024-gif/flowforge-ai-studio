# FlowForge AI Studio — v1.5.0

<!-- QC_V14_BEGIN -->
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

최종 테스트 **50개 통과**, UI 상태 계약 **6개 통과**. 로컬 합성 영어 음성을 실제 Whisper tiny로 전사한 사례에서 저음량과 의도적인 0.8초 자막 지연을 보정했다. 음량 **0→95**, 자막 타이밍 **0→100**을 확인했다. 해당 수치는 이 합성 사례의 결과다.

[단계별 완료 보고서](단계별%20완료%20보고서.md) · [반응형 대시보드](단계별%20완료%20보고서.html) · [v1.4 검증 자료](docs/reports/v1.4.0/) · [인수 검증 항목](docs/ACCEPTANCE_v1.4.md)

자동 재시도는 최대 3회이며 복구된 재시도는 보정 설정을 보존한다. Docker는 비동기 렌더 큐와 실시간 QC 화면을 사용하고, 워커 없는 실행 환경은 동기 렌더를 사용한다. QC·검수 화면은 사용자 지정 포트에서도 같은 서버에 접속한다.

Docker 이미지에 Noto CJK를 포함했고 ASR 모델은 최초 사용 시 data/models/huggingface에 내려받아 보관한다. 이번 QC 검증에는 유료 AI API를 사용하지 않았다. 로컬 모델의 추가 설명은 QC_LOCAL_DIAGNOSIS=1일 때만 실행한다.

사용자 원본 영상, Android·Resolve 실기기와 Windows EXE 실행·폰트 환경은 별도 인수 검증 대상이다. ASR 타이밍은 음소 수준의 독립 정답이 아니며 정책 점수는 휴리스틱이다.
<!-- QC_V14_END -->

외부 유료 API 없이 로컬 LLM(**LM Studio**)과 웹 AI 브릿지(**ChatGPT, Gemini Pro, Google Notebook**), 영상·음악 생성 폴더 감시(**Google Flow, Flow Music**), **FFmpeg**, **DaVinci Resolve** 연동을 **Docker Compose + FastAPI + 반응형 PWA**로 통합한 무과금 자동화 영상 제작 스튜디오입니다.

## 빠른 시작 (Docker Compose)

```powershell
# 1. 환경변수 확인 (.env)
# LM Studio 로컬 서버 포트가 1234 또는 12345인지 확인 후 실행
docker compose up -d --build
```

- **Windows 통합 제어판:** http://localhost:3100
- **QC 품질 리포트 화면:** http://localhost:3100/qc.html
- **최종 검수 플레이어:** http://localhost:3100/review.html
- **FastAPI Swagger 문서:** http://localhost:8100/docs

## Android 스마트폰 접속 가이드

1. Windows PC와 Android 폰을 같은 Wi-Fi에 연결하거나 **Tailscale** 사설 VPN으로 연결합니다.
2. Windows에서 `ipconfig`로 확인한 PC IP(또는 Tailscale IP)를 이용해 Android Chrome에서 `http://<PC_IP>:3100`으로 접속합니다.
3. 브라우저 메뉴에서 **홈 화면에 추가**를 누르면 PWA 앱처럼 사용할 수 있습니다.

## 테스트 실행 (로컬 Python)

```powershell
# 프로젝트 의존성이 설치된 Python 환경
python -m pip install -r backend/requirements-dev.txt
python -m pytest -q

# 현재 Windows 경로에서 컨테이너의 설치된 의존성으로 검증
# -v 경로는 작업 폴더를 이동했다면 함께 변경하세요.
docker compose run --rm --no-deps -v "D:/FlowForge AI Studio:/workspace" -w /workspace api python -m pytest tests -q
```

## DaVinci Resolve 연동

1. 제어판(`http://localhost:3100`)에서 프로젝트를 선택한 뒤 **Resolve FCPXML 내보내기**를 클릭해 `{project_id}_resolve.fcpxml` 파일을 다운로드합니다.
2. DaVinci Resolve에서 `File → Import → Timeline...`을 선택하고 다운로드한 `.fcpxml` 파일을 불러오면 자막 마커와 타임라인이 자동 구성됩니다.


## v1.3.0 안정화 결과

- API와 워커가 공유하는 SQLite 영속 렌더 큐, 재시작 복구, 중복 렌더 요청의 409 응답.
- API·워커·STT의 공유 미디어 잠금과 최초 렌더 이후 최대 3회 QC 재시도. 실패가 계속되면 `needs_manual_review`.
- `/api/jobs/stream` SSE를 통한 QC·검수 화면 진행률 표시와 자동 재연결.
- FFmpeg stderr 파이프 교착 방지, suffix/open-ended Range 및 416 예외 처리.
- `VERSION.txt`와 `backend/app/version.py`의 버전 `1.3.0`. `/health`는 프로세스 생존 확인이며 AI 연결 확인은 `/api/ai/status`에서 제공.

[단계별 완료 보고서](단계별%20완료%20보고서.md) · [반응형 완료 대시보드](단계별%20완료%20보고서.html) · [버전별 검증 자료](docs/reports/v1.3.0/)

컨테이너 검증에서 테스트 29개 통과, 서비스 3개 healthy, `pip check` 정상, Nginx 설정 정상. 실제 FFmpeg의 720p·1080p·2K·4K 출력 크기와 600.5초 합성 영상의 진행률을 확인했다.

v1.3의 고정·근사 점수는 v1.4의 실제 측정 근거 및 확인 불가 상태로 교체했다. 사용자 원본 영상의 무음 제거·STT 전체 경로, Android 실기기, Resolve 실제 가져오기 및 PWA 설치·오프라인 동작은 별도 인수 검증이 필요하다. 단일 워커와 공유 data 볼륨을 기준으로 운영한다.

## 운영 검증 재실행

`python tools/verify_runtime.py`는 실행 중인 서비스에 검증 프로젝트를 만들고 실제 렌더링을 요청한다. API·워커를 재시작한 뒤 `python tools/verify_runtime.py --after-restart`로 해당 작업 이력 보존을 확인할 수 있다. 실행 결과는 `docs/reports/v<version>/runtime-verification.json`에 기록된다.

해상도 및 10분 합성 영상 검증은 아래 명령으로 실행한다. 결과 영상은 컨테이너 임시 폴더에서 처리 후 정리되고 JSON 검증 결과를 보관한다.

```powershell
docker compose run --rm --no-deps -e PYTHONPATH=/workspace/backend -v "D:/FlowForge AI Studio:/workspace" -w /workspace api python tools/verify_media_profiles.py
```

JUnit 결과를 포함해 전체 테스트를 기록한 뒤 `python tools/report_v14.py <단계명>`을 실행하면 v1.4 단계 보고서를 다시 생성한다. 단계명: 01-measurement-engine, 02-correction-pipeline, 03-review-evidence, 04-acceptance-operations. 새 코드 수정 후에는 해당 검증을 다시 실행해야 한다.

## 운영 한계 및 백업·복구 (v1.5)

- **단일 워커 직렬 처리:** `flowforge-worker` 1개와 공유 파일 잠금으로 FFmpeg·STT를 직렬 실행한다. 중복 렌더 요청은 `HTTP 409`를 반환하며, 다중 워커 분산 처리는 v1.6 과제다.
- **ASR·QC 휴리스틱 한계:** Whisper `tiny` 타이밍은 음소 수준 정답이 아니며, 선명도·정지 구간 점수는 영상 성격(슬라이드·보케 등)에 따라 오탐이 생길 수 있다. 임계값은 `config/qc_policy.json`(또는 `QC_POLICY_PATH`)에서 조정할 수 있다.
- **모델 캐시 호환:** `docker-compose.yml`에 `HF_HUB_DISABLE_SYMLINKS=1`을 적용해 Docker(Linux)와 Windows 간 HuggingFace 캐시 심볼릭 링크 충돌을 방지한다.
- **백업·복구 및 상세 운영 절차:** [운영 한계 및 백업·복구 가이드](docs/reports/v1.5.0/05-operations.md) 참고.
- **v1.5 E2E 재검증:** `data/input/`에 원본 영상을 넣고 `python tools/verify_e2e_v15.py --skip-rehearsal`로 실행한다.

## v1.6 진행 현황 (다중 워커 · QC 프리셋 · 배포 가이드)

- **다중 워커 병렬 렌더 큐 (T1):** `FLOWFORGE_WORKER_CONCURRENCY` 및 `FLOWFORGE_MAX_CONCURRENT_MEDIA` 환경변수로 서로 다른 프로젝트의 동시 렌더링을 지원하며, 동일 프로젝트는 프로젝트별 파일 잠금과 `HTTP 409`로 직렬 보호한다.
- **QC 정책 프리셋 API · UI (T2):** `GET /api/qc/presets`, `GET/PUT /api/qc/policy` 및 `/qc.html` 프리셋 선택기(`default`, `youtube_vlog`, `lecture_slides`, `shorts_podcast`)로 `config/qc_policy.json`을 즉시 전환·저장할 수 있다.
- **Windows EXE STT 진단 · SmartScreen 가이드 (T3):** `GET /api/system/dependencies`의 `stt.mode`/`stt.guidance` 및 [EXE STT·SmartScreen 가이드](docs/reports/v1.6.0/T3-exe-stt-guide.md) 참고.
- **Android HTTPS PWA 가이드 (T4):** [Tailscale HTTPS PWA 설정 가이드](docs/reports/v1.6.0/T4-tailscale-https.md) 참고.
- **작업 지시서:** [WORK_ORDER_v1.6.md](docs/WORK_ORDER_v1.6.md)

