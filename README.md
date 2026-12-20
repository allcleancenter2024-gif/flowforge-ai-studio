# FlowForge AI Studio

외부 유료 API 없이 로컬 LLM(**LM Studio**)과 웹 AI 브릿지(**ChatGPT, Gemini Pro, Google Notebook**), 영상·음악 생성 폴더 감시(**Google Flow, Flow Music**), **FFmpeg**, **DaVinci Resolve** 연동을 **Docker Compose + FastAPI + 반응형 PWA**로 통합한 무과금 자동화 영상 제작 스튜디오입니다.

## 빠른 시작 (Docker Compose)

```powershell
# 1. 환경변수 확인 (.env)
# LM Studio 로컬 서버 포트가 1234 또는 12345인지 확인 후 실행
docker compose up -d --build
```

- **Windows 통합 제어판:** http://localhost:3100
- **QC 품질 리포트 화면:** http://localhost:3100/qc.html
- **최종 검수 플레이어:** http://localhost:3100/review.html
- **FastAPI Swagger 문서:** http://localhost:8100/docs

## Android 스마트폰 접속 가이드

1. Windows PC와 Android 폰을 같은 Wi-Fi에 연결하거나 **Tailscale** 사설 VPN으로 연결합니다.
2. Windows에서 `ipconfig`로 확인한 PC IP(또는 Tailscale IP)를 이용해 Android Chrome에서 `http://<PC_IP>:3100`으로 접속합니다.
3. 브라우저 메뉴에서 **홈 화면에 추가**를 누르면 PWA 앱처럼 사용할 수 있습니다.

## 테스트 실행 (로컬 Python)

```powershell
python -m pytest -v
```

## DaVinci Resolve 연동

1. 제어판(`http://localhost:3100`)에서 프로젝트를 선택한 뒤 **Resolve FCPXML 내보내기**를 클릭해 `{project_id}_resolve.fcpxml` 파일을 다운로드합니다.
2. DaVinci Resolve에서 `File → Import → Timeline...`을 선택하고 다운로드한 `.fcpxml` 파일을 불러오면 자막 마커와 타임라인이 자동 구성됩니다.
