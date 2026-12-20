# T1 저장소 위생 점검 — 완료 보고서

- 일시: 2026-12-21
- 기준 커밋: `eb146a0` (`chore(release): finalize v1.4.0 QC measurement docs, verification tools and tests`)
- 상태: ✅ 완료

## 1. 사전 정리 (v1.4.0 마무리)
- 로컬 Python 3.14 환경에 누락된 `opencv-python-headless`를 설치 후 전체 `pytest` 실행 → **50개 통과** (`50 passed, 1 warning in 17.41s`).
- 작업 트리에 남아 있던 v1.4.0 관련 변경 파일과 보고서를 커밋 `eb146a0`으로 정리 완료.

## 2. 추적 파일 점검 (`git ls-files`)
| 점검 대상 | 결과 | 비고 |
|---|---|---|
| `.env` / `.env.local` | ✅ 미추적 | `.gitignore`에 포함됨 |
| `.pytest_tmp/` / `.pytest_cache/` | ✅ 미추적 | `.gitignore`에 포함됨 |
| `__pycache__/` / `*.pyc` | ✅ 미추적 | `.gitignore`에 포함됨 |
| `data/*.db*` / `data/` | ✅ 미추적 | `.gitignore`에 포함됨 |
| `outputs/videos/*`, `outputs/reports/*`, `outputs/projects/`, `outputs/gemini_config.json` | ✅ 미추적 | `.gitkeep` 2개만 추적 중 |
| `build/`, `dist/`, `*.spec`, `*.exe` | ✅ 미추적 | `.gitignore`에 포함됨 (`build_exe.ps1`, `desktop_launcher.py`만 추적) |

## 3. Git 히스토리 및 비밀 키 점검
| 점검 항목 | 결과 | 상세 |
|---|---|---|
| `.env` 커밋 이력 (`git log --all -- .env`) | ✅ 없음 | 커밋된 적 없음 |
| 로컬 `.env` 구성 키 | ✅ 안전 | `LM_STUDIO_API_BASE`만 존재 (외부 유료 API 키 없음) |
| 히스토리 내 키 패턴 스캔 (`AIza`, `sk-`, `ghp_`, Private Key 등) | ✅ 안전 | 테스트용 모의 키(`AIzaMockKey123`, `AIzaTestFreeKey123456`) 외 실제 키 노출 없음 |
| 저장소 크기 (`git count-objects -vH`) | ✅ 정상 | 약 467 KiB (대용량 바이너리 혼입 없음) |

## 4. 결론 및 조치
- `.gitignore` 규칙과 실제 추적 상태가 모두 정상이며, 별도의 히스토리 정리나 API 키 교체는 필요하지 않음.

## 5. 다음 작업 (T2) 준비 사항
- `data/input/` 폴더에는 현재 `.gitkeep`만 존재하며 사용자 원본 영상이 없음.
- T2(사용자 원본 영상 E2E 검증)를 진행하려면 아래 3종 이상의 원본 영상을 `data/input/`에 배치하거나 경로를 알려줘야 함:
  1. 말 위주 영상 1개
  2. 배경음악이 섞인 영상 1개
  3. 10분 이상 장편 영상 1개
