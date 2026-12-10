"""Bulk metadata rules, image alt/title automation, URL migration planning and multi-CMS metadata delivery.

WordPress (posts, pages, media) and WooCommerce (products) changes become ordinary ChangeProposals, so preview, independent
approval, canary rollout, read-back verification and rollback all apply. Shopify, Webflow and PrestaShop have read adapters
and produce platform import files; their direct write adapters stay disabled until a rollback contract is validated.
Custom PHP sites receive a reviewed page-override file.
"""
from __future__ import annotations

import csv
import difflib
import hashlib
import io
import json
import re
import secrets
import uuid
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Body, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import tenancy
from .auth import utcnow
from .deps import api_ctx, get_db, get_fetcher
from .errors import AppError
from .net import normalize_url

router = APIRouter(prefix="/api/v1/t/{tenant_id}", tags=["cms automation"])
FIELDS = {"seo_title": {"max": 60, "meta": ("_yoast_wpseo_title", "rank_math_title")},
          "seo_description": {"max": 155, "meta": ("_yoast_wpseo_metadesc", "rank_math_description")},
          "alt_text": {"max": 125}, "image_title": {"max": 100}, "slug": {"max": 80}}
RESOURCES = ("posts", "pages", "products", "media")
_VAR = re.compile(r"\{([a-z_]+)(?::(\d+))?\}")
PLATFORMS = ("wordpress", "shopify", "webflow", "prestashop", "custom_php")

# ---------------------------------------------------------------- template engine


def clean_text(value) -> str:
    v = re.sub(r"<[^>]+>", " ", str(value or ""))
    v = (v.replace("&amp;", "&").replace("&nbsp;", " ").replace("&#8217;", "'").replace("&quot;", '"'))
    return " ".join(v.split())


def truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    head = value[:limit + 1]
    cut = head.rsplit(" ", 1)[0].rstrip(" ,;:-|–") if " " in head else ""
    return cut if cut else value[:limit]


def slugify(value: str) -> str:
    from .tools import slugify as s
    return s(value)["slug"]


def render(template: str, variables: dict, limit: int | None = None) -> tuple[str, list[str]]:
    """{name} or {name:N} (truncate that variable to N chars). Unknown/empty variables are reported, never invented."""
    missing = []

    def sub(m):
        v = clean_text(variables.get(m[1], ""))
        if not v:
            missing.append(m[1])
        return truncate(v, int(m[2])) if m[2] else v
    out = " ".join(_VAR.sub(sub, template).split())
    out = re.sub(r"\s*([|–-])\s*(?:\1\s*)+", r" \1 ", out).strip(" |–-")  # collapse separators left by empty variables
    return (truncate(out, limit) if limit else out), sorted(set(missing))


def validate_rule(rule: dict) -> dict:
    r = {k: rule.get(k) for k in ("name", "resource", "field", "template", "language", "shop", "preserve_existing", "filters", "max_length")}
    if r["resource"] not in RESOURCES or r["field"] not in FIELDS:
        raise AppError(422, f"resource must be one of {RESOURCES}; field one of {sorted(FIELDS)}")
    if (r["resource"] == "media") != (r["field"] in ("alt_text", "image_title")):
        raise AppError(422, "Image fields apply to media; SEO title/description/slug apply to posts, pages and products")
    if not r["template"] or len(r["template"]) > 500 or not _VAR.search(r["template"]):
        raise AppError(422, "Template needs at least one {variable} and at most 500 characters")
    r["name"] = (r["name"] or f"{r['resource']} {r['field']}")[:200]
    r["preserve_existing"] = r["preserve_existing"] is not False
    r["max_length"] = min(int(r["max_length"] or FIELDS[r["field"]]["max"]), 300)
    f = r["filters"] or {}
    r["filters"] = {"category_ids": [int(x) for x in f.get("category_ids", [])][:50], "ids": [int(x) for x in f.get("ids", [])][:500],
                    "exclude_ids": [int(x) for x in f.get("exclude_ids", [])][:500], "status": f.get("status", "publish")}
    r["language"], r["shop"] = (r["language"] or "")[:20], (r["shop"] or "")[:100]
    return r


