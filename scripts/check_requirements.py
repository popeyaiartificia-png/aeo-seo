"""Validate local traceability; explicit --release additionally validates owner evidence.

Uses only the standard library. It neither runs tests nor manufactures acceptance.
--refresh updates the central checklist from the four owned coverage manifests.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = "docs/requirements.json"
PACKAGE_REGISTRY = "sve/data/requirements.json"
INVENTORY = "docs/release-gates.json"
MANIFESTS = tuple(f"docs/{name}-coverage.json" for name in ("core", "execution", "integrations", "intelligence"))
STATUSES = {"implemented_local", "partial", "human_review", "live_gate"}
STAGES = {"MVP", "Phase 2", "later"}
GROUP_COUNTS = {"GOV": 8, "PLT": 8, "CRL": 12, "SEO": 17, "KW": 9, "CNT": 13, "AEO": 14,
                "LOC": 8, "SCH": 6, "EXE": 13, "DAS": 11, "LED": 8, "GAM": 6, "AI": 14, "INT": 7,
                "SEC": 11, "TST": 14, "OPS": 7, "BIZ": 6, "DOC": 6}
EXPECTED_IDS = {f"{prefix}-{number:03}" for prefix, count in GROUP_COUNTS.items() for number in range(1, count + 1)}
SOURCE_FIELDS = ("id", "title", "acceptance", "priority", "gate", "owner", "source_page")
REVIEW_ROLES = {"product", "engineering", "domain", "qa", "security", "operations"}


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def encoded(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def local_file(reference: str) -> Path:
    if not isinstance(reference, str) or not reference or "\\" in reference or ":" in reference:
        raise ValueError(f"Use a repository-relative file path: {reference!r}")
    path = (ROOT / reference).resolve()
    if not path.is_relative_to(ROOT) or Path(reference).is_absolute():
        raise ValueError(f"Reference escapes the repository: {reference}")
    if not path.is_file():
        raise ValueError(f"Missing referenced file: {reference}")
    return path


def load_json(reference: str):
    value = json.loads(local_file(reference).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {reference}")
    return value


@cache
def python_symbols(path: str) -> dict[str, str]:
    tree = ast.parse(local_file(path).read_text(encoding="utf-8-sig"), filename=path)
    names = {}

    def assigned(node):
        if isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, (ast.Tuple, ast.List)):
            for child in node.elts:
                yield from assigned(child)

    def visit(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + node.name
                names[name] = "class" if isinstance(node, ast.ClassDef) else "function"
                visit(node.body, name + ".")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    for name in assigned(target):
                        names[prefix + name] = "value"
    visit(tree.body)
    return names


def validate_reference(reference: str, *, test=False) -> str:
    if not isinstance(reference, str):
        raise ValueError("Coverage references must be file:symbol strings")
    path, separator, symbol = reference.partition(":")
    file = local_file(path)
    if separator:
        if file.suffix != ".py" or not symbol or symbol not in python_symbols(path):
            raise ValueError(f"Missing Python symbol: {reference}")
    if test:
        if not path.startswith("tests/") or not separator or python_symbols(path).get(symbol) != "function":
            raise ValueError(f"Test reference must identify an actual test function: {reference}")
        if not symbol.rsplit(".", 1)[-1].startswith("test_"):
            raise ValueError(f"Not a pytest test function: {reference}")
    return path


CATALOG = "docs/catalog-coverage.json"
CATALOG_STATUSES = {"working", "partial", "missing", "awaiting_external"}


def validate_catalog(doc: dict) -> list[str]:
    """Service-catalog checklist: every bullet has a known status, real implementation symbols and real test functions;
    anything not fully working must say why in its note."""
    errors = []
    for row in doc.get("items", []):
        label = f"catalog '{row.get('item', '?')[:50]}'"
        if row.get("status") not in CATALOG_STATUSES:
            errors.append(f"{label}: unknown status")
        if row.get("status") != "working" and len((row.get("note") or "").strip()) < 10:
            errors.append(f"{label}: explain what is partial, missing or awaited")
        for ref in row.get("implementation", []):
            try:
                validate_reference(ref)
            except (ValueError, OSError) as exc:
                errors.append(f"{label}: {exc}")
        for ref in row.get("tests", []):
            try:
                validate_reference(ref, test=True)
            except (ValueError, OSError) as exc:
                errors.append(f"{label}: {exc}")
    if len(doc.get("items", [])) < 150:
        errors.append("Catalog checklist must list every catalog bullet")
    return errors


def validate_row(row: dict, *, tests_required=True) -> list[str]:
    errors = []
    id_ = row.get("id", "unknown")
    if row.get("status") not in STATUSES:
        errors.append(f"{id_}: unsupported/missing status {row.get('status')!r}")
    if not isinstance(row.get("remaining"), str) or len(row["remaining"].strip()) < 10:
        errors.append(f"{id_}: document honest remaining acceptance or limits")
    for field, is_test in (("implementation", False), ("tests", True)):
        refs = row.get(field, [])
        if not isinstance(refs, list) or (not refs and (tests_required or not is_test)):
            errors.append(f"{id_}: missing {field} references")
            continue
        for reference in refs:
            try:
                validate_reference(reference, test=is_test)
            except (ValueError, SyntaxError, TypeError) as exc:
                errors.append(f"{id_}: {exc}")
    return errors


def source_digest(items: list[dict]) -> str:
    return digest(encoded([{field: item[field] for field in SOURCE_FIELDS} for item in items]))


def merge_registry(registry: dict) -> tuple[dict, list[str]]:
    errors, mappings, manifest_hashes = [], {}, {}
    for path in MANIFESTS:
        manifest = load_json(path)
        manifest_hashes[path] = digest(local_file(path).read_bytes())
        for row in manifest.get("items", []):
            id_ = row.get("id")
            if id_ not in EXPECTED_IDS:
                errors.append(f"{path}: unknown requirement {id_}")
            elif id_ in mappings:
                errors.append(f"{path}: duplicate coverage for {id_}")
            else:
                errors.extend(validate_row(row))
                mappings[id_] = (row, path)
    if missing := EXPECTED_IDS - mappings.keys():
        errors.append("Unmapped requirements: " + ", ".join(sorted(missing)))
    merged = []
    for source in registry["items"]:
        row = dict(source)
        if source["id"] in mappings:
            mapping, path = mappings[source["id"]]
            for field in ("status", "implementation", "tests", "remaining"):
                row[field] = mapping[field]
            row["coverage_manifest"] = path
            # Phases label the local product surface; they do not imply signed release acceptance.
            default_stage = "MVP" if source["id"].split("-")[0] in {"GOV", "PLT", "CRL", "SEO", "SEC", "TST", "OPS", "DOC"} else "Phase 2"
            row["release_stage"] = mapping.get("release_stage", default_stage)
            if row["release_stage"] not in STAGES:
                errors.append(f"{row['id']}: release_stage must be MVP, Phase 2 or later")
            row["work_item"] = row["id"]
        merged.append(row)
    return {**registry, "items": merged, "source_fields_sha256": source_digest(registry["items"]),
            "coverage_manifests": manifest_hashes,
            "status_note": ("Local implementation and traceability are separate from human, provider, "
                            "pilot and production acceptance.")}, errors


def validate_inventory(inventory: dict) -> list[str]:
    errors = []
    expected_sources = {"docs/Artificia_AEO_SEO_GEO_Implementation_QA_Checklist.pdf",
                        "docs/Artificia_AEO_SEO_GEO_Automation_System_Architecture_and_Roadmap.pdf"}
    if {s.get("path") for s in inventory.get("sources", [])} != expected_sources:
        errors.append("Both original source PDFs must be present in the acceptance inventory")
    for source in inventory.get("sources", []):
        path = local_file(source["path"])
        if digest(path.read_bytes()) != source["sha256"]:
            errors.append(f"Source PDF hash changed: {source['path']}")
    front = inventory.get("front_matter", {})
    if (front.get("source_pages") != [1, 2, 3, 4] or not front.get("source_text")
            or digest(front["source_text"].encode()) != front.get("source_text_sha256")):
        errors.append("Roadmap front matter and definitions must retain their source text, pages and hash")
    expected_sections = {f"ARCH-{n:02}" for n in range(1, 18)} | {f"APP-{c}" for c in "ABCDEF"}
    sections = inventory.get("architecture", [])
    if {r.get("id") for r in sections} != expected_sections or len(sections) != 23:
        errors.append("Architecture inventory must contain exactly ARCH-01..17 and APP-A..F")
    gates = inventory.get("acceptance_gates", [])
    expected_gates = {f"AT-{n:02}" for n in range(1, 16)} | {f"REL-{n:02}" for n in range(1, 11)}
    if {r.get("id") for r in gates} != expected_gates or len(gates) != 25:
        errors.append("Acceptance inventory must contain exactly AT-01..15 and REL-01..10")
    for row in [*sections, *gates]:
        errors.extend(validate_row(row))
        if row.get("source") not in expected_sources:
            errors.append(f"{row['id']}: unsupported source document")
        if not row.get("related_requirements") or not set(row["related_requirements"]) <= EXPECTED_IDS:
            errors.append(f"{row['id']}: invalid/missing linked checklist requirements")
        if not row.get("source_text") or digest(row["source_text"].encode()) != row.get("source_text_sha256"):
            errors.append(f"{row['id']}: missing or altered preserved source text")
        if not row.get("source_pages") or any(not isinstance(p, int) or p < 1 for p in row["source_pages"]):
            errors.append(f"{row['id']}: missing source page references")
    return errors


def traceability_digest(registry: dict, inventory: dict) -> str:
    paths = set(MANIFESTS) | {REGISTRY, PACKAGE_REGISTRY, INVENTORY, "scripts/check_requirements.py"}
    for row in [*registry["items"], *inventory["architecture"], *inventory["acceptance_gates"]]:
        paths.update(ref.partition(":")[0] for ref in [*row["implementation"], *row["tests"]])
    return digest(encoded({path: digest(local_file(path).read_bytes()) for path in sorted(paths)}))


def _approved_date(value) -> bool:
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return date.tzinfo is not None and date <= datetime.now(UTC) + timedelta(minutes=5)
    except (AttributeError, TypeError, ValueError):
        return False


def evidence_file(value: dict) -> Path:
    path = local_file(value["path"])
    if value.get("sha256") != digest(path.read_bytes()):
        raise ValueError(f"Evidence hash missing or changed: {value.get('path')}")
    return path


def validate_release(registry: dict, inventory: dict, approvals: dict, current_digest: str) -> list[str]:
    errors = []
    if not isinstance(approvals, dict):
        return ["Release approvals must be a JSON object"]
    for key in ("reviewers", "items"):
        rows = approvals.get(key, [])
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            return [f"Release {key} must be an array of objects"]
    def text_value(value, minimum=1):
        return isinstance(value, str) and len(value.strip()) >= minimum
    if approvals.get("decision") != "approved":
        errors.append("Release decision is not explicitly approved")
    if approvals.get("scope") not in {"read_only_audit", "approval_gated_execution", "limited_autonomous_execution"}:
        errors.append("Release requires an explicit supported operating scope")
    if not text_value(approvals.get("release_version")) or approvals.get("traceability_digest") != current_digest:
        errors.append("Release version is missing or approvals do not match the current source/code/test/document digest")
    if approvals.get("open_critical_findings") != []:
        errors.append("Release must explicitly record no open critical findings")
    reviewers = approvals.get("reviewers", [])
    if {r.get("role") for r in reviewers} != REVIEW_ROLES or len(reviewers) != len(REVIEW_ROLES):
        errors.append("Named product, engineering, domain, QA, security and operations approvals are all required")
    for row in reviewers:
        if not text_value(row.get("name")) or row.get("decision") != "approved" or not _approved_date(row.get("approved_at")):
            errors.append(f"Invalid explicit reviewer approval: {row.get('role')}")
    expected = EXPECTED_IDS | {r["id"] for r in inventory["architecture"] + inventory["acceptance_gates"]}
    records = approvals.get("items", [])
    if any(not isinstance(row.get("id"), str) for row in records):
        return [*errors, "Release item IDs must be strings"]
    counts = Counter(row.get("id") for row in records)
    missing = expected - counts.keys()
    if missing:
        errors.append(f"Missing explicit owner evidence for {len(missing)} requirement/architecture/gate items")
    if counts.keys() - expected or any(count != 1 for count in counts.values()):
        errors.append("Approval records contain unknown or duplicate IDs")
    for row in records:
        if (row.get("decision") != "approved" or not text_value(row.get("owner"))
                or row.get("owner_role") not in REVIEW_ROLES or not _approved_date(row.get("approved_at"))
                or not text_value(row.get("rationale"), 20) or not row.get("evidence")
                or not isinstance(row.get("evidence"), list)):
            errors.append(f"{row.get('id')}: explicit named owner, rationale, date and approved evidence are required")
            continue
        for evidence in row["evidence"]:
            try:
                evidence_file(evidence)
            except (KeyError, TypeError, ValueError) as exc:
                errors.append(f"{row.get('id')}: {exc}")
    try:
        result = evidence_file(approvals["test_results"])
        xml = result.read_bytes()
        if len(xml) > 20_000_000 or b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
            raise ValueError("Unsupported JUnit size or XML entity declarations")
        suites = ET.fromstring(xml)  # noqa: S314 - bounded, DTD/entity-free local evidence
        cases = list(suites.iter("testcase"))
        if not cases or any(list(case.iter("failure")) or list(case.iter("error")) for case in cases):
            errors.append("Release test evidence has no testcases or contains failures/errors")
        if cases and all(list(case.iter("skipped")) for case in cases):
            errors.append("Release JUnit evidence contains only skipped tests")
        if any(int(node.get(field, "0")) > 0 for node in suites.iter("testsuite") for field in ("failures", "errors")):
            errors.append("Release JUnit suite reports test failures/errors")
    except (KeyError, ValueError, TypeError, ET.ParseError) as exc:
        errors.append(f"Passing hashed JUnit evidence is required: {exc}")
    return errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Merge owned manifests into the exact 198-item source inventory")
    parser.add_argument("--release", action="store_true", help="Additionally require explicit approved owner evidence; never inferred")
    parser.add_argument("--approvals", default="docs/release-approvals.json", help="Repository-relative external owner approval file")
    parser.add_argument("--output", help="Optional repository-relative JSON validation report")
    args = parser.parse_args(argv)
    errors = []
    try:
        registry = load_json(REGISTRY)
        ids = [row["id"] for row in registry["items"]]
        if set(ids) != EXPECTED_IDS or len(ids) != 198:
            errors.append("Checklist must preserve exactly the source's 198 unique requirement IDs")
        if digest(local_file("docs/" + registry["source"]).read_bytes()) != registry["source_sha256"]:
            errors.append("Checklist source PDF hash changed")
        if registry.get("source_fields_sha256", source_digest(registry["items"])) != source_digest(registry["items"]):
            errors.append("Original source acceptance/title/owner/priority/page fields changed; re-extract and review explicitly")
        for row in registry["items"]:
            if any(not row.get(field) for field in SOURCE_FIELDS):
                errors.append(f"{row['id']}: a source field is missing")
        merged, merge_errors = merge_registry(registry)
        errors.extend(merge_errors)
        inventory = load_json(INVENTORY)
        errors.extend(validate_inventory(inventory))
        catalog = load_json(CATALOG)
        errors.extend(validate_catalog(catalog))
        if args.refresh and not errors:
            encoded_registry = json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
            (ROOT / REGISTRY).write_text(encoded_registry, encoding="utf-8")
            packaged = ROOT / PACKAGE_REGISTRY
            packaged.parent.mkdir(parents=True, exist_ok=True)
            packaged.write_text(encoded_registry, encoding="utf-8")
            registry = merged
        elif not args.refresh and merged != registry:
            errors.append("Central register is stale; review manifests then run --refresh")
        if not errors and load_json(PACKAGE_REGISTRY) != registry:
            errors.append("Packaged requirements differ from the central register; run --refresh")
        current_digest = traceability_digest(registry, inventory) if not errors else None
        if args.release and not errors:
            try:
                errors.extend(validate_release(registry, inventory, load_json(args.approvals), current_digest))
            except (ValueError, OSError) as exc:
                errors.append(f"No release approval can be inferred: {exc}")
        report = {"mode": "release" if args.release else "local_traceability", "passed": not errors,
                  "requirement_count": len(ids), "architecture_sections_and_appendices": len(inventory["architecture"]),
                  "acceptance_gates": len(inventory["acceptance_gates"]),
                  "statuses": dict(sorted(Counter(r["status"] for r in registry["items"]).items())),
                  "catalog_items": len(catalog["items"]),
                  "catalog_statuses": dict(sorted(Counter(r["status"] for r in catalog["items"]).items())),
                  "traceability_digest": current_digest, "errors": errors,
                  "note": ("Reference validity is not test execution, semantic correctness or production approval. "
                           "Human identity/authenticity requires independent review.")}
    except (KeyError, ValueError, TypeError, OSError) as exc:
        report = {"mode": "release" if args.release else "local_traceability", "passed": False, "errors": [str(exc)]}
    if args.output:
        destination = (ROOT / args.output).resolve()
        if not destination.is_relative_to(ROOT) or Path(args.output).is_absolute():
            parser.error("Report path must remain in the repository")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
