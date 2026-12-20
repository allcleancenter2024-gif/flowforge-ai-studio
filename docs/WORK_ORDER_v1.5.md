# FlowForge AI Studio — 작업 지시서 v1.5 (인수 검증 및 배포 안정화)

- 작성일: 2026-12-21
- 기준 버전: v1.4.0 (커밋 `0fb0dfc`)
- 목표 버전: v1.5.0
- 현재 진행률: 핵심 기능 약 85~90% / 인수 검증 미완료

## 0. 배경
v1.4.0에서는 실측 기반 QC 6개 항목과 자동 보정을 완료했다(테스트 50개, UI 계약 6개 통과).
README에 명시된 미검증 항목(실제 원본 영상, Android, Resolve, Windows EXE)과 저장소 정리를 v1.5에서 완료한다.

## 1. 작업 목록

| ID | 우선순위 | 작업 | 산출물 | 완료 기준 |
|---|---|---|---|---|
| T0 | P0 | 개발 환경 정리 (Antigravity Orca 훅 수정, Whisper 모델 캐시 재다운로드) | 정상 동작하는 도구 / 모델 | 에이전트 도구 호출 정상, `config.json`·`tokenizer.json` 읽기 가능 |
| T1 | P0 | 저장소 위생 점검 (`.env`, `.pytest_tmp/`, `__pycache__/`, `data/*.db*`, `outputs/` 제외 확인) | `.gitignore` 갱신, 필요 시 히스토리 정리 | `git ls-files`에 비밀·캐시 파일 없음, 노출된 키 교체 |
| T2 | P0 | 사용자 원본 영상 E2E 검증 (업로드 → 무음 제거 → Whisper STT → 자막 → 렌더 → QC) | `docs/reports/v1.5.0/01-e2e.md`, 결과 JSON | 서로 다른 원본 3개 이상에서 PASS 또는 원인이 기록된 `needs_manual_review` |
| T3 | P1 | Windows EXE 인수 검증 (`FlowForgeAIStudio_v1.4.0.exe`) | `02-windows-exe.md` | 클린 PC에서 FFmpeg 자동 설치, 진단, 렌더, 한글 폰트 정상 |
| T4 | P1 | DaVinci Resolve FCPXML 실제 가져오기 | `03-resolve.md`, 스크린샷 | 타임라인·자막 마커가 정상 배치됨, 오류 0 |
| T5 | P1 | Android 실기기 PWA 검증 (LAN / Tailscale) | `04-android-pwa.md` | 접속, 홈 화면 추가, SSE 진행률, 검수 재생, 오프라인 셸 동작 |
| T6 | P2 | QC 휴리스틱 보정 (선명도·정책 점수 임계값을 실제 영상으로 튜닝) | 임계값 설정 파일, 회귀 테스트 | 오탐/미탐 사례 표 작성, 기존 50개 테스트 유지 |
| T7 | P2 | 운영 한계 문서화 (단일 워커, ASR 타이밍 한계, 백업·복구 절차) | `05-operations.md` | 운영 가이드 README 반영 |
| T8 | P2 | v1.5.0 릴리스 (버전 갱신, 전체 테스트, 태그, EXE 재빌드) | `VERSION.txt`, `version.py`, tag `v1.5.0` | pytest 전체 통과, 완료 보고서 생성 |

## 2. 상세 지시

### T0 개발 환경
1. `C:\Users\Home_care\.gemini\config\hooks.json`에서 `orca-status` command 앞뒤의 `\"`를 지우거나 블록을 삭제한다.
2. `data/models/huggingface/hub/models--Systran--faster-whisper-tiny`를 삭제한 뒤 STT를 1회 실행해 다시 내려받는다.

### T1 저장소 위생
```powershell
git ls-files | Select-String -Pattern "\.env$|\.db|pytest_tmp|__pycache__|outputs/videos"
```
- 검색되면 `git rm --cached`로 추적을 해제하고 `.gitignore`에 추가한다.
- `.env`가 커밋된 적이 있으면 그 안의 API 키를 모두 교체한다.

### T2 원본 영상 E2E
- 샘플 구성: 말 위주 영상 1, 배경음악이 섞인 영상 1, 10분 이상 장편 1.
- 기록 항목: 처리 시간, 6개 QC 점수, 재시도 횟수, 수동 검수 사유.
- 실행 도구: `tools/verify_qc_pipeline.py`, `tools/verify_runtime.py`.

### T3 Windows EXE
- Python과 FFmpeg가 없는 PC 또는 VM에서 실행한다.
- 확인 항목: 진단 화면, FFmpeg 자동 설치, 다운로드 라우트, Noto CJK 폰트 렌더.

### T4 Resolve
- Resolve 18 이상에서 `File → Import → Timeline`으로 불러와 자막 마커와 컷 위치를 확인한다.

### T5 Android
- Chrome에서 `http://<PC_IP>:3100`에 접속하고 PWA를 설치한다.
- 렌더 중 화면 잠금 후 복귀했을 때 SSE가 재연결되는지 확인한다.

## 3. 일정 (권장)
| 주차 | 작업 |
|---|---|
| 1주차 | T0, T1, T2 |
| 2주차 | T3, T4, T5 |
| 3주차 | T6, T7, T8 |

## 4. 위험 요소
- 실제 영상에서 휴리스틱 점수 오탐 → T6에서 임계값을 조정한다.
- EXE 백신 오탐 → 코드 서명이나 예외 등록 안내를 마련한다.
- 단일 워커 병목 → v1.6 다중 워커 과제로 넘긴다.

## 5. 완료 정의 (DoD)
- T0~T5 산출물 보고서 작성, pytest 전체 통과, `v1.5.0` 태그와 EXE 배포 완료.
