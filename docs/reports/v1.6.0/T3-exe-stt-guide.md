# T3 Windows 단독 EXE 오프라인 STT 진단 및 SmartScreen 완화 가이드 (v1.6)

- 작성일: 2026-12-22
- 관련 파일: `backend/app/deps_manager.py`, `desktop_launcher.py`

## 1. 진단 API 확장 (`GET /api/system/dependencies`)
단독 EXE 및 Docker/Python 환경에서 오프라인 음성 인식(STT)과 정책 경로를 즉시 확인할 수 있도록 진단 응답을 확장했다.

```json
{
  "version": "1.5.0",
  "runtime_mode": "standalone_exe",
  "faster_whisper_installed": false,
  "stt": {
    "installed": false,
    "mode": "exe_external_required",
    "guidance": "단독 Windows EXE에는 용량 최적화를 위해 faster-whisper가 기본 번들되지 않았습니다..."
  },
  "max_concurrent_media": 1,
  "qc_policy_path": "C:\\FlowForge\\config\\qc_policy.json"
}
```

- `stt.mode` 값:
  - `local_faster_whisper`: 로컬 `faster-whisper` 즉시 사용 가능
  - `exe_external_required`: 단독 EXE 실행 중이며 `faster-whisper` 미번들 상태 (Docker Compose 또는 Python 로컬 설치 안내)
  - `not_installed`: 일반 Python 환경에서 `faster-whisper` 미설치 상태
- **EXE 정책 영속 저장:** `desktop_launcher.py`가 최초 기동 시 번들된 `qc_policy.json`을 `<EXE 폴더>\config\qc_policy.json`으로 복사하므로, 웹 UI(`/qc.html`)에서 프리셋을 변경해도 재실행 후 유지된다.

## 2. Windows Defender SmartScreen 경고 완화 절차

### 2.1 내부/개인 배포 시 (무료 · 즉시 적용)
1. SmartScreen 경고 창에서 **추가 정보(More info)** → **실행(Run anyway)** 클릭.
2. PowerShell(관리자)에서 다운로드 차단 속성(Zone.Identifier) 해제:
   ```powershell
   Unblock-File -Path ".\FlowForgeAIStudio_v1.6.0.exe"
   ```
3. Windows 보안 → 바이러스 및 위협 방지 → **제외 항목 추가**에 실행 폴더 등록.

### 2.2 외부 배포 시 (코드 서명 권장)
Windows SDK(`signtool.exe`)와 OV/EV 코드 서명 인증서(또는 Azure Trusted Signing)를 사용해 빌드 직후 서명한다.

```powershell
signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /f "cert.pfx" /p "<PASSWORD>" "dist\FlowForgeAIStudio_v1.6.0.exe"
signtool verify /pa /v "dist\FlowForgeAIStudio_v1.6.0.exe"
```
