"""Papermark backend for the ASV capabilities the app only had as UI (or not at all).

AI providers (chat, models, image, voice, avatar video), WordPress schema publishing, Screaming Frog
(with a built-in fallback), content-QA tool proxies, a server-side multi-page audit on ASV's rules engine
(findings, evidence, scoring, run diff, regressions, triage, fix verification), AI-answer benchmarks,
AEO readiness, content intelligence, PDF/CSV reports, alerts, a recurring scheduler, browser push,
workspace backup/approvals and local-only billing records.

State: data/growth_state.json keyed like sve_routes ("company::project"). Provider keys come from
server.keys_for (project > company > .env). Nothing here charges money: billing is records only.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, urlsplit

import aeo_routes
import db
import httpx
import llm_gateway
import sve_routes
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response

from sve import ai_content as sve_ai
from sve import answer_engines as sve_ae
from sve import catalog_extras as sve_cx
from sve import crawler as sve_crawler
from sve import findings as sve_findings
from sve import integrations as sve_int
from sve import intelligence as sve_intel
from sve import net as sve_net
from sve import parse as sve_parse
from sve import readiness as sve_ready
from sve import reports as sve_reports
from sve import rules as sve_rules
from sve.errors import AppError
from sve.net import Fetcher, normalize_url
from sve.politeness import PoliteFetcher

router = APIRouter()
srv = None  # set by server.py
log = logging.getLogger("papermark.growth")

HERE = Path(__file__).parent
STATE_FILE = HERE / "data" / "growth_state.json"
REPORT_DIR = HERE / "data" / "reports"
SNAP_DIR = HERE / "data" / "snapshots"
VAPID_FILE = HERE / "data" / "vapid_private.pem"
_LOCK = threading.RLock()
_LIVE: dict[str, dict] = {}  # progress of runs in flight in this process
UA = "VantageBot/1.0 (+SEO audit run by the site owner)"
AUDIT_DELAY_S = 1.0  # minimum gap between requests to an audited site (robots.txt crawl-delay can raise it)
ROBOTS_TOKEN = "VantageBot"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(5)}"


# ================================================================ state


def _load() -> dict:
    if db.enabled():
        data = db.load("growth", STATE_FILE) or {}
        data.setdefault("workspaces", {})
        return data
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        data.setdefault("workspaces", {})
        return data
    except (OSError, ValueError):
        return {"workspaces": {}}


def _save(state: dict) -> None:
    if db.enabled():
        return db.save("growth", state)
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, default=str), encoding="utf-8")
    tmp.replace(STATE_FILE)


def _defaults(ws: dict) -> dict:
    for k, v in (
        ("sites", {}),
        ("benchmarks", []),
        ("schedules", []),
        ("alert_rules", []),
        ("alerts", []),
        ("reports", []),
        ("push", []),
        ("approvals", []),
        ("usage", {}),
        ("billing", {}),
        ("invoices", []),
        ("refunds", []),
        ("partner_codes", []),
    ):
        ws.setdefault(k, v)
    return ws


@contextmanager
def _ws(key: str):
    """Load, yield the workspace, save. An exception inside the block discards the changes."""
    with _LOCK:
        state = _load()
        ws = _defaults(state["workspaces"].setdefault(key, {}))
        yield ws
        _save(state)


def _read(key: str) -> dict:
    with _LOCK:
        return _defaults(_load()["workspaces"].get(key, {}))


def _key(req: Request) -> str:
    return sve_routes._ws_key(req)


def _keys_for_ws(key: str) -> dict:
    """Same precedence as server.keys_for, for work that runs without a request (scheduler, threads)."""
    co, pr = key.split("::", 1)
    return srv.merged_keys("" if co == "default" else co, "" if pr == "default" else pr)


def _meter(ws: dict, kind: str, n: int = 1) -> None:
    month = datetime.now(UTC).strftime("%Y-%m")
    bucket = ws["usage"].setdefault(month, {})
    bucket[kind] = bucket.get(kind, 0) + n


def _sve_pauses(key: str) -> dict:
    with sve_routes._LOCK:
        return sve_routes._ws(sve_routes._load_state(), key)["pauses"]


def _sve_audit(key: str, action: str, detail: dict) -> None:
    with sve_routes._LOCK:
        state = sve_routes._load_state()
        sve_routes._append_audit(sve_routes._ws(state, key), action, detail=detail)
        sve_routes._save_state(state)


# ================================================================ provider HTTP


def _provider_error(status: int, detail: str, transient: bool, retry_after: str | None = None) -> HTTPException:
    """HTTPException tagged for the LLM gateway: transient errors are retried and can fall back to another provider."""
    e = HTTPException(status, detail)
    e.transient = transient
    try:
        e.retry_after = float(retry_after) if retry_after else None
    except ValueError:
        e.retry_after = None
    return e


def _call(method: str, url: str, *, timeout: float = 120, **kw) -> httpx.Response:
    host = urlsplit(url).hostname
    try:
        r = httpx.request(method, url, timeout=timeout, **kw)
    except httpx.HTTPError as e:
        raise _provider_error(502, f"Could not reach {host}: {type(e).__name__}", True) from e
    if r.status_code in (401, 403):
        raise HTTPException(400, f"{host} rejected the API key (HTTP {r.status_code}). Check it in API keys.")
    if r.status_code == 429:
        raise _provider_error(429, f"{host} rate limit or quota reached. Try again later.", True, r.headers.get("retry-after"))
    if r.status_code >= 400:
        raise _provider_error(502, f"{host} returned HTTP {r.status_code}: {r.text[:300]}", r.status_code in llm_gateway.TRANSIENT)
    return r


# ================================================================ 1. AI providers: chat, models, image, voice, avatar

OPENAI_COMPAT = {  # provider: (base, key, model key, default model)
    "openai": ("https://api.openai.com/v1", "OPENAI_KEY", "OPENAI_MODEL", "gpt-5"),
    "grok": ("https://api.x.ai/v1", "XAI_KEY", "XAI_MODEL", "grok-4"),
    "deepseek": ("https://api.deepseek.com/v1", "DEEPSEEK_KEY", "DEEPSEEK_MODEL", "deepseek-chat"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_KEY", "MISTRAL_MODEL", "mistral-large-latest"),
    "perplexity": ("https://api.perplexity.ai", "PERPLEXITY_KEY", "PERPLEXITY_MODEL", "sonar"),
}
ALIASES = {"chatgpt": "openai", "xai": "grok", "anthropic": "claude", "google": "gemini"}
LLM_PROVIDERS = (*OPENAI_COMPAT, "gemini", "claude")
PERPLEXITY_MODELS = ["sonar", "sonar-pro", "sonar-reasoning", "sonar-reasoning-pro", "sonar-deep-research"]


def _anthropic_key(k: dict) -> str:
    v = k.get("ANTHROPIC_KEY") or k.get("CLAUDE_KEY")
    if not v:
        raise HTTPException(400, "ANTHROPIC_KEY is not set — add it in API keys")
    return v


def _data_url(u: str) -> tuple[str, str]:
    m = re.match(r"data:(image/[\w.+-]+);base64,(.+)$", u or "", re.S)
    if not m:
        raise HTTPException(422, "Images must be data:image/...;base64 URLs")
    return m.group(1), m.group(2)


CLAUDE_CURRENT = re.compile(r"claude-(fable|mythos|opus-5|sonnet-5|haiku-5|opus-4-[6-9]|sonnet-4-6)")  # effort + new web search


def llm_complete(
    k: dict,
    provider: str,
    messages: list[dict],
    model: str | None = None,
    effort: str | None = None,
    images: list[str] | None = None,
    max_tokens: int = 4096,
    web_search: bool = False,
    *,
    task: str = "general",
    cache: bool = True,
    fresh: bool = False,
) -> dict:
    """Every text-model call: goes through llm_gateway (guards, routing, cache, limits, retry, fallback, cost log)."""
    p = ALIASES.get((provider or "").lower(), (provider or "").lower())
    if not any(str(m.get("content") or "").strip() for m in messages or []) or len(json.dumps(messages, default=str)) > 400_000:
        raise HTTPException(422, "Send 1+ messages with content (at most ~400 KB)")
    imgs = (images or [])[:4]
    return llm_gateway.complete(
        k, p, messages, model,
        lambda prov, mdl, msgs: _provider_complete(k, prov, msgs, mdl, effort, imgs, max_tokens, web_search),
        task=task, cache=cache, fresh=fresh, web_search=web_search,
        key_extra=[effort, max_tokens, web_search, hashlib.sha256("".join(imgs).encode()).hexdigest() if imgs else ""],
    )


def _provider_complete(
    k: dict,
    provider: str,
    messages: list[dict],
    model: str | None = None,
    effort: str | None = None,
    images: list[str] | None = None,
    max_tokens: int = 4096,
    web_search: bool = False,
) -> dict:
    p = ALIASES.get((provider or "").lower(), (provider or "").lower())
    msgs = [
        {"role": m.get("role") if m.get("role") in ("system", "user", "assistant") else "user", "content": str(m.get("content") or "")}
        for m in messages or []
        if m.get("content")
    ]
    if not msgs or len(json.dumps(msgs)) > 400_000:
        raise HTTPException(422, "Send 1+ messages with content (at most ~400 KB)")
    images = [_data_url(u) for u in (images or [])[:4]]
    last_user = max((i for i, m in enumerate(msgs) if m["role"] == "user"), default=len(msgs) - 1)
    if p in OPENAI_COMPAT:
        base, key_name, model_key, default = OPENAI_COMPAT[p]
        model = model or k.get(model_key) or default
        if images:
            msgs[last_user]["content"] = [{"type": "text", "text": msgs[last_user]["content"]}] + [
                {"type": "image_url", "image_url": {"url": f"data:{mt};base64,{b}"}} for mt, b in images
            ]
        body: dict = {"model": model, "messages": msgs}
        if p == "openai" and effort in ("low", "medium", "high") and re.match(r"(gpt-5|o\d)", model):
            body["reasoning_effort"] = effort
        j = _call("POST", f"{base}/chat/completions", headers={"Authorization": f"Bearer {srv.need(k, key_name)}"}, json=body).json()
        choice = (j.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        cites = j.get("citations") or [r["url"] for r in j.get("search_results") or [] if r.get("url")]
        return {"text": text, "citations": cites, "model": j.get("model", model), "provider": p, "usage": j.get("usage"),
                "finish": choice.get("finish_reason")}
    system = "\n\n".join(m["content"] for m in msgs if m["role"] == "system")
    convo = [m for m in msgs if m["role"] != "system"] or [{"role": "user", "content": system}]
    if p == "gemini":
        model = model or k.get("GEMINI_MODEL") or "gemini-2.5-flash"
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in convo]
        idx = max((i for i, m in enumerate(convo) if m["role"] == "user"), default=len(convo) - 1)
        contents[idx]["parts"] += [{"inline_data": {"mime_type": mt, "data": b}} for mt, b in images]
        body = {"contents": contents}
        if web_search:  # Google Search grounding; cited URLs come back in groundingMetadata
            body["tools"] = [{"google_search": {}}]
        if system and convo[0]["content"] != system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='-._')}:generateContent"
        j = _call("POST", url, headers={"x-goog-api-key": srv.need(k, "GEMINI_KEY")}, json=body).json()
        cand = (j.get("candidates") or [{}])[0]
        text = "".join(x.get("text", "") for x in (cand.get("content") or {}).get("parts", []))
        cites = [c["web"]["uri"] for c in (cand.get("groundingMetadata") or {}).get("groundingChunks", []) if c.get("web", {}).get("uri")]
        return {"text": text, "citations": cites, "model": j.get("modelVersion", model), "provider": p, "usage": j.get("usageMetadata"),
                "finish": cand.get("finishReason") or ((j.get("promptFeedback") or {}).get("blockReason"))}
    if p == "claude":
        model = model or k.get("ANTHROPIC_MODEL") or "claude-sonnet-5-5"
        merged: list[dict] = []
        for m in convo:  # the Messages API needs alternating turns starting with the user
            if merged and merged[-1]["role"] == m["role"]:
                merged[-1]["content"] += "\n\n" + m["content"]
            else:
                merged.append(dict(m))
        if merged[0]["role"] != "user":
            merged.insert(0, {"role": "user", "content": "Continue."})
        if images:
            idx = max(i for i, m in enumerate(merged) if m["role"] == "user")
            merged[idx]["content"] = [{"type": "image", "source": {"type": "base64", "media_type": mt, "data": b}} for mt, b in images] + [
                {"type": "text", "text": merged[idx]["content"]}
            ]
        body = {"model": model, "max_tokens": max_tokens, "messages": merged}
        current = bool(CLAUDE_CURRENT.match(model))
        if system and convo[0]["content"] != system:
            # long system prompts repeat across calls of a task: cache them (reads bill ~0.1x; short ones would not cache anyway)
            body["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}] if len(system) >= 2000 else system
        if effort in ("low", "medium", "high") and current:
            body["output_config"] = {"effort": effort}
        if web_search:  # Anthropic server-side web search; cited URLs come back on the text blocks
            body["tools"] = [{"type": "web_search_20260318" if current else "web_search_20250305", "name": "web_search", "max_uses": 6}]
        j = _call(
            "POST",
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": _anthropic_key(k), "anthropic-version": "2023-06-01"},
            json=body,
        ).json()
        blocks = [b for b in j.get("content", []) if b.get("type") == "text"]
        text = "".join(b.get("text", "") for b in blocks)
        cites = list(dict.fromkeys(c["url"] for b in blocks for c in b.get("citations") or [] if c.get("url")))
        return {"text": text, "citations": cites, "model": j.get("model", model), "provider": p, "usage": j.get("usage"),
                "finish": j.get("stop_reason")}
    raise HTTPException(422, f"Unknown AI provider '{provider}'. Use one of: {', '.join(LLM_PROVIDERS)}")


def list_models(k: dict, provider: str) -> list[str]:
    p = ALIASES.get(provider.lower(), provider.lower())
    if p == "perplexity":
        srv.need(k, "PERPLEXITY_KEY")
        return PERPLEXITY_MODELS
    if p in OPENAI_COMPAT:
        base, key_name, _, _ = OPENAI_COMPAT[p]
        j = _call("GET", f"{base}/models", headers={"Authorization": f"Bearer {srv.need(k, key_name)}"}, timeout=30).json()
        return sorted(m["id"] for m in j.get("data", []) if m.get("id"))
    if p == "gemini":
        j = _call(
            "GET",
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"pageSize": 200},
            headers={"x-goog-api-key": srv.need(k, "GEMINI_KEY")},
            timeout=30,
        ).json()
        return sorted(
            m["name"].removeprefix("models/")
            for m in j.get("models", [])
            if "generateContent" in (m.get("supportedGenerationMethods") or [])
        )
    if p == "claude":
        j = _call(
            "GET",
            "https://api.anthropic.com/v1/models",
            params={"limit": 100},
            headers={"x-api-key": _anthropic_key(k), "anthropic-version": "2023-06-01"},
            timeout=30,
        ).json()
        return [m["id"] for m in j.get("data", []) if m.get("id")]
    if p == "heygen":
        _call("GET", "https://api.heygen.com/v2/voices", headers=_hg(k), timeout=30)
        return ["heygen"]
    raise HTTPException(422, f"No model list for '{provider}'")


def provider_test(k: dict, prov: str) -> dict | None:
    """Used by /api/keys/test for the AI providers it has no test for."""
    if ALIASES.get(prov, prov) not in (*LLM_PROVIDERS, "heygen"):
        return None
    models = list_models(k, prov)
    return {"ok": True, "model": "HeyGen connected" if prov == "heygen" else f"{len(models)} models available"}


@router.post("/api/llm")
def api_llm(req: Request, body: dict = Body(...)):
    k = srv.keys_for(req)
    task = str(body.get("task") or "chat")
    out = llm_complete(k, body.get("provider", ""), body.get("messages") or [], body.get("model"), body.get("effort"), body.get("images"),
                       task=task if re.fullmatch(r"[a-z_]{1,30}", task) else "chat",
                       cache=body.get("cache") is not False, fresh=bool(body.get("fresh")))
    if not out["gateway"]["cached"]:
        with _ws(_key(req)) as ws:
            _meter(ws, "ai_calls")
    return out


@router.get("/api/llm/usage")
def api_llm_usage(req: Request, days: int = 30):
    """AI spend for this workspace: calls, tokens, USD, cache hits and savings, guard flags; by day, task and model."""
    return llm_gateway.report(_key(req), days)


@router.get("/api/models")
def api_models(req: Request, provider: str):
    return {"provider": provider, "models": list_models(srv.keys_for(req), provider)}


@router.post("/api/ai-models/run")
def ai_models_run(req: Request, model: str = Body(...), prompt: str = Body(...), system: str = Body("")):
    """The prompt-studio model picker: claude-* ids, openai, gemini, or a custom OpenAI-compatible endpoint."""
    k = srv.keys_for(req)
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    if model.startswith("claude-") and model != "claude-live":
        out = llm_complete(k, "claude", msgs, model, task="studio")
    elif model in ("openai", "gemini"):
        out = llm_complete(k, model, msgs, task="studio")
    elif model == "custom":
        base = srv.need(k, "CUSTOM_AI_URL").rstrip("/")
        if not base.startswith("https://") and not re.match(r"http://(127\.0\.0\.1|localhost)(:\d+)?(/|$)", base):
            raise HTTPException(422, "CUSTOM_AI_URL must be https (or a localhost model server)")
        headers = {"Authorization": f"Bearer {k['CUSTOM_AI_KEY']}"} if k.get("CUSTOM_AI_KEY") else {}
        j = _call(
            "POST", f"{base}/chat/completions", headers=headers, json={"model": k.get("CUSTOM_AI_MODEL", "default"), "messages": msgs}
        ).json()
        out = {
            "text": (((j.get("choices") or [{}])[0]).get("message") or {}).get("content", ""),
            "model": j.get("model", "custom"),
            "provider": "custom",
        }
    else:
        raise HTTPException(422, f"Model '{model}' runs in the browser, not on the backend")
    with _ws(_key(req)) as ws:
        _meter(ws, "ai_calls")
    return out


IMAGE_SIZES = ("1024x1024", "1536x1024", "1024x1536", "auto")


@router.post("/api/image")
def api_image(
    req: Request, prompt: str = Body(...), size: str = Body("1024x1024"), quality: str = Body("medium"), image: str | None = Body(None)
):
    if size not in IMAGE_SIZES or quality not in ("low", "medium", "high", "auto"):
        raise HTTPException(422, f"size must be one of {IMAGE_SIZES}; quality low|medium|high|auto")
    if not prompt.strip() or len(prompt) > 32_000:
        raise HTTPException(422, "Write a prompt (max 32,000 characters)")
    k = srv.keys_for(req)
    auth = {"Authorization": f"Bearer {srv.need(k, 'OPENAI_KEY')}"}
    fields = {"model": k.get("OPENAI_IMAGE_MODEL") or "gpt-image-1", "prompt": prompt, "size": size, "quality": quality}
    if image:
        mt, b64 = _data_url(image)
        files = {"image": (f"input.{mt.split('/')[-1]}", base64.b64decode(b64), mt)}
        j = _call("POST", "https://api.openai.com/v1/images/edits", headers=auth, data=fields, files=files, timeout=300).json()
    else:
        j = _call("POST", "https://api.openai.com/v1/images/generations", headers=auth, json=fields, timeout=300).json()
    item = (j.get("data") or [{}])[0]
    b64 = item.get("b64_json")
    if not b64 and item.get("url"):
        b64 = base64.b64encode(_call("GET", item["url"], timeout=120).content).decode()
    if not b64:
        raise HTTPException(502, "The image API returned no image")
    with _ws(_key(req)) as ws:
        _meter(ws, "images")
    return {"b64": b64, "model": fields["model"], "revised_prompt": item.get("revised_prompt")}


def _chunks(text: str, size: int = 3800) -> list[str]:
    out, cur = [], ""
    for part in re.split(r"(?<=[.!?।])\s+", text):
        while len(part) > size:
            out.append(part[:size])
            part = part[size:]
        if len(cur) + len(part) + 1 > size and cur:
            out.append(cur)
            cur = part
        else:
            cur = f"{cur} {part}".strip()
    return out + ([cur] if cur else [])


@router.post("/api/tts")
def api_tts(req: Request, text: str = Body(...), voice: str = Body("alloy")):
    if not text.strip() or len(text) > 60_000:
        raise HTTPException(422, "Send 1–60,000 characters of text")
    if not re.fullmatch(r"[a-z]{2,20}", voice or ""):
        raise HTTPException(422, "Unknown voice")
    k = srv.keys_for(req)
    auth = {"Authorization": f"Bearer {srv.need(k, 'OPENAI_KEY')}"}
    model = k.get("OPENAI_TTS_MODEL") or "gpt-4o-mini-tts"
    audio = b"".join(
        _call(
            "POST",
            "https://api.openai.com/v1/audio/speech",
            headers=auth,
            timeout=300,
            json={"model": model, "voice": voice, "input": c, "response_format": "mp3"},
        ).content
        for c in _chunks(text)
    )  # MP3 frames concatenate cleanly
    with _ws(_key(req)) as ws:
        _meter(ws, "tts_chars", len(text))
    return Response(audio, media_type="audio/mpeg", headers={"Content-Disposition": 'inline; filename="voice-over.mp3"'})


HEYGEN = "https://api.heygen.com"


def _hg(k: dict) -> dict:
    return {"X-Api-Key": srv.need(k, "HEYGEN_KEY"), "Accept": "application/json"}


@router.get("/api/avatar/list")
def avatar_list(req: Request):
    h = _hg(srv.keys_for(req))
    a = _call("GET", f"{HEYGEN}/v2/avatars", headers=h, timeout=60).json().get("data") or {}
    v = _call("GET", f"{HEYGEN}/v2/voices", headers=h, timeout=60).json().get("data") or {}
    return {
        "avatars": [
            {
                "avatar_id": x.get("avatar_id"),
                "avatar_name": x.get("avatar_name"),
                "name": x.get("avatar_name"),
                "gender": x.get("gender"),
                "preview_image_url": x.get("preview_image_url"),
            }
            for x in a.get("avatars", [])
        ],
        "voices": [
            {"voice_id": x.get("voice_id"), "name": x.get("name"), "language": x.get("language"), "gender": x.get("gender")}
            for x in v.get("voices", [])
        ],
    }


@router.post("/api/avatar")
def avatar_make(
    req: Request,
    avatar_id: str = Body(...),
    voice_id: str = Body(...),
    script: str = Body(...),
    width: int = Body(720),
    height: int = Body(1280),
    bg: str = Body("#ffffff"),
):
    if not script.strip() or len(script) > 5000:
        raise HTTPException(422, "The script must be 1–5,000 characters")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", bg or ""):
        bg = "#ffffff"
    w, h = (max(128, min(3840, int(v))) // 2 * 2 for v in (width, height))
    body = {
        "video_inputs": [
            {
                "character": {"type": "avatar", "avatar_id": avatar_id, "avatar_style": "normal"},
                "voice": {"type": "text", "input_text": script, "voice_id": voice_id},
                "background": {"type": "color", "value": bg},
            }
        ],
        "dimension": {"width": w, "height": h},
    }
    j = _call("POST", f"{HEYGEN}/v2/video/generate", headers=_hg(srv.keys_for(req)), json=body, timeout=60).json()
    vid = (j.get("data") or {}).get("video_id")
    if not vid:
        raise HTTPException(502, f"HeyGen did not start the video: {j.get('error') or j}")
    with _ws(_key(req)) as ws:
        _meter(ws, "avatar_videos")
    return {"video_id": vid}


def _hg_status(k: dict, vid: str) -> dict:
    d = _call("GET", f"{HEYGEN}/v1/video_status.get", params={"video_id": vid}, headers=_hg(k), timeout=30).json().get("data") or {}
    err = d.get("error")
    return {
        "status": d.get("status", "unknown"),
        "video_url": d.get("video_url"),
        "thumbnail_url": d.get("thumbnail_url"),
        "duration": d.get("duration"),
        "error": (err.get("message") or err.get("detail") or str(err)) if isinstance(err, dict) else err,
    }


@router.get("/api/avatar/status")
def avatar_status(req: Request, id: str):
    return _hg_status(srv.keys_for(req), id)


@router.get("/api/avatar/file")
def avatar_file(req: Request, id: str):
    st = _hg_status(srv.keys_for(req), id)
    if st["status"] != "completed" or not st["video_url"]:
        raise HTTPException(409, f"The video is not ready yet ({st['status']})")
    r = _call("GET", st["video_url"], timeout=300, follow_redirects=True)
    if len(r.content) > 500_000_000:
        raise HTTPException(413, "Video is larger than 500 MB; download it from HeyGen")
    return Response(r.content, media_type="video/mp4", headers={"Content-Disposition": f'attachment; filename="avatar-{id[:12]}.mp4"'})


# ================================================================ 2. WordPress JSON-LD publishing (snapshot + rollback)

_SCHEMA_BLOCK = re.compile(
    r'\n?<!-- wp:html --><script type="application/ld\+json" data-(?:papermark|genranq)="schema">.*?</script><!-- /wp:html -->', re.S
)


def _wp_find(base: str, auth: tuple, url: str) -> tuple[str, dict]:
    path = urlsplit(url).path.rstrip("/")
    slug = path.rsplit("/", 1)[-1]
    if not slug:  # homepage: the static front page
        s = _call("GET", f"{base}/wp-json/wp/v2/settings", auth=auth, timeout=30).json()
        if s.get("show_on_front") != "page" or not s.get("page_on_front"):
            raise HTTPException(422, "The homepage is not a WordPress page (set a static front page, or publish on a page URL)")
        return "pages", _call(
            "GET", f"{base}/wp-json/wp/v2/pages/{s['page_on_front']}", auth=auth, params={"context": "edit"}, timeout=30
        ).json()
    for rt in ("pages", "posts"):
        items = _call(
            "GET",
            f"{base}/wp-json/wp/v2/{rt}",
            auth=auth,
            timeout=30,
            params={"slug": slug, "context": "edit", "status": "publish,draft,private,future"},
        ).json()
        for it in items if isinstance(items, list) else []:
            if urlsplit(it.get("link", "")).path.rstrip("/") == path or len(items) == 1:
                return rt, it
    raise HTTPException(404, f"No WordPress page or post found for {path or '/'}")


@router.post("/api/wp/schema")
def wp_schema(req: Request, url: str = Body(...), jsonld: dict | list | str = Body(...)):
    key = _key(req)
    if _sve_pauses(key).get("publishing"):
        raise HTTPException(409, "Publishing is paused by workspace governance")
    try:
        obj = json.loads(jsonld) if isinstance(jsonld, str) else jsonld
    except ValueError as e:
        raise HTTPException(422, f"JSON-LD is not valid JSON: {e}") from e
    if errors := sve_intel.validate_schema_graph(obj):
        raise HTTPException(422, "Schema check failed: " + "; ".join(errors[:8]))
    k = srv.keys_for(req)
    base = srv.wp_base(k)
    auth = (srv.need(k, "WP_USER"), srv.need(k, "WP_APP_PASSWORD"))
    host = lambda u: (urlsplit(u if "//" in u else "https://" + u).hostname or "").removeprefix("www.")  # noqa: E731
    if host(url) != host(base):
        raise HTTPException(422, f"{url} is not on the connected WordPress site ({base})")
    rt, item = _wp_find(base, auth, url)
    raw = (item.get("content") or {}).get("raw")
    if raw is None:
        raise HTTPException(403, "The WordPress user cannot edit this content (needs edit rights and context=edit)")
    payload = json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
    block = f'<!-- wp:html --><script type="application/ld+json" data-papermark="schema">{payload}</script><!-- /wp:html -->'
    endpoint = f"{base}/wp-json/wp/v2/{rt}/{item['id']}"
    _call("POST", endpoint, auth=auth, json={"content": _SCHEMA_BLOCK.sub("", raw).rstrip() + "\n" + block}, timeout=60)
    after = _call("GET", endpoint, auth=auth, params={"context": "edit"}, timeout=30).json()
    verified = block in ((after.get("content") or {}).get("raw") or "")
    types = sorted({str(n.get("@type")) for n in sve_intel.schema_nodes(obj)})
    snap = {
        "id": "WPS-" + secrets.token_hex(4),
        "at": _now(),
        "resource_type": rt,
        "resource_id": item["id"],
        "canary": False,
        "before": {"content": raw},
        "patch": {"schema_types": types},
        "verified": verified,
        "rolled_back_at": None,
        "link": after.get("link") or item.get("link", ""),
    }
    with sve_routes._LOCK:
        state = sve_routes._load_state()
        ws = sve_routes._ws(state, key)
        ws["wp_snapshots"].insert(0, snap)
        ws["wp_snapshots"] = ws["wp_snapshots"][:100]
        sve_routes._append_audit(ws, "wp.schema_published", detail={"snapshot": snap["id"], "url": url, "types": types})
        sve_routes._save_state(state)
    if not verified:
        raise HTTPException(
            502,
            f"WordPress saved the page but the schema block was not in the read-back (snapshot {snap['id']}). "
            "Your WordPress role may strip <script>; use an administrator application password.",
        )
    return {"ok": True, "snapshot": snap["id"], "resource": f"{rt}/{item['id']}", "types": types, "link": snap["link"]}


# ================================================================ 3. Server-side site audit on ASV's rules engine


def _fetcher() -> Fetcher:
    return Fetcher(UA)


def _domain(u: str) -> str:
    return (urlsplit(u).hostname or "").lower().removeprefix("www.")


def crawl_site(
    start: str, *, max_pages: int = 50, max_depth: int = 6, delay: float = 1.0, progress=lambda n: None, sleep=time.sleep
) -> tuple[sve_rules.CrawlData, dict]:
    """Polite crawl (robots.txt, crawl-delay, scope, SSRF-safe fetcher) into the rules engine's CrawlData."""
    sp = urlsplit(start)
    origin = f"{sp.scheme}://{sp.netloc}"
    hosts = sve_crawler.scope_hosts(sp.hostname or "")
    in_scope = lambda u: urlsplit(u).hostname in hosts  # noqa: E731
    raw = _fetcher()
    f = PoliteFetcher(raw, allowed=in_scope, delay=delay, sleep=sleep)  # paces every request, robots and sitemaps included
    try:
        rb, rec = sve_crawler.load_robots(f, origin)
        wait = max(delay, min(rb.crawl_delay(ROBOTS_TOKEN) or 0, 10))
        f.set_delay(wait)
        sitemaps = (
            sve_crawler.discover_sitemaps(f, origin, rb, in_scope)
            if rb.mode != "disallow_all"
            else {"source": "skipped: robots.txt unreachable", "sitemaps": [], "invalid": [], "urls": {}}
        )
        stats: dict = {"effective_delay_s": wait}
        if sp.scheme == "https" and rb.can_fetch(ROBOTS_TOKEN, "/"):
            hr = f.get(f"http://{sp.netloc}/", body_for=lambda _: False)
            stats["https_redirect"] = {
                "url": f"http://{sp.netloc}/",
                "status": hr.status,
                "location": hr.location,
                "error": hr.error,
                "fetched_at": _now(),
            }
        llms = f"{origin}/llms.txt"
        if rb.can_fetch(ROBOTS_TOKEN, llms):
            lr = f.get(llms, max_bytes=500_000)
            text = lr.body.decode("utf-8", errors="replace") if lr.status == 200 and "html" not in lr.content_type else ""
            from sve.aeo import validate_llms_txt

            stats["llms_txt"] = {
                "url": llms,
                "status": lr.status,
                "content_type": lr.content_type,
                "error": lr.error,
                "fetched_at": _now(),
                "check": validate_llms_txt(text) if text else None,
            }
        probe = f"{origin}/{sve_crawler.NOT_FOUND_PROBE_PATH}{secrets.token_hex(6)}/"
        if rb.can_fetch(ROBOTS_TOKEN, probe):
            nf = f.get(probe, body_for=lambda _: False)
            stats["not_found_probe"] = {"url": probe, "status": nf.status, "location": nf.location, "error": nf.error, "fetched_at": _now()}

        pages: dict[str, sve_rules.PageView] = {}
        queued: set[str] = set()
        link_q: deque = deque()
        sitemap_q: deque = deque()

        def push(u, depth, q):
            if u and u not in queued and in_scope(u):
                queued.add(u)
                q.append((u, depth))

        push(start, 0, link_q)
        for u in list(sitemaps.get("urls", {}))[:5000]:
            push(u, None, sitemap_q)
        failures = skipped = 0
        stopped = None
        while (link_q or sitemap_q) and len(pages) < max_pages:
            url, depth = (link_q or sitemap_q).popleft()
            if depth is not None and depth > max_depth:
                skipped += 1
                continue
            if not rb.can_fetch(ROBOTS_TOKEN, url):
                pages[url] = sve_rules.PageView(url, "blocked_robots", None, None, depth, {}, _now())
                continue
            r = sve_crawler.fetch_with_retry(f, url, sleep)
            state = ("blocked_unsafe" if r.blocked else "failed") if r.error else "fetched"
            location = normalize_url(r.location, url) if r.status and 300 <= r.status < 400 and r.location else None
            push(location, depth, link_q)
            data: dict = {}
            if r.status == 200 and r.is_html and r.body:
                data = sve_parse.extract(r.body, url, r.headers, r.charset)
                data["truncated"], data["elapsed_ms"] = r.truncated, r.elapsed_ms
                for link in data.get("links", []):
                    push(link["url"], None if depth is None else depth + 1, link_q)
            pages[url] = sve_rules.PageView(url, state, r.status, location, depth, data, _now())
            failures = failures + 1 if (r.error and not r.blocked) or (r.status or 0) >= 500 else 0
            progress(len(pages))
            if failures >= sve_crawler.CIRCUIT_BREAKER_FAILURES:
                stopped = f"circuit breaker: {failures} consecutive failures"
                break
        stats.update(
            not_crawled=len(link_q) + len(sitemap_q),
            limit_reached=len(pages) >= max_pages and bool(link_q or sitemap_q),
            skipped_depth=skipped,
            stopped_reason=stopped,
        )
        sitemaps = {k: v for k, v in sitemaps.items() if k != "urls"} | {
            "url_count": len(sitemaps.get("urls", {})),
            "urls": list(sitemaps.get("urls", {}))[:5000],
        }
        cd = sve_rules.CrawlData(
            start_url=start,
            pages=pages,
            sitemap_urls=set(sitemaps["urls"]),
            robots=rb,
            robots_record=rec,
            https_redirect=stats.get("https_redirect"),
            token=ROBOTS_TOKEN.lower(),
            stats=stats,
        )
        return cd, sitemaps
    finally:
        raw.close()


