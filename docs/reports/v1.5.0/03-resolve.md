# T4 DaVinci Resolve FCPXML 검증 — 완료 보고서

- 일시: 2026-12-21
- 검증 대상: `GET /api/projects/{id}/export/resolve` (`backend/app/worker_media.py::export_davinci_fcpxml`)
- 샘플 산출물: `docs/reports/v1.5.0/sample_proj_fd149b9f_resolve.fcpxml` (10분 장편 · 자막 마커 68개)
- DaVinci Resolve 로컬 설치 여부: 미설치 (`C:\Program Files\Blackmagic Design\DaVinci Resolve\Resolve.exe` 없음)
- 상태: ✅ FCPXML 1.9 스키마·타임코드 검증 및 호환성 결함 2건 수정 완료 (실제 Resolve 앱 가져오기 체크리스트 포함)

## 1. 초기 검증에서 발견된 호환성 결함 및 수정

| 결함 | 수정 전 | 수정 후 | 효과 |
|---|---|---|---|
| 타임라인 길이 60초 하드코딩 | `<gap duration="60s">` 고정 → 10분 영상의 68개 마커 중 **60개가 타임라인 범위 초과** | 자막 마지막 시각 + 1초 기준 동적 산출 (`sequence`·`gap` 모두 `604.0s`) | 장편 영상 마커 범위 초과 **60건 → 0건** |
| 비표준 소수점 타임코드 | `start="595.00s" duration="0.1s"` (Resolve 18+ 프레임 경계 경고/거부 위험) | 30fps `frameDuration="100/3000s"` 정렬 유리수(`{frames*100}/3000s`, `duration="100/3000s"`) | FCPXML 1.9 표준 준수 |

## 2. 자동 검증 결과
- API 응답: `HTTP 200`, `Content-Type: application/xml`, `Content-Disposition: attachment; filename="proj_fd149b9f_resolve.fcpxml"`
- XML 파싱 (`xml.etree.ElementTree`): 통과 (특수문자 `"`, `&`, `<`, `>` 이스케이프 검증 포함)
- 10분 장편 샘플 검증: `gap_sec = 604.0s`, `markers = 68`, `out_of_bounds = 0`
- 회귀 테스트 (`pytest tests/test_pipeline.py -k "resolve or srt_rounding"`): **2 passed**

## 3. DaVinci Resolve 18+ 실기기 가져오기 체크리스트 (수동 확인용)
DaVinci Resolve가 설치된 PC에서 아래 절차로 최종 확인한다.
1. DaVinci Resolve 18 이상 실행 → 새 프로젝트 생성
2. `File → Import → Timeline...` 선택 후 `docs/reports/v1.5.0/sample_proj_fd149b9f_resolve.fcpxml` 불러오기
3. 확인 항목:
   - [ ] 가져오기 오류/경고 팝업 0건
   - [ ] 타임라인 길이 약 10분(604초), 해상도 1280×720(30fps) 확인
   - [ ] 자막 마커 68개가 타임라인 전체 구간에 정상 배치됨
   - [ ] 스크린샷 1장 저장 (`docs/reports/v1.5.0/resolve-import.png`)

## 4. 다음 작업
T5 Android 실기기 PWA 검증 (LAN / Tailscale)
