import os
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, Any, Optional

from .version import VERSION


def _candidate_bin_dirs(base_dir: Optional[Path] = None) -> list[Path]:
    dirs: list[Path] = []
    if base_dir is not None:
        dirs.append(base_dir / "bin")
    dirs.append(Path.cwd() / "bin")
    local_app = os.getenv("LOCALAPPDATA")
    if local_app:
        dirs.append(Path(local_app) / "Microsoft" / "WinGet" / "Links")
    return dirs


def find_ffmpeg(base_dir: Optional[Path] = None) -> Dict[str, Optional[str]]:
    """Finds ffmpeg and ffprobe on PATH or in local/WinGet bin directories and updates PATH."""
    for d in _candidate_bin_dirs(base_dir):
        if (d / "ffmpeg.exe").exists() and str(d) not in os.environ.get("PATH", ""):
            os.environ["PATH"] = f"{d}{os.pathsep}{os.environ.get('PATH', '')}"

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    return {
        "installed": bool(ffmpeg_path and ffprobe_path),
        "ffmpeg_path": ffmpeg_path,
        "ffprobe_path": ffprobe_path,
    }


def _analyze_install_failure(winget_err: str, download_err: str) -> Dict[str, Any]:
    combined = f"{winget_err}\n{download_err}".lower()
    if "winget" in combined and ("not recognized" in combined or "not found" in combined or "filenotfound" in combined):
        cause = "Windows에 winget(App Installer)이 설치되어 있지 않거나 PATH에서 찾을 수 없습니다."
    elif any(k in combined for k in ("urlopen error", "timed out", "name or service", "nodename", "11001", "ssl", "connection")):
        cause = "네트워크 연결 오류 또는 방화벽/프록시 차단으로 FFmpeg 패키지를 다운로드할 수 없습니다."
    elif any(k in combined for k in ("access is denied", "permissionerror", "액세스", "권한")):
        cause = "설치 대상 폴더에 쓰기 권한이 없거나 관리자 권한이 필요합니다."
    else:
        cause = "자동 설치 도구(winget) 및 직접 다운로드가 모두 실패했습니다."

    guide = [
        "1. PowerShell에서 `winget install -e --id Gyan.FFmpeg` 실행 후 새 터미널을 엽니다.",
        "2. winget이 없거나 오프라인인 경우, https://www.gyan.dev/ffmpeg/builds/ 에서 `ffmpeg-release-essentials.zip`을 다운로드합니다.",
        "3. 압축을 풀어 `ffmpeg.exe`와 `ffprobe.exe`를 실행 파일 옆 `bin\\` 폴더 또는 `C:\\ffmpeg\\bin`에 복사하고 시스템 PATH에 추가합니다.",
    ]
    return {
        "cause": cause,
        "winget_error": winget_err.strip()[:300] if winget_err else "",
        "download_error": download_err.strip()[:300] if download_err else "",
        "guide": guide,
    }