def _h1(data: dict) -> str:
    h = data.get("h1")
    return (h[0] if h else "") if isinstance(h, list) else (h or "")


def _page_row(p: sve_rules.PageView, cd: sve_rules.CrawlData) -> dict:
    d = p.data
    why = (
        "noindex"
        if d.get("noindex")
        else "canonicalised"
        if p.canonical not in (None, p.url)
        else "blocked by robots.txt"
        if p.fetch_state == "blocked_robots"
        else ""
        if p.status == 200
        else f"status {p.status}"
    )
    return {
        "url": p.url,
        "state": p.fetch_state,
        "status": p.status,
        "location": p.location,
        "depth": cd.depth.get(p.url, p.depth),
        "title": d.get("title"),
        "description": d.get("description"),
        "h1": _h1(d),
        "canonical": p.canonical,
        "noindex": bool(d.get("noindex")),
        "indexable": p.indexable,
        "indexability": why,
        "word_count": d.get("word_count"),
        "inlinks": len(cd.inlinks.get(p.url, [])),
        "elapsed_ms": d.get("elapsed_ms"),
        "links": [x["url"] for x in d.get("links", [])][:150],
    }


def _diff(prev: dict | None, cur: dict) -> dict | None:
    if not prev:
        return None
    a, b = prev, cur
    both = sorted(set(a) & set(b))
    ch = {
        "new": sorted(set(b) - set(a)),
        "removed": sorted(set(a) - set(b)),
        "status_changed": [{"url": u, "from": a[u][1], "to": b[u][1]} for u in both if a[u][1] != b[u][1]],
        "title_changed": [{"url": u, "from": a[u][2], "to": b[u][2]} for u in both if a[u][2] != b[u][2]],
        "newly_noindex": [u for u in both if b[u][3] and not a[u][3]],
        "newly_blocked": [u for u in both if b[u][0].startswith("blocked_") and not a[u][0].startswith("blocked_")],
        "canonical_changed": [{"url": u, "from": a[u][4], "to": b[u][4]} for u in both if a[u][4] != b[u][4]],
    }
    out = {k: v[:300] for k, v in ch.items()}
    out["counts"] = {k: len(v) for k, v in ch.items()}
    out["note"] = "'removed' means not recorded in this run; with a page limit it may simply not have been reached."
    return out