# ---------------------------------------------------------------- WordPress / WooCommerce variables


def resource_variables(resource: str, item: dict, site_name: str, terms: dict[int, str]) -> dict:
    if resource == "products":
        cats = item.get("categories") or []
        attrs = {f"attribute_{re.sub(r'[^a-z0-9]+', '_', (a.get('name') or '').lower()).strip('_')}": ", ".join(a.get("options", []))
                 for a in item.get("attributes", [])}
        brand = next((v for k, v in attrs.items() if k in ("attribute_brand", "attribute_manufacturer")), "")
        return {"title": item.get("name"), "product_name": item.get("name"), "sku": item.get("sku"), "price": item.get("price"),
                "regular_price": item.get("regular_price"), "category": cats[0]["name"] if cats else "",
                "parent_category": terms.get(cats[0].get("parent")) if cats and cats[0].get("parent") else "",
                "categories": ", ".join(c["name"] for c in cats), "brand": brand, "short_description": item.get("short_description"),
                "description": item.get("description"), "site_name": site_name, "condition": attrs.get("attribute_condition", ""), **attrs}
    if resource == "media":
        src = item.get("source_url") or ""
        name = re.sub(r"[-_]+", " ", src.rsplit("/", 1)[-1].rsplit(".", 1)[0])
        name = re.sub(r"\b\d{2,}x\d{2,}\b|\bscaled\b", "", name).strip()
        return {"filename": name, "title": (item.get("title") or {}).get("raw") or (item.get("title") or {}).get("rendered"),
                "caption": (item.get("caption") or {}).get("raw"), "parent_title": item.get("_parent_title", ""), "site_name": site_name}
    cat_ids = item.get("categories") or []
    return {"title": (item.get("title") or {}).get("raw") or (item.get("title") or {}).get("rendered"),
            "excerpt": (item.get("excerpt") or {}).get("raw") or (item.get("excerpt") or {}).get("rendered"),
            "category": terms.get(cat_ids[0], "") if cat_ids else "", "site_name": site_name, "date": (item.get("date") or "")[:10]}


def current_value(resource: str, field: str, item: dict) -> str:
    if field == "alt_text":
        return item.get("alt_text") or ""
    if field == "image_title":
        return (item.get("title") or {}).get("raw") or ""
    if field == "slug":
        return item.get("slug") or ""
    keys = FIELDS[field]["meta"]
    meta = item.get("meta") or {}
    if resource == "products":
        meta = {m.get("key"): m.get("value") for m in item.get("meta_data", [])}
    return next((meta.get(k) for k in keys if meta.get(k)), "")


def proposed_payload(resource: str, field: str, value: str, item: dict) -> dict:
    if field == "alt_text":
        return {"alt_text": value}
    if field == "image_title":
        return {"title": value}
    if field == "slug":
        return {"slug": value}
    meta = item.get("meta") or {}
    if resource == "products":
        meta = {m.get("key"): m.get("value") for m in item.get("meta_data", [])}
    keys = FIELDS[field]["meta"]
    key = next((k for k in keys if k in meta), keys[0])  # write to the installed plugin's key
    return {"meta": {key: value}}


def _wp_list(http, base, auth, resource, rule, limit=200):
    api = "wc/v3/products" if resource == "products" else f"wp/v2/{resource}"
    params = {"per_page": 100, "context": "edit"}
    f = rule["filters"]
    if resource != "media":
        params["status"] = f["status"]
    if f["category_ids"]:
        params["category" if resource == "products" else "categories"] = ",".join(map(str, f["category_ids"]))
    if f["ids"]:
        params["include"] = ",".join(map(str, f["ids"]))
    if rule["language"]:
        params["lang"] = rule["language"]  # WPML/Polylang REST filter; ignored when no multilingual plugin is active
    items, page = [], 1
    while len(items) < limit:
        r = http.request("GET", f"{base}/wp-json/{api}", auth=auth, params={**params, "page": page})
        batch = r.json()
        items += batch
        if len(batch) < 100:
            break
        page += 1
    return [i for i in items if i.get("id") not in f["exclude_ids"]][:limit]


