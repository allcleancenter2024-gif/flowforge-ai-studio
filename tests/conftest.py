import os
import pytest
from pathlib import Path
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "backend"))
    monkeypatch.setenv("FONTS_DIR", str(tmp_path / "fonts"))
    monkeypatch.setenv("OUTPUT_VIDEOS_DIR", str(tmp_path / "videos"))
    monkeypatch.setenv("OUTPUT_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setenv("WATCH_FLOW_DIR", str(tmp_path / "watch" / "flow"))
    monkeypatch.setenv("WATCH_MUSIC_DIR", str(tmp_path / "watch" / "music"))
    monkeypatch.setenv("LM_STUDIO_API_BASE", "http://127.0.0.1:12345/v1")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'data' / 'test.db').as_posix()}")

    import importlib
    import app.db as db_mod
    import app.router_hybrid as rh
    import app.report_generator as rg
    import app.worker_qc as wq
    import app.worker_media as wm
    import app.main as main_mod

    importlib.reload(db_mod)
    db_mod.init_db()
    importlib.reload(rh)

    importlib.reload(rg)
    importlib.reload(wq)
    importlib.reload(wm)
    importlib.reload(main_mod)
    with TestClient(main_mod.app) as test_client:
        yield test_client
    db_mod.engine.dispose()


