"""v1.8 Android native app structure, APK discovery, and download endpoint tests."""
from pathlib import Path


def test_android_project_manifest_and_sources_exist():
    root = Path(__file__).resolve().parents[1]
    android_root = root / "android"
    manifest = (android_root / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
    activity = (android_root / "app" / "src" / "main" / "java" / "com" / "flowforge" / "aistudio" / "MainActivity.java").read_text(encoding="utf-8")
    gradle = (android_root / "app" / "build.gradle").read_text(encoding="utf-8")

    assert 'android:usesCleartextTraffic="true"' in manifest
    assert 'android.permission.INTERNET' in manifest
    assert "onShowFileChooser" in activity
    assert "DownloadManager" in activity
    assert "FlowForgeAndroid" in activity
    assert 'applicationId "com.flowforge.aistudio"' in gradle


def test_system_dependencies_and_download_apk_route(client, tmp_path, monkeypatch):
    from app.version import VERSION

    res = client.get("/api/system/dependencies")
    assert res.status_code == 200
    data = res.json()
    assert data["apk_filename"] == f"FlowForgeAIStudio_v{VERSION}.apk"
    assert "apk_available" in data

    # When APK is absent in cwd/dist, route returns 404 cleanly
    monkeypatch.chdir(tmp_path)
    missing = client.get("/api/system/download-apk")
    assert missing.status_code == 404

    # When APK exists in dist/, route serves it with Android APK MIME type
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    fake_apk = dist_dir / f"FlowForgeAIStudio_v{VERSION}.apk"
    fake_apk.write_bytes(b"PK\x03\x04fake_apk_bytes")

    found = client.get("/api/system/download-apk")
    assert found.status_code == 200
    assert found.headers["content-type"] == "application/vnd.android.package-archive"
    assert found.content.startswith(b"PK\x03\x04")


def test_guide_download_endpoint_and_back_to_top_integration(client):
    root = Path(__file__).resolve().parents[1]
    for page in ("index.html", "qc.html", "review.html", "guide.html"):
        text = (root / "frontend" / page).read_text(encoding="utf-8")
        assert "back-to-top.js" in text
        assert "guide.html" in text

    res = client.get("/api/guide/download")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "FlowForge AI Studio" in res.text
    assert "위로 가기" in (root / "frontend" / "back-to-top.js").read_text(encoding="utf-8")