def ensure_ffmpeg(base_dir: Optional[Path] = None, auto_install: bool = True) -> Dict[str, Any]:
    """Checks for FFmpeg; if missing on Windows and auto_install=True, attempts winget then direct zip install."""
    found = find_ffmpeg(base_dir)
    if found["installed"]:
        return {**found, "method": "existing", "analysis": None}

    if not auto_install or os.name != "nt":
        return {
            **found,
            "method": "not_attempted",
            "analysis": _analyze_install_failure("auto_install disabled or non-Windows", ""),
        }

    winget_err = ""
    download_err = ""

    # 1. Try winget
    winget_exe = shutil.which("winget")
    if winget_exe:
        try:
            proc = subprocess.run(
                [winget_exe, "install", "-e", "--id", "Gyan.FFmpeg", "--accept-package-agreements", "--accept-source-agreements"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=180,
            )
            found = find_ffmpeg(base_dir)
            if found["installed"]:
                return {**found, "method": "winget", "analysis": None}
            winget_err = proc.stderr or proc.stdout or f"winget exit code {proc.returncode}"
        except Exception as e:
            winget_err = str(e)
    else:
        winget_err = "winget not found"

    # 2. Fallback: download gyan.dev essentials zip into <base_dir>/bin
    target_bin = (base_dir or Path.cwd()) / "bin"
    try:
        target_bin.mkdir(parents=True, exist_ok=True)
        zip_path = target_bin / "ffmpeg-essentials.zip"
        url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
        urllib.request.urlretrieve(url, zip_path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                name = os.path.basename(member)
                if name in ("ffmpeg.exe", "ffprobe.exe"):
                    with zf.open(member) as src, open(target_bin / name, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        zip_path.unlink(missing_ok=True)
        found = find_ffmpeg(base_dir)
        if found["installed"]:
            return {**found, "method": "direct_zip", "analysis": None}
        download_err = "ffmpeg.exe or ffprobe.exe not found inside downloaded archive"
    except Exception as e:
        download_err = str(e)

    return {
        **find_ffmpeg(base_dir),
        "method": "failed",
        "analysis": _analyze_install_failure(winget_err, download_err),
    }


def get_system_dependencies(base_dir: Optional[Path] = None) -> Dict[str, Any]:
    import sys
    from .media_guard import get_max_concurrent_media
    from .qc_measurements import get_policy_path

    ff = find_ffmpeg(base_dir)
    exe_name = f"FlowForgeAIStudio_v{VERSION}.exe"
    exe_candidates = [
        (base_dir / "dist" / exe_name) if base_dir else Path("dist") / exe_name,
        Path.cwd() / "dist" / exe_name,
    ]
    exe_path = next((p for p in exe_candidates if p.exists()), None)

    apk_name = f"FlowForgeAIStudio_v{VERSION}.apk"
    apk_candidates = [
        (base_dir / "dist" / apk_name) if base_dir else Path("dist") / apk_name,
        Path.cwd() / "dist" / apk_name,
    ]
    apk_path = next((p for p in apk_candidates if p.exists()), None)

    has_whisper = False
    try:
        import faster_whisper  # noqa: F401
        has_whisper = True
    except Exception:
        pass

    is_frozen = bool(getattr(sys, "frozen", False))
    if has_whisper:
        stt_mode = "local_faster_whisper"
        stt_guidance = "로컬 faster-whisper 오프라인 음성 인식(STT)이 정상 활성화되어 있습니다."
    elif is_frozen:
        stt_mode = "exe_external_required"
        stt_guidance = (
            "단독 Windows EXE에는 용량 최적화를 위해 faster-whisper가 기본 번들되지 않았습니다. "
            "오프라인 STT가 필요하면 Docker Compose(docker compose up -d)로 실행하거나 "
            "Python 환경에서 `pip install faster-whisper` 후 서버를 구동하세요."
        )
    else:
        stt_mode = "not_installed"
        stt_guidance = (
            "현재 Python 환경에 faster-whisper가 설치되어 있지 않습니다. "
            "`pip install faster-whisper` 또는 Docker Compose 환경에서 STT를 사용할 수 있습니다."
        )

    return {
        "version": VERSION,
        "runtime_mode": "standalone_exe" if is_frozen else "python_or_docker",
        "exe_filename": exe_name,
        "exe_available": exe_path is not None,
        "exe_path": str(exe_path) if exe_path else None,
        "apk_filename": apk_name,
        "apk_available": apk_path is not None,
        "apk_path": str(apk_path) if apk_path else None,
        "ffmpeg": ff,
        "faster_whisper_installed": has_whisper,
        "stt": {
            "installed": has_whisper,
            "mode": stt_mode,
            "guidance": stt_guidance,
        },
        "max_concurrent_media": get_max_concurrent_media(),
        "qc_policy_path": get_policy_path(),
    }
