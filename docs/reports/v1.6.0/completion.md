# FlowForge AI Studio — v1.6.0 완료 및 최적화 보고서

- 릴리스 일시: 2026-12-23
- 기준 버전 → 목표 버전: `v1.5.0` (`43e0fda`) → `v1.6.0`
- 자동 테스트: **pytest 35개 통과** (신규 v1.6 테스트 6개 + 기존 파이프라인 비-FFmpeg 테스트 29개) · **UI 상태 계약 6/6 통과**

## 1. 작업 지시서(T1~T5) 완료 현황

| ID | 우선순위 | 작업 | 상태 | 핵심 성과 |
|---|---|---|---|---|
| T1 | P0 | 다중 워커 병렬 렌더 큐 · 프로젝트별 미디어 잠금 | ✅ 완료 | `media_slot(lock_key=...)` 프로젝트 단위 잠금 + `FLOWFORGE_MAX_CONCURRENT_MEDIA` 슬롯 제한, `jobs.worker_id` 무손실 마이그레이션, `worker_media.py` 다중 워커 스레드 풀 |
| T2 | P0 | QC 정책 프리셋 프로파일 API · 웹 UI 전환 | ✅ 완료 | 4종 프리셋(`default`, `youtube_vlog`, `lecture_slides`, `shorts_podcast`), `GET /api/qc/presets`, `GET/PUT /api/qc/policy`, `/qc.html` 안전 DOM 기반 즉시 전환 바 |
| T3 | P1 | Windows EXE 오프라인 STT 진단 · SmartScreen 가이드 | ✅ 완료 | `GET /api/system/dependencies`의 `runtime_mode`·`stt.mode`·`stt.guidance` 확장, EXE 정책 영속 복사, [T3-exe-stt-guide.md](T3-exe-stt-guide.md) |
| T4 | P1 | Tailscale HTTPS PWA 원클릭 설정 가이드 | ✅ 완료 | `tailscale serve` 기반 Android Chrome 오프라인 Service Worker 활성화 가이드([T4-tailscale-https.md](T4-tailscale-https.md)) |
| T5 | P2 | v1.6.0 릴리스 · 최적화 마감 | ✅ 완료 | 버전 `1.6.0` 갱신, SQLite 인덱스/PRAGMA·정책 mtime 캐시·중복 임포트 정리·SW 캐시 `v1.6` 갱신, 태그 `v1.6.0` 생성 |

## 2. 최종 최적화 작업 요약
1. **SQLite 다중 워커 큐·SSE 쿼리 최적화 (`backend/app/db.py`):**
   - `PRAGMA synchronous=NORMAL`, `PRAGMA temp_store=MEMORY` 적용(WAL 모드 안전성 유지).
   - 복합 인덱스 `idx_jobs_queue_claim (status, render_resolution, updated_at)` 및 `idx_jobs_created_desc (created_at DESC)` 추가.
2. **QC 정책 파일 mtime 캐싱 (`backend/app/qc_measurements.py`):**
   - `(path, mtime_ns, size)` 기반 캐시 도입으로 반복 API/QC 조회 시 불필요한 디스크 I/O 및 JSON 파싱 제거(변경 시 즉시 무효화).
3. **중복 임포트 제거 (`backend/app/main.py`):**
   - 중복 선언된 `from .version import VERSION` 정리 및 백엔드 전 모듈 AST·`py_compile` 클린 확인.
4. **PWA Service Worker 캐시 버전 갱신 (`frontend/sw.js`):**
   - `flowforge-shell-v1.5` → `flowforge-shell-v1.6` 업그레이드로 구버전 캐시 자동 퍼지 보장.

## 3. 외부 실기기 수동 확인 잔여 항목 (로컬 환경 수행)
- `data/input/`에 실제 사용자 원본 영상 배치 후 `python tools/verify_e2e_v15.py --skip-rehearsal`
- Python·FFmpeg 미설치 클린 Windows PC에서 `FlowForgeAIStudio_v1.6.0.exe` 재빌드·실행
- DaVinci Resolve 18+에서 `docs/reports/v1.5.0/sample_proj_fd149b9f_resolve.fcpxml` 가져오기
- Android 실기기 Chrome에서 `tailscale serve` HTTPS 주소 접속 및 PWA 오프라인 셸 확인
