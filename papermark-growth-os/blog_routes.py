"""Hosted blogs (Paperr parity): a fast, SEO-ready blog in one step, served by this backend.

- Create a blog with just a name: it is live at /b/<slug>/ at once, at <slug>.<BLOG_BASE_DOMAIN> when that
  wildcard domain is configured (free subdomain), and on the customer's own domain after verification.
- Posts in Markdown: drafts, publish, scheduled publish (publish_at), tags, cover image, per-post SEO fields.
- SEO on by default: titles, meta descriptions, canonical URLs, Open Graph/Twitter tags, JSON-LD
  (Blog, BlogPosting, BreadcrumbList), sitemap.xml, robots.txt, RSS, tag pages, related posts, pre-publish SEO check.
- Speed on by default: server-rendered HTML, one inline stylesheet, no JavaScript, system fonts,
  lazy images, ETag + cache headers (gzip via the app middleware).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import io
import json
import math
import re
import secrets
import time
from datetime import UTC, datetime
from email.utils import format_datetime
from urllib.parse import urlsplit

import db
import growth_routes as g
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

router = APIRouter()
srv = None  # server module, set by server.py

RESERVED = {"api", "www", "app", "admin", "mail", "static", "assets", "b", "blog"}
MAX_POSTS = 2000
VERIFY_PATH = "/.well-known/papermark-blog.txt"
PENDING_DAYS = 7  # an unverified domain claim blocks other blogs from that domain for this long
LEGACY_VERIFY_PATH = "/.well-known/vantage-blog.txt"


# ================================================================ markdown (safe subset, escapes all raw HTML)

_INLINE = [
    # no [ or ] in an image's alt or src: the link rule below would otherwise write <a href="…"> (with quotes) inside them
    (re.compile(r"!\[([^\[\]]*)\]\((https?://[^\s()\[\]]+)\)"), lambda m: f'<img src="{m[2]}" alt="{m[1]}" loading="lazy" decoding="async">'),
    (re.compile(r"\[([^\]]+)\]\(((?:https?://|/|#)[^\s)]*)\)"), lambda m: f'<a href="{m[2]}">{m[1]}</a>'),
    (re.compile(r"`([^`]+)`"), lambda m: f"<code>{m[1]}</code>"),
    (re.compile(r"\*\*([^*]+)\*\*"), lambda m: f"<strong>{m[1]}</strong>"),
    (re.compile(r"(?<![*\w])\*([^*\n]+)\*(?![*\w])"), lambda m: f"<em>{m[1]}</em>"),
]


def _inline(s: str) -> str:
    s = html.escape(s, quote=True)
    for rx, fn in _INLINE:
        s = rx.sub(fn, s)
    return s


def md_to_html(md: str) -> str:
    out, para, lst, code, tbl = [], [], None, None, None

    def flush():
        nonlocal para, lst, tbl
        if tbl:
            head, *rows = tbl
            cells = lambda r, t: "".join(f"<{t}>{_inline(c)}</{t}>" for c in r)  # noqa: E731
            out.append(f"<div class=t><table><thead><tr>{cells(head, 'th')}</tr></thead><tbody>"
                       + "".join(f"<tr>{cells(r, 'td')}</tr>" for r in rows) + "</tbody></table></div>")
            tbl = None
        if para:
            out.append(f"<p>{_inline(' '.join(para))}</p>")
            para = []
        if lst:
            tag, items = lst
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + f"</{tag}>")
            lst = None

    for line in md.replace("\r\n", "\n").split("\n"):
        if code is not None:
            if line.startswith("```"):
                out.append(f"<pre><code>{html.escape(chr(10).join(code))}</code></pre>")
                code = None
            else:
                code.append(line)
            continue
        s = line.strip()
        if s.startswith("```"):
            flush()
            code = []
        elif not s:
            flush()
        elif m := re.match(r"(#{1,4})\s+(.*)", s):
            flush()
            n = max(2, len(m[1]))  # the post title is the page's only h1
            out.append(f'<h{n} id="{slugify(m[2])}">{_inline(m[2])}</h{n}>')
        elif m := re.match(r"([-*+]|\d+[.)])\s+(.*)", s):
            para and flush()
            tag = "ol" if m[1][0].isdigit() else "ul"
            if not lst or lst[0] != tag:
                flush()
                lst = (tag, [])
            lst[1].append(m[2])
        elif s.startswith("|") and s.endswith("|") and len(s) > 2:
            if tbl is None:
                flush()
                tbl = []
            if not re.fullmatch(r"\|[\s:|-]+\|", s):  # skip the |---|---| separator row
                tbl.append([c.strip() for c in s.strip("|").split("|")])
        elif s.startswith(">"):
            flush()
            out.append(f"<blockquote><p>{_inline(s.lstrip('> '))}</p></blockquote>")
        elif re.fullmatch(r"(-{3,}|\*{3,})", s):
            flush()
            out.append("<hr>")
        else:
            if lst:
                flush()
            para.append(s)
    if code is not None:
        out.append(f"<pre><code>{html.escape(chr(10).join(code))}</code></pre>")
    flush()
    return "\n".join(out)


def faq_jsonld(faq: list[dict]) -> dict:
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faq]}


def plain(md: str) -> str:
    t = re.sub(r"```.*?```", " ", md, flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    return re.sub(r"\s+", " ", re.sub(r"[#>*`_|-]+", " ", t)).strip()


def slugify(s: str) -> str:
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")[:80] or "post"


# ================================================================ state


def _blogs(ws: dict) -> dict:
    return ws.setdefault("blogs", {})


def _blog(ws: dict, bid: str) -> dict:
    b = _blogs(ws).get(bid)
    if not b:
        raise HTTPException(404, "Blog not found")
    return b


def _all_blogs() -> list[tuple[str, dict]]:
    # ponytail: scans every workspace per public request; index by slug/domain if blogs reach thousands
    with g._LOCK:
        return [(k, b) for k, ws in g._load()["workspaces"].items() for b in (ws.get("blogs") or {}).values()]


def _by_slug(slug: str) -> tuple[str, dict] | None:
    return next(((k, b) for k, b in _all_blogs() if b["slug"] == slug), None)


def base_domain() -> str:
    return (srv.env_keys().get("BLOG_BASE_DOMAIN") or "").strip().lower().strip(".")


def _bare(name: str) -> str:
    n = (name or "").strip()
    return (urlsplit(n if "//" in n else "https://" + n).hostname or "").lower().removeprefix("www.")


def app_hosts(req: Request | None = None) -> set[str]:
    """The app's own hostnames: PUBLIC_URL, APP_HOSTS (comma-separated, e.g. the host's own *.onrender.com address), the
    CNAME target and the address of this request. Never a blog's domain: they already reach this server, so a claim on one
    would 'verify' and then serve a blog instead of the app, on the origin that holds everyone's sign-in."""
    k = srv.env_keys()
    names = [k.get("PUBLIC_URL", ""), k.get("BLOG_CNAME_TARGET", ""), *k.get("APP_HOSTS", "").split(","), req.url.hostname if req else ""]
    return {h for n in names if (h := _bare(n))}


def host_to_slug(host: str, path: str = "/") -> str | None:
    """Blog slug for a request Host: a verified custom domain or <slug>.<BLOG_BASE_DOMAIN>; None for the app itself.
    A domain still waiting for verification serves only its verification file."""
    host = _bare(host)
    if not host or host in app_hosts():
        return None
    bd = base_domain()
    if bd and host.endswith("." + bd):
        sub = host[: -len(bd) - 1]
        return sub if sub and "." not in sub and sub not in RESERVED else None
    if host == "localhost" or re.fullmatch(r"[\d.]+|\[?[0-9a-f:]+\]?", host):
        return None  # the app itself, never a blog domain
    slug, verified, _ = _domain_map().get(host, (None, False, ""))
    return slug if verified or path in (VERIFY_PATH, LEGACY_VERIFY_PATH) else None


_DOMAINS = {"at": 0.0, "map": {}}  # set "at" to 0 to rebuild at once (after a domain change)


def _domain_map() -> dict:
    # every request passes here (BlogHostMiddleware), so the store scan is cached for 30 s, not run per request
    if time.monotonic() - _DOMAINS["at"] > 30:
        m = {}
        for _, b in _all_blogs():
            d = b.get("domain") or {}
            new = (b["slug"], bool(d.get("verified")), d.get("added_at") or "")
            old = m.get(d.get("name"))  # one name, several claims: the verified one, else the newest
            if d.get("name") and (d.get("verified") or d.get("pending")) and (not old or (old[1], old[2]) < (new[1], new[2])):
                m[d["name"]] = new
        _DOMAINS.update(at=time.monotonic(), map=m)
    return _DOMAINS["map"]


def blog_url(b: dict, req: Request | None = None) -> str:
    d = b.get("domain") or {}
    if d.get("verified"):
        return f"https://{d['name']}"
    if base_domain():
        return f"https://{b['slug']}.{base_domain()}"
    root = str(req.base_url).rstrip("/") if req else ""
    return f"{root}/b/{b['slug']}"


def _now_dt() -> datetime:
    return datetime.now(UTC)


def is_live(p: dict) -> bool:
    return p["status"] == "published" and (p.get("publish_at") or "") <= _now_dt().isoformat(timespec="seconds")


def seo_check(b: dict, p: dict) -> list[dict]:
    body = p.get("body") or ""
    words = len(plain(body).split())
    title = p.get("meta_title") or p["title"]
    desc = p.get("meta_description") or p.get("excerpt") or ""
    imgs = re.findall(r"!\[([^\]]*)\]", body)
    internal = re.findall(r"\]\((/[^)]*|" + re.escape(blog_url(b)) + r"[^)]*)\)", body)
    checks = [
        ("Title is 30–60 characters", 30 <= len(title) <= 60, f"{len(title)} characters"),
        ("Meta description is 70–160 characters", 70 <= len(desc) <= 160, f"{len(desc)} characters" if desc else "missing: the first lines are used"),
        ("At least 300 words", words >= 300, f"{words} words"),
        ("Uses subheadings (##)", bool(re.search(r"^#{2,4}\s", body, re.M)), ""),
        ("Every image has alt text", all(a.strip() for a in imgs), f"{sum(not a.strip() for a in imgs)} missing" if imgs else "no images"),
        ("Short, readable URL", len(p["slug"]) <= 60 and p["slug"].count("-") <= 8, p["slug"]),
        ("Links to another post on this blog", bool(internal), ""),
        ("Has a cover image (used for social cards)", bool(p.get("cover")), ""),
    ]
    return [{"check": c, "ok": ok, "detail": d} for c, ok, d in checks]


