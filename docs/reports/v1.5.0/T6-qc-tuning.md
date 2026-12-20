# T6 QC 휴리스틱 보정 및 회귀 테스트 — 완료 보고서

- 일시: 2026-12-21
- 변경 파일:
  - `config/qc_policy.json` (신규 — QC 정책 임계값 외부화)
  - `backend/app/qc_measurements.py` (`DEFAULT_POLICY`, `load_policy()` 추가)
  - `backend/app/worker_media.py` (`_clamp_subtitles_to_duration()`, `_probe_min_duration()` 추가)
  - `tests/test_qc_measurements.py` (회귀 테스트 2건 추가)
- 테스트 결과: **52 passed** (기존 50개 + 신규 2개, 20.48초)
- 상태: ✅ 완료

## 1. T2 발견 결함 수정 (`remove_silence` + `subtitle_sync`)
- **원인:** 무음 제거(`remove_silence`) 후 FFmpeg `trim`/`atrim` + `concat` 결과물의 영상/음성 스트림 길이 미세 차이로 인해 최종 `-shortest` 렌더 길이가 `format=duration`보다 짧아질 때, 매핑된 자막 종료 시각이 실제 렌더 길이를 초과해 `subtitle_sync = 0 (invalid_or_out_of_video_timing)` 오탐이 발생함.
- **조치:**
  - `_probe_min_duration()`으로 스트림 최소 길이(`-shortest` 기준)를 산출.
  - `_clamp_subtitles_to_duration()`으로 무음 제거 시 `effective_subtitles`와 `effective_reference`를 실제 렌더 길이 범위 `[0, duration]` 내로 안전하게 클램핑 (`start < end` 보장).
- **검증:** `test_remove_silence_clamps_subtitle_timing_within_rendered_duration`에서 무음 2초 포함 영상을 무음 제거 후 `silence_residue >= 70`, `subtitle_sync >= 70`, 전체 `PASS` 확인.

## 2. QC 정책 임계값 외부화 (`config/qc_policy.json`)
- 환경변수 `QC_POLICY_PATH` 또는 기본 경로 `config/qc_policy.json`에서 9개 임계값(`target_lufs`, `max_true_peak_dbtp`, `silence_db`, `silence_min_seconds`, `max_silence_ratio`, `max_bad_frame_ratio`, `sync_tolerance_seconds`, `min_laplacian_variance`, `min_text_contrast`)을 로드하도록 개선.
- 잘못된 타입이나 깨진 JSON이 들어와도 기본값(`DEFAULT_POLICY`)으로 안전하게 폴백 (`test_qc_policy_external_config_override`로 검증).

## 3. 오탐(FP) / 미탐(FN) 사례 및 튜닝 가이드

| 지표 | 오탐(FP) / 미탐(FN) 사례 | 현재 기본값 | 권장 튜닝 방향 (`config/qc_policy.json`) |
|---|---|---|---|
| `resolution_sharpness` | **오탐:** 아웃포커싱 배경(보케)이나 단색 슬라이드·화면 녹화에서 Laplacian 분산이 낮게 측정됨 | `min_laplacian_variance: 80.0` | 슬라이드/강연 영상은 `40.0~60.0`으로 완화 |
| `frame_stability` | **오탐:** 의도적인 정지 화면(PPT, 썸네일 인트로)이 `freezedetect`에 걸림 | `max_bad_frame_ratio: 0.05` | 정지 슬라이드 비중이 높은 강연은 `0.15~0.25`로 조정 또는 수동 검수 |
| `silence_residue` | **오탐:** 배경 소음이 매우 낮은 나레이션에서 자연스러운 호흡 간격(0.4~0.6초)이 무음으로 감지 | `silence_db: -35`, `silence_min_seconds: 0.4` | 호흡을 살리려면 `silence_min_seconds: 0.7`, `silence_db: -40` |
| `audio_loudness` | **미탐/편차:** 짧은 클립이나 BGM 비중이 높은 영상에서 통합 LUFS 변동이 큼 | `target_lufs: -14.0`, `max_true_peak_dbtp: -1.0` | 유튜브/쇼츠 기준 `-14.0` 유지, 팟캐스트는 `-16.0` |
| `subtitle_sync` | **오탐 (수정 완료):** 무음 제거 후 끝 시각 미세 초과로 0점 처리되던 현상 | `sync_tolerance_seconds: 0.3` | v1.5 클램핑 수정 적용 완료 (자연 발화 여유 필요 시 `0.4~0.5`) |
| `font_readability` | **미탐 한계:** 글리프 대비·경계만 측정하며 오탈자/줄바꿈 어색함(OCR/의미)은 평가하지 않음 | `min_text_contrast: 4.5` | WCAG AA 기준 `4.5` 유지, 의미 검수는 `/review.html` 수동 확인 |

## 4. 다음 작업
T7 운영 한계 문서화 (단일 워커, ASR 타이밍 한계, 백업·복구 절차) 및 README 반영