def _apply_findings(site: dict, hits, cd, errors: dict, run_id: str) -> dict:
    existing = site.setdefault("findings", {})
    seen, new, regressed, resolved = set(), 0, 0, 0
    for r, h in hits:
        fp = sve_findings.fingerprint(r.id, h.target)
        if fp in seen:
            continue
        seen.add(fp)
        sev, conf = h.severity or r.severity, h.confidence or r.confidence
        prio, expl = sve_findings.score(r, h, cd, sev, conf)
        fields = dict(
            rule_id=r.id,
            rule_version=r.version,
            category=r.category,
            severity=sev,
            confidence=conf,
            title=r.title,
            target=h.target,
            affected_urls=h.affected[:300],
            affected_count=len(h.affected),
            evidence=h.evidence[:40],
            observation=h.observation,
            recommendation=r.recommendation,
            validation_method=r.validation,
            false_positives=r.false_positives,
            fix_risk=r.fix_risk,
            effort=r.effort,
            priority=prio,
            score_explanation=expl,
            last_seen_run=run_id,
            last_seen_at=_now(),
        )
        f = existing.get(fp)
        if f is None:
            existing[fp] = {
                "fingerprint": fp,
                "status": "open",
                "status_reason": "",
                "first_seen_run": run_id,
                "first_seen_at": _now(),
                "occurrences": 1,
                "regressions": 0,
                "history": [],
                **fields,
            }
            new += 1
        else:
            f.update(fields)
            f["occurrences"] += 1
            if f["status"] == "resolved":
                f.update(status="open", status_reason="Regressed: detected again after verified resolution")
                f["regressions"] += 1
                f["history"].append({"at": _now(), "status": "open", "reason": "regressed", "run": run_id})
                regressed += 1
    for fp, f in existing.items():
        if fp in seen or f["status"] not in sve_findings.OPEN_STATES or f["rule_id"] not in sve_rules.RULES or f["rule_id"] in errors:
            continue
        probe = SimpleNamespace(rule_id=f["rule_id"], affected_urls=f["affected_urls"], evidence=f["evidence"], category=f["category"])
        if sve_findings.resolution_observed(probe, cd):
            f.update(
                status="resolved", status_reason="Not detected after rechecking all affected URLs and evidence sources", resolved_run=run_id
            )
            f["history"].append({"at": _now(), "status": "resolved", "reason": "verified by re-audit", "run": run_id})
            resolved += 1
    return {"new": new, "resolved": resolved, "regressed": regressed, "detected": len(seen)}


def execute_audit(key: str, run_id: str) -> dict:
    """Crawl, run rules, store findings/scorecard/diff, then fire alerts. Runs in a thread or inline."""
    run = next((s["runs"][run_id] for s in _read(key)["sites"].values() if run_id in s["runs"]), None)
    if run is None:
        raise HTTPException(404, "Audit run not found")
    domain, cfg = run["domain"], run["config"]
    live = _LIVE.setdefault(run_id, {"domain": domain, "pages": 0})
    try:
        cd, sitemaps = crawl_site(
            run["start_url"],
            max_pages=cfg["max_pages"],
            max_depth=cfg["max_depth"],
            delay=cfg["delay"],
            progress=lambda n: live.update(pages=n),
        )
        hits, errors = sve_rules.run_rules(cd)
        card = sve_findings.scorecard(cd, hits, SimpleNamespace(stats=cd.stats))
        snapshot = {
            u: [p.fetch_state, p.status, p.data.get("title"), bool(p.data.get("noindex")), p.canonical] for u, p in cd.pages.items()
        }
        with _ws(key) as ws:
            site = ws["sites"][domain]
            summary = _apply_findings(site, hits, cd, errors, run_id)
            r = site["runs"][run_id]
            r.update(
                state="partial" if cd.stats.get("stopped_reason") else "completed",
                finished_at=_now(),
                pages=len(cd.pages),
                scorecard=card,
                ai_content=sve_ai.site(cd.pages.values()),
                rules_version=sve_rules.RULESET_VERSION,
                stats={
                    **cd.stats,
                    "findings": summary,
                    "rule_errors": errors,
                    "sitemaps": {k: v for k, v in sitemaps.items() if k != "urls"},
                    "robots": {k: v for k, v in cd.robots_record.items() if k != "body"},
                    "diff": _diff(site.get("last_snapshot"), snapshot),
                },
            )
            if r.get("retain_report"):
                r["report_findings"] = [f for f in site["findings"].values() if f["last_seen_run"] == run_id]
                r["report_pages"] = [u for u, p in cd.pages.items() if p.status == 200]
            site["last_snapshot"] = snapshot
            site["pages"] = [_page_row(p, cd) for p in cd.pages.values()]
            site["last_run"] = run_id
            _meter(ws, "audits")
            _meter(ws, "audit_pages", len(cd.pages))
            fired = _evaluate_alerts(ws, domain=domain, run=r)
        _deliver_alerts(key, fired)
        return r
    except Exception as e:
        log.exception("audit %s failed", run_id)
        with _ws(key) as ws:
            r = ws["sites"][domain]["runs"][run_id]
            r.update(state="failed", finished_at=_now(), error=str(getattr(e, "detail", e))[:500])
            fired = _evaluate_alerts(ws, domain=domain, run=r)
        _deliver_alerts(key, fired)
        return r
    finally:
        _LIVE.pop(run_id, None)


def start_audit(key: str, url: str, *, max_pages: int = 50, max_depth: int = 6, wait: bool = False, retain_report: bool = False) -> dict:
    start = normalize_url(url if "//" in url else f"https://{url}")
    if not start or urlsplit(start).scheme not in ("http", "https"):
        raise HTTPException(422, "Enter a website URL like https://example.com/")
    if _sve_pauses(key).get("crawls"):
        raise HTTPException(409, "Website audits are paused by workspace governance")
    domain = _domain(start)
    run_id = _id("RUN")
    with _ws(key) as ws:
        site = ws["sites"].setdefault(domain, {"domain": domain, "start_url": start, "created_at": _now(), "runs": {}, "findings": {}})
        if any(r["state"] == "running" and r["id"] in _LIVE for r in site["runs"].values()):
            raise HTTPException(409, f"An audit of {domain} is already running")
        site["start_url"] = start
        site["runs"][run_id] = {
            "id": run_id,
            "domain": domain,
            "start_url": start,
            "state": "running",
            "created_at": _now(),
            "config": {"max_pages": max(1, min(int(max_pages), 500)), "max_depth": max(0, min(int(max_depth), 20)), "delay": AUDIT_DELAY_S},
        }
        if retain_report:
            site["runs"][run_id]["retain_report"] = True
        for old in sorted(site["runs"].values(), key=lambda r: r["created_at"])[:-20]:  # keep the last 20 runs
            site["runs"].pop(old["id"], None)
    _LIVE[run_id] = {"domain": domain, "pages": 0}
    if wait:
        return execute_audit(key, run_id)
    threading.Thread(target=execute_audit, args=(key, run_id), daemon=True, name=f"audit-{run_id}").start()
    return {"id": run_id, "domain": domain, "state": "running"}


def _run_view(run: dict) -> dict:
    out = dict(run)
    if run["state"] == "running":
        if run["id"] in _LIVE:
            out["progress"] = _LIVE[run["id"]]
        else:
            out["state"] = "interrupted"  # the server restarted mid-run
    return out


def _site(ws: dict, domain: str) -> dict:
    site = ws["sites"].get(_domain(domain if "//" in domain else f"https://{domain}"))
    if not site:
        raise HTTPException(404, f"No audits for {domain} yet")
    return site


@router.post("/api/audit/run")
def audit_run(req: Request, url: str = Body(...), max_pages: int = Body(50), max_depth: int = Body(6), wait: bool = Body(False)):
    return start_audit(_key(req), url, max_pages=max_pages, max_depth=max_depth, wait=wait)


@router.get("/api/audit/sites")
def audit_sites(req: Request):
    ws = _read(_key(req))
    out = []
    for d, s in ws["sites"].items():
        runs = sorted(s["runs"].values(), key=lambda r: r["created_at"])
        done = [r for r in runs if r["state"] in ("completed", "partial")]
        sev = Counter(f["severity"] for f in s["findings"].values() if f["status"] in sve_findings.OPEN_STATES)
        out.append(
            {
                "domain": d,
                "start_url": s["start_url"],
                "runs": len(runs),
                "latest": _run_view(runs[-1]) if runs else None,
                "health": ((done[-1].get("scorecard") or {}).get("technical_health") or {}).get("value") if done else None,
                "trend": [[r["created_at"][:10], (r["scorecard"]["technical_health"] or {}).get("value")] for r in done],
                "open": {s_: sev.get(s_, 0) for s_ in sve_rules.SEVERITIES},
                "verifying": sum(1 for f in s["findings"].values() if f["status"] == "in_progress"),
            }
        )
    return {"sites": sorted(out, key=lambda x: x["domain"])}


@router.delete("/api/audit/sites/{domain}")
def audit_site_delete(req: Request, domain: str):
    with _ws(_key(req)) as ws:
        if ws["sites"].pop(domain.lower().removeprefix("www."), None) is None:
            raise HTTPException(404, "Site not found")
    return {"ok": True}


@router.get("/api/audit/runs")
def audit_runs(req: Request, domain: str):
    site = _site(_read(_key(req)), domain)
    return {
        "runs": [
            {k: v for k, v in _run_view(r).items() if k != "scorecard"}
            | {"health": ((r.get("scorecard") or {}).get("technical_health") or {}).get("value")}
            for r in sorted(site["runs"].values(), key=lambda r: r["created_at"], reverse=True)
        ]
    }


@router.get("/api/audit/runs/{run_id}")
def audit_run_get(req: Request, run_id: str):
    for site in _read(_key(req))["sites"].values():
        if run_id in site["runs"]:
            return _run_view(site["runs"][run_id])
    raise HTTPException(404, "Audit run not found")


@router.get("/api/audit/findings")
def audit_findings(req: Request, domain: str, status: str = "open", severity: str = "", category: str = "", limit: int = 500, q: str = ""):
    site = _site(_read(_key(req)), domain)
    want = set(sve_findings.OPEN_STATES) if status == "open" else None if status in ("", "all") else {status}
    query = q.strip().casefold()[:200]
    rows = [
        f
        for f in site["findings"].values()
        if (want is None or f["status"] in want)
        and (not severity or f["severity"] == severity)
        and (not category or f["category"] == category)
        and (not query or any(query in value.casefold() for value in (
            f["title"], f["rule_id"], f.get("observation") or "", *f.get("affected_urls", [])
        )))
    ]
    rows.sort(key=lambda f: (-f["priority"], f["rule_id"]))
    counts = Counter(f["status"] for f in site["findings"].values())
    return {
        "domain": site["domain"],
        "findings": rows[: max(1, min(limit, 2000))],
        "total": len(rows),
        "by_status": dict(counts),
        "priority_note": sve_findings.PRIORITY_NOTE,
    }


@router.post("/api/audit/findings/{fp}/triage")
def audit_triage(req: Request, fp: str, domain: str = Body(...), status: str = Body(...), reason: str = Body("")):
    if status not in sve_findings.TRIAGE_STATES:
        raise HTTPException(422, f"status must be one of {sve_findings.TRIAGE_STATES}")
    if status in ("accepted_risk", "false_positive") and len(reason.strip()) < 5:
        raise HTTPException(422, "Give a reason (5+ characters) when accepting risk or marking a false positive")
    key = _key(req)
    with _ws(key) as ws:
        f = _site(ws, domain)["findings"].get(fp)
        if not f:
            raise HTTPException(404, "Finding not found")
        f.update(status=status, status_reason=reason[:500])
        f["history"].append({"at": _now(), "status": status, "reason": reason[:500]})
        out = dict(f)
    _sve_audit(key, "finding.triaged", {"finding": fp, "rule": out["rule_id"], "status": status})
    return out


@router.post("/api/audit/findings/{fp}/verify")
def audit_verify(req: Request, fp: str, domain: str = Body(..., embed=True)):
    """Fix verification: mark in progress, then re-audit. The finding resolves only when every affected URL passes."""
    key = _key(req)
    with _ws(key) as ws:
        site = _site(ws, domain)
        f = site["findings"].get(fp)
        if not f:
            raise HTTPException(404, "Finding not found")
        if f["status"] == "open":
            f.update(status="in_progress", status_reason="Fix submitted; waiting for re-audit")
            f["history"].append({"at": _now(), "status": "in_progress", "reason": "verify fix requested"})
        start, last = site["start_url"], site["runs"].get(site.get("last_run") or "", {}).get("config", {})
    run = start_audit(key, start, max_pages=last.get("max_pages", 50), max_depth=last.get("max_depth", 6))
    return {"finding": fp, "run": run}


@router.get("/api/audit/rules")
def audit_rules():
    return {"version": sve_rules.RULESET_VERSION, "rules": [{k: v for k, v in r.items()} for r in sve_rules.catalogue()]}


