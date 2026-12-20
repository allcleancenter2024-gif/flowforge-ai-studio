# FlowForge AI Studio — 폴더 구조 및 GitHub 생성 가이드

## 1. Windows 로컬 폴더 생성 방법

PowerShell을 열고 아래 명령어를 복사해 붙여넣으면 전체 폴더 구조가 한 번에 생성됩니다.

```powershell
# 프로젝트 루트 생성 및 이동
mkdir flowforge-ai-studio
cd flowforge-ai-studio

# 하위 폴더 일괄 생성
mkdir backend\app
mkdir frontend
mkdir assets\fonts
mkdir assets\watch\flow
mkdir assets\watch\music
mkdir outputs\videos
mkdir outputs\reports

# GitHub에 빈 폴더도 유지되도록 .gitkeep 생성
New-Item assets\fonts\.gitkeep, assets\watch\flow\.gitkeep, assets\watch\music\.gitkeep, outputs\videos\.gitkeep, outputs\reports\.gitkeep -ItemType File -Force
```

## 2. GitHub 저장소 생성 및 초기 업로드 방법

1. [GitHub](https://github.com)에 로그인한 뒤 우측 상단 **`+` → `New repository`** 클릭.
2. **Repository name**에 `flowforge-ai-studio` 입력.
3. 공개 범위는 개인용이면 **`Private`**, 공개용이면 **`Public`** 선택.
4. *Initialize this repository with:* 항목은 모두 체크 해제한 상태로 **`Create repository`** 클릭.
5. 방금 만든 Windows 로컬 폴더(`flowforge-ai-studio`)에서 PowerShell을 열고 아래 명령어를 실행합니다.

```powershell
# Git 초기화 및 파일 추가
git init
git add .
git commit -m "chore: initial project structure, plan and work order"

# 기본 브랜치 설정 및 원격 저장소 연결 (본인 아이디로 변경하세요)
git branch -M main
git remote add origin https://github.com/<본인_GitHub_아이디>/flowforge-ai-studio.git

# GitHub에 업로드
git push -u origin main
```

## 3. 대용량 파일 제외를 위한 `.gitignore` 권장 내용

영상 파일(`outputs/videos/*.mp4`)이나 환경변수(`.env`)가 GitHub에 올라가지 않도록 루트에 `.gitignore` 파일을 만드세요.

```gitignore
.env
__pycache__/
*.py[cod]
outputs/videos/*
!outputs/videos/.gitkeep
outputs/reports/*
!outputs/reports/.gitkeep
assets/watch/flow/*
!assets/watch/flow/.gitkeep
assets/watch/music/*
!assets/watch/music/.gitkeep
assets/fonts/*.ttf
assets/fonts/*.otf
!assets/fonts/.gitkeep
```