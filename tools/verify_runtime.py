"""Exercise the deployed API, worker, Nginx SSE and restart persistence."""
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip()
ARTIFACT = ROOT / f"docs/reports/v{VERSION}/runtime-verification.json"
BASE = "http://127.0.0.1:3100"

def request(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)

for attempt in range(30):
    try:
        health = request("/health")
        assert health["version"] == VERSION
        break
    except Exception:
        if attempt == 29:
            raise
        time.sleep(1)

if "--after-restart" in sys.argv:
    result = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    job = request("/api/jobs/" + result["project_id"])
    assert job["status"] == result["final_status"]
    result["restart_persistence"] = "passed"
else:
    result = {"health": health, "pages": {}}
    for page in ("/", "/qc.html", "/review.html", "/jobs-live.js"):
        with urllib.request.urlopen(BASE + page, timeout=5) as response:
            assert response.status == 200
            result["pages"][page] = response.status
    project = request("/api/projects", {"title": f"v{VERSION} runtime verification", "script": "FlowForge worker and SSE verification", "target_resolution": "720p"})
    pid = result["project_id"] = project["project_id"]
    queued = request(f"/api/projects/{pid}/render?async_mode=true", {})
    assert queued["status"] == "queued"
    started = time.monotonic()
    states = []
    with urllib.request.urlopen(BASE + "/api/jobs/stream", timeout=15) as stream:
        assert stream.headers.get_content_type() == "text/event-stream"
        for line in stream:
            if line.startswith(b"data: "):
                jobs = json.loads(line[6:])["jobs"]
                current = next((job for job in jobs if job["id"] == pid), None)
                if current:
                    states.append({"status": current["status"], "progress": current["progress"]})
                    if current["status"] in ("completed", "needs_manual_review", "failed"):
                        break
            if time.monotonic() - started > 90:
                raise TimeoutError("worker did not finish within 90 seconds")
    expected_status = "needs_manual_review" if VERSION == "1.4.0" else "completed"
    assert states and states[-1]["status"] == expected_status, states
    qc = request(f"/api/qc/{pid}")
    if VERSION == "1.4.0":
        assert qc["measurement_mode"] == "measured" and qc["overall_status"] != "PASS"
        assert "subtitle_sync" in qc["unverified_items"]
    result["qc_status"] = qc["overall_status"]
    result["scenario"] = "Template-only video without speech timing must require manual review" if VERSION == "1.4.0" else "legacy render smoke"
    result["sse_states"] = states
    result["sse_elapsed_seconds"] = round(time.monotonic() - started, 2)
    result["final_status"] = states[-1]["status"]
    req = urllib.request.Request(BASE + f"/api/review/{pid}/stream", headers={"Range": "bytes=0-1023"})
    with urllib.request.urlopen(req, timeout=5) as response:
        assert response.status == 206 and len(response.read()) == 1024
        result["range_status"] = response.status
    result["restart_persistence"] = "pending"

ARTIFACT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, ensure_ascii=False, indent=2))