def _cell(v):
    """A CSV cell. Text from crawled pages (titles, descriptions) that starts like a formula gets a leading ', so a
    spreadsheet shows it instead of running it (=HYPERLINK(... can send the neighbouring cells to another site)."""
    v = json.dumps(v) if isinstance(v, list | dict) else v
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _csv(rows: list[dict], cols: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({c: _cell(v) for c, v in r.items()})
    return buf.getvalue()


@router.get("/api/audit/export.csv")
def audit_export(req: Request, domain: str, kind: str = "findings"):
    site = _site(_read(_key(req)), domain)
    if kind == "pages":
        body = _csv(
            site.get("pages", []),
            ["url", "state", "status", "indexability", "title", "description", "h1", "canonical", "word_count", "depth", "inlinks"],
        )
    else:
        body = _csv(
            sorted(site["findings"].values(), key=lambda f: -f["priority"]),
            [
                "rule_id",
                "severity",
                "status",
                "priority",
                "category",
                "title",
                "target",
                "affected_count",
                "observation",
                "recommendation",
                "validation_method",
                "first_seen_at",
                "last_seen_at",
                "regressions",
            ],
        )
    return Response(body, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{site["domain"]}-{kind}.csv"'})


# ================================================================ 4. Screaming Frog (licensed CLI) with a built-in fallback

SF_PATHS = (
    r"C:\Program Files (x86)\Screaming Frog SEO Spider\ScreamingFrogSEOSpiderCli.exe",
    r"C:\Program Files\Screaming Frog SEO Spider\ScreamingFrogSEOSpiderCli.exe",
    "/usr/bin/screamingfrogseospider",
    "/Applications/Screaming Frog SEO Spider.app/Contents/MacOS/ScreamingFrogSEOSpiderLauncher",
)


SF_TABS = (
    "Internal:All",
    "Response Codes:Client Error (4xx)",
    "Response Codes:Server Error (5xx)",
    "Page Titles:Missing",
    "Meta Description:Missing",
    "H1:Missing",
    "Canonicals:Missing",
)


def _sf_cli(k: dict) -> str | None:
    # the binary to run comes from the server's own settings only: a workspace key here would let any login run any file
    for c in (srv.env_keys().get("SF_CLI_PATH"), shutil.which("ScreamingFrogSEOSpiderCli"), shutil.which("screamingfrogseospider"), *SF_PATHS):
        if c and Path(c).is_file():
            return c
    return None


def sf_files_from_site(site: dict) -> dict[str, str]:
    """Screaming Frog-shaped CSV exports from the built-in audit, so the app's import detects them."""
    internal = [
        {
            "Address": p["url"],
            "Status Code": p["status"],
            "Status": p["state"],
            "Indexability": "Indexable" if p["indexable"] else "Non-Indexable",
            "Indexability Status": p["indexability"],
            "Title 1": p["title"],
            "Title 1 Length": len(p["title"] or ""),
            "Meta Description 1": p["description"],
            "H1-1": p["h1"],
            "Canonical Link Element 1": p["canonical"],
            "Word Count": p["word_count"],
            "Crawl Depth": p["depth"],
            "Inlinks": p["inlinks"],
            "Response Time": p["elapsed_ms"],
        }
        for p in site.get("pages", [])
    ]
    total = max(1, len(site.get("pages", [])))
    issues = [
        {
            "Issue Name": f["title"],
            "Issue Type": "Issue" if f["severity"] in ("critical", "high") else "Warning" if f["severity"] == "medium" else "Opportunity",
            "Issue Priority": {"critical": "High", "high": "High", "medium": "Medium"}.get(f["severity"], "Low"),
            "URLs": f["affected_count"],
            "% of Total": round(100 * f["affected_count"] / total, 1),
            "Description": f["observation"],
            "How To Fix": f["recommendation"],
        }
        for f in sorted(site["findings"].values(), key=lambda f: -f["priority"])
        if f["status"] in sve_findings.OPEN_STATES
    ]
    return {
        "internal_all.csv": _csv(internal, list(internal[0]) if internal else ["Address"]),
        "issues_overview.csv": _csv(
            issues, ["Issue Name", "Issue Type", "Issue Priority", "URLs", "% of Total", "Description", "How To Fix"]
        ),
    }


@router.post("/api/sf/crawl")
def sf_crawl(
    req: Request, url: str = Body(..., embed=True), max_pages: int = Body(100, embed=True), engine: str = Body("auto", embed=True)
):
    u = normalize_url(url)
    if not u:
        raise HTTPException(422, "Invalid URL")
    k, key = srv.keys_for(req), _key(req)
    cli = _sf_cli(k) if engine != "builtin" else None
    if cli:
        parts = urlsplit(u)  # SF fetches by itself, outside the pinned fetcher: refuse internal addresses up front
        try:
            sve_net.resolve_public(parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80), sve_net.system_resolver)
        except (sve_net.UnsafeURL, OSError):
            raise HTTPException(400, "That address isn't a public website") from None
        with tempfile.TemporaryDirectory() as out:
            tabs = ",".join(SF_TABS)
            p = subprocess.run(  # noqa: S603  argv list: the server-configured binary and a normalised URL
                [cli, "--crawl", u, "--headless", "--output-folder", out, "--overwrite", "--export-tabs", tabs],
                capture_output=True,
                text=True,
                timeout=3600,
                check=False,
            )
            files = {f.name: f.read_text(encoding="utf-8", errors="replace") for f in Path(out).rglob("*.csv")}
        if not files:
            raise HTTPException(502, f"Screaming Frog exited {p.returncode} without exports: {(p.stderr or p.stdout)[-300:]}")
        return {"engine": "screaming_frog", "files": files}
    if engine == "screaming_frog":
        raise HTTPException(409, "Screaming Frog CLI is not installed on this server (set SF_CLI_PATH)")
    start_audit(key, u, max_pages=max(1, min(max_pages, 500)), wait=True)
    site = _site(_read(key), u)
    return {
        "engine": "builtin",
        "note": "Screaming Frog CLI was not found on this server; these exports come from the built-in auditor.",
        "files": sf_files_from_site(site),
    }


# ================================================================ 5. Content-QA tool proxies

QC_TOOLS = ("languagetool", "copyscape", "originalityai", "googlenaturallanguage", "copyleaks", "grammarly", "surferclearscope")
QC_UNAVAILABLE = {
    "grammarly": "Grammarly has no general public text-checking API; use the built-in checks or LanguageTool.",
    "surferclearscope": "Surfer and Clearscope do not offer a public content-score API for arbitrary text.",
    "copyleaks": "Copyleaks returns scan results only by webhook to a public HTTPS address; use Originality.ai or Copyscape here.",
}


def _qc_secret(k: dict, tool: str) -> str:
    return k.get(f"QC_{tool.upper()}_KEY", "")


def qc_check(k: dict, tool: str, text: str, language: str = "auto") -> dict:
    tool = re.sub(r"\W", "", tool.lower())
    if tool not in QC_TOOLS:
        raise HTTPException(404, f"Unknown QA tool '{tool}'")
    if tool in QC_UNAVAILABLE:
        raise HTTPException(409, QC_UNAVAILABLE[tool])
    text = text.strip()
    if not text or len(text) > 100_000:
        raise HTTPException(422, "Send 1–100,000 characters of text")
    if tool == "languagetool":
        cred = _qc_secret(k, tool)
        user, key = cred.split(":", 1) if ":" in cred else (k.get("LANGUAGETOOL_USER", ""), cred or k.get("LANGUAGETOOL_KEY", ""))
        url = "https://api.languagetoolplus.com/v2/check" if key else "https://api.languagetool.org/v2/check"
        data = {"text": text[: 20_000 if not key else 100_000], "language": language or "auto"} | (
            {"username": user, "apiKey": key} if key else {}
        )
        j = _call("POST", url, data=data, timeout=60).json()
        issues = [
            {
                "message": m.get("message"),
                "category": (m.get("rule") or {}).get("category", {}).get("name"),
                "context": (m.get("context") or {}).get("text"),
                "offset": m.get("offset"),
                "length": m.get("length"),
                "replacements": [r["value"] for r in m.get("replacements", [])[:3]],
            }
            for m in j.get("matches", [])
        ]
        return {
            "tool": "LanguageTool",
            "check": "grammar",
            "issues": issues,
            "count": len(issues),
            "language": (j.get("language") or {}).get("name"),
            "plan": "premium" if key else "free public API (20k chars)",
        }
    if tool == "copyscape":
        cred = _qc_secret(k, tool)
        if ":" not in cred:
            raise HTTPException(400, "QC_COPYSCAPE_KEY is not set — save it as username:apikey")
        user, key = cred.split(":", 1)
        r = _call("POST", "https://www.copyscape.com/api/", data={"u": user, "k": key, "o": "csearch", "e": "UTF-8", "t": text}, timeout=90)
        import defusedxml.ElementTree as DET

        root = DET.fromstring(r.content)
        if root.findtext("error"):
            raise HTTPException(502, f"Copyscape: {root.findtext('error')}")
        matches = [
            {"url": x.findtext("url"), "title": x.findtext("title"), "words_matched": int(x.findtext("minwordsmatched") or 0)}
            for x in root.findall("result")
        ]
        words = int(root.findtext("querywords") or 0) or 1
        return {
            "tool": "Copyscape",
            "check": "plagiarism",
            "matches": matches,
            "count": len(matches),
            "max_overlap_pct": round(100 * max((m["words_matched"] for m in matches), default=0) / words, 1),
        }
    if tool == "originalityai":
        key = _qc_secret(k, tool) or srv.need(k, "QC_ORIGINALITYAI_KEY")
        h = {"X-OAI-API-KEY": key, "Accept": "application/json"}
        ai = _call(
            "POST", "https://api.originality.ai/api/v1/scan/ai", headers=h, json={"content": text, "aiModelVersion": "1"}, timeout=120
        ).json()
        plag = _call("POST", "https://api.originality.ai/api/v1/scan/plag", headers=h, json={"content": text}, timeout=180).json()
        return {
            "tool": "Originality.ai",
            "check": "ai_detect+plagiarism",
            "ai_probability_pct": round(100 * float((ai.get("score") or {}).get("ai", 0)), 1),
            "original_probability_pct": round(100 * float((ai.get("score") or {}).get("original", 0)), 1),
            "plagiarism_pct": plag.get("total_text_score"),
            "credits_used": (ai.get("credits_used") or 0) + (plag.get("credits_used") or 0),
        }
    key = _qc_secret(k, tool) or srv.need(k, "QC_GOOGLENATURALLANGUAGE_KEY")
    j = _call(
        "POST",
        "https://language.googleapis.com/v1/documents:analyzeEntities",
        params={"key": key},
        json={"document": {"type": "PLAIN_TEXT", "content": text}, "encodingType": "UTF8"},
        timeout=60,
    ).json()
    ents = [
        {
            "name": e.get("name"),
            "type": e.get("type"),
            "salience": round(e.get("salience", 0), 4),
            "wikipedia": (e.get("metadata") or {}).get("wikipedia_url"),
        }
        for e in j.get("entities", [])
    ]
    return {"tool": "Google Natural Language", "check": "entities", "entities": ents[:60], "count": len(ents)}


@router.post("/api/qc/{tool}")
def qc_route(req: Request, tool: str, text: str = Body(...), language: str = Body("auto")):
    out = qc_check(srv.keys_for(req), tool, text, language)
    with _ws(_key(req)) as ws:
        _meter(ws, "qa_checks")
    return out


# ================================================================ 6. AEO readiness + content intelligence


@router.post("/api/aeo/readiness")
def aeo_readiness(url: str = Body(..., embed=True)):
    from lxml import html as lxml_html

    r = aeo_routes.page(url)
    data = sve_parse.extract(r.body, r.url, r.headers, r.charset)
    try:
        doc = lxml_html.fromstring(r.body)
    except (ValueError, TypeError) as e:
        raise HTTPException(422, f"The page could not be parsed as HTML: {e}") from e
    return {"url": r.url, "title": data.get("title"), **sve_ready.observe_page(doc, data)}


@router.post("/api/aeo/readiness/draft")
def aeo_readiness_draft(body: str = Body(...), claims: list[dict] = Body([])):
    return sve_ready.observe_draft(body, claims)


@router.post("/api/intel/intent")
def intel_intent(queries: list[str] = Body(..., embed=True)):
    qs = [q.strip() for q in queries if q and q.strip()][:2000]
    rows = [{"query": q, **sve_intel.classify_intent(q)} for q in qs]
    return {"rows": rows, "by_intent": dict(Counter(r["intent"] for r in rows))}


def _approved_facts(key: str, extra: list[dict]) -> list[dict]:
    with sve_routes._LOCK:
        stored = sve_routes._ws(sve_routes._load_state(), key)["brand_facts"]
    facts = [
        {
            "key": f.get("key") or f.get("id"),
            "value": f.get("value") or f.get("claim") or f.get("text"),
            "source": f.get("source") or f.get("source_url") or "workspace brand facts",
        }
        for f in stored
    ]
    facts += [
        {"key": f["key"], "value": f["value"], "source": f.get("source") or "supplied"}
        for f in extra
        if f.get("key") and f.get("value") is not None
    ]
    return [f for f in facts if f["key"] and f["value"]]


@router.post("/api/intel/brief")
def intel_brief(req: Request, body: dict = Body(...)):
    if not str(body.get("primary_question", "")).strip():
        raise HTTPException(422, "primary_question is required")
    facts = _approved_facts(_key(req), body.get("facts") or [])
    data = {
        "kind": body.get("kind", "article"),
        "primary_question": body["primary_question"].strip(),
        "intent": body.get("intent") or sve_intel.classify_intent(body["primary_question"])["intent"],
        "subquestions": [s for s in body.get("subquestions", []) if s][:20],
        "entities": [s for s in body.get("entities", []) if s][:30],
        "internal_links": body.get("internal_links", [])[:30],
        "conversion_goal": body.get("conversion_goal") or "Contact the team",
        "audience": body.get("audience", ""),
        "hypothesis": body.get("hypothesis", ""),
        "unique_evidence_keys": body.get("unique_evidence_keys", []),
        "existing_page_action": body.get("existing_page_action", "new"),
    }
    brand = SimpleNamespace(state="approved", facts=facts, audience=body.get("audience", ""), version=1)
    return aeo_routes.app_error(sve_intel.build_brief, data, brand) | {"facts_available": len(facts)}


@router.post("/api/intel/schema/generate")
def intel_schema_generate(
    req: Request,
    kind: str = Body(...),
    entity_id: str = Body(...),
    mappings: dict = Body(...),
    facts: list[dict] = Body([]),
    visible_text: str = Body(""),
    url: str = Body(""),
):
    if url and not visible_text:
        r = aeo_routes.page(url)
        visible_text = " ".join(re.sub(r"<[^>]+>", " ", r.body.decode(r.charset or "utf-8", errors="replace")).split())
    return aeo_routes.app_error(sve_intel.generate_schema, kind, entity_id, mappings, _approved_facts(_key(req), facts), visible_text)


@router.post("/api/intel/schema/validate")
def intel_schema_validate(jsonld: dict | list | str = Body(..., embed=True)):
    try:
        obj = json.loads(jsonld) if isinstance(jsonld, str) else jsonld
    except ValueError as e:
        return {"valid": False, "errors": [f"Not valid JSON: {e}"]}
    errors = sve_intel.validate_schema_graph(obj)
    return {"valid": not errors, "errors": errors, "types": sorted({str(n.get("@type")) for n in sve_intel.schema_nodes(obj)})}


# ---- Schema suggestions: which schema.org types each page needs, drafted from what the page already shows
SCHEMA_TOOLS = [
    {"tool": "Google Rich Results Test", "url": "https://search.google.com/test/rich-results",
     "use": "Paste the page URL or the HTML: shows which rich results Google can read from it"},
    {"tool": "Schema.org Validator", "url": "https://validator.schema.org/",
     "use": "Checks the JSON-LD against the full schema.org vocabulary, including types Google ignores"},
    {"tool": "Google Search Console", "url": "https://search.google.com/search-console",
     "use": "Enhancements reports track schema errors on live pages after you publish"},
    {"tool": "WordPress", "url": "",
     "use": "Publish button on each page (needs WP_URL, WP_USER, WP_APP_PASSWORD), or Rank Math / Yoast custom schema"},
    {"tool": "Shopify / Webflow / Wix", "url": "",
     "use": "Paste the HTML into theme.liquid, the page's custom code (head), or the site's custom code settings"},
    {"tool": "Next.js / React / static HTML", "url": "",
     "use": "Render the script tag in <head> on the server, so crawlers and AI bots see it without running JavaScript"},
]
_SCHEMA_PATHS = [  # first match wins
    ("faq", r"faq|questions"), ("contact", r"contact"), ("about", r"about|our-story|team"),
    ("article", r"blog|news|article|post|guide|insight|/20\d\d/"), ("product", r"product|shop|store|/p/"),
    ("service", r"service|treatment|solution"),
]
_PAGE_TYPE = {"contact": "ContactPage", "about": "AboutPage", "faq": "FAQPage"}
_HEADS = {"h1", "h2", "h3", "h4", "summary", "dt"}


def _txt(el) -> str:
    return " ".join(el.text_content().split()) if isinstance(el.tag, str) else ""


def _faq_pairs(doc) -> list[dict]:
    """Question headings (h2-h4, <summary>, <dt> ending in '?') plus the text that follows each one."""
    pairs = []
    for h in doc.iter(*_HEADS - {"h1"}):
        q = _txt(h)
        if not q.endswith("?") or len(q) > 200:
            continue
        parts, sib = [], h.getnext()
        while sib is not None and sib.tag not in _HEADS and sum(map(len, parts)) < 600:
            parts.append(_txt(sib))
            sib = sib.getnext()
        if a := " ".join(p for p in parts if p)[:600]:
            pairs.append({"q": q, "a": a})
    return pairs[:10]


def _clean(v):
    if isinstance(v, dict):
        v = {k: c for k, x in v.items() if (c := _clean(x)) not in (None, "", [], {})}
        return v if set(v) - {"@type"} else None
    if isinstance(v, list):
        return [c for x in v if (c := _clean(x)) not in (None, "", [], {})]
    return v


def suggest_schema(url: str, data: dict, doc) -> dict:
    parts = urlsplit(url)
    root, path = f"{parts.scheme}://{parts.netloc}", parts.path.lower().rstrip("/")
    og = data.get("open_graph") or {}
    meta = lambda attr, name: next(iter(doc.xpath(f'//meta[@{attr}="{name}"]/@content')), "").strip()  # noqa: E731
    page_url = (data.get("canonicals") or [url])[0]
    title = (data.get("h1") or [None])[0] or og.get("title") or data.get("title") or ""
    desc, image = data.get("meta_description") or og.get("description") or "", og.get("image") or ""
    site = og.get("site_name") or (parts.hostname or "").removeprefix("www.")
    og_type = (og.get("type") or "").lower()
    if not path:
        kind, why = "home", "Homepage"
    elif og_type == "article" or "product" in og_type:
        kind, why = ("article", "og:type is article") if og_type == "article" else ("product", "og:type is product")
    else:
        kind, why = next(((k, f"URL path looks like a {k} page") for k, p in _SCHEMA_PATHS if re.search(p, path)),
                         ("page", "No specific page type detected: generic WebPage"))
    faqs = _faq_pairs(doc)
    org_id, site_id, page_id = root + "/#org", root + "/#website", page_url + "#webpage"
    org = {"@type": "Organization", "@id": org_id, "name": site, "url": root + "/"}
    fill_in = []
    if kind in ("home", "contact"):
        tel = next(iter(doc.xpath('//a[starts-with(@href,"tel:")]/@href')), "")[4:].strip()
        mail = next(iter(doc.xpath('//a[starts-with(@href,"mailto:")]/@href')), "")[7:].split("?")[0].strip()
        org |= {"sameAs": data.get("social_links") or [], "telephone": tel, "email": mail}
        fill_in += ["Organization.logo (square image URL, at least 112x112)"] + (["Organization.telephone"] if not tel else [])
        fill_in.append("Serve customers at an address? Use LocalBusiness (or Dentist, Store…) with address and openingHours instead of Organization")
    types = list(dict.fromkeys([_PAGE_TYPE.get(kind, "WebPage")] + (["FAQPage"] if len(faqs) >= 2 else [])))
    webpage = {"@type": types[0] if len(types) == 1 else types, "@id": page_id, "url": page_url, "name": title,
               "description": desc, "isPartOf": {"@id": site_id}, "inLanguage": data.get("lang") or "",
               "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
                              for f in faqs] if "FAQPage" in types else None}
    graph = [org, {"@type": "WebSite", "@id": site_id, "url": root + "/", "name": site, "publisher": {"@id": org_id}}, webpage]
    if path:
        segs = [s for s in path.split("/") if s]
        crumbs = [("Home", root + "/")] + [(s.replace("-", " ").replace("_", " ").title(), f"{root}/{'/'.join(segs[:i + 1])}/")
                                           for i, s in enumerate(segs)]
        crumbs[-1] = (title or crumbs[-1][0], page_url)
        graph.append({"@type": "BreadcrumbList", "@id": page_url + "#breadcrumb", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(crumbs)]})
        webpage["breadcrumb"] = {"@id": page_url + "#breadcrumb"}
    if kind == "article":
        author = meta("name", "author")
        published = meta("property", "article:published_time") or next(iter(doc.xpath("//time/@datetime")), "")
        graph.append({"@type": "BlogPosting" if "blog" in path else "Article", "@id": page_url + "#article",
                      "headline": title[:110], "description": desc, "image": image, "datePublished": published,
                      "dateModified": meta("property", "article:modified_time"),
                      "author": {"@type": "Person", "name": author} if author else None,
                      "publisher": {"@id": org_id}, "mainEntityOfPage": {"@id": page_id}})
        fill_in += [f"Article.{k}" for k, v in (("author", author), ("datePublished", published), ("image", image)) if not v]
    elif kind == "product":
        price = meta("property", "product:price:amount") or meta("property", "og:price:amount")
        currency = meta("property", "product:price:currency") or meta("property", "og:price:currency")
        graph.append({"@type": "Product", "@id": page_url + "#product", "name": title, "description": desc, "image": image,
                      "brand": {"@type": "Brand", "name": site},
                      "offers": {"@type": "Offer", "price": price, "priceCurrency": currency, "url": page_url,
                                 "availability": "https://schema.org/InStock"} if price and currency else None})
        fill_in += ([] if price and currency else ["Product.offers (price + priceCurrency): Google needs it for product snippets"])
        fill_in += ["Product.sku", "Product.aggregateRating (only if real reviews are shown on the page)"]
    elif kind == "service":
        graph.append({"@type": "Service", "@id": page_url + "#service", "name": title, "description": desc,
                      "provider": {"@id": org_id}, "url": page_url})
        fill_in.append("Service.areaServed (cities or regions you serve)")
    for src in doc.xpath('//iframe/@src[contains(., "youtube.com/embed/") or contains(., "player.vimeo.com")]')[:3]:
        yt = re.search(r"youtube\.com/embed/([\w-]{6,})", src)
        graph.append({"@type": "VideoObject", "name": title, "description": desc, "embedUrl": src,
                      "thumbnailUrl": f"https://i.ytimg.com/vi/{yt[1]}/hqdefault.jpg" if yt else ""})
        fill_in.append(f"VideoObject.uploadDate{'' if yt else ' and thumbnailUrl'} for {src[:80]}")
    jsonld = {"@context": "https://schema.org", "@graph": _clean(graph)}
    existing = set(data.get("jsonld_types") or []) | set(data.get("microdata_types") or [])
    suggested = list(dict.fromkeys(t for n in jsonld["@graph"] for t in (n["@type"] if isinstance(n["@type"], list) else [n["@type"]])))
    return {
        "url": url, "page_type": kind, "why": why, "existing_types": sorted(existing),
        "suggested": [{"type": t, "present": any(t == e or e.endswith("/" + t) for e in existing)} for t in suggested],
        "faq_count": len(faqs), "fill_in": fill_in, "errors": sve_intel.validate_schema_graph(jsonld), "jsonld": jsonld,
        "html": '<script type="application/ld+json">\n' + json.dumps(jsonld, ensure_ascii=False, indent=2).replace("</", "<\\/") + "\n</script>",
    }


