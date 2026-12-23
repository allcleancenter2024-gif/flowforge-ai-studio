# FlowForge AI Studio — 차기 작업 지시서 v1.7.0 (실기기 인수 · CI/CD · UI/운영 고도화)

- **작성일:** 2026-12-23
- **기준 버전:** `v1.6.0` (커밋 `18972d0`, 태그 `v1.6.0`, `main...origin/main` 동기화 완료)
- **목표 버전:** `v1.7.0`
- **문서 용도:** `v1.0.0 ~ v1.6.0` 누적 개발 성과 구조적 분석 및 차기 단계 실행 지시서

---

## 0. 현재까지의 작업 구조적 분석 (`v1.0.0 → v1.6.0`)

### 0.1 아키텍처 계층별 성숙도 진단

| 계층 | 현재 구현 상태 (`v1.6.0`) | 성숙도 | 구조적 잔여 공백 (Gap) |
| :--- | :--- | :---: | :--- |
| **1. 핵심 API · 라우터** | FastAPI 37개 엔드포인트, LM Studio + 웹 AI 브릿지, 입력 경로 검증 미들웨어 | **98%** | CI 자동화 테스트 미연결 |
| **2. 미디어 · AI 워커** | FFmpeg 무음 제거/BGM 덕킹/업스케일(720p~4K), `faster-whisper`, FCPXML 1.9 | **95%** | Whisper 모델 크기(`tiny`/`base`/`small`) 런타임 선택 UI 부재 |
| **3. 실측 QC 엔진** | 6대 실측 지표, 최대 3회 자동 보정, 4종 프리셋 API/UI, mtime 캐시 | **96%** | `/qc.html`에서 9개 개별 임계값 세부 조정(Custom Editor) 미제공 |
| **4. 영속 큐 · DB** | SQLite WAL + `synchronous=NORMAL` + 복합 인덱스 2종, `worker_id` 격리 복구, 다중 워커 병렬 잠금 | **98%** | 자동 백업·복구 CLI 및 오래된 산출물/잠금 정리 정책 부재 |
| **5. 프론트엔드 · PWA** | 제어판/QC/검수 플레이어, SSE 실시간 진행률, SW `v1.6` 오프라인 셸 | **92%** | 제어판에 다중 워커 상태(`worker_id`) 및 STT 진단 배너 미노출 |
| **6. 배포 · 인수 · CI** | Docker Compose, Windows 단독 EXE(3.06s), Tailscale HTTPS 가이드 | **80%** | **GitHub Actions CI 부재**, 외부 실기기 수동 인수 4건 미완료 |

### 0.2 핵심 진단 결론
- **소프트웨어 기능·최적화·자동 테스트:** 11대 초기 기획 기능과 `v1.5`/`v1.6` 핵심 과제가 모두 구현되고 최적화(DB 인덱스, 정책 캐시, 중복 임포트 제거, SW 캐시 `v1.6`)까지 완료되었습니다.
- **다음 단계의 핵심 목표:** 이제는 기능 추가보다 **(1) 외부 실기기 4건 최종 인수 마감**, **(2) GitHub Actions 기반 CI/CD 자동화**, **(3) 운영자 UX(워커 상태·STT 진단·세부 QC 편집)**, **(4) 장기 운영 안전성(백업·디스크 정리)**을 완성해 프로덕션 운영 완성도를 100%로 끌어올리는 단계입니다.

---

## 1. v1.7.0 작업 목록 (T0 ~ T6)

