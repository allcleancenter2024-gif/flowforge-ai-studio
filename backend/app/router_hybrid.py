import os
import json
import time
import logging
import requests
from typing import Dict, Any, Optional

logger = logging.getLogger("flowforge.router")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format="%(message)s")

LM_STUDIO_API_BASE = os.getenv("LM_STUDIO_API_BASE", "http://host.docker.internal:12345/v1")
MODEL_NAME = os.getenv("LM_STUDIO_MODEL", "local-model")
OUTPUT_REPORTS_DIR = os.getenv("OUTPUT_REPORTS_DIR", "/app/outputs/reports")
GEMINI_CONFIG_PATH = os.path.join(os.path.dirname(OUTPUT_REPORTS_DIR), "gemini_config.json")
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


def _load_gemini_config() -> Dict[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = DEFAULT_GEMINI_MODEL
    if os.path.exists(GEMINI_CONFIG_PATH):
        try:
            with open(GEMINI_CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
                api_key = cfg.get("api_key", api_key).strip()
                model = cfg.get("model", model).strip() or DEFAULT_GEMINI_MODEL
        except Exception:
            pass
    return {"api_key": api_key, "model": model}


def save_gemini_config(api_key: str, model: str = DEFAULT_GEMINI_MODEL) -> Dict[str, Any]:
    os.makedirs(os.path.dirname(GEMINI_CONFIG_PATH), exist_ok=True)
    cfg = {"api_key": api_key.strip(), "model": model.strip() or DEFAULT_GEMINI_MODEL}
    with open(GEMINI_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return {"configured": bool(cfg["api_key"]), "model": cfg["model"]}


def check_gemini_status() -> Dict[str, Any]:
    cfg = _load_gemini_config()
    key = cfg["api_key"]
    masked = f"{key[:6]}...{key[-4:]}" if len(key) >= 12 else ("configured" if key else "")
    return {
        "status": "connected" if key else "not_configured",
        "model": cfg["model"],
        "masked_key": masked,
        "auth_mode": "personal_ai_studio_free_tier",
    }


def check_lm_studio_health() -> Dict[str, Any]:
    """Checks connectivity to local LM Studio OpenAI-compatible server."""
    url = f"{LM_STUDIO_API_BASE}/models"
    try:
        res = requests.get(url, timeout=2)
        if res.status_code == 200:
            models = [m.get("id") for m in res.json().get("data", [])]
            return {"status": "connected", "endpoint": LM_STUDIO_API_BASE, "models": models}
        return {"status": "error", "endpoint": LM_STUDIO_API_BASE, "code": res.status_code}
    except Exception as e:
        return {"status": "disconnected", "endpoint": LM_STUDIO_API_BASE, "detail": str(e)}


def _resolve_lm_studio_model() -> str:
    if MODEL_NAME and MODEL_NAME != "local-model":
        return MODEL_NAME
    health = check_lm_studio_health()
    models = health.get("models") or []
    # Prefer fast 8b/9b chat models over embedding or 30b models if multiple exist
    for m in models:
        if any(tag in m.lower() for tag in ("8b", "9b")) and "embed" not in m.lower():
            return m
    for m in models:
        if "embed" not in m.lower():
            return m
    return MODEL_NAME


def _log_router_event(provider: str, model: str, latency_ms: float, fallback_used: bool, success: bool, error: Optional[str] = None) -> None:
    event = {
        "event": "llm_router_call",
        "provider": provider,
        "model": model,
        "latency_ms": round(latency_ms, 2),
        "fallback_used": fallback_used,
        "success": success,
        "error": error,
    }
    logger.info(json.dumps(event, ensure_ascii=False))


def call_local_lm(
    prompt: str,
    system_prompt: str = "You are an expert AI video script editor and QC analyzer.",
    temperature: float = 0.7,
    max_tokens: int = 1500,
    timeout: tuple = (3, 30),
) -> str:
    """Calls local LM Studio instance with explicit (connect=3s, read=30s) timeout."""
    url = f"{LM_STUDIO_API_BASE}/chat/completions"
    headers = {"Content-Type": "application/json"}
    model_id = _resolve_lm_studio_model()
    payload = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    t0 = time.perf_counter()
    try:
        response = requests.post(url, json=payload, headers=headers, timeout=timeout)
        elapsed = (time.perf_counter() - t0) * 1000
        if response.status_code == 200:
            data = response.json()
            _log_router_event("lm_studio", model_id, elapsed, False, True)
            return data["choices"][0]["message"]["content"]
        _log_router_event("lm_studio", model_id, elapsed, False, False, f"HTTP {response.status_code}")
        return f"[Fallback] LM Studio HTTP {response.status_code} — 로컬 모델 응답을 확인하세요."
    except Exception as e:
        elapsed = (time.perf_counter() - t0) * 1000
        _log_router_event("lm_studio", model_id, elapsed, False, False, str(e))
        return f"[Fallback] LM Studio 미연결 ({url}): {str(e)}"


def call_personal_gemini(
    prompt: str,
    system_prompt: str = "You are an expert AI video script editor and QC analyzer.",
    temperature: float = 0.7,
    max_tokens: int = 1500,
    model_override: Optional[str] = None,
) -> str:
    """Calls Google Gemini API (Free Tier via personal Google AI Studio key) using v1beta generateContent."""
    cfg = _load_gemini_config()
    api_key = cfg["api_key"]
    if not api_key:
        return "[Fallback] 개인 Gemini 계정이 아직 연동되지 않았습니다. Google AI Studio 무료 키를 등록하거나 LM Studio를 사용하세요."

    model = model_override or cfg["model"] or DEFAULT_GEMINI_MODEL
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    try:
        res = requests.post(url, json=payload, headers={"Content-Type": "application/json"}, timeout=30)
        if res.status_code == 200:
            data = res.json()
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                return "".join(p.get("text", "") for p in parts)
            return "[Fallback] Gemini 응답이 비어 있습니다."
        return f"[Fallback] Gemini HTTP {res.status_code}: {res.text[:200]}"
    except Exception as e:
        return f"[Fallback] Gemini 연결 오류: {str(e)}"


def call_hybrid_ai(
    prompt: str,
    system_prompt: str = "You are an expert AI video script editor and QC analyzer.",
    provider: str = "auto",
    temperature: float = 0.7,
    max_tokens: int = 1500,
) -> Dict[str, Any]:
    """Routes AI requests across LM Studio and Personal Gemini with automatic fallback & structured JSON logging."""
    t0 = time.perf_counter()
    if provider == "gemini":
        text = call_personal_gemini(prompt, system_prompt, temperature, max_tokens)
        used = "gemini" if not text.startswith("[Fallback]") else "fallback"
        _log_router_event(used, _load_gemini_config()["model"], (time.perf_counter() - t0) * 1000, False, used == "gemini")
        return {"provider": used, "fallback_used": False, "text": text}

    if provider == "lm_studio":
        text = call_local_lm(prompt, system_prompt, temperature, max_tokens)
        used = "lm_studio" if not text.startswith("[Fallback]") else "fallback"
        return {"provider": used, "fallback_used": False, "text": text}

    # auto: try LM Studio first (connect=3s, read=30s); on failure/5xx immediately fallback to Gemini
    lm_text = call_local_lm(prompt, system_prompt, temperature, max_tokens)
    if not lm_text.startswith("[Fallback]"):
        return {"provider": "lm_studio", "fallback_used": False, "text": lm_text}

    gem_t0 = time.perf_counter()
    gem_text = call_personal_gemini(prompt, system_prompt, temperature, max_tokens)
    gem_ms = (time.perf_counter() - gem_t0) * 1000
    if not gem_text.startswith("[Fallback]"):
        _log_router_event("gemini", _load_gemini_config()["model"], gem_ms, True, True)
        return {"provider": "gemini", "fallback_used": True, "text": gem_text}

    _log_router_event("fallback", "none", (time.perf_counter() - t0) * 1000, True, False, gem_text)
    return {"provider": "fallback", "fallback_used": True, "text": lm_text}


def export_external_prompt(task_type: str, content: str, target_tool: str = "Gemini Pro") -> Dict[str, Any]:
    """Generates structured JSON/Markdown bridge payload for zero-paid-API web tools."""
    templates = {
        "script_polish": "다음 영상 대본을 숏폼/롱폼 호흡에 맞게 다듬고, 씬별 [화면 지시], [내레이션], [자막]을 JSON으로 출력하세요.",
        "storyboard": "다음 주제를 Google Flow 영상 생성용 영문 프롬프트 5개 씬과 Flow Music BGM 무드 키워드로 변환하세요.",
        "research_summary": "Google Notebook 자료를 바탕으로 핵심 3분 영상 스크립트와 챕터 타이틀을 작성하세요.",
        "voice_casting": "대본의 등장인물별 성격·연령대·음성 톤(speed, pitch)을 JSON 배열로 추천하세요.",
    }
    instruction = templates.get(task_type, "다음 내용을 영상 제작 파이프라인용 구조화 JSON으로 변환하세요.")
    return {
        "task_type": task_type,
        "target_tool": target_tool,
        "supported_tools": ["ChatGPT", "Gemini Pro", "Google Notebook", "Google Flow", "Flow Music"],
        "clipboard_prompt": f"{instruction}\n\n---\n{content}",
        "expected_format": "JSON or Markdown",
    }


def parse_external_import(raw_text: str) -> Dict[str, Any]:
    """Parses pasted JSON or Markdown output from ChatGPT / Gemini Pro / Google Notebook."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(text)
        return {"format": "json", "data": parsed}
    except json.JSONDecodeError:
        return {"format": "markdown", "data": {"raw_text": raw_text}}
