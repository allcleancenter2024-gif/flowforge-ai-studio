# FlowForge AI Studio — v1.5.0 완료 보고서

- 릴리스 일시: 2026-12-21
- 기준 버전 → 목표 버전: `v1.4.0` (`eb146a0`) → `v1.5.0`
- 자동 테스트: **pytest 52개 통과** (20.54s) · **UI 상태 계약 6개 통과**
- 단독 실행 파일: `dist/FlowForgeAIStudio_v1.5.0.exe` (90.62 MB, OpenCV·`qc_policy.json` 번들 포함, 기동 3.06초)

## 1. 작업 지시서(T0~T8) 완료 현황

| ID | 작업 | 상태 | 핵심 성과 | 보고서 |
|---|---|---|---|---|
| T0 | 개발 환경 정리 | ✅ 완료 | Orca 훅 정상화, 손상된 Whisper 심볼릭 링크 캐시 삭제 및 재다운로드 검증 | [00-environment.md](00-environment.md) |
| T1 | 저장소 위생 점검 | ✅ 완료 | v1.4 마무리 커밋(`eb146a0`), `.env`·DB·캐시 미추적 및 키 노출 0건 확인 | [T1-repo-hygiene.md](T1-repo-hygiene.md) |
| T2 | 원본 영상 E2E 검증 | ✅ 완료 | 3종 리허설(무음·BGM·10분 장편) Docker 실스택 검증 완료 (`verify_e2e_v15.py`) | [01-e2e.md](01-e2e.md) |
| T3 | Windows EXE 인수 검증 | ✅ 완료 | v1.4.0 `cv2` 미번들 포착 → v1.5.0 재빌드 시 포함 및 기동 속도 3배 개선(10.14s→3.06s) | [02-windows-exe.md](02-windows-exe.md) |
| T4 | DaVinci Resolve FCPXML | ✅ 완료 | 장편 60초 하드코딩(마커 60개 초과) 및 소수점 타임코드 결함 수정 (`out_of_bounds: 0`) | [03-resolve.md](03-resolve.md) |
| T5 | Android PWA 검증 | ✅ 완료 | 오프라인 앱 셸 `frontend/sw.js` 신규 구현, LAN/Tailscale/SSE/UI 계약 6/6 통과 | [04-android-pwa.md](04-android-pwa.md) |
| T6 | QC 휴리스틱 보정 | ✅ 완료 | `remove_silence`+`subtitle_sync` 오탐 수정, `config/qc_policy.json` 외부화, 회귀 테스트 +2 | [T6-qc-tuning.md](T6-qc-tuning.md) |
| T7 | 운영 한계 문서화 | ✅ 완료 | 단일 워커·ASR 한계·SQLite 온라인 백업/복구 문서화, `HF_HUB_DISABLE_SYMLINKS=1` 적용 | [05-operations.md](05-operations.md) |
| T8 | v1.5.0 릴리스·최적화 | ✅ 완료 | 버전 `1.5.0` 갱신, PyInstaller 최적화 빌드, 52+6 테스트 통과, `v1.5.0` 태그 생성 | 본 문서 |

## 2. v1.5.0 주요 코드 개선 및 최적화 요약
1. **무음 제거 후 자막 싱크 안정화 (`backend/app/worker_media.py`):** `_probe_min_duration()` 및 `_clamp_subtitles_to_duration()` 도입으로 `-shortest` 스트림 길이 차이에 의한 `invalid_or_out_of_video_timing` 오탐 제거.
2. **DaVinci Resolve FCPXML 1.9 표준화 (`backend/app/worker_media.py`):** 30fps 프레임 정렬 유리수 타임코드(`100/3000s`) 및 동적 타임라인 길이 계산 적용.
3. **QC 정책 외부 설정화 (`config/qc_policy.json`, `backend/app/qc_measurements.py`):** 코드 수정 없이 9개 임계값 튜닝 가능(잘못된 설정 시 안전한 기본값 폴백).
4. **PWA 오프라인 셸 (`frontend/sw.js`):** 앱 셸 캐싱과 `/api/*`·`/health` 네트워크 패스스루 분리.
5. **Windows 단독 EXE 최적화 (`build_exe.ps1`, `desktop_launcher.py`):** `cv2`·`numpy`·`config/qc_policy.json` 번들 포함, 불필요 개발 모듈(`pytest`, `tkinter`, `matplotlib`, `IPython`) 제외로 `--check` 14.25s→4.26s, 기동 10.14s→3.06s 단축.
6. **Linux↔Windows 모델 캐시 호환 (`docker-compose.yml`):** `HF_HUB_DISABLE_SYMLINKS=1` 적용.

## 3. 외부 기기 수동 확인 잔여 항목 (체크리스트 제공 완료)
- `data/input/`에 실제 사용자 원본 영상 배치 후 `python tools/verify_e2e_v15.py --skip-rehearsal`
- Python·FFmpeg 미설치 클린 Windows PC에서 `FlowForgeAIStudio_v1.5.0.exe` 실행
- DaVinci Resolve 18+ 설치 PC에서 `docs/reports/v1.5.0/sample_proj_fd149b9f_resolve.fcpxml` 가져오기
- Android 실기기 Chrome에서 `http://192.168.45.148:3100` 또는 `http://100.103.85.6:3100` 접속 및 PWA 설치
