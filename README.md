# FlowForge AI Studio — v1.3.0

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

QC의 일부 점수는 근사치이며 실제 6개 품질 지표 측정과 파라미터 자동 보정은 후속 구현 대상이다. 사용자 원본 영상의 무음 제거·STT 전체 경로, Android 실기기, Resolve 실제 가져오기 및 PWA 설치·오프라인 동작은 별도 인수 검증이 필요하다. 단일 워커와 공유 data 볼륨을 기준으로 운영한다.

## 운영 검증 재실행

`python tools/verify_runtime.py`는 실행 중인 서비스에 검증 프로젝트를 만들고 실제 렌더링을 요청한다. API·워커를 재시작한 뒤 `python tools/verify_runtime.py --after-restart`로 해당 작업 이력 보존을 확인할 수 있다. 실행 결과는 `docs/reports/v1.3.0/runtime-verification.json`에 기록된다.

해상도 및 10분 합성 영상 검증은 아래 명령으로 실행한다. 결과 영상은 컨테이너 임시 폴더에서 처리 후 정리되고 JSON 검증 결과를 보관한다.

```powershell
docker compose run --rm --no-deps -e PYTHONPATH=/workspace/backend -v "D:/FlowForge AI Studio:/workspace" -w /workspace api python tools/verify_media_profiles.py
```

JUnit 결과를 포함해 전체 테스트를 기록한 뒤 `python tools/generate_stage_reports.py`를 실행하면 버전별 보고서를 다시 생성한다. 새 코드 수정 후에는 해당 검증을 다시 실행해야 한다.
