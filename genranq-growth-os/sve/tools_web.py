"""Free SEO tools: one public page per tool (script-free form) and a JSON API, both rate-limited as public routes."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Form, Request
from fastapi.responses import JSONResponse

from . import web
from .deps import get_fetcher
from .errors import AppError
from .tools import TOOLS, ToolError, run_tool

router = APIRouter(tags=["free tools"])


def _catalogue(q: str = ""):
    needle = q.strip().lower()[:80]
    groups: dict[str, list] = {}
    for name, spec in TOOLS.items():
        if needle and needle not in f"{name} {spec['title']} {spec['category']} {spec.get('help', '')}".lower():
            continue
        groups.setdefault(spec["category"], []).append({"name": name, "title": spec["title"], "network": spec["network"]})
    return groups


@router.get("/tools", include_in_schema=False)
def tools_index(request: Request, q: str = ""):
    return web.render(request, "tools.html", groups=_catalogue(q), tool=None, q=q.strip()[:80], total=len(TOOLS))


@router.get("/tools/{name}", include_in_schema=False)
def tool_form(request: Request, name: str):
    if name not in TOOLS:
        raise AppError(404, "Tool not found")
    return web._pre_csrf_page(request, "tools.html", groups=_catalogue(), tool={"name": name, **TOOLS[name]}, values={})


@router.post("/tools/{name}", include_in_schema=False)
async def tool_submit(request: Request, name: str, csrf: str = Form(""), fetcher=Depends(get_fetcher)):
    web._check_pre_csrf(request, csrf)
    if name not in TOOLS:
        raise AppError(404, "Tool not found")
    form = await request.form()
    values = {k: v for k, v in form.items() if k != "csrf" and isinstance(v, str)}
    result, error = None, None
    try:
        result = run_tool(name, values, fetcher)
    except ToolError as e:
        error = str(e)
    return web._pre_csrf_page(request, "tools.html", status=422 if error else 200, groups=_catalogue(),
                              tool={"name": name, **TOOLS[name]}, values=values, result=result, tool_error=error)


@router.get("/api/v1/public/tools")
def api_tools():
    return {name: {k: v for k, v in spec.items() if k != "fn"} for name, spec in TOOLS.items()}


@router.post("/api/v1/public/tools/{name}")
def api_tool(name: str, values: dict = Body(...), fetcher=Depends(get_fetcher)):
    try:
        return run_tool(name, values, fetcher)
    except ToolError as e:
        return JSONResponse({"detail": str(e)}, status_code=404 if str(e) == "Unknown tool" else 422)