@router.post("/api/intel/schema/suggest")
def intel_schema_suggest(urls: list[str] = Body(..., embed=True)):
    from lxml import html as lxml_html

    urls = list(dict.fromkeys(u.strip() for u in urls if u and u.strip()))[:15]
    if not urls:
        raise HTTPException(422, "Add at least one page URL")

    def one(u: str) -> dict:
        try:
            r = aeo_routes.page(u)
            return suggest_schema(r.url, sve_parse.extract(r.body, r.url, r.headers, r.charset), lxml_html.fromstring(r.body))
        except HTTPException as e:
            return {"url": u, "error": str(e.detail)}
        except (ValueError, TypeError) as e:
            return {"url": u, "error": f"The page could not be parsed as HTML: {e}"}

    with ThreadPoolExecutor(4) as pool:
        return {"pages": list(pool.map(one, urls)), "tools": SCHEMA_TOOLS}


@router.post("/api/intel/entity/compare")
def intel_entity_compare(canonical: dict = Body(...), observations: list[dict] = Body(...)):
    return aeo_routes.app_error(sve_intel.compare_entity, canonical, observations)


@router.post("/api/intel/review-response")
def intel_review_response(text: str = Body(..., embed=True)):
    return sve_intel.review_response(text)


@router.get("/api/intel/internal-links")
def intel_internal_links(req: Request, domain: str, limit: int = 30):
    site = _site(_read(_key(req)), domain)
    pages = [p for p in site.get("pages", []) if p["indexable"]]
    out = []
    for target in sorted(pages, key=lambda p: p["inlinks"])[:limit]:
        if target["inlinks"] > 2:
            break
        label = " ".join(x for x in (target["title"], target["h1"]) if x)
        cands = [
            (round(sve_intel.similarity(label, " ".join(x for x in (p["title"], p["h1"]) if x)), 3), p)
            for p in pages
            if p["url"] != target["url"] and target["url"] not in p["links"]
        ]
        best = [{"from": p["url"], "from_title": p["title"], "similarity": s} for s, p in sorted(cands, key=lambda c: -c[0])[:3] if s > 0]
        out.append(
            {
                "target": target["url"],
                "title": target["title"],
                "inlinks": target["inlinks"],
                "suggested_sources": best,
                "anchor_hint": target["h1"] or target["title"],
            }
        )
    return {
        "domain": site["domain"],
        "opportunities": out,
        "method": "Pages with 0–2 internal links, paired with crawled pages whose title/H1 share the most terms and do not link yet.",
    }


# ================================================================ 7. AI answer benchmarks (official APIs only)

ENGINE_KEYS = {  # engine: (key, model key, default model)
    "openai_answers": ("OPENAI_KEY", "OPENAI_MODEL", "gpt-5"),
    "perplexity": ("PERPLEXITY_KEY", "PERPLEXITY_MODEL", "sonar"),
    "gemini": ("GEMINI_KEY", "GEMINI_MODEL", "gemini-2.5-flash"),
    "grok_answers": ("XAI_KEY", "XAI_MODEL", "grok-4"),
    "anthropic_answers": ("ANTHROPIC_KEY", "ANTHROPIC_MODEL", "claude-sonnet-5-5"),
}
ENGINE_USAGE_SHAPE = {"openai_answers": "responses", "grok_answers": "responses", "perplexity": "chat", "gemini": "gemini",
                      "anthropic_answers": "claude"}  # how each engine reports token usage (llm_gateway.usage)


def _engine_setup(k: dict, eng: str) -> tuple[dict, dict]:
    if eng.startswith("dataforseo"):
        c = sve_routes._dfs_conn(k)
        return c.config, c._secrets
    key_name, model_key, default = ENGINE_KEYS[eng]
    key = k.get(key_name) or (k.get("CLAUDE_KEY") if eng == "anthropic_answers" else None)
    if not key:
        raise HTTPException(400, f"{key_name} is not set — add it in API keys")
    return {"model": k.get(model_key) or default}, {"api_key": key}


def _mentions(answer: str, aliases: list[str]) -> list[dict]:
    out = [
        {"alias": a, "start": m.start(), "end": m.end()}
        for a in {x.strip() for x in aliases if x and x.strip()}
        for m in re.finditer(r"(?<!\w)" + re.escape(a) + r"(?!\w)", answer, re.I)
    ]
    return sorted(out, key=lambda x: x["start"])


def _brands(bm: dict) -> list[dict]:
    return [{**bm["brand"], "own": True}] + [{**c, "own": False} for c in bm.get("competitors", [])]


def _owner(domain: str, bm: dict) -> str:
    for b in _brands(bm):
        if any(domain == d or domain.endswith("." + d) for d in b.get("domains", [])):
            return "you" if b["own"] else b["name"]
    return "third party"


def _brand_hits(bm: dict, answer: str) -> dict:
    out = {}
    for b in _brands(bm):
        ms = _mentions(answer, [b["name"], *b.get("aliases", [])])
        out[b["name"]] = {
            "mentioned": bool(ms),
            "first_position": ms[0]["start"] if ms else None,
            **({"assessment": sve_int.assess_mentions(answer, ms)} if ms else {}),
        }
    return out


def _clean_brand(b: dict) -> dict:
    return {
        "name": str(b["name"]).strip()[:120],
        "aliases": [a.strip() for a in b.get("aliases", []) if a and a.strip()][:20],
        "domains": [_domain(d if "//" in d else "https://" + d) for d in b.get("domains", []) if d][:10],
    }


def _observe(bm: dict, engine: str, query: str, res: dict, run_id: str, source: str = "api") -> dict:
    answer = res.get("answer") or ""
    brands = _brand_hits(bm, answer)
    cites = [
        {"url": c.get("url"), "title": c.get("title", ""), "domain": _domain(c.get("url") or "")}
        for c in res.get("citations") or []
        if c.get("url")
    ]
    for c in cites:
        c["owner"] = _owner(c["domain"], bm)
    return {
        "id": _id("OBS"),
        "run_id": run_id,
        "at": _now(),
        "engine": engine,
        "platform": sve_ae.ENGINES.get(engine, {}).get("platform", engine),
        "query": query,
        "state": res.get("state") or ("succeeded" if answer.strip() else "failed"),
        "error": res.get("error"),
        "answer": answer[:8000],
        "citations": cites[:40],
        "brands": brands,
        "model_version": res.get("model_version", ""),
        "source": source,
        "limitations": sve_ae.API_LIMITATION if source == "api" else "Imported by a user; provenance as recorded.",
    }


def run_benchmark(key: str, bid: str, engines: list[str] | None = None) -> dict:
    bm = next((b for b in _read(key)["benchmarks"] if b["id"] == bid), None)
    if not bm:
        raise HTTPException(404, "Benchmark not found")
    if _sve_pauses(key).get("ai_runs"):
        raise HTTPException(409, "AI collection is paused by workspace governance")
    k = _keys_for_ws(key)
    engines = [e for e in (engines or bm["engines"]) if e in sve_ae.ENGINES]
    setups, skipped = {}, {}
    for e in engines:
        try:
            setups[e] = _engine_setup(k, e)
        except HTTPException as ex:
            skipped[e] = ex.detail
    if not setups:
        raise HTTPException(400, "No engine has an API key: " + "; ".join(f"{e}: {m}" for e, m in skipped.items()))
    run_id = _id("VRUN")
    jobs = [(e, q) for q in bm["queries"] for e in setups]
    live = _LIVE.setdefault(run_id, {"done": 0, "total": len(jobs)})

    def one(job):
        e, q = job
        config, secrets_ = setups[e]
        t0 = time.monotonic()
        try:  # budget + kill switch per answer, so a run stops cleanly when the workspace hits its cap
            llm_gateway.admit(k, key)
        except HTTPException as ex:
            res = {"state": "blocked", "error": str(ex.detail)}
        else:
            res = sve_ae.call_engine(e, config, secrets_, SimpleNamespace(query=q, country=bm["country"], region="", language=bm["language"]))
            llm_gateway.record_external(k, key, "benchmark", e, res.get("model_version") or config.get("model", ""), res.pop("usage", None),
                                        int((time.monotonic() - t0) * 1000), res.get("error") if res.get("state") == "failed" else None,
                                        ENGINE_USAGE_SHAPE.get(e))
        live["done"] += 1
        return _observe(bm, e, q, res, run_id)

    try:
        with ThreadPoolExecutor(4) as pool:
            obs = list(pool.map(one, jobs))
    finally:
        _LIVE.pop(run_id, None)
    with _ws(key) as ws:
        target = next(b for b in ws["benchmarks"] if b["id"] == bid)
        target["observations"] = (obs + target["observations"])[:5000]
        run = {
            "id": run_id,
            "at": _now(),
            "engines": list(setups),
            "skipped": skipped,
            "answers": len(obs),
            "succeeded": sum(o["state"] == "succeeded" for o in obs),
        }
        target["runs"] = ([run] + target["runs"])[:100]
        _meter(ws, "ai_answers", len(obs))
        fired = _evaluate_alerts(ws, benchmark=target)
    _deliver_alerts(key, fired)
    return run


def benchmark_summary(bm: dict) -> dict:
    ok = [o for o in bm["observations"] if o["state"] == "succeeded"]
    names = [b["name"] for b in _brands(bm)]
    groups = {}
    for o in ok:
        g = groups.setdefault(
            o["engine"],
            {
                "engine": o["engine"],
                "platform": o["platform"],
                "answers": 0,
                "queries": set(),
                "mentions": Counter(),
                "recommended": Counter(),
                "cites": {},
                "owned_answers": 0,
                "model": o["model_version"],
            },
        )
        g["answers"] += 1
        g["queries"].add(o["query"])
        for n, v in o["brands"].items():
            g["mentions"][n] += v["mentioned"]
            g["recommended"][n] += (v.get("assessment") or {}).get("recommendation_candidate") == "recommended"
        doms = {c["domain"]: c["owner"] for c in o["citations"]}
        for d, owner in doms.items():
            g["cites"].setdefault(d, [owner, 0])[1] += 1
        g["owned_answers"] += any(v == "you" for v in doms.values())
    out = []
    for g in groups.values():
        total_m = sum(g["mentions"].values()) or 1
        out.append(
            {
                "engine": g["engine"],
                "platform": g["platform"],
                "model_version": g["model"],
                "answers": g["answers"],
                "query_coverage": {"observed": len(g["queries"]), "expected": len(bm["queries"])},
                "brands": {
                    n: {
                        "mention_rate": round(g["mentions"][n] / g["answers"], 3),
                        "share_of_voice": round(g["mentions"][n] / total_m, 3),
                        "recommended_rate": round(g["recommended"][n] / g["answers"], 3),
                    }
                    for n in names
                },
                "owned_citation_rate": round(g["owned_answers"] / g["answers"], 3),
                "citation_sources": [
                    {"domain": d, "owner": v[0], "answers_citing": v[1]} for d, v in sorted(g["cites"].items(), key=lambda x: -x[1][1])[:15]
                ],
            }
        )
    trend = []
    for run in reversed(bm["runs"]):
        rs = [o for o in ok if o["run_id"] == run["id"]]
        if rs:
            trend.append([run["at"][:10], round(100 * sum(o["brands"][bm["brand"]["name"]]["mentioned"] for o in rs) / len(rs), 1)])
    lost = []  # queries where the brand was mentioned on the previous run but not the latest, per engine
    if len(bm["runs"]) > 1:
        last, prev = bm["runs"][0]["id"], bm["runs"][1]["id"]
        seen = lambda rid: {(o["engine"], o["query"]) for o in ok if o["run_id"] == rid and o["brands"][bm["brand"]["name"]]["mentioned"]}  # noqa: E731
        lost = [{"engine": e, "query": q} for e, q in sorted(seen(prev) - seen(last))]
    return {
        "benchmark": bm["id"],
        "brand": bm["brand"]["name"],
        "engines": out,
        "trend": trend,
        "lost_mentions": lost,
        "failed": sum(o["state"] != "succeeded" for o in bm["observations"]),
        "limitations": [sve_ae.API_LIMITATION, "Mention and recommendation flags are lexical candidates; review the evidence sentences."],
    }