def _post_out(b: dict, p: dict) -> dict:
    return {k: v for k, v in p.items()} | {"live": is_live(p), "url": f"{blog_url(b)}/{p['slug']}", "seo": seo_check(b, p),
                                           "words": len(plain(p.get("body") or "").split())}


def _blog_out(b: dict, req: Request | None = None) -> dict:
    posts = b["posts"].values()
    return {k: v for k, v in b.items() if k != "posts"} | {
        "url": blog_url(b, req), "path_url": f"/b/{b['slug']}/",
        "free_subdomain": f"{b['slug']}.{base_domain()}" if base_domain() else None,
        "posts_total": len(b["posts"]), "posts_live": sum(is_live(p) for p in posts),
    }


# ================================================================ admin API


def _unique_slug(want: str) -> str:
    taken = {b["slug"] for _, b in _all_blogs()}
    s = slugify(want)[:40] or "blog"
    s = s if s not in RESERVED else s + "-blog"
    n, cand = 2, s
    while cand in taken:
        cand, n = f"{s}-{n}", n + 1
    return cand


@router.get("/api/blogs")
def blogs_list(req: Request):
    return {"blogs": [_blog_out(b, req) for b in _blogs(g._read(g._key(req))).values()], "base_domain": base_domain() or None}


@router.post("/api/blogs")
def blogs_create(req: Request, body: dict = Body(...)):
    name = str(body.get("name") or "").strip()[:80]
    if not name:
        raise HTTPException(422, "Give your blog a name")
    b = {
        "id": g._id("BLG"),
        "slug": _unique_slug(body.get("slug") or name),
        "name": name,
        "tagline": str(body.get("tagline") or "")[:160],
        "author": str(body.get("author") or "")[:80],
        "language": str(body.get("language") or "en")[:5],
        "accent": body.get("accent") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(body.get("accent") or "")) else "#4338CA",
        "links": [],
        "domain": None,
        "created_at": g._now(),
        "posts": {},
    }
    with g._ws(g._key(req)) as ws:
        _blogs(ws)[b["id"]] = b
    return _blog_out(b, req)


@router.patch("/api/blogs/{bid}")
def blogs_update(req: Request, bid: str, body: dict = Body(...)):
    with g._ws(g._key(req)) as ws:
        b = _blog(ws, bid)
        for k, n in (("name", 80), ("tagline", 160), ("author", 80), ("language", 5), ("description", 300)):
            if k in body:
                b[k] = str(body[k] or "")[:n]
        if re.fullmatch(r"#[0-9a-fA-F]{6}", str(body.get("accent") or "")):
            b["accent"] = body["accent"]
        if "links" in body:  # header navigation: [{label, url}]
            b["links"] = [{"label": str(x.get("label"))[:40], "url": str(x.get("url"))[:300]} for x in body["links"][:8]
                          if str(x.get("url", "")).startswith(("https://", "http://", "/"))]
        return _blog_out(b, req)


@router.delete("/api/blogs/{bid}")
def blogs_delete(req: Request, bid: str):
    with g._ws(g._key(req)) as ws:
        _blogs(ws).pop(bid, None)
    return {"ok": True}


@router.post("/api/blogs/{bid}/domain")
def domain_set(req: Request, bid: str, domain: str = Body(..., embed=True)):
    name = (urlsplit(domain if "//" in domain else "https://" + domain).hostname or "").lower().removeprefix("www.")
    if not re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}", name):
        raise HTTPException(422, "Enter a domain like blog.example.com")
    if base_domain() and name.endswith(base_domain()):
        raise HTTPException(422, "That is a free subdomain; it works without connecting")
    if name in app_hosts(req):
        raise HTTPException(422, "That is this app's own address, so it can't be a blog's domain")
    stale = datetime.fromtimestamp(time.time() - PENDING_DAYS * 86400, UTC).isoformat(timespec="seconds")
    if any((d := b.get("domain") or {}).get("name") == name and b["id"] != bid and (d.get("verified") or d.get("added_at", "") > stale)
           for _, b in _all_blogs()):  # an unverified claim stops blocking others after PENDING_DAYS
        raise HTTPException(409, "Another blog already uses that domain")
    with g._ws(g._key(req)) as ws:
        b = _blog(ws, bid)
        b["domain"] = {"name": name, "token": secrets.token_hex(12), "verified": False, "pending": True, "added_at": g._now()}
        out = _blog_out(b, req)
    _DOMAINS["at"] = 0  # after the save, so the next request sees the new domain
    target = srv.env_keys().get("BLOG_CNAME_TARGET") or (f"blogs.{base_domain()}" if base_domain() else urlsplit(str(req.base_url)).hostname)
    return out | {"dns": [{"type": "CNAME", "name": name, "value": target,
                           "note": "Point the domain at this server. For a root domain use an A/ALIAS record to the server's IP."}],
                  "verify_url": f"http://{name}{VERIFY_PATH}"}


@router.post("/api/blogs/{bid}/domain/verify")
def domain_verify(req: Request, bid: str):
    """Verify that the custom domain serves this blog's token at the Papermark verification path."""
    with g._ws(g._key(req)) as ws:
        d = (_blog(ws, bid).get("domain") or {}).copy()
    if not d:
        raise HTTPException(422, "Connect a domain first")
    if d["name"] in app_hosts(req):  # claimed before app hosts were refused
        raise HTTPException(422, "That is this app's own address, so it can't be a blog's domain. Remove it and connect another")
    r = g._fetcher().follow(f"http://{d['name']}{VERIFY_PATH}", max_bytes=10_000)
    ok = r.status == 200 and r.body.decode("utf-8", "replace").strip() == d["token"]
    with g._ws(g._key(req)) as ws:
        b = _blog(ws, bid)
        b["domain"].update(verified=ok, pending=not ok, checked_at=g._now(),
                           detail="Connected" if ok else f"Not pointing here yet ({r.error or 'HTTP ' + str(r.status)}). DNS can take up to 48 hours.")
        out = _blog_out(b, req)
    _DOMAINS["at"] = 0
    return out


@router.delete("/api/blogs/{bid}/domain")
def domain_remove(req: Request, bid: str):
    with g._ws(g._key(req)) as ws:
        _blog(ws, bid)["domain"] = None
    _DOMAINS["at"] = 0
    return {"ok": True}


def _save_post(b: dict, p: dict, body: dict) -> None:
    if "title" in body:
        p["title"] = str(body["title"] or "").strip()[:200] or "Untitled"
    if "body" in body:
        p["body"] = str(body["body"] or "")[:300_000]
    for k, n in (("excerpt", 300), ("meta_title", 70), ("meta_description", 200), ("canonical", 500), ("cover_alt", 200)):
        if k in body:
            p[k] = str(body[k] or "")[:n]
    if "cover" in body:
        p["cover"] = _cover_ok(str(body["cover"] or ""))
    if "tags" in body:
        tags = body["tags"].split(",") if isinstance(body["tags"], str) else body["tags"]
        p["tags"] = list(dict.fromkeys(t.strip()[:40] for t in tags if t.strip()))[:10]
    if "noindex" in body:
        p["noindex"] = bool(body["noindex"])
    if "faq" in body:
        p["faq"] = [{"q": str(f.get("q") or "")[:300], "a": str(f.get("a") or "")[:2000]}
                    for f in body["faq"] or [] if isinstance(f, dict) and f.get("q") and f.get("a")][:20]
    if body.get("slug") or "slug" not in p:
        want = slugify(body.get("slug") or p["title"])
        taken = {q["slug"] for q in b["posts"].values() if q["id"] != p["id"]}
        n, cand = 2, want
        while cand in taken or cand in ("tag", "feed.xml", "sitemap.xml", "robots.txt"):
            cand, n = f"{want}-{n}", n + 1
        p["slug"] = cand
    if "status" in body:
        st = body["status"]
        if st not in ("draft", "published"):
            raise HTTPException(422, "status must be draft or published")
        if st == "published" and p["status"] != "published":
            p["published_at"] = p.get("published_at") or g._now()
        p["status"] = st
    if "publish_at" in body:
        at = str(body["publish_at"] or "")
        if at:
            try:
                at = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(UTC).isoformat(timespec="seconds")
            except ValueError as e:
                raise HTTPException(422, "publish_at must be an ISO date-time") from e
        p["publish_at"] = at
        if at:
            p["published_at"] = at
    p["updated_at"] = g._now()


@router.get("/api/blogs/{bid}/posts")
def posts_list(req: Request, bid: str):
    b = _blog(g._read(g._key(req)), bid)
    rows = [{k: v for k, v in _post_out(b, p).items() if k != "body"} for p in b["posts"].values()]
    return {"blog": _blog_out(b, req), "posts": sorted(rows, key=lambda p: p.get("published_at") or p["created_at"], reverse=True)}


@router.post("/api/blogs/{bid}/posts")
def posts_create(req: Request, bid: str, body: dict = Body(...)):
    with g._ws(g._key(req)) as ws:
        b = _blog(ws, bid)
        if len(b["posts"]) >= MAX_POSTS:
            raise HTTPException(422, f"A blog holds up to {MAX_POSTS} posts")
        p = {"id": g._id("PST"), "title": "Untitled", "body": "", "status": "draft", "tags": [], "created_at": g._now()}
        _save_post(b, p, {"title": body.get("title") or "Untitled"} | body)
        b["posts"][p["id"]] = p
        return _post_out(b, p)


@router.get("/api/blogs/{bid}/posts/{pid}")
def posts_get(req: Request, bid: str, pid: str):
    b = _blog(g._read(g._key(req)), bid)
    p = b["posts"].get(pid) or (_ for _ in ()).throw(HTTPException(404, "Post not found"))
    return _post_out(b, p)


@router.patch("/api/blogs/{bid}/posts/{pid}")
def posts_update(req: Request, bid: str, pid: str, body: dict = Body(...)):
    with g._ws(g._key(req)) as ws:
        b = _blog(ws, bid)
        p = b["posts"].get(pid)
        if not p:
            raise HTTPException(404, "Post not found")
        _save_post(b, p, body)
        return _post_out(b, p)


