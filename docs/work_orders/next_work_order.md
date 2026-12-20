> 최신 상태: [v1.4 작업 기록](../WORK_ORDER_v1.4.md)과 실기기 인수 항목을 참조하세요.

> 이 문서는 이전 Phase 2 계획의 기록입니다. 최신 구현 상태와 남은 인수 검증은 [v1.3 작업 기록](../WORK_ORDER_v1.3.md)을 참조하세요.

# FlowForge AI Studio 다음 단계 작업 지시서 (Phase 2)

- **문서 번호:** `WO-2026-1220-01`
- **대상 경로:** `D:\FlowForge AI Studio`
- **목표 마일스톤:** Phase 2 — 파이프라인 안정화 및 실시간 검수 연동 (목표 진행률: 45% → 75%)
- **권장 수행 기간:** 5영업일

---

## 1. 작업 우선순위 개요

- **P0 (필수 안정화):** 서비스 중단 및 데이터 유실을 방지하는 최우선 과제
- **P1 (핵심 고도화):** AI 라우터 신뢰성 및 미디어 워커 성능 개선
- **P2 (UX 및 운영):** 검수 화면 실시간화 및 기본 테스트 자동화

---

## 2. 상세 작업 지시 사항

### [P0-1] 작업 상태 영속화(SQLite/SQLAlchemy) 도입
- **목적:** 컨테이너 재시작 시에도 미디어 처리 및 검수 이력이 유지되도록 함.
- **주요 작업 내용:**
  1. `jobs` 테이블 스키마 설계 (`id`, `filename`, `status`, `progress`, `llm_provider`, `error_message`, `created_at`, `updated_at`).
  2. FastAPI 시작 시 자동 마이그레이션 또는 테이블 초기화 로직 추가.
  3. 기존 메모리/임시 파일 기반 상태 조회를 DB 조회로 전환.
- **완료 기준 (DoD):** `docker compose restart` 실행 후에도 기존 작업 목록과 상태가 `review.html`에 정상 표시됨.

### [P0-2] Docker Compose 헬스체크 및 볼륨 권한 정리
- **목적:** 워커와 API 컨테이너 간 기동 순서 보장 및 미디어 파일 접근 오류 방지.
- **주요 작업 내용:**
  1. `docker-compose.yml` 내 API 및 워커 서비스에 `healthcheck` 항목 추가.
  2. 미디어 입출력 볼륨(`./data/input`, `./data/output`) 경로 표준화 및 `.env.example` 최신화.
- **완료 기준 (DoD):** `docker compose ps` 실행 시 모든 컨테이너 상태가 `healthy`로 표시됨.

### [P1-1] AI 하이브리드 라우터 폴백(Fallback) 및 타임아웃 구현
- **목적:** 로컬 LM Studio 장애 시 Gemini API로 무중단 전환.
- **주요 작업 내용:**
  1. LM Studio 요청에 명시적 타임아웃(예: 연결 3초, 응답 30초) 설정.
  2. 연결 실패 또는 5xx 에러 발생 시 자동으로 Gemini API로 폴백하는 래퍼 함수 구현.
  3. 호출된 모델명, 지연 시간(ms), 폴백 여부를 구조화된 로그(JSON)로 기록.
- **완료 기준 (DoD):** LM Studio 컨테이너/프로세스를 강제 종료한 상태에서 요청 시 5초 이내에 Gemini로 자동 전환되어 정상 응답 반환.

### [P1-2] 무음 제거 워커 비동기 큐 및 진행률 보고 강화
- **목적:** 대용량 미디어 처리 시 진행률 추적 및 실패 재시도 지원.
- **주요 작업 내용:**
  1. FFmpeg 실행 시 `stderr` 또는 `-progress pipe:1` 출력을 파싱하여 0~100% 진행률 계산.
  2. 계산된 진행률을 1~2초 간격으로 DB 및 이벤트 브로커에 업데이트.
  3. 일시적 오류 발생 시 최대 3회 지수 백오프(Exponential Backoff) 재시도 적용.
- **완료 기준 (DoD):** 10분 이상 분량의 테스트 영상 처리 시 진행률이 실시간으로 갱신되며 완료 후 출력 파일 무결성 검증 통과.

### [P2-1] `qc.html` / `review.html` 실시간 상태 동기화 (SSE)
- **목적:** 새로고침 없이 작업 진행률과 검수 대기 목록을 즉시 확인.
- **주요 작업 내용:**
  1. FastAPI에 `/api/jobs/stream` SSE(Server-Sent Events) 엔드포인트 추가.
  2. `qc.html` 및 `review.html`에 `EventSource` 연결 로직 구현 및 연결 끊김 시 자동 재연결 처리.
- **완료 기준 (DoD):** 새 작업 투입 시 브라우저 새로고침 없이 화면의 진행률 바가 실시간으로 상승함.

### [P2-2] 핵심 파이프라인 통합 테스트 스크립트 작성
- **목적:** 배포 전 기본 기능 정상 동작 여부를 1분 내에 검증.
- **주요 작업 내용:**
  1. `pytest` 기반 API 헬스체크, 라우터 폴백 모킹(Mocking), 무음 제거 워커 스모크 테스트 작성.
- **완료 기준 (DoD):** `pytest tests/` 실행 시 모든 테스트 케이스 `PASSED`.

---

## 3. 검증 명령어 (PowerShell 기준)

```powershell
# 1. 컨테이너 기동 및 헬스체크 확인
cd "D:\FlowForge AI Studio"
docker compose up -d --build
docker compose ps

# 2. API 헬스체크 검증
Invoke-RestMethod -Uri "http://localhost:8000/health" -Method Get

# 3. 통합 테스트 실행
docker compose exec api pytest -v
```

---

## 4. 완료 체크리스트

- [ ] `[P0-1]` DB 스키마 적용 및 재시작 시 데이터 유지 확인
- [ ] `[P0-2]` `docker-compose.yml` 헬스체크 `healthy` 확인
- [ ] `[P1-1]` LM Studio 중단 시 Gemini 자동 폴백 테스트 통과
- [ ] `[P1-2]` FFmpeg 진행률 파싱 및 3회 재시도 동작 확인
- [ ] `[P2-1]` `qc.html` / `review.html` SSE 실시간 갱신 확인
- [ ] `[P2-2]` `pytest` 스모크 테스트 전체 통과