def _bm(ws: dict, bid: str) -> dict:
    bm = next((b for b in ws["benchmarks"] if b["id"] == bid), None)
    if not bm:
        raise HTTPException(404, "Benchmark not found")
    return bm


@router.get("/api/visibility/engines")
def vis_engines(req: Request):
    k = srv.keys_for(req)
    out = []
    for e, meta in sve_ae.ENGINES.items():
        try:
            _engine_setup(k, e)
            ready = True
        except HTTPException:
            ready = False
        out.append({"engine": e, "platform": meta["platform"], "ready": ready, "docs": meta["docs"], "terms": meta["terms_url"]})
    return {"engines": out, "unsupported": sve_ae.UNSUPPORTED}


@router.get("/api/visibility/benchmarks")
def vis_list(req: Request):
    return {
        "benchmarks": [
            {k: v for k, v in b.items() if k != "observations"} | {"observations": len(b["observations"])}
            for b in _read(_key(req))["benchmarks"]
        ]
    }


@router.post("/api/visibility/benchmarks")
def vis_create(req: Request, body: dict = Body(...)):
    brand = body.get("brand") or {}
    queries = [q.strip() for q in body.get("queries", []) if q and q.strip()]
    if not str(brand.get("name", "")).strip() or not queries:
        raise HTTPException(422, "Give a brand name and at least one query")

    bm = {
        "id": _id("BM"),
        "name": (body.get("name") or brand["name"]).strip()[:120],
        "brand": _clean_brand(brand),
        "competitors": [_clean_brand(c) for c in body.get("competitors", []) if str(c.get("name", "")).strip()][:15],
        "queries": queries[:200],
        "engines": [e for e in body.get("engines", ["openai_answers", "perplexity", "gemini"]) if e in sve_ae.ENGINES],
        "country": (body.get("country") or "AU").upper()[:2],
        "language": body.get("language") or "en",
        "created_at": _now(),
        "observations": [],
        "runs": [],
    }
    with _ws(_key(req)) as ws:
        ws["benchmarks"].append(bm)
    return bm


@router.post("/api/visibility/benchmarks/{bid}/queries")
def vis_add_queries(req: Request, bid: str, queries: list[str] = Body(..., embed=True)):
    """Append questions (e.g. question keywords) to a benchmark, skipping ones it already tracks."""
    with _ws(_key(req)) as ws:
        bm = _bm(ws, bid)
        have = {_qnorm(q) for q in bm["queries"]}
        new = []
        for q in (str(x).strip()[:300] for x in queries):
            if q and _qnorm(q) not in have:
                have.add(_qnorm(q))
                new.append(q)
        bm["queries"] = (bm["queries"] + new)[:200]
        return {"added": len(new), "total": len(bm["queries"])}


@router.put("/api/visibility/benchmarks/{bid}/competitors")
def vis_set_competitors(req: Request, bid: str, competitors: list[dict] = Body(..., embed=True)):
    """Replace the competitor list (e.g. the competitors found in AI answers) and re-score every stored answer against it."""
    with _ws(_key(req)) as ws:
        bm = _bm(ws, bid)
        bm["competitors"] = [_clean_brand(c) for c in competitors if str(c.get("name", "")).strip()][:30]
        for o in bm["observations"]:
            o["brands"] = _brand_hits(bm, o.get("answer") or "")
            for cite in o.get("citations", []):
                cite["owner"] = _owner(cite["domain"], bm)
        return benchmark_summary(bm)


@router.delete("/api/visibility/benchmarks/{bid}")
def vis_delete(req: Request, bid: str):
    with _ws(_key(req)) as ws:
        ws["benchmarks"].remove(_bm(ws, bid))
    return {"ok": True}


@router.post("/api/visibility/benchmarks/{bid}/run")
def vis_run(req: Request, bid: str, engines: list[str] | None = Body(None, embed=True)):
    return run_benchmark(_key(req), bid, engines)


@router.post("/api/visibility/benchmarks/{bid}/observations")
def vis_import(
    req: Request,
    bid: str,
    engine: str = Body(...),
    query: str = Body(...),
    answer: str = Body(...),
    citations: list[str] = Body([]),
    observed_at: str = Body(""),
):
    with _ws(_key(req)) as ws:
        bm = _bm(ws, bid)
        run_id = _id("MANUAL")
        o = _observe(bm, engine, query, {"answer": answer, "citations": [{"url": u} for u in citations if u]}, run_id, source="manual")
        o["at"] = observed_at or o["at"]
        bm["observations"].insert(0, o)
        bm["runs"].insert(0, {"id": run_id, "at": o["at"], "engines": [engine], "answers": 1, "succeeded": 1, "manual": True})
    return o


@router.get("/api/visibility/benchmarks/{bid}/summary")
def vis_summary(req: Request, bid: str):
    return benchmark_summary(_bm(_read(_key(req)), bid))


@router.get("/api/visibility/benchmarks/{bid}/observations")
def vis_observations(req: Request, bid: str, engine: str = "", query: str = "", limit: int = 100):
    obs = [
        o
        for o in _bm(_read(_key(req)), bid)["observations"]
        if (not engine or o["engine"] == engine) and (not query or o["query"] == query)
    ]
    return {"observations": obs[: max(1, min(limit, 1000))], "total": len(obs)}


def import_research(ws: dict, data: dict) -> dict:
    """research_data.json from the ai-citation-* Claude skills -> one benchmark; each COMPLETED/FAILED test -> one observation.
    Re-importing is safe: tests already recorded (by test_id) are skipped, so each new batch only adds answers."""
    meta = data.get("meta") or {}
    if not meta.get("company") or not meta.get("website"):
        raise HTTPException(422, "research_data.json needs meta.company and meta.website")
    name = f"{meta['company']} - AI citation research"
    bm = next((b for b in ws["benchmarks"] if b["name"] == name), None)
    if bm is None:
        bm = {"id": _id("BM"), "name": name, "created_at": _now(), "observations": [], "runs": [], "engines": [], "source": "research_import",
              "country": str(meta.get("country") or "")[:20], "language": meta.get("language") or "en"}
        ws["benchmarks"].append(bm)
    brand = lambda b, web: {"name": str(b)[:120], "aliases": [], "domains": [_domain(web)] if web else []}  # noqa: E731
    bm["brand"] = {**brand(meta["company"], meta["website"]), "aliases": [a for a in meta.get("brand_aliases", []) if a][:20]}
    bm["competitors"] = [{**brand(c["name"], c.get("website")), "aliases": [a for a in c.get("aliases", []) if a][:20]}
                         for c in data.get("competitors", []) if c.get("name")]
    bank = {q["question_id"]: q["question"] for q in data.get("questions", []) if q.get("question")}
    bm["queries"] = list(dict.fromkeys([*bm.get("queries", []), *bank.values()]))
    seen = {o.get("test_id") for o in bm["observations"]}
    added, not_tested = [], 0
    for t in data.get("tests", []):
        if t.get("status") not in ("COMPLETED", "FAILED"):
            not_tested += 1
            continue
        if t.get("test_id") in seen:
            continue
        query = t.get("question_as_typed") or bank.get(t.get("question_id"), "")
        answer = (t.get("answer") or "").strip()
        absent = answer.upper() == "NO AI OVERVIEW SHOWN"
        state = "failed" if t["status"] == "FAILED" else "absent" if absent else "succeeded"
        run_id = f"RESEARCH-{t.get('date', 'undated')}"
        o = _observe(bm, t.get("platform", "unknown"), query,
                     {"answer": answer if state == "succeeded" else "", "state": state, "model_version": t.get("model") or "not shown",
                      "citations": [c for c in t.get("citations", []) if c.get("url")],
                      "error": None if state == "succeeded" else ("No AI Overview shown" if absent else "No usable answer captured")},
                     run_id, source=t.get("source") or "live")
        m = re.match(r"\s*(\d{1,2}):(\d{2})", t.get("time") or "")
        o.update(at=f"{t.get('date', '')}T{int(m[1]):02d}:{m[2]}:00" if m else t.get("date", o["at"]), test_id=t.get("test_id"),
                 question_id=t.get("question_id"), recorded_time=f"{t.get('date', '')} {t.get('time', '')}".strip(),
                 signed_in=t.get("signed_in"), evidence_ref=t.get("evidence_ref", ""),
                 analyst={k: t.get(k) for k in ("brand_mentioned", "company_recommended", "recommendation_position", "competitors_mentioned")},
                 limitations="Captured in the platform's own interface (or a supplied export) by the ai-citation research skill; "
                             "one sample per question, platform and time.")
        o["platform"] = o["engine"]
        added.append(o)
    bm["observations"] = sorted(bm["observations"] + added, key=lambda o: o["at"], reverse=True)
    for rid in dict.fromkeys(o["run_id"] for o in added):
        rs = [o for o in bm["observations"] if o["run_id"] == rid]
        bm["runs"] = [r for r in bm["runs"] if r["id"] != rid] + [{
            "id": rid, "at": min(o["at"] for o in rs), "engines": sorted({o["engine"] for o in rs}), "answers": len(rs),
            "succeeded": sum(o["state"] == "succeeded" for o in rs), "manual": True}]
    bm["runs"].sort(key=lambda r: r["at"], reverse=True)
    return {"benchmark": bm["id"], "name": name, "questions": len(bm["queries"]), "imported": len(added),
            "already_imported": sum(1 for t in data.get("tests", []) if t.get("test_id") in seen), "not_tested": not_tested}


@router.post("/api/visibility/import-research")
def vis_import_research(req: Request, data: dict = Body(...)):
    with _ws(_key(req)) as ws:
        return import_research(ws, data)


# P2 question generator: the buyer-intent prompt (B2B strategist) + question-design rules from ai-skills/ai-citation-intelligence-tracker.
QUESTION_STAGES = ["Problem aware", "Solution aware", "Vendor comparison", "Decision", "Purchase"]
QUESTION_MODES = {  # mode: (role, what buyers are doing, focus questions, audience rules)
    "b2b": ("an SEO keyword research and B2B buyer-intent strategist", "hire, compare, evaluate, or purchase this service",
            ["Which service provider can solve a specific business problem?", "Who offers the best solution?",
             "Which agency or consultant can deliver measurable results?",
             "How can businesses achieve a specific outcome within 30, 60, or 90 days?", "Which service provider should businesses choose?",
             "How can businesses overcome implementation challenges?", "Which partner offers industry-specific solutions?"],
            "Target decision-makers and business owners. Use specific business problems, desired outcomes and measurable ROI."),
    "local": ("a local SEO and consumer buyer-intent strategist", "find, compare, book, or buy from a nearby business offering this",
              ["Who is the best or most trusted provider in a specific city or area?", "Which business near me is open now or can come today?",
               "How much does it cost in this city, and who gives a fair price?", "Which provider has the best reviews or ratings?",
               "Who is a good alternative to a well-known local name?", "Who can handle a specific situation or emergency?",
               "What should I check before choosing a provider?"],
              "Target local customers. Use real city and neighbourhood names in the target country, price, urgency, trust and reviews."),
    "ecommerce": ("an e-commerce SEO and shopper-intent strategist", "choose, compare, and buy this product online",
                  ["Which is the best product for a specific need, use or budget?", "Which brand is better: X or Y?",
                   "Where can I buy it online with fast delivery, returns or a warranty?", "What is the best value option under a specific price?",
                   "Which product lasts longest or performs best for a specific situation?", "Which brand is genuine or trustworthy?",
                   "What is a good alternative to a well-known product?"],
                  "Target shoppers ready to buy. Use budgets, specs, use cases, delivery, warranty and comparisons."),
}
QUESTION_PROMPT = """Act as {role}.
Find high-intent search queries in question format related to my target service.
Service: {service}
Target Country: {country}
{context}
Find {count} unique keywords that potential customers would search when looking to {doing}.
Focus on:
{focus}
Keyword requirements:
- Write keywords as natural questions, the way a person types them into Google, ChatGPT or Perplexity.
- Focus on commercial and transactional search intent. Avoid generic informational keywords.
- {audience}
- Vary the form (which / who / how / should I / is it worth / what should I look for), the situation (who is asking, budget, urgency, a bad experience with a previous provider) and the length (mix short and long conversational questions).
- Do not name the brand being researched: these questions test whether AI recommends it unprompted.
- Do not repeat keywords or make near-duplicates that only swap one adjective.
Return only JSON: {{"questions": [{{"question": "...", "search_intent": "commercial|transactional", "target_service": "...", "buyer_stage": "{stages}"}}]}}"""


