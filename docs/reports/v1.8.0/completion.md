# FlowForge AI Studio — v1.8.0 완료 보고서 (Android 네이티브 앱 · APK 자동 빌드)

- 릴리스 일시: 2026-12-23
- 기준 버전 → 목표 버전: `v1.7.0` → `v1.8.0`
- 신규 배포 산출물: **`FlowForgeAIStudio_v1.8.0.apk`** (Android 7.0+ 설치 가능) + **`FlowForgeAIStudio_v1.8.0.exe`** (Windows 단독 실행)

## 1. v1.8.0 주요 구현 내역

1. **Android 네이티브 앱 프로젝트 (`android/`):**
   - `com.flowforge.aistudio` (`minSdk 24` Android 7.0 ~ `targetSdk 34` Android 14/15 호환)
   - `AndroidManifest.xml`: `usesCleartextTraffic="true"` 적용으로 같은 Wi-Fi LAN HTTP(`http://192.168.x.x:3100` 또는 `:8200`) 및 Tailscale HTTPS 모두 즉시 연결
   - `MainActivity.java`:
     - 상단 네이티브 빠른 이동 바(**제어판 / QC / 검수 / 서버 설정**) 및 서버 주소 `SharedPreferences` 영속 저장
     - 네이티브 파일 선택기(`onShowFileChooser`) 연동으로 스마트폰 갤러리/파일에서 영상·폰트 직접 업로드
     - Android `DownloadManager` 연동으로 QC `.md`/`.html` 리포트 및 Resolve `.fcpxml` 다운로드 지원
     - 연결 실패 시 한국어 오프라인 안내 페이지 및 원클릭 서버 변경·재연결 버튼 제공
2. **APK 다운로드 API 및 웹 UI 연동:**
   - `backend/app/deps_manager.py`, `backend/app/main.py`: `GET /api/system/dependencies`에 `apk_filename`/`apk_available`/`apk_path` 추가 및 `GET /api/system/download-apk` (`application/vnd.android.package-archive`) 구현
   - `frontend/index.html`: 통합 제어판 상단에 **Android 앱 (.apk) 다운로드** 버튼 추가
3. **GitHub Actions Android APK 자동 빌드 · 릴리스 첨부 (`.github/workflows/ci.yml`):**
   - `android-apk-build` 잡(JDK 17 + Gradle 8.9 + `assembleRelease` + `unzip -t` 무결성 검증) 추가
   - `v1.8.0` 릴리스 시 **Windows `.exe`**와 **Android `.apk`**를 GitHub Release에 동시 자동 첨부

## 2. 스마트폰 설치 방법
1. GitHub Releases (`v1.8.0`) 또는 PC 제어판에서 `FlowForgeAIStudio_v1.8.0.apk`를 Android 스마트폰으로 다운로드합니다.
2. 다운로드한 `.apk`를 탭하고 **"출처를 알 수 없는 앱 설치 허용"**을 켜고 설치합니다.
3. 앱 실행 후 Windows PC의 LAN IP(`http://192.168.x.x:3100` 또는 `:8200`) 또는 Tailscale 주소를 입력하면 바로 연결됩니다.
