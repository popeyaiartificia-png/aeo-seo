"""ASV (sve) feature parity routes for Papermark Growth OS.

Imports and reuses the tested `sve` engine modules directly (tools, rendering,
cms_automation, catalog_extras, channels, search_data, integrations, auth, aeo,
parse, net) and persists workspace governance state in data/workspace_state.json.
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import html as html_lib
import json
import os
import re
import secrets
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import accounts
import db
from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response

from sve import auth as sve_auth
from sve import catalog_extras as sve_cx
from sve import channels as sve_channels
from sve import cms_automation as sve_cms
from sve import crawler as sve_crawler
from sve import integrations as sve_int
from sve import parse as sve_parse
from sve import rendering as sve_render
from sve import search_data as sve_sd
from sve import tools as sve_tools
from sve.errors import AppError
from sve.net import Fetcher, normalize_url

router = APIRouter()
srv = None  # set by server.py

HERE = Path(__file__).parent
STATE_FILE = HERE / "data" / "workspace_state.json"
_LOCK = threading.Lock()
_TL = threading.local()

AI_REFERRERS = (
    "chatgpt.com",
    "chat.openai.com",
    "perplexity.ai",
    "gemini.google.com",
    "claude.ai",
    "copilot.microsoft.com",
    "bing.com/chat",
    "you.com",
    "phind.com",
    "deepseek.com",
    "grok.com",
    "meta.ai",
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _fx() -> Fetcher:
    if not hasattr(_TL, "f"):
        _TL.f = Fetcher("VantageBot/1.0 (+SEO audit run by the site owner)")
    return _TL.f


def _run_sve(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except sve_tools.ToolError as exc:
        raise HTTPException(422, str(exc)) from exc
    except AppError as exc:
        raise HTTPException(getattr(exc, "status", 400), getattr(exc, "message", str(exc))) from exc


def _load_state() -> dict:
    if db.enabled():
        data = db.load("governance", STATE_FILE) or {}
        for k, v in (("workspaces", {}), ("shares", {}), ("directory", {}), ("public_leads", [])):
            data.setdefault(k, v)
        return data
    if not STATE_FILE.exists():
        return {"workspaces": {}, "shares": {}, "directory": {}, "public_leads": []}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        data.setdefault("workspaces", {})
        data.setdefault("shares", {})
        data.setdefault("directory", {})
        data.setdefault("public_leads", [])
        return data
    except (OSError, json.JSONDecodeError):
        return {"workspaces": {}, "shares": {}, "directory": {}, "public_leads": []}


def _save_state(state: dict) -> None:
    if db.enabled():
        return db.save("governance", state)
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, default=str), encoding="utf-8")
    tmp.replace(STATE_FILE)


FREE_AUDIT_WORKSPACE = "free::audit"


def _ws_key(req: Request) -> str:
    co, pr = srv.ids(req)
    key = f"{co or 'default'}::{pr or 'default'}"
    if key == FREE_AUDIT_WORKSPACE:
        raise HTTPException(404, "Workspace not found")
    return key


def _ws(state: dict, key: str) -> dict:
    ws = state["workspaces"].setdefault(key, {})
    ws.setdefault("verification", {})
    ws.setdefault("pauses", {"crawls": False, "publishing": False, "ai_runs": False, "reason": "", "updated_at": None})
    ws.setdefault("api_keys", [])
    ws.setdefault("channels", [])
    ws.setdefault("deliveries", [])
    ws.setdefault("social_feeds", [])
    ws.setdefault("brand_facts", [])
    ws.setdefault("prohibited_claims", [])
    ws.setdefault("leads", [])
    ws.setdefault("lead_policy", {"capture_enabled": True, "require_consent": True, "webhook_url": ""})
    ws.setdefault("wp_snapshots", [])
    ws.setdefault("metadata_rules", [])
    ws.setdefault("audit_chain", [])
    ws.setdefault("mfa", {"enabled": False, "secret": None, "last_step": -1})
    ws.setdefault("ga4_attribution", {"model": "data_driven", "lookback_days": 90, "key_events": ["generate_lead", "purchase"]})
    return ws


def _append_audit(ws: dict, action: str, actor: str = "operator", detail: dict | None = None) -> dict:
    chain = ws.setdefault("audit_chain", [])
    prev_hash = chain[-1]["hash"] if chain else "0" * 64
    entry = {
        "seq": len(chain) + 1,
        "at": _now(),
        "actor": actor[:80],
        "action": action,
        "detail": detail or {},
        "prev_hash": prev_hash,
    }
    payload = json.dumps(entry, sort_keys=True, separators=(",", ":"), default=str)
    entry["hash"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    chain.append(entry)
    if len(chain) > 1000:
        del chain[:-1000]
    return entry


def _verify_chain(chain: list[dict]) -> dict:
    prev = "0" * 64
    for idx, item in enumerate(chain):
        check = {k: item[k] for k in ("seq", "at", "actor", "action", "detail", "prev_hash") if k in item}
        expected = hashlib.sha256(json.dumps(check, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()
        if item.get("prev_hash") != prev or item.get("hash") != expected:
            return {"valid": False, "checked": idx + 1, "broken_at": item.get("seq", idx + 1)}
        prev = item["hash"]
    return {"valid": True, "checked": len(chain), "head_hash": prev}


class _SimpleHTTP:
    """The client for providers, webhooks and WordPress: sve's AdapterHTTP (public HTTPS on 443 only, IP pinned, no
    redirects), so a user-set URL can't reach this server's network. A failure is a 502 that never echoes the reply."""

    def __init__(self, timeout: float = 30.0):
        self._http = sve_int.AdapterHTTP(timeout=timeout)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._http.close()

    def close(self):
        self._http.close()

    def request(self, method: str, url: str, **kwargs):
        try:
            return self._http.request(method, url, **kwargs)
        except sve_int.ProviderFailure as e:
            raise HTTPException(502, f"Provider: {e}") from None


def _dfs_conn(k: dict) -> SimpleNamespace:
    login = srv.need(k, "DATAFORSEO_LOGIN")
    password = srv.need(k, "DATAFORSEO_PASSWORD")
    raw_locs = k.get("DATAFORSEO_LOCATIONS") or "US=2840,AU=2036,IN=2356,GB=2826,CA=2124"
    codes = {}
    for part in re.split(r"[\n,;]+", raw_locs):
        if "=" in part:
            c, code = part.split("=", 1)
            if c.strip() and code.strip().isdigit():
                codes[c.strip().upper()] = code.strip()
    return SimpleNamespace(
        id="dfs",
        provider="dataforseo",
        revoked_at=None,
        config={"location_codes": codes},
        _secrets={"login": login, "password": password},
    )


def _patch_dfs_secrets(monkey_k: dict):
    """Build a temporary DataForSEO caller using sve_sd helpers without DB models."""
    conn = _dfs_conn(monkey_k)
    token = base64.b64encode(f"{conn._secrets['login']}:{conn._secrets['password']}".encode()).decode()

    def call(path: str, task: dict) -> dict:
        with _SimpleHTTP(45.0) as http:
            body = http.request("POST", f"{sve_sd.DFS}/{path}", headers={"Authorization": f"Basic {token}"}, json=[task]).json()
        t = (body.get("tasks") or [{}])[0]
        if t.get("status_code") != 20000:
            raise HTTPException(502, f"DataForSEO task failed: {t.get('status_code')} {t.get('status_message', '')}"[:300])
        return (t.get("result") or [{}])[0] or {}

    return conn, call


# ================================================================ 1. Free SEO Tools (48 utilities)


@router.get("/api/sve/tools")
def list_tools():
    groups: dict[str, list[dict]] = {}
    for slug, spec in sve_tools.TOOLS.items():
        groups.setdefault(spec["category"], []).append(
            {
                "name": slug,
                "category": spec["category"],
                "title": spec["title"],
                "fields": spec["fields"],
                "network": spec["network"],
                "help": spec.get("help", ""),
            }
        )
    return {"total": len(sve_tools.TOOLS), "groups": groups}


@router.post("/api/sve/tools/{name}")
def execute_tool(name: str, values: dict = Body(default={}), req: Request = None):
    if name not in sve_tools.TOOLS:
        raise HTTPException(404, f"Unknown tool: {name}")
    # this workspace's YouTube / Safe Browsing keys go with this call only (the server's env is the fallback)
    k = srv.keys_for(req) if req is not None else {}
    keys = {n: k[n] for n in ("SVE_YOUTUBE_API_KEY", "SVE_SAFE_BROWSING_API_KEY") if k.get(n)}
    return {"tool": name, "result": _run_sve(sve_tools.run_tool, name, values, fetcher=_fx(), keys=keys)}


# ================================================================ 2. JS-Rendered vs Raw HTML Diff


@router.get("/api/sve/render-diff")
def render_diff(url: str):
    u = normalize_url(url)
    if not u:
        raise HTTPException(422, "Invalid URL")
    p = urlsplit(u)
    origin = f"{p.scheme}://{p.netloc}"
    rb, _ = sve_crawler.load_robots(_fx(), origin)
    if not rb.can_fetch("papermarkbot", u):
        raise HTTPException(403, "robots.txt disallows this URL")
    r = _fx().follow(u)
    if r.blocked:
        raise HTTPException(400, r.error)
    if r.error:
        raise HTTPException(502, r.error)
    raw = sve_parse.extract(r.body, r.url, r.headers, r.charset)
    rendered = sve_render.render_page(r.url, r.body, _fx(), rb)
    return {
        "url": r.url,
        "status": r.status,
        "raw": {
            "title": raw.get("title"),
            "meta_description": raw.get("meta_description"),
            "h1": raw.get("h1"),
            "word_count": raw.get("word_count"),
            "links": len(raw.get("links") or []),
            "jsonld_types": raw.get("jsonld_types"),
            "canonicals": raw.get("canonicals"),
            "noindex": raw.get("noindex"),
            "js_shell": raw.get("js_shell"),
        },
        "rendered": rendered,
    }


# ================================================================ 3. Site Verification & Host Scope


SITE_VERIFICATION_NAMES = ("papermark", "vantage", "genranq")


def _verify_token(ws_key: str, domain: str) -> str:
    return hashlib.sha256(f"{ws_key}:{domain}".encode("utf-8")).hexdigest()[:24]


@router.get("/api/sve/verify-site")
def verify_site_info(req: Request, domain: str):
    host = _run_sve(sve_tools.host_of, domain)
    token = _verify_token(_ws_key(req), host)
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        rec = ws["verification"].get(host) or {}
    return {
        "domain": host,
        "token": token,
        "scope_hosts": sorted(sve_crawler.scope_hosts(host)),
        "methods": {
            "meta": f'<meta name="papermark-site-verification" content="{token}">',
            "file": {"url": f"https://{host}/.well-known/papermark-verify.txt", "content": token},
            "dns_txt": {"host": host, "record": f"papermark-site-verification={token}"},
        },
        "verified": bool(rec.get("verified_at")),
        "record": rec,
    }


@router.post("/api/sve/verify-site")
def verify_site_check(req: Request, domain: str = Body(...), method: str = Body("meta")):
    host = _run_sve(sve_tools.host_of, domain)
    token = _verify_token(_ws_key(req), host)
    matched = False
    detail = ""
    if method == "meta":
        r = _fx().follow(f"https://{host}/", max_bytes=1_000_000)
        html_txt = r.body.decode(r.charset or "utf-8", errors="replace") if r.status == 200 else ""
        matched = token in html_txt and any(f"{name}-site-verification" in html_txt for name in SITE_VERIFICATION_NAMES)
        detail = f"HTTP {r.status}"
    elif method == "file":
        for name in SITE_VERIFICATION_NAMES:
            r = _fx().follow(f"https://{host}/.well-known/{name}-verify.txt", max_bytes=10_000)
            matched = r.status == 200 and r.body.decode("utf-8", errors="replace").strip() == token
            detail = f"HTTP {r.status}"
            if matched:
                break
    elif method == "dns_txt":
        dns_res = _run_sve(sve_tools.dns_lookup, host, "TXT")
        txts = [x.strip('"') for x in (dns_res.get("records") or {}).get("TXT", [])]
        matched = any(f"{name}-site-verification={token}" in txts for name in SITE_VERIFICATION_NAMES)
        detail = f"TXT records checked: {len(txts)}"
    else:
        raise HTTPException(422, "method must be meta, file, or dns_txt")
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        if matched:
            ws["verification"][host] = {"verified_at": _now(), "method": method, "token": token, "detail": detail}
            _append_audit(ws, "site.verified", detail={"domain": host, "method": method})
            _save_state(state)
    return {"domain": host, "method": method, "verified": matched, "detail": detail}


# ================================================================ 4. CMS Bulk Metadata, Multi-Platform Export & WP Rollback


@router.post("/api/sve/cms/preview")
def cms_preview(
    site_name: str = Body(...),
    field: str = Body("seo_title"),
    template: str = Body(...),
    preserve_existing: bool = Body(True),
    items: list[dict] = Body(default=[]),
):
    if field not in sve_cms.FIELDS:
        raise HTTPException(422, f"field must be one of {sorted(sve_cms.FIELDS)}")
    limit = sve_cms.FIELDS[field]["max"]
    rows = []
    for item in items[:500]:
        vars_map = {"site_name": site_name, **(item.get("variables") or {}), **{k: v for k, v in item.items() if isinstance(v, str | int | float)}}
        proposed, missing = sve_cms.render(template, vars_map, limit)
        if field == "slug" and proposed:
            proposed = sve_tools.slugify(proposed)["slug"]
        current = str(item.get(field) or item.get("current") or "")
        action = (
            "skip_preserved"
            if preserve_existing and current
            else "skip_missing_variables"
            if missing or not proposed
            else "unchanged"
            if current == proposed
            else "change"
        )
        rows.append(
            {
                "id": item.get("id") or item.get("url") or item.get("handle"),
                "handle": item.get("handle") or item.get("slug") or "",
                "url": item.get("url") or "",
                "title": item.get("title") or item.get("product_name") or "",
                "field": field,
                "current": current,
                "proposed": proposed,
                "missing_variables": missing,
                "action": action,
            }
        )
    summary = {k: sum(r["action"] == k for r in rows) for k in ("change", "unchanged", "skip_preserved", "skip_missing_variables")}
    digest = hashlib.sha256(json.dumps([field, template, rows], sort_keys=True, default=str).encode()).hexdigest()
    return {"field": field, "template": template, "summary": summary, "preview_digest": digest, "rows": rows}


@router.post("/api/sve/cms/export")
def cms_export(platform: str = Body(...), rows: list[dict] = Body(...)):
    if platform not in ("shopify", "webflow", "prestashop", "custom_php"):
        raise HTTPException(422, "platform must be shopify, webflow, prestashop, or custom_php")
    normalized = [
        {
            "id": r.get("id") or "",
            "handle": r.get("handle") or r.get("url") or "",
            "url": r.get("url") or "",
            "field": r.get("field") or "seo_title",
            "proposed": r.get("proposed") or "",
            "action": r.get("action") or "change",
        }
        for r in rows[:2000]
    ]
    payload, media = _run_sve(sve_cms.export_file, platform, normalized)
    ext = "php" if platform == "custom_php" else "csv"
    return {"platform": platform, "filename": f"papermark-{platform}-metadata.{ext}", "media_type": media, "content": payload}


@router.get("/api/sve/wp/snapshots")
def wp_snapshots(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        return {"snapshots": ws["wp_snapshots"][:50]}


@router.post("/api/sve/wp/publish")
def wp_publish(
    req: Request,
    resource_type: str = Body("posts"),
    resource_id: int = Body(...),
    title: str | None = Body(None),
    meta_title: str | None = Body(None),
    meta_description: str | None = Body(None),
    canary: bool = Body(True),
):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        if ws["pauses"].get("publishing"):
            raise HTTPException(409, "Publishing is currently paused by workspace governance")
    k = srv.keys_for(req)
    base = srv.wp_base(k)
    auth_pair = (srv.need(k, "WP_USER"), srv.need(k, "WP_APP_PASSWORD"))
    if resource_type not in ("posts", "pages", "products"):
        raise HTTPException(422, "resource_type must be posts, pages, or products")
    api_path = "wc/v3/products" if resource_type == "products" else f"wp/v2/{resource_type}"
    endpoint = f"{base}/wp-json/{api_path}/{resource_id}"
    with _SimpleHTTP(30.0) as http:
        before = http.request("GET", endpoint, auth=auth_pair, params={"context": "edit"}).json()
        snap_payload = {
            "title": (before.get("title") or {}).get("raw") if isinstance(before.get("title"), dict) else before.get("name"),
            "meta": before.get("meta") or {},
        }
        patch: dict = {}
        if title is not None:
            patch["title" if resource_type != "products" else "name"] = title
        meta_patch = {}
        if meta_title is not None:
            meta_patch["_yoast_wpseo_title"] = meta_title
        if meta_description is not None:
            meta_patch["_yoast_wpseo_metadesc"] = meta_description
        if meta_patch:
            patch["meta"] = meta_patch
        if not patch:
            raise HTTPException(422, "Provide title, meta_title, or meta_description to update")
        after = http.request("POST", endpoint, auth=auth_pair, json=patch).json()
        readback = http.request("GET", endpoint, auth=auth_pair, params={"context": "edit"}).json()
    snap = {
        "id": "WPS-" + secrets.token_hex(4),
        "at": _now(),
        "resource_type": resource_type,
        "resource_id": resource_id,
        "canary": canary,
        "before": snap_payload,
        "patch": patch,
        "verified": bool(readback.get("id") == resource_id),
        "rolled_back_at": None,
        "link": after.get("link") or after.get("permalink") or "",
    }
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["wp_snapshots"].insert(0, snap)
        ws["wp_snapshots"] = ws["wp_snapshots"][:100]
        _append_audit(ws, "wp.published", detail={"snapshot": snap["id"], "resource": f"{resource_type}/{resource_id}"})
        _save_state(state)
    return snap


@router.post("/api/sve/wp/rollback/{snapshot_id}")
def wp_rollback(req: Request, snapshot_id: str):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        snap = next((x for x in ws["wp_snapshots"] if x["id"] == snapshot_id), None)
        if not snap:
            raise HTTPException(404, "Snapshot not found")
        if snap.get("rolled_back_at"):
            return snap
    k = srv.keys_for(req)
    base = srv.wp_base(k)
    auth_pair = (srv.need(k, "WP_USER"), srv.need(k, "WP_APP_PASSWORD"))
    rt = snap["resource_type"]
    api_path = "wc/v3/products" if rt == "products" else f"wp/v2/{rt}"
    restore = {}
    if snap["before"].get("title") is not None:
        restore["title" if rt != "products" else "name"] = snap["before"]["title"]
    if snap["before"].get("content") is not None:  # schema/content publishes snapshot the whole body
        restore["content"] = snap["before"]["content"]
    if snap["before"].get("meta"):
        restore["meta"] = {k_: v for k_, v in snap["before"]["meta"].items() if k_ in ("_yoast_wpseo_title", "_yoast_wpseo_metadesc", "rank_math_title", "rank_math_description")}
    with _SimpleHTTP(30.0) as http:
        http.request("POST", f"{base}/wp-json/{api_path}/{snap['resource_id']}", auth=auth_pair, json=restore)
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        target = next(x for x in ws["wp_snapshots"] if x["id"] == snapshot_id)
        target["rolled_back_at"] = _now()
        _append_audit(ws, "wp.rolled_back", detail={"snapshot": snapshot_id})
        _save_state(state)
        return target


# ================================================================ 5. Site Migration Planner & Redirect Verifier


@router.post("/api/sve/migration/plan")
def migration_plan(old: list[dict] = Body(...), new: list[dict] = Body(...)):
    if not old or not new:
        raise HTTPException(422, "Provide both old and new URL lists")
    return _run_sve(sve_cms.plan_migration, old[:5000], new[:5000])


@router.post("/api/sve/migration/verify")
def migration_verify(redirects: list[dict] = Body(...), new_sitemap_urls: list[str] | None = Body(None)):
    sm = set(new_sitemap_urls) if new_sitemap_urls else None
    return _run_sve(sve_cms.verify_migration, redirects[:200], _fx(), sm)


# ================================================================ 6. User-Owned File Studio (Image Optimizer, CSV<->JSON, OCR)


@router.post("/api/sve/files/optimize-image")
async def files_optimize_image(
    file: UploadFile = File(...),
    fmt: str = Form("webp"),
    max_width: int = Form(1600),
    quality: int = Form(82),
):
    data = await file.read()
    if len(data) > 5_000_000:
        raise HTTPException(422, "File too large (max 5 MB)")
    return _run_sve(sve_cx.optimize_image, data, fmt.lower(), max_width, quality)


@router.post("/api/sve/files/convert-table")
async def files_convert_table(file: UploadFile = File(...), direction: str = Form("csv_to_json")):
    data = await file.read()
    if len(data) > 5_000_000:
        raise HTTPException(422, "File too large (max 5 MB)")
    return _run_sve(sve_cx.convert_table, data, direction)


@router.post("/api/sve/files/ocr")
async def files_ocr(file: UploadFile = File(...), language: str = Form("eng")):
    data = await file.read()
    if len(data) > 5_000_000:
        raise HTTPException(422, "File too large (max 5 MB)")
    return _run_sve(sve_cx.ocr_image, data, language)


# ================================================================ 7. Authorized Search Data & Off-Page Adapters


@router.post("/api/sve/search/dataforseo")
def search_dataforseo(req: Request, body: dict = Body(...)):
    k = srv.keys_for(req)
    conn, call = _patch_dfs_secrets(k)
    mode = body.get("mode", "keywords")
    country = (body.get("country") or srv.country(k) or "US").upper()
    language = body.get("language") or "en"
    loc_code = int((conn.config.get("location_codes") or {}).get(country) or 2840)

    if mode == "keywords":
        seed = str(body.get("seed") or "").strip()
        if not seed:
            raise HTTPException(422, "Enter a seed keyword")
        r = call(
            "dataforseo_labs/google/keyword_suggestions/live",
            {"keyword": seed, "location_code": loc_code, "language_code": language, "limit": 100, "include_serp_info": False, "include_seed_keyword": True},
        )
        rows = [(r.get("seed_keyword_data") or {}) | {"keyword": seed}] if r.get("seed_keyword_data") else []
        rows += r.get("items") or []
        return {
            "mode": mode,
            "provider": "DataForSEO Labs",
            "note": sve_sd.PROVIDER_NOTE,
            "keywords": [
                {
                    "keyword": i.get("keyword"),
                    "search_volume": (i.get("keyword_info") or {}).get("search_volume"),
                    "cpc": (i.get("keyword_info") or {}).get("cpc"),
                    "competition": (i.get("keyword_info") or {}).get("competition_level"),
                    "difficulty": (i.get("keyword_properties") or {}).get("keyword_difficulty"),
                    "intent": (i.get("search_intent_info") or {}).get("main_intent"),
                }
                for i in rows
            ],
        }
    if mode == "serp":
        kw = str(body.get("keyword") or "").strip()
        domain = sve_sd._host(body.get("domain") or "")
        device = body.get("device") or "desktop"
        if not kw:
            raise HTTPException(422, "Enter a keyword")
        r = call(
            "serp/google/organic/live/advanced",
            {"keyword": kw, "location_code": loc_code, "language_code": language, "device": device, "depth": 100},
        )
        items = r.get("items") or []
        organic = [i for i in items if i.get("type") == "organic"]
        mine = [i for i in organic if domain and (sve_sd._host(i.get("url", "")) == domain or sve_sd._host(i.get("url", "")).endswith("." + domain))]
        return {
            "mode": mode,
            "keyword": kw,
            "domain": domain,
            "position": mine[0].get("rank_group") if mine else None,
            "url": mine[0].get("url") if mine else None,
            "serp_features": sorted({i.get("type") for i in items} - {"organic"}),
            "top_10": [{"position": i.get("rank_group"), "domain": sve_sd._host(i.get("url", "")), "url": i.get("url"), "title": i.get("title")} for i in organic[:10]],
        }
    if mode == "competitors":
        domain = sve_sd._host(body.get("domain") or "")
        if not domain:
            raise HTTPException(422, "Enter a domain")
        r = call(
            "dataforseo_labs/google/competitors_domain/live",
            {"target": domain, "location_code": loc_code, "language_code": language, "limit": 25, "exclude_top_domains": True},
        )
        return {
            "mode": mode,
            "domain": domain,
            "competitors": [
                {
                    "domain": i.get("domain"),
                    "shared_keywords": i.get("intersections"),
                    "avg_position": i.get("avg_position"),
                    "estimated_traffic": ((i.get("full_domain_metrics") or {}).get("organic") or {}).get("etv"),
                }
                for i in r.get("items") or []
                if i.get("domain") != domain
            ],
        }
    if mode == "backlinks":
        target = sve_sd._host(body.get("target") or body.get("domain") or "")
        if not target:
            raise HTTPException(422, "Enter a target domain")
        summary = call("backlinks/summary/live", {"target": target, "include_subdomains": True})
        links = call("backlinks/backlinks/live", {"target": target, "mode": "one_per_domain", "limit": 100, "order_by": ["rank,desc"]})
        return {
            "mode": mode,
            "target": target,
            "summary": {k_: summary.get(k_) for k_ in ("backlinks", "referring_domains", "referring_main_domains", "rank", "backlinks_spam_score", "broken_backlinks")},
            "backlinks": [
                {
                    "source_url": i.get("url_from"),
                    "target_url": i.get("url_to"),
                    "anchor": i.get("anchor"),
                    "dofollow": i.get("dofollow"),
                    "domain_rank": i.get("domain_from_rank"),
                    "first_seen": i.get("first_seen"),
                    "lost": bool(i.get("is_lost")),
                }
                for i in links.get("items") or []
            ],
        }
    if mode == "unlinked":
        brand = str(body.get("brand") or "").strip()
        domains = {sve_sd._host(d) for d in (body.get("domains") or []) if d}
        if not brand:
            raise HTTPException(422, "Enter a brand name")
        r = call("content_analysis/search/live", {"keyword": brand, "limit": 20, "search_mode": "as_is"})
        out = []
        for item in (r.get("items") or [])[:20]:
            u = item.get("url")
            if not u or sve_sd._host(u) in domains:
                continue
            pg = _fx().follow(u, max_bytes=1_500_000)
            if pg.status != 200 or not pg.is_html:
                out.append({"url": u, "state": "unavailable", "status": pg.status})
                continue
            txt = pg.body.decode("utf-8", errors="replace")
            links = {sve_sd._host(m) for m in re.findall(r'href=["\'](https?://[^"\']+)', txt, re.I)}
            mentioned = re.search(r"(?<!\w)" + re.escape(brand) + r"(?!\w)", txt, re.I) is not None
            out.append(
                {
                    "url": u,
                    "title": (item.get("content_info") or {}).get("title"),
                    "state": "verified",
                    "brand_text_present": mentioned,
                    "links_to_brand": bool(links & domains or any(h.endswith("." + d) for h in links for d in domains)),
                }
            )
        return {"mode": mode, "brand": brand, "unlinked": [o for o in out if o.get("state") == "verified" and o["brand_text_present"] and not o["links_to_brand"]], "all_checked": out}
    if mode == "local_grid":
        kw = str(body.get("keyword") or "").strip()
        biz = str(body.get("business") or "").strip()
        lat, lng = float(body["lat"]), float(body["lng"])
        size = int(body.get("size", 5))
        spacing = float(body.get("spacing_km", 1.0))
        device = body.get("device") or "mobile"
        pts = _run_sve(sve_sd.grid_points, lat, lng, size, spacing)
        target = biz.casefold().strip()
        cells = []
        for plat, plng in pts:
            r = call("serp/google/maps/live/advanced", {"keyword": kw, "location_coordinate": f"{plat},{plng},14z", "language_code": language, "device": device, "depth": 20})
            items = r.get("items") or []
            rank = next((i.get("rank_group") for i in items if (i.get("title") or "").casefold().strip() == target), None)
            cells.append({"lat": plat, "lng": plng, "rank": rank, "status": "observed" if rank else "not_found"})
        found = [x["rank"] for x in cells if x["rank"]]
        return {"mode": mode, "keyword": kw, "business": biz, "grid": size, "spacing_km": spacing, "cells": cells, "found_in": f"{len(found)}/{len(cells)}"}
    raise HTTPException(422, f"Unsupported mode: {mode}")


@router.post("/api/sve/search/authority")
def search_authority(req: Request, targets: list[str] = Body(..., embed=True)):
    k = srv.keys_for(req)
    hosts = [sve_sd._host(t) for t in targets[:25] if sve_sd._host(t)]
    if not hosts:
        raise HTTPException(422, "Enter at least one domain")
    out = {h: {} for h in hosts}
    used = []
    if k.get("DATAFORSEO_LOGIN") and k.get("DATAFORSEO_PASSWORD"):
        _, call = _patch_dfs_secrets(k)
        r = call("backlinks/bulk_ranks/live", {"targets": hosts})
        for i in r.get("items") or []:
            out.setdefault(sve_sd._host(i.get("target", "")), {})["dataforseo_rank"] = i.get("rank")
        used.append("DataForSEO")
    if k.get("MOZ_ACCESS_ID") and k.get("MOZ_SECRET"):
        with _SimpleHTTP(30.0) as http:
            body = http.request("POST", "https://lsapi.seomoz.com/v2/url_metrics", auth=(k["MOZ_ACCESS_ID"], k["MOZ_SECRET"]), json={"targets": hosts}).json()
            for h, row in zip(hosts, body.get("results", []), strict=False):
                out[h]["moz_da"] = row.get("domain_authority")
                out[h]["moz_pa"] = row.get("page_authority")
        used.append("Moz")
    if k.get("AHREFS_KEY"):
        with _SimpleHTTP(30.0) as http:
            for h in hosts:
                body = http.request(
                    "GET",
                    "https://api.ahrefs.com/v3/site-explorer/domain-rating",
                    params={"target": h, "date": datetime.now(UTC).date().isoformat()},
                    headers={"Authorization": f"Bearer {k['AHREFS_KEY']}"},
                ).json()
                out[h]["ahrefs_dr"] = (body.get("domain_rating") or {}).get("domain_rating")
        used.append("Ahrefs")
    if not used:
        raise HTTPException(400, "Add DataForSEO, Moz, or Ahrefs credentials in API keys")
    return {"providers": used, "metrics": out, "note": "Each score uses its provider's own proprietary scale; do not average them."}


@router.post("/api/sve/search/listings")
def search_listings(urls: list[str] = Body(...), canonical: dict = Body(...)):
    results = []
    for raw in urls[:30]:
        u = normalize_url(raw)
        if not u:
            results.append({"url": raw, "state": "invalid_url"})
            continue
        results.append(sve_sd.check_listing(u, canonical, _fx(), "papermarkbot"))
    checked = [r for r in results if r.get("state") == "checked"]
    return {"checked": len(checked), "consistent": sum(1 for r in checked if r.get("consistent")), "results": results}


@router.post("/api/sve/search/plagiarism")
def search_plagiarism(req: Request, text: str = Body(..., embed=True)):
    k = srv.keys_for(req)
    user = k.get("COPYSCAPE_USER") or os.environ.get("SVE_COPYSCAPE_USER")
    key = k.get("COPYSCAPE_KEY") or os.environ.get("SVE_COPYSCAPE_KEY")
    if not (user and key):
        raise HTTPException(400, "Add COPYSCAPE_USER and COPYSCAPE_KEY in API keys")
    if len(text.split()) < 15:
        raise HTTPException(422, "Provide at least 15 words")
    with _SimpleHTTP(30.0) as http:
        body = http.request(
            "POST",
            "https://www.copyscape.com/api/",
            data={"u": user, "k": key, "o": "csearch", "e": "UTF-8", "t": text[:30_000], "f": "json", "c": "10"},
        ).json()
    if body.get("error"):
        raise HTTPException(502, f"Copyscape: {body['error']}")
    return {
        "matches": [{"url": r.get("url"), "title": r.get("title"), "words_matched": r.get("minwordsmatched"), "percent_matched": r.get("percentmatched")} for r in body.get("result", [])],
        "words_checked": body.get("querywords"),
        "cost_usd": body.get("cost"),
        "checked_at": _now(),
    }


@router.post("/api/sve/bing/submit")
def bing_submit(req: Request, site_url: str = Body(...), urls: list[str] = Body(...)):
    k = srv.keys_for(req)
    key = srv.need(k, "BING_API_KEY")
    host = urlsplit(site_url if "//" in site_url else f"https://{site_url}").hostname
    clean = [u for u in (normalize_url(x) for x in urls[:500]) if u and urlsplit(u).hostname == host]
    if not clean:
        raise HTTPException(422, "No valid URLs matching this site host")
    with _SimpleHTTP(30.0) as http:
        http.request("POST", "https://ssl.bing.com/webmaster/api.svc/json/SubmitUrlBatch", params={"apikey": key}, json={"siteUrl": site_url, "urlList": clean})
    return {"submitted": len(clean), "submitted_at": _now(), "note": "Submission requests crawling from Bing (which also feeds Copilot); it does not guarantee indexing."}


@router.get("/api/sve/gsc/decay")
def gsc_decay(req: Request, days: int = 28, min_clicks: int = 20, drop: float = 0.3):
    k = srv.keys_for(req)
    cur, prev = srv.windows(days)
    cur_rows = {r["keys"][0]: r["clicks"] for r in srv.gsc_query(k, *cur, ["page"])}
    prev_rows = {r["keys"][0]: r["clicks"] for r in srv.gsc_query(k, *prev, ["page"])}
    pages = []
    for page, before in prev_rows.items():
        after = cur_rows.get(page, 0.0)
        if before >= min_clicks and (before - after) / before >= drop:
            pages.append({"page": page, "clicks_previous": before, "clicks_current": after, "change": round((after - before) / before, 3)})
    pages.sort(key=lambda x: x["clicks_previous"] - x["clicks_current"], reverse=True)
    return {"window_days": days, "current": [str(d) for d in cur], "previous": [str(d) for d in prev], "pages": pages[:200]}


# ================================================================ 8. AI Visibility Extras & Analytics Health


@router.get("/api/sve/ai-referrals")
def ai_referrals(req: Request, days: int = 28):
    k = srv.keys_for(req)
    prop = srv.need(k, "GA4_PROPERTY").removeprefix("properties/")
    cur, prev = srv.windows(days)
    body = lambda s, e: {
        "dateRanges": [{"startDate": str(s), "endDate": str(e)}],
        "dimensions": [{"name": "sessionSource"}],
        "metrics": [{"name": "sessions"}, {"name": "totalUsers"}],
        "limit": "10000",
    }
    cur_j = srv.gpost(k, f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport", body(*cur))
    prev_j = srv.gpost(k, f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport", body(*prev))

    def collect(j):
        out = {}
        for row in j.get("rows", []):
            src = (row["dimensionValues"][0]["value"] or "").lower()
            if any(ref in src for ref in AI_REFERRERS):
                out[src] = [float(m["value"]) for m in row["metricValues"]]
        return out

    a, b = collect(cur_j), collect(prev_j)
    rows = [
        {"source": s, "sessions": (a.get(s) or [0, 0])[0], "sessions_prev": (b.get(s) or [0, 0])[0], "users": (a.get(s) or [0, 0])[1]}
        for s in sorted(a.keys() | b.keys())
    ]
    rows.sort(key=lambda r: -r["sessions"])
    return {"days": days, "rows": rows, "total_sessions": sum(r["sessions"] for r in rows)}


@router.post("/api/sve/ai/assess")
def ai_assess(answer: str = Body(...), aliases: list[str] = Body(...)):
    mentions = []
    for alias in aliases:
        a = (alias or "").strip()
        if not a:
            continue
        for m in re.finditer(r"(?<!\w)" + re.escape(a) + r"(?!\w)", answer, re.I):
            mentions.append({"alias": a, "start": m.start(), "end": m.end()})
    mentions.sort(key=lambda x: x["start"])
    return sve_int.assess_mentions(answer, mentions)


@router.post("/api/sve/ai/verify-citations")
def ai_verify_citations(urls: list[str] = Body(...), query: str = Body("")):
    out = []
    for raw in urls[:25]:
        u = normalize_url(raw)
        if not u:
            out.append({"url": raw, "status": None, "accessible": False, "error": "Invalid URL"})
            continue
        r = _fx().follow(u, max_bytes=1_500_000)
        if r.blocked or r.error or r.status != 200:
            out.append({"url": u, "status": r.status, "accessible": False, "error": r.error or f"HTTP {r.status}"})
            continue
        ev = sve_int.citation_page_evidence(r, query)
        out.append({"url": r.url, "status": r.status, "accessible": True, **ev})
    return {"checked": len(out), "accessible": sum(1 for x in out if x["accessible"]), "results": out}


@router.get("/api/sve/analytics-health")
def analytics_health(req: Request):
    k = srv.keys_for(req)
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        attr = ws["ga4_attribution"]
    connectors = [
        {"name": "Google Search Console", "configured": bool(k.get("GSC_SITE") and srv.google_ready(k)), "lag_note": "GSC lags ~2–3 days"},
        {"name": "Google Analytics 4", "configured": bool(k.get("GA4_PROPERTY") and srv.google_ready(k)), "lag_note": "GA4 lags a few hours"},
        {"name": "PageSpeed Insights", "configured": bool(k.get("PSI_KEY")), "lag_note": "On-demand CrUX + Lighthouse"},
        {"name": "Semrush", "configured": bool(k.get("SEMRUSH_KEY")), "lag_note": "Live API"},
        {"name": "Ahrefs", "configured": bool(k.get("AHREFS_KEY")), "lag_note": "Live API"},
        {"name": "DataForSEO", "configured": bool(k.get("DATAFORSEO_LOGIN") and k.get("DATAFORSEO_PASSWORD")), "lag_note": "Live SERP, Labs, Backlinks, Local Grid"},
        {"name": "Bing Webmaster", "configured": bool(k.get("BING_API_KEY")), "lag_note": "URL submission & Copilot index"},
        {"name": "WordPress REST", "configured": bool(k.get("WP_URL") and k.get("WP_USER") and k.get("WP_APP_PASSWORD")), "lag_note": "Read + governed snapshot writes"},
    ]
    return {"connectors": connectors, "ga4_attribution": attr}


@router.post("/api/sve/analytics-health/attribution")
def analytics_attribution_save(req: Request, body: dict = Body(...)):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["ga4_attribution"] = {
            "model": str(body.get("model") or "data_driven"),
            "lookback_days": max(7, min(90, int(body.get("lookback_days") or 90))),
            "key_events": [str(x).strip() for x in (body.get("key_events") or []) if str(x).strip()][:20],
        }
        _save_state(state)
        return ws["ga4_attribution"]


# ================================================================ 9. Multi-Channel Alerting & Outbox


@router.get("/api/sve/channels")
def channels_list(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        safe_channels = [{k_: v for k_, v in ch.items() if k_ != "secret"} for ch in ws["channels"]]
        return {"kinds": sorted(sve_channels.KINDS), "events": sve_channels.EVENTS, "channels": safe_channels, "deliveries": ws["deliveries"][:50]}


@router.post("/api/sve/channels")
def channels_create(req: Request, body: dict = Body(...)):
    kind = str(body.get("kind") or "")
    name = str(body.get("name") or kind).strip()[:120]
    secret = str(body.get("secret") or "").strip()
    events = body.get("events") or ["crawl_completed", "measurement_alert", "approval_required", "regression"]
    config = body.get("config") or {}
    clean = _run_sve(sve_channels.validate, kind, config, secret)
    row = {
        "id": "CH-" + secrets.token_hex(4),
        "kind": kind,
        "name": name or kind,
        "config": clean,
        "secret": secret,
        "events": sorted(set(events) & set(sve_channels.EVENTS)) or list(sve_channels.EVENTS[:3]),
        "created_at": _now(),
        "last_status": "ready",
    }
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["channels"].insert(0, row)
        _append_audit(ws, "channel.created", detail={"id": row["id"], "kind": kind})
        _save_state(state)
    return {k_: v for k_, v in row.items() if k_ != "secret"}


@router.delete("/api/sve/channels/{cid}")
def channels_delete(req: Request, cid: str):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["channels"] = [c for c in ws["channels"] if c["id"] != cid]
        _save_state(state)
    return {"ok": True}


@router.post("/api/sve/channels/{cid}/test")
def channels_test(req: Request, cid: str, message: str = Body("Test alert from Papermark", embed=True)):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ch = next((c for c in ws["channels"] if c["id"] == cid), None)
        if not ch:
            raise HTTPException(404, "Channel not found")
        ch_copy = dict(ch)
    stub = SimpleNamespace(kind=ch_copy["kind"], config=ch_copy["config"])
    delivery = {"id": "DL-" + secrets.token_hex(4), "channel_id": cid, "kind": ch_copy["kind"], "at": _now(), "message": message[:300]}
    try:
        if ch_copy["kind"] == "email":
            delivery.update({"state": "queued_local", "detail": f"Email alert formatted for {ch_copy['config'].get('recipients')}"})
        else:
            with _SimpleHTTP(15.0) as http:
                res = _run_sve(sve_channels.send, stub, {"secret": ch_copy["secret"]}, "measurement_alert", message, {"source": "vantageos"}, "Papermark", http=http)
            delivery.update({"state": "delivered", "detail": res})
    except HTTPException as exc:
        delivery.update({"state": "failed", "detail": exc.detail})
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["deliveries"].insert(0, delivery)
        ws["deliveries"] = ws["deliveries"][:100]
        target = next((c for c in ws["channels"] if c["id"] == cid), None)
        if target:
            target["last_status"] = delivery["state"]
        _save_state(state)
    return delivery


# ================================================================ 10. Authorized Social Timeline (RSS / Atom / JSON Feed)


@router.get("/api/sve/social-feeds")
def social_feeds_list(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        return {"feeds": ws["social_feeds"]}


@router.post("/api/sve/social-feeds")
def social_feeds_create(req: Request, body: dict = Body(...)):
    name = str(body.get("name") or "Social timeline").strip()[:120]
    feed_url = normalize_url(str(body.get("feed_url") or "").strip())
    statement = str(body.get("authorization") or "").strip()
    confirmed = bool(body.get("confirmed"))
    if not feed_url or not feed_url.startswith("https://"):
        raise HTTPException(422, "Use a public https:// RSS, Atom, or JSON Feed URL")
    if not confirmed or len(statement) < 8:
        raise HTTPException(422, "Confirm ownership/license and provide an authorization note")
    r = _fx().follow(feed_url, max_bytes=2_000_000)
    if r.status != 200:
        raise HTTPException(502, f"Feed fetch failed: HTTP {r.status} {r.error or ''}")
    items = sve_cx.parse_feed(r.body, r.content_type or "")
    feed = {
        "id": "SF-" + secrets.token_hex(4),
        "name": name,
        "feed_url": r.url,
        "authorization": statement[:300],
        "include": [x.strip().lower() for x in (body.get("include") or "").split(",") if x.strip()],
        "exclude": [x.strip().lower() for x in (body.get("exclude") or "").split(",") if x.strip()],
        "media": body.get("media") != "hide",
        "items": items[:30],
        "refreshed_at": _now(),
    }
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["social_feeds"].insert(0, feed)
        _save_state(state)
    return feed


@router.delete("/api/sve/social-feeds/{fid}")
def social_feeds_delete(req: Request, fid: str):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["social_feeds"] = [f for f in ws["social_feeds"] if f["id"] != fid]
        _save_state(state)
    return {"ok": True}


def _safe_url(u) -> str:
    """Only http(s) links and images on public pages: a javascript: or data: URL saved by one person would run for a viewer."""
    u = str(u or "").strip()
    return html_lib.escape(u) if re.match(r"https?://", u, re.I) else "#"


@router.get("/embed/feed/{fid}", response_class=HTMLResponse)
def social_feed_embed(fid: str):
    with _LOCK:
        state = _load_state()
        feed = next((f for ws in state["workspaces"].values() for f in ws.get("social_feeds", []) if f["id"] == fid), None)
    if not feed:
        raise HTTPException(404, "Feed not found")
    items = feed.get("items", [])
    inc, exc_ = feed.get("include", []), feed.get("exclude", [])
    visible = []
    for it in items:
        blob = (it.get("title", "") + " " + it.get("text", "")).lower()
        if inc and not any(w in blob for w in inc):
            continue
        if exc_ and any(w in blob for w in exc_):
            continue
        visible.append(it)
    cards = "".join(
        f'<article style="border:1px solid #e3e5ee;border-radius:10px;padding:12px;margin-bottom:10px;background:#fff">'
        f'<h4 style="margin:0 0 6px"><a href="{_safe_url(it.get("url"))}" target="_blank" rel="noopener noreferrer" style="color:#0b1640;text-decoration:none">{html_lib.escape(it.get("title") or "Post")}</a></h4>'
        + (f'<img src="{_safe_url(it["image"])}" alt="" style="max-width:100%;border-radius:8px;margin-bottom:6px">' if feed.get("media", True) and it.get("image") else "")
        + f'<p style="margin:0;color:#4b5170;font-size:13px">{html_lib.escape(it.get("text") or "")}</p>'
        f'<small style="color:#8a90aa">{html_lib.escape(it.get("published") or "")}</small></article>'
        for it in visible[:12]
    )
    return f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html_lib.escape(feed["name"])}</title></head><body style="margin:0;padding:12px;font-family:system-ui,sans-serif;background:#f5f6fa">{cards or "<p>No matching items.</p>"}</body></html>'


# ================================================================ 11. Shareable Report Links & White-Label Domain Verification


@router.get("/api/sve/shares")
def shares_list(req: Request):
    key = _ws_key(req)
    with _LOCK:
        state = _load_state()
        rows = [
            {k_: v for k_, v in s.items() if k_ not in ("password_hash", "html")}
            for s in state["shares"].values()
            if s.get("ws_key") == key
        ]
    rows.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return {"shares": rows}


@router.post("/api/sve/shares")
def shares_create(req: Request, body: dict = Body(...)):
    title = str(body.get("title") or "Client SEO & AI Visibility Report")[:200]
    report_html = str(body.get("html") or "")[:1_000_000]
    password = str(body.get("password") or "").strip()
    expires_days = max(1, min(365, int(body.get("expires_days") or 30)))
    token = secrets.token_urlsafe(16)
    rec = {
        "token": token,
        "ws_key": _ws_key(req),
        "title": title,
        "html": report_html,
        "protected": bool(password),
        "password_hash": accounts.hash_pw(password) if password else None,  # salted scrypt, as sign-in passwords
        "created_at": _now(),
        "expires_at": (datetime.now(UTC) + timedelta(days=expires_days)).isoformat(timespec="seconds"),
        "views": 0,
    }
    with _LOCK:
        state = _load_state()
        state["shares"][token] = rec
        _save_state(state)
    return {k_: v for k_, v in rec.items() if k_ not in ("password_hash", "html")}


@router.delete("/api/sve/shares/{token}")
def shares_delete(req: Request, token: str):
    with _LOCK:
        state = _load_state()
        rec = state["shares"].get(token)
        if rec and rec.get("ws_key") == _ws_key(req):
            state["shares"].pop(token, None)
            _save_state(state)
    return {"ok": True}


@router.get("/r/{token}", response_class=HTMLResponse)
def share_view(token: str):
    with _LOCK:
        state = _load_state()
        rec = state["shares"].get(token)
        if not rec or rec["expires_at"] < _now():
            raise HTTPException(404, "Shared report not found or expired")
        if not rec["protected"]:
            rec["views"] = rec.get("views", 0) + 1
            _save_state(state)
            return rec["html"]
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{html_lib.escape(rec['title'])}</title></head>
<body style="font-family:system-ui,sans-serif;background:#f2f3f7;display:grid;place-items:center;min-height:100vh;margin:0">
<form method="post" action="/r/{html_lib.escape(token)}" style="background:#fff;padding:28px;border-radius:12px;border:1px solid #e3e5ee;max-width:360px;width:90%">
<h2 style="margin:0 0 8px">{html_lib.escape(rec['title'])}</h2><p style="color:#4b5170;font-size:13px">Enter the report password to view.</p>
<input type="password" name="password" required placeholder="Password" style="width:100%;padding:10px;border:1px solid #e3e5ee;border-radius:8px;box-sizing:border-box;margin-bottom:12px">
<button style="width:100%;padding:10px;border:0;border-radius:8px;background:#2f4bff;color:#fff;font-weight:600;cursor:pointer">Unlock report</button>
</form></body></html>"""


