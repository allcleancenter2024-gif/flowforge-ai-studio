# WORK_ORDER_v1.3.md — FlowForge AI Studio 최종 출시 작업 지시서 (82% → 100%)

- **작성 기준 일시:** 2026-12-20 (일) 14:37 KST
- **대상 경로:** `D:\FlowForge AI Studio`
- **현재 상태:** `v1.2.0` (`e7df7ea`) + 미커밋 13건 (공정률 **82%**)
- **목표 상태:** `v1.3.0` 정식 릴리즈 (공정률 **100%**)
- **실행 환경:** Windows 11 (PowerShell), Docker Compose, FastAPI, SQLite, FFmpeg, faster-whisper, Android PWA

---

## 0. 공통 실행 원칙 (Non-Negotiable Rules)

1. **유료 외부 API 0원 유지:** 모든 추론·자막·오디오·렌더링은 Gemini(무료/할당량 내) + LM Studio(로컬 폴백) + 로컬 엔진(`faster-whisper`, FFmpeg)으로만 동작한다.
2. **작업 순서 준수:** `WO-13-01` → `WO-13-05` 순으로 실행하며, 각 단계의 **완료 기준(DoD)**을 통과한 뒤 다음 단계로 이동한다.
3. **리소스 안전장치:** 무거운 미디어 처리(STT, 2K/4K 업스케일링)는 동시 실행 수 `1`을 초과하지 않는다.
4. **무한 루프 차단:** QC 70점 미만 자동 재시도는 최대 `3회`로 제한하고, 초과 시 수동 검수(`needs_manual_review`) 상태로 종료한다.

---

## WO-13-01. `data/` 제외 및 기능별 5개 커밋 분할 정리 (+4% → 86%)

### 목적
미추적 상태인 `data/` 폴더(로컬 DB·업로드·렌더링 파일)의 저장소 유입을 차단하고, 현재 작업 트리의 13개 변경 항목을 기능 단위 커밋으로 정리한다.

### 대상 파일
- `.gitignore`, `.env.example`, `docker-compose.yml`, `backend/requirements.txt`, `backend/requirements-dev.txt`
- `backend/app/db.py`, `backend/app/main.py`, `backend/app/router_hybrid.py`, `backend/app/worker_media.py`
- `frontend/review.html`, `tests/test_pipeline.py`, `docs/`

### 실행 지시 (PowerShell)
```powershell
cd "D:\FlowForge AI Studio"

# 1. data/ 무시 규칙 보강
if (-not (Select-String -Path .gitignore -Pattern '^data/?$' -Quiet)) {
    Add-Content -Path .gitignore -Value "`n# Runtime & local database files`ndata/"
}

# 2. 기능별 5개 커밋 분할
git add .gitignore .env.example docker-compose.yml backend/requirements.txt backend/requirements-dev.txt
git commit -m "chore: ignore data directory and update docker, env, and dependencies"

git add backend/app/db.py backend/app/main.py backend/app/router_hybrid.py backend/app/worker_media.py
git commit -m "feat: add db persistence layer and integrate with hybrid router and media worker"

git add frontend/review.html
git commit -m "feat: update review player UI to sync with backend persistence"

git add tests/test_pipeline.py
git commit -m "test: update pipeline tests for db layer and media worker"

git add docs/
git commit -m "docs: add project documentation and analysis reports"