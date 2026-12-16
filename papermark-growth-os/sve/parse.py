"""Deterministic HTML -> SEO field extraction. No network, no model: pure function, unit tested."""

from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import urlsplit

import lxml.html
from lxml import etree

from .net import normalize_url
from .structured import extract_inline

VERIFY_META = "artificia-site-verification"
_WS = re.compile(r"\s+")
_UA_SCOPED = re.compile(r"^([a-z][a-z0-9_-]*)\s*:\s*(.*)$")
_VALUED_DIRECTIVES = {"max-snippet", "max-image-preview", "max-video-preview", "unavailable_after"}
_SOFT404 = re.compile(r"\b(page not found|not found|no longer available|doesn.t exist|does not exist|error 404|404 error)\b", re.I)
_APP_SHELL_IDS = {"root", "app", "__next", "__nuxt", "svelte"}
_MIXED_SOURCES = (("img", "src"), ("script", "src"), ("iframe", "src"), ("source", "src"), ("video", "src"),
                  ("audio", "src"), ("embed", "src"), ("object", "data"))


def _text(el) -> str:
    # itertext + join: text_content() glues adjacent blocks together ("<h1>A</h1><p>B" -> "AB")
    return _WS.sub(" ", " ".join(el.itertext())).strip() if el is not None else ""


def robots_directives(value: str, tokens: set[str]) -> set[str]:
    """Directives from a meta robots / X-Robots-Tag value that apply to one of `tokens` (or to all bots)."""
    out, applies = set(), True
    for part in value.split(","):
        part = part.strip().lower()
        m = _UA_SCOPED.match(part)
        if m and m[1] not in _VALUED_DIRECTIVES:
            applies, part = m[1] in tokens, m[2].strip()
        if applies and part:
            out.add(part.split(":")[0].strip())
    return out


def simhash(words: list[str], k: int = 3) -> int:
    """64-bit simhash over word k-shingles (near-duplicate detection, CRL-010)."""
    v = [0] * 64
    for i in range(max(1, len(words) - k + 1)):
        h = int.from_bytes(hashlib.blake2b(" ".join(words[i:i + k]).encode(), digest_size=8).digest(), "big")
        for b in range(64):
            v[b] += 1 if (h >> b) & 1 else -1
    return sum(1 << b for b in range(64) if v[b] > 0)


def _jsonld_types(node, out: set[str]) -> None:
    queue, visited = [node], 0
    while queue and visited < 10_000:
        current = queue.pop()
        visited += 1
        if isinstance(current, list):
            queue.extend(current)
        elif isinstance(current, dict):
            t = current.get("@type")
            out.update([t] if isinstance(t, str) else [x for x in t if isinstance(x, str)] if isinstance(t, list) else [])
            queue.extend(v for v in current.values() if isinstance(v, dict | list))


# a comment never runs past its own -->: with .*? each run of comments could be split 2^n ways (a crawled page with
# ~30 empty comments and no doctype would pin a worker), now there is exactly one way
_DOCTYPE = re.compile(rb"(?:\xef\xbb\xbf)?\s*(?:<\?xml[^>]*>\s*)?(?:<!--(?:(?!-->).)*-->\s*)*<!doctype", re.I | re.S)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b", re.I)
DEPRECATED_TAGS = ("acronym", "applet", "basefont", "big", "blink", "center", "dir", "font", "frame", "frameset",
                   "isindex", "marquee", "noframes", "strike", "tt")
SOCIAL_HOSTS = ("facebook.com", "instagram.com", "linkedin.com", "x.com", "twitter.com", "youtube.com", "tiktok.com",
                "pinterest.com", "threads.net", "github.com", "wikipedia.org", "wikidata.org", "crunchbase.com")
_JS_TYPES = {"", "text/javascript", "application/javascript", "module"}
_CONTENT_STOPWORDS = frozenset(
    "a about above after again all also am an and any are as at be been before being below between both but by can could did do "
    "does doing down during each few for from further had has have having he her here hers him his how i if in into is it its "
    "just me more most my no nor not now of off on once only or other our ours out over own same she should so some such than "
    "that the their them then there these they this those through to too under until up very was we were what when where which "
    "while who whom why will with you your yours".split())


def _host(u: str) -> str:
    return (urlsplit(u).hostname or "").removeprefix("www.")


