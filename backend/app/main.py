import os
import json
import asyncio
import re
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Any

from .media_guard import serialized_media
from starlette.concurrency import run_in_threadpool
from .version import VERSION

from .router_hybrid import (
    check_lm_studio_health,
    check_gemini_status,
    save_gemini_config,
    call_hybrid_ai,
    export_external_prompt,
    parse_external_import,
)
from .worker_media import (
    RESOLUTION_MAP,
    sync_subtitles_to_segments,
    scan_watch_folders,
    export_davinci_fcpxml,
    render_project_video,
    transcribe_video_to_subtitles,
    resolve_whisper_model,
)
from .worker_qc import run_qc_check, MAX_RETRY_COUNT, persist_qc_result
from .qc_measurements import POLICY_PRESETS, get_active_policy_info, save_policy
from .report_generator import generate_reports
from .db import init_db, create_job, update_job, list_jobs, get_job, enqueue_render
from .deps_manager import get_system_dependencies, ensure_ffmpeg


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    _ensure_dirs()
    init_db()
    yield


app = FastAPI(
    title="FlowForge AI Studio API",
    description="Independent Zero-Paid-API Automated Video Production Pipeline",
    version=VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FONTS_DIR = os.getenv("FONTS_DIR", "/app/assets/fonts")
OUTPUT_VIDEOS_DIR = os.getenv("OUTPUT_VIDEOS_DIR", "/app/outputs/videos")
OUTPUT_REPORTS_DIR = os.getenv("OUTPUT_REPORTS_DIR", "/app/outputs/reports")
PROJECTS_DIR = os.getenv("PROJECTS_DIR", os.path.join(os.path.dirname(OUTPUT_VIDEOS_DIR), "projects"))


def _ensure_dirs():
    for d in (FONTS_DIR, OUTPUT_VIDEOS_DIR, OUTPUT_REPORTS_DIR, PROJECTS_DIR):
        os.makedirs(d, exist_ok=True)


_ensure_dirs()


class ProjectCreate(BaseModel):
    title: str
    script: str
    target_resolution: str = "1080p"


class SubtitleUpdate(BaseModel):
    subtitles: List[Dict[str, Any]]


class VoiceProfile(BaseModel):
    character_id: str
    name: Optional[str] = None
    voice_tone: str = "neutral"
    speed: float = 1.0
    pitch: float = 0.0
    engine: str = "local-tts"


class VoicesUpdate(BaseModel):
    voices: List[VoiceProfile]


class OverlayUpdate(BaseModel):
    title_text: Optional[str] = None
    caption_text: Optional[str] = None
    position: str = "bottom"
    font_name: Optional[str] = None
    font_size: int = 36
    color: str = "#FFFFFF"
    start_time: float = 0.0
    end_time: float = 5.0


class SyncRequest(BaseModel):
    offset_seconds: float = 0.0
    kept_segments: Optional[List[List[float]]] = None


class HybridExportRequest(BaseModel):
    task_type: str = "script_polish"
    content: str
    target_tool: str = "Gemini Pro"


class HybridImportRequest(BaseModel):
    raw_text: str


class QCRunRequest(BaseModel):
    override_metrics: Optional[Dict[str, int]] = None
    retry_count: int = Field(default=0, ge=0, le=3)

    @field_validator("override_metrics")
    @classmethod
    def valid_metrics(cls, value):
        from .worker_qc import METRIC_KEYS
        if value is not None and (set(value) != set(METRIC_KEYS) or any(not 0 <= score <= 100 for score in value.values())):
            raise ValueError("Exactly six QC metrics with scores from 0 to 100 are required")
        return value


class GeminiConfigRequest(BaseModel):
    api_key: str
    model: str = "gemini-2.5-flash"


class AIGenerateRequest(BaseModel):
    task_type: str = "script_polish"
    content: str
    provider: str = "auto"  # auto | gemini | lm_studio


class AudioSettingsUpdate(BaseModel):
    ducking_enabled: bool = True
    ducking_threshold: float = 0.03
    ducking_ratio: float = 6.0
    bgm_volume: float = 0.35


class JobCreateRequest(BaseModel):
    id: Optional[str] = None
    filename: str
    status: str = "pending"
    progress: int = Field(default=0, ge=0, le=100)
    llm_provider: str = "auto"


def _validate_project_id(project_id: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", project_id):
        raise HTTPException(status_code=400, detail="Invalid project identifier")


@app.middleware("http")
async def validate_project_routes(request: Request, call_next):
    # Validate before any route can join an identifier with a filesystem path.
    from urllib.parse import unquote
    parts = unquote(request.url.path).split("/")
    if len(parts) > 3 and parts[1] == "api" and parts[2] in {"projects", "qc", "review"}:
        try:
            _validate_project_id(parts[3])
        except HTTPException as error:
            from fastapi.responses import JSONResponse
            return JSONResponse({"detail": error.detail}, status_code=error.status_code)
    return await call_next(request)


def _project_path(project_id: str, filename: str) -> str:
    _validate_project_id(project_id)
    proj_dir = os.path.join(PROJECTS_DIR, project_id)
    os.makedirs(proj_dir, exist_ok=True)
    return os.path.join(proj_dir, filename)


def _auto_subtitles_from_script(script: str) -> List[Dict[str, Any]]:
    lines = [ln.strip() for ln in script.splitlines() if ln.strip()]
    if not lines:
        lines = ["환영합니다! FlowForge AI Studio입니다."]
    subs = []
    t = 0.0
    for idx, line in enumerate(lines, 1):
        dur = max(2.0, round(len(line) * 0.14, 1))
        subs.append({"id": idx, "start": round(t, 2), "end": round(t + dur, 2), "text": line, "speaker": "narrator"})
        t += dur + 0.2
    return subs


@app.get("/health")
def health_check():
    # Liveness must stay independent of optional AI services.
    import time
    heartbeat = os.path.join(os.getenv("DATA_DIR", "/app/data"), "worker.heartbeat")
    try:
        worker_available = time.time() - os.path.getmtime(heartbeat) < 30
    except OSError:
        worker_available = False
    return {"status": "healthy", "version": VERSION, "media_worker_available": worker_available}


@app.get("/api/ai/status")
def get_ai_status():
    return {
        "lm_studio": check_lm_studio_health(),
        "gemini": check_gemini_status(),
    }


@app.post("/api/ai/gemini/config")
def configure_gemini(payload: GeminiConfigRequest):
    if not payload.api_key.strip():
        raise HTTPException(status_code=400, detail="API key cannot be empty.")
    res = save_gemini_config(payload.api_key, payload.model)
    return {"message": "개인 Gemini 계정(무료 AI Studio) 설정이 저장되었습니다.", **res}


@app.post("/api/ai/generate")
def generate_with_ai(payload: AIGenerateRequest):
    prompts = {
        "script_polish": "다음 영상 대본을 숏폼/롱폼 영상 호흡에 맞게 다듬고, 한 줄씩 자막으로 바로 쓸 수 있도록 정리하세요.",
        "storyboard": "다음 주제를 Google Flow 영상 생성용 영문 프롬프트 5개 씬과 Flow Music BGM 무드 키워드로 작성하세요.",
        "voice_casting": "대본의 등장인물별 성격·연령대·음성 톤(speed, pitch)을 JSON으로 추천하세요.",
        "title_caption": "영상 내용에 맞는 클릭률 높은 오프닝 제목과 하단 핵심 캡션 3가지를 추천하세요.",
    }
    sys_prompt = prompts.get(payload.task_type, "당신은 AI 영상 제작 스튜디오의 전문 디렉터입니다.")
    return call_hybrid_ai(payload.content, system_prompt=sys_prompt, provider=payload.provider)


@app.get("/api/jobs")
def api_list_jobs(limit: int = 50):
    return {"jobs": list_jobs(limit=limit)}


@app.post("/api/jobs")
def api_create_job(payload: JobCreateRequest):
    job_id = payload.id or f"job_{os.urandom(4).hex()}"
    job = create_job(
        job_id=job_id,
        filename=payload.filename,
        status=payload.status,
        progress=payload.progress,
        llm_provider=payload.llm_provider,
    )
    return {"message": "Job created", "job": job}


async def job_events(request: Request):
    previous = None
    while not await request.is_disconnected():
        jobs = await run_in_threadpool(list_jobs, limit=100)
        payload = json.dumps({"jobs": jobs}, ensure_ascii=False)
        if payload != previous:
            yield f"event: jobs\ndata: {payload}\n\n"
            previous = payload
        else:
            yield ": heartbeat\n\n"
        await asyncio.sleep(1)


@app.get("/api/jobs/stream")
async def stream_jobs(request: Request):
    return StreamingResponse(job_events(request), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/jobs/{job_id}")
def api_get_job(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/api/projects")
def list_projects():
    _ensure_dirs()
    items = []
    if os.path.exists(PROJECTS_DIR):
        for name in sorted(os.listdir(PROJECTS_DIR)):
            meta_file = os.path.join(PROJECTS_DIR, name, "meta.json")
            if os.path.exists(meta_file):
                with open(meta_file, "r", encoding="utf-8") as f:
                    items.append(json.load(f))
    return {"projects": items}


@app.post("/api/projects")
def create_project(project: ProjectCreate):
    _ensure_dirs()
    if project.target_resolution not in RESOLUTION_MAP:
        raise HTTPException(status_code=400, detail="Unsupported resolution. Use 720p, 1080p, 2K, or 4K.")
    project_id = f"proj_{os.urandom(4).hex()}"
    meta = {
        "id": project_id,
        "title": project.title,
        "script": project.script,
        "target_resolution": project.target_resolution,
        "status": "initialized",
        "score": 0,
    }
    with open(_project_path(project_id, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    # Initialize default subtitles, voices, and overlays
    subs = _auto_subtitles_from_script(project.script)
    with open(_project_path(project_id, "subtitles.json"), "w", encoding="utf-8") as f:
        json.dump({"project_id": project_id, "subtitles": subs}, f, ensure_ascii=False, indent=2)

    voices = [{"character_id": "narrator", "name": "기본 내레이터", "voice_tone": "calm", "speed": 1.0, "pitch": 0.0, "engine": "local-tts"}]
    with open(_project_path(project_id, "voices.json"), "w", encoding="utf-8") as f:
        json.dump({"project_id": project_id, "voices": voices}, f, ensure_ascii=False, indent=2)

    overlay = {"title_text": project.title, "caption_text": "FlowForge AI Studio", "position": "bottom", "font_name": None, "font_size": 36, "color": "#FFFFFF", "start_time": 0.0, "end_time": 5.0}
    with open(_project_path(project_id, "overlays.json"), "w", encoding="utf-8") as f:
        json.dump(overlay, f, ensure_ascii=False, indent=2)

    create_job(job_id=project_id, filename=f"{project_id}.mp4", status="initialized", progress=10, llm_provider="auto")
    return {"message": "Project created successfully", "project_id": project_id, "meta": meta}


@app.get("/api/projects/{id}")
def get_project(id: str):
    meta_file = os.path.join(PROJECTS_DIR, id, "meta.json")
    if not os.path.exists(meta_file):
        raise HTTPException(status_code=404, detail="Project not found")
    with open(meta_file, "r", encoding="utf-8") as f:
        return json.load(f)


@app.get("/api/projects/{id}/subtitles")
def get_subtitles(id: str):
    sub_path = _project_path(id, "subtitles.json")
    if not os.path.exists(sub_path):
        return {"project_id": id, "subtitles": [{"id": 1, "start": 0.0, "end": 3.0, "text": "환영합니다! FlowForge AI Studio입니다.", "speaker": "narrator"}]}
    with open(sub_path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.put("/api/projects/{id}/subtitles")
def update_subtitles(id: str, payload: SubtitleUpdate):
    sub_path = _project_path(id, "subtitles.json")
    with open(sub_path, "w", encoding="utf-8") as f:
        json.dump({"project_id": id, "subtitles": payload.subtitles}, f, ensure_ascii=False, indent=2)
    return {"message": "Subtitles updated successfully", "count": len(payload.subtitles)}


@app.get("/api/projects/{id}/voices")
def get_voices(id: str):
    v_path = _project_path(id, "voices.json")
    if not os.path.exists(v_path):
        return {"project_id": id, "voices": [{"character_id": "narrator", "name": "기본 내레이터", "voice_tone": "calm", "speed": 1.0, "pitch": 0.0, "engine": "local-tts"}]}
    with open(v_path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.put("/api/projects/{id}/voices")
def update_voices(id: str, payload: VoicesUpdate):
    v_path = _project_path(id, "voices.json")
    data = {"project_id": id, "voices": [v.model_dump() for v in payload.voices]}
    with open(v_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return {"message": "Voice profiles updated successfully", "voices": data["voices"]}


@app.get("/api/projects/{id}/overlays")
def get_overlays(id: str):
    o_path = _project_path(id, "overlays.json")
    if not os.path.exists(o_path):
        return {"title_text": "", "caption_text": "", "position": "bottom", "font_name": None, "font_size": 36, "color": "#FFFFFF", "start_time": 0.0, "end_time": 5.0}
    with open(o_path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.put("/api/projects/{id}/overlays")
def update_overlays(id: str, payload: OverlayUpdate):
    o_path = _project_path(id, "overlays.json")
    with open(o_path, "w", encoding="utf-8") as f:
        json.dump(payload.model_dump(), f, ensure_ascii=False, indent=2)
    return {"message": "Overlays updated successfully", "overlay": payload.model_dump()}


@app.get("/api/fonts")
def list_fonts():
    _ensure_dirs()
    fonts = sorted(f for f in os.listdir(FONTS_DIR) if f.lower().endswith((".ttf", ".otf")))
    return {"fonts": fonts}


@app.post("/api/fonts")
async def upload_font(file: UploadFile = File(...)):
    _ensure_dirs()
    if not file.filename or not file.filename.lower().endswith((".ttf", ".otf")):
        raise HTTPException(status_code=400, detail="Only .ttf and .otf font files are allowed.")

    safe_name = os.path.basename(file.filename)
    file_path = os.path.join(FONTS_DIR, safe_name)
    content = await file.read()
    with open(file_path, "wb") as out_file:
        out_file.write(content)

    os.system("fc-cache -fv > /dev/null 2>&1 || fc-cache -fv")
    return {"message": f"Font {safe_name} uploaded and registered successfully.", "font": safe_name}


@app.post("/api/projects/{id}/sync")
def sync_project_subtitles(id: str, payload: SyncRequest):
    sub_data = get_subtitles(id)
    subs = sub_data.get("subtitles", [])
    kept = [tuple(seg) for seg in payload.kept_segments] if payload.kept_segments else None
    synced = sync_subtitles_to_segments(subs, kept_segments=kept, offset_seconds=payload.offset_seconds)
    sub_path = _project_path(id, "subtitles.json")
    with open(sub_path, "w", encoding="utf-8") as f:
        json.dump({"project_id": id, "subtitles": synced}, f, ensure_ascii=False, indent=2)
    return {"message": "Subtitles synchronized successfully", "subtitles": synced}


def _find_source_video(project_id: str) -> Optional[str]:
    proj_dir = os.path.join(PROJECTS_DIR, project_id)
    if os.path.exists(proj_dir):
        for ext in (".mp4", ".mov", ".mkv", ".webm"):
            p = os.path.join(proj_dir, f"source_video{ext}")
            if os.path.exists(p):
                return p
    return None


def _save_transcription_reference(project_id, source_path, transcription):
    stat = os.stat(source_path)
    reference = {"origin": "faster-whisper", "subtitles": transcription["subtitles"],
                 "source_path": source_path, "source_size": stat.st_size, "source_mtime_ns": stat.st_mtime_ns}
    with open(_project_path(project_id, "transcription_reference.json"), "w", encoding="utf-8") as output:
        json.dump(reference, output, ensure_ascii=False, indent=2)


@app.post("/api/projects/{id}/upload-video")
async def upload_project_video(
    id: str,
    file: UploadFile = File(...),
    auto_transcribe: bool = True,
    model_size: Optional[str] = None,
    language: Optional[str] = None,
):
    _ensure_dirs()
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".mp4", ".mov", ".mkv", ".webm"):
        raise HTTPException(status_code=400, detail="Unsupported video format. Use mp4, mov, mkv, or webm.")
    try:
        resolved_model = resolve_whisper_model(model_size)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

    dest_path = _project_path(id, f"source_video{ext}")
    content = await file.read()
    with open(dest_path, "wb") as f:
        f.write(content)

    transcription = {"success": False, "subtitles": [], "model_size": resolved_model}
    if auto_transcribe:
        transcription = await run_in_threadpool(transcribe_video_to_subtitles, dest_path, model_size=resolved_model, language=language)
        if transcription["success"] and transcription["subtitles"]:
            with open(_project_path(id, "subtitles.json"), "w", encoding="utf-8") as f:
                json.dump({"project_id": id, "subtitles": transcription["subtitles"]}, f, ensure_ascii=False, indent=2)

    if transcription.get("success") and transcription.get("subtitles"):
        _save_transcription_reference(id, dest_path, transcription)
    return {
        "message": "영상이 업로드되었습니다." + (" 자막 자동 추출 완료." if transcription.get("success") else ""),
        "video_path": dest_path,
        "transcription": transcription,
    }


@app.post("/api/projects/{id}/transcribe")
def transcribe_project(id: str, model_size: Optional[str] = None, language: Optional[str] = None):
    try:
        resolved_model = resolve_whisper_model(model_size)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    src = _find_source_video(id) or os.path.join(OUTPUT_VIDEOS_DIR, f"{id}.mp4")
    if not os.path.exists(src):
        raise HTTPException(status_code=404, detail="No uploaded or rendered video found for transcription.")
    res = transcribe_video_to_subtitles(src, model_size=resolved_model, language=language)
    if res["success"] and res["subtitles"]:
        with open(_project_path(id, "subtitles.json"), "w", encoding="utf-8") as f:
            json.dump({"project_id": id, "subtitles": res["subtitles"]}, f, ensure_ascii=False, indent=2)
    if res["success"] and res["subtitles"]:
        _save_transcription_reference(id, src, res)
    return res


@app.get("/api/projects/{id}/audio-settings")
def get_audio_settings(id: str):
    a_path = _project_path(id, "audio_settings.json")
    if not os.path.exists(a_path):
        return AudioSettingsUpdate().model_dump()
    with open(a_path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.put("/api/projects/{id}/audio-settings")
def update_audio_settings(id: str, payload: AudioSettingsUpdate):
    a_path = _project_path(id, "audio_settings.json")
    with open(a_path, "w", encoding="utf-8") as f:
        json.dump(payload.model_dump(), f, ensure_ascii=False, indent=2)
    return {"message": "BGM 오디오 덕킹 설정이 저장되었습니다.", "audio_settings": payload.model_dump()}


@serialized_media
def _execute_render_task(id: str, target_res: str) -> Dict[str, Any]:
    try:
        return _render_attempts(id, target_res)
    except Exception as error:
        update_job(id, status="failed", progress=100, error_message=str(error))
        raise


def _render_attempts(id: str, target_res: str) -> Dict[str, Any]:
    get_project(id)
    subs = get_subtitles(id).get("subtitles", [])
    overlay = get_overlays(id)
    audio_cfg = get_audio_settings(id)
    src_video = _find_source_video(id)
    update_job(id, status="processing", progress=1, error_message=None)
    max_retries = max(0, min(3, MAX_RETRY_COUNT))
    first_retry = min(max_retries, (get_job(id) or {}).get("retry_count", 0))
    from .qc_measurements import load_context
    context = load_context(id)
    corrections = {}
    if first_retry:
        corrections.update((context.get("render") or {}).get("applied_corrections", {}))
        previous_path = os.path.join(OUTPUT_REPORTS_DIR, f"{id}_qc.json")
        try:
            with open(previous_path, encoding="utf-8") as previous_file:
                previous = json.load(previous_file)
            if previous.get("measurement_mode") == "measured":
                corrections.update(previous.get("corrections", {}))
        except (OSError, ValueError):
            pass
    for retry in range(first_retry, max_retries + 1):
        update_job(id, retry_count=retry)
        res = render_project_video(
            id,
            subs,
            overlay=overlay,
            resolution=target_res,
            output_dir=OUTPUT_VIDEOS_DIR,
            source_video_path=src_video,
            ducking_enabled=audio_cfg.get("ducking_enabled", True),
            ducking_threshold=audio_cfg.get("ducking_threshold", 0.03),
            ducking_ratio=audio_cfg.get("ducking_ratio", 6.0),
            bgm_volume=audio_cfg.get("bgm_volume", 0.35),
            job_id=id,
            corrections=corrections,
            reference=context.get("reference", {}),
        )
        if not res["success"]:
            update_job(id, status="failed", progress=100, error_message=res["stderr"])
            return {"success": False, "render": res}
        context["render"] = res
        context["target_resolution"] = target_res
        with open(_project_path(id, "render_manifest.json"), "w", encoding="utf-8") as manifest:
            json.dump(res, manifest, ensure_ascii=False, indent=2)
        qc = run_qc_check(id, video_path=res["output_video"], retry_count=retry, automatic_retry=True, context=context)
        if qc.get("overall_status") == "PASS":
            update_job(id, status="completed", progress=100, error_message=None)
            return {"success": True, "render": res, "qc": qc}
        if not qc.get("retry_eligible", True):
            break
        corrections.update(qc.get("corrections", {}))
        if retry < max_retries:
            update_job(id, status="processing", progress=0, error_message="QC retry")
    reason = "QC needs manual review: " + ", ".join(qc.get("failed_items", []) + qc.get("unverified_items", []))
    update_job(id, status="needs_manual_review", progress=100, error_message=reason)
    return {"success": True, "render": res, "qc": qc}


@app.post("/api/projects/{id}/render")
def render_project(id: str, resolution: Optional[str] = None, async_mode: bool = False):
    _ensure_dirs()
    meta_file = os.path.join(PROJECTS_DIR, id, "meta.json")
    target_res = resolution or "1080p"
    if os.path.exists(meta_file):
        with open(meta_file, "r", encoding="utf-8") as f:
            meta = json.load(f)
            if not resolution:
                target_res = meta.get("target_resolution", "1080p")
    if target_res not in RESOLUTION_MAP:
        raise HTTPException(status_code=400, detail="Invalid resolution preset.")
    get_project(id)
    if async_mode:
        try:
            enqueue_render(id, target_res)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error))
        return {"message": "비동기 렌더링 큐에 등록되었습니다.", "job_id": id, "status": "queued"}
    from .media_guard import media_slot
    # Reserve while owning the slot so the worker cannot claim a synchronous request.
    with media_slot():
        try:
            enqueue_render(id, target_res)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error))
        outcome = _execute_render_task(id, target_res)
    if not outcome["success"]:
        raise HTTPException(status_code=500, detail=f"FFmpeg render failed: {outcome['render']['stderr']}")
    return {"message": "최종 영상 렌더링 및 QC 완료", "render": outcome["render"], "qc": outcome["qc"]}


@app.post("/api/projects/{id}/upscale")
def upscale_project(id: str, resolution: str = "1080p"):
    if resolution not in RESOLUTION_MAP:
        raise HTTPException(status_code=400, detail="Invalid resolution preset. Use 720p, 1080p, 2K, or 4K.")
    w, h = RESOLUTION_MAP[resolution]
    get_project(id)
    try:
        enqueue_render(id, resolution)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error))
    return {"message": f"Upscale queued for project {id} to {resolution}", "job_id": id, "status": "queued", "resolution": resolution, "dimensions": {"width": w, "height": h}}


@app.get("/api/watch")
def get_watch_assets():
    return scan_watch_folders()


@app.post("/api/hybrid/export")
def hybrid_export(payload: HybridExportRequest):
    return export_external_prompt(payload.task_type, payload.content, payload.target_tool)


@app.post("/api/hybrid/import")
def hybrid_import(payload: HybridImportRequest):
    return parse_external_import(payload.raw_text)


@app.get("/api/projects/{id}/export/resolve")
def export_resolve_timeline(id: str):
    meta_file = os.path.join(PROJECTS_DIR, id, "meta.json")
    title = id
    resolution = "1080p"
    if os.path.exists(meta_file):
        with open(meta_file, "r", encoding="utf-8") as f:
            meta = json.load(f)
            title = meta.get("title", id)
            resolution = meta.get("target_resolution", "1080p")
    subs = get_subtitles(id).get("subtitles", [])
    xml_data = export_davinci_fcpxml(id, title, subs, resolution)
    return Response(
        content=xml_data,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{id}_resolve.fcpxml"'},
    )


class QCPolicyUpdateRequest(BaseModel):
    preset: Optional[str] = None
    overrides: Optional[Dict[str, float]] = None


@app.get("/api/qc/presets")
def list_qc_presets():
    active = get_active_policy_info()
    return {
        "active_preset": active["preset"],
        "presets": [
            {"id": key, "label": val["label"], "description": val["description"], "policy": val["policy"]}
            for key, val in POLICY_PRESETS.items()
        ],
    }


@app.get("/api/qc/policy")
def get_qc_policy():
    return get_active_policy_info()


@app.put("/api/qc/policy")
def update_qc_policy(payload: QCPolicyUpdateRequest):
    try:
        return save_policy(preset=payload.preset, overrides=payload.overrides)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/api/qc/{id}/run")
@serialized_media
def run_project_qc(id: str, payload: Optional[QCRunRequest] = None):
    video_path = os.path.join(OUTPUT_VIDEOS_DIR, f"{id}.mp4")
    override = payload.override_metrics if payload else None
    retry_count = payload.retry_count if payload else 0
    result = run_qc_check(id, video_path=video_path, override_metrics=override, retry_count=retry_count)
    if result["retry_eligible"] and get_job(id) and os.path.exists(os.path.join(PROJECTS_DIR, id, "meta.json")):
        try:
            enqueue_render(id, get_project(id).get("target_resolution", "1080p"))
            result["retry_triggered"] = True
        except ValueError:
            pass
        persist_qc_result(result)
    return result


@app.get("/api/qc/{id}")
def get_qc_results(id: str):
    qc_path = os.path.join(OUTPUT_REPORTS_DIR, f"{id}_qc.json")
    if not os.path.exists(qc_path):
        return run_qc_check(id, video_path=os.path.join(OUTPUT_VIDEOS_DIR, f"{id}.mp4"))
    with open(qc_path, "r", encoding="utf-8") as f:
        result = json.load(f)
    if result.get("measurement_mode") is None:
        result["legacy_overall_status"] = result.get("overall_status")
        result["overall_status"] = "NEEDS_REVIEW"
        result["measurement_mode"] = "legacy_unverified"
        result["remediation_guide"] = "구버전 QC 기록입니다. 실제 측정을 다시 실행하세요."
        result["retry_triggered"] = False
    return result


@app.get("/api/qc/{id}/report/{fmt}")
def download_qc_report(id: str, fmt: str):
    if fmt not in ("md", "html"):
        raise HTTPException(status_code=400, detail="Unsupported format. Use md or html.")
    paths = generate_reports(id)
    if fmt == "md":
        return FileResponse(paths["md_path"], media_type="text/markdown", filename=f"qc_report_{id}.md")
    return FileResponse(paths["html_path"], media_type="text/html", filename=f"qc_report_{id}.html")


@app.get("/api/review/{id}/meta")
def review_video_meta(id: str):
    video_path = os.path.join(OUTPUT_VIDEOS_DIR, f"{id}.mp4")
    exists = os.path.exists(video_path)
    meta_file = os.path.join(PROJECTS_DIR, id, "meta.json")
    resolution = "1080p"
    title = id
    if os.path.exists(meta_file):
        with open(meta_file, "r", encoding="utf-8") as f:
            m = json.load(f)
            resolution = m.get("target_resolution", "1080p")
            title = m.get("title", id)
    w, h = RESOLUTION_MAP.get(resolution, (1920, 1080))
    return {"project_id": id, "title": title, "resolution": resolution, "width": w, "height": h, "video_available": exists}


@app.get("/api/review/{id}/stream")
def stream_review_video(id: str, request: Request):
    video_path = os.path.join(OUTPUT_VIDEOS_DIR, f"{id}.mp4")
    if not os.path.exists(video_path):
        raise HTTPException(status_code=404, detail="Review video not found. Please render first.")

    file_size = os.path.getsize(video_path)
    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(video_path, media_type="video/mp4")

    def invalid_range():
        return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}", "Accept-Ranges": "bytes"})

    match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
    if not match or file_size == 0:
        return invalid_range()
    start_str, end_str = match.groups()
    if not start_str:
        if not end_str or int(end_str) <= 0:
            return invalid_range()
        start, end = max(0, file_size - int(end_str)), file_size - 1
    else:
        start = int(start_str)
        end = min(int(end_str), file_size - 1) if end_str else file_size - 1
        if start >= file_size or start > end:
            return invalid_range()
    chunk_size = (end - start) + 1

    def iterfile():
        with open(video_path, "rb") as f:
            f.seek(start)
            remaining = chunk_size
            while remaining > 0:
                data = f.read(min(65536, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(chunk_size),
    }
    return StreamingResponse(iterfile(), status_code=206, media_type="video/mp4", headers=headers)


@app.get("/api/system/dependencies")
def api_system_dependencies():
    return get_system_dependencies()


@app.post("/api/system/install-ffmpeg")
def api_install_ffmpeg():
    return ensure_ffmpeg(auto_install=True)


@app.get("/api/system/download-exe")
def api_download_exe():
    deps = get_system_dependencies()
    exe_path = deps.get("exe_path")
    if not exe_path or not os.path.exists(exe_path):
        raise HTTPException(
            status_code=404,
            detail=f"{deps['exe_filename']} 파일이 아직 빌드되지 않았습니다. build_exe.ps1을 먼저 실행하세요.",
        )
    return FileResponse(
        exe_path,
        media_type="application/octet-stream",
        filename=deps["exe_filename"],
    )


@app.get("/api/system/download-apk")
def api_download_apk():
    deps = get_system_dependencies()
    apk_path = deps.get("apk_path")
    if not apk_path or not os.path.exists(apk_path):
        raise HTTPException(
            status_code=404,
            detail=f"{deps['apk_filename']} 파일이 아직 빌드되지 않았습니다. GitHub Releases 또는 android/ Gradle 빌드를 이용하세요.",
        )
    return FileResponse(
        apk_path,
        media_type="application/vnd.android.package-archive",
        filename=deps["apk_filename"],
    )


@app.get("/api/guide/download")
def api_download_guide():
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates = [
        os.path.join(repo_root, "frontend", "guide.html"),
        os.path.join(os.getcwd(), "frontend", "guide.html"),
    ]
    guide_path = next((p for p in candidates if os.path.isfile(p)), None)
    if not guide_path:
        raise HTTPException(status_code=404, detail="User manual HTML file not found.")
    return FileResponse(
        guide_path,
        media_type="text/html; charset=utf-8",
        filename=f"FlowForge_AI_Studio_v{VERSION}_User_Manual.html",
    )