@router.post("/r/{token}", response_class=HTMLResponse)
def share_unlock(token: str, password: str = Form(...)):
    with _LOCK:
        state = _load_state()
        rec = state["shares"].get(token)
        if not rec or rec["expires_at"] < _now():
            raise HTTPException(404, "Shared report not found or expired")
        stored = rec.get("password_hash") or ""
    # checked outside the lock (scrypt is slow on purpose); shares made before 2026-12-16 keep their sha256 hash
    ok = accounts.check_pw(password, stored) if stored.startswith("scrypt$") else \
        bool(stored) and secrets.compare_digest(hashlib.sha256(password.encode("utf-8")).hexdigest(), stored)
    if not ok:
        raise HTTPException(403, "Incorrect password")
    with _LOCK:
        state = _load_state()
        rec = state["shares"].get(token)
        if not rec:
            raise HTTPException(404, "Shared report not found or expired")
        rec["views"] = rec.get("views", 0) + 1
        _save_state(state)
        return rec["html"]


@router.post("/api/sve/branding/verify-domain")
def branding_verify_domain(req: Request, domain: str = Body(..., embed=True)):
    host = _run_sve(sve_tools.host_of, domain)
    token = _verify_token(_ws_key(req), f"report:{host}")
    expected = f"papermark-report={token}"
    txt_host = f"_papermark-report.{host}"
    dns = _run_sve(sve_tools.dns_lookup, txt_host, "TXT")
    records = [x.strip('"') for x in (dns.get("records") or {}).get("TXT", [])]
    verified = expected in records
    if not verified:
        legacy = _run_sve(sve_tools.dns_lookup, f"_vantage-report.{host}", "TXT")
        verified = any(x.strip('"') == f"vantage-report={token}" for x in (legacy.get("records") or {}).get("TXT", []))
    return {
        "domain": host,
        "verified": verified,
        "txt_host": txt_host,
        "txt_value": expected,
        "found_records": records,
    }


