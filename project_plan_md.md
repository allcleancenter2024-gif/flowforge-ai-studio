# FlowForge AI Studio — 세부 계획서 (Project Plan)

**독립실행형 무과금 AI 영상 자동 제작 파이프라인**

외부 유료 API 없이 로컬 LLM(LM Studio)과 기존 보유 툴(ChatGPT, Gemini Pro, Google Flow, Flow Music, Google Notebook, DaVinci Resolve), 그리고 Docker 기반 백엔드(FastAPI + FFmpeg)를 결합해 **Windows PC와 Android 스마트폰에서 동시 운용 가능한 완전 자동화 영상 제작 스튜디오**입니다.

---

## 1. 핵심 설계 원칙

* **무과금·독립실행 (Zero Paid API):** OpenAI·Google 등의 종량제 API 키를 일절 사용하지 않습니다. 추론·대본 보정은 로컬 **LM Studio**와 **웹 UI 기반 수동/반자동 브릿지(ChatGPT, Gemini Pro, Google Notebook)**로 처리하고, 음성인식·무음제거·업스케일·품질검사·렌더링은 모두 **로컬 오픈소스(FFmpeg, faster-whisper 등)**로 수행합니다.
* **하이브리드 라우팅:** 단순·반복 텍스트 처리(프롬프트 정제, 자막 교정, QC 원인 분석)는 **LM Studio**로 자동 처리하고, 고난도 기획·시각 연출·리서치 소스는 **Gemini Pro / ChatGPT / Google Notebook**과 하이브리드 라우터가 연동·전달(프롬프트 자동 복사 및 결과물 Import)합니다.
* **크로스 플랫폼 (Windows + Android):** Docker Compose가 구동되는 Windows 11 PC를 로컬 서버로 삼고, 프론트엔드는 **반응형 웹 앱(PWA)**으로 제작합니다. Android 폰에서는 같은 Wi-Fi 또는 **Tailscale**(무료 사설 VPN)로 접속해 작업 지시, 자막·캡션 수정, 품질 리포트 확인, 최종 영상 재생 검수를 수행합니다.

---

## 2. 도구별 역할 및 연동 매핑

| 구분 | 사용 도구 | 파이프라인 내 역할 | 연동 방식 |
| :--- | :--- | :--- | :--- |
| **기획·리서치** | Google Notebook, ChatGPT, Gemini Pro | 자료 요약, 대본 초안, 씬별 스토리보드·프롬프트 생성 | 하이브리드 라우터(로컬 JSON/MD 임포트 & 클립보드 브릿지) |
| **로컬 추론** | LM Studio | 무과금 대본 다듬기, 자막 오탈자 교정, 목소리/캡션 추천, QC 실패 원인 및 해결책 자동 생성 | Docker 내부에서 호스트 `host.docker.internal:1234` 호출 |
| **영상·음악 생성** | Google Flow, Flow Music | AI 비디오 클립 생성, 배경음악(BGM) 생성 | 생성 결과물 감시 폴더(`/watch/flow`, `/watch/music`) 자동 수집 및 DaVinci Resolve/FFmpeg 타임라인 병합 |
| **미디어 엔진** | FFmpeg, DaVinci Resolve | 무음 구간 삭제, 음성-자막 싱크 보정, 폰트 번인, 업스케일(720p~4K), 오디오 덕킹 | FastAPI 백그라운드 워커가 FFmpeg CLI 직접 제어 + 필요 시 Resolve용 XML/EDL/DRP 타임라인 Export |
| **인프라·형상관리** | Docker Compose, FastAPI, GitHub | 원클릭 컨테이너 실행, REST/WebSocket API, 버전 관리 및 CI 백업 | `docker-compose.yml` 단일 구성 + GitHub 저장소 관리 |

---

## 3. 핵심 기능 11대 상세 설계

1. **Docker Compose + FastAPI + 하이브리드 라우터 + 무음 삭제 워커**
   * `api` (FastAPI), `worker` (비동기 큐/FFmpeg/QC), `ui` (반응형 PWA), `db` (SQLite 또는 PostgreSQL) 컨테이너 구성.
   * 무음 삭제 워커는 FFmpeg `silencedetect` 필터를 사용해 지정 데시벨(예: -35dB, 0.4초 이상) 구간을 자동 컷 편집합니다.
2. **자막 자동 생성 및 편집**
   * 로컬 `faster-whisper`로 음성에서 SRT/ASS 자막을 추출하고 타임코드·문장을 웹 UI에서 즉시 수정합니다.
3. **등장인물 목소리 자동 설정 및 수정**
   * 캐릭터 바이블(JSON)에 인물별 화자 프로필(음성 톤, 속도, 피치, 로컬 TTS/외부 생성 오디오 매핑)을 자동 지정하고 UI에서 인물별 수동 변경이 가능합니다.
4. **영상 내 캡션 및 제목 자동/수동 편집**
   * 오프닝 타이틀, 하이라이트 캡션, 챕터명을 자동 생성해 오버레이 레이어로 배치하며 위치·색상·등장 시간·문구를 수정할 수 있습니다.