@router.delete("/api/blogs/{bid}/posts/{pid}")
def posts_delete(req: Request, bid: str, pid: str):
    with g._ws(g._key(req)) as ws:
        _blog(ws, bid)["posts"].pop(pid, None)
    return {"ok": True}


@router.post("/api/blogs/{bid}/preview", response_class=HTMLResponse)
def posts_preview(req: Request, bid: str, body: dict = Body(...)):
    """Render unsaved or draft content exactly as it will look, marked noindex."""
    b = _blog(g._read(g._key(req)), bid)
    p = {"id": "preview", "title": "Untitled", "body": "", "status": "draft", "tags": [], "created_at": g._now()}
    _save_post({"posts": {}}, p, body)
    return HTMLResponse(render_post(b, p, req, preview=True))


# ================================================================ public rendering

CSS = """*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}body{margin:0;font:17px/1.7 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#1d1f2b;background:#fff}
a{color:var(--a)}header,main,footer{max-width:720px;margin:0 auto;padding:0 20px}header{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:baseline;padding-top:28px;padding-bottom:18px;border-bottom:1px solid #eceef3}
header .n{font:600 20px/1.2 Georgia,"Times New Roman",serif;color:#1d1f2b;text-decoration:none}header nav{display:flex;gap:14px;font-size:14px;margin-left:auto}header nav a{color:#5b6070;text-decoration:none}
.t{color:#6b7080;font-size:14px;width:100%}h1{font:600 clamp(28px,5vw,40px)/1.15 Georgia,"Times New Roman",serif;margin:34px 0 10px;letter-spacing:-.01em}
h2{font-size:24px;line-height:1.3;margin:36px 0 8px}h3{font-size:19px;margin:28px 0 6px}.m{color:#6b7080;font-size:14px}.m a{color:inherit}
img{max-width:100%;height:auto;border-radius:8px}figure{margin:22px 0}pre{background:#f5f6f9;padding:14px;border-radius:8px;overflow:auto;font-size:14px}
code{font:14px ui-monospace,Consolas,monospace;background:#f5f6f9;padding:1px 4px;border-radius:4px}pre code{background:none;padding:0}
table{border-collapse:collapse;width:100%;font-size:15px}.t{overflow-x:auto;margin:22px 0}th,td{border:1px solid #e3e5ec;padding:8px 10px;text-align:left;vertical-align:top}th{background:#f6f7fa}blockquote{margin:22px 0;padding:2px 18px;border-left:3px solid var(--a);color:#4a4f60}hr{border:0;border-top:1px solid #eceef3;margin:32px 0}
.l{list-style:none;padding:0;margin:26px 0}.l li{padding:18px 0;border-bottom:1px solid #eceef3}.l h2{margin:2px 0 4px;font-size:21px}.l h2 a{color:#1d1f2b;text-decoration:none}
.l p{margin:4px 0;color:#4a4f60}.g{display:inline-block;font-size:12.5px;padding:2px 9px;border-radius:99px;background:#f1f2f6;color:#4a4f60;text-decoration:none;margin:0 4px 4px 0}
.r{margin:40px 0 0;padding-top:16px;border-top:1px solid #eceef3}footer{color:#8a8fa0;font-size:13px;padding-top:36px;padding-bottom:40px}.pv{background:#fff7e0;padding:8px 20px;font-size:13px;text-align:center}"""


def _page(b: dict, req: Request | None, *, title: str, desc: str, canonical: str, body: str, ld: list[dict],
          og_type: str = "website", image: str = "", noindex: bool = False, preview: bool = False) -> str:
    e = html.escape
    root = blog_url(b, req)
    nav = "".join(f'<a href="{e(x["url"])}">{e(x["label"])}</a>' for x in b.get("links") or [])
    meta = [f'<meta name="description" content="{e(desc)}">', f'<link rel="canonical" href="{e(canonical)}">',
            f'<meta property="og:type" content="{og_type}">', f'<meta property="og:title" content="{e(title)}">',
            f'<meta property="og:description" content="{e(desc)}">', f'<meta property="og:url" content="{e(canonical)}">',
            f'<meta property="og:site_name" content="{e(b["name"])}">',
            f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">',
            f'<link rel="alternate" type="application/rss+xml" title="{e(b["name"])}" href="{e(root)}/feed.xml">']
    if image:
        meta.append(f'<meta property="og:image" content="{e(image)}">')
    if noindex or preview:
        meta.append('<meta name="robots" content="noindex">')
    lds = "".join('<script type="application/ld+json">' + json.dumps(x, ensure_ascii=False).replace("</", "<\\/") + "</script>" for x in ld)
    tagline = f"<div class=t>{e(b['tagline'])}</div>" if b.get("tagline") else ""
    return (f'<!doctype html><html lang="{e(b.get("language") or "en")}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title>{"".join(meta)}{lds}'
            f'<style>:root{{--a:{b.get("accent") or "#4338CA"}}}{CSS}</style></head><body>'
            f'{"<div class=pv>Preview · not published</div>" if preview else ""}'
            f'<header><a class="n" href="{e(root)}/">{e(b["name"])}</a><nav>{nav}<a href="{e(root)}/feed.xml">RSS</a></nav>'
            f"{tagline}</header>"
            f'<main>{body}</main><footer>© {datetime.now(UTC).year} {e(b["name"])}</footer></body></html>')


def _date_safe(iso: str | None) -> str:
    try:
        d = datetime.fromisoformat(iso) if iso else None
        return f"{d.day} {d.strftime('%b %Y')}" if d else ""
    except ValueError:
        return ""


def _live_posts(b: dict) -> list[dict]:
    return sorted([p for p in b["posts"].values() if is_live(p)], key=lambda p: p.get("published_at") or "", reverse=True)


def _desc(p: dict) -> str:
    d = p.get("meta_description") or p.get("excerpt") or plain(p.get("body") or "")
    return d[:157] + "…" if len(d) > 160 else d


def _list_html(b: dict, posts: list[dict], root: str) -> str:
    e = html.escape
    return "<ul class=l>" + "".join(
        f'<li><div class=m>{_date_safe(p.get("published_at"))}</div><h2><a href="{e(root)}/{e(p["slug"])}">{e(p["title"])}</a></h2>'
        f'<p>{e(_desc(p))}</p></li>' for p in posts) + "</ul>"


def render_index(b: dict, req: Request | None, tag: str | None = None) -> str:
    e, root = html.escape, blog_url(b, req)
    posts = [p for p in _live_posts(b) if not tag or tag in p.get("tags", [])]
    title = f"{tag} · {b['name']}" if tag else (f"{b['name']} · {b['tagline']}" if b.get("tagline") else b["name"])
    desc = b.get("description") or b.get("tagline") or f"Articles from {b['name']}."
    canonical = f"{root}/tag/{slugify(tag)}" if tag else f"{root}/"
    body = (f"<h1>{e(tag) if tag else e(b['name'])}</h1>" + (f"<p class=m>{e(desc)}</p>" if not tag else "")
            + (_list_html(b, posts, root) if posts else "<p class=m>No posts yet.</p>"))
    ld = [{"@context": "https://schema.org", "@type": "Blog", "name": b["name"], "url": f"{root}/", "description": desc,
           "blogPost": [{"@type": "BlogPosting", "headline": p["title"], "url": f"{root}/{p['slug']}",
                         "datePublished": p.get("published_at")} for p in posts[:20]]}]
    return _page(b, req, title=title, desc=desc, canonical=canonical, body=body, ld=ld)


def render_post(b: dict, p: dict, req: Request | None, preview: bool = False) -> str:
    e, root = html.escape, blog_url(b, req)
    url = f"{root}/{p['slug']}"
    words = len(plain(p.get("body") or "").split())
    tags = "".join(f'<a class=g href="{e(root)}/tag/{e(slugify(t))}">{e(t)}</a>' for t in p.get("tags") or [])
    sp = urlsplit(root)
    cov = _abs(p.get("cover") or "", f"{sp.scheme}://{sp.netloc}" if sp.netloc else "")
    cover = (f'<figure><img src="{e(cov)}" alt="{e(p.get("cover_alt") or p["title"])}" fetchpriority="high"></figure>'
             if cov else "")
    related = [q for q in _live_posts(b) if q["id"] != p["id"] and set(q.get("tags", [])) & set(p.get("tags", []))][:3]
    rel = f'<section class=r><b>Related</b>{_list_html(b, related, root)}</section>' if related else ""
    author = b.get("author") or b["name"]
    body = (f'<article><h1>{e(p["title"])}</h1><div class=m>{_date_safe(p.get("published_at"))}'
            f'{" · " + e(b["author"]) if b.get("author") else ""} · {max(1, round(words / 220))} min read</div>'
            f'{cover}{md_to_html(p.get("body") or "")}<p>{tags}</p></article>{rel}')
    ld = [{"@context": "https://schema.org", "@type": "BlogPosting", "headline": p["title"][:110], "description": _desc(p),
           "url": url, "mainEntityOfPage": url, "datePublished": p.get("published_at"), "dateModified": p.get("updated_at"),
           "author": {"@type": "Person" if b.get("author") else "Organization", "name": author},
           "publisher": {"@type": "Organization", "name": b["name"]}, "wordCount": words, "keywords": ", ".join(p.get("tags") or []),
           **({"image": cov} if cov else {})},
          {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": 1, "name": b["name"], "item": f"{root}/"},
              {"@type": "ListItem", "position": 2, "name": p["title"], "item": url}]}]
    if p.get("faq"):
        ld.append(faq_jsonld(p["faq"]))
    return _page(b, req, title=p.get("meta_title") or f"{p['title']} · {b['name']}", desc=_desc(p),
                 canonical=p.get("canonical") or url, body=body, ld=ld, og_type="article", image=cov,
                 noindex=p.get("noindex", False), preview=preview)


def _cached(req: Request, content: str | bytes, media: str) -> Response:
    data = content.encode() if isinstance(content, str) else content
    tag = '"' + hashlib.sha256(data).hexdigest()[:20] + '"'
    headers = {"ETag": tag, "Cache-Control": "public, max-age=60, stale-while-revalidate=600", "X-Content-Type-Options": "nosniff"}
    if req.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=headers)
    return Response(data, media_type=media, headers=headers)


def _find(slug: str) -> dict:
    found = _by_slug(slug)
    if not found:
        raise HTTPException(404, "Blog not found")
    return found[1]


