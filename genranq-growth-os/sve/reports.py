"""Branded reports: white-label settings, verified custom report domain, charts in PDF, and share links.

Share links are public, password-protected, or absent (private: workspace members only). A link carries the tenant id and
a random secret; only the secret's SHA-256 is stored. Links expire and can be revoked.
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import re
import secrets
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Form, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import auth, tenancy, web
from .auth import utcnow
from .config import get_settings
from .db import bind_tenant
from .deps import api_ctx, get_db
from .errors import AppError
from .integrations_models import ReportArtifact, ReportShare
from .models import Tenant

router = APIRouter(tags=["reports"])
LOGO_MAX = 300_000
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
FONT_CANDIDATES = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
                   "C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf")

# ---------------------------------------------------------------- branding


def save_branding(db, ctx, data: dict) -> dict:
    ctx.require("site.manage")
    b = dict(ctx.tenant.branding or {})
    if "company_name" in data:
        b["company_name"] = str(data["company_name"]).strip()[:200]
    if "primary_color" in data:
        if data["primary_color"] and not _HEX.match(data["primary_color"]):
            raise AppError(422, "Primary colour must be #rrggbb")
        b["primary_color"] = data["primary_color"] or None
    if "footer" in data:
        b["footer"] = str(data["footer"]).strip()[:500]
    if "hide_platform_name" in data:
        b["hide_platform_name"] = bool(data["hide_platform_name"])
    if data.get("logo_base64"):
        raw = base64.b64decode(data["logo_base64"], validate=True)
        if len(raw) > LOGO_MAX or not (raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8\xff")):
            raise AppError(422, "Logo must be a PNG or JPEG under 300 kB")
        try:
            from PIL import Image as PILImage

            with PILImage.open(io.BytesIO(raw)) as im:
                im.load()
                too_big = im.width > 4000 or im.height > 4000
        except (OSError, SyntaxError, ValueError) as e:
            raise AppError(422, "Logo file could not be decoded") from e
        if too_big:
            raise AppError(422, "Logo must be at most 4000 x 4000 pixels")
        b["logo_base64"] = base64.b64encode(raw).decode()
    elif data.get("remove_logo"):
        b.pop("logo_base64", None)
    if "report_domain" in data:
        domain = str(data["report_domain"] or "").strip().lower()
        if domain:
            from .tools import ToolError, host_of
            try:
                domain = host_of(domain)
            except ToolError as e:
                raise AppError(422, str(e)) from e
        if domain != b.get("report_domain"):
            b.update(report_domain=domain or None, report_domain_token=secrets.token_hex(16) if domain else None,
                     report_domain_verified_at=None)
    ctx.tenant.branding = b
    tenancy.log(db, ctx, "branding.updated", "tenant", ctx.tenant.id, fields=sorted(k for k in data if k != "logo_base64"))
    db.commit()
    return public_branding(b)


def public_branding(b: dict) -> dict:
    out = {k: v for k, v in (b or {}).items() if k not in ("logo_base64",)}
    out["has_logo"] = bool((b or {}).get("logo_base64"))
    if out.get("report_domain") and not out.get("report_domain_verified_at"):
        out["dns_instructions"] = {"type": "TXT", "name": f"_artificia-report.{out['report_domain']}",
                                   "value": f"artificia-report={out['report_domain_token']}",
                                   "then": f"Point {out['report_domain']} (CNAME) at this application's host."}
    return out


def verify_report_domain(db, ctx, *, resolver=None) -> dict:
    ctx.require("site.manage")
    b = dict(ctx.tenant.branding or {})
    if not b.get("report_domain"):
        raise AppError(409, "Set a report domain first")
    expected = f"artificia-report={b['report_domain_token']}"
    if resolver is None:
        from .tools import dns_lookup
        resolver = lambda name: dns_lookup(name, "TXT")["records"]["TXT"]  # noqa: E731
    records = [r.strip('"') for r in resolver(f"_artificia-report.{b['report_domain']}")]
    if expected not in records:
        raise AppError(409, f"TXT record not found yet; expected {expected}")
    b["report_domain_verified_at"] = utcnow().isoformat()
    ctx.tenant.branding = b
    tenancy.log(db, ctx, "branding.domain_verified", "tenant", ctx.tenant.id, domain=b["report_domain"])
    db.commit()
    return public_branding(b)


def share_base(b: dict) -> str:
    if b.get("report_domain") and b.get("report_domain_verified_at"):
        return f"https://{b['report_domain']}"
    return get_settings().base_url.rstrip("/")


# ---------------------------------------------------------------- PDF with charts


def _font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for path in (os.environ.get("SVE_REPORT_FONT", ""), *FONT_CANDIDATES):
        if path and os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont("ReportSans", path))
                return "ReportSans"
            except Exception:  # noqa: S112 - try the next candidate font
                continue
    return "Helvetica"


def _bar_chart(title: str, labels: list[str], values: list[float], color, font: str, percent: bool = False):
    from reportlab.graphics.charts.barcharts import HorizontalBarChart
    from reportlab.graphics.shapes import Drawing, String

    d = Drawing(480, 40 + 22 * len(labels))
    chart = HorizontalBarChart()
    chart.x, chart.y, chart.width, chart.height = 140, 10, 320, 22 * len(labels)
    chart.data = [values]
    chart.categoryAxis.categoryNames = [lbl[:28] for lbl in labels]
    chart.categoryAxis.labels.fontName = chart.valueAxis.labels.fontName = font
    chart.valueAxis.valueMin = 0
    if percent:
        chart.valueAxis.valueMax = 100
    chart.bars[0].fillColor = color
    chart.barLabelFormat = "%.0f%%" if percent else "%.0f"
    chart.barLabels.fontName = font
    d.add(chart)
    d.add(String(0, 20 + 22 * len(labels), title, fontName=font, fontSize=10))
    return d


def render_pdf(report: dict, logo_base64: str | None = None) -> bytes:
    """Branded, charted PDF via reportlab; falls back to the dependency-free text PDF when reportlab is absent."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        from .integrations import report_pdf
        return report_pdf(report)
    from xml.sax.saxutils import escape

    branding = report.get("branding") or {}
    font = _font()
    accent = colors.HexColor(branding.get("primary_color") or "#5b3fd6")
    styles = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=styles["BodyText"], fontName=font, fontSize=9, leading=12)
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontName=font, textColor=accent)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontName=font, textColor=accent, spaceBefore=10)
    p = lambda text, st=body: Paragraph(escape(str(text)), st)  # noqa: E731
    story = []
    if logo_base64:
        try:
            img = Image(io.BytesIO(base64.b64decode(logo_base64)))
            img._restrictSize(45 * mm, 18 * mm)
            img.hAlign = "LEFT"
            story.append(img)
        except (OSError, ValueError):
            pass  # an unreadable stored logo must not block the report
    story += [p(f"{report['brand']} | Search visibility report", h1), p(f"{report['site']['domain']} · {report['period']['start']} to "
                                                                         f"{report['period']['end']}"), p(report["claims"]), Spacer(1, 6)]
    story.append(p("Measured outcomes", h2))
    for group in report["metrics"]:
        totals = {k: v for k, v in group["totals"].items() if isinstance(v, int | float)}
        story.append(Table([["Metric", "Value"]] + [[k, f"{v:,.2f}" if isinstance(v, float) else f"{v:,}"] for k, v in totals.items()],
                           style=TableStyle([("FONTNAME", (0, 0), (-1, -1), font), ("BACKGROUND", (0, 0), (-1, 0), accent),
                                             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey)])))
        counts = {k: v for k, v in totals.items() if k.endswith(("clicks", "impressions", "sessions", "keyEvents"))}
        if counts:
            story.append(_bar_chart("Volume by metric", list(counts), list(counts.values()), accent, font))
        if group.get("attribution_note"):
            story.append(p(group["attribution_note"]))
    if not report["metrics"]:
        story.append(p("External measurements unavailable for this period."))
    story.append(p("Technical audit", h2))
    th = ((report.get("technical") or {}).get("scorecard") or {}).get("technical_health", {})
    story.append(p(f"Technical health: {th.get('value')}% ({th.get('numerator')}/{th.get('denominator')} pages)" if th
                   else "No completed audit in this period."))
    story.append(p("Answer-engine visibility", h2))
    for bench in report.get("visibility", []):
        for g in bench["groups"]:
            story.append(p(f"{g['platform']} · {g['model_version']} · {g['country']}-{g['language']}: {g['successful']} answers, "
                           f"query coverage {g['query_coverage']['observed']}/{g['query_coverage']['expected']}"))
            names = list(g["brands"])
            rates = [round(100 * (g["brands"][n]["mention_rate"] or 0), 1) for n in names]
            if names:
                story.append(_bar_chart("Mention rate by brand (%)", names, rates, accent, font, percent=True))
            for src in g.get("citation_sources", [])[:5]:
                story.append(p(f"Cited source: {src['domain']} ({src['answers_citing']}) · {src['owner']}"))
        for line in bench.get("limitations", [])[:3]:
            story.append(p(line))
    story.append(p("Next actions", h2))
    for a in report["next_actions"]:
        story.append(p(f"{a['priority']} · {a['title']}: {a['recommendation']}"))
    story += [p("Methodology", h2), p(report["attribution"])]
    footer = branding.get("footer") or ("" if branding.get("hide_platform_name") else "Prepared with Artificia")

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(accent)
        canvas.rect(0, A4[1] - 8, A4[0], 8, stroke=0, fill=1)
        canvas.setFont(font, 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(18 * mm, 10 * mm, footer[:120])
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, title=f"{report['brand']} search visibility report", author=report["brand"],
                      leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm).build(
        story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


# ---------------------------------------------------------------- share links


def create_share(db, ctx, artifact_id, *, password: str = "", expires_days: int = 30) -> dict:
    ctx.require("site.manage")
    art = db.scalar(select(ReportArtifact).where(ReportArtifact.id == artifact_id, ReportArtifact.tenant_id == ctx.tenant.id))
    if art is None:
        raise AppError(404, "Report not found")
    if not 1 <= expires_days <= 365:
        raise AppError(422, "Links expire after 1-365 days")
    if password and len(password) < 8:
        raise AppError(422, "Share passwords need at least 8 characters")
    secret = secrets.token_urlsafe(24)
    row = ReportShare(tenant_id=ctx.tenant.id, artifact_id=art.id, token_hash=hashlib.sha256(secret.encode()).hexdigest(),
                      password_hash=auth.hash_password(password) if password else None, expires_at=utcnow() + timedelta(days=expires_days),
                      created_by=ctx.user.id, views=0)
    db.add(row)
    db.flush()
    tenancy.log(db, ctx, "report.shared", "report_artifact", art.id, share_id=str(row.id), password=bool(password), days=expires_days)
    db.commit()
    return {"id": str(row.id), "url": f"{share_base(ctx.tenant.branding or {})}/r/{ctx.tenant.id}/{secret}",
            "password_protected": bool(password), "expires_at": row.expires_at.isoformat()}


def revoke_share(db, ctx, share_id) -> None:
    ctx.require("site.manage")
    row = db.scalar(select(ReportShare).where(ReportShare.id == share_id, ReportShare.tenant_id == ctx.tenant.id))
    if row is None:
        raise AppError(404, "Share link not found")
    row.revoked_at = utcnow()
    tenancy.log(db, ctx, "report.share_revoked", "report_share", row.id)
    db.commit()


def _open_share(db, tenant_id: UUID, secret: str) -> tuple[ReportShare, ReportArtifact, Tenant]:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise AppError(404, "Report not found")
    bind_tenant(db, tenant_id)
    row = db.scalar(select(ReportShare).where(ReportShare.tenant_id == tenant_id,
                                              ReportShare.token_hash == hashlib.sha256(secret.encode()).hexdigest()))
    if row is None or row.revoked_at or (row.expires_at and row.expires_at <= utcnow()):
        raise AppError(404, "This report link is invalid, expired or revoked")
    return row, db.get(ReportArtifact, row.artifact_id), tenant


def _deliver(db, row, art, tenant, request, fmt):
    row.views += 1
    row.last_viewed_at = utcnow()
    db.commit()
    report = art.payload
    if fmt == "pdf":
        return Response(render_pdf(report, (tenant.branding or {}).get("logo_base64")), media_type="application/pdf",
                        headers={"Content-Disposition": 'inline; filename="report.pdf"', "Cache-Control": "no-store"})
    resp = web.render(request, "shared_report.html", report=report, branding=public_branding(tenant.branding or {}), locked=False)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


@router.get("/r/{tenant_id}/{secret}", include_in_schema=False)
def shared_report(request: Request, tenant_id: UUID, secret: str, format: str = "html", db: Session = Depends(get_db)):
    row, art, tenant = _open_share(db, tenant_id, secret)
    if row.password_hash:
        resp = web._pre_csrf_page(request, "shared_report.html", locked=True, branding=public_branding(tenant.branding or {}))
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
        return resp
    return _deliver(db, row, art, tenant, request, format)


@router.post("/r/{tenant_id}/{secret}", include_in_schema=False)
def shared_report_unlock(request: Request, tenant_id: UUID, secret: str, password: str = Form(max_length=256), csrf: str = Form(""),
                         format: str = Form("html"), db: Session = Depends(get_db)):
    web._check_pre_csrf(request, csrf)
    row, art, tenant = _open_share(db, tenant_id, secret)
    if not row.password_hash or not auth.verify_password(password, row.password_hash):
        raise AppError(403, "Incorrect password")
    return _deliver(db, row, art, tenant, request, format)


@router.get("/api/v1/t/{tenant_id}/branding")
def branding_get(ctx: tenancy.Ctx = Depends(api_ctx)):
    return public_branding(ctx.tenant.branding or {})


@router.put("/api/v1/t/{tenant_id}/branding")
def branding_put(body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return save_branding(db, ctx, body)


@router.post("/api/v1/t/{tenant_id}/branding/verify-domain")
def branding_verify(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return verify_report_domain(db, ctx)


@router.post("/api/v1/t/{tenant_id}/report-artifacts/{artifact_id}/shares", status_code=201)
def share_create(artifact_id: UUID, body: dict = Body(default={}), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return create_share(db, ctx, artifact_id, password=str(body.get("password", "")), expires_days=int(body.get("expires_days", 30)))


@router.get("/api/v1/t/{tenant_id}/report-artifacts/{artifact_id}/shares")
def share_list(artifact_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("view")
    rows = db.scalars(select(ReportShare).where(ReportShare.tenant_id == ctx.tenant.id, ReportShare.artifact_id == artifact_id))
    return [{"id": str(r.id), "password_protected": bool(r.password_hash), "expires_at": r.expires_at, "revoked_at": r.revoked_at,
             "views": r.views, "last_viewed_at": r.last_viewed_at} for r in rows]


@router.delete("/api/v1/t/{tenant_id}/report-shares/{share_id}", status_code=204)
def share_revoke(share_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    revoke_share(db, ctx, share_id)
    return Response(status_code=204)