5. **사용자 폰트 등록 및 관리**
   * `.ttf` / `.otf` 폰트 파일을 업로드하면 Docker 공유 볼륨(`/assets/fonts`)에 저장되고 `fc-cache`로 즉시 갱신되어 자막·제목·캡션 렌더링에 바로 적용됩니다.
6. **영상-자막 자동 싱크 보정**
   * 무음 삭제, 배속 변경, 클립 재조합 후에도 타임코드 오프셋 및 오디오 파형(Energy/VAD) 기준으로 자막 싱크를 자동 재정렬합니다.
7. **영상 업스케일 모듈 (720p / 1080p / 2K / 4K)**
   * FFmpeg `lanczos`/`zscale` 및 선택적 로컬 오픈소스 AI 업스케일러(Real-ESRGAN 등) 프로필을 제공해 `720p`, `1080p`, `2K(1440p)`, `4K(2160p)` 출력을 지원합니다.
8. **품질 측정(QC) 자동화 및 70점 게이트**
   * 해상도/선명도, 프레임 안정성, 오디오 라우드니스(-14 LUFS 근접도), 무음 잔존율, 자막 싱크 오차, 블랙프레임/글리치 여부를 100점 만점으로 자동 채점합니다.
   * **모든 항목이 70점 이상일 때만 통과(PASS)** 처리하며, **하나라도 70점 미만이면 FAIL 판정 후 자동 재생성(Retry Queue)**을 지시합니다.
9. **QC 전용 화면 및 리포트 다운로드**
   * QC 결과 화면을 별도 탭/라우트(`/qc`)로 분리합니다.
   * 실패 원인, 점수 내역, 해결 방법(LM Studio가 분석)을 **마크다운(`.md`)**과 **반응형 HTML 대시보드(`.html`)** 파일로 자동 생성해 즉시 다운로드할 수 있게 제공합니다.
10. **최종 검수 전용 반응형 플레이어 화면**
    * 최종 결과물 확인 전용 화면(`/review`)을 별도로 구현합니다.
    * 영상의 실제 해상도·비율(16:9, 9:16, 720p~4K)과 접속 기기(Windows 모니터 / Android 폰) 화면 크기에 맞춰 플레이어 크기와 레이아웃이 자동으로 조정됩니다.
11. **안정적인 저장소 구조 (GitHub 기준)**

```text
flowforge-ai-studio/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
├── PROJECT_PLAN.md              # 세부 계획서
├── WORK_ORDER.md                # 작업 지시서
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 엔트리포인트 및 라우터
│   │   ├── router_hybrid.py     # LM Studio / Gemini·ChatGPT 브릿지 라우터
│   │   ├── worker_media.py      # 무음 삭제, 자막 싱크, 업스케일, 폰트 적용
│   │   ├── worker_qc.py         # 70점 기준 품질 측정 및 재생성 트리거
│   │   └── report_generator.py  # QC Markdown & 반응형 HTML 대시보드 생성
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/                    # Windows/Android 겸용 반응형 PWA UI
│   ├── index.html               # 통합 제어판
│   ├── qc.html                  # QC 전용 화면
│   ├── review.html              # 반응형 최종 검수 플레이어 화면
│   └── manifest.json
├── assets/
│   ├── fonts/                   # 사용자 등록 폰트 (TTF/OTF)
│   └── watch/
│       ├── flow/                # Google Flow 클립 감시 폴더
│       └── music/               # Flow Music BGM 감시 폴더
└── outputs/
    ├── videos/                  # 720p~4K 최종 영상
    └── reports/                 # QC .md 및 .html 리포트
```

---

## 4. 주요 FastAPI 엔드포인트 설계

| Method | Endpoint | 기능 |
| :--- | :--- | :--- |
| `POST` | `/api/projects` | 새 영상 프로젝트 생성 및 라우터 작업 시작 |
| `GET / PUT` | `/api/projects/{id}/subtitles` | 자막 조회 및 수동 수정 |
| `GET / PUT` | `/api/projects/{id}/voices` | 등장인물 목소리 프로필 자동 설정 및 수정 |
| `GET / PUT` | `/api/projects/{id}/overlays` | 캡션 및 제목 자동/수동 편집 |
| `POST` | `/api/fonts` | 사용자 폰트(`.ttf`/`.otf`) 업로드 및 시스템 등록 |
| `POST` | `/api/projects/{id}/sync` | 영상-자막 자동 싱크 보정 실행 |
| `POST` | `/api/projects/{id}/upscale` | `720p`/`1080p`/`2K`/`4K` 업스케일 렌더링 |
| `GET` | `/api/qc/{id}` | 품질 측정 결과(70점 기준) 및 재생성 이력 조회 |
| `GET` | `/api/qc/{id}/report/{format}` | QC 리포트 다운로드 (`md` 또는 `html`) |
| `GET` | `/api/review/{id}/stream` | 최종 검수용 반응형 스트리밍(Range Request 지원) |