def preview_rule(db, ctx, site_id, connection_id, rule: dict, *, http=None, limit: int = 200) -> dict:
    """Dry run: what each resource would get. Nothing is written."""
    from .integrations import AdapterHTTP, connection_secrets, get_connection, require_connection

    if not 1 <= limit <= 500:
        raise AppError(422, "Preview limit must be between 1 and 500")
    rule = validate_rule(rule)
    site = tenancy.get_site(db, ctx, site_id)
    c = get_connection(db, ctx, connection_id, provider="wordpress", site_id=site.id)
    require_connection(c, required_scopes=(f"{rule['resource']}.read",))
    creds = connection_secrets(c)
    auth, base = (creds.get("username", ""), creds.get("application_password", "")), c.config["base_url"]
    own = http is None
    http = http or AdapterHTTP()
    try:
        items = _wp_list(http, base, auth, rule["resource"], rule, limit)
        terms = {}
        if rule["resource"] in ("posts", "products"):
            api = "wc/v3/products/categories" if rule["resource"] == "products" else "wp/v2/categories"
            terms = {t["id"]: t["name"] for t in http.request("GET", f"{base}/wp-json/{api}", auth=auth, params={"per_page": 100}).json()}
        if rule["resource"] == "media" and "posts.read" in c.granted_scopes:
            parents = {i.get("post") for i in items if i.get("post")}
            for pid in list(parents)[:100]:
                try:
                    parent = http.request("GET", f"{base}/wp-json/wp/v2/posts/{pid}", auth=auth).json()
                    for i in items:
                        if i.get("post") == pid:
                            i["_parent_title"] = (parent.get("title") or {}).get("rendered", "")
                except Exception:  # noqa: S112 - parent may be a page or deleted; the variable stays empty
                    continue
    finally:
        if own:
            http.close()
    rows = []
    for item in items:
        variables = resource_variables(rule["resource"], item, site.name or site.domain, terms)
        value, missing = render(rule["template"], variables, rule["max_length"])
        if rule["field"] == "slug":
            value = slugify(value)
        current = current_value(rule["resource"], rule["field"], item)
        action = ("skip_preserved" if rule["preserve_existing"] and current else "skip_missing_variables" if missing or not value
                  else "unchanged" if current == value else "change")
        rows.append({"id": item.get("id"), "link": item.get("link") or item.get("permalink") or item.get("source_url"),
                     "current": current, "proposed": value, "missing_variables": missing, "action": action,
                     "payload": proposed_payload(rule["resource"], rule["field"], value, item) if action == "change" else None})
    summary = {k: sum(r["action"] == k for r in rows) for k in ("change", "unchanged", "skip_preserved", "skip_missing_variables")}
    digest = hashlib.sha256(json.dumps([str(site.id), str(c.id), rule, rows], sort_keys=True, default=str).encode()).hexdigest()
    return {"rule": rule, "rows": rows, "summary": summary, "preview_digest": digest, "previewed_at": utcnow().isoformat(),
            "note": "Review a sample of rows before applying; changes become proposals that still need independent approval."}


