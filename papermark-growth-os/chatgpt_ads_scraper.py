"""Free scraper: companies running ads inside ChatGPT.

Source: AirOps' public ChatGPT Ads Library (https://www.airops.com/ads-library),
~18k advertisers seen on US ChatGPT prompts. robots.txt allows /ads-library.
It is a sample dataset, not every ChatGPT advertiser.
AirOps' public ToS bans scraping; the AirOps team gave permission in a meeting
(2026-12-21). Keep that permission in writing before relying on this.

    python chatgpt_ads_scraper.py                       # every advertiser -> data/chatgpt_advertisers.csv
    python chatgpt_ads_scraper.py --pages 10            # first 10 pages (250 biggest advertisers)
    python chatgpt_ads_scraper.py --pages 4 --details   # + active ads, days active, top ad copy
    python chatgpt_ads_scraper.py --domains geico.com,asana.com --details   # just these brands
"""
import argparse
import csv
import html
import json
import os
import re
import sys
import time

import httpx

BASE = "https://www.airops.com/ads-library"
UA = "Mozilla/5.0 (compatible; chatgpt-ads-research/1.0)"
DELAY = 2.0  # seconds between requests; 1s got us rate-limited

ROW = re.compile(
    r'<a class="library-result"[^>]*href="/ads-library/([^"]+)".*?'
    r'library-result_name">(.*?)</span>.*?library-result_count">(\d+)</span>',
    re.S,
)


def _clean(s):
    # tags -> space, so "<dd>66</dd><dt>7-day" doesn't read as 667
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse_list(page_html):
    """Brand rows from one library page: [{brand, domain, ads_observed}]."""
    return [
        {"brand": _clean(name), "domain": dom, "ads_observed": int(n)}
        for dom, name, n in ROW.findall(page_html)
    ]


def parse_brand(page_html):
    """Advertiser facts from one brand page."""
    out = {"brand": "", "website": "", "ads_observed": "", "ads_active": "", "days_active": "",
           "ads_last_7d": "", "top_ads": ""}
    for blk in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page_html, re.S):
        try:
            graph = json.loads(blk).get("@graph", [])
        except ValueError:
            continue
        for node in graph:
            if node.get("@type") == "Organization" and "#advertiser" in node.get("@id", ""):
                out["brand"] = node.get("name", "")
                out["website"] = node.get("url", "")
            elif node.get("@type") == "ItemList":
                heads = []
                for el in node.get("itemListElement", []):
                    h = el.get("item", {}).get("headline", "")
                    if h and h not in heads:
                        heads.append(h)
                out["top_ads"] = " | ".join(heads[:3])
    text = _clean(page_html)
    num = r"(\d[\d,]*)"  # counts can be "1,870"
    if m := re.search(rf"Active now {num} of {num}", text):
        out["ads_active"], out["ads_observed"] = (int(g.replace(",", "")) for g in m.groups())
    if m := re.search(rf"Days active {num}", text):
        out["days_active"] = int(m.group(1).replace(",", ""))
    if m := re.search(r"last 7 days: ([\d, ]+)", page_html):
        out["ads_last_7d"] = sum(int(x) for x in m.group(1).split(","))
    return out


class Blocked(Exception):
    """AirOps' firewall is refusing us (429). Stop; don't hammer it."""


def get(client, url):
    """Page HTML, or "" if missing. Unknown brands answer 500, so only retry
    network errors and gateway errors. A 429 that persists raises Blocked."""
    for attempt in range(3):
        try:
            r = client.get(url)
            if r.status_code not in (429, 502, 503, 504):
                return r.text if r.status_code == 200 else ""
            if r.status_code == 429 and attempt == 2:
                raise Blocked(url)
        except httpx.HTTPError:
            pass
        time.sleep(30 * (attempt + 1))
    return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pages", type=int, default=0, help="last list page to fetch (25 brands each); 0 = all")
    ap.add_argument("--start", type=int, default=1, help="first list page; >1 appends to --out (resume)")
    ap.add_argument("--domains", default="", help="comma-separated domains to fetch instead of the list")
    ap.add_argument("--details", action="store_true", help="open each brand page (1 request per brand)")
    ap.add_argument("--out", default="data/chatgpt_advertisers.csv")
    a = ap.parse_args()

    cols = ["brand", "domain", "website", "ads_observed", "ads_active", "days_active",
            "ads_last_7d", "top_ads", "library_url"]
    resume = a.start > 1 and os.path.exists(a.out)
    seen = set()
    if resume:
        with open(a.out, encoding="utf-8") as f:
            seen = {r["domain"] for r in csv.DictReader(f)}

    def batches(client):
        if a.domains:
            yield 1, [{"brand": "", "domain": d.strip(), "ads_observed": ""}
                      for d in a.domains.split(",") if d.strip()]
            return
        page, misses = a.start, 0
        while not a.pages or page <= a.pages:
            rows = parse_list(get(client, f"{BASE}?brands_page={page}"))
            time.sleep(DELAY)
            if rows:
                misses = 0
                yield page, rows
            else:  # one failed fetch shouldn't end the run; 3 empty in a row = end of list
                misses += 1
                print(f"page {page}: no rows, skipped", file=sys.stderr)
                if misses >= 3:
                    return
            page += 1

    total, page = 0, a.start
    with httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as client, \
            open(a.out, "a" if resume else "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        if not resume:
            w.writeheader()
        try:
            for page, rows in batches(client):
                for r in rows:
                    if r["domain"] in seen:  # list order shifts while paging
                        continue
                    r["library_url"] = f"{BASE}/{r['domain']}"
                    if a.details or a.domains:
                        found = parse_brand(get(client, r["library_url"]))
                        r.update({k: v for k, v in found.items() if v != ""})
                        r["brand"] = r["brand"] or "(not in library)"
                        time.sleep(DELAY)
                    seen.add(r["domain"])
                    w.writerow(r)
                    total += 1
                f.flush()
                print(f"page {page}: {total} new advertisers", file=sys.stderr)
        except Blocked:
            f.flush()
            sys.exit(f"blocked by AirOps (HTTP 429) on page {page}. {total} new rows saved to {a.out}.\n"
                     f"Resume later with: --start {page}" + (" --details" if a.details else ""))
    print(f"done: {total} new advertisers -> {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
