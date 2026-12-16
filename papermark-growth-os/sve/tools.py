"""Deterministic SEO utility functions shared by the audit UI and the free-tools workspace.

Pure helpers have no I/O. Network helpers take an injected (SSRF-guarded, IP-pinned) Fetcher or the public-IP
resolver and return evidence with a timestamp. No tool claims a ranking effect; limitations are stated in the output.
"""
from __future__ import annotations

import base64
import colorsys
import contextvars
import difflib
import html
import ipaddress
import json
import os
import re
import socket
import ssl
import time
import unicodedata
import uuid
from datetime import UTC, datetime
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

# Character approximations of each engine's pixel-based truncation (reviewed 2026-12). Engines may rewrite snippets.
SERP_LIMITS = {"Google": (60, 158), "Bing": (65, 160), "Yahoo": (65, 165), "Yandex": (56, 160)}
PREVIEW_NOTE = "Approximation: engines truncate by pixel width and often rewrite titles and snippets."
_HOST = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$", re.I)


class ToolError(ValueError):
    """Bad tool input; shown to the user verbatim."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _cut(value: str, limit: int) -> tuple[str, bool]:
    value = " ".join((value or "").split())
    if len(value) <= limit:
        return value, False
    return value[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-|") + " …", True


def search_previews(title: str | None, description: str | None, url: str) -> list[dict]:
    p = urlsplit(url)
    crumb = " › ".join([p.hostname or ""] + [s for s in p.path.split("/") if s][:3])
    out = []
    for engine, (t_max, d_max) in SERP_LIMITS.items():
        t, t_cut = _cut(title or "", t_max)
        d, d_cut = _cut(description or "", d_max)
        out.append({"engine": engine, "title": t or "(no title: engine will generate one)", "title_truncated": t_cut,
                    "url": crumb, "description": d or "(no description: engine will pick page text)", "description_truncated": d_cut,
                    "limits": {"title_chars": t_max, "description_chars": d_max}})
    return out


def host_of(value: str) -> str:
    v = value.strip().lower()
    host = urlsplit(v if "//" in v else f"//{v}").hostname or ""
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as e:
        raise ToolError("Invalid domain name") from e
    if not _HOST.match(host):
        raise ToolError("Enter a public domain name such as example.com")
    return host


def _url(value: str) -> str:
    from .net import normalize_url

    u = normalize_url(value.strip() if "//" in value else f"https://{value.strip()}")
    if not u:
        raise ToolError("Enter an http(s) URL")
    return u


def _lines(value: str, limit: int = 500) -> list[str]:
    return [ln.strip() for ln in (value or "").splitlines() if ln.strip()][:limit]


# ---------------------------------------------------------------- generators (pure)


def meta_tags(title: str, description: str, url: str = "", image: str = "", site_name: str = "", twitter_site: str = "") -> dict:
    e = lambda v: html.escape(v.strip(), quote=True)  # noqa: E731
    tags = [f"<title>{e(title)}</title>", f'<meta name="description" content="{e(description)}">']
    if url:
        tags.append(f'<link rel="canonical" href="{e(_url(url))}">')
    tags += ['<meta property="og:type" content="website">', f'<meta property="og:title" content="{e(title)}">',
             f'<meta property="og:description" content="{e(description)}">']
    tags += [f'<meta property="og:url" content="{e(_url(url))}">'] if url else []
    tags += [f'<meta property="og:image" content="{e(_url(image))}">'] if image else []
    tags += [f'<meta property="og:site_name" content="{e(site_name)}">'] if site_name else []
    tags += [f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">',
             f'<meta name="twitter:title" content="{e(title)}">', f'<meta name="twitter:description" content="{e(description)}">']
    tags += [f'<meta name="twitter:site" content="@{e(twitter_site.lstrip("@"))}">'] if twitter_site else []
    return {"html": "\n".join(tags), "previews": search_previews(title, description, _url(url) if url else "https://example.com/"),
            "length": {"title": len(title.strip()), "description": len(description.strip())}}


def robots_txt(sitemap: str = "", disallow: str = "", block_ai_training: str = "no", crawl_delay: str = "") -> dict:
    lines = ["User-agent: *"] + [f"Disallow: {p if p.startswith('/') else '/' + p}" for p in _lines(disallow, 100)]
    if len(lines) == 1:
        lines.append("Disallow:")
    if crawl_delay.strip():
        if not crawl_delay.strip().isdigit():
            raise ToolError("Crawl-delay must be whole seconds")
        lines.append(f"Crawl-delay: {crawl_delay.strip()}  # ignored by Google")
    if block_ai_training == "yes":
        for token in ("GPTBot", "Google-Extended", "Applebot-Extended", "CCBot", "ClaudeBot"):
            lines += ["", f"User-agent: {token}", "Disallow: /"]
    if sitemap.strip():
        lines += ["", f"Sitemap: {_url(sitemap)}"]
    return {"robots_txt": "\n".join(lines) + "\n",
            "note": "Blocking training crawlers is a business decision; search crawlers (OAI-SearchBot, PerplexityBot, Bingbot) are separate tokens."}


def htaccess_redirects(mappings: str) -> dict:
    out, problems = ["RewriteEngine On"], []
    for ln in _lines(mappings):
        parts = ln.split()
        if len(parts) != 2:
            problems.append(f"Expected 'old-path new-url': {ln[:100]}")
            continue
        old, new = parts
        old_path = urlsplit(old).path or old
        if not old_path.startswith("/"):
            problems.append(f"Old path must start with /: {old}")
            continue
        out.append(f"Redirect 301 {quote(unquote(old_path), safe='/%')} {new}")
    return {"htaccess": "\n".join(out[1:]) if len(out) > 1 else "", "problems": problems,
            "nginx": "\n".join(f"location = {ln.split()[1]} {{ return 301 {ln.split()[2]}; }}" for ln in out[1:]),
            "note": "Test redirects on staging; chains and loops should be avoided."}


def url_rewrite(url: str) -> dict:
    p = urlsplit(_url(url))
    params = parse_qsl(p.query)
    if not params:
        raise ToolError("Enter a dynamic URL with query parameters, for example /product.php?id=5&cat=2")
    static = p.path.rsplit(".", 1)[0].rstrip("/") + "/" + "/".join(f"{quote(k)}/{quote(v)}" for k, v in params) + "/"
    pattern = "^" + re.escape(p.path.rsplit(".", 1)[0].lstrip("/")) + "/" + "/".join(f"{re.escape(k)}/([^/]+)" for k, _ in params) + "/?$"
    target = p.path.lstrip("/") + "?" + "&".join(f"{k}=${i + 1}" for i, (k, _) in enumerate(params))
    return {"static_url": urlunsplit((p.scheme, p.netloc, static, "", "")), "apache": f"RewriteEngine On\nRewriteRule {pattern} {target} [L,QSA]",
            "note": "Rewrites change URLs: plan 301 redirects and canonical updates before deploying."}


def utm_builder(url: str, source: str, medium: str, campaign: str, term: str = "", content: str = "") -> dict:
    if not (source.strip() and medium.strip() and campaign.strip()):
        raise ToolError("utm_source, utm_medium and utm_campaign are required")
    p = urlsplit(_url(url))
    params = [(k, v) for k, v in parse_qsl(p.query) if not k.startswith("utm_")]
    params += [(k, v.strip()) for k, v in (("utm_source", source), ("utm_medium", medium), ("utm_campaign", campaign),
                                           ("utm_term", term), ("utm_content", content)) if v.strip()]
    return {"url": urlunsplit((p.scheme, p.netloc, p.path, urlencode(params), p.fragment)),
            "note": "Use lowercase values consistently; GA4 treats differently cased values as separate sources."}


def faq_schema(pairs: str) -> dict:
    qas = []
    for ln in _lines(pairs, 100):
        if "|" not in ln:
            raise ToolError("Use one 'Question | Answer' pair per line")
        q, a = (x.strip() for x in ln.split("|", 1))
        qas.append({"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}})
    if not qas:
        raise ToolError("Add at least one question")
    graph = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": qas}
    return {"json_ld": json.dumps(graph, indent=2, ensure_ascii=False),
            "note": "Questions and answers must be visible on the page. Google shows FAQ rich results only for well-known "
                    "government and health sites; other engines and assistants may still read the markup."}


def json_to_schema(text: str) -> dict:
    def infer(v):
        if isinstance(v, bool):
            return {"type": "boolean"}
        if isinstance(v, int):
            return {"type": "integer"}
        if isinstance(v, float):
            return {"type": "number"}
        if isinstance(v, str):
            return {"type": "string"}
        if v is None:
            return {"type": "null"}
        if isinstance(v, list):
            return {"type": "array", "items": infer(v[0]) if v else {}}
        return {"type": "object", "properties": {k: infer(x) for k, x in v.items()}, "required": sorted(v)}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ToolError(f"Invalid JSON: {e.msg} at line {e.lineno}, column {e.colno}") from e
    return {"json_schema": json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema", **infer(data)}, indent=2)}


def youtube_embed(video: str, width: str = "560", height: str = "315", start: str = "0", privacy: str = "yes") -> dict:
    vid = youtube_id(video)
    if not (width.isdigit() and height.isdigit() and start.isdigit()):
        raise ToolError("Width, height and start must be whole numbers")
    host = "www.youtube-nocookie.com" if privacy == "yes" else "www.youtube.com"
    src = f"https://{host}/embed/{vid}" + (f"?start={start}" if start != "0" else "")
    return {"html": f'<iframe width="{width}" height="{height}" src="{src}" title="YouTube video player" loading="lazy" '
                    f'allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>'}


def youtube_id(value: str) -> str:
    v = value.strip()
    m = re.search(r"(?:v=|youtu\.be/|/embed/|/shorts/|/live/)([\w-]{11})", v)
    vid = m[1] if m else v
    if not re.fullmatch(r"[\w-]{11}", vid):
        raise ToolError("Enter a YouTube video URL or 11-character video id")
    return vid


# ---------------------------------------------------------------- text tools (pure)

WORDS_PER_MINUTE, SPEAKING_WPM = 238, 150


def word_counter(text: str) -> dict:
    words = re.findall(r"\b[\w'-]+\b", text)
    return {"words": len(words), "characters": len(text), "characters_no_spaces": len(re.sub(r"\s", "", text)),
            "sentences": len([s for s in re.split(r"[.!?]+", text) if s.strip()]),
            "paragraphs": len([p for p in re.split(r"\n\s*\n", text) if p.strip()]),
            "reading_time_minutes": round(len(words) / WORDS_PER_MINUTE, 1), "speaking_time_minutes": round(len(words) / SPEAKING_WPM, 1)}


def keyword_density(text: str, top: str = "15") -> dict:
    from .parse import content_stats

    words = text.split()
    stats = content_stats(words, len(text), len(text.encode()), top=min(int(top or 15), 50))
    tokens = [w.lower().strip(".,;:!?()[]\"'") for w in words]
    bigrams: dict[str, int] = {}
    for a, b in zip(tokens, tokens[1:], strict=False):
        if len(a) > 2 and len(b) > 2:
            bigrams[f"{a} {b}"] = bigrams.get(f"{a} {b}", 0) + 1
    stats["top_phrases"] = [{"phrase": k, "count": v} for k, v in sorted(bigrams.items(), key=lambda kv: -kv[1])[:10] if v > 1]
    return stats


def case_converter(text: str, mode: str) -> dict:
    words = re.findall(r"[A-Za-z0-9]+", text)
    out = {"upper": text.upper(), "lower": text.lower(), "title": text.title(), "sentence": text[:1].upper() + text[1:].lower(),
           "camel": (words[0].lower() + "".join(w.capitalize() for w in words[1:])) if words else "",
           "snake": "_".join(w.lower() for w in words), "kebab": "-".join(w.lower() for w in words),
           "alternating": "".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(text))}
    if mode not in out:
        raise ToolError(f"Mode must be one of {', '.join(out)}")
    return {"text": out[mode]}


def slugify(text: str) -> dict:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return {"slug": re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:200]}


def text_tools(text: str, operation: str, find: str = "", replace_with: str = "") -> dict:
    ops = {
        "remove_duplicate_lines": lambda: "\n".join(dict.fromkeys(text.splitlines())),
        "remove_empty_lines": lambda: "\n".join(ln for ln in text.splitlines() if ln.strip()),
        "trim_whitespace": lambda: "\n".join(" ".join(ln.split()) for ln in text.splitlines()),
        "strip_html": lambda: html.unescape(re.sub(r"<[^>]+>", " ", text)),
        "reverse_text": lambda: text[::-1],
        "reverse_lines": lambda: "\n".join(reversed(text.splitlines())),
        "sort_lines": lambda: "\n".join(sorted(text.splitlines(), key=str.casefold)),
        "replace": lambda: text.replace(find, replace_with) if find else (_ for _ in ()).throw(ToolError("Enter text to find")),
    }
    if operation not in ops:
        raise ToolError(f"Operation must be one of {', '.join(ops)}")
    return {"text": ops[operation]()}


def text_compare(original: str, changed: str) -> dict:
    diff = list(difflib.unified_diff(original.splitlines(), changed.splitlines(), "original", "changed", lineterm="", n=2))
    return {"diff": "\n".join(diff) or "No differences", "similarity_pct": round(100 * difflib.SequenceMatcher(None, original, changed).ratio(), 1)}


def text_to_hashtags(text: str, limit: str = "15") -> dict:
    stats = keyword_density(text, limit)
    tags = ["#" + re.sub(r"\W", "", t["term"].title()) for t in stats["top_terms"]]
    tags += ["#" + re.sub(r"\W", "", p["phrase"].title()) for p in stats["top_phrases"][:5]]
    return {"hashtags": " ".join(dict.fromkeys(t for t in tags if len(t) > 2)),
            "note": "Derived from your text's most frequent terms; check relevance before posting."}


def youtube_metadata_draft(topic: str, keywords: str = "") -> dict:
    """Template drafts for title, description and tags. Edit before publishing; no performance is implied."""
    kws = [k.strip() for k in keywords.split(",") if k.strip()][:15]
    if not topic.strip():
        raise ToolError("Enter the video topic")
    t = topic.strip()
    titles = [f"{t}: Complete Guide", f"How to {t} (Step by Step)", f"{t} Explained in Minutes", f"{t} - Tips, Mistakes and Examples"]
    desc = (f"In this video we cover {t}.\n\nChapters:\n00:00 Introduction\n\n" + (f"Topics: {', '.join(kws)}\n\n" if kws else "")
            + "Links and sources mentioned are listed below.")
    tags = list(dict.fromkeys([t.lower()] + [k.lower() for k in kws] + [f"{t.lower()} tutorial", f"{t.lower()} guide"]))
    return {"titles": [x for x in titles if len(x) <= 100], "description": desc, "tags": tags[:30],
            "hashtags": " ".join("#" + re.sub(r"\W", "", x.title()) for x in [t, *kws][:3])}


# ---------------------------------------------------------------- code / data converters (pure)


def json_validator(text: str) -> dict:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return {"valid": False, "error": e.msg, "line": e.lineno, "column": e.colno}
    return {"valid": True, "pretty": json.dumps(data, indent=2, ensure_ascii=False), "minified": json.dumps(data, separators=(",", ":"))}


def minify(code: str, language: str) -> dict:
    """Conservative whitespace/comment removal. JS only drops full-line comments and indentation (strings/regex stay intact)."""
    before = len(code.encode())
    if language == "html":
        out = re.sub(r"<!--(?!\[if).*?-->", "", code, flags=re.S)
        out = re.sub(r">\s+<", "><", re.sub(r"[ \t]+", " ", out)).strip()
    elif language == "css":
        out = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
        out = re.sub(r"\s*([{}:;,>])\s*", r"\1", re.sub(r"\s+", " ", out)).replace(";}", "}").strip()
    elif language == "js":
        out = "\n".join(ln.strip() for ln in code.splitlines() if ln.strip() and not ln.strip().startswith("//"))
    else:
        raise ToolError("Language must be html, css or js")
    after = len(out.encode())
    return {"code": out, "bytes_before": before, "bytes_after": after, "saved_pct": round(100 * (before - after) / before, 1) if before else 0}


def base64_tool(text: str, direction: str) -> dict:
    if direction == "encode":
        return {"text": base64.b64encode(text.encode()).decode()}
    try:
        return {"text": base64.b64decode(text.strip(), validate=True).decode("utf-8")}
    except (ValueError, UnicodeDecodeError) as e:
        raise ToolError("Input is not valid Base64-encoded UTF-8 text") from e


def binary_tool(text: str, direction: str) -> dict:
    if direction == "encode":
        return {"text": " ".join(f"{b:08b}" for b in text.encode())}
    bits = text.split()
    if not bits or any(not re.fullmatch(r"[01]{8}", b) for b in bits):
        raise ToolError("Enter space-separated 8-bit groups")
    return {"text": bytes(int(b, 2) for b in bits).decode("utf-8", errors="replace")}


def color_converter(color: str) -> dict:
    c = color.strip().lower()
    if m := re.fullmatch(r"#?([0-9a-f]{6}|[0-9a-f]{3})", c):
        h = m[1] if len(m[1]) == 6 else "".join(ch * 2 for ch in m[1])
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    elif m := re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", c):
        r, g, b = (int(x) for x in m.groups())
        if max(r, g, b) > 255:
            raise ToolError("RGB values must be 0-255")
    else:
        raise ToolError("Enter #rrggbb, #rgb or rgb(r, g, b)")
    hh, ll, ss = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    return {"hex": f"#{r:02x}{g:02x}{b:02x}", "rgb": f"rgb({r}, {g}, {b})",
            "hsl": f"hsl({round(hh * 360)}, {round(ss * 100)}%, {round(ll * 100)}%)"}


def timestamp_converter(value: str) -> dict:
    v = value.strip()
    if re.fullmatch(r"-?\d{1,13}", v):
        n = int(v)
        dt = datetime.fromtimestamp(n / 1000 if abs(n) > 10**11 else n, UTC)
    else:
        try:
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError as e:
            raise ToolError("Enter a Unix timestamp or ISO 8601 date-time") from e
        dt = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return {"iso_utc": dt.astimezone(UTC).isoformat(), "unix_seconds": int(dt.timestamp()), "unix_milliseconds": int(dt.timestamp() * 1000),
            "rfc_2822": dt.astimezone(UTC).strftime("%a, %d %b %Y %H:%M:%S +0000")}


def uuid_generator(count: str = "1") -> dict:
    n = int(count) if count.isdigit() else 1
    return {"uuids": [str(uuid.uuid4()) for _ in range(min(max(n, 1), 100))]}


def qr_code(content: str, error_level: str = "m") -> dict:
    import segno

    if not content or len(content) > 2000:
        raise ToolError("Enter 1-2000 characters")
    qr = segno.make(content, error=error_level if error_level in "lmqh" else "m")
    return {"image_data_uri": qr.svg_data_uri(scale=6), "version": qr.version, "error_correction": qr.error}


def url_parser(url: str) -> dict:
    p = urlsplit(url.strip())
    if not p.scheme or not p.netloc:
        raise ToolError("Enter an absolute URL")
    return {"scheme": p.scheme, "host": p.hostname, "port": p.port, "path": p.path, "query": dict(parse_qsl(p.query)),
            "fragment": p.fragment, "username_present": p.username is not None}


def url_codec(text: str, direction: str) -> dict:
    return {"text": quote(text, safe="") if direction == "encode" else unquote(text)}


def idn_converter(domain: str) -> dict:
    d = domain.strip().lower()
    try:
        return {"unicode": d.encode("ascii").decode("idna") if d.isascii() else d,
                "punycode": d if d.isascii() else d.encode("idna").decode("ascii")}
    except UnicodeError as e:
        raise ToolError("Invalid internationalised domain name") from e


_UA_BROWSERS = (("Edge", r"Edg/([\d.]+)"), ("Opera", r"OPR/([\d.]+)"), ("Chrome", r"Chrome/([\d.]+)"), ("Firefox", r"Firefox/([\d.]+)"),
                ("Safari", r"Version/([\d.]+).*Safari"))
_UA_OS = (("Windows", r"Windows NT ([\d.]+)"), ("Android", r"Android ([\d.]+)"), ("iOS", r"(?:iPhone|iPad).*OS ([\d_]+)"),
          ("macOS", r"Mac OS X ([\d_]+)"), ("Linux", r"Linux()"))


def user_agent_parser(ua: str) -> dict:
    from .rules import AI_CRAWLERS

    bot = next((t for t in [*AI_CRAWLERS, "googlebot", "bingbot", "yandexbot", "duckduckbot", "baiduspider"] if t in ua.lower()), None)
    browser = next(((n, m[1]) for n, pat in _UA_BROWSERS if (m := re.search(pat, ua))), (None, None))
    os_ = next(((n, m[1].replace("_", ".")) for n, pat in _UA_OS if (m := re.search(pat, ua))), (None, None))
    return {"bot_token": bot, "browser": browser[0], "browser_version": browser[1], "os": os_[0], "os_version": os_[1] or None,
            "mobile": bool(re.search(r"Mobi|Android|iPhone", ua)), "note": "User-Agent strings are self-reported and can be spoofed."}


# ---------------------------------------------------------------- network tools (SSRF-guarded fetcher / public resolver)


def http_check(url: str, fetcher) -> dict:
    """Status, redirect chain, headers, timing, size and compression for one URL."""
    r = fetcher.follow(_url(url), max_hops=10, max_bytes=5_000_000)
    if r.blocked:
        raise ToolError(r.error)
    return {"final_url": r.url, "status": r.status, "error": r.error, "redirects": r.hops, "redirect_count": len(r.hops),
            "elapsed_ms": r.elapsed_ms, "bytes": len(r.body), "truncated": r.truncated,
            "compression": r.headers.get("content-encoding") or "none", "headers": r.headers, "checked_at": _now(),
            "note": "Single request from this server; timings and CDN behaviour can differ by location."}


def page_analyzer(url: str, fetcher) -> dict:
    """Meta tags, Open Graph/Twitter cards, headings, links and page text from one page (meta analyzer / OG checker)."""
    from . import parse

    r = fetcher.follow(_url(url), max_bytes=5_000_000)
    if r.blocked or r.error or r.status != 200 or not r.is_html:
        raise ToolError(r.error or f"Page returned HTTP {r.status} ({r.content_type or 'no content type'})")
    d = parse.extract(r.body, r.url, r.headers, r.charset)
    keys = ("title", "meta_description", "canonicals", "meta_robots", "noindex", "lang", "charset", "viewport", "doctype", "favicons",
            "open_graph", "twitter_card", "h1", "headings", "jsonld_types", "hreflang", "word_count", "content_stats", "html_bytes",
            "dom_elements", "resource_requests", "render_blocking_scripts", "social_links", "external_links", "response_headers")
    out = {k: d.get(k) for k in keys}
    out.update(final_url=r.url, status=r.status, elapsed_ms=r.elapsed_ms, previews=search_previews(d.get("title"), d.get("meta_description"), r.url),
               problems=[p for p, bad in (("Missing title", not d.get("title")), ("Missing meta description", not d.get("meta_description")),
                                          ("Description over 160 characters", len(d.get("meta_description") or "") > 160),
                                          ("Title over 60 characters", len(d.get("title") or "") > 60),
                                          ("No Open Graph image", not (d.get("open_graph") or {}).get("image")),
                                          ("No canonical", not d.get("canonicals")), ("Page is noindex", d.get("noindex"))) if bad])
    return out


def page_text(url: str, fetcher) -> dict:
    import lxml.html

    r = fetcher.follow(_url(url), max_bytes=5_000_000)
    if r.error or r.status != 200 or not r.is_html:
        raise ToolError(r.error or f"Page returned HTTP {r.status}")
    doc = lxml.html.document_fromstring(r.body)
    for el in doc.xpath("//script|//style|//noscript|//template|//svg|//nav|//header|//footer|//aside"):
        el.drop_tree()
    main = doc.find(".//main")
    text = "\n".join(" ".join(t.split()) for t in (main if main is not None else doc).itertext() if t.strip())
    return {"text": text[:200_000], **word_counter(text)}


def indexability(url: str, fetcher) -> dict:
    """Live crawl and indexing directives for Google and Bing."""
    from . import parse
    from .crawler import load_robots

    requested = _url(url)
    response = fetcher.follow(requested, max_bytes=5_000_000)
    if response.blocked:
        raise ToolError(response.error)
    final = urlsplit(response.url)
    robots, record = load_robots(fetcher, f"{final.scheme}://{final.netloc}")
    engines = {}
    for agent in ("googlebot", "bingbot"):
        directives = parse.robots_directives(response.headers.get("x-robots-tag", ""), {agent})
        page = parse.extract(response.body, response.url, response.headers, response.charset, frozenset({agent})) if response.is_html else {}
        engines[agent] = {
            "robots_allowed": robots.can_fetch(agent, response.url) if record["mode"] != "disallow_all" else None,
            "noindex": bool(directives & {"noindex", "none"}) or page.get("noindex", False),
            "canonicals": page.get("canonicals", []),
            "parse_error": page.get("parse_error"),
        }
    return {"requested_url": requested, "final_url": response.url, "status": response.status, "error": response.error,
            "robots_status": record["status"], "robots_error": record["error"], "truncated": response.truncated, "engines": engines,
            "checked_at": _now(), "note": "Live signals only. Search Console URL Inspection supplies Google's indexed-version verdict."}


def llms_txt_draft(site_name: str, pages: str, summary: str = "") -> dict:
    from .aeo import generate_llms_txt, validate_llms_txt

    name = " ".join(site_name.split())[:120]
    urls = list(dict.fromkeys(_url(value) for value in _lines(pages, 200)))
    if not name or not urls:
        raise ToolError("Enter a site name and at least one page URL")
    encoded = [url.replace(")", "%29").replace("[", "%5B").replace("]", "%5D") for url in urls]
    draft = generate_llms_txt(name, summary[:500], [{"url": url} for url in encoded])
    return {"llms_txt": draft, **validate_llms_txt(draft)}


def aeo_check(url: str, fetcher) -> dict:
    from .aeo import validate_llms_txt
    from .crawler import load_robots
    from .rules import AI_CRAWLERS

    page = page_analyzer(url, fetcher)
    final = urlsplit(page["final_url"])
    origin = f"{final.scheme}://{final.netloc}"
    robots, record = load_robots(fetcher, origin)
    llms = fetcher.follow(f"{origin}/llms.txt", max_bytes=500_000)
    return {
        "url": page["final_url"], "checked_at": _now(), "title": page["title"], "headings": page["headings"],
        "schema_types": page["jsonld_types"], "noindex": page["noindex"], "robots_http_status": record["status"],
        "crawler_access": {bot: None if record["mode"] == "disallow_all" else robots.can_fetch(bot, page["final_url"])
                           for bot in AI_CRAWLERS},
        "llms_txt": {"http_status": llms.status, "error": llms.error,
                     "structure": validate_llms_txt(llms.body.decode("utf-8", errors="replace"))
                     if llms.status == 200 and not llms.error and not llms.is_html and not llms.truncated else None},
        "review": page["problems"],
        "note": "Checks one public page and its crawl directives. A successful check does not establish AI inclusion or ranking.",
    }


def wordpress_theme(url: str, fetcher) -> dict:
    r = fetcher.follow(_url(url), max_bytes=3_000_000)
    if r.error or r.status != 200:
        raise ToolError(r.error or f"Page returned HTTP {r.status}")
    body = r.body.decode("utf-8", errors="replace")
    slugs = list(dict.fromkeys(re.findall(r"/wp-content/themes/([\w.-]+)/", body)))
    plugins = sorted(set(re.findall(r"/wp-content/plugins/([\w.-]+)/", body)))[:40]
    gen = re.search(r'<meta name="generator" content="(WordPress[^"]*)"', body, re.I)
    themes = []
    for slug in slugs[:3]:
        css = fetcher.get(f"{urlsplit(r.url).scheme}://{urlsplit(r.url).netloc}/wp-content/themes/{slug}/style.css", max_bytes=20_000)
        header = css.body.decode("utf-8", errors="replace") if css.status == 200 else ""
        field = lambda name: (m[1].strip() if (m := re.search(rf"^\s*\*?\s*{name}:\s*(.+)$", header, re.M | re.I)) else None)  # noqa: B023,E731
        themes.append({"slug": slug, "name": field("Theme Name"), "version": field("Version"), "author": field("Author"),
                       "template_parent": field("Template")})
    return {"wordpress": bool(slugs or plugins or gen), "generator": gen[1] if gen else None, "themes": themes, "plugins_seen": plugins,
            "note": "Detected from public asset paths; hidden or renamed themes may not be identified."}


def _public_ip(host: str, port: int = 443) -> str:
    from .net import resolve_public, system_resolver

    try:
        return resolve_public(host, port, system_resolver)
    except OSError as e:
        raise ToolError(f"Could not resolve {host}: {e}") from e
    except Exception as e:  # UnsafeURL: private/reserved address
        raise ToolError(str(e)) from e


def tls_check(domain: str) -> dict:
    """Certificate details (validated chain + expiry), negotiated TLS version and HTTP/2 (ALPN) support."""
    from cryptography import x509

    host = host_of(domain)
    ip = _public_ip(host)
    out = {"host": host, "ip": ip, "checked_at": _now()}
    verified = ssl.create_default_context()
    verified.set_alpn_protocols(["h2", "http/1.1"])
    try:
        with socket.create_connection((ip, 443), timeout=8) as raw, verified.wrap_socket(raw, server_hostname=host) as tls:
            out.update(valid=True, tls_version=tls.version(), alpn=tls.selected_alpn_protocol(), der=tls.getpeercert(binary_form=True))
    except ssl.SSLCertVerificationError as e:
        out.update(valid=False, verification_error=e.verify_message)
    except OSError as e:
        raise ToolError(f"TLS connection failed: {e}") from e
    if "der" not in out:
        loose = ssl.create_default_context()
        loose.check_hostname, loose.verify_mode = False, ssl.CERT_NONE
        with socket.create_connection((ip, 443), timeout=8) as raw, loose.wrap_socket(raw, server_hostname=host) as tls:
            out.update(tls_version=tls.version(), der=tls.getpeercert(binary_form=True))
    cert = x509.load_der_x509_certificate(out.pop("der"))
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        san = []
    expires = cert.not_valid_after_utc
    out.update(subject=cert.subject.rfc4514_string(), issuer=cert.issuer.rfc4514_string(), not_before=cert.not_valid_before_utc.isoformat(),
               not_after=expires.isoformat(), days_remaining=(expires - datetime.now(UTC)).days, san=san[:50],
               http2=out.get("alpn") == "h2")
    return out


def availability(url: str, fetcher) -> dict:
    """Site availability plus a TCP connect timing ("ping"); ICMP is not used."""
    u = _url(url)
    host, port = urlsplit(u).hostname, urlsplit(u).port or (443 if u.startswith("https") else 80)
    ip = _public_ip(host, port)
    timings = []
    for _ in range(3):
        t = time.monotonic()
        try:
            with socket.create_connection((ip, port), timeout=5):
                timings.append(round((time.monotonic() - t) * 1000, 1))
        except OSError:
            timings.append(None)
    r = fetcher.get(u, body_for=lambda _: False)
    ok = [x for x in timings if x is not None]
    return {"url": u, "ip": ip, "up": bool(r.status and r.status < 500), "status": r.status, "error": r.error, "response_ms": r.elapsed_ms,
            "tcp_connect_ms": timings, "tcp_connect_avg_ms": round(sum(ok) / len(ok), 1) if ok else None, "checked_at": _now(),
            "note": "One check from this server; continuous uptime monitoring needs a scheduled monitor."}


DNS_TYPES = ("A", "AAAA", "CNAME", "MX", "NS", "TXT", "SOA", "CAA")


def dns_lookup(domain: str, types: str = "") -> dict:
    import dns.exception
    import dns.resolver

    host = host_of(domain)
    wanted = [t.strip().upper() for t in types.split(",") if t.strip()] or list(DNS_TYPES)
    resolver = dns.resolver.Resolver()
    records = {}
    for t in wanted:
        if t not in DNS_TYPES:
            raise ToolError(f"Record type must be one of {', '.join(DNS_TYPES)}")
        try:
            ans = resolver.resolve(host, t, lifetime=5)
            records[t] = sorted(r.to_text() for r in ans)
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers):
            records[t] = []
        except dns.exception.Timeout:
            records[t] = ["(timeout)"]
    return {"domain": host, "records": records, "checked_at": _now()}


def email_auth_check(domain: str) -> dict:
    """SPF and DMARC records: presence, syntax basics and the 10-DNS-lookup limit."""
    host = host_of(domain)
    txt = dns_lookup(host, "TXT")["records"]["TXT"]
    dmarc = dns_lookup(f"_dmarc.{host}", "TXT")["records"]["TXT"] if host else []
    spf = [r.strip('"').replace('" "', "") for r in txt if r.strip('"').lower().startswith("v=spf1")]
    problems = []
    if not spf:
        problems.append("No SPF record")
    elif len(spf) > 1:
        problems.append("Multiple SPF records (must be exactly one)")
    lookups = len(re.findall(r"\b(include:|a\b|a:|mx\b|mx:|ptr|exists:|redirect=)", spf[0], re.I)) if spf else 0
    if lookups > 10:
        problems.append(f"{lookups} DNS-lookup mechanisms at top level (limit 10, before nested includes)")
    if spf and not re.search(r"[~\-?+]all\b|redirect=", spf[0]):
        problems.append("SPF has no 'all' qualifier")
    dmarc_rec = [r.strip('"') for r in dmarc if r.strip('"').lower().startswith("v=dmarc1")]
    if not dmarc_rec:
        problems.append("No DMARC record")
    return {"domain": host, "spf": spf, "top_level_lookups": lookups, "dmarc": dmarc_rec, "problems": problems, "checked_at": _now()}


def reverse_dns(ip: str) -> dict:
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError as e:
        raise ToolError("Enter an IPv4 or IPv6 address") from e
    from .net import check_public_ip
    try:
        check_public_ip(str(addr))
    except Exception as e:
        raise ToolError("Only public IP addresses can be looked up") from e
    rev = dns_lookup_ptr(str(addr))
    return {"ip": str(addr), "ptr": rev, "note": "Lists the PTR name only. Finding every website on a shared IP needs licensed passive-DNS data."}


def dns_lookup_ptr(ip: str) -> list[str]:
    import dns.resolver
    import dns.reversename

    try:
        return sorted(r.to_text() for r in dns.resolver.Resolver().resolve(dns.reversename.from_address(ip), "PTR", lifetime=5))
    except Exception:
        return []


def rdap_domain(domain: str, fetcher) -> dict:
    """Registration data via RDAP (the ICANN successor to WHOIS): registrar, dates, domain age, status and nameservers."""
    host = host_of(domain)
    r = fetcher.follow(f"https://rdap.org/domain/{host}", max_hops=5, max_bytes=2_000_000)
    if r.status == 404:
        raise ToolError("No RDAP record: the domain may be unregistered or its registry does not publish RDAP")
    if r.status != 200:
        raise ToolError(r.error or f"RDAP service returned HTTP {r.status}")
    data = json.loads(r.body)
    events = {e.get("eventAction"): e.get("eventDate") for e in data.get("events", [])}
    registrar = next((v[3] for ent in data.get("entities", []) if "registrar" in ent.get("roles", [])
                      for v in (ent.get("vcardArray") or [None, []])[1] if v and v[0] == "fn"), None)
    created = events.get("registration")
    age = None
    if created:
        days = (datetime.now(UTC) - datetime.fromisoformat(created.replace("Z", "+00:00"))).days
        age = {"days": days, "years": round(days / 365.25, 1)}
    return {"domain": host, "registrar": registrar, "registered": created, "expires": events.get("expiration"),
            "last_changed": events.get("last changed"), "domain_age": age, "status": data.get("status", []),
            "nameservers": sorted(ns.get("ldhName", "").lower() for ns in data.get("nameservers", [])), "source": r.url, "checked_at": _now(),
            "note": "Registrant contact data is usually redacted for privacy."}


def ip_hosting(domain: str, fetcher) -> dict:
    """Resolved IPs and the network owner from RDAP (hosting checker / domain-to-IP)."""
    host = host_of(domain)
    try:
        ips = sorted({i[4][0] for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
    except OSError as e:
        raise ToolError(f"Could not resolve {host}") from e
    owners = []
    for ip in ips[:4]:
        r = fetcher.follow(f"https://rdap.org/ip/{ip}", max_hops=5, max_bytes=1_000_000)
        data = json.loads(r.body) if r.status == 200 else {}
        org = next((v[3] for ent in data.get("entities", []) for v in (ent.get("vcardArray") or [None, []])[1] if v and v[0] == "fn"), None)
        owners.append({"ip": ip, "network_name": data.get("name"), "organisation": org, "country": data.get("country"),
                       "range": f"{data.get('startAddress')} - {data.get('endAddress')}" if data else None, "ptr": dns_lookup_ptr(ip)})
    return {"domain": host, "ips": ips, "networks": owners, "checked_at": _now(),
            "note": "The network owner is often a CDN or cloud provider rather than the hosting company."}


# ---------------------------------------------------------------- provider-key tools (operator-configured keys)


def _youtube(path: str, params: dict, fetcher) -> dict:
    key = _key("SVE_YOUTUBE_API_KEY")
    if not key:
        raise ToolError("YouTube tools need the operator to configure SVE_YOUTUBE_API_KEY (YouTube Data API v3)")
    r = fetcher.get(f"https://www.googleapis.com/youtube/v3/{path}?{urlencode({**params, 'key': key})}", max_bytes=2_000_000)
    if r.status != 200:
        raise ToolError(f"YouTube Data API returned HTTP {r.status}")
    return json.loads(r.body)


def youtube_video(video: str, fetcher) -> dict:
    """Title, description, tags, hashtags, statistics and region restrictions of a public video."""
    data = _youtube("videos", {"part": "snippet,statistics,contentDetails", "id": youtube_id(video)}, fetcher)
    if not data.get("items"):
        raise ToolError("Video not found or not public")
    v = data["items"][0]
    sn, st, cd = v["snippet"], v.get("statistics", {}), v.get("contentDetails", {})
    return {"title": sn.get("title"), "channel": sn.get("channelTitle"), "channel_id": sn.get("channelId"), "published": sn.get("publishedAt"),
            "description": sn.get("description"), "tags": sn.get("tags", []), "hashtags": sorted(set(re.findall(r"#\w+", sn.get("description", "")))),
            "statistics": st, "duration": cd.get("duration"), "region_restriction": cd.get("regionRestriction") or "none",
            "embed": youtube_embed(v["id"])["html"]}


def youtube_channel(channel: str, fetcher) -> dict:
    """Channel id lookup (by @handle, URL or id) with public statistics, logo and banner URLs."""
    c = channel.strip()
    match_url = re.fullmatch(r"(?:https?://)?(?:(?:www|m)\.)?youtube\.com/([^?#]+)(?:[?#].*)?", c, re.I)
    if match_url:
        c = unquote(match_url[1].rstrip("/"))
    if m := re.fullmatch(r"(?:channel/)?(UC[A-Za-z0-9_-]{22})(?:/[^/]+)?", c):
        params = {"id": m[1]}
        if not _key("SVE_YOUTUBE_API_KEY"):
            return {"channel_id": m[1], "source": "Supplied channel ID",
                    "note": "A YouTube Data API key is needed to verify the channel and retrieve its statistics."}
    elif m := re.fullmatch(r"@([\w.\-·]{1,30})(?:/[^/]+)?", c):
        params = {"forHandle": m[1]}
    elif match_url and (m := re.fullmatch(r"user/([A-Za-z0-9_-]+)(?:/[^/]+)?", c)):
        params = {"forUsername": m[1]}
    else:
        raise ToolError("Enter a channel @handle, channel URL or UC… id")
    data = _youtube("channels", {"part": "snippet,statistics,brandingSettings", **params}, fetcher)
    if not data.get("items"):
        raise ToolError("Channel not found")
    ch = data["items"][0]
    thumbs = ch["snippet"].get("thumbnails", {})
    return {"channel_id": ch["id"], "title": ch["snippet"].get("title"), "custom_url": ch["snippet"].get("customUrl"),
            "statistics": ch.get("statistics", {}), "logo_url": (thumbs.get("high") or thumbs.get("default") or {}).get("url"),
            "banner_url": ch.get("brandingSettings", {}).get("image", {}).get("bannerExternalUrl"),
            "keywords": ch.get("brandingSettings", {}).get("channel", {}).get("keywords")}


def youtube_search(query: str, kind: str, fetcher, region: str = "US") -> dict:
    """Channel search or trending videos for a region."""
    if kind == "trending":
        data = _youtube("videos", {"part": "snippet,statistics", "chart": "mostPopular", "regionCode": region.upper()[:2], "maxResults": 25}, fetcher)
        return {"videos": [{"id": v["id"], "title": v["snippet"]["title"], "channel": v["snippet"]["channelTitle"],
                            "views": v.get("statistics", {}).get("viewCount")} for v in data.get("items", [])]}
    if not query.strip():
        raise ToolError("Enter a search term")
    data = _youtube("search", {"part": "snippet", "type": "channel", "q": query, "maxResults": 15}, fetcher)
    return {"channels": [{"channel_id": i["id"]["channelId"], "title": i["snippet"]["title"], "description": i["snippet"]["description"]}
                         for i in data.get("items", [])]}


def safe_browsing(url: str, fetcher) -> dict:
    """Google Safe Browsing Lookup API v4 (operator key). Non-commercial-use terms apply to the Lookup API."""
    import os

    key = _key("SVE_SAFE_BROWSING_API_KEY")
    if not key:
        raise ToolError("Safe-browsing checks need the operator to configure SVE_SAFE_BROWSING_API_KEY")
    import httpx

    body = {"client": {"clientId": "artificia-sve", "clientVersion": "1"},
            "threatInfo": {"threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION"],
                           "platformTypes": ["ANY_PLATFORM"], "threatEntryTypes": ["URL"], "threatEntries": [{"url": _url(url)}]}}
    with httpx.Client(timeout=10, trust_env=False, transport=getattr(fetcher, "transport", None)) as client:
        r = client.post(f"https://safebrowsing.googleapis.com/v4/threatMatches:find?key={key}", json=body)
    if r.status_code != 200:
        raise ToolError(f"Safe Browsing API returned HTTP {r.status_code}")
    matches = r.json().get("matches", [])
    return {"url": _url(url), "flagged": bool(matches), "threats": sorted({m["threatType"] for m in matches}), "checked_at": _now()}


# ---------------------------------------------------------------- registry used by the web page and the API

F = tuple  # (name, label, kind) kind: text | textarea | select:a,b,c


def bulk_urls(urls: str) -> dict:
    """Normalises a pasted list into safe, clickable links (opened by the user, never fetched by us)."""
    out, rejected = [], []
    for line in _lines(urls, 200):
        u = line if "://" in line else f"https://{line}"
        p = urlsplit(u)
        if p.scheme in ("http", "https") and p.hostname and "." in p.hostname:
            out.append({"url": urlunsplit((p.scheme, p.netloc.lower(), p.path or "/", p.query, "")), "host": p.hostname.lower()})
        else:
            rejected.append(line[:200])
    seen = list({r["url"]: r for r in out}.values())
    return {"summary": {"links": len(seen), "duplicates_removed": len(out) - len(seen), "rejected": len(rejected)},
            "links": seen, "rejected": rejected,
            "note": "Open each link in a new tab. Browsers block pages from opening many tabs at once without your click."}


KEYWORD_MODIFIERS = {
    "questions": ["what is {k}", "how does {k} work", "how much does {k} cost", "is {k} worth it", "why {k}", "when to get {k}"],
    "comparison": ["{k} vs alternatives", "best {k}", "{k} reviews", "top rated {k}", "{k} pros and cons"],
    "commercial": ["{k} near me", "{k} price", "cheap {k}", "{k} services", "book {k}", "{k} quote"],
    "problem": ["{k} problems", "{k} not working", "{k} side effects", "{k} mistakes to avoid", "{k} checklist"],
}


def keyword_suggestions(seed: str, location: str = "") -> dict:
    k = re.sub(r"\s+", " ", (seed or "").strip().lower())[:80]
    if len(k) < 2:
        raise ToolError("Enter a seed keyword")
    loc = re.sub(r"\s+", " ", (location or "").strip().lower())[:60]
    rows = []
    for intent, templates in KEYWORD_MODIFIERS.items():
        for t in templates:
            phrase = t.format(k=k)
            rows.append({"keyword": phrase + (f" {loc}" if loc and intent == "commercial" else ""), "intent": intent})
    return {"summary": {"suggestions": len(rows)}, "suggestions": rows,
            "note": "Pattern-based ideas without search volume. Use Keyword ideas in a workspace (DataForSEO) for volumes and difficulty."}


def _spec(category, title, fields, fn, network=False, help=""):
    return {"category": category, "title": title, "fields": [{"name": n, "label": label, "kind": k} for n, label, k in fields],
            "fn": fn, "network": network, "help": help}


TOOLS = {
    "aeo-check": _spec("AI search", "AI search readiness check", [("url", "Page URL", "text")], aeo_check, True),
    "llms-txt": _spec("AI search", "llms.txt generator", [("site_name", "Site name", "text"),
                     ("pages", "Page URLs, one per line", "textarea"), ("summary", "Optional site summary", "textarea")], llms_txt_draft),
    # SEO
    "meta-tags": _spec("SEO", "Meta tag, Open Graph and Twitter card generator", [("title", "Page title", "text"), ("description", "Meta description", "textarea"),
                       ("url", "Page URL", "text"), ("image", "Share image URL", "text"), ("site_name", "Site name", "text"),
                       ("twitter_site", "Twitter/X handle", "text")], meta_tags),
    "meta-analyzer": _spec("SEO", "Meta tag analyzer, Open Graph checker and snippet preview", [("url", "URL", "text")], page_analyzer, True),
    "robots-txt": _spec("SEO", "robots.txt generator", [("sitemap", "Sitemap URL", "text"), ("disallow", "Paths to disallow (one per line)", "textarea"),
                        ("block_ai_training", "Block AI training crawlers", "select:no,yes"), ("crawl_delay", "Crawl-delay seconds", "text")], robots_txt),
    "htaccess-redirects": _spec("SEO", ".htaccess / nginx 301 redirect generator", [("mappings", "One 'old-path new-url' per line", "textarea")], htaccess_redirects),
    "url-rewrite": _spec("SEO", "URL rewriting helper (dynamic to static)", [("url", "Dynamic URL", "text")], url_rewrite),
    "http-check": _spec("SEO", "HTTP status, header, redirect, page-size and compression checker", [("url", "URL", "text")], http_check, True),
    "indexability": _spec("SEO", "Google and Bing indexability checker", [("url", "URL", "text")], indexability, True),
    "keyword-density": _spec("SEO", "Keyword density checker", [("text", "Text", "textarea"), ("top", "Terms to show", "text")], keyword_density),
    "utm-builder": _spec("SEO", "UTM campaign URL builder", [("url", "Landing URL", "text"), ("source", "utm_source", "text"), ("medium", "utm_medium", "text"),
                         ("campaign", "utm_campaign", "text"), ("term", "utm_term", "text"), ("content", "utm_content", "text")], utm_builder),
    "faq-schema": _spec("Schema", "FAQ schema (JSON-LD) generator", [("pairs", "One 'Question | Answer' per line", "textarea")], faq_schema),
    "json-to-schema": _spec("Schema", "JSON to JSON Schema generator", [("text", "JSON", "textarea")], json_to_schema),
    "keyword-suggestions": _spec("SEO", "Keyword suggestions", [("seed", "Seed keyword", "text"), ("location", "Town or region (optional)", "text")],
                                 keyword_suggestions),
    "bulk-urls": _spec("URL", "Bulk URL opener", [("urls", "URLs, one per line", "textarea")], bulk_urls),
    "page-text": _spec("SEO", "Page text extractor", [("url", "URL", "text")], page_text, True),
    "wordpress-theme": _spec("SEO", "WordPress theme detector", [("url", "URL", "text")], wordpress_theme, True),
    # Domain and network
    "availability": _spec("Domain & network", "Site availability and TCP ping", [("url", "URL", "text")], availability, True),
    "tls": _spec("Domain & network", "SSL certificate and HTTP/2 checker", [("domain", "Domain", "text")], tls_check, True),
    "dns": _spec("Domain & network", "DNS records lookup", [("domain", "Domain", "text"), ("types", "Types (comma list, blank = all)", "text")], dns_lookup, True),
    "email-auth": _spec("Domain & network", "SPF and DMARC checker", [("domain", "Domain", "text")], email_auth_check, True),
    "whois": _spec("Domain & network", "WHOIS / RDAP lookup and domain age", [("domain", "Domain", "text")], rdap_domain, True),
    "hosting": _spec("Domain & network", "Domain to IP and hosting checker", [("domain", "Domain", "text")], ip_hosting, True),
    "reverse-dns": _spec("Domain & network", "Reverse DNS (PTR) lookup", [("ip", "IP address", "text")], reverse_dns, True),
    "safe-browsing": _spec("Domain & network", "Safe-browsing check", [("url", "URL", "text")], safe_browsing, True),
    # Text and code
    "word-counter": _spec("Text & code", "Word counter and reading time", [("text", "Text", "textarea")], word_counter),
    "case": _spec("Text & code", "Case converter", [("text", "Text", "textarea"), ("mode", "Case", "select:upper,lower,title,sentence,camel,snake,kebab,alternating")], case_converter),
    "slug": _spec("Text & code", "Text to slug converter", [("text", "Text", "text")], slugify),
    "text-tools": _spec("Text & code", "Duplicate lines, cleanup, replace, sort and reverse", [("text", "Text", "textarea"),
                        ("operation", "Operation", "select:remove_duplicate_lines,remove_empty_lines,trim_whitespace,strip_html,replace,sort_lines,reverse_lines,reverse_text"),
                        ("find", "Find (replace only)", "text"), ("replace_with", "Replace with", "text")], text_tools),
    "text-compare": _spec("Text & code", "Text compare", [("original", "Original", "textarea"), ("changed", "Changed", "textarea")], text_compare),
    "hashtags": _spec("Text & code", "Text to hashtags", [("text", "Text", "textarea"), ("limit", "How many", "text")], text_to_hashtags),
    "json": _spec("Text & code", "JSON validator and formatter", [("text", "JSON", "textarea")], json_validator),
    "minify": _spec("Text & code", "HTML, CSS and JS minifier", [("code", "Code", "textarea"), ("language", "Language", "select:html,css,js")], minify),
    "base64": _spec("Text & code", "Base64 encoder / decoder", [("text", "Text", "textarea"), ("direction", "Direction", "select:encode,decode")], base64_tool),
    "binary": _spec("Text & code", "Binary converter", [("text", "Text", "textarea"), ("direction", "Direction", "select:encode,decode")], binary_tool),
    "color": _spec("Text & code", "Color converter", [("color", "Color (#hex or rgb())", "text")], color_converter),
    "timestamp": _spec("Text & code", "Timestamp converter", [("value", "Unix time or ISO date", "text")], timestamp_converter),
    "uuid": _spec("Text & code", "UUID generator", [("count", "How many", "text")], uuid_generator),
    "qr": _spec("Text & code", "QR code generator", [("content", "Text or URL", "text"), ("error_level", "Error correction", "select:m,l,q,h")], qr_code),
    "url-parser": _spec("URL", "URL parser", [("url", "URL", "text")], url_parser),
    "url-codec": _spec("URL", "URL encoder / decoder", [("text", "Text", "textarea"), ("direction", "Direction", "select:encode,decode")], url_codec),
    "idn": _spec("URL", "Internationalised domain (IDN / punycode) converter", [("domain", "Domain", "text")], idn_converter),
    "user-agent": _spec("URL", "User-agent parser", [("ua", "User-Agent string", "textarea")], user_agent_parser),
    # YouTube
    "youtube-video": _spec("YouTube", "YouTube video tags, title, description, hashtags, stats and region restrictions", [("video", "Video URL or id", "text")], youtube_video, True),
    "youtube-channel": _spec("YouTube", "YouTube channel id, statistics, logo and banner", [("channel", "@handle, URL or channel id", "text")], youtube_channel, True),
    "youtube-search": _spec("YouTube", "YouTube channel search and trending videos", [("query", "Channel search term", "text"), ("kind", "Mode", "select:channels,trending"),
                            ("region", "Trending region (ISO code)", "text")], youtube_search, True),
    "youtube-embed": _spec("YouTube", "YouTube embed code generator", [("video", "Video URL or id", "text"), ("width", "Width", "text"), ("height", "Height", "text"),
                           ("start", "Start at second", "text"), ("privacy", "Privacy-enhanced mode", "select:yes,no")], youtube_embed),
    "youtube-metadata": _spec("YouTube", "YouTube title, description, tag and hashtag generator", [("topic", "Video topic", "text"),
                              ("keywords", "Keywords (comma separated)", "text")], youtube_metadata_draft),
}
TOOL_FIELD_MAX = 200_000


# the calling workspace's own keys for this call; os.environ is the operator's fallback and is never written per tenant
_tool_keys: contextvars.ContextVar[dict] = contextvars.ContextVar("tool_keys", default={})


def _key(name: str) -> str | None:
    return _tool_keys.get().get(name) or os.environ.get(name)


def run_tool(name: str, values: dict, fetcher=None, keys: dict | None = None) -> dict:
    spec = TOOLS.get(name)
    if not spec:
        raise ToolError("Unknown tool")
    kwargs = {}
    for f in spec["fields"]:
        v = values.get(f["name"], "")
        v = "" if v is None else str(v)
        if len(v) > TOOL_FIELD_MAX:
            raise ToolError(f"{f['label']} is too long")
        if f["kind"].startswith("select:") and v and v not in f["kind"][7:].split(","):
            raise ToolError(f"Invalid {f['label']}")
        if v or not f["kind"].startswith("select:"):
            kwargs[f["name"]] = v
    import inspect

    if "fetcher" in inspect.signature(spec["fn"]).parameters:
        kwargs["fetcher"] = fetcher
    required = [p.name for p in inspect.signature(spec["fn"]).parameters.values() if p.default is inspect.Parameter.empty and p.name != "fetcher"]
    if missing := [f["label"] for f in spec["fields"] if f["name"] in required and not kwargs.get(f["name"], "").strip()]:
        raise ToolError(f"Required: {', '.join(missing)}")
    token = _tool_keys.set(keys or {})
    try:
        return spec["fn"](**kwargs)
    except ToolError:
        raise
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
        raise ToolError(f"Could not process the input ({type(e).__name__})") from e
    finally:
        _tool_keys.reset(token)