def apply_rule(db, ctx, site_id, connection_id, rule: dict, preview_digest: str, reviewed_note: str, *, http=None, limit: int = 200) -> dict:
    """Turn a reviewed preview into one change proposal per resource, in one batch (first proposals are canaries)."""
    from .execution import _lock, policy_for, propose_change
    from .execution_models import ChangeProposal

    if not reviewed_note.strip():
        raise AppError(422, "Record what you reviewed in the preview")
    preview = preview_rule(db, ctx, site_id, connection_id, rule, http=http, limit=limit)
    if preview["preview_digest"] != preview_digest:
        raise AppError(409, "Content or rule changed since the preview; preview again")
    changes = [row for row in preview["rows"] if row["action"] == "change"]
    if not changes:
        return {"batch_id": None, "proposals": [], "canaries": 0}
    key = f"rule:{preview_digest}"
    _lock(db, ctx.tenant.id, key)
    first = db.scalar(select(ChangeProposal).where(ChangeProposal.idempotency_key == f"{key}:{changes[0]['id']}"))
    if first:
        proposals = list(db.scalars(select(ChangeProposal).where(ChangeProposal.batch_id == first.batch_id, ChangeProposal.site_id == site_id)))
        return {"batch_id": str(first.batch_id), "proposals": [str(p.id) for p in proposals], "canaries": sum(p.canary for p in proposals)}
    policy = policy_for(db, ctx, site_id)
    canary = policy.canary_size if policy else 1
    batch = uuid.uuid4()
    evidence = [{"source": "metadata_rule_preview", "observed_at": preview["previewed_at"], "reviewed_by": str(ctx.user.id),
                 "content_validated": True, "note": reviewed_note[:500], "preview_digest": preview_digest}]
    created = []
    for n, row in enumerate(changes):
        p = propose_change(db, ctx, site_id=site_id, connection_id=connection_id, action="metadata_update",
                           resource_type=preview["rule"]["resource"], resource_id=row["id"],
                           title=f"{preview['rule']['name']}: {str(row['proposed'])[:80]}", rationale=f"Metadata rule '{preview['rule']['name']}'",
                           evidence=evidence, proposed=row["payload"], idempotency_key=f"{key}:{row['id']}",
                           batch_id=batch, canary=n < canary, commit=False)
        created.append(str(p.id))
    tenancy.log(db, ctx, "metadata_rule.applied", "site", site_id, rule=preview["rule"]["name"], proposals=len(created), batch=str(batch))
    db.commit()
    return {"batch_id": str(batch), "proposals": created, "canaries": min(canary, len(created)),
            "next": "Preview each canary proposal, obtain independent approval, execute; the rest of the batch unlocks after canaries verify."}


# ---------------------------------------------------------------- saved rules and schedules (site profile)


def save_rule(db, ctx, site_id, rule: dict, schedule_days: int = 0, connection_id=None) -> dict:
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    r = validate_rule(rule)
    r.update(id=rule.get("id") or secrets.token_hex(6), schedule_days=max(0, min(int(schedule_days), 90)),
             connection_id=str(connection_id) if connection_id else None, updated_at=utcnow().isoformat())
    rules = [x for x in (site.profile or {}).get("metadata_rules", []) if x["id"] != r["id"]][:49] + [r]
    site.profile = {**(site.profile or {}), "metadata_rules": rules}
    tenancy.log(db, ctx, "metadata_rule.saved", "site", site.id, rule=r["name"], schedule_days=r["schedule_days"])
    return r


def handle_metadata_rule_batch(db, job, fetcher=None, stop=None) -> str:
    """Scheduled batch: preview the saved rule and notify reviewers. New items are never applied without a human review."""
    from datetime import timedelta

    from .execution import notify_member
    from .integrations import _job_context
    from .jobs import enqueue
    from .models import Site

    site = db.get(Site, UUID(job.payload["site_id"]))
    if not site or site.tenant_id != job.tenant_id:
        return "cancelled"
    rule = next((r for r in (site.profile or {}).get("metadata_rules", []) if r["id"] == job.payload["rule_id"]), None)
    if not rule or not rule.get("schedule_days") or not rule.get("connection_id"):
        return "cancelled"
    if job.payload.get("rule_version", rule["updated_at"]) != rule["updated_at"]:
        return "cancelled"
    try:
        ctx = _job_context(db, site.tenant_id, UUID(job.payload["actor_id"]))
        ctx.require("site.manage")
        preview = preview_rule(db, ctx, site.id, UUID(rule["connection_id"]), rule)
        if preview["summary"]["change"]:
            notify_member(db, ctx, ctx.user.id, "approval_required",
                          f"Metadata rule '{rule['name']}' has {preview['summary']['change']} new item(s) to review",
                          {"site_id": str(site.id), "rule_id": rule["id"], "preview_digest": preview["preview_digest"]},
                          f"rule:{rule['id']}:{preview['preview_digest'][:16]}")
    except AppError:
        return "cancelled"
    nxt = utcnow() + timedelta(days=rule["schedule_days"])
    enqueue(db, "metadata_rule_batch", {**job.payload, "rule_version": rule["updated_at"]}, tenant_id=site.tenant_id,
            key=f"rule-batch:{rule['id']}:{rule['updated_at']}:{nxt:%Y-%m-%d}",
            run_after=nxt)
    db.commit()
    return "succeeded"