def page_signals(doc, url: str, base: str, headers: dict[str, str], body: bytes, elems: list, head) -> dict:
    """Head metadata, link safety, page weight and response-header evidence for the audit rules."""
    meta_charset = None
    refresh, og, twitter = None, {}, {}
    for m in doc.iter("meta"):
        if m.get("charset"):
            meta_charset = m.get("charset").strip()
        equiv = (m.get("http-equiv") or "").strip().lower()
        if equiv == "refresh":
            refresh = (m.get("content") or "").strip()[:300]
        elif equiv == "content-type" and (c := re.search(r"charset=([\w.-]+)", m.get("content") or "", re.I)):
            meta_charset = meta_charset or c[1]
        prop, name = (m.get("property") or "").strip().lower(), (m.get("name") or "").strip().lower()
        if prop.startswith("og:"):
            og.setdefault(prop[3:], (m.get("content") or "").strip()[:500])
        if name.startswith("twitter:") or prop.startswith("twitter:"):
            twitter.setdefault((name or prop)[8:], (m.get("content") or "").strip()[:500])
    header_charset = re.search(r"charset=([\w.-]+)", headers.get("content-type", ""), re.I)
    icons = [normalize_url(link.get("href") or "", base) for link in doc.iter("link")
             if "icon" in (link.get("rel") or "").lower().split() and link.get("href")]
    own = _host(url)
    external, unsafe_blank, social = [], [], []
    for a in doc.iter("a"):
        href = normalize_url((a.get("href") or "").strip(), base) if (a.get("href") or "").startswith(("http", "/", ".")) else None
        if not href or _host(href) == own:
            continue
        external.append(href)
        rel = (a.get("rel") or "").lower().split()
        if (a.get("target") or "").lower() == "_blank" and not {"noopener", "noreferrer"} & set(rel):
            unsafe_blank.append(href)
        if any(_host(href) == s or _host(href).endswith("." + s) for s in SOCIAL_HOSTS):
            social.append(href)
    blocking = [s.get("src") for s in (head.iter("script") if head is not None else ())
                if s.get("src") and (s.get("type") or "").strip().lower() in _JS_TYPES
                and s.get("defer") is None and s.get("async") is None and (s.get("type") or "").lower() != "module"]
    https = url.startswith("https://")
    insecure_forms = [{"action": (f.get("action") or "")[:300], "password": bool(f.xpath(".//input[@type='password']"))}
                      for f in doc.iter("form")
                      if (f.get("action") or "").lower().startswith("http://") or (not https and f.xpath(".//input[@type='password']"))]
    resources = (sum(1 for s in doc.iter("script") if s.get("src")) + sum(1 for i in doc.iter("img") if i.get("src"))
                 + sum(1 for i in doc.iter("iframe") if i.get("src"))
                 + sum(1 for link in doc.iter("link") if "stylesheet" in (link.get("rel") or "").lower()))
    tree = doc.getroottree()
    return {
        "html_bytes": len(body), "dom_elements": len(elems), "resource_requests": resources,
        # lxml synthesises an HTML 4 doctype when none exists, so confirm one is present in the raw bytes.
        "doctype": (tree.docinfo.doctype or "").strip() or None if _DOCTYPE.match(body[:4096]) else None,
        "charset": meta_charset or (header_charset[1] if header_charset else None),
        "meta_refresh": refresh, "open_graph": og, "twitter_card": twitter, "favicons": [i for i in icons if i][:5],
        "deprecated_tags": sorted({el.tag for el in doc.iter(*DEPRECATED_TAGS)}),
        "inline_styles": sum(1 for el in elems if el.get("style")), "style_blocks": sum(1 for _ in doc.iter("style")),
        "external_links": sorted(set(external))[:200], "unsafe_blank_links": sorted(set(unsafe_blank))[:50],
        "social_links": sorted(set(social))[:30], "render_blocking_scripts": blocking[:30], "insecure_forms": insecure_forms[:10],
        "lazy_images": sum(1 for i in doc.iter("img") if (i.get("loading") or "").lower() == "lazy"),
        "response_headers": {
            "content_encoding": headers.get("content-encoding"), "server": headers.get("server", "")[:200] or None,
            "x_powered_by": headers.get("x-powered-by", "")[:200] or None,
            "strict_transport_security": headers.get("strict-transport-security", "")[:300] or None,
            "content_security_policy": bool(headers.get("content-security-policy")),
            "referrer_policy": headers.get("referrer-policy", "")[:100] or None,
            "x_content_type_options": headers.get("x-content-type-options", "")[:50] or None,
            "image_robots": sorted(d for d in robots_directives(headers.get("x-robots-tag", ""), {"googlebot-image", "googlebot"})
                                   if d in {"noimageindex", "noindex", "none"})},
    }