| ID | 우선순위 | 작업명 | 주요 대상 파일 / 산출물 | 완료 기준 (DoD) |
| :---: | :---: | :--- | :--- | :--- |
| **T0** | **P0** | 외부 실기기 4건 최종 인수 마감 | `docs/reports/v1.7.0/00-field-acceptance.md` | 원본 영상 3종 E2E, 클린 Windows EXE, Resolve 18+ 가져오기, Android Tailscale HTTPS PWA 증적 기록 |
| **T1** | **P0** | GitHub Actions CI/CD 파이프라인 구축 | `.github/workflows/ci.yml` | PR/Push마다 Linux(`ffmpeg`+`pytest` 전체 58개+UI 계약 6개) 자동 통과 및 릴리스 태그 시 Windows EXE 아티팩트 자동 빌드 |
| **T2** | **P1** | 제어판 다중 워커 · STT 진단 UI 통합 | `frontend/index.html`, `frontend/jobs-live.js` | 제어판 상단에 FFmpeg/STT 진단 상태 및 활성 워커(`worker_id`, 동시 슬롯) 실시간 표시 |
| **T3** | **P1** | QC 세부 임계값 편집기 UI 추가 | `frontend/qc.html`, `tests/check_qc_ui.cjs` | 프리셋 선택 외 9개 임계값 직접 수정·저장(`PUT /api/qc/policy`) 및 안전 DOM(`innerHTML` 금지) 계약 통과 |
| **T4** | **P1** | Whisper 모델 선택 및 STT 품질 옵션화 | `backend/app/worker_media.py`, `backend/app/main.py`, `frontend/index.html` | `tiny` / `base` / `small` 모델 선택 파라미터 지원(기본 `tiny` 유지) 및 메모리 정리(`gc.collect`) 유지 |
| **T5** | **P2** | 운영 백업·복구 및 디스크 정리 자동화 도구 | `tools/backup_restore.py`, `tools/cleanup_outputs.py` | SQLite WAL 온라인 안전 백업/복구 CLI, N일 경과 임시·실패 산출물 및 고아 잠금 파일 정리 스크립트 + 테스트 |
| **T6** | **P2** | v1.7.0 필수 최적화 게이트 · 릴리스 마감 | `VERSION.txt`, `backend/app/version.py`, `docs/reports/v1.7.0/completion_dashboard.html` | 전체 테스트 통과, 최종 최적화 점검, `v1.7.0` 태그 푸시 및 복사 가능한 반응형 HTML 대시보드 보고서 발행 |

---

## 2. 단계별 상세 실행 지시

### T0. 외부 실기기 4건 최종 인수 마감 (P0 · 로컬 환경 수행)
1. **실제 사용자 원본 영상 E2E:**
   - `data/input/`에 실제 촬영/녹음 영상 3종(말 위주, BGM 혼합, 10분 장편) 배치 후 실행:
   ```powershell
   python tools/verify_e2e_v15.py --skip-rehearsal
   ```
2. **클린 Windows PC 단독 EXE 검증:**
   - Python·FFmpeg 미설치 환경에서 `FlowForgeAIStudio_v1.6.0.exe` 실행 → SmartScreen, FFmpeg 자동 설치, `/api/system/dependencies`의 `stt.mode`, `<EXE>/config/qc_policy.json` 영속성 확인.
3. **DaVinci Resolve 18+ 가져오기:**
   - `File → Import → Timeline...`으로 `docs/reports/v1.5.0/sample_proj_fd149b9f_resolve.fcpxml` 불러와 마커 68개·오류 0건 확인 및 스크린샷 저장.
4. **Android 실기기 Tailscale HTTPS PWA:**
   - `tailscale serve --bg http://127.0.0.1:3100` 실행 후 Android Chrome에서 HTTPS 접속 → 홈 화면 설치, `flowforge-shell-v1.6` SW 등록, 화면 잠금 후 SSE 재연결, 비행기 모드 오프라인 셸 확인.

### T1. GitHub Actions CI/CD 파이프라인 구축 (P0)
- `.github/workflows/ci.yml` 신규 생성:
  - **Job 1 (`backend-and-ui-test` on `ubuntu-latest`):**
    - `sudo apt-get install -y ffmpeg` 설치 후 `backend/requirements-dev.txt` + `pytest` 설치
    - `python -m pytest -v` (FFmpeg 포함 전체 테스트 실행 — 현재 58개 이상)
    - `node tests/check_qc_ui.cjs` (UI 상태 계약 6/6)
    - `python -m py_compile backend/app/*.py desktop_launcher.py`
  - **Job 2 (`windows-exe-build` on `windows-latest`, 태그 `v*` 또는 수동 `workflow_dispatch`):**
    - `build_exe.ps1` 실행 → `--check` 자가 점검 → GitHub Actions Artifact / Release 업로드

### T2. 제어판 다중 워커 · STT 진단 UI 통합 (P1)
- `frontend/jobs-live.js`: 작업 목록 카드에 `job.worker_id` 뱃지 표시(다중 워커 병렬 처리 가시화).
- `frontend/index.html`: 초기 로드 시 `GET /api/system/dependencies`를 조회해 FFmpeg 상태, `stt.mode`/`stt.guidance`, `max_concurrent_media`를 상태 배너에 안전 DOM(`textContent`)으로 렌더링.

### T3. QC 세부 임계값 편집기 UI 추가 (P1)
- `frontend/qc.html`: 프리셋 선택 바 아래에 접이식(`<details>`) **세부 임계값 편집기** 추가.
- 9개 숫자 입력 필드(`target_lufs`, `max_true_peak_dbtp`, `silence_db`, `silence_min_seconds`, `max_silence_ratio`, `max_bad_frame_ratio`, `sync_tolerance_seconds`, `min_laplacian_variance`, `min_text_contrast`)를 현재 정책으로 채우고 저장 시 `PUT /api/qc/policy` (`{ overrides }`) 호출.
- `tests/check_qc_ui.cjs`에 프리셋/세부 편집기 안전 DOM 계약 검증 항목 추가.