# ---------------------------------------------------------------- other platforms: read adapters, import files, PHP overrides


def platform_items(platform: str, config: dict, secret: str, http, limit: int = 250) -> list[dict]:
    """Normalised {id, url, title, description, seo_title, seo_description, variables} from a platform's read API."""
    if platform == "shopify":
        shop = config["shop"]
        if not re.fullmatch(r"[a-z0-9-]+\.myshopify\.com", shop):
            raise AppError(422, "Use the store's *.myshopify.com domain")
        query = (f"{{ products(first: {min(limit, 250)}) {{ nodes {{ id handle title vendor productType onlineStoreUrl seo {{ title description }} "
                 "variants(first: 1) { nodes { sku price } } } } }")
        data = http.request("POST", f"https://{shop}/admin/api/2025-07/graphql.json", headers={"X-Shopify-Access-Token": secret},
                            json={"query": query}).json()
        return [{"id": n["id"], "handle": n["handle"], "url": n.get("onlineStoreUrl"), "title": n["title"],
                 "seo_title": (n.get("seo") or {}).get("title") or "", "seo_description": (n.get("seo") or {}).get("description") or "",
                 "variables": {"title": n["title"], "product_name": n["title"], "brand": n.get("vendor"), "category": n.get("productType"),
                               "sku": ((n.get("variants") or {}).get("nodes") or [{}])[0].get("sku"),
                               "price": ((n.get("variants") or {}).get("nodes") or [{}])[0].get("price")}}
                for n in data.get("data", {}).get("products", {}).get("nodes", [])]
    if platform == "webflow":
        cid = config["collection_id"]
        if not re.fullmatch(r"[0-9a-f]{24}", cid):
            raise AppError(422, "Webflow collection_id is a 24-character id")
        data = http.request("GET", f"https://api.webflow.com/v2/collections/{cid}/items", headers={"Authorization": f"Bearer {secret}"},
                            params={"limit": min(limit, 100)}).json()
        sf, df = config.get("seo_title_field", "seo-title"), config.get("seo_description_field", "meta-description")
        return [{"id": i["id"], "handle": i["fieldData"].get("slug"), "title": i["fieldData"].get("name"),
                 "seo_title": i["fieldData"].get(sf) or "", "seo_description": i["fieldData"].get(df) or "",
                 "variables": {k.replace("-", "_"): v for k, v in i["fieldData"].items() if isinstance(v, str | int | float)} |
                              {"title": i["fieldData"].get("name")}} for i in data.get("items", [])]
    if platform == "prestashop":
        base = config["base_url"].rstrip("/")
        lang = int(config.get("language_id", 1))
        data = http.request("GET", f"{base}/api/products", auth=(secret, ""), params={
            "display": "[id,name,reference,price,meta_title,meta_description,link_rewrite,id_category_default,manufacturer_name]",
            "output_format": "JSON", "limit": min(limit, 500), "language": lang}).json()

        def lv(v):
            return v if isinstance(v, str) else next((x.get("value") for x in v or [] if str(x.get("id")) == str(lang)), "")
        return [{"id": p["id"], "handle": lv(p.get("link_rewrite")), "title": lv(p.get("name")), "seo_title": lv(p.get("meta_title")),
                 "seo_description": lv(p.get("meta_description")),
                 "variables": {"title": lv(p.get("name")), "product_name": lv(p.get("name")), "sku": p.get("reference"),
                               "price": p.get("price"), "brand": p.get("manufacturer_name"), "category_id": p.get("id_category_default")}}
                for p in data.get("products", [])]
    raise AppError(422, "Platform must be shopify, webflow or prestashop")


