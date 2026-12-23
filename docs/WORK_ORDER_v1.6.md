# FlowForge AI Studio — 작업 지시서 v1.6 (다중 워커 병렬화 · QC 프리셋 · 배포 고도화)

- 작성일: 2026-12-22
- 기준 버전: v1.5.0 (커밋 `43e0fda`)
- 목표 버전: v1.6.0
- 배경: v1.5.0에서 11대 핵심 기능과 T0~T8 자동 인수 검증(pytest 52개 + UI 계약 6개)을 완료했다. v1.6에서는 운영 한계로 남아 있던 **단일 워커 직렬 병목**과 **장르별 QC 정책 수동 JSON 편집** 문제를 해결하고, 실기기 배포 완성도를 높인다.

## 1. 작업 목록

| ID | 우선순위 | 작업 | 핵심 산출물 | 완료 기준 |
|---|---|---|---|---|
| T1 | P0 | 다중 워커 병렬 렌더 큐 및 프로젝트별 미디어 잠금 | `backend/app/media_guard.py`, `backend/app/db.py`, `backend/app/worker_media.py`, `docker-compose.yml` | 서로 다른 프로젝트는 최대 `FLOWFORGE_MAX_WORKERS`개 동시 렌더, 동일 프로젝트 중복 요청은 `HTTP 409` 및 직렬 보장, 워커별 하트비트 및 고아 작업 자동 복구 |
| T2 | P0 | QC 정책 프리셋 프로파일 API 및 웹 UI 전환 | `backend/app/qc_measurements.py`, `backend/app/main.py`, `frontend/qc.html`, `config/qc_policy.json` | 4종 프리셋(`default`, `youtube_vlog`, `lecture_slides`, `shorts_podcast`) 조회·즉시 적용 API(`GET/PUT /api/qc/policy`, `GET /api/qc/presets`) 및 `/qc.html` UI 전환·영속 저장 |
| T3 | P1 | Windows EXE 오프라인 STT 안내 및 SmartScreen 완화 가이드 | `desktop_launcher.py`, `backend/app/deps_manager.py`, `docs/reports/v1.6.0/` | EXE 진단 API에 `stt_mode`·안내 메시지 명시, 코드 서명/예외 등록 절차 문서화 |
| T4 | P1 | Tailscale HTTPS PWA 원클릭 가이드 | `docs/reports/v1.6.0/tailscale-https.md`, `README.md` | Android Chrome 오프라인 Service Worker 완전 활성화를 위한 `tailscale serve` 절차 검증 |
| T5 | P2 | 실기기 4건 인수 마감 및 v1.6.0 릴리스 | `VERSION.txt`, `backend/app/version.py`, `tests/`, 완료 보고서 | 전체 pytest + UI 계약 통과, 4건 실기기 체크리스트 완료 기록, `v1.6.0` 태그 |

## 2. 핵심 설계 상세

### T1 다중 워커 병렬 렌더 큐 (`media_guard.py` · `db.py` · `worker_media.py`)
- **기존 한계:** 단일 `media.lock`으로 모든 FFmpeg/Whisper 작업이 전역 직렬화되어 다중 프로젝트 동시 처리 불가.
- **개선 설계:**
  1. `media_slot(lock_key=None)` 지원:
     - `lock_key` 지정 시 `data/locks/project_<safe_key>.lock` 단위 파일 잠금으로 **동일 프로젝트 작업만 직렬화**.
     - 전체 동시 미디어 실행 수는 `FLOWFORGE_MAX_CONCURRENT_MEDIA`(기본값 `2`) 슬롯 파일(`slot_0.lock`..`slot_{N-1}.lock`)로 제어하여 CPU/RAM 과부하 방지.
     - `lock_key=None` 호출 시 기존 전역 호환성 유지(단일 슬롯 획득).
  2. `db.py` 워커 식별 및 안전 복구:
     - `jobs` 테이블에 `worker_id` 컬럼 추가(기존 SQLite DB에 안전한 `ALTER TABLE` 마이그레이션).
     - `claim_next_render(worker_id=...)`가 원자적으로 `queued → processing`과 `worker_id`를 기록.
     - `recover_interrupted_renders(worker_id=None)`가 지정 워커 또는 전역의 중단된 `processing` 작업을 `queued`로 복구.
  3. `worker_media.py` 동시 워커 풀:
     - `FLOWFORGE_WORKER_CONCURRENCY`(기본값 `1`, Docker 환경변수 확장 가능)에 따라 워커 스레드 풀 실행 및 워커별 하트비트 갱신.

### T2 QC 정책 프리셋 프로파일 (`qc_measurements.py` · `main.py` · `frontend/qc.html`)
- **4종 기본 프리셋:**
  - `default` (표준 균형): `-14.0 LUFS`, `min_laplacian_variance: 80.0`, `max_bad_frame_ratio: 0.05`
  - `youtube_vlog` (유튜브 브이로그·보케 허용): `min_laplacian_variance: 55.0`, `silence_min_seconds: 0.55`, `sync_tolerance_seconds: 0.35`
  - `lecture_slides` (PPT 강연·화면 녹화): `min_laplacian_variance: 40.0`, `max_bad_frame_ratio: 0.25`, `silence_db: -40`, `silence_min_seconds: 0.7`
  - `shorts_podcast` (쇼츠·팟캐스트 음성 중심): `target_lufs: -16.0`, `silence_min_seconds: 0.35`, `max_silence_ratio: 0.08`, `min_text_contrast: 4.5`
- **REST API:**
  - `GET /api/qc/presets` — 사용 가능한 프리셋 목록과 설명·임계값 반환
  - `GET /api/qc/policy` — 현재 활성 정책 및 적용된 프리셋명 반환
  - `PUT /api/qc/policy` — 프리셋명(`preset`) 또는 개별 임계값(`overrides`)을 검증 후 `config/qc_policy.json`(또는 `QC_POLICY_PATH`)에 영속 저장 및 즉시 런타임 반영
- **UI (`/qc.html`):**
  - 안전한 DOM API(`textContent`, `createElement`)만 사용하여 프리셋 드롭다운·적용 버튼·현재 정책 요약을 추가(XSS 방지 UI 계약 준수).

## 3. 완료 정의 (DoD)
- T1·T2 코드 구현 및 단위/통합 테스트 추가(기존 52개 테스트 + 신규 v1.6 테스트 전부 통과).
- `node tests/check_qc_ui.cjs` 6/6 계약 통과 유지.
- 기존 `v1.2~v1.5` SQLite DB 및 `config/qc_policy.json`과 100% 하위 호환.
