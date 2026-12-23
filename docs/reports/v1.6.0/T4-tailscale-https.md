# T4 Tailscale HTTPS PWA 원클릭 설정 가이드 (v1.6)

- 작성일: 2026-12-22
- 목적: Android Chrome에서 FlowForge AI Studio PWA의 **Service Worker(`sw.js`) 오프라인 앱 셸**과 **홈 화면 설치(Standalone)**를 완전한 HTTPS 보안 컨텍스트로 활성화한다.

## 1. 왜 Tailscale HTTPS가 필요한가?
- Android Chrome은 보안 정책상 `http://localhost` 또는 `https://` 출처에서만 Service Worker를 등록한다.
- 일반 Wi-Fi LAN 주소(`http://192.168.x.x:3100`)에서는 제어판·SSE·영상 스트리밍은 동작하지만, 오프라인 앱 셸과 네이티브 PWA 설치 배너가 제한된다.
- **Tailscale MagicDNS + `tailscale serve`**를 사용하면 별도 도메인 구매나 포트포워딩 없이 사설 VPN 내부에서 유효한 Let's Encrypt HTTPS 인증서를 자동으로 발급받을 수 있다.

## 2. 1분 설정 절차 (Windows 11 호스트)

### 2.1 Tailscale Admin Console 설정 (최초 1회)
1. [Tailscale Admin Console → DNS](https://login.tailscale.com/admin/dns) 접속
2. **MagicDNS** 활성화
3. **HTTPS Certificates** 활성화

### 2.2 FlowForge UI를 HTTPS로 노출
Docker Compose(`localhost:3100`) 또는 Windows 단독 EXE(`localhost:8200`)가 실행 중인 상태에서 PowerShell에 아래 명령을 실행한다.

```powershell
# Docker Compose 환경 (권장)
tailscale serve --bg http://127.0.0.1:3100

# Windows 단독 EXE 환경
# tailscale serve --bg http://127.0.0.1:8200

# 발급된 HTTPS 주소 확인
tailscale serve status
```

예시 출력:
```text
https://<pc-name>.<tailnet-name>.ts.net (tailnet only)
|-- / proxy http://127.0.0.1:3100
```

### 2.3 Android 스마트폰에서 PWA 설치 및 검증
1. Android에 Tailscale 앱을 설치하고 같은 계정으로 로그인한다.
2. Chrome에서 `https://<pc-name>.<tailnet-name>.ts.net`에 접속한다.
3. 주소창 우측 또는 메뉴(⋮)에서 **앱 설치 / 홈 화면에 추가**를 선택한다.
4. 확인 항목:
   - [ ] `/sw.js` 정상 등록 (`flowforge-shell-v1.5`)
   - [ ] 렌더 진행 중 화면 잠금 후 복귀 시 `/api/jobs/stream` SSE 자동 재연결
   - [ ] `/review.html` 영상 Range 206 탐색 정상
   - [ ] 비행기 모드 전환 후 재실행 시 오프라인 앱 셸 정상 로드

## 3. 중지 / 해제
```powershell
tailscale serve reset
```