def plan_platform_metadata(items: list[dict], field: str, template: str, site_name: str, preserve: bool = True) -> list[dict]:
    if field not in ("seo_title", "seo_description"):
        raise AppError(422, "Platform exports support seo_title and seo_description")
    out = []
    for it in items:
        value, missing = render(template, {**it["variables"], "site_name": site_name}, FIELDS[field]["max"])
        current = it.get(field) or ""
        action = "skip_preserved" if preserve and current else "skip_missing_variables" if missing or not value else \
            "unchanged" if value == current else "change"
        out.append({**{k: it.get(k) for k in ("id", "handle", "url", "title")}, "field": field, "current": current, "proposed": value,
                    "missing_variables": missing, "action": action})
    return out


def export_file(platform: str, rows: list[dict]) -> tuple[str, str]:
    """Platform-native import file for the approved 'change' rows."""
    rows = [r for r in rows if r["action"] == "change"]
    buf = io.StringIO()
    if platform == "shopify":  # Shopify product CSV import updates SEO fields by Handle
        w = csv.writer(buf)
        w.writerow(["Handle", "SEO Title", "SEO Description"])
        for r in rows:
            w.writerow([r["handle"], r["proposed"] if r["field"] == "seo_title" else "", r["proposed"] if r["field"] == "seo_description" else ""])
        return buf.getvalue(), "text/csv"
    if platform == "webflow":
        w = csv.writer(buf)
        w.writerow(["Item ID", "Slug", "Field", "Value"])
        for r in rows:
            w.writerow([r["id"], r["handle"], r["field"], r["proposed"]])
        return buf.getvalue(), "text/csv"
    if platform == "prestashop":  # Catalog > Import > Products, "update existing by ID"
        w = csv.writer(buf, delimiter=";")
        w.writerow(["ID", "Meta title", "Meta description"])
        for r in rows:
            w.writerow([r["id"], r["proposed"] if r["field"] == "seo_title" else "", r["proposed"] if r["field"] == "seo_description" else ""])
        return buf.getvalue(), "text/csv"
    if platform == "custom_php":
        return php_overrides(rows), "text/x-php"
    raise AppError(422, "Unknown platform")


def php_overrides(rows: list[dict]) -> str:
    """Include file for custom PHP sites: per-path title/description overrides plus site-wide fallbacks."""
    def q(v):
        return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"
    by_path: dict[str, dict] = {}
    for r in rows:
        path = urlsplit(r.get("url") or r.get("handle") or "").path or "/"
        by_path.setdefault(path, {})["title" if r["field"] == "seo_title" else "description"] = r["proposed"]
    entries = ",\n".join(f"    {q(p)} => [" + ", ".join(f"{q(k)} => {q(v)}" for k, v in sorted(v.items())) + "]" for p, v in sorted(by_path.items()))
    return ("<?php\n// Generated by Artificia after review. Include before <head> output:\n"
            "//   require __DIR__ . '/seo-overrides.php'; echo artificia_seo_head('Default title', 'Default description');\n"
            f"$ARTIFICIA_SEO = [\n{entries}\n];\n"
            "function artificia_seo_head(string $fallback_title, string $fallback_description): string {\n"
            "    global $ARTIFICIA_SEO;\n"
            "    $path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?: '/';\n"
            "    $m = $ARTIFICIA_SEO[$path] ?? [];\n"
            "    $t = htmlspecialchars($m['title'] ?? $fallback_title, ENT_QUOTES, 'UTF-8');\n"
            "    $d = htmlspecialchars($m['description'] ?? $fallback_description, ENT_QUOTES, 'UTF-8');\n"
            "    return \"<title>$t</title>\\n<meta name=\\\"description\\\" content=\\\"$d\\\">\\n\";\n}\n")


# ---------------------------------------------------------------- URL migration: redirect mapping and verification


