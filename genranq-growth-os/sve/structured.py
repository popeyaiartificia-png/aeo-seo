"""Bounded inline structured-data evidence. No remote contexts or vocabulary fetches.

Microdata supports nested items and itemref; RDFa extracts explicit typed subjects,
prefix/vocab declarations and property values. Full RDF dataset inference is not claimed.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin


def _text(el):
    return " ".join(" ".join(el.itertext()).split())[:4000]


def _value(el, base):
    if el.tag == "meta":
        return el.get("content", "")[:4000]
    for attr in ("content", "resource", "href", "src", "data", "datetime", "value"):
        if el.get(attr) is not None:
            value = el.get(attr)[:4000]
            return urljoin(base, value) if attr in {"resource", "href", "src", "data"} else value
    return _text(el)


def extract_inline(doc, base):
    ids = {e.get("id"): e for e in doc.xpath("//*[@id]")}
    errors = []
    budget = [20_000]

    def item(el, seen, depth=0):
        if el in seen or depth > 8 or budget[0] <= 0:
            errors.append("Cyclic or deeply nested Microdata item")
            return {"error": "cyclic_or_depth_limit"}
        seen = {*seen, el}
        result = {"types": (el.get("itemtype") or "").split(), "properties": {}}
        if el.get("itemid"):
            result["id"] = urljoin(base, el.get("itemid"))
        roots = [el]
        for ref in (el.get("itemref") or "").split()[:50]:
            if ref in ids:
                roots.append(ids[ref])
            else:
                errors.append(f"Missing Microdata itemref: {ref[:100]}")
        visited = set()

        def walk(node, root=False):
            if node in visited or len(visited) >= 2000 or budget[0] <= 0:
                return
            budget[0] -= 1
            visited.add(node)
            nested = node is not el and node.get("itemscope") is not None
            for prop in (node.get("itemprop") or "").split()[:30] if node is not el else []:
                value = item(node, seen, depth + 1) if nested else _value(node, base)
                result["properties"].setdefault(prop, []).append(value)
            if nested:
                return
            for child in node:
                if isinstance(child.tag, str):
                    walk(child)
        for root in roots:
            walk(root, True)
        return result

    microdata = [item(el, set()) for el in doc.xpath("//*[@itemscope]")[:100]]
    rdfa = []
    for el in doc.xpath("//*[@typeof]")[:100]:
        ancestors = list(el.iterancestors())[::-1] + [el]
        prefixes = {"schema": "https://schema.org/"}
        vocab = ""
        for ancestor in ancestors:
            if ancestor.get("vocab"):
                vocab = ancestor.get("vocab")
            prefixes.update(dict(re.findall(r"([\w-]+):\s+(\S+)", ancestor.get("prefix", ""))))

        def expand(value, prefixes=prefixes, vocab=vocab):
            if ":" in value:
                prefix, tail = value.split(":", 1)
                return prefixes[prefix] + tail if prefix in prefixes else value
            return vocab + value if vocab else value

        row = {"types": [expand(t) for t in el.get("typeof").split()], "properties": {}}
        if el.get("about") or el.get("resource"):
            row["id"] = urljoin(base, el.get("about") or el.get("resource"))
        for node in [el, *el.iterdescendants()]:
            if not isinstance(node.tag, str) or not node.get("property"):
                continue
            parent_subject = next((p for p in node.iterancestors() if p.get("typeof")), None)
            if node is not el and parent_subject is not el:
                continue
            for prop in node.get("property").split()[:30]:
                value = {"value": _value(node, base)}
                if node.get("datatype"):
                    value["datatype"] = expand(node.get("datatype"))
                if node.get("lang"):
                    value["language"] = node.get("lang")
                row["properties"].setdefault(expand(prop), []).append(value)
        rdfa.append(row)
    return {"microdata": microdata, "rdfa": rdfa, "inline_schema_errors": errors[:100],
            "inline_schema_method": "Explicit inline Microdata and typed RDFa properties; no remote context or RDF inference"}


def review_conflicts(data, visible_text):
    """Flag exact identity conflicts and unobserved literal claims for human review."""
    visible = "".join(c for c in visible_text.casefold() if c.isalnum())
    claims, issues = [], []
    nodes, count = list(data.get("jsonld", [])), 0
    while nodes and count < 1000:
        node = nodes.pop()
        count += 1
        if isinstance(node, list):
            nodes.extend(node)
        elif isinstance(node, dict):
            for prop, value in node.items():
                if isinstance(value, str) and prop in {"name", "telephone", "price", "description"}:
                    claims.append((node.get("@id"), prop, value, "JSON-LD"))
                if isinstance(value, dict | list):
                    nodes.append(value)
    for format_ in ("microdata", "rdfa"):
        for node in data.get(format_, []):
            for prop, values in node.get("properties", {}).items():
                name = prop.rsplit("/", 1)[-1]
                if name not in {"name", "telephone", "price", "description"}:
                    continue
                for value in values:
                    literal = value.get("value") if isinstance(value, dict) else value
                    if isinstance(literal, str):
                        claims.append((node.get("id"), name, literal, format_))
    identities = {}
    for identity, prop, value, format_ in claims[:1000]:
        normalized = "".join(c for c in value.casefold() if c.isalnum())
        if normalized and normalized not in visible:
            issues.append({"kind": "literal_not_observed", "format": format_, "property": prop, "value": value[:300],
                           "review": "Check against the visible/rendered page and approved facts; formatting or scope can explain absence"})
        if identity:
            key = identity, prop
            if key in identities and identities[key][0] != normalized:
                issues.append({"kind": "same_identity_conflict", "identity": identity, "property": prop,
                               "formats": [identities[key][1], format_], "review": "The same entity/property has differing literal values"})
            identities[key] = normalized, format_
    return {"state": "needs_review" if issues else "no_literal_conflict_observed", "issues": issues[:100],
            "method": ("Exact declared identities and normalized literals; absence of flags is not semantic validation "
                       "or rich-result eligibility")}
