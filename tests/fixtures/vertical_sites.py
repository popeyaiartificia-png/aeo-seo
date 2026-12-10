"""Synthetic local, ecommerce and large-site gold fixtures; no real businesses.

These extend technical-rule acceptance, not niche-specific semantic judgement.
Expected findings are authored independently of the crawler output.
"""
from __future__ import annotations

import json

from .sites import SECURE_HEADERS, html, sitemap, text, words


def _page(origin, path, title, *, links=(), schema=None, **kwargs):
    navigation = "".join(f'<a href="{link}">{label}</a> ' for link, label in links)
    body = f'<nav>{navigation}</nav><main><h1>{title}</h1><p>{words(origin + path, 180)}</p></main>'
    head = f'<script type="application/ld+json">{json.dumps(schema)}</script>' if schema else ""
    return html(title, body, canonical=origin + path, head=head, headers=SECURE_HEADERS if path == "/" else None, **kwargs)


def _llms(origin):
    return text(f"# Synthetic fixture\n\n> Search visibility fixture.\n\n## Main pages\n- [Home]({origin}/): Overview\n")


def local_site():
    origin = "https://local-gold.test"
    links = [("/", "Home"), ("/north/", "North location"), ("/south/", "South location")]
    good = {"@context": "https://schema.org", "@type": "LocalBusiness", "name": "Synthetic North workshop",
            "address": {"@type": "PostalAddress", "streetAddress": "1 Fixture Road", "addressLocality": "Example City"}}
    bad = {"@context": "https://schema.org", "@type": "LocalBusiness", "name": "Synthetic South workshop"}
    return {
        "/robots.txt": text(f"User-agent: *\nAllow: /\nSitemap: {origin}/sitemap.xml\n"),
        "/llms.txt": _llms(origin),
        "/sitemap.xml": sitemap(origin, [p for p, _ in links]),
        "/": _page(origin, "/", "Synthetic workshop service locations", links=links),
        "/north/": _page(origin, "/north/", "Synthetic North workshop location", links=links, schema=good),
        "/south/": _page(origin, "/south/", "Synthetic South workshop location", links=links, schema=bad),
    }


LOCAL_EXPECTED = [("SD-002", "/south/")]


def ecommerce_site():
    origin = "https://shop-gold.test"
    links = [("/", "Catalogue"), ("/item/", "Fixture item"), ("/variant/", "Fixture colour variant"),
             ("/incomplete/", "Incomplete product"), ("/cart/", "Cart")]
    good = {"@context": "https://schema.org", "@type": "Product", "name": "Synthetic test item",
            "offers": {"@type": "Offer", "price": "29.00", "priceCurrency": "USD", "availability": "https://schema.org/InStock"}}
    bad = {"@context": "https://schema.org", "@type": "Product", "name": "Synthetic incomplete item"}
    item = _page(origin, "/item/", "Synthetic test item product details", links=links, schema=good)
    # An intentionally canonicalised variant is neither a duplicate nor an indexable page.
    return {
        "/robots.txt": text(f"User-agent: *\nAllow: /\nSitemap: {origin}/sitemap.xml\n"),
        "/llms.txt": _llms(origin),
        "/sitemap.xml": sitemap(origin, ["/", "/item/", "/incomplete/"]),
        "/": _page(origin, "/", "Synthetic ecommerce catalogue overview", links=links),
        "/item/": item,
        "/variant/": item,
        "/incomplete/": _page(origin, "/incomplete/", "Synthetic incomplete product details", links=links, schema=bad),
        "/cart/": _page(origin, "/cart/", "Synthetic shopping cart and checkout", links=links, robots="noindex"),
    }


ECOMMERCE_EXPECTED = [("SD-002", "/incomplete/")]


def large_site(count=500):
    origin = "https://large-gold.test"
    paths = [f"/guide-{index:04d}/" for index in range(count)]
    routes = {
        "/robots.txt": text(f"User-agent: *\nAllow: /\nSitemap: {origin}/sitemap.xml\n"),
        "/llms.txt": _llms(origin),
        "/sitemap.xml": sitemap(origin, ["/", *paths]),
        "/": _page(origin, "/", "Synthetic large documentation catalogue", links=[(p, p.strip("/")) for p in paths]),
    }
    for index, path in enumerate(paths):
        routes[path] = _page(origin, path, f"Synthetic documentation guide number {index:04d}", links=[("/", "All guides")])
    # A defect near the tail detects crawls/analysis that silently stop too early.
    routes[paths[-1]] = html(None, f'<main><h1>Final guide fixture</h1><p>{words("large-tail", 180)}</p></main>',
                           desc="The final synthetic guide deliberately lacks a document title.", canonical=origin + paths[-1])
    return routes


LARGE_EXPECTED = [("ONP-001", "/guide-0499/")]