# ================================================================ 12. Brand Facts Ledger & Content Validator


@router.get("/api/sve/brand-facts")
def brand_facts_list(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        return {"facts": ws["brand_facts"], "prohibited": ws["prohibited_claims"]}


@router.post("/api/sve/brand-facts")
def brand_facts_add(req: Request, body: dict = Body(...)):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        if body.get("kind") == "prohibited":
            phrase = str(body.get("phrase") or "").strip()[:300]
            if not phrase:
                raise HTTPException(422, "Enter a prohibited claim phrase")
            item = {"id": "PC-" + secrets.token_hex(4), "phrase": phrase, "reason": str(body.get("reason") or "")[:300], "created_at": _now()}
            ws["prohibited_claims"].insert(0, item)
            _save_state(state)
            return item
        claim = str(body.get("claim") or "").strip()[:500]
        source = str(body.get("source_url") or "").strip()[:300]
        owner = str(body.get("owner") or "Content Lead").strip()[:100]
        valid_until = str(body.get("valid_until") or "").strip()[:20]
        if not claim or not source:
            raise HTTPException(422, "Provide both the approved fact and its source URL or reference")
        fact = {
            "id": "BF-" + secrets.token_hex(4),
            "claim": claim,
            "source_url": source,
            "owner": owner,
            "valid_until": valid_until,
            "approved": bool(body.get("approved", True)),
            "version": 1,
            "updated_at": _now(),
        }
        ws["brand_facts"].insert(0, fact)
        _append_audit(ws, "brand_fact.added", detail={"id": fact["id"]})
        _save_state(state)
        return fact


@router.delete("/api/sve/brand-facts/{fid}")
def brand_facts_del(req: Request, fid: str):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["brand_facts"] = [x for x in ws["brand_facts"] if x["id"] != fid]
        ws["prohibited_claims"] = [x for x in ws["prohibited_claims"] if x["id"] != fid]
        _save_state(state)
    return {"ok": True}


@router.post("/api/sve/content/validate")
def content_validate(req: Request, draft: str = Body(...), previous: str = Body("")):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        facts = ws["brand_facts"]
        prohibited = ws["prohibited_claims"]
    lower = draft.lower()
    prohibited_hits = [p for p in prohibited if p["phrase"].lower() in lower]
    expired_facts = [f for f in facts if f.get("valid_until") and f["valid_until"] < _now()[:10]]
    matched_facts = [f for f in facts if any(w in lower for w in re.findall(r"\w{5,}", f["claim"].lower())[:4])]
    wc = sve_tools.word_counter(draft)
    diff_lines = list(difflib.unified_diff(previous.splitlines(), draft.splitlines(), fromfile="previous", tofile="current", lineterm="")) if previous else []
    return {
        "word_stats": wc,
        "prohibited_hits": prohibited_hits,
        "matched_facts": matched_facts[:20],
        "expired_facts": expired_facts[:20],
        "diff": "\n".join(diff_lines[:200]),
        "passed": len(prohibited_hits) == 0,
    }


# ================================================================ 13. Leads, Consent, CRM Handoff & Free-Audit Public Page


@router.get("/api/sve/leads")
def leads_list(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        if not ws.get("free_audit_slug"):  # the public lead page's address: random, so no one can guess a workspace's page
            ws["free_audit_slug"] = secrets.token_urlsafe(12)
            _save_state(state)
        return {"policy": ws["lead_policy"], "leads": ws["leads"], "free_audit_slug": ws["free_audit_slug"]}


@router.post("/api/sve/lead-policy")
def lead_policy_save(req: Request, body: dict = Body(...)):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["lead_policy"] = {
            "capture_enabled": bool(body.get("capture_enabled", True)),
            "require_consent": bool(body.get("require_consent", True)),
            "webhook_url": str(body.get("webhook_url") or "").strip()[:500],
        }
        _save_state(state)
        return ws["lead_policy"]


@router.post("/api/sve/leads/{lid}/route")
def lead_route(req: Request, lid: str):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        lead = next((x for x in ws["leads"] if x["id"] == lid), None)
        if not lead:
            raise HTTPException(404, "Lead not found")
        if lead.get("suppressed"):
            raise HTTPException(409, "Lead is suppressed and cannot be routed")
        lead["crm_status"] = "queued_for_crm"
        lead["routed_at"] = _now()
        _append_audit(ws, "lead.routed", detail={"lead_id": lid})
        _save_state(state)
        return lead


@router.post("/api/sve/leads/{lid}/suppress")
def lead_suppress(req: Request, lid: str):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        lead = next((x for x in ws["leads"] if x["id"] == lid), None)
        if not lead:
            raise HTTPException(404, "Lead not found")
        lead["suppressed"] = True
        lead["suppressed_at"] = _now()
        _append_audit(ws, "lead.suppressed", detail={"lead_id": lid})
        _save_state(state)
        return lead


def _free_audit_target(state: dict, slug: str) -> str | None:
    """The workspace a public lead page belongs to: only by the random slug it was given (never its internal key, which is
    guessable), and only while it captures leads. Unknown slugs never create a workspace."""
    return next((k for k, w in state["workspaces"].items()
                 if slug and w.get("free_audit_slug") == slug and (w.get("lead_policy") or {}).get("capture_enabled", True)), None)


@router.get("/free-audit/{ws_id}", response_class=HTMLResponse)
def free_audit_page(ws_id: str):
    with _LOCK:
        if not _free_audit_target(_load_state(), ws_id):
            raise HTTPException(404, "This audit page doesn't exist")
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Free Website SEO &amp; AI Visibility Audit</title></head>
<body style="font-family:system-ui,sans-serif;background:#f2f3f7;margin:0;padding:32px 16px;color:#0e1330">
<main style="max-width:520px;margin:0 auto;background:#fff;border:1px solid #e3e5ee;border-radius:14px;padding:28px">
<p style="font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:#2f4bff;margin:0 0 6px;font-weight:700">Free Audit Request</p>
<h1 style="margin:0 0 8px;font-size:24px">Check your website's SEO &amp; AI readiness</h1>
<p style="color:#4b5170;font-size:14px;margin:0 0 18px">Enter your website and email. We run a non-intrusive homepage technical &amp; AEO check and prepare an evidence report.</p>
<form method="post" action="/free-audit/{html_lib.escape(ws_id)}" style="display:flex;flex-direction:column;gap:12px">
<label style="font-size:13px;font-weight:600">Your name<input type="text" name="name" required style="width:100%;padding:9px 11px;border:1px solid #e3e5ee;border-radius:8px;margin-top:4px;box-sizing:border-box"></label>
<label style="font-size:13px;font-weight:600">Work email<input type="email" name="email" required style="width:100%;padding:9px 11px;border:1px solid #e3e5ee;border-radius:8px;margin-top:4px;box-sizing:border-box"></label>
<label style="font-size:13px;font-weight:600">Website URL<input type="url" name="website" required placeholder="https://example.com" style="width:100%;padding:9px 11px;border:1px solid #e3e5ee;border-radius:8px;margin-top:4px;box-sizing:border-box"></label>
<label style="font-size:12.5px;display:flex;gap:8px;align-items:flex-start"><input type="checkbox" name="consent" value="yes" required> I own or represent this website and consent to receiving this audit.</label>
<button style="padding:11px;border:0;border-radius:9px;background:#2f4bff;color:#fff;font-weight:700;cursor:pointer">Run free audit</button>
</form></main></body></html>"""


@router.post("/free-audit/{ws_id}", response_class=HTMLResponse)
def free_audit_submit(
    req: Request,
    ws_id: str,
    name: str = Form(...),
    email: str = Form(...),
    website: str = Form(...),
    consent: str = Form(""),
):
    if consent != "yes":
        raise HTTPException(422, "Consent is required")
    import free_audit_routes  # here: it imports growth_routes, which imports this module

    free_audit_routes._allow(req.client.host if req.client else "?", "lead", 10)  # each post crawls a page
    u = normalize_url(website)
    if not u:
        raise HTTPException(422, "Enter a valid http(s) website URL")
    with _LOCK:  # before the crawl, so an unknown page costs nothing
        if not _free_audit_target(_load_state(), ws_id):
            raise HTTPException(404, "This audit page doesn't exist")
    r = _fx().follow(u, max_bytes=1_000_000)
    parsed = sve_parse.extract(r.body, r.url, r.headers, r.charset) if r.status == 200 else {}
    score = 100
    issues = []
    if not parsed.get("title"):
        score -= 20
        issues.append("Missing page title")
    if not parsed.get("meta_description"):
        score -= 15
        issues.append("Missing meta description")
    if not parsed.get("h1"):
        score -= 15
        issues.append("Missing H1 heading")
    if not parsed.get("jsonld_types"):
        score -= 15
        issues.append("No JSON-LD structured data")
    if r.status != 200:
        score -= 30
        issues.append(f"HTTP status {r.status or 'unreachable'}")
    email_norm = email.strip().lower()
    with _LOCK:
        state = _load_state()
        if not (target_key := _free_audit_target(state, ws_id)):  # turned off or removed during the crawl
            raise HTTPException(404, "This audit page doesn't exist")
        ws = _ws(state, target_key)
        existing = next((x for x in ws["leads"] if x.get("email") == email_norm and x.get("website") == r.url), None)
        if not existing:
            lead = {
                "id": "LD-" + secrets.token_hex(4),
                "name": name.strip()[:120],
                "email": email_norm,
                "website": r.url,
                "consent_at": _now(),
                "score": max(10, score),
                "issues": issues,
                "source": "free_audit_page",
                "crm_status": "new",
                "suppressed": False,
                "created_at": _now(),
            }
            ws["leads"].insert(0, lead)
            del ws["leads"][5000:]  # anyone with the page link can post: the oldest drop off past 5,000
            _append_audit(ws, "lead.captured", actor="public", detail={"website": r.url, "score": lead["score"]})
            _save_state(state)
    items_html = "".join(f"<li>{html_lib.escape(i)}</li>" for i in issues) or "<li>No critical homepage issues detected</li>"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Audit Summary</title></head>
<body style="font-family:system-ui,sans-serif;background:#f2f3f7;margin:0;padding:32px 16px;color:#0e1330">
<main style="max-width:520px;margin:0 auto;background:#fff;border:1px solid #e3e5ee;border-radius:14px;padding:28px">
<h1 style="margin:0 0 8px">Audit received for {html_lib.escape(r.url)}</h1>
<p style="font-size:15px">Initial readiness score: <b>{max(10, score)} / 100</b></p>
<ul>{items_html}</ul>
<p style="color:#4b5170;font-size:13px">Thank you, {html_lib.escape(name)}. Your consent was recorded and your request is in the agency queue.</p>
</main></body></html>"""


# ================================================================ 14. Governance, API Keys, Pauses, Audit Chain, Directory, MFA, Export, PWA


@router.get("/api/sve/workspace-keys")
def ws_keys_list(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        return {"keys": [{k_: v for k_, v in item.items() if k_ != "token_hash"} for item in ws["api_keys"]]}


@router.post("/api/sve/workspace-keys")
def ws_keys_create(req: Request, name: str = Body(...), scope: str = Body("read"), expires_days: int | None = Body(90)):
    if scope not in ("read", "write"):
        raise HTTPException(422, "scope must be read or write")
    raw = f"gq_{secrets.token_urlsafe(24)}"
    rec = {
        "id": "AK-" + secrets.token_hex(4),
        "name": name.strip()[:80],
        "prefix": raw[:10] + "…",
        "token_hash": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "scope": scope,
        "created_at": _now(),
        "expires_at": (datetime.now(UTC) + timedelta(days=int(expires_days))).isoformat(timespec="seconds") if expires_days else None,
        "revoked_at": None,
    }
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["api_keys"].insert(0, rec)
        _append_audit(ws, "api_key.created", detail={"name": rec["name"], "scope": scope})
        _save_state(state)
    return {"key": raw, **{k_: v for k_, v in rec.items() if k_ != "token_hash"}}


@router.delete("/api/sve/workspace-keys/{kid}")
def ws_keys_revoke(req: Request, kid: str):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        for item in ws["api_keys"]:
            if item["id"] == kid and not item.get("revoked_at"):
                item["revoked_at"] = _now()
                _append_audit(ws, "api_key.revoked", detail={"id": kid})
        _save_state(state)
    return {"ok": True}


@router.get("/api/sve/pauses")
def pauses_get(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        return ws["pauses"]


@router.post("/api/sve/pauses")
def pauses_set(req: Request, body: dict = Body(...)):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["pauses"] = {
            "crawls": bool(body.get("crawls", False)),
            "publishing": bool(body.get("publishing", False)),
            "ai_runs": bool(body.get("ai_runs", False)),
            "reason": str(body.get("reason") or "")[:300],
            "updated_at": _now(),
        }
        _append_audit(ws, "pauses.updated", detail=ws["pauses"])
        _save_state(state)
        return ws["pauses"]


@router.get("/api/sve/audit-log")
def audit_log_get(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        chain = ws["audit_chain"]
        return {"verification": _verify_chain(chain), "events": list(reversed(chain[-100:]))}


@router.post("/api/sve/audit-log")
def audit_log_append(req: Request, action: str = Body(...), actor: str = Body("operator"), detail: dict = Body(default={})):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        entry = _append_audit(ws, action[:100], actor[:80], detail)
        _save_state(state)
        return {"entry": entry, "verification": _verify_chain(ws["audit_chain"])}


@router.get("/api/sve/export")
def workspace_export(req: Request):
    with _LOCK:
        state = _load_state()
        ws = json.loads(json.dumps(_ws(state, _ws_key(req))))
    # Strip secrets before returning portable JSON
    for ch in ws.get("channels", []):
        ch.pop("secret", None)
    for k_ in ws.get("api_keys", []):
        k_.pop("token_hash", None)
    if "mfa" in ws:
        ws["mfa"] = {"enabled": bool(ws["mfa"].get("enabled"))}
    return {"exported_at": _now(), "workspace": _ws_key(req), "data": ws}


@router.get("/api/sve/directory")
def directory_get(req: Request):
    key = _ws_key(req)
    with _LOCK:
        state = _load_state()
        mine = state["directory"].get(key) or {"listed": False, "slug": "", "headline": "", "services": "", "regions": "", "website": "", "contact": ""}
        all_public = [v for v in state["directory"].values() if v.get("listed")]
    return {"mine": mine, "public_count": len(all_public), "entries": all_public}


@router.post("/api/sve/directory")
def directory_save(req: Request, body: dict = Body(...)):
    key = _ws_key(req)
    slug = re.sub(r"[^a-z0-9-]+", "-", str(body.get("slug") or "").lower()).strip("-")[:60]
    rec = {
        "ws_key": key,
        "listed": bool(body.get("listed")),
        "slug": slug or secrets.token_hex(4),
        "name": str(body.get("name") or "Agency Partner")[:120],
        "headline": str(body.get("headline") or "")[:240],
        "services": str(body.get("services") or "")[:240],
        "regions": str(body.get("regions") or "")[:160],
        "website": str(body.get("website") or "")[:200],
        "contact": str(body.get("contact") or "")[:200],
        "updated_at": _now(),
    }
    with _LOCK:
        state = _load_state()
        state["directory"][key] = rec
        _save_state(state)
    return rec


@router.get("/directory", response_class=HTMLResponse)
def directory_public():
    with _LOCK:
        state = _load_state()
        items = [v for v in state["directory"].values() if v.get("listed")]
    cards = "".join(
        f'<article style="background:#fff;border:1px solid #e3e5ee;border-radius:12px;padding:18px">'
        f'<h2 style="margin:0 0 4px;font-size:18px">{html_lib.escape(x["name"])}</h2>'
        f'<p style="margin:0 0 8px;color:#4b5170">{html_lib.escape(x["headline"])}</p>'
        f'<p style="margin:0;font-size:13px;color:#8a90aa">Services: {html_lib.escape(x["services"] or "SEO & AEO")} · Regions: {html_lib.escape(x["regions"] or "Global")}</p>'
        + (f'<p style="margin:8px 0 0"><a href="{_safe_url(x["website"])}" target="_blank" rel="noopener noreferrer" style="color:#2f4bff;font-weight:600">Visit website ↗</a></p>' if x.get("website") else "")
        + "</article>"
        for x in items
    )
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Papermark Partner Directory</title></head>
<body style="font-family:system-ui,sans-serif;background:#f2f3f7;margin:0;padding:32px 16px;color:#0e1330">
<main style="max-width:860px;margin:0 auto"><h1 style="margin:0 0 6px">Papermark SEO &amp; AEO Directory</h1>
<p style="color:#4b5170;margin:0 0 20px">Opt-in public directory of workspaces.</p>
<div style="display:grid;gap:12px">{cards or '<div style="background:#fff;border:1px solid #e3e5ee;border-radius:12px;padding:18px">No workspaces listed publicly yet.</div>'}</div>
</main></body></html>"""


@router.get("/api/sve/mfa/status")
def mfa_status(req: Request):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        return {"enabled": bool(ws["mfa"].get("enabled")), "vapid_configured": bool(sve_cx.vapid_public_key())}


@router.post("/api/sve/mfa/start")
def mfa_start(req: Request, label: str = Body("Papermark", embed=True)):
    secret = base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")
    uri = f"otpauth://totp/Papermark:{label}?secret={secret}&issuer=Papermark"
    qr = sve_tools.qr_code(uri, "m")
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        ws["mfa"]["pending_secret"] = secret
        _save_state(state)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": qr.get("image_data_uri")}


@router.post("/api/sve/mfa/verify")
def mfa_verify(req: Request, code: str = Body(..., embed=True)):
    with _LOCK:
        state = _load_state()
        ws = _ws(state, _ws_key(req))
        secret = ws["mfa"].get("pending_secret") or ws["mfa"].get("secret")
        if not secret:
            raise HTTPException(409, "Start MFA setup first")
        step = sve_auth.totp_match(secret, code.strip(), ws["mfa"].get("last_step", -1), now=time.time())
        if step is None:
            raise HTTPException(422, "Invalid or already-used 6-digit TOTP code")
        ws["mfa"] = {"enabled": True, "secret": secret, "last_step": step}
        _append_audit(ws, "security.mfa_enabled")
        _save_state(state)
        return {"enabled": True}


@router.get("/manifest.webmanifest")
def pwa_manifest():
    return JSONResponse(
        {
            "name": "Papermark",
            "short_name": "Papermark",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#F2F3F7",
            "theme_color": "#0B1640",
            "lang": "en",
            "dir": "auto",
        },
        media_type="application/manifest+json",
    )


@router.get("/sw.js")
def pwa_sw():
    js = "self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));self.addEventListener('fetch',()=>{});"
    js += ("self.addEventListener('push',e=>{let d={};try{d=e.data.json();}catch(_){d={title:'Papermark',body:e.data&&e.data.text()};}"
           "e.waitUntil(self.registration.showNotification(d.title||'Papermark',{body:d.body||'',tag:d.event||'alert'}));});"
           "self.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil(clients.openWindow('/'));});")
    return Response(js, media_type="text/javascript", headers={"Service-Worker-Allowed": "/"})


# ================================================================ 15. Workspace extensions: CWV Budget, Schema Previewer, AI Prompt Simulator


@router.get("/api/vantage/cwv-budget", include_in_schema=False)
@router.get("/api/papermark/cwv-budget")
def vantage_cwv_budget(url: str):
    u = normalize_url(url)
    if not u:
        raise HTTPException(422, "Invalid URL")
    r = _fx().follow(u, max_bytes=3_000_000)
    if r.blocked:
        raise HTTPException(400, r.error)
    if r.error:
        raise HTTPException(502, r.error)
    raw = r.body.decode(r.charset or "utf-8", errors="replace")
    parsed = sve_parse.extract(r.body, r.url, r.headers, r.charset)
    imgs = parsed.get("images") or []
    scripts = re.findall(r"<script\b[^>]*>", raw, re.I)
    ext_scripts = [s for s in scripts if re.search(r'\bsrc=["\']', s, re.I)]
    blocking_scripts = [s for s in ext_scripts if not re.search(r"\b(?:defer|async|type=['\"]module['\"])\b", s, re.I)]
    stylesheets = re.findall(r'<link\b[^>]*rel=["\']stylesheet["\'][^>]*>', raw, re.I)
    inline_styles = re.findall(r"<style\b[^>]*>([\s\S]*?)</style>", raw, re.I)
    dom_nodes = len(re.findall(r"<[a-z][a-z0-9-]*\b", raw, re.I))
    no_dims = sum(1 for i in imgs if not i.get("has_dims"))
    no_alt = sum(1 for i in imgs if not i.get("alt") and not i.get("decorative"))
    html_kb = round(len(r.body) / 1024, 1)
    inline_css_kb = round(sum(len(x.encode("utf-8")) for x in inline_styles) / 1024, 1)

    # Deterministic heuristic risk ratings based on observed HTML metrics
    lcp_risk = "good" if html_kb < 90 and len(blocking_scripts) <= 2 else ("needs_improvement" if len(blocking_scripts) <= 5 else "poor")
    cls_risk = "good" if no_dims == 0 else ("needs_improvement" if no_dims <= 3 else "poor")
    inp_risk = "good" if dom_nodes < 1200 and len(ext_scripts) <= 10 else ("needs_improvement" if dom_nodes < 2000 else "poor")

    return {
        "url": r.url,
        "status": r.status,
        "html_kb": html_kb,
        "inline_css_kb": inline_css_kb,
        "dom_nodes": dom_nodes,
        "counts": {
            "total_scripts": len(scripts),
            "external_scripts": len(ext_scripts),
            "render_blocking_scripts": len(blocking_scripts),
            "stylesheets": len(stylesheets),
            "images": len(imgs),
            "images_missing_dims": no_dims,
            "images_missing_alt": no_alt,
        },
        "risk": {"lcp": lcp_risk, "cls": cls_risk, "inp": inp_risk},
        "render_blocking_list": parsed.get("render_blocking_scripts") or [],
        "note": "Observed from raw HTML response; run PageSpeed Insights in Technical Health for real CrUX field metrics.",
    }


SCHEMA_RULES = {
    "Organization": {"req": ["name", "url"], "rec": ["logo", "sameAs", "contactPoint"]},
    "LocalBusiness": {"req": ["name", "address"], "rec": ["telephone", "openingHoursSpecification", "url", "geo"]},
    "Dentist": {"req": ["name", "address"], "rec": ["telephone", "url", "priceRange"]},
    "WebSite": {"req": ["name", "url"], "rec": ["potentialAction"]},
    "BreadcrumbList": {"req": ["itemListElement"], "rec": []},
    "Article": {"req": ["headline", "author", "datePublished"], "rec": ["image", "dateModified", "publisher"]},
    "BlogPosting": {"req": ["headline", "author", "datePublished"], "rec": ["image", "dateModified", "publisher"]},
    "Product": {"req": ["name"], "rec": ["image", "description", "brand", "offers", "aggregateRating"]},
    "Service": {"req": ["name"], "rec": ["provider", "areaServed", "description"]},
    "FAQPage": {"req": ["mainEntity"], "rec": []},
    "HowTo": {"req": ["name", "step"], "rec": ["totalTime", "image"]},
    "VideoObject": {"req": ["name", "thumbnailUrl", "uploadDate"], "rec": ["description", "duration"]},
}


def _flatten_schema_nodes(payload) -> list[dict]:
    nodes: list[dict] = []
    stack = payload if isinstance(payload, list) else [payload]
    while stack:
        cur = stack.pop(0)
        if isinstance(cur, list):
            stack = cur + stack
        elif isinstance(cur, dict):
            if "@graph" in cur and isinstance(cur["@graph"], list):
                stack = cur["@graph"] + stack
            elif "@type" in cur:
                nodes.append(cur)
    return nodes


@router.post("/api/vantage/schema-inspect", include_in_schema=False)
@router.post("/api/papermark/schema-inspect")
def vantage_schema_inspect(url: str = Body("", embed=False), jsonld: str = Body("", embed=False)):
    blocks = []
    source_url = ""
    if jsonld.strip():
        try:
            blocks = [json.loads(jsonld)]
        except json.JSONDecodeError as exc:
            raise HTTPException(422, f"Invalid JSON-LD: {exc.msg}") from exc
    elif url.strip():
        u = normalize_url(url)
        if not u:
            raise HTTPException(422, "Invalid URL")
        r = _fx().follow(u, max_bytes=2_000_000)
        if r.blocked:
            raise HTTPException(400, r.error)
        if r.error or r.status != 200:
            raise HTTPException(502, r.error or f"HTTP {r.status}")
        source_url = r.url
        parsed = sve_parse.extract(r.body, r.url, r.headers, r.charset)
        blocks = parsed.get("jsonld") or []
    else:
        raise HTTPException(422, "Provide either a URL or JSON-LD code")

    nodes = _flatten_schema_nodes(blocks)
    reports = []
    for n in nodes[:40]:
        raw_type = n.get("@type")
        tname = raw_type[0] if isinstance(raw_type, list) and raw_type else str(raw_type or "Unknown")
        spec = SCHEMA_RULES.get(tname, {"req": [], "rec": []})
        missing_req = [k for k in spec["req"] if not n.get(k)]
        missing_rec = [k for k in spec["rec"] if not n.get(k)]
        reports.append(
            {
                "type": tname,
                "id": n.get("@id") or "",
                "valid_required": not missing_req,
                "missing_required": missing_req,
                "missing_recommended": missing_rec,
                "preview": {
                    "title": n.get("headline") or n.get("name") or "",
                    "description": n.get("description") or "",
                    "url": n.get("url") or source_url,
                    "faqs": [
                        {"q": q.get("name"), "a": (q.get("acceptedAnswer") or {}).get("text")}
                        for q in (n.get("mainEntity") or [])[:5]
                        if isinstance(q, dict)
                    ]
                    if tname == "FAQPage"
                    else [],
                    "breadcrumbs": [
                        {"pos": b.get("position"), "name": b.get("name"), "item": b.get("item")}
                        for b in (n.get("itemListElement") or [])[:6]
                        if isinstance(b, dict)
                    ]
                    if tname == "BreadcrumbList"
                    else [],
                    "brand": (n.get("brand") or {}).get("name") if isinstance(n.get("brand"), dict) else n.get("brand"),
                    "price": ((n.get("offers") or [{}])[0] if isinstance(n.get("offers"), list) else (n.get("offers") or {})).get("price")
                    if isinstance(n.get("offers"), (dict, list))
                    else None,
                },
            }
        )
    return {
        "source_url": source_url,
        "node_count": len(nodes),
        "raw_jsonld": json.dumps(blocks if len(blocks) != 1 else blocks[0], indent=2),
        "reports": reports,
    }


@router.post("/api/vantage/ai-simulate", include_in_schema=False)
@router.post("/api/papermark/ai-simulate")
def vantage_ai_simulate(
    req: Request,
    prompt: str = Body(...),
    aliases: list[str] = Body(default=[]),
    providers: list[str] = Body(default=["openai", "gemini", "perplexity"]),
):
    prompt = (prompt or "").strip()
    if not prompt:
        raise HTTPException(422, "Enter a prompt to simulate")
    k = srv.keys_for(req)
    results = []
    for prov in providers[:5]:
        try:
            defaults = {"openai": ("OPENAI_MODEL", "gpt-4o-mini"), "gemini": ("GEMINI_MODEL", "gemini-2.5-flash"),
                        "perplexity": ("PERPLEXITY_MODEL", "sonar")}
            if prov not in defaults:
                results.append({"provider": prov, "status": "unsupported", "error": f"Simulator supports openai, gemini, perplexity (got {prov})"})
                continue
            import growth_routes  # lazy: growth_routes imports this module

            # through the LLM gateway: limits, budget, retry, cost log; task "visibility" = sent as typed, never cached
            out = growth_routes.llm_complete(k, prov, [{"role": "user", "content": prompt}], k.get(defaults[prov][0]) or defaults[prov][1],
                                             task="visibility")
            text, model_used = out["text"], out["model"]
            citations = out["citations"] if prov == "perplexity" else []

            mentions = []
            for alias in aliases:
                a = (alias or "").strip()
                if a:
                    for m in re.finditer(r"(?<!\w)" + re.escape(a) + r"(?!\w)", text, re.I):
                        mentions.append({"alias": a, "start": m.start(), "end": m.end()})
            mentions.sort(key=lambda x: x["start"])
            assess = sve_int.assess_mentions(text, mentions)
            results.append(
                {
                    "provider": prov,
                    "model": model_used,
                    "status": "ok",
                    "mentioned": bool(mentions),
                    "mention_count": len(mentions),
                    "sentiment": assess["sentiment_candidate"],
                    "recommendation": assess["recommendation_candidate"],
                    "citations": citations[:12],
                    "text": text[:2500],
                }
            )
        except HTTPException as exc:
            results.append({"provider": prov, "status": "not_configured" if exc.status_code == 400 else "error", "error": exc.detail})
    return {"prompt": prompt, "results": results, "simulated_at": _now()}
