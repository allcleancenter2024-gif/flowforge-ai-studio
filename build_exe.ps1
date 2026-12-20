$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$version = (Get-Content "VERSION.txt" -Raw).Trim()
$exeName = "FlowForgeAIStudio_v$version"

python -m PyInstaller `
  --noconfirm `
  --clean `
  --onefile `
  --name $exeName `
  --paths "backend" `
  --add-data "frontend;frontend" `
  --add-data "backend/app;app" `
  --add-data "config;config" `
  --hidden-import "uvicorn.logging" `
  --hidden-import "uvicorn.loops" `
  --hidden-import "uvicorn.loops.auto" `
  --hidden-import "uvicorn.protocols" `
  --hidden-import "uvicorn.protocols.http" `
  --hidden-import "uvicorn.protocols.http.auto" `
  --hidden-import "uvicorn.lifespan" `
  --hidden-import "uvicorn.lifespan.on" `
  --hidden-import "sqlalchemy.dialects.sqlite" `
  --hidden-import "multipart" `
  --hidden-import "cv2" `
  --hidden-import "numpy" `
  --exclude-module "pytest" `
  --exclude-module "tkinter" `
  --exclude-module "_tkinter" `
  --exclude-module "matplotlib" `
  --exclude-module "IPython" `
  desktop_launcher.py

Write-Host "Build complete: dist\$exeName.exe"
