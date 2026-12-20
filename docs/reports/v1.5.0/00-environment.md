# T0 개발 환경 정리 — 완료 보고서

- 일시: 2026-12-21
- 상태: ✅ 완료 (모델 재다운로드는 최초 STT 실행 시 자동 수행)

## 1. Antigravity Orca 훅
| 항목 | 결과 |
|---|---|
| 에이전트 도구 호출 (파일 읽기·명령 실행) | ✅ 정상 |
| 조치 | 사용자 측 hooks.json 수정 및 재시작 |

## 2. Whisper 모델 캐시
| 항목 | 결과 |
|---|---|
| 증상 | `snapshots/*/config.json`, `model.bin`, `tokenizer.json`, `vocabulary.txt` 모두 `ReparsePoint`, 크기 0, Windows에서 열기 불가 |
| 원인 | Docker(Linux) 컨테이너가 HuggingFace 캐시에 만든 심볼릭 링크를 Windows가 해석하지 못함 |
| 조치 | `data/models/huggingface/hub/models--Systran--faster-whisper-tiny` 삭제 |
| 재다운로드 | 최초 STT 실행 시 자동 다운로드 (네트워크 필요) |

### 재발 방지 권장
- Windows 로컬(EXE·로컬 Python)과 Docker가 같은 모델 캐시를 공유하면 같은 문제가 반복된다.
- 권장: 컨테이너 환경변수에 `HF_HUB_DISABLE_SYMLINKS=1` 추가, 또는 로컬과 Docker의 캐시 경로 분리.

## 3. 부가 발견 사항
- 작업 트리에 **커밋되지 않은 v1.4 변경**이 다수 존재 (`backend/app/*.py`, `tests/*`, `tools/*`, `docs/reports/v1.4.0/*`, 신규 `docs/ACCEPTANCE_v1.4.md`, `docs/WORK_ORDER_v1.4.md` 등).
- T1 진행 전에 이 변경을 v1.4 마무리 커밋으로 정리할지 결정이 필요하다.

## 4. 다음 작업
T1 저장소 위생 점검
