# T3 Windows EXE 인수 검증 — 완료 보고서

- 일시: 2026-12-21
- 검증 대상: `dist/FlowForgeAIStudio_v1.4.0.exe` (57.48 MB)
- 실행 도구: `tools/verify_exe_v15.py`
- 원본 데이터: `docs/reports/v1.5.0/02-windows-exe-results.json`
- 상태: ✅ 로컬 실기동 검증 완료 (T8 EXE 재빌드 시 반영할 패키징 보완점 2건 발견 · 클린 PC 체크리스트 포함)

## 1. 항목별 검증 결과

| 검증 항목 | 결과 | 상세 근거 |
|---|---|---|
| `--check` 자가 점검 | ✅ 통과 | 종료 코드 0 (14.25초), `ffmpeg=True`, 번들 프론트엔드 마운트 정상 |
| 단독 서버 기동 (`--no-browser --port 8299`) | ✅ 통과 | 10.14초 내 기동, `/health` → `{"status":"healthy","version":"1.4.0"}` |
| 내장 UI 라우팅 (`/`, `/qc.html`, `/review.html`, `/jobs-live.js`) | ✅ 통과 | 4개 경로 모두 HTTP 200 |
| 진단 API (`/api/system/dependencies`) | ✅ 통과 | FFmpeg/FFprobe 경로 자동 탐지 성공 (`ffmpeg-8.1.2-full_build`) |
| Docker 웹 UI → EXE 다운로드 라우트 (`/api/system/download-exe`) | ✅ 통과 | HTTP 200, `attachment; filename="FlowForgeAIStudio_v1.4.0.exe"`, 60,269,537 bytes, PE 헤더(`MZ`) 확인 |
| 한글 자막 동기 렌더 (`POST /api/projects/{id}/render`) | ⚠️ 부분 통과 | HTTP 200, MP4 렌더 성공(0.66초), 단 EXE 내 `cv2` 미번들로 `resolution_sharpness`/`font_readability` 미측정(`null`) |

## 2. 발견된 패키징 보완 사항 (T8 EXE 재빌드 반영 대상)
1. **OpenCV(`cv2`) 미포함:** v1.4.0 EXE 빌드 당시 로컬 Python 3.14 환경에 `opencv-python-headless`가 없어 `resolution_sharpness`와 `font_readability` 측정이 `unverified (measurement_not_run)`로 처리됨. (T1에서 로컬 환경에 설치 완료했으므로 T8 재빌드 시 자동 포함 가능, `build_exe.ps1`에 `cv2` hiddenimport 확인 필요.)
2. **`faster-whisper` 미포함 (`faster_whisper_installed: false`):** 단독 EXE에서 오프라인 STT를 지원하려면 로컬 빌드 환경에 `faster-whisper` 설치 후 번들하거나, EXE 진단 화면에서 "STT는 Docker 또는 별도 설치 필요" 안내를 명확히 해야 함.
3. **자체 EXE 서버의 `/api/system/download-exe` 404:** Docker 웹 UI에서는 정상(200)이지만, EXE를 직접 실행 중일 때는 `dist/` 탐색 경로가 달라 404를 반환함 (단독 실행 중에는 이미 EXE를 실행 중이므로 치명적이지 않음).

## 3. 클린 PC / VM 인수 검증 체크리스트 (외부 기기 수동 확인용)
현재 PC에는 Python과 FFmpeg가 이미 설치되어 있으므로, 아래 항목은 Python·FFmpeg가 없는 클린 Windows 10/11 PC 또는 Windows Sandbox에서 T8 재빌드본(`v1.5.0`)으로 최종 확인한다.
- [ ] Windows Defender SmartScreen 경고 여부 및 예외 안내 확인
- [ ] FFmpeg 미설치 환경에서 자동 설치(`winget` 또는 `gyan.dev` zip 폴백) 동작 확인
- [ ] 방화벽 허용 팝업 후 같은 Wi-Fi Android 기기에서 `http://<PC_IP>:8200` 접속 확인
- [ ] 한글 자막(맑은 고딕 / Noto CJK) 렌더 및 `font_readability` 실측 점수 ≥ 70 확인

## 4. 다음 작업
T4 DaVinci Resolve FCPXML 실제 가져오기 검증