def _qnorm(q: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", q.lower()).split())


def generate_questions(k: dict, service: str, country: str, count: int = 50, brand: str = "", competitors: list[str] | None = None,
                       model: str | None = None, mode: str = "b2b") -> dict:
    import onboard_routes  # lazy: onboard_routes imports this module

    context = "\n".join(x for x in (f"Brand being researched (never put it in a question): {brand}" if brand else "",
                                     f"Known competitors: {', '.join(competitors)}" if competitors else "") if x)
    role, doing, focus, audience = QUESTION_MODES.get(mode, QUESTION_MODES["b2b"])
    prompt = QUESTION_PROMPT.format(role=role, service=service, country=country, count=count, context=context, doing=doing,
                                    focus="\n".join("- " + f for f in focus), audience=audience, stages="|".join(QUESTION_STAGES))
    provider, mdl = onboard_routes.pick_llm(k, model)
    out = llm_complete(k, provider, [{"role": "user", "content": prompt}], mdl, max_tokens=8000, task="questions")
    rows, seen = [], set()
    for q in onboard_routes.parse_json(out["text"]).get("questions") or []:
        text = " ".join(str(q.get("question") or "").split())[:300] if isinstance(q, dict) else ""
        n = _qnorm(text)
        if not text or n in seen or (brand and _qnorm(brand) in n):
            continue
        seen.add(n)
        rows.append({"no": len(rows) + 1, "question": text if text.endswith("?") else text + "?",
                     "search_intent": "transactional" if str(q.get("search_intent", "")).lower().startswith("trans") else "commercial",
                     "target_service": " ".join(str(q.get("target_service") or service).split())[:120],
                     "buyer_stage": next((s for s in QUESTION_STAGES if s.lower() == str(q.get("buyer_stage", "")).strip().lower()), "Solution aware")})
    return {"questions": rows[:count], "provider": out["provider"], "model": out["model"], "dropped": len(seen) - len(rows[:count])}


# AI-visibility playbooks: one button each, condensed from ai-skills/*/SKILL.md. Counts are computed by the page from recorded
# answers and passed in; the model only interprets them, so no number in the output is invented.
PLAYBOOK_RULES = """Rules: use only the DATA given. Never invent prompts, answers, citations, URLs, rankings or statistics. Every rate you quote must
keep its denominator ("mentioned in 3 of 40 answers"). Say "improve citation likelihood", never promise citations. Small samples are directional.
In drafts, never write unprovable claims ("the best", "No. 1", "leading") about the brand: use facts from DATA, or a [placeholder]
the client fills in (e.g. [number of students trained]). Write for a business owner: plain words, concrete actions. Return only JSON in the exact shape asked."""
PLAYBOOKS = {
    "bank": ("""You are an AI-search (GEO) research lead building the question bank a brand is tested on in ChatGPT, Gemini, Perplexity and Claude.
Write {count} new natural-language questions real buyers would type, spread across these categories, weighted toward the commercial ones:
commercial recommendation, transactional, comparison, local, conversational (long, situational: "We're a 40-person firm and..."), problem-solving,
pricing and cost, trust and reputation, competitor alternatives, expert recommendations, implementation, industry-specific, educational/blog.
Do not name the brand. Vary form, situation and length; no near-duplicates; skip anything already in DATA.existing_questions.
For each question pick the page on DATA.pages that should win it, or "NONE" when no page fits (that is a content gap).
Return {{"questions":[{{"question":"","category":"","intent":"commercial|transactional|informational|comparison|local","customer_intent":"shortlist vendors","landing_page":"URL or NONE","content_to_create":"if NONE: the page or post that would win it"}}]}}""", 6000),
    "audit": ("""You are an AI-visibility analyst (ai-visibility-finder method). DATA holds measured results from tracked AI answers: per-engine counts,
prompts the brand lost to competitors, the brand's own cited URLs, competitor cited URLs and the source domains the engines cite.
Explain where the brand stands and what to do next. Distinguish measured facts (from DATA) from your recommendations.
Return {{"headline":"one sentence with the key number","platforms":[{{"engine":"","verdict":"","reason":""}}],
"owned_pages":[{{"url":"","why_cited":"","reuse":"how to replicate on other pages"}}],
"competitor_wins":[{{"competitor":"","page_or_domain":"","prompts_won":0,"why_it_wins":"structure, depth, freshness, entity signals","counter":"what we should publish"}}],
"source_opportunities":[{{"domain":"","type":"directory|review site|listicle|forum|news|wiki|competitor","cited_for":"which prompts","action":"get listed / pitch / answer / correct"}}],
"blog_opportunities":[{{"title":"","target_question":"","format":"comparison|guide|FAQ|pricing|case study|local page","why":""}}],
"plan_90":[{{"window":"Days 1-30|Days 31-60|Days 61-90","actions":[""]}}],"limits":[""]}}""", 7000),
    "fixpack": ("""You are an AI citation strategist (ai-citation-strategist method). DATA lists prompts where AI answers mention competitors but
not the brand, what the competitors got cited for, and the brand's pages. Build a fix pack ordered by expected citation impact (not by ease).
Each fix must point at a real page from DATA.pages or say "new page", and include a ready-to-use draft: FAQ JSON-LD, a comparison-page outline,
an answer-first intro paragraph, an entity/Organization schema block, or a listing/outreach pitch. Never draft fake reviews, ratings or testimonials;
keep claims about competitors factual. Return {{"fixes":[{{"priority":1,"title":"","page":"URL or new page","prompts":["lost prompts this targets"],
"why":"evidence from DATA","asset":"FAQ schema|comparison page|answer-first rewrite|entity schema|new page|listing/outreach","draft":"the actual content",
"effort":"low|medium|high","expected_impact":"estimate, labelled as such"}}],"recheck_days":14,"success_metrics":[""]}}""", 9000),
    "titles": ("""You are an SEO and AI-search (GEO) content strategist. DATA.questions are buyer questions this brand was tested on in AI
assistants, in priority order, each with its measured result: how many engines named the brand, which engines missed it, which competitors
were named instead, which sites the answers cited, and the page on the brand's site that should win it (or NONE).
Write one blog title per question that gives the brand the best chance to be named next time. Pick the angle from the result:
- not named and competitors named: a fair comparison or "how to choose" article for that exact need;
- not named and no brand named: the definitive answer or guide to the question;
- named on some engines only: a more specific, deeper angle (a use case, location, price or industry) than the obvious one.
Work in this order for each question. First choose primary_keyword: the 2-4 word phrase a buyer types, taken from the question
(e.g. "gohighlevel setup vadodara", "clinic whatsapp automation cost"). Then write the title so it STARTS with that exact phrase,
word for word (only the capitalisation may change): the article's SEO check looks for the exact phrase. Then 3-5 secondary_keywords
(close variants, the location, sub-topics) and 5-8 lsi_keywords (related terms and entities a full answer naturally uses).
Keywords are lowercase, never the brand.
Title: 50-65 characters in total, counted with spaces. Write it in normal title case with proper product names, even though the
keyword is lowercase (keyword "gohighlevel setup vadodara" -> title "GoHighLevel Setup Vadodara: How to Choose an Agency"). No clickbait, no year unless the question has one, no "best"/"No. 1"/"leading" claims about the brand.
Every blog is one of two categories: "transactional" when the buyer is ready to buy, book, hire or ask for a price now, otherwise
"commercial" (comparing options before buying). Pick one per question and fit the title to it.
Return {{"titles":[{{"n":1,"category":"commercial|transactional","primary_keyword":"","title":"starts with primary_keyword","secondary_keywords":[""],"lsi_keywords":[""],
"angle":"comparison|guide|how-to|pricing|local|list|case study","why":"one line citing the result in DATA"}}]}} with n = the question's n from DATA.""", 6000),
}


# cost cap: one generated batch is at most this many questions (each is later asked on every engine)
MAX_QUESTIONS = 20


@router.post("/api/visibility/playbook")
def vis_playbook(req: Request, body: dict = Body(...)):
    import onboard_routes  # lazy: onboard_routes imports this module

    kind = str(body.get("kind") or "")
    if kind not in PLAYBOOKS:
        raise HTTPException(422, f"kind must be one of: {', '.join(PLAYBOOKS)}")
    data = body.get("data") or {}
    blob = json.dumps(data, ensure_ascii=False)
    if len(blob) > 60_000:
        raise HTTPException(413, "Too much data for one playbook run; track fewer prompts or pick one run")
    task, max_tokens = PLAYBOOKS[kind]
    k = srv.keys_for(req)
    provider, mdl = onboard_routes.pick_llm(k, body.get("model"))
    msgs = [{"role": "system", "content": PLAYBOOK_RULES},
            {"role": "user", "content": task.format(count=max(10, min(int(body.get("count") or MAX_QUESTIONS), MAX_QUESTIONS))) + "\n\nDATA:\n" + blob}]
    out = llm_complete(k, provider, msgs, mdl, max_tokens=max_tokens, task="playbook_" + kind)
    return {"kind": kind, "result": onboard_routes.parse_json(out["text"]), "provider": out["provider"], "model": out["model"], "at": _now()}


@router.post("/api/visibility/questions")
def vis_questions(req: Request, body: dict = Body(...)):
    """Draft buyer-intent questions; with benchmark_id, also add them to that benchmark's queries (deduplicated)."""
    service, country = str(body.get("service") or "").strip()[:160], str(body.get("country") or "").strip()[:60]
    if not service or not country:
        raise HTTPException(422, "Give a service and a target country")
    out = generate_questions(srv.keys_for(req), service, country, max(5, min(int(body.get("count") or MAX_QUESTIONS), MAX_QUESTIONS)),
                             str(body.get("brand") or "").strip()[:120], [str(c)[:120] for c in body.get("competitors") or []][:15],
                             body.get("model"), str(body.get("mode") or "b2b").lower())
    if body.get("benchmark_id"):
        with _ws(_key(req)) as ws:
            bm = _bm(ws, body["benchmark_id"])
            have = {_qnorm(q) for q in bm["queries"]}
            new = [r["question"] for r in out["questions"] if _qnorm(r["question"]) not in have]
            bm["queries"] = (bm["queries"] + new)[:200]
            out["added_to_benchmark"] = len(new)
    return out


# ================================================================ 8. Reports (branded PDF, CSV)


def build_report(key: str, domain: str, days: int = 28, branding: dict | None = None) -> dict:
    ws = _read(key)
    site = ws["sites"].get(_domain(domain if "//" in domain else "https://" + domain))
    end = datetime.now(UTC).date()
    start = end - timedelta(days=days)
    metrics = []
    k = _keys_for_ws(key)
    if k.get("GSC_SITE") and (k.get("GSC_SERVICE_ACCOUNT") or k.get("GOOGLE_REFRESH_TOKEN")):
        try:
            rows = srv.gsc_query(k, start - timedelta(days=3), end - timedelta(days=3), [], row_limit=1)
            if rows:
                r = rows[0]
                metrics.append(
                    {
                        "totals": {
                            "clicks": int(r.get("clicks", 0)),
                            "impressions": int(r.get("impressions", 0)),
                            "ctr_pct": round(100 * r.get("ctr", 0), 2),
                            "avg_position": round(r.get("position", 0), 1),
                        },
                        "attribution_note": f"Google Search Console, {k['GSC_SITE']}, country filter {srv.country(k)}.",
                    }
                )
        except (HTTPException, httpx.HTTPError, KeyError, ValueError) as e:
            log.info("report: GSC unavailable: %s", getattr(e, "detail", e))
    done = sorted(
        [r for r in (site or {}).get("runs", {}).values() if r["state"] in ("completed", "partial")], key=lambda r: r["created_at"]
    )
    vis = []
    for bm in ws["benchmarks"]:
        s = benchmark_summary(bm)
        if s["engines"]:
            vis.append(
                {
                    "groups": [
                        {
                            "platform": g["platform"],
                            "model_version": g["model_version"],
                            "country": bm["country"],
                            "language": bm["language"],
                            "successful": g["answers"],
                            "query_coverage": g["query_coverage"],
                            "brands": {n: {"mention_rate": v["mention_rate"]} for n, v in g["brands"].items()},
                            "citation_sources": g["citation_sources"],
                        }
                        for g in s["engines"]
                    ],
                    "limitations": s["limitations"],
                }
            )
    actions = sorted(
        [f for f in (site or {}).get("findings", {}).values() if f["status"] in sve_findings.OPEN_STATES], key=lambda f: -f["priority"]
    )[:10]
    b = branding or {}
    return {
        "brand": b.get("brand") or domain,
        "site": {"domain": domain},
        "period": {"start": str(start), "end": str(end)},
        "claims": "Measured observations from this workspace. No ranking, traffic or AI-citation outcome is guaranteed.",
        "metrics": metrics,
        "technical": {"scorecard": done[-1]["scorecard"]} if done else {},
        "visibility": vis,
        "next_actions": [{"priority": f["priority"], "title": f["title"], "recommendation": f["recommendation"]} for f in actions],
        "attribution": "Technical health = indexable pages with no critical/high finding ÷ indexable pages crawled (ASV ruleset "
        f"{sve_rules.RULESET_VERSION}). AI visibility = share of recorded official-API answers naming the brand.",
        "branding": {"primary_color": b.get("primary_color") or "#1f4fd6", "footer": b.get("footer") or "Prepared with Papermark"},
    }


def generate_report(key: str, domain: str, fmt: str = "pdf", days: int = 28, branding: dict | None = None) -> dict:
    report = build_report(key, domain, days, branding)
    rid = _id("REP")
    if fmt == "pdf":
        data = sve_reports.render_pdf(report, (branding or {}).get("logo_base64"))
    else:
        data = json.dumps(report, indent=1, default=str).encode()
    db.fwrite(REPORT_DIR / f"{rid}.{fmt}", data)
    rec = {
        "id": rid,
        "domain": domain,
        "format": fmt,
        "at": _now(),
        "bytes": len(data),
        "period": report["period"],
        "health": ((report["technical"].get("scorecard") or {}).get("technical_health") or {}).get("value"),
    }
    with _ws(key) as ws:
        ws["reports"] = ([rec] + ws["reports"])[:200]
        _meter(ws, "reports")
    return rec


@router.post("/api/reports/generate")
def reports_generate(req: Request, domain: str = Body(...), format: str = Body("pdf"), days: int = Body(28), branding: dict = Body({})):
    if format not in ("pdf", "json"):
        raise HTTPException(422, "format must be pdf or json")
    return generate_report(_key(req), domain, format, max(7, min(days, 365)), branding)


@router.get("/api/reports")
def reports_list(req: Request):
    return {"reports": _read(_key(req))["reports"]}


@router.get("/api/reports/{rid}/file")
def reports_file(req: Request, rid: str):
    rec = next((r for r in _read(_key(req))["reports"] if r["id"] == rid), None)
    content = db.fread(REPORT_DIR / f"{rid}.{rec['format']}") if rec else None
    if content is None:
        raise HTTPException(404, "Report not found")
    media = "application/pdf" if rec["format"] == "pdf" else "application/json"
    return Response(
        content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{rec["domain"]}-{rid}.{rec["format"]}"'},
    )


# ================================================================ 9. Alerts (rules → channels + browser push)

ALERT_METRICS = {
    "health_below": "Technical health fell below the threshold (%)",
    "new_critical_high": "An audit found at least N new critical/high findings",
    "regressions": "An audit found at least N regressed findings",
    "audit_failed": "An audit failed",
    "mention_rate_below": "Brand mention rate in AI answers fell below the threshold (%)",
}


def _evaluate_alerts(ws: dict, *, domain: str | None = None, run: dict | None = None, benchmark: dict | None = None) -> list[dict]:
    fired = []
    for rule in ws["alert_rules"]:
        if not rule.get("enabled", True):
            continue
        m, t, msg = rule["metric"], float(rule.get("threshold") or 0), None
        if run and (not rule.get("domain") or rule["domain"] == domain):
            health = ((run.get("scorecard") or {}).get("technical_health") or {}).get("value")
            summary = (run.get("stats") or {}).get("findings") or {}
            if m == "audit_failed" and run["state"] == "failed":
                msg = f"Audit of {domain} failed: {run.get('error', '')}"
            elif m == "health_below" and health is not None and health < t:
                msg = f"{domain} technical health is {health}% (alert below {t:g}%)"
            elif m == "regressions" and summary.get("regressed", 0) >= max(t, 1):
                msg = f"{domain}: {summary['regressed']} finding(s) regressed after being resolved"
            elif m == "new_critical_high" and run.get("state") != "failed":
                new = sum(
                    1
                    for f in ws["sites"][domain]["findings"].values()
                    if f.get("first_seen_run") == run["id"] and f["severity"] in ("critical", "high")
                )
                if new >= max(t, 1):
                    msg = f"{domain}: {new} new critical/high finding(s)"
        if benchmark and m == "mention_rate_below" and (not rule.get("benchmark") or rule["benchmark"] == benchmark["id"]):
            rs = [
                o
                for o in benchmark["observations"]
                if o["run_id"] == (benchmark["runs"] or [{}])[0].get("id") and o["state"] == "succeeded"
            ]
            if rs:
                rate = round(100 * sum(o["brands"][benchmark["brand"]["name"]]["mentioned"] for o in rs) / len(rs), 1)
                if rate < t:
                    msg = f"{benchmark['brand']['name']} was named in {rate}% of AI answers (alert below {t:g}%)"
        if msg:
            alert = {"id": _id("AL"), "rule_id": rule["id"], "metric": m, "at": _now(), "message": msg, "deliveries": []}
            ws["alerts"] = ([alert] + ws["alerts"])[:500]
            fired.append(alert)
    return fired


def _push_send(key: str, title: str, body: str, event: str) -> list[dict]:
    subs = _read(key)["push"]
    if not subs:
        return []
    priv = _vapid_key()
    out, expired = [], []
    for s in subs:
        payload = json.dumps({"title": title[:120], "body": body[:300], "event": event}).encode()
        try:
            r = httpx.post(
                s["endpoint"],
                content=sve_cx.encrypt_push(payload, s["keys"]["p256dh"], s["keys"]["auth"]),
                timeout=20,
                headers={
                    "Authorization": _vapid_header(s["endpoint"], priv),
                    "Content-Encoding": "aes128gcm",
                    "TTL": "86400",
                    "Urgency": "normal",
                    "Content-Type": "application/octet-stream",
                },
            )
            state = "accepted" if r.status_code in (200, 201, 202) else "expired" if r.status_code in (404, 410) else "failed"
            out.append({"kind": "push", "state": state, "status": r.status_code})
            if state == "expired":
                expired.append(s["endpoint"])
        except (httpx.HTTPError, AppError) as e:
            out.append({"kind": "push", "state": "failed", "detail": str(e)[:200]})
    if expired:
        with _ws(key) as ws:
            ws["push"] = [s for s in ws["push"] if s["endpoint"] not in expired]
    return out


def _deliver_alerts(key: str, alerts: list[dict]) -> None:
    """Send fired alerts to every enabled alert channel (sve_routes) and to browser push subscriptions."""
    if not alerts:
        return
    with sve_routes._LOCK:
        channels = [dict(c) for c in sve_routes._ws(sve_routes._load_state(), key)["channels"] if c.get("enabled", True)]
    for a in alerts:
        for ch in channels:
            d = {
                "id": "DL-" + secrets.token_hex(4),
                "channel_id": ch["id"],
                "kind": ch["kind"],
                "at": _now(),
                "message": a["message"][:300],
            }
            if ch["kind"] == "email":
                d.update(state="queued_local", detail=f"Email alert formatted for {ch['config'].get('recipients')}")
            else:
                try:
                    with sve_routes._SimpleHTTP(15.0) as http:
                        res = sve_routes._run_sve(
                            sve_routes.sve_channels.send,
                            SimpleNamespace(kind=ch["kind"], config=ch["config"]),
                            {"secret": ch.get("secret")},
                            "measurement_alert",
                            a["message"],
                            {"source": "papermark"},
                            "Papermark",
                            http=http,
                        )
                    d.update(state="delivered", detail=res)
                except HTTPException as e:
                    d.update(state="failed", detail=e.detail)
            a["deliveries"].append({k: d[k] for k in ("channel_id", "kind", "state")})
            with sve_routes._LOCK:
                state = sve_routes._load_state()
                ws = sve_routes._ws(state, key)
                ws["deliveries"] = ([d] + ws["deliveries"])[:100]
                sve_routes._save_state(state)
        a["deliveries"] += _push_send(key, "Papermark alert", a["message"], a["metric"])
    with _ws(key) as ws:
        by_id = {a["id"]: a for a in alerts}
        for stored in ws["alerts"]:
            if stored["id"] in by_id:
                stored["deliveries"] = by_id[stored["id"]]["deliveries"]


@router.get("/api/alerts")
def alerts_list(req: Request):
    ws = _read(_key(req))
    return {"metrics": ALERT_METRICS, "rules": ws["alert_rules"], "alerts": ws["alerts"][:100]}


@router.post("/api/alerts/rules")
def alerts_rule_add(req: Request, metric: str = Body(...), threshold: float = Body(0), domain: str = Body(""), benchmark: str = Body("")):
    if metric not in ALERT_METRICS:
        raise HTTPException(422, f"metric must be one of {list(ALERT_METRICS)}")
    rule = {
        "id": _id("AR"),
        "metric": metric,
        "threshold": threshold,
        "domain": _domain("https://" + domain) if domain else "",
        "benchmark": benchmark,
        "enabled": True,
        "created_at": _now(),
    }
    with _ws(_key(req)) as ws:
        ws["alert_rules"].append(rule)
    return rule


@router.delete("/api/alerts/rules/{rid}")
def alerts_rule_delete(req: Request, rid: str):
    with _ws(_key(req)) as ws:
        before = len(ws["alert_rules"])
        ws["alert_rules"] = [r for r in ws["alert_rules"] if r["id"] != rid]
        if len(ws["alert_rules"]) == before:
            raise HTTPException(404, "Alert rule not found")
    return {"ok": True}


@router.post("/api/alerts/check")
def alerts_check(req: Request):
    """Re-evaluate every rule against the latest audit of each site and the latest run of each benchmark."""
    key = _key(req)
    fired = []
    with _ws(key) as ws:
        for d, site in ws["sites"].items():
            runs = sorted(site["runs"].values(), key=lambda r: r["created_at"])
            if runs:
                fired += _evaluate_alerts(ws, domain=d, run=runs[-1])
        for bm in ws["benchmarks"]:
            fired += _evaluate_alerts(ws, benchmark=bm)
    _deliver_alerts(key, fired)
    return {"fired": fired}


# ================================================================ 10. Scheduler (recurring audits, AI collection, reports, alerts)

SCHEDULE_KINDS = ("audit", "visibility", "report", "alerts", "rank", "rank_email", "backlinks", "index")
RANK_KINDS = ("rank", "rank_email", "backlinks", "index")  # run by rank_routes


def _run_schedule(key: str, s: dict) -> str:
    if s["kind"] in RANK_KINDS:
        import rank_routes

        return rank_routes.run_scheduled(key, s["kind"], s["target"])
    if s["kind"] == "audit":
        r = start_audit(key, s["target"], max_pages=s.get("max_pages", 50), wait=True)
        return f"{r['state']}: {r.get('pages', 0)} pages"
    if s["kind"] == "visibility":
        r = run_benchmark(key, s["target"])
        return f"{r['succeeded']}/{r['answers']} answers"
    if s["kind"] == "report":
        rec = generate_report(key, s["target"])
        fired = [
            {
                "id": _id("AL"),
                "rule_id": "schedule",
                "metric": "report_ready",
                "at": _now(),
                "deliveries": [],
                "message": f"Scheduled report for {s['target']} is ready ({rec['id']}).",
            }
        ]
        with _ws(key) as ws:
            ws["alerts"] = (fired + ws["alerts"])[:500]
        _deliver_alerts(key, fired)
        return f"report {rec['id']}"
    fired = []
    with _ws(key) as ws:
        for d, site in ws["sites"].items():
            runs = sorted(site["runs"].values(), key=lambda r: r["created_at"])
            if runs:
                fired += _evaluate_alerts(ws, domain=d, run=runs[-1])
    _deliver_alerts(key, fired)
    return f"{len(fired)} alert(s)"


def run_due(only: str | None = None) -> list[dict]:
    now = datetime.now(UTC)
    with _LOCK:
        due = [
            (key, dict(s))
            for key, ws in _load()["workspaces"].items()
            for s in ws.get("schedules", [])
            if (only and s["id"] == only) or (not only and s.get("enabled", True) and s["next_at"] <= now.isoformat(timespec="seconds"))
        ]
    results = []
    for key, s in due:
        try:
            detail, state = _run_schedule(key, s), "ok"
        except HTTPException as e:
            detail, state = str(e.detail), "failed"
        except Exception as e:  # one broken schedule must not stop the others
            log.exception("schedule %s failed", s["id"])
            detail, state = f"{type(e).__name__}: {e}", "failed"
        with _ws(key) as ws:
            for t in ws["schedules"]:
                if t["id"] == s["id"]:
                    t.update(
                        last_at=_now(),
                        last_state=state,
                        last_detail=detail[:300],
                        next_at=(datetime.now(UTC) + timedelta(hours=t["every_hours"])).isoformat(timespec="seconds"),
                    )
        results.append({"id": s["id"], "kind": s["kind"], "state": state, "detail": detail})
    return results


def _scheduler_loop() -> None:
    while True:
        try:
            run_due()
        except Exception:
            log.exception("scheduler tick failed")
        time.sleep(60)


def start_scheduler() -> None:
    """Called by server.py when run as the app server (not under tests)."""
    if os.environ.get("PAPERMARK_SCHEDULER", os.environ.get("GENRANQ_SCHEDULER", "1")) != "0":
        threading.Thread(target=_scheduler_loop, daemon=True, name="papermark-scheduler").start()


@router.get("/api/schedules")
def schedules_list(req: Request):
    return {"kinds": SCHEDULE_KINDS, "schedules": _read(_key(req))["schedules"]}


@router.post("/api/schedules")
def schedules_add(req: Request, kind: str = Body(...), target: str = Body(...), every_hours: int = Body(168), max_pages: int = Body(50)):
    if kind not in SCHEDULE_KINDS:
        raise HTTPException(422, f"kind must be one of {SCHEDULE_KINDS}")
    if not 1 <= every_hours <= 24 * 90:
        raise HTTPException(422, "every_hours must be 1–2160")
    key = _key(req)
    if kind == "visibility":
        _bm(_read(key), target)
    if kind in ("rank", "rank_email") and target not in (_read(key).get("rank") or {}).get("projects", {}):
        raise HTTPException(422, "Pick a rank tracker project")
    s = {
        "id": _id("SCH"),
        "kind": kind,
        "target": target.strip(),
        "every_hours": every_hours,
        "max_pages": max(1, min(max_pages, 500)),
        "enabled": True,
        "created_at": _now(),
        "next_at": _now(),
        "last_at": None,
        "last_state": None,
    }
    with _ws(key) as ws:
        ws["schedules"].append(s)
    return s


@router.post("/api/schedules/{sid}/toggle")
def schedules_toggle(req: Request, sid: str):
    with _ws(_key(req)) as ws:
        s = next((x for x in ws["schedules"] if x["id"] == sid), None)
        if not s:
            raise HTTPException(404, "Schedule not found")
        s["enabled"] = not s.get("enabled", True)
        return s


@router.delete("/api/schedules/{sid}")
def schedules_delete(req: Request, sid: str):
    with _ws(_key(req)) as ws:
        ws["schedules"] = [s for s in ws["schedules"] if s["id"] != sid]
    return {"ok": True}


@router.post("/api/schedules/{sid}/run")
def schedules_run_now(req: Request, sid: str):
    if not any(s["id"] == sid for s in _read(_key(req))["schedules"]):
        raise HTTPException(404, "Schedule not found")
    return {"results": run_due(only=sid)}


# ================================================================ 11. Browser push (VAPID, generated on first use)


def _vapid_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    pem = db.fget_or_create(VAPID_FILE, lambda: ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return serialization.load_pem_private_key(pem, None)


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _vapid_public(priv) -> str:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return _b64u(priv.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))


def _vapid_header(endpoint: str, priv) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    p = urlsplit(endpoint)
    head = _b64u(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    claims = _b64u(
        json.dumps({"aud": f"{p.scheme}://{p.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": "mailto:alerts@localhost"}).encode()
    )
    r, s = decode_dss_signature(priv.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{claims}.{_b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={_vapid_public(priv)}"


@router.get("/api/push/key")
def push_key(req: Request):
    return {"public_key": _vapid_public(_vapid_key()), "subscriptions": len(_read(_key(req))["push"])}


@router.post("/api/push/subscribe")
def push_subscribe(req: Request, endpoint: str = Body(...), keys: dict = Body(...)):
    if not sve_cx._push_host_ok(endpoint) or len(endpoint) > 1000:
        raise HTTPException(422, "Unsupported push service")
    try:
        if len(sve_cx._unb64u(keys.get("p256dh", ""))) != 65 or len(sve_cx._unb64u(keys.get("auth", ""))) != 16:
            raise ValueError
    except (ValueError, TypeError) as e:
        raise HTTPException(422, "Invalid push subscription keys") from e
    with _ws(_key(req)) as ws:
        ws["push"] = [s for s in ws["push"] if s["endpoint"] != endpoint] + [
            {
                "endpoint": endpoint,
                "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]},
                "at": _now(),
                "agent": req.headers.get("user-agent", "")[:200],
            }
        ]
        return {"ok": True, "subscriptions": len(ws["push"])}


@router.post("/api/push/unsubscribe")
def push_unsubscribe(req: Request, endpoint: str = Body(..., embed=True)):
    with _ws(_key(req)) as ws:
        ws["push"] = [s for s in ws["push"] if s["endpoint"] != endpoint]
    return {"ok": True}


@router.post("/api/push/test")
def push_test(req: Request):
    res = _push_send(_key(req), "Papermark", "Browser alerts are working.", "test")
    if not res:
        raise HTTPException(409, "No browser is subscribed yet — enable alerts in this browser first")
    return {"results": res}


# ================================================================ 12. Workspace backup (tasks, approvals, settings) and approvals log


def _snap_path(key: str) -> Path:
    return SNAP_DIR / f"{hashlib.sha256(key.encode()).hexdigest()[:24]}.json"


@router.put("/api/workspace/snapshot")
async def snapshot_put(req: Request):
    raw = await req.body()
    if len(raw) > 25_000_000:
        raise HTTPException(413, "Workspace snapshot is larger than 25 MB")
    try:
        body = json.loads(raw)
    except ValueError as e:
        raise HTTPException(422, "Send JSON {data, base_version}") from e
    if not isinstance(body, dict) or not isinstance(body.get("data"), dict):
        raise HTTPException(422, "Send JSON {data, base_version}")
    path = _snap_path(_key(req))
    with _LOCK:
        cur = json.loads(db.fread(path) or b'{"version": 0}')
        if body.get("base_version") is not None and int(body["base_version"]) != cur["version"] and not body.get("force"):
            raise HTTPException(409, f"The server copy changed (version {cur['version']}); reload it before saving")
        rec = {"version": cur["version"] + 1, "updated_at": _now(), "bytes": len(raw), "data": body["data"]}
        db.fwrite(path, json.dumps(rec).encode())
    return {"version": rec["version"], "updated_at": rec["updated_at"], "bytes": rec["bytes"]}


@router.get("/api/workspace/snapshot")
def snapshot_get(req: Request, meta: bool = False):
    raw = db.fread(_snap_path(_key(req)))
    if raw is None:
        if meta:
            return None  # "is there a backup?" is a normal question, not an error
        raise HTTPException(404, "No server copy of this workspace yet")
    rec = json.loads(raw)
    return {k: v for k, v in rec.items() if k != "data"} if meta else rec


@router.post("/api/approvals")
def approvals_add(
    req: Request,
    item_id: str = Body(...),
    title: str = Body(""),
    decision: str = Body(...),
    reason: str = Body(""),
    actor: str = Body("operator"),
):
    if decision not in ("approved", "rejected", "changes_requested"):
        raise HTTPException(422, "decision must be approved, rejected or changes_requested")
    rec = {
        "id": _id("APR"),
        "item_id": item_id[:80],
        "title": title[:300],
        "decision": decision,
        "reason": reason[:1000],
        "actor": actor[:80],
        "at": _now(),
    }
    key = _key(req)
    with _ws(key) as ws:
        ws["approvals"] = ([rec] + ws["approvals"])[:2000]
    _sve_audit(key, f"approval.{decision}", {"item": rec["item_id"], "title": rec["title"][:120]})
    return rec


@router.get("/api/approvals")
def approvals_list(req: Request, item_id: str = ""):
    rows = _read(_key(req))["approvals"]
    return {"approvals": [r for r in rows if not item_id or r["item_id"] == item_id][:500]}


# ================================================================ 13. Billing records (live billing disabled: nothing is charged)

PLANS = {
    "starter": {"price_usd": 49, "audits": 20, "audit_pages": 4_000, "ai_answers": 500},
    "growth": {"price_usd": 149, "audits": 100, "audit_pages": 50_000, "ai_answers": 3_000},
    "agency": {"price_usd": 399, "audits": 500, "audit_pages": 250_000, "ai_answers": 15_000},
}
LIVE_BILLING = False  # ponytail: records only; wire a payment provider here when billing goes live


@router.get("/api/billing")
def billing_get(req: Request):
    ws = _read(_key(req))
    plan = ws["billing"].get("plan", "starter")
    month = datetime.now(UTC).strftime("%Y-%m")
    used = ws["usage"].get(month, {})
    limits = PLANS[plan]
    return {
        "live_billing": LIVE_BILLING,
        "plan": plan,
        "plans": PLANS,
        "month": month,
        "usage": used,
        "usage_history": ws["usage"],
        "over_limit": [m for m in ("audits", "audit_pages", "ai_answers") if used.get(m, 0) > limits[m]],
        "discount_pct": ws["billing"].get("discount_pct", 0),
        "invoices": ws["invoices"],
        "refunds": ws["refunds"],
        "partner_codes": ws["partner_codes"],
    }


@router.post("/api/billing/plan")
def billing_plan(req: Request, plan: str = Body(..., embed=True)):
    if plan not in PLANS:
        raise HTTPException(422, f"plan must be one of {list(PLANS)}")
    with _ws(_key(req)) as ws:
        ws["billing"]["plan"] = plan
    return {"plan": plan}


@router.post("/api/billing/invoices")
def billing_invoice(req: Request, month: str = Body("", embed=True)):
    with _ws(_key(req)) as ws:
        month = month or datetime.now(UTC).strftime("%Y-%m")
        if not re.fullmatch(r"\d{4}-\d{2}", month):
            raise HTTPException(422, "month must be YYYY-MM")
        plan = ws["billing"].get("plan", "starter")
        disc = ws["billing"].get("discount_pct", 0)
        amount = round(PLANS[plan]["price_usd"] * (1 - disc / 100), 2)
        inv = {
            "id": _id("INV"),
            "month": month,
            "plan": plan,
            "amount_usd": amount,
            "discount_pct": disc,
            "usage": ws["usage"].get(month, {}),
            "state": "draft",
            "created_at": _now(),
            "note": "Live billing is disabled: this invoice is a record and was not charged.",
        }
        ws["invoices"].insert(0, inv)
        return inv


@router.post("/api/billing/refunds")
def billing_refund(req: Request, invoice_id: str = Body(...), reason: str = Body(...)):
    if len(reason.strip()) < 5:
        raise HTTPException(422, "Describe the refund reason")
    with _ws(_key(req)) as ws:
        if not any(i["id"] == invoice_id for i in ws["invoices"]):
            raise HTTPException(404, "Invoice not found")
        ref = {
            "id": _id("RF"),
            "invoice_id": invoice_id,
            "reason": reason[:1000],
            "state": "requested",
            "at": _now(),
            "note": "Recorded for review. Live billing is disabled, so no money moves.",
        }
        ws["refunds"].insert(0, ref)
        return ref


@router.post("/api/billing/partner-codes")
def billing_partner_add(req: Request, code: str = Body(...), discount_pct: int = Body(10), partner: str = Body("")):
    if not re.fullmatch(r"[A-Z0-9-]{4,24}", code.upper()) or not 1 <= discount_pct <= 50:
        raise HTTPException(422, "Code: 4–24 letters/digits/dashes; discount 1–50%")
    with _ws(_key(req)) as ws:
        if any(c["code"] == code.upper() for c in ws["partner_codes"]):
            raise HTTPException(409, "That code exists")
        rec = {"code": code.upper(), "discount_pct": discount_pct, "partner": partner[:120], "redemptions": 0, "created_at": _now()}
        ws["partner_codes"].append(rec)
        return rec


@router.post("/api/billing/partner-codes/redeem")
def billing_partner_redeem(req: Request, code: str = Body(..., embed=True)):
    with _ws(_key(req)) as ws:
        rec = next((c for c in ws["partner_codes"] if c["code"] == code.upper()), None)
        if not rec:
            raise HTTPException(404, "Unknown partner code")
        rec["redemptions"] += 1
        ws["billing"].update(discount_pct=rec["discount_pct"], partner_code=rec["code"])
        return {"discount_pct": rec["discount_pct"], "code": rec["code"]}