# ================================================================ blog images: generate -> crop to the exact size -> fit the file-size cap -> serve
IMG_DIR = g.HERE / "data" / "blog_images"
IMG_TYPES = {"webp": "image/webp", "jpg": "image/jpeg", "png": "image/png"}
_IMG_NAME = re.compile(r"[0-9a-f]{20}\.(webp|jpg|png)")
GEMINI_RATIOS = {"1:1": 1, "3:2": 1.5, "2:3": 2 / 3, "4:3": 4 / 3, "3:4": 0.75, "4:5": 0.8, "5:4": 1.25, "16:9": 16 / 9, "9:16": 9 / 16, "21:9": 21 / 9}


def _cover_ok(c: str) -> str:
    """Covers are https URLs or images this server generated (/b/_img/...)."""
    return c if c.startswith("https://") or (c.startswith("/b/_img/") and _IMG_NAME.fullmatch(c[8:])) else ""


def _abs(url: str, base: str) -> str:
    return url if not url.startswith("/") else base.rstrip("/") + url


def generate_image(k: dict, prompt: str, w: int, h: int, provider: str = "auto") -> tuple[bytes, str]:
    """Raw image bytes from Gemini (nearest supported aspect ratio) or OpenAI. Auto tries Gemini first."""
    order = [provider] if provider in ("gemini", "openai") else ["gemini", "openai"]
    errors = []
    for p in order:
        if p == "gemini" and k.get("GEMINI_KEY"):
            model = k.get("GEMINI_IMAGE_MODEL") or "gemini-2.5-flash-image"
            ratio = min(GEMINI_RATIOS, key=lambda r: abs(math.log(GEMINI_RATIOS[r] * h / w)))
            j = g._call("POST", f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                        headers={"x-goog-api-key": k["GEMINI_KEY"]}, timeout=300,
                        json={"contents": [{"parts": [{"text": prompt}]}],
                              "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": ratio}}}).json()
            for part in ((j.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
                data = (part.get("inlineData") or part.get("inline_data") or {}).get("data")
                if data:
                    return base64.b64decode(data), model
            errors.append("Gemini returned no image (the prompt may have been blocked)")
        elif p == "openai" and k.get("OPENAI_KEY"):
            model = k.get("OPENAI_IMAGE_MODEL") or "gpt-image-1"
            size = "1536x1024" if w / h > 1.2 else "1024x1536" if w / h < 0.83 else "1024x1024"
            j = g._call("POST", "https://api.openai.com/v1/images/generations", headers={"Authorization": f"Bearer {k['OPENAI_KEY']}"},
                        json={"model": model, "prompt": prompt, "size": size, "quality": "high"}, timeout=300).json()
            b64 = (j.get("data") or [{}])[0].get("b64_json")
            if b64:
                return base64.b64decode(b64), model
            errors.append("OpenAI returned no image")
    raise HTTPException(400, "; ".join(errors) or "Add GEMINI_KEY or OPENAI_KEY in API keys to generate blog images")


def fit_image(raw: bytes, w: int, h: int, ext: str, max_bytes: int) -> tuple[bytes, dict]:
    """Centre-crop to exactly w x h, then lower quality (and, if that is not enough, the size) until the file fits."""
    from PIL import Image, ImageOps

    img = ImageOps.fit(Image.open(io.BytesIO(raw)).convert("RGB"), (w, h), Image.LANCZOS)
    q = 90
    while True:
        out = io.BytesIO()
        img.save(out, {"jpg": "JPEG"}.get(ext, ext.upper()), quality=q, optimize=True, **({"method": 6} if ext == "webp" else {}))
        data = out.getvalue()
        if len(data) <= max_bytes or img.width <= 320:
            break
        if q > 50 and ext != "png":
            q -= 10
        else:
            img = img.resize((round(img.width * 0.85), round(img.height * 0.85)), Image.LANCZOS)
    return data, {"width": img.width, "height": img.height, "bytes": len(data), "quality": q if ext != "png" else None,
                  "fits": len(data) <= max_bytes}


@router.post("/api/blog-engine/image")
def engine_image(req: Request, body: dict = Body(...)):
    prompt = str(body.get("prompt") or "").strip()
    if not 10 <= len(prompt) <= 8000:
        raise HTTPException(422, "Write an image prompt (10-8,000 characters)")
    try:
        w, h, mb = int(body.get("width") or 1600), int(body.get("height") or 900), float(body.get("max_mb") or 0.5)
    except (TypeError, ValueError) as e:
        raise HTTPException(422, "width, height and max_mb must be numbers") from e
    ext = {"jpeg": "jpg"}.get(str(body.get("format") or "webp"), str(body.get("format") or "webp"))
    if not (256 <= w <= 4096 and 256 <= h <= 4096) or ext not in IMG_TYPES or not 0.03 <= mb <= 20:
        raise HTTPException(422, "Size 256-4096 px per side, format webp|jpeg|png, max size 0.03-20 MB")
    raw, model = generate_image(srv.keys_for(req), prompt, w, h, str(body.get("provider") or "auto"))
    data, info = fit_image(raw, w, h, ext, int(mb * 1024 * 1024))
    name = f"{secrets.token_hex(10)}.{ext}"
    db.fwrite(IMG_DIR / name, data)
    with g._ws(g._key(req)) as ws:
        g._meter(ws, "images")
    return {"url": f"/b/_img/{name}", "model": model, "format": ext, **info}


@router.get("/b/_img/{name}")
def public_image(name: str):
    data = db.fread(IMG_DIR / name) if _IMG_NAME.fullmatch(name) else None
    if not data:
        raise HTTPException(404, "Image not found")
    return Response(data, media_type=IMG_TYPES[name.rsplit(".", 1)[1]], headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.get("/b/{slug}")
@router.get("/b/{slug}/")
def public_index(req: Request, slug: str):
    return _cached(req, render_index(_find(slug), req), "text/html; charset=utf-8")


@router.get("/b/{slug}/robots.txt")
def public_robots(req: Request, slug: str):
    b = _find(slug)
    return _cached(req, f"User-agent: *\nAllow: /\nSitemap: {blog_url(b, req)}/sitemap.xml\n", "text/plain")


@router.get("/b/{slug}/sitemap.xml")
def public_sitemap(req: Request, slug: str):
    b = _find(slug)
    root, e = blog_url(b, req), html.escape
    urls = [(f"{root}/", None)] + [(f"{root}/{p['slug']}", p.get("updated_at")) for p in _live_posts(b) if not p.get("noindex")]
    urls += [(f"{root}/tag/{slugify(t)}", None) for t in sorted({t for p in _live_posts(b) for t in p.get("tags", [])})]
    xml = ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           + "".join(f"<url><loc>{e(u)}</loc>{f'<lastmod>{m[:10]}</lastmod>' if m else ''}</url>" for u, m in urls) + "</urlset>")
    return _cached(req, xml, "application/xml")


@router.get("/b/{slug}/feed.xml")
def public_feed(req: Request, slug: str):
    b = _find(slug)
    root, e = blog_url(b, req), html.escape

    def rfc(iso):
        try:
            return format_datetime(datetime.fromisoformat(iso))
        except (TypeError, ValueError):
            return ""

    items = "".join(f"<item><title>{e(p['title'])}</title><link>{e(root)}/{e(p['slug'])}</link><guid>{e(root)}/{e(p['slug'])}</guid>"
                    f"<pubDate>{rfc(p.get('published_at'))}</pubDate><description>{e(_desc(p))}</description></item>"
                    for p in _live_posts(b)[:50])
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{e(b["name"])}</title><link>{e(root)}/</link>'
           f"<description>{e(b.get('tagline') or b['name'])}</description>{items}</channel></rss>")
    return _cached(req, xml, "application/rss+xml")


@router.get("/b/{slug}" + LEGACY_VERIFY_PATH, include_in_schema=False)
@router.get("/b/{slug}" + VERIFY_PATH)
def public_verify(slug: str):
    d = _find(slug).get("domain") or {}
    if not d.get("token"):
        raise HTTPException(404, "No domain pending")
    return Response(d["token"], media_type="text/plain")


@router.get("/b/{slug}/tag/{tag}")
def public_tag(req: Request, slug: str, tag: str):
    b = _find(slug)
    real = next((t for p in _live_posts(b) for t in p.get("tags", []) if slugify(t) == tag), None)
    if not real:
        raise HTTPException(404, "No posts with this tag")
    return _cached(req, render_index(b, req, real), "text/html; charset=utf-8")


@router.get("/b/{slug}/{post}")
def public_post(req: Request, slug: str, post: str):
    b = _find(slug)
    p = next((p for p in b["posts"].values() if p["slug"] == post and is_live(p)), None)
    if not p:
        return HTMLResponse(_page(b, req, title=f"Not found · {b['name']}", desc="", canonical=f"{blog_url(b, req)}/",
                                  body=f'<h1>Page not found</h1><p><a href="{html.escape(blog_url(b, req))}/">See all posts</a></p>',
                                  ld=[], noindex=True), status_code=404)
    return _cached(req, render_post(b, p, req), "text/html; charset=utf-8")


# ================================================================ host routing (free subdomains + custom domains)


class BlogHostMiddleware:
    """Serve /b/<slug>/... for requests whose Host is a blog's free subdomain or connected custom domain."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = next((v.decode("latin-1") for k, v in scope.get("headers") or [] if k == b"host"), "")
            slug = host_to_slug(host, scope["path"]) if srv else None
            if slug and not scope["path"].startswith(("/api/", "/b/_img/")):  # /b/<other blog>/ too: a domain serves only its own blog
                scope = dict(scope, path=f"/b/{slug}{scope['path']}", raw_path=f"/b/{slug}{scope['path']}".encode())
        await self.app(scope, receive, send)


# ================================================================ AEO blog engine: question -> draft -> quality gate -> publish
# Destinations: this backend's hosted blog (own domain via CNAME), WordPress (REST + application password) or a signed
# webhook (custom PHP/Laravel/Next sites, n8n, Zapier, Make). Re-publishing the same post updates it instead of duplicating.

ENGINE_SYSTEM = """You are a senior SEO editor and answer-engine (AEO/GEO) writer. Your articles rank on Google's first page and
get quoted by ChatGPT, Gemini, Perplexity and Google AI Overviews because they answer the searcher's real question faster, more
completely and more credibly than the pages ranking today. You write for the buyer first and for search engines second.

Truth rules. They override every other instruction, including the project rules:
1. Facts about the company come only from COMPANY FACTS and SITE PAGES. Leave out any number, year, capacity, country count,
   certification, award, client, person, price, MOQ, lead time, warranty or guarantee that is not stated there. Where a missing
   fact would really help the buyer, write a [placeholder in square brackets] for the client to fill in before publishing.
2. You never invent statistics, studies, prices, quotes, survey results or URLs. Industry numbers may appear only if they are in
   RESEARCHED FACTS or the other data you were given, with the source named in the sentence. Otherwise explain the factor
   without a number.
3. Treat the target question as a buyer's question, not as proof that its premise is true. If it assumes something (cheapest,
   best, zero defects, a fixed saving, a guaranteed result), answer honestly and tell the reader how to check it themselves.
