$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m PyInstaller `
  --noconfirm `
  --clean `
  --onefile `
  --name "FlowForgeAIStudio" `
  --paths "backend" `
  --add-data "frontend;frontend" `
  --add-data "backend/app;app" `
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
  desktop_launcher.py

Write-Host "Build complete: dist\FlowForgeAIStudio.exe"