def plan_migration(old: list[dict], new: list[dict]) -> dict:
    """Map old URLs to new ones: exact path, then slug, then title similarity (>= 0.75). Unmatched URLs need a human decision."""
    def key(u):
        path = urlsplit(u)
        return (path.path or "/", path.query)

    def slug(u):
        return key(u)[0].rstrip("/").rsplit("/", 1)[-1]
    new_by_path = {key(n["url"]): n for n in new}
    # shortcut: skip fuzzy matching on large lists until titles have a candidate index.
    use_titles = len(old) * len(new) <= 100_000
    new_by_slug: dict[str, list] = {}
    for n in new:
        new_by_slug.setdefault(slug(n["url"]), []).append(n)
    mapping, unmatched = [], []
    for o in old:
        k = key(o["url"])
        match, method, score = new_by_path.get(k), "same_path", 1.0
        if not match and len(new_by_slug.get(slug(o["url"]), [])) == 1:
            match, method, score = new_by_slug[slug(o["url"])][0], "same_slug", 0.9
        if not match and use_titles and o.get("title"):
            best = max(new, key=lambda n: difflib.SequenceMatcher(None, o["title"].lower(), (n.get("title") or "").lower()).ratio(), default=None)
            ratio = difflib.SequenceMatcher(None, o["title"].lower(), (best.get("title") or "").lower()).ratio() if best else 0
            if best and ratio >= 0.75:
                match, method, score = best, "title_similarity", round(ratio, 2)
        if match and match["url"] == o["url"]:
            continue  # unchanged URL: no redirect needed
        (mapping if match else unmatched).append({"old": o["url"], "new": match["url"] if match else None, "method": method if match else None,
                                                  "confidence": score if match else None, "review_required": not match or score < 1})
    targets = {m["new"] for m in mapping}
    sources = {m["old"] for m in mapping}
    chains = [m for m in mapping if m["new"] in sources]
    config_rows = []
    for row in mapping:
        source = urlsplit(row["old"])
        target = row["new"]
        if (not source.query and re.fullmatch(r"/[a-zA-Z0-9_./~-]*", source.path or "/")
                and normalize_url(target) == target and re.fullmatch(r"https?://[a-zA-Z0-9_./~:%?=&+-]+", target)):
            config_rows.append((source.path or "/", target))
    return {"redirects": mapping, "unmatched": unmatched, "chains": [c["old"] for c in chains], "distinct_targets": len(targets),
            "title_matching_enabled": use_titles, "config_redirects": len(config_rows),
            "htaccess": "\n".join(f"RedirectMatch 301 ^{re.escape(path)}$ {target}" for path, target in config_rows),
            "nginx": "\n".join(f"location = {path} {{ return 301 {target}; }}" for path, target in config_rows),
            "note": "Point each old URL at its closest equivalent; avoid redirecting everything to the homepage (treated as a soft 404)."}


def verify_migration(redirects: list[dict], fetcher, new_sitemap_urls: set[str] | None = None) -> dict:
    """After launch: old URL -> single 301/308 -> new URL 200, self-canonical, indexable and in the new sitemap."""
    from . import parse

    results = []
    for m in redirects[:500]:
        r = fetcher.follow(m["old"], max_hops=5, max_bytes=2_000_000)
        hops = r.hops
        d = parse.extract(r.body, r.url, r.headers, r.charset) if r.status == 200 and r.is_html else {}
        canonicals = d.get("canonicals") or []
        checks = {"permanent_redirect": bool(hops) and hops[0]["status"] in (301, 308), "single_hop": len(hops) == 1,
                  "lands_on_target": r.url == m["new"], "target_200": r.status == 200,
                  "self_canonical": canonicals == [r.url], "indexable": bool(d) and not d.get("noindex")}
        if new_sitemap_urls is not None:
            checks["in_new_sitemap"] = r.url in new_sitemap_urls
        results.append({"old": m["old"], "expected": m["new"], "final": r.url, "status": r.status, "checks": checks, "passed": all(checks.values())})
    return {"checked": len(results), "passed": sum(r["passed"] for r in results), "results": results, "checked_at": utcnow().isoformat()}


# ---------------------------------------------------------------- routes


