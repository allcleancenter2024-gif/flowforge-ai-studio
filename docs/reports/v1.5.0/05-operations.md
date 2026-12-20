# T7 운영 한계 및 백업·복구 가이드 (v1.5)

- 일시: 2026-12-21
- 적용 대상: FlowForge AI Studio (Docker Compose 및 Windows 단독 EXE)
- 상태: ✅ 완료 (README 반영 및 `docker-compose.yml` 심볼릭 링크 방지 적용)

## 1. 아키텍처 및 운영 한계

### 1.1 단일 워커 및 직렬 미디어 처리
- **구조:** `flowforge-worker` 1개 + SQLite WAL(`busy_timeout=30000`) + 공유 파일 잠금(`media_guard.serialized_media`).
- **한계:** FFmpeg 렌더와 Whisper STT는 한 번에 1개 작업만 실행된다. 여러 렌더 요청은 SQLite 큐에 순서대로 대기하며, 같은 프로젝트의 중복 렌더 요청은 `HTTP 409`를 반환한다.
- **권장 운영:** 동시 대량 배치가 필요할 경우 큐에 순차 등록해 처리한다(10분 720p 영상 기준 업로드+STT+렌더+QC 약 72초). 다중 워커 분산 처리는 v1.6 이월 과제다.

### 1.2 ASR(Whisper) 타이밍 및 QC 휴리스틱 한계
- **ASR 타이밍:** `faster-whisper` (`tiny`, CPU `int8`) 분절은 음소 수준의 독립 정답(ground truth)이 아닌 추정치다. 빠른 발화·강한 배경음악·겹치는 대화에서는 0.3~0.5초 편차가 발생할 수 있다.
- **휴리스틱 지표:** `resolution_sharpness`(Laplacian 분산)와 `frame_stability`(freezedetect)는 영상 성격(PPT 슬라이드, 아웃포커싱 등)에 따라 오탐이 생길 수 있다. `config/qc_policy.json`(또는 `QC_POLICY_PATH`)에서 임계값을 조정한다.
- **가독성 측정:** `font_readability`는 최대 8개 자막 중간 시점의 글리프 대비·경계 여백을 측정하며, 오탈자·번역 품질·OCR 의미 평가는 수행하지 않는다. 최종 발행 전 `/review.html` 육안 검수를 권장한다.
- **Windows·Docker 모델 캐시 공유:** Linux 컨테이너가 HuggingFace 캐시에 만든 심볼릭 링크는 Windows에서 열리지 않는다(`ReparsePoint` 크기 0). `docker-compose.yml`에 `HF_HUB_DISABLE_SYMLINKS=1`을 추가해 재발을 방지했다.

## 2. 백업 절차

운영 데이터는 아래 3개 경로에 집중되어 있다.
1. `data/flowforge.db` (+ `-wal`, `-shm`): 프로젝트 작업 큐·상태 이력
2. `outputs/projects/`, `outputs/videos/`, `outputs/reports/`: 프로젝트 메타·자막·렌더 영상·QC 리포트
3. `config/qc_policy.json`, `.env`, `assets/fonts/`: 정책·환경·사용자 폰트

### 2.1 온라인 안전 백업 (SQLite WAL 포함)
```powershell
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$bak = "D:\FlowForge_Backups\$stamp"
New-Item -ItemType Directory -Force $bak | Out-Null

# 1. SQLite 일관성 백업 (컨테이너 내부 sqlite3 online backup API 사용)
docker compose exec -T api python -c "import sqlite3; src=sqlite3.connect('/app/data/flowforge.db'); dst=sqlite3.connect('/app/data/flowforge_backup.db'); src.backup(dst); dst.close(); src.close()"
Move-Item "D:\FlowForge AI Studio\data\flowforge_backup.db" "$bak\flowforge.db"

# 2. 프로젝트·설정·폰트 백업
Copy-Item -Recurse "D:\FlowForge AI Studio\outputs\projects" "$bak\projects"
Copy-Item -Recurse "D:\FlowForge AI Studio\outputs\reports" "$bak\reports"
Copy-Item "D:\FlowForge AI Studio\config\qc_policy.json" "$bak\"
Copy-Item "D:\FlowForge AI Studio\.env" "$bak\"
```

## 3. 복구 절차

### 3.1 DB 및 프로젝트 복구
```powershell
# 1. 서비스 중지
docker compose stop api worker

# 2. 기존 WAL/SHM 제거 후 백업 DB 복원
Remove-Item "D:\FlowForge AI Studio\data\flowforge.db*" -Force -ErrorAction SilentlyContinue
Copy-Item "D:\FlowForge_Backups\<STAMP>\flowforge.db" "D:\FlowForge AI Studio\data\flowforge.db"

# 3. 서비스 재시작 및 상태 확인
docker compose up -d
python tools/verify_runtime.py
```

### 3.2 중단된 작업 자동 복구
- API/워커가 렌더 도중 비정상 종료되어도 재시작 시 `recover_interrupted_renders()`가 `processing` 상태 작업을 자동 복구하며, 기존 적용된 보정 옵션(`applied_corrections`)을 보존한 채 재시도한다(최대 3회 초과 시 `needs_manual_review`).

### 3.3 Whisper 모델 캐시 손상 복구
```powershell
Remove-Item -Recurse -Force "D:\FlowForge AI Studio\data\models\huggingface\hub\models--Systran--faster-whisper-*"
```
삭제 후 다음 STT 요청 시 자동으로 재다운로드된다.

## 4. 다음 작업
T8 v1.5.0 릴리스 (버전 갱신, 전체 테스트, Windows EXE 재빌드, 태그 및 최종 완료 보고서)
