"""Reproduce the acceptance inventory from the supplied PDF (requires pymupdf)."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/Artificia_AEO_SEO_GEO_Implementation_QA_Checklist.pdf"


def extract():
    items = []
    for number, page in enumerate(pymupdf.open(SOURCE), 1):
        words = page.get_text("words")
        ids = [w for w in words if w[0] < 50 and re.fullmatch(r"[A-Z]{2,5}-\d{3}", w[4])]
        for i, word in enumerate(ids):
            top = word[1] - 0.5
            bottom = ids[i + 1][1] - 0.5 if i + 1 < len(ids) else min(top + 43, 560)

            def column(left, right, words=words, top=top, bottom=bottom):
                selected = sorted((w for w in words if left <= w[0] < right and top <= w[1] < bottom),
                                  key=lambda w: (round(w[1], 1), w[0]))
                return " ".join(w[4] for w in selected)

            items.append({"id": word[4], "title": column(50, 155), "acceptance": column(155, 365),
                          "priority": column(365, 398), "gate": column(398, 482), "owner": column(482, 546),
                          "source_page": number, "status": "unverified", "implementation": [], "tests": [],
                          "remaining": "Implementation and acceptance evidence must be reviewed."})
    assert len(items) == 198, f"Expected 198 acceptance items, found {len(items)}"
    assert len({x['id'] for x in items}) == len(items)
    return {"source": SOURCE.name, "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            "version": 1, "items": items}


if __name__ == "__main__":
    path = ROOT / "docs/requirements.json"
    if path.exists():
        old = {x["id"]: x for x in json.loads(path.read_text(encoding="utf-8"))["items"]}
    else:
        old = {}
    result = extract()
    for row in result["items"]:
        for key in ("status", "implementation", "tests", "remaining"):
            if row["id"] in old:
                row[key] = old[row["id"]][key]
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Extracted {len(result['items'])} acceptance items to {path}")
