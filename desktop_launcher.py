import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _get_runtime_dirs():
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        bundle_dir = Path(getattr(sys, "_MEIPASS", exe_dir))
    else:
        exe_dir = Path(__file__).resolve().parent
        bundle_dir = exe_dir
    return exe_dir, bundle_dir


def _configure_environment(exe_dir: Path, bundle_dir: Path) -> Path:
    env_file = exe_dir / ".env"
    if env_file.exists():
        try:
            from dotenv import load_dotenv
            load_dotenv(env_file)
        except Exception:
            pass

    data_dir = exe_dir / "data"
    assets_dir = exe_dir / "assets"
    outputs_dir = exe_dir / "outputs"
    for d in (
        data_dir / "input",
        data_dir / "output",
        assets_dir / "fonts",
        assets_dir / "watch" / "flow",
        assets_dir / "watch" / "music",
        outputs_dir / "videos",
        outputs_dir / "reports",
        outputs_dir / "projects",
    ):
        d.mkdir(parents=True, exist_ok=True)

    os.environ.setdefault("DATA_DIR", str(data_dir))
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{(data_dir / 'flowforge.db').as_posix()}")
    os.environ.setdefault("DATA_INPUT_DIR", str(data_dir / "input"))
    os.environ.setdefault("DATA_OUTPUT_DIR", str(data_dir / "output"))
    os.environ.setdefault("FONTS_DIR", str(assets_dir / "fonts"))
    os.environ.setdefault("WATCH_FLOW_DIR", str(assets_dir / "watch" / "flow"))
    os.environ.setdefault("WATCH_MUSIC_DIR", str(assets_dir / "watch" / "music"))
    os.environ.setdefault("OUTPUT_VIDEOS_DIR", str(outputs_dir / "videos"))
    os.environ.setdefault("OUTPUT_REPORTS_DIR", str(outputs_dir / "reports"))
    os.environ.setdefault("PROJECTS_DIR", str(outputs_dir / "projects"))
    os.environ.setdefault("LM_STUDIO_API_BASE", "http://127.0.0.1:12345/v1")
    local_policy = exe_dir / "config" / "qc_policy.json"
    bundled_policy = bundle_dir / "config" / "qc_policy.json"
    if not local_policy.exists() and bundled_policy.exists():
        try:
            local_policy.parent.mkdir(parents=True, exist_ok=True)
            local_policy.write_bytes(bundled_policy.read_bytes())
        except OSError:
            pass
    if local_policy.exists():
        os.environ.setdefault("QC_POLICY_PATH", str(local_policy))
    elif bundled_policy.exists():
        os.environ.setdefault("QC_POLICY_PATH", str(bundled_policy))

    backend_dir = bundle_dir / "backend"
    if backend_dir.exists() and str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    if str(bundle_dir) not in sys.path:
        sys.path.insert(0, str(bundle_dir))

    return bundle_dir / "frontend"


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main():
    parser = argparse.ArgumentParser(description="FlowForge AI Studio Windows Standalone Launcher")
    parser.add_argument("--host", default=os.getenv("FLOWFORGE_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("FLOWFORGE_PORT", "8200")))
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    parser.add_argument("--check", action="store_true", help="Validate imports and exit")
    args = parser.parse_args()

    exe_dir, bundle_dir = _get_runtime_dirs()
    frontend_dir = _configure_environment(exe_dir, bundle_dir)

    from fastapi.staticfiles import StaticFiles
    import uvicorn
    from app.main import app
    from app.deps_manager import ensure_ffmpeg, get_system_dependencies
    from app.version import VERSION

    if frontend_dir.exists():
        app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")

    ff_status = ensure_ffmpeg(exe_dir, auto_install=not args.check)
    deps = get_system_dependencies(exe_dir)
    stt_info = deps.get("stt") or {}
    if args.check:
        print(
            f"FlowForge AI Studio v{VERSION} standalone check OK "
            f"(ffmpeg={ff_status['installed']}, stt={stt_info.get('mode')}, frontend={frontend_dir})"
        )
        return

    local_url = f"http://127.0.0.1:{args.port}/"
    lan_url = f"http://{_get_lan_ip()}:{args.port}/"
    print("=" * 60)
    print(f"  FlowForge AI Studio v{VERSION} (Windows Standalone)")
    print(f"  PC 접속 주소     : {local_url}")
    print(f"  Android/LAN 접속 : {lan_url}")
    print(f"  데이터 저장 경로 : {exe_dir / 'data'}")
    if ff_status["installed"]:
        print(f"  FFmpeg 상태      : 정상 ({ff_status['ffmpeg_path']})")
    else:
        print("  FFmpeg 상태      : 미설치 (자동 설치 실패)")
        analysis = ff_status.get("analysis") or {}
        print(f"  실패 원인 분석   : {analysis.get('cause', '알 수 없음')}")
        for step in analysis.get("guide", []):
            print(f"    {step}")
    print(f"  오프라인 STT     : {stt_info.get('mode', 'unknown')}")
    if not stt_info.get("installed"):
        print(f"    안내: {stt_info.get('guidance', '')}")
    print("=" * 60)

    if not args.no_browser:
        threading.Thread(
            target=lambda: (time.sleep(1.5), webbrowser.open(local_url)),
            daemon=True,
        ).start()

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
