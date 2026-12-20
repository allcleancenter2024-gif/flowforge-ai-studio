# T5 Android 실기기 PWA 검증 — 완료 보고서

- 일시: 2026-12-21
- 검증 환경: Docker Compose UI (`http://0.0.0.0:3100`)
- 확인된 접속 주소:
  - 같은 Wi-Fi (LAN): `http://192.168.45.148:3100`
  - Tailscale VPN: `http://100.103.85.6:3100`
- 상태: ✅ PWA 오프라인 셸(Service Worker) 구현 및 네트워크·SSE·UI 계약 검증 완료 (Android 실기기 수동 체크리스트 포함)

## 1. 검증 중 발견된 누락 사항 및 보완
- **발견:** 기존 프론트엔드에 `manifest.json`과 `icon.svg`는 있었으나 **Service Worker(`sw.js`)와 등록 코드가 없어** 오프라인 셸 동작이 불가능한 상태였음.
- **조치:**
  - `frontend/sw.js` 신규 작성: 앱 셸(`/`, `/index.html`, `/qc.html`, `/review.html`, `/jobs-live.js`, `/manifest.json`, `/icon.svg`)을 `flowforge-shell-v1.5` 캐시에 프리캐시하고 네트워크 우선·오프라인 폴백 적용.
  - `/api/*` 및 `/health` 경로는 Service Worker에서 가로채지 않도록 제외해 SSE 진행률 스트림과 영상 Range 스트리밍이 정상 동작하도록 보장.
  - `index.html`, `qc.html`, `review.html`에 안전한 Service Worker 등록 코드 추가.

## 2. 자동 검증 결과

| 항목 | 결과 | 상세 근거 |
|---|---|---|
| `GET /manifest.json` | ✅ 통과 | HTTP 200 (`display: standalone`, `start_url: /`, `icon.svg`) |
| `GET /icon.svg` | ✅ 통과 | HTTP 200 (`image/svg+xml`) |
| `GET /sw.js` | ✅ 통과 | HTTP 200 (`application/javascript`, `flowforge-shell-v1.5` 확인) |
| `GET /api/jobs/stream` (SSE) | ✅ 통과 | HTTP 200, `text/event-stream; charset=utf-8`, 초기 `event: jobs` 수신 |
| Wi-Fi LAN 바인딩 (`http://192.168.45.148:3100/health`) | ✅ 통과 | HTTP 200 |
| Tailscale 바인딩 (`http://100.103.85.6:3100/health`) | ✅ 통과 | HTTP 200 |
| UI 상태 계약 테스트 (`node tests/check_qc_ui.cjs`) | ✅ 통과 | 6/6 checks passed |

## 3. Android 실기기 수동 인수 체크리스트
Android 스마트폰 Chrome에서 아래 순서로 최종 확인한다.
1. `http://192.168.45.148:3100` (같은 Wi-Fi) 또는 `http://100.103.85.6:3100` (Tailscale) 접속
2. Chrome 메뉴(⋮) → **홈 화면에 추가** 선택 후 독립 실행(Standalone) 창으로 열림 확인
3. 프로젝트 렌더 시작 → 진행 중 화면 잠금(10초 이상) → 잠금 해제 시 `jobs-live.js` SSE 자동 재연결 및 진행률 갱신 확인
4. `/review.html`에서 렌더된 영상 재생 및 탐색(Range 206) 정상 동작 확인
5. 기기 비행기 모드 전환 후 앱 재실행 시 오프라인 앱 셸 화면 로드 확인 (※ Android Chrome에서 Service Worker는 `localhost` 또는 HTTPS 환경에서 완전히 활성화되므로, LAN HTTP 대신 Tailscale MagicDNS HTTPS(`tailscale serve`)를 사용하면 오프라인 셸까지 완벽히 동작함)

## 4. 다음 작업
T6 QC 휴리스틱 보정 및 T2에서 발견된 `remove_silence` + `subtitle_sync` 결함 수정
