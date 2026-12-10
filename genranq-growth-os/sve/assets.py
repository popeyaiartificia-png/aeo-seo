"""Optional bounded image-transfer evidence; shared cap and politeness supplied by crawler."""
from __future__ import annotations

from .net import normalize_url

MAX_IMAGE_BYTES = 2_000_000
LARGE_IMAGE_GUIDANCE = 250_000


def inspect_images(data, fetcher, *, cache, allowed, robots, token, remaining, sleep, delay):
    used = 0
    for image in data.get("images", []):
        url = normalize_url(image.get("src", ""))
        diagnostics = []
        if image.get("alt") is None and not image.get("decorative"):
            diagnostics.append("Informative-image alt text needs review")
        if not image.get("has_dims"):
            diagnostics.append("Explicit width/height absent; verify layout stability")
        if image.get("filename_review"):
            diagnostics.append("Generic numbered filename; review descriptive naming")
        image["diagnostics"] = diagnostics
        if url in cache:
            image["transfer"] = cache[url]
            continue
        if not url or not allowed(url) or not robots.can_fetch(token, url):
            image["transfer"] = {"state": "not_sampled", "reason": "outside permitted host/path or robots policy"}
            continue
        if used >= remaining:
            image["transfer"] = {"state": "not_sampled", "reason": "image sample budget reached"}
            continue
        sleep(delay)
        result = fetcher.get(url, max_bytes=MAX_IMAGE_BYTES)
        used += 1
        measured = not result.error and result.status == 200 and result.content_type.startswith("image/")
        evidence = {"state": "measured" if measured else "unavailable", "status": result.status,
                    "content_type": result.content_type, "error": result.error,
                    "bytes_observed": len(result.body) if measured else None, "truncated": result.truncated,
                    "large_transfer_guidance": bool(measured and len(result.body) > LARGE_IMAGE_GUIDANCE),
                    "method": "Bounded GET; decoded bytes are a lower bound when truncated; 250kB is guidance, not a ranking rule"}
        image["transfer"] = cache[url] = evidence
    return used