def content_stats(words: list[str], text_chars: int, html_bytes: int, top: int = 10) -> dict:
    """Word count, top terms and density, text-to-HTML ratio. Descriptive only: no target density is implied."""
    terms = [w.lower().strip(".,;:!?()[]\"'") for w in words]
    terms = [w for w in terms if len(w) > 2 and w not in _CONTENT_STOPWORDS and not w.isdigit()]
    counts: dict[str, int] = {}
    for w in terms:
        counts[w] = counts.get(w, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    return {"word_count": len(words), "top_terms": [{"term": t, "count": c, "density_pct": round(100 * c / len(words), 2)}
                                                     for t, c in ranked] if words else [],
            "text_chars": text_chars, "text_to_html_pct": round(100 * text_chars / html_bytes, 1) if html_bytes else None,
            "note": "Descriptive term frequency; there is no ideal keyword density."}


def extract(body: bytes, url: str, headers: dict[str, str], charset: str | None = None,
            tokens: frozenset[str] = frozenset({"googlebot"})) -> dict:
    try:
        try:
            doc = lxml.html.document_fromstring(body.decode(charset, errors="replace") if charset else body)
        except ValueError:  # str with an XML encoding declaration
            doc = lxml.html.document_fromstring(body)
    except (etree.ParserError, LookupError, ValueError) as e:
        return {"parse_error": str(e)}

    base = url
    if (b := doc.find(".//base[@href]")) is not None:
        base = normalize_url(b.get("href"), url) or url
    head = doc.find("head")
    head_iter = (lambda tag: head.iter(tag)) if head is not None else (lambda tag: iter(()))

    titles = [_text(t) for t in head_iter("title")]
    d: dict = {"title": titles[0] if titles else None, "title_count": len(titles), "lang": (doc.get("lang") or "").strip() or None}

    robots_meta, desc, viewport, verify = [], None, None, []
    for m in doc.iter("meta"):
        name, content = (m.get("name") or "").strip().lower(), (m.get("content") or "").strip()
        if name == "description" and desc is None:
            desc = content
        elif name in tokens or name == "robots":
            robots_meta.append(content)
        elif name == "viewport":
            viewport = content
        elif name == VERIFY_META:
            verify.append(content)
    d.update(meta_description=desc, meta_robots=", ".join(robots_meta) or None, viewport=viewport, verification_tokens=verify)
    directives = robots_directives(",".join(robots_meta), set(tokens)) | robots_directives(headers.get("x-robots-tag", ""), set(tokens))
    d["noindex"] = bool(directives & {"noindex", "none"})
    d["nofollow"] = bool(directives & {"nofollow", "none"})
    d["noimageindex"] = "noimageindex" in directives

    canon, hreflang = [], []
    for link in head_iter("link"):
        rels, href = (link.get("rel") or "").lower().split(), (link.get("href") or "").strip()
        if not href:
            continue
        if "canonical" in rels:
            canon.append(normalize_url(href, base) or href)
        if "alternate" in rels and link.get("hreflang"):
            hreflang.append({"lang": link.get("hreflang").strip(), "href": normalize_url(href, base) or href})
    for m in re.finditer(r"<([^>]+)>\s*;[^,]*rel=\"?canonical\"?", headers.get("link", ""), re.I):
        canon.append(normalize_url(m[1], url) or m[1])
    d["canonicals"] = list(dict.fromkeys(canon))
    d["hreflang"] = hreflang

    heads = [(int(h.tag[1]), _text(h)[:300]) for h in doc.iter("h1", "h2", "h3", "h4", "h5", "h6")]
    d["h1"] = [t for lvl, t in heads if lvl == 1]
    d["headings"] = heads[:100]

    links = []
    for a in doc.iter("a"):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            continue
        if u := normalize_url(href, base):
            links.append({"url": u, "text": _text(a)[:200], "nofollow": "nofollow" in (a.get("rel") or "").lower()})
    d["links"] = links[:2000]

    d["images"] = [
        {"src": normalize_url(i.get("src") or "", base) or (i.get("src") or ""), "alt": i.get("alt"),
         "has_dims": bool(i.get("width") and i.get("height")), "width": i.get("width"), "height": i.get("height"),
         "decorative": i.get("alt") == "" or i.get("role") in {"presentation", "none"},
         "format_hint": urlsplit(normalize_url(i.get("src") or "", base) or "").path.rsplit(".", 1)[-1].lower()[:10],
         "filename_review": bool(re.search(r"(?:^|/)(?:img|image|dsc|photo)[-_]?\d+\.", i.get("src") or "", re.I)),
         "srcset": bool(i.get("srcset") or (i.getparent() is not None and i.getparent().tag == "picture")),
         "sizes": (i.get("sizes") or "")[:200], "loading": (i.get("loading") or "").lower()[:10],
         "fetchpriority": (i.get("fetchpriority") or "").lower()[:10], "position": n}
        for n, i in enumerate(list(doc.iter("img"))[:500])
    ]

    mixed = []
    if url.startswith("https://"):
        for tag, attr in _MIXED_SOURCES:
            mixed += [{"tag": tag, "url": v} for el in doc.iter(tag) if (v := (el.get(attr) or "").strip()).lower().startswith("http://")]
        mixed += [{"tag": "link", "url": v} for el in doc.iter("link")
                  if "stylesheet" in (el.get("rel") or "").lower() and (v := (el.get("href") or "").strip()).lower().startswith("http://")]
    d["mixed_content"] = mixed[:100]

    jsonld, errors, types = [], [], set()
    for s in doc.iter("script"):
        if (s.get("type") or "").strip().lower() == "application/ld+json":
            try:
                node = json.loads(s.text or "")
                jsonld.append(node)
                _jsonld_types(node, types)
            except (json.JSONDecodeError, RecursionError) as e:
                errors.append(f"{e.msg} (line {e.lineno}, column {e.colno})" if isinstance(e, json.JSONDecodeError)
                              else "JSON-LD nesting exceeded safe parser depth")
    d.update(jsonld=jsonld[:20], jsonld_errors=errors, jsonld_types=sorted(types))
    elems = list(doc.iter(etree.Element))
    d["microdata_types"] = sorted({el.get("itemtype") for el in elems if el.get("itemtype")})
    d["rdfa_types"] = sorted({el.get("typeof") for el in elems if el.get("typeof")})
    d.update(extract_inline(doc, base))
    from .readiness import observe_page
    d["answer_readiness"] = observe_page(doc, d)
    d["script_count"] = sum(1 for _ in doc.iter("script"))
    d.update(page_signals(doc, url, base, headers, body, elems, head))
    shell = any((el.get("id") or "").lower() in _APP_SHELL_IDS for el in doc.iter("div"))

    # Main-content text: prefer <main>; drop boilerplate so duplicate checks compare content, not templates.
    for el in doc.xpath("//script|//style|//noscript|//template|//svg|//nav|//header|//footer|//aside"):
        el.drop_tree()
    main = doc.find(".//main")
    text = _text(main if main is not None else doc.find("body"))
    words = text.split()
    d["word_count"] = len(words)
    d["text_hash"] = hashlib.sha256(text.lower().encode()).hexdigest() if words else None
    d["simhash"] = simhash([w.lower() for w in words]) if len(words) >= 50 else None
    d["js_shell"] = shell and len(words) < 50 and d["script_count"] >= 1
    d["content_stats"] = content_stats(words, len(text), d["html_bytes"])
    d["plaintext_emails"] = sorted(set(_EMAIL.findall(text)))[:20]
    from .ai_content import page_signals as ai_signals
    d["ai_signals"] = ai_signals(text)
    first_h1 = d["h1"][0] if d["h1"] else ""
    d["soft404_signal"] = bool(_SOFT404.search(d["title"] or "") or _SOFT404.search(first_h1))
    from .structured import review_conflicts
    d["structured_review"] = review_conflicts(d, text)
    def terms(value):
        return {w.casefold() for w in re.findall(r"\w{3,}", value or "")}
    body_terms = terms(text)
    d["editorial_review"] = {
        "title_shared_terms": sorted(terms(d["title"]) & body_terms)[:30],
        "description_shared_terms": sorted(terms(desc) & body_terms)[:30],
        "heading_level_jumps": [{"from": heads[i - 1][0], "to": lvl, "heading": value}
                                for i, (lvl, value) in enumerate(heads) if i and lvl > heads[i - 1][0] + 1],
        "method": "Lexical overlap and heading-level evidence only; semantic relevance, audience fit and answer quality require review"}
    return d
