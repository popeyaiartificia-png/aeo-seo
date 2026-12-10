"""Operator commands: python -m sve.cli <command>"""

from __future__ import annotations

import argparse
import getpass
import signal
import sys
import threading

from sqlalchemy import select


def cmd_worker(_args) -> None:
    from . import jobs, logs
    from .config import get_settings

    get_settings().validate_for_runtime()
    logs.configure()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    jobs.work(stop)


def cmd_create_user(args) -> None:
    from .auth import hash_password, validate_credentials
    from .db import SessionLocal
    from .models import User
    from .tenancy import create_tenant

    password = getpass.getpass("Password (12+ chars): ")
    email = validate_credentials(args.email, password)
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            sys.exit("user already exists")
        user = User(email=email, name=args.name, password_hash=hash_password(password), is_superadmin=args.superadmin)
        db.add(user)
        db.flush()
        if args.org:
            create_tenant(db, user, args.org, "cli")
        db.commit()
    print(f"created {email}{' (superadmin)' if args.superadmin else ''}")


def cmd_rulebook(_args) -> None:
    from .rules import RICH_RESULT_RULES_VERSION, RULESET_VERSION, catalogue

    print(f"# Audit rulebook (ruleset {RULESET_VERSION})\n")
    print("Generated from `sve/rules.py` by `python -m sve.cli rulebook`. Do not edit by hand.\n")
    print("Status `draft` = implemented and fixture-tested, awaiting SEO/AEO domain-lead sign-off.")
    print(f"Fix risk class drives the approval policy (green/amber/red). Rich-result table: `{RICH_RESULT_RULES_VERSION}`.\n")
    print("| ID | Ver | Category | Title | Severity | Confidence | Fix risk | Status |")
    print("|---|---|---|---|---|---|---|---|")
    rows = catalogue()
    for r in rows:
        print(f"| {r['id']} | {r['version']} | {r['category']} | {r['title']} | {r['severity']} | "
              f"{r['confidence']} | {r['fix_risk']} | {r['status']} |")
    for r in rows:
        print(f"\n## {r['id']} - {r['title']}\n")
        print(f"- **Recommendation:** {r['recommendation']}")
        print(f"- **Validation:** {r['validation']}")
        if r["false_positives"]:
            print(f"- **Known false positives / exclusions:** {r['false_positives']}")


def cmd_verify_audit(args) -> None:
    from .audit import verify_chain
    from .db import SessionLocal, bind_tenant

    with SessionLocal() as db:
        bind_tenant(db, args.tenant)
        print(verify_chain(db, args.tenant))


def cmd_demo_seed(args) -> None:
    from .demo import seed

    tid = seed(args.email)
    print(f"Demo workspace created: /t/{tid}")


def cmd_import_research(args) -> None:
    import json

    from .db import SessionLocal
    from .errors import AppError
    from .models import User
    from .research_import import find_site, import_research, parse_offset

    with open(args.data, encoding="utf-8") as f:
        data = json.load(f)
    meta = data.get("meta", {})
    country, language = args.country or meta.get("country", ""), args.language or meta.get("language", "")
    if not 2 <= len(country) <= 10 or not 2 <= len(language) <= 20:
        sys.exit(f"country {country!r} / language {language!r} too long or missing: pass --country US --language en")
    tz = parse_offset(args.utc_offset) if args.utc_offset else None
    if args.utc_offset and tz is None:
        sys.exit("--utc-offset must look like +05:30")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == args.email.lower()))
        if not user:
            sys.exit(f"No user {args.email}")
        try:
            ctx, site = find_site(db, user, meta.get("website", ""))
            out = import_research(db, ctx, site, data, country=country, language=language, name=args.benchmark,
                                  retention_days=args.retention_days, default_tz=tz)
        except (AppError, ValueError) as e:
            sys.exit(str(e))
    print(f"Benchmark {out['benchmark_id']}: {out['queries']} queries, {out['imported']} observations imported, "
          f"{out['not_tested']} not tested, {len(out['skipped'])} skipped")
    for test_id, why in out["skipped"]:
        print(f"  skipped {test_id}: {why}")
    print(f"View: /t/{ctx.tenant.id}/measurements?site_id={site.id}&area=visibility&benchmark_id={out['benchmark_id']}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m sve.cli")
    sub = p.add_subparsers(required=True)
    sub.add_parser("worker", help="run the job worker").set_defaults(fn=cmd_worker)
    u = sub.add_parser("create-user", help="create a user (prompts for password)")
    u.add_argument("email")
    u.add_argument("--name", default="")
    u.add_argument("--org", help="also create a workspace owned by this user")
    u.add_argument("--superadmin", action="store_true")
    u.set_defaults(fn=cmd_create_user)
    sub.add_parser("rulebook", help="print the rule catalogue as Markdown").set_defaults(fn=cmd_rulebook)
    v = sub.add_parser("verify-audit", help="verify a tenant's audit hash chain")
    v.add_argument("tenant")
    v.set_defaults(fn=cmd_verify_audit)
    d = sub.add_parser("demo-seed", help="create a clearly labelled demo workspace with sample data for an existing user")
    d.add_argument("email")
    d.set_defaults(fn=cmd_demo_seed)
    r = sub.add_parser("import-research", help="import research_data.json from the ai-citation Claude skills into a benchmark")
    r.add_argument("data")
    r.add_argument("--email", required=True, help="workspace member who owns the site matching meta.website")
    r.add_argument("--country", help="country code for queries (default: meta.country)")
    r.add_argument("--language", help="language (default: meta.language)")
    r.add_argument("--benchmark", default="", help="benchmark name (default: '<company> - AI citation research')")
    r.add_argument("--utc-offset", help="for test times without a numeric offset, e.g. '16:05 IST' -> +05:30")
    r.add_argument("--retention-days", type=int, default=30, help="keep answer text this long after observation (1-365)")
    r.set_defaults(fn=cmd_import_research)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