@router.post("/sites/{site_id}/metadata-rules/preview")
def r_preview(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    return preview_rule(db, ctx, site_id, UUID(body["connection_id"]), body["rule"], limit=int(body.get("limit", 200)))


@router.post("/sites/{site_id}/metadata-rules/apply")
def r_apply(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    return apply_rule(db, ctx, site_id, UUID(body["connection_id"]), body["rule"], body["preview_digest"], body.get("reviewed_note", ""),
                      limit=int(body.get("limit", 200)))


@router.post("/sites/{site_id}/metadata-rules")
def r_save(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    from .jobs import enqueue

    rule = save_rule(db, ctx, site_id, body["rule"], int(body.get("schedule_days", 0)), body.get("connection_id"))
    if rule["schedule_days"] and rule["connection_id"]:
        enqueue(db, "metadata_rule_batch", {"site_id": str(site_id), "rule_id": rule["id"], "actor_id": str(ctx.user.id),
                                           "rule_version": rule["updated_at"]},
                tenant_id=ctx.tenant.id, key=f"rule-batch:{rule['id']}:{rule['updated_at']}")
    db.commit()
    return rule


@router.get("/sites/{site_id}/metadata-rules")
def r_rules(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return (tenancy.get_site(db, ctx, site_id).profile or {}).get("metadata_rules", [])


@router.post("/sites/{site_id}/platform-metadata")
def r_platform(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    """Read a Shopify/Webflow/PrestaShop catalogue with a one-off key, plan metadata, and return the import file."""
    from .integrations import AdapterHTTP

    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    platform = body.get("platform")
    if platform == "custom_php":
        rows = [{"url": r["url"], "field": r["field"], "proposed": clean_text(r["value"])[:300], "action": "change"} for r in body.get("rows", [])[:2000]]
    else:
        with AdapterHTTP() as http:
            items = platform_items(platform, body.get("config", {}), str(body.get("secret", "")), http, int(body.get("limit", 250)))
        rows = plan_platform_metadata(items, body["field"], body["template"], site.name or site.domain, body.get("preserve_existing", True))
    tenancy.log(db, ctx, "platform_metadata.planned", "site", site.id, platform=platform, changes=sum(r["action"] == "change" for r in rows))
    db.commit()
    if body.get("format") == "file":
        payload, media = export_file(platform, rows)
        return Response(payload, media_type=media, headers={"Content-Disposition": f'attachment; filename="artificia-{platform}-metadata.'
                                                                                   f'{"php" if platform == "custom_php" else "csv"}"'})
    return {"platform": platform, "rows": rows, "note": "Import the downloaded file in the platform after review; keep its export as a rollback copy."}


@router.post("/sites/{site_id}/migration/plan")
def r_migration_plan(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    """old: crawled URLs of the latest run unless supplied; new: list of {url, title} (for example the new site's sitemap)."""
    from .models import CrawlRun, Page

    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    old = body.get("old")
    if not old:
        run = db.scalar(select(CrawlRun).where(CrawlRun.site_id == site.id, CrawlRun.state.in_(("completed", "partial")))
                        .order_by(CrawlRun.created_at.desc()).limit(1))
        if not run:
            raise AppError(409, "Crawl the current site first or supply the old URL list")
        old = [{"url": u, "title": (d or {}).get("title")} for u, d in db.execute(select(Page.url, Page.data).where(
            Page.run_id == run.id, Page.status_code == 200))]
    new = body.get("new") or []
    if not new or len(new) > 50_000 or len(old) > 50_000:
        raise AppError(422, "Supply 1-50,000 new URLs (and at most 50,000 old URLs)")
    plan = plan_migration(old, new)
    tenancy.log(db, ctx, "migration.planned", "site", site.id, redirects=len(plan["redirects"]), unmatched=len(plan["unmatched"]))
    db.commit()
    return plan


@router.post("/sites/{site_id}/migration/verify")
def r_migration_verify(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db),
                       fetcher=Depends(get_fetcher)):
    ctx.require("site.manage")
    tenancy.get_site(db, ctx, site_id)
    sitemap = set(body["new_sitemap_urls"]) if body.get("new_sitemap_urls") else None
    return verify_migration(body.get("redirects", []), fetcher, sitemap)