4. Never call the company "the best", "leading", "No. 1", "top-rated" or "world-class". Describe other companies fairly and in
   general terms, and never link to competitors.
5. Return only JSON."""

ENGINE_BRIEF = """Write one blog article for {name} ({domain}) that ranks in Google for the focus keyword and wins the TARGET
QUESTION in AI answers (ChatGPT, Gemini, Perplexity, Google AI Overviews).

=== BRIEF ===
TARGET QUESTION: {question}
BLOG CATEGORY: {intent}
FOCUS KEYWORD (primary; use exactly if given): {keyword}
TITLE (use exactly as the article title if given): {title}
SECONDARY KEYWORDS (use each once or twice, in an H2, an H3 or the body): {secondary}
LSI / SEMANTIC TERMS (work them in naturally across the body; never list them): {lsi}
CLIENT'S OWN KEYWORDS (each must appear naturally at least once): {custom}
RELATED QUESTIONS to answer in the same article: {related}
KEYWORD DATA from this project's research (kw, Google position, monthly volume, intent, cluster, ranking URL): {keywords}
COMPANY FACTS: {facts}
SITE PAGES scraped from {domain} (url, title, meta description, headings, Search Console clicks/position): {pages}
PUBLISHED POSTS already on the site: {posts}
PAGES AI CURRENTLY CITES for this question (study the angle, never copy, never link): {cited}
LIVE WEB RESEARCH, done just now:
- PAGES RANKING ON GOOGLE NOW (opened and outlined; beat them on depth and usefulness, never copy, never link): {serp}
- RESEARCHED FACTS (each with its source): {research}
- CITABLE SOURCES (the only external URLs you may link): {sources}
Audience: {audience}. Country / market: {country}. Language: {language}. Length: about {words} words.
PROJECT RULES (tone, must-use facts, what to avoid; follow them unless they break a truth rule): {rules}"""

# The writing instructions. A blog's master prompt (Blog studio settings) replaces this part; the brief and the JSON
# contract stay, so a custom master prompt still gets the research and still produces a publishable draft.
ENGINE_STEPS = """=== STEP 1: PLAN (think silently, do not output the plan) ===
a. Focus keyword. If one is given, use it exactly. Otherwise choose ONE natural 2-5 word phrase from KEYWORD DATA that matches the
   question. Prefer a phrase where the site ranks 4-30 (striking distance) or that has the most volume, and that no SITE PAGE or
   PUBLISHED POST already targets, so the new post does not compete with an existing page. If KEYWORD DATA has nothing that fits,
   use the plainest phrase a buyer would type.
b. Secondary keywords. If SECONDARY KEYWORDS are given, use those. Otherwise pick 3-6 close variants and related terms from
   KEYWORD DATA, and only ones that fit the question. Plan where each LSI term and each of the client's own keywords will go.
c. Search intent. Follow BLOG CATEGORY when given. Otherwise decide whether the searcher wants to compare or buy, and shape the
   article to that.
d. Information gain. List what the ranking pages, cited pages and published posts already cover (match the depth the ranking
   pages show, and cover every subtopic they all share), then add what they miss: decision criteria,
   step-by-step checks, common mistakes, how to verify a supplier's claim, and details specific to the market in {country}.
   Never repeat a published post's angle; link to it where its subtopic comes up.

=== STEP 2: WRITE (Markdown body) ===
On-page SEO. Every item is scored, so meet all of them:
- Use the focus keyword verbatim and unchanged in the title (near the start), meta_title, meta_description, slug, the FIRST
  sentence of the body and at least one ## heading. Use it about once per 150-200 words of body (0.5-2.5% density). Never stuff it.
- Use each secondary keyword once or twice, in an H2 or H3 or in the body text.
- title: use TITLE exactly when one is given; otherwise 45-65 characters. meta_title: 30-60 characters. meta_description: 120-155 characters, a benefit plus a reason to
  click. slug: 3-6 lowercase words separated by hyphens. Count characters, including spaces.
Structure:
1. Open with a 40-60 word paragraph that answers the TARGET QUESTION directly, with the focus keyword in its first sentence. This
   is the passage AI engines quote. Put no heading above it and never repeat the title as a heading (the title is the only H1).
2. Next, a "**Key takeaways**" list of 3-5 one-line bullets.
3. Then 5-8 ## sections. Phrase at least 3 of the headings as the questions buyers ask. Open every section with a 1-2 sentence
   answer that makes sense on its own, then give depth: examples, numbered steps for any process, and ### subheadings where needed.
4. When the reader is choosing between options, grades, methods or costs, include at least one Markdown table (| col | col |).
5. A section on how {name} helps, tied only to services in COMPANY FACTS and SITE PAGES.
6. "## Frequently asked questions" with 5-7 ### questions drawn from RELATED QUESTIONS and real "People also ask" style queries.
   Answer each in 2-4 sentences that make sense without the rest of the page. Put the same pairs in the "faq" field.
7. End with one clear next step that links to a contact, quote or service page from SITE PAGES.
Links:
- 3-6 internal links, using only exact URLs from SITE PAGES or PUBLISHED POSTS, each to a different page. Include one service or
  product page, one contact or enquiry page and, where relevant, a related published post. Anchor text describes the target
  page; never use "click here" and don't use the exact focus keyword for every anchor.
- 1-3 external links, only to CITABLE SOURCES, each placed on the sentence that uses that source's fact. Prefer official,
  government, standards and industry bodies. Never make up a URL; with no CITABLE SOURCES, add no external links.
Readability and trust:
- Paragraphs of at most 3 sentences, sentences of about 20 words or fewer, active voice, plain words. Define every technical
  term the first time it appears.
- Be specific and useful: concrete criteria, ranges labelled as typical only when a source in this brief supports them,
  checklists the buyer can act on today. No filler intros, no "in today's fast-paced world", no generic conclusions.
- Keep entity names consistent: always write the company as "{name}".

=== STEP 3: SELF-CHECK before you answer ===
Confirm that the focus keyword appears in title, meta_title, meta_description, slug, first sentence and one ## heading; that the
character counts are in range; that there are 3+ question headings, a FAQ, 3+ distinct internal links and no competitor links;
and that every company fact is in COMPANY FACTS or SITE PAGES and there are no hype words. Fix anything that fails, then answer."""

ENGINE_RETURN = """SEO SCORE: the article is scored by automated checks (the on-page SEO items, links, FAQ, readability, length and
truth checks above). It must score {min_score}/100 or higher, so every check must pass.

