# FlowForge AI Studio — v1.7.0 완료 및 최적화 보고서

- 릴리스 일시: 2026-12-23
- 기준 버전 → 목표 버전: `v1.6.0` (`18972d0`) → `v1.7.0`
- 자동 테스트: **pytest 39개 통과** (v1.7 신규 4개 + v1.6 6개 + 파이프라인 29개) · **UI 상태 계약 7/7 통과** · **AST 중복 임포트 0건**

## 1. 작업 지시서(T1~T6) 완료 현황

| ID | 우선순위 | 작업명 | 상태 | 핵심 성과 |
|---|---|---|---|---|
| T0 | P0 | 외부 실기기 4건 최종 인수 (로컬 환경) | ⏳ 로컬 대기 | 체크리스트·자동화 스크립트 완비 (클라우드 VM 외부 실기기 확인 필요) |
| T1 | P0 | GitHub Actions CI/CD 파이프라인 | ✅ 완료 | `.github/workflows/ci.yml` — Linux(`ffmpeg`+`pytest`+`check_qc_ui.cjs`) 및 태그/수동 Windows EXE 빌드·자가점검 |
| T2 | P1 | 제어판 다중 워커 · STT 진단 UI 통합 | ✅ 완료 | `frontend/jobs-live.js` `worker_id` 표시, `frontend/index.html` FFmpeg/STT 모드·안내·동시 슬롯 진단 표시 |
| T3 | P1 | QC 9개 세부 임계값 편집기 UI | ✅ 완료 | `frontend/qc.html` 접이식 9개 임계값 편집·저장 UI(안전 DOM 전용) + `check_qc_ui.cjs` 7번째 계약 검증 추가 |
| T4 | P1 | Whisper 모델 크기 선택 옵션 | ✅ 완료 | `worker_media.py`/`main.py`/`index.html` `tiny`·`base`·`small` 선택 및 비허용 모델 `HTTP 400` 검증 |
| T5 | P2 | 운영 백업·복구 및 디스크 정리 CLI | ✅ 완료 | `tools/backup_restore.py`(WAL 온라인 백업·무결성 복원), `tools/cleanup_outputs.py`(기본 `--dry-run` 안전 정리) |
| T6 | P2 | 필수 최적화 게이트 · v1.7.0 릴리스 | ✅ 완료 | SQLite `EXPLAIN QUERY PLAN` 복합 인덱스 활용 검증, AST 중복 임포트 0건, SW 캐시 `v1.7` 갱신, 태그 `v1.7.0` 푸시 |

## 2. 필수 최적화 게이트 점검 결과
1. **SQLite 쿼리 플랜 검증:** `EXPLAIN QUERY PLAN` 테스트(`test_v17_sqlite_query_plan_uses_composite_index`)로 다중 워커 큐 클레임 쿼리가 `idx_jobs_queue_claim` 인덱스를 실제로 사용함을 확인.
2. **코드 위생(AST·컴파일):** `backend/app/*.py`, `tools/*.py`, `desktop_launcher.py`, `tests/*.py` 전 모듈 중복 임포트 0건, `py_compile` 0오류 확인.
3. **PWA 캐시 최적화:** `frontend/sw.js`를 `flowforge-shell-v1.7`로 갱신해 신규 제어판·QC 세부 편집기 UI가 구버전 캐시와 충돌 없이 즉시 반영되도록 보장.
4. **테스트 동적화:** `test_v16_features.py`의 버전 검증을 `app.version.VERSION` 동적 참조로 개선해 향후 릴리스 시 불필요한 테스트 수정 제거.