### T4. Whisper 모델 선택 및 STT 품질 옵션화 (P1)
- `POST /api/projects/{id}/transcribe`에 선택 파라미터 `model_size` (`tiny` | `base` | `small`, 기본 `os.getenv("WHISPER_MODEL_SIZE", "tiny")`) 허용(허용 목록 외 값은 `HTTP 400`).
- `backend/app/worker_media.py`: 선택된 모델 크기로 `faster-whisper` 로드 후 기존 `gc.collect()` 메모리 해제 패턴 유지.
- `tests/test_v17_features.py`: 허용/비허용 모델 크기 검증 단위 테스트 추가.

### T5. 운영 백업·복구 및 디스크 정리 자동화 도구 (P2)
- `tools/backup_restore.py`:
  - `backup --dest <dir>`: SQLite `sqlite3.Connection.backup()` API로 WAL 일관성 백업 + `config/qc_policy.json`, `outputs/projects`, `outputs/reports` 아카이브 생성.
  - `restore --src <dir>`: 무결성 체크(`PRAGMA integrity_check`) 후 안전 복원.
- `tools/cleanup_outputs.py`:
  - `--days 30 --dry-run` 지원: 오래된 임시 파일(`.tmp`), 미사용 잠금 파일(`data/locks/*.lock` 중 비잠금 오래된 파일) 정리.

### T6. v1.7.0 필수 최적화 게이트 · 릴리스 마감 (P2)
- 모든 기능 구현 완료 후 **필수 최적화 점검** 수행:
  1. 백엔드 AST 중복/미사용 임포트 및 `py_compile` 검사
  2. SQLite 쿼리 플랜(`EXPLAIN QUERY PLAN`) 인덱스 활용 검증
  3. 정적 자산(HTML/JS/SW) 캐시 버전(`flowforge-shell-v1.7`) 및 번들 크기 점검
  4. 전체 `pytest` + `check_qc_ui.cjs` 100% 통과 확인
- `VERSION.txt`, `backend/app/version.py` → `1.7.0` 갱신, `v1.7.0` 태그 푸시, 복사 가능한 반응형 HTML 대시보드 보고서 발행.

---

## 3. 권장 실행 순서 및 의존성 흐름

```mermaid
flowchart LR
    T0["T0 실기기 4건 인수 (로컬)"] --> T6["T6 최적화 게이트 · v1.7.0 릴리스"]
    T1["T1 GitHub Actions CI/CD"] --> T2["T2 제어판 워커·STT 진단 UI"]
    T1 --> T3["T3 QC 세부 임계값 편집기"]
    T1 --> T4["T4 Whisper 모델 선택 옵션"]
    T2 --> T5["T5 백업·복구·정리 CLI"]
    T3 --> T5
    T4 --> T5
    T5 --> T6
```

---

## 4. 위험 요소 및 완화 전략

| 위험 요소 | 영향도 | 완화 전략 |
| :--- | :---: | :--- |
| GitHub Actions `ubuntu-latest`에서 Whisper 모델 다운로드 시간 초과 | 중간 | CI에서는 실제 STT 추론 테스트를 경량 모킹 또는 캐시(`actions/cache`)로 분리 |
| `small` Whisper 모델 선택 시 저사양 PC 메모리 부족(OOM) | 중간 | 기본값 `tiny` 유지, UI에 모델별 권장 RAM 표시 및 `int8` + `gc.collect()` 강제 |
| Windows EXE 자동 빌드 시 OpenCV/FFmpeg 경로 누락 | 높음 | CI Windows 잡에서 `--check` 및 핵심 API 스모크 테스트를 아티팩트 업로드 전 필수 실행 |
| 백업/정리 스크립트의 실수 파일 삭제 | 높음 | `cleanup_outputs.py` 기본 모드를 `--dry-run`으로 두고 `--apply` 명시 시에만 삭제 |

---

## 5. 최종 완료 정의 (Definition of Done)
- [ ] **T1~T5** 코드·워크플로·도구 구현 완료 및 신규 회귀 테스트 통과
- [ ] **GitHub Actions CI** 그린(Green) 배지 확인 (Linux 전체 테스트 + UI 계약)
- [ ] **필수 최적화 게이트** 통과 (인덱스·캐시·중복 코드·SW 캐시 검증)
- [ ] **T0 실기기 4건** 인수 결과 기록 완료
- [ ] `v1.7.0` 태그 푸시 및 **복사 가능한 반응형 HTML 결과보고서** 생성 완료