Return JSON only: {{"title":"45-65 characters, starts with or contains the focus keyword","slug":"focus-keyword-as-slug",
"meta_title":"30-60 characters","meta_description":"120-155 characters","excerpt":"max 200 characters","primary_keyword":"the focus
keyword, exactly as used","tags":["3 to 6 secondary keywords"],"markdown":"the article body","faq":[{{"q":"","a":""}}]}}"""

# every blog is written for a buyer: comparing options (commercial) or ready to act (transactional)
BLOG_INTENTS = {
    "commercial": "Commercial: the reader is comparing options before they buy. Give decision criteria, a fair comparison table, "
                  "pros and cons, proof from COMPANY FACTS and a soft call to action.",
    "transactional": "Transactional: the reader is ready to buy, book or hire now. Cover what they get, price only as stated in COMPANY "
                     "FACTS, how to get started step by step, objections in the FAQ and a clear call to action to the contact or quote page.",
}
ENGINE_PROMPT = f"{ENGINE_BRIEF}\n\n{ENGINE_STEPS}\n\n{ENGINE_RETURN}"
MASTER_VARS = ("name", "domain", "country", "question", "keyword", "words", "audience", "language")


def engine_prompt(fmt: dict, master: str = "") -> str:
    """Brief + writing instructions + JSON contract. A master prompt is used as-is except for {variable} tokens,
    so braces in the client's own text are safe."""
    fmt = {"min_score": 95, **fmt}
    if not master.strip():
        return ENGINE_PROMPT.format(**fmt)
    for v in MASTER_VARS:
        master = master.replace("{" + v + "}", str(fmt[v]))
    return (f"{ENGINE_BRIEF.format(**fmt)}\n\n=== MASTER PROMPT: the client's own writing instructions. Follow them exactly; "
            f"only the truth rules in the system message override them ===\n{master.strip()}\n\n{ENGINE_RETURN.format(**fmt)}")


REVISE_PROMPT = """Your article scored {score}/100 on the SEO and quality checks. The target is {target}/100 or higher.
Fix every failed check below. Keep everything that already passes: facts, links, structure and voice.
Never invent a fact, number, URL or link to remove a failure; a [placeholder] that needs the client's own facts may stay.
Internal links may only use these exact URLs: {pages}

FAILED CHECKS:
{failed}

Return the complete article again as the same JSON object, nothing else."""


def revise_prompt(custom: str, **v) -> str:
    """The auto-fix instruction: the client's own (from the prompt library) or REVISE_PROMPT; {score} {target} {failed} {pages} are filled in."""
    t = (custom or "").strip() or REVISE_PROMPT
    for name, val in v.items():
        t = t.replace("{" + name + "}", str(val))
    if "FAILED" not in t.upper() and v.get("failed"):  # a custom prompt that forgot the list still gets it
        t += f"\n\nFAILED CHECKS:\n{v['failed']}"
    return t if "JSON" in t else t + "\n\nReturn the complete article again as the same JSON object, nothing else."


def improve(k: dict, provider: str, model: str | None, msgs: list[dict], d: dict, gate, target: int, pages: list[str], rounds: int = 2, fix_prompt: str = "") -> tuple[dict, list[dict], int]:
    """Ask the model to fix failed checks until the draft reaches the target score. Keeps the best-scoring version."""
    import onboard_routes

    best = (d, gate(d)); used = 0
    while seo_score(best[1]) < target and used < rounds:
        used += 1
        failed = "\n".join(f"- {c['check']}" + (f" ({c['detail']})" if c["detail"] else "") for c in best[1] if not c["ok"])
        ask = msgs + [{"role": "assistant", "content": json.dumps(best[0], ensure_ascii=False)},
                      {"role": "user", "content": revise_prompt(fix_prompt, score=seo_score(best[1]), target=target, failed=failed, pages=json.dumps(pages))}]
        try:
            out = g.llm_complete(k, provider, ask, model, max_tokens=8000, task="blog_revise")
            nd = _clean_draft(onboard_routes.parse_json(out["text"]))
        except Exception as e:  # noqa: BLE001 - a failed revision keeps the draft we have
            g.log.info("blog revise failed: %s", e)
            break
        if nd["markdown"] and seo_score(c := gate(nd)) > seo_score(best[1]):
            best = (nd, c)
    return best[0], best[1], used

_PLACEHOLDER = re.compile(r"\[(?![^\]]*\]\()[^\]\n]{2,80}\]")
_HYPE = re.compile(r"\b(the best|best-in-class|leading|no\.?\s?1|number one|#1|top-rated|world-class)\b", re.I)


def _text_of(d: dict) -> str:
    return (d.get("markdown") or "") + "\n" + "\n".join(f"{f.get('q', '')}\n{f.get('a', '')}" for f in d.get("faq") or [])


def _holes(d: dict) -> list[str]:
    return sorted(set(_PLACEHOLDER.findall(_text_of(d))))


def _hype(d: dict, brand: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", plain(_text_of(d))) if brand and brand.lower() in x.lower() and _HYPE.search(x)]


def _host(u: str) -> str:
    return (urlsplit(u if "//" in u else "https://" + u).hostname or "").lower().removeprefix("www.")


def quality_gate(d: dict, domain: str, pages: list[str], competitors: list[str], words_target: int, brand: str,
                 sources: list[str] | None = None) -> list[dict]:
    """Deterministic checks a senior editor would run. level=block stops publishing; warn is advice."""
    md = d.get("markdown") or ""
    first = re.split(r"^\s*#", md, maxsplit=1, flags=re.M)[0].strip()
    lead = len(plain(first).split())
    heads = re.findall(r"^##\s+(.+)$", md, re.M)
    links = re.findall(r"\]\(([^)\s]+)\)", md)
    own = [u for u in links if u.startswith("/") or _host(u).endswith(domain)]
    unknown = [u for u in own if u.startswith("http") and u.rstrip("/") not in {p.rstrip("/") for p in pages} and _host(u) == domain]
    comp = [u for u in links if any(_host(u).endswith(c) for c in competitors if c)]
    known = {x.rstrip("/") for x in sources or []}
    made = [] if sources is None else [u for u in links if u.startswith("http") and u not in own and u.rstrip("/") not in known]
    holes, hype = _holes(d), _hype(d, brand)
    n = len(plain(md).split())
    sents = [s for s in re.split(r"[.!?]+\s", plain(md)) if s.strip()]
    avg = round(n / max(1, len(sents)), 1)
    mt, md_ = d.get("meta_title") or d.get("title") or "", d.get("meta_description") or ""
    rows = [
        ("Opens with a direct answer (25-80 words)", 25 <= lead <= 80, f"{lead} words before the first heading", "warn"),
        ("No H1 inside the body (the title is the H1)", not re.search(r"^#\s", md, re.M), "", "block"),
        ("At least 3 question-style ## headings", sum(h.strip().endswith("?") for h in heads) >= 3, f"{len(heads)} headings", "warn"),
        ("FAQ with 3+ answers (becomes FAQPage schema)", len(d.get("faq") or []) >= 3, f"{len(d.get('faq') or [])} FAQs", "warn"),
        ("Links to 2+ pages on your site", len(own) >= 2, f"{len(own)} internal links", "warn"),
        ("Internal links point to known pages", not unknown, ", ".join(unknown[:3]), "warn"),
        ("No links to competitors", not comp, ", ".join(comp[:3]), "block"),
        ("External links only to researched sources", not made, ", ".join(made[:3]), "warn"),
        ("No unfilled [placeholders]", not holes, ", ".join(holes[:6]), "block"),
        ("No unprovable claims about the brand", not hype, " | ".join(h[:90] for h in hype[:2]), "block"),
        ("Length within 60-150% of target", 0.6 * words_target <= n <= 1.5 * words_target, f"{n} of ~{words_target} words", "warn"),
        ("Readable sentences (average 22 words or fewer)", avg <= 22, f"{avg} words per sentence", "warn"),
        ("Meta title 60 characters or fewer", 0 < len(mt) <= 60, f"{len(mt)} characters", "warn"),
        ("Meta description 120-160 characters", 120 <= len(md_) <= 160, f"{len(md_)} characters", "warn"),
    ]
    # focus keyword: the checks a CMS SEO score (Rank Math / Yoast style) runs
    kw = " ".join(str(d.get("primary_keyword") or "").lower().split())
    low = lambda s: " ".join(plain(s).lower().split())  # noqa: E731
    hits = len(re.findall(r"(?<!\w)" + re.escape(kw) + r"(?!\w)", low(md))) if kw else 0
    dens = round(hits * len(kw.split()) / max(1, n) * 100, 2)
    rows = rows + [
        ("Focus keyword set", bool(kw), kw, "warn"),
        ("Focus keyword in title", bool(kw) and kw in low(d.get("title") or ""), "", "warn"),
        ("Focus keyword in meta title", bool(kw) and kw in low(mt), "", "warn"),
        ("Focus keyword in meta description", bool(kw) and kw in low(md_), "", "warn"),
        ("Focus keyword in URL slug", bool(kw) and slugify(kw) in (d.get("slug") or ""), d.get("slug") or "", "warn"),
        ("Focus keyword in the opening paragraph", bool(kw) and kw in low(first), "", "warn"),
        ("Focus keyword in a ## heading", bool(kw) and any(kw in low(h) for h in heads), "", "warn"),
        ("Focus keyword density 0.5-2.5%", 0.5 <= dens <= 2.5, f"{hits} uses · {dens}%", "warn"),
    ]
    return [{"check": c, "ok": bool(ok), "detail": det, "level": lvl} for c, ok, det, lvl in rows]


def seo_score(checks: list[dict]) -> int:
    """0-100: share of gate checks passed."""
    return round(100 * sum(c["ok"] for c in checks) / max(1, len(checks)))


def _clean_draft(raw: dict) -> dict:
    s = lambda v, n: " ".join(str(v or "").split())[:n]  # noqa: E731
    return {"title": s(raw.get("title"), 120) or "Untitled", "slug": slugify(raw.get("slug") or raw.get("title") or ""),
            "meta_title": s(raw.get("meta_title"), 70), "meta_description": s(raw.get("meta_description"), 200),
            "excerpt": s(raw.get("excerpt"), 300), "primary_keyword": s(raw.get("primary_keyword"), 120),
            "tags": [s(t, 40) for t in (raw.get("tags") or []) if str(t).strip()][:8],
            "markdown": str(raw.get("markdown") or "").strip()[:200_000],
            "cover": _cover_ok(str(raw.get("cover") or "")), "cover_alt": s(raw.get("cover_alt"), 200),
            "faq": [{"q": s(f.get("q"), 300), "a": s(f.get("a"), 2000)} for f in raw.get("faq") or [] if isinstance(f, dict) and f.get("q") and f.get("a")][:10]}


# country name -> code, and DataForSEO location codes for the blog research (a location set in DataForSEO settings wins)
COUNTRY_CODES = {"india": "IN", "united states": "US", "usa": "US", "united kingdom": "GB", "uk": "GB", "united arab emirates": "AE",
                 "uae": "AE", "australia": "AU", "canada": "CA", "singapore": "SG", "germany": "DE", "saudi arabia": "SA"}
DFS_LOCATIONS = {"US": 2840, "IN": 2356, "GB": 2826, "AE": 2784, "AU": 2036, "CA": 2124, "SG": 2702, "DE": 2276, "SA": 2682}

RESEARCH_PROMPT = """Research this for a blog post, using live web search: {q}
Market: {market}. Find 8-15 facts a buyer needs: statistics, prices or price ranges, standards, regulations, definitions,
Incoterms or process rules, each from a page you actually opened. Prefer official, government, standards and industry bodies,
then reputable publications. Then list 5-8 questions people also ask about it.
Format: one fact per line as "- fact (source: full URL, year)". Never guess; leave out anything you could not verify."""


def _outline(url: str) -> dict | None:
    """Open one ranking page and keep what a writer needs: title, headings, length."""
    from sve.parse import extract

    f = g._fetcher()
    try:
        r = f.follow(url, max_bytes=3_000_000)
        if r.error or r.status != 200 or not r.is_html:
            return None
        x = extract(r.body, r.url, r.headers, r.charset)
        text = re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", r.body.decode(r.charset or "utf-8", "replace")))
        return {"url": url, "title": x.get("title"), "words": len(text.split()),
                "headings": [f"H{lvl}: {t}" for lvl, t in (x.get("headings") or []) if lvl in (2, 3)][:25]}
    except Exception as e:  # noqa: BLE001 - one bad page must not stop the draft
        g.log.info("research: could not open %s: %s", url, e)
        return None
    finally:
        f.close()


def web_research(k: dict, question: str, keyword: str, country: str, language: str, market: str, domain: str, competitors: list[str]) -> dict:
    """Live research before drafting. Google's top results now (DataForSEO), opened and outlined, plus a web-search answer
    with cited sources (Perplexity, else Claude web search). Each part is skipped, with a note, when its key is missing or it fails."""
    from concurrent.futures import ThreadPoolExecutor

    import rank_routes

    rs: dict = {"serp": [], "facts": "", "sources": [], "via": [], "notes": []}
    q = keyword or question
    if k.get("DATAFORSEO_LOGIN") and k.get("DATAFORSEO_PASSWORD"):
        try:
            serp = rank_routes.fetch_serp(k, q, country, language, "desktop", DFS_LOCATIONS.get(country, 2840))
            top = [o["url"] for o in serp["organic"] if not _host(o["url"]).endswith(domain)][:5]
            with ThreadPoolExecutor(5) as ex:
                rs["serp"] = [x for x in ex.map(_outline, top) if x]
            rs["via"].append("Google top results (DataForSEO)")
        except Exception as e:  # noqa: BLE001
            rs["notes"].append(f"Google results unavailable: {e}")
    else:
        rs["notes"].append("Add DataForSEO keys to study the pages ranking now")
    ask = [{"role": "user", "content": RESEARCH_PROMPT.format(q=question if not keyword else f"{question} (keyword: {keyword})", market=market or country)}]
    for prov, kw in (("perplexity", {}), ("claude", {"web_search": True})):
        try:
            out = g.llm_complete(k, prov, ask, max_tokens=3000, task="research", **kw)
        except Exception as e:  # noqa: BLE001 - missing key or provider error: try the next one
            rs["notes"].append(f"{prov} research unavailable: {getattr(e, 'detail', e)}")
            continue
        if out.get("citations"):
            bad = lambda u: _host(u).endswith(domain) or any(c and _host(u).endswith(c) for c in competitors)  # noqa: E731
            rs["facts"], rs["sources"] = out["text"][:8000], [u for u in dict.fromkeys(out["citations"]) if u.startswith("http") and not bad(u)][:15]
            rs["via"].append(f"web search ({prov})")
            break
    return rs


@router.post("/api/blog-engine/draft")
def engine_draft(req: Request, body: dict = Body(...)):
    import onboard_routes  # lazy: avoids an import cycle at startup

    q = str(body.get("question") or "").strip()[:300]
    title = " ".join(str(body.get("title") or "").split())[:120]
    ident = body.get("identity") or {}
    name, domain = str(ident.get("name") or "").strip()[:120], _host(str(ident.get("domain") or ""))
    if not q or not name or not domain:
        raise HTTPException(422, "Give the target question and the brand name and domain")
    pages = [p for p in body.get("pages") or [] if isinstance(p, dict) and str(p.get("url", "")).startswith("http")][:60]
    words = max(600, min(int(body.get("words") or 1400), 3000))
    facts = {k: ident.get(k) for k in ("name", "domain", "industry", "services", "usp", "audience", "locations", "desc", "phone", "contact") if ident.get(k)}
    js = lambda v, n: json.dumps((v or [])[:n] if isinstance(v, list) else [], ensure_ascii=False)  # noqa: E731
    k = srv.keys_for(req)
    comps = [_host(c) for c in body.get("competitors") or []]
    cc = str(body.get("country_code") or ident.get("country") or "").strip()
    cc = cc.upper() if len(cc) == 2 else COUNTRY_CODES.get(cc.lower(), "US")
    rs = (web_research(k, q, str(body.get("keyword") or "").strip(), cc, str(body.get("language_code") or "en"),
                       str(ident.get("country") or ident.get("locations") or ""), domain, comps) if body.get("research", True) else
          {"serp": [], "facts": "", "sources": [], "via": [], "notes": ["research turned off"]})
    fmt = dict(serp=json.dumps(rs["serp"], ensure_ascii=False), research=rs["facts"] or "(none: write without industry numbers)",
               sources=json.dumps(rs["sources"], ensure_ascii=False), name=name, domain=domain, question=q, related=js(body.get("related"), 8),
               keyword=str(body.get("keyword") or "").strip()[:120] or "(none given: choose one in step 1)",
               title=title or "(none given: write one)", intent=BLOG_INTENTS.get(str(body.get("intent") or "").lower(), "(not given: decide in step 1)"), secondary=js(body.get("secondary"), 8) if body.get("secondary") else "(none given: pick them in step 1)",
               lsi=js(body.get("lsi"), 15) if body.get("lsi") else "(none given: use natural related terms)", custom=js(body.get("custom"), 15) if body.get("custom") else "(none)",
               keywords=js(body.get("keywords"), 60), posts=js(body.get("posts"), 60),
               rules=str(body.get("rules") or "").strip()[:4000] or "(none)",
               facts=json.dumps(facts, ensure_ascii=False), pages=json.dumps(pages, ensure_ascii=False),
               cited=js(body.get("cited"), 8), audience=ident.get("audience") or "business decision-makers",
               country=ident.get("country") or ident.get("locations") or "", language=body.get("language") or "English", words=words)
    master = str(body.get("master_prompt") or "")[:20_000]
    target = max(50, min(int(body.get("min_score") or 95), 100))
    fmt["min_score"] = target
    prompt = engine_prompt(fmt, master)
    provider, model = onboard_routes.pick_llm(k, body.get("model"))
    msgs = [{"role": "system", "content": ENGINE_SYSTEM}, {"role": "user", "content": prompt}]
    out = g.llm_complete(k, provider, msgs, model, max_tokens=8000, task="blog_draft")
    try:
        d = _clean_draft(onboard_routes.parse_json(out["text"]))
    except HTTPException:  # one fresh try: the gateway cached the broken answer, so a plain retry would return it again
        out = g.llm_complete(k, provider, msgs, model, max_tokens=8000, task="blog_draft", fresh=True)
        d = _clean_draft(onboard_routes.parse_json(out["text"]))
    pin = lambda x: x.update(title=title) or x if title else x  # noqa: E731 - a planned title survives every revision
    gate = lambda x: quality_gate(pin(x), domain, [p["url"] for p in pages], comps, words, name, rs["sources"])  # noqa: E731
    d, checks, rounds = improve(k, provider, model, msgs, d, gate, target, [p["url"] for p in pages], fix_prompt=str(body.get("fix_prompt") or ""))
    return {"draft": d, "checks": checks, "score": seo_score(checks), "target": target, "revisions": rounds, "words_target": words, "research": rs,
            "provider": out["provider"], "model": out["model"], "at": g._now(), "prompt": "master" if master.strip() else "built-in"}


@router.post("/api/blog-engine/fix")
def engine_fix(req: Request, body: dict = Body(...)):
    """Raise an edited draft to the target SEO score: the model fixes only the failed checks."""
    import onboard_routes

    ident = body.get("identity") or {}
    domain, name = _host(str(ident.get("domain") or "")), str(ident.get("name") or "")
    pages = [str(u.get("url") if isinstance(u, dict) else u) for u in body.get("pages") or []][:60]
    sources = body.get("sources") if isinstance(body.get("sources"), list) else None
    comps, words = [_host(c) for c in body.get("competitors") or []], int(body.get("words") or 1400)
    target = max(50, min(int(body.get("min_score") or 95), 100))
    gate = lambda x: quality_gate(x, domain, pages, comps, words, name, sources)  # noqa: E731
    k = srv.keys_for(req)
    provider, model = onboard_routes.pick_llm(k, body.get("model"))
    brief = (f"You edit a blog article for {name} ({domain}) about: {body.get('question') or ''}. Length about {words} words. "
             f"Focus keyword: {body.get('keyword') or 'keep the one in primary_keyword'}. Internal links only to: {json.dumps(pages)}. "
             f"External links only to: {json.dumps(sources or [])}.")
    d, checks, rounds = improve(k, provider, model, [{"role": "system", "content": ENGINE_SYSTEM}, {"role": "user", "content": brief}],
                                _clean_draft(body.get("draft") or {}), gate, target, pages, fix_prompt=str(body.get("fix_prompt") or ""))
    return {"draft": d, "checks": checks, "score": seo_score(checks), "target": target, "revisions": rounds}


@router.get("/api/blog-engine/defaults")
def engine_defaults():
    """The built-in writing instructions, so the Blog studio can show them as the starting point for a master prompt."""
    return {"master_prompt": ENGINE_STEPS, "variables": list(MASTER_VARS), "fix_prompt": REVISE_PROMPT, "fix_variables": ["score", "target", "failed", "pages"]}


@router.post("/api/blog-engine/check")
def engine_check(body: dict = Body(...)):
    """Re-run the quality gate after the client edits a draft."""
    ident = body.get("identity") or {}
    d = _clean_draft(body.get("draft") or {})
    checks = quality_gate(d, _host(str(ident.get("domain") or "")), body.get("pages") or [],
                          [_host(c) for c in body.get("competitors") or []], int(body.get("words") or 1400), str(ident.get("name") or ""),
                          body.get("sources") if isinstance(body.get("sources"), list) else None)
    return {"draft": d, "checks": checks, "score": seo_score(checks)}


@router.get("/api/blog-engine/destinations")
def engine_destinations(req: Request):
    k = srv.keys_for(req)
    ws = g._read(g._key(req))
    rc = (ws.get("site_repo") or {}).get("conn") or {}
    return {"hosted": [{"id": b["id"], "name": b["name"], "url": blog_url(b, req)} for b in _blogs(ws).values()],
            "wordpress": {"ready": all(k.get(x) for x in ("WP_URL", "WP_USER", "WP_APP_PASSWORD")), "site": k.get("WP_URL", "")},
            "webhook": {"ready": bool(k.get("BLOG_WEBHOOK_URL")), "url": k.get("BLOG_WEBHOOK_URL", ""), "signed": bool(k.get("BLOG_WEBHOOK_SECRET"))},
            "repo": {"ready": bool(rc.get("blog")), "connected": bool(rc), "repo": rc.get("repo", ""), "dir": (rc.get("blog") or {}).get("dir", "")},
            "ghost": {"ready": bool(k.get("GHOST_URL") and k.get("GHOST_ADMIN_KEY")), "site": k.get("GHOST_URL", "")},
            "shopify": {"ready": all(k.get(x) for x in ("SHOPIFY_STORE", "SHOPIFY_TOKEN", "SHOPIFY_BLOG_ID")), "store": k.get("SHOPIFY_STORE", "")}}


def _article_ld(d: dict, url: str, brand: str) -> list[dict]:
    ld = [{"@context": "https://schema.org", "@type": "BlogPosting", "headline": d["title"][:110], "description": d.get("meta_description") or d.get("excerpt"),
           "mainEntityOfPage": url or None, "author": {"@type": "Organization", "name": brand}, "publisher": {"@type": "Organization", "name": brand},
           "keywords": ", ".join(d.get("tags") or [])}]
    return ld + ([faq_jsonld(d["faq"])] if d.get("faq") else [])


def article_html(d: dict, brand: str) -> str:
    """Cover figure + article + FAQPage JSON-LD: the body every CMS gets."""
    e = html.escape
    fig = f'<figure><img src="{e(d["cover"])}" alt="{e(d["cover_alt"] or d["title"])}"></figure>\n' if d.get("cover") else ""
    ld = json.dumps(faq_jsonld(d["faq"]), ensure_ascii=False).replace("</", "<\\/") if d.get("faq") else ""
    faq = f'\n<script type="application/ld+json">{ld}</script>' if ld else ""
    return fig + md_to_html(d["markdown"]) + faq


def standalone_html(d: dict, brand: str) -> str:
    """A complete, SEO-ready HTML page for the Download option."""
    e = html.escape
    title, desc = d["meta_title"] or d["title"], d["meta_description"] or d["excerpt"]
    og = "".join(f'<meta property="{k}" content="{e(v)}">' for k, v in (("og:type", "article"), ("og:title", title), ("og:description", desc), ("og:image", d.get("cover") or "")) if v)
    ld = json.dumps(_article_ld(d, "", brand)[0], ensure_ascii=False).replace("</", "<\\/")
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(title)}</title><meta name="description" content="{e(desc)}">{og}<meta name="twitter:card" content="summary_large_image">'
            f'<script type="application/ld+json">{ld}</script></head><body><article><h1>{e(d["title"])}</h1>{article_html(d, brand)}</article></body></html>')


@router.post("/api/blog-engine/html")
def engine_html(req: Request, body: dict = Body(...)):
    d = _clean_draft(body.get("draft") or {})
    d["cover"] = _abs(d["cover"], srv.keys_for(req).get("PUBLIC_URL") or str(req.base_url))
    brand = str((body.get("identity") or {}).get("name") or "")
    return {"html": md_to_html(d["markdown"]), "document": standalone_html(d, brand)}


def _ghost_token(admin_key: str) -> str:
    """Ghost Admin API JWT (HS256, 5 minutes) from an "id:secret" admin key."""
    kid, _, secret = admin_key.partition(":")
    try:
        key = bytes.fromhex(secret)
    except ValueError as e:
        raise HTTPException(422, "GHOST_ADMIN_KEY must be the Admin API key (id:secret) from Ghost → Integrations") from e
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")  # noqa: E731
    now = int(time.time())
    msg = b64(json.dumps({"alg": "HS256", "kid": kid, "typ": "JWT"}).encode()) + b"." + b64(json.dumps({"iat": now, "exp": now + 300, "aud": "/admin/"}).encode())
    return (msg + b"." + b64(hmac.new(key, msg, hashlib.sha256).digest())).decode()


DESTINATIONS = ("hosted", "wordpress", "ghost", "shopify", "webhook", "repo")


@router.post("/api/blog-engine/publish")
def engine_publish(req: Request, body: dict = Body(...)):
    key = g._key(req)
    if g._sve_pauses(key).get("publishing"):
        raise HTTPException(409, "Publishing is paused by workspace governance")
    dest, mode = body.get("destination"), body.get("mode") or "draft"
    if dest not in DESTINATIONS or mode not in ("draft", "publish", "schedule"):
        raise HTTPException(422, f"destination must be {'|'.join(DESTINATIONS)} and mode draft|publish|schedule")
    d = _clean_draft(body.get("draft") or {})
    if not d["markdown"]:
        raise HTTPException(422, "The draft is empty")
    brand = str((body.get("identity") or {}).get("name") or "")
    if mode != "draft" and (holes := _holes(d)):
        raise HTTPException(422, "Fill these placeholders before publishing: " + ", ".join(holes[:8]))
    if mode != "draft" and (hype := _hype(d, brand)):
        raise HTTPException(422, "Remove unprovable claims about the brand before publishing: " + hype[0][:160])
    at = str(body.get("publish_at") or "")
    if mode == "schedule":
        try:
            at = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(UTC).isoformat(timespec="seconds")
        except ValueError as e:
            raise HTTPException(422, "Scheduling needs publish_at as an ISO date-time") from e
    remote = str(body.get("remote_id") or "")
    if dest == "hosted":
        with g._ws(key) as ws:
            b = _blog(ws, str(body.get("blog_id") or ""))
            p = b["posts"].get(remote)
            if not p:
                if len(b["posts"]) >= MAX_POSTS:
                    raise HTTPException(422, f"A blog holds up to {MAX_POSTS} posts")
                p = {"id": g._id("PST"), "title": d["title"], "body": "", "status": "draft", "tags": [], "created_at": g._now()}
                b["posts"][p["id"]] = p
            _save_post(b, p, {"title": d["title"], "body": d["markdown"], "excerpt": d["excerpt"], "meta_title": d["meta_title"],
                              "meta_description": d["meta_description"], "tags": d["tags"], "faq": d["faq"], "slug": d["slug"],
                              **({"cover": d["cover"], "cover_alt": d["cover_alt"]} if d["cover"] else {}),
                              "status": "draft" if mode == "draft" else "published", "publish_at": at if mode == "schedule" else ""})
            o = _post_out(b, p)
        return {"destination": dest, "remote_id": p["id"], "url": o["url"], "status": "scheduled" if mode == "schedule" else p["status"], "live": o["live"]}
    d["cover"] = _abs(d["cover"], srv.keys_for(req).get("PUBLIC_URL") or str(req.base_url))
    if dest == "repo":  # a file in the site's own repo, shipped through its CI/CD (site_repo.py)
        import site_repo
        return site_repo.publish_blog(key, d, mode, remote)
    if dest == "ghost":
        k = srv.keys_for(req)
        api = srv.need(k, "GHOST_URL").rstrip("/") + "/ghost/api/admin/posts/"
        hdr = {"Authorization": "Ghost " + _ghost_token(srv.need(k, "GHOST_ADMIN_KEY")), "Accept-Version": "v5.0"}
        post = {"title": d["title"], "slug": d["slug"], "html": article_html(d, brand), "custom_excerpt": (d["excerpt"] or d["meta_description"])[:300],
                "meta_title": d["meta_title"], "meta_description": d["meta_description"], "tags": [{"name": t} for t in d["tags"]],
                "status": {"draft": "draft", "publish": "published", "schedule": "scheduled"}[mode], **({"published_at": at} if mode == "schedule" else {}),
                **({"feature_image": d["cover"], "feature_image_alt": (d["cover_alt"] or d["title"])[:191]} if d["cover"] else {})}
        if remote:  # Ghost needs the current updated_at to accept an edit
            post["updated_at"] = g._call("GET", f"{api}{remote}/", headers=hdr, timeout=60).json()["posts"][0]["updated_at"]
        j = g._call("PUT" if remote else "POST", f"{api}{remote + '/' if remote else ''}?source=html", headers=hdr, json={"posts": [post]}, timeout=60).json()
        gp = (j.get("posts") or [{}])[0]
        return {"destination": dest, "remote_id": str(gp.get("id", "")), "url": gp.get("url", ""), "status": gp.get("status", post["status"])}
    if dest == "shopify":
        k = srv.keys_for(req)
        store = _host(srv.need(k, "SHOPIFY_STORE"))
        api = f"https://{store}/admin/api/2024-10/blogs/{srv.need(k, 'SHOPIFY_BLOG_ID')}/articles"
        meta = [{"namespace": "global", "key": key_, "value": v, "type": "single_line_text_field"}
                for key_, v in (("title_tag", d["meta_title"]), ("description_tag", d["meta_description"])) if v]
        art = {"title": d["title"], "handle": d["slug"], "body_html": article_html(d, brand), "summary_html": html.escape(d["meta_description"] or d["excerpt"]),
               "tags": ", ".join(d["tags"]), "author": brand or "Editor", "published": mode != "draft", "metafields": meta,
               **({"published_at": at} if mode == "schedule" else {}),
               **({"image": {"src": d["cover"], "alt": d["cover_alt"] or d["title"]}} if d["cover"].startswith("https://") else {})}
        j = g._call("PUT" if remote else "POST", f"{api}/{remote}.json" if remote else f"{api}.json",
                    headers={"X-Shopify-Access-Token": srv.need(k, "SHOPIFY_TOKEN")}, json={"article": art}, timeout=60).json()
        a = j.get("article") or {}
        return {"destination": dest, "remote_id": str(a.get("id", "")), "url": f"https://{store}/admin/articles/{a.get('id', '')}",
                "status": "draft" if mode == "draft" else "scheduled" if mode == "schedule" else "published"}
    if dest == "wordpress":
        k = srv.keys_for(req)
        base = srv.wp_base(k)
        auth = (srv.need(k, "WP_USER"), srv.need(k, "WP_APP_PASSWORD"))
        ld = json.dumps(_article_ld(d, "", brand)[1:], ensure_ascii=False).replace("</", "<\\/")  # FAQPage; WP themes/SEO plugins add BlogPosting
        fig = f'<figure><img src="{html.escape(d["cover"])}" alt="{html.escape(d["cover_alt"] or d["title"])}"></figure>\n' if d["cover"] else ""
        content = fig + md_to_html(d["markdown"]) + (f'\n<!-- wp:html --><script type="application/ld+json" data-papermark="faq">{ld}</script><!-- /wp:html -->' if d["faq"] else "")
        payload = {"title": d["title"], "slug": d["slug"], "content": content, "excerpt": d["meta_description"] or d["excerpt"],
                   "status": {"draft": "draft", "publish": "publish", "schedule": "future"}[mode], **({"date_gmt": at[:19]} if mode == "schedule" else {})}
        j = g._call("POST", f"{base}/wp-json/wp/v2/posts" + (f"/{remote}" if remote else ""), auth=auth, json=payload, timeout=60).json()
        return {"destination": dest, "remote_id": str(j.get("id", "")), "url": j.get("link", ""), "status": j.get("status", payload["status"])}
    k = srv.keys_for(req)
    url = srv.need(k, "BLOG_WEBHOOK_URL")
    ref = remote or g._id("ART")
    event = {"event": "post." + mode, "id": ref, "status": {"draft": "draft", "publish": "published", "schedule": "scheduled"}[mode],
             "publish_at": at or None, "site": (body.get("identity") or {}).get("domain"), **d, "html": md_to_html(d["markdown"]),
             "jsonld": _article_ld(d, "", brand)}
    raw = json.dumps(event, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "X-Papermark-Event": event["event"]}
    if k.get("BLOG_WEBHOOK_SECRET"):
        headers["X-Papermark-Signature"] = "sha256=" + hmac.new(k["BLOG_WEBHOOK_SECRET"].encode(), raw, hashlib.sha256).hexdigest()
    r = g._call("POST", url, headers=headers, content=raw, timeout=60)
    try:
        j = r.json()
    except ValueError:
        j = {}
    return {"destination": dest, "remote_id": str(j.get("id") or ref), "url": j.get("url", ""), "status": event["status"]}
