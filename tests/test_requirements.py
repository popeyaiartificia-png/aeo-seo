"""Traceability validates evidence references; it must never invent release acceptance."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_requirements.py"
spec = importlib.util.spec_from_file_location("check_requirements", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


@pytest.mark.parametrize("reference,test", [
    ("../outside.md", False),
    ("sve/parse.py:nonexistent_function", False),
    ("sve/parse.py:extract", True),
    ("tests/test_requirements.py:SCRIPT", True),
    ("tests/test_requirements.py", True),
])
def test_invalid_reference_cannot_count_as_coverage(reference, test):
    with pytest.raises(ValueError):
        checker.validate_reference(reference, test=test)


def test_source_inventory_rejects_tampering_and_missing_gates():
    inventory = checker.load_json(checker.INVENTORY)
    assert checker.validate_inventory(inventory) == []
    changed = copy.deepcopy(inventory)
    changed["architecture"][0]["source_text"] += " altered"
    changed["acceptance_gates"].pop()
    errors = checker.validate_inventory(changed)
    assert any("altered preserved source text" in e for e in errors)
    assert any("exactly AT-01..15 and REL-01..10" in e for e in errors)


def test_manifest_rejects_missing_unknown_and_duplicate_ids(monkeypatch):
    registry = checker.load_json(checker.REGISTRY)
    core = checker.load_json(checker.MANIFESTS[0])
    changed = copy.deepcopy(core)
    missing_id = changed["items"].pop()["id"]
    changed["items"].append(dict(changed["items"][0]))
    changed["items"].append({**changed["items"][0], "id": "INVALID-001"})
    load = checker.load_json
    monkeypatch.setattr(checker, "load_json", lambda p: changed if p == checker.MANIFESTS[0] else load(p))
    _, errors = checker.merge_registry(registry)
    assert any("duplicate coverage" in e for e in errors)
    assert any("unknown requirement INVALID-001" in e for e in errors)
    assert any("Unmapped" in e and missing_id in e for e in errors)


def test_release_requires_explicit_owner_evidence():
    registry = checker.load_json(checker.REGISTRY)
    inventory = checker.load_json(checker.INVENTORY)
    errors = checker.validate_release(registry, inventory, {}, "current-build")
    assert any("not explicitly approved" in e for e in errors)
    assert any("246" in e and "Missing explicit owner evidence" in e for e in errors)
    assert any("QA, security and operations approvals" in e for e in errors)
    assert any("Passing hashed JUnit evidence is required" in e for e in errors)


@pytest.mark.parametrize("approvals", [[], {"reviewers": [None]}, {"items": "approved"}, {"items": [{"id": []}]}])
def test_malformed_approval_structure_fails_closed(approvals):
    errors = checker.validate_release(checker.load_json(checker.REGISTRY), checker.load_json(checker.INVENTORY),
                                      approvals, "current-build")
    assert errors


@pytest.mark.parametrize("xml", [
    '<testsuites><testsuite failures="1"><testcase name="failed"><failure>Regression</failure></testcase></testsuite></testsuites>',
    '<testsuites><testsuite tests="0"/></testsuites>',
    '<testsuites><testsuite><testcase name="not_run"><skipped/></testcase></testsuite></testsuites>',
    '<!DOCTYPE suite [<!ENTITY x SYSTEM "file:///etc/passwd">]><testsuites>&x;</testsuites>',
])
def test_release_rejects_failed_or_empty_junit(tmp_path, monkeypatch, xml):
    registry = checker.load_json(checker.REGISTRY)
    inventory = checker.load_json(checker.INVENTORY)
    evidence = tmp_path / "result.xml"
    evidence.write_text(xml, encoding="utf-8")
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    approvals = {"test_results": {"path": "result.xml", "sha256": checker.digest(evidence.read_bytes())}}
    errors = checker.validate_release(registry, inventory, approvals, "current-build")
    assert any("JUnit" in e or "test evidence" in e for e in errors)


def test_evidence_hashes_and_review_dates_are_required(tmp_path, monkeypatch):
    artifact = tmp_path / "evidence.txt"
    artifact.write_text("An actual review artifact would be supplied by its owner.", encoding="utf-8")
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="hash missing or changed"):
        checker.evidence_file({"path": "evidence.txt", "sha256": "stale"})
    assert not checker._approved_date("2999-01-01T00:00:00Z")
    assert not checker._approved_date("2026-01-01T00:00:00")


def test_refresh_generates_matching_packaged_registry_and_detects_stale_copy(tmp_path, monkeypatch, capsys):
    """Exercise actual refresh/default flow with a disposable miniature file tree."""
    source = tmp_path / "docs" / "source.pdf"
    source.parent.mkdir()
    source.write_bytes(b"fixture-only source")
    registry = {
        "source": "source.pdf", "source_sha256": checker.digest(source.read_bytes()),
        "items": [{"id": f"FIX-{n:03}", "title": "Fixture", "acceptance": "Fixture contract", "priority": "P0",
                   "gate": "Automated", "owner": "QA", "source_page": 1, "status": "implemented_local"}
                  for n in range(1, 199)],
    }
    registry["source_fields_sha256"] = checker.source_digest(registry["items"])
    (tmp_path / checker.REGISTRY).write_text(json.dumps(registry), encoding="utf-8")
    (tmp_path / checker.INVENTORY).write_text(json.dumps({"architecture": [], "acceptance_gates": []}), encoding="utf-8")
    monkeypatch.setattr(checker, "ROOT", tmp_path)
    monkeypatch.setattr(checker, "EXPECTED_IDS", {row["id"] for row in registry["items"]})
    monkeypatch.setattr(checker, "merge_registry", lambda r: (r, []))
    monkeypatch.setattr(checker, "validate_inventory", lambda _: [])
    monkeypatch.setattr(checker, "traceability_digest", lambda *_: "fixture-digest")
    assert checker.main(["--refresh"]) == 0
    packaged = tmp_path / checker.PACKAGE_REGISTRY
    assert json.loads(packaged.read_text()) == registry
    packaged.write_text("{}", encoding="utf-8")
    assert checker.main([]) == 1
    assert "Packaged requirements differ" in capsys.readouterr().out
    packaged.write_text(json.dumps(registry), encoding="utf-8")
    registry["items"][0]["acceptance"] = "Silently changed acceptance"
    (tmp_path / checker.REGISTRY).write_text(json.dumps(registry), encoding="utf-8")
    assert checker.main(["--refresh"]) == 1
    assert "Original source acceptance/title/owner/priority/page fields changed" in capsys.readouterr().out
    source.write_bytes(b"Changed source PDF")
    assert checker.main(["--refresh"]) == 1
    assert "Checklist source PDF hash changed" in capsys.readouterr().out
