"""robots.txt per RFC 9309, matching Google semantics: groups chosen by product token (fallback '*'),
longest matching pattern wins, Allow wins ties, '*' wildcard and '$' end anchor. Python's
urllib.robotparser is not used because it ignores wildcards."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import urlsplit

from .net import pct_normalize

MAX_ROBOTS_BYTES = 512_000  # RFC 9309 requires parsing at least 500 KiB


@dataclass
class Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, pattern)
    delay: float | None = None


@dataclass
class Robots:
    groups: list[Group] = field(default_factory=list)
    sitemaps: list[str] = field(default_factory=list)
    mode: str = "rules"  # rules | allow_all (4xx) | disallow_all (5xx / unreachable)

    def _groups_for(self, token: str) -> list[Group]:
        t = token.lower()
        return [g for g in self.groups if t in g.agents] or [g for g in self.groups if "*" in g.agents]

    def can_fetch(self, token: str, url_or_path: str) -> bool:
        if self.mode != "rules":
            return self.mode == "allow_all"
        p = urlsplit(url_or_path)
        path = pct_normalize((p.path or "/") + (f"?{p.query}" if p.query else ""), "/?:@!$&'()*+,;=%")
        if path == "/robots.txt":
            return True
        best_len, best_allow = -1, True
        for g in self._groups_for(token):
            for allow, pattern in g.rules:
                if _compile(pattern).match(path):
                    n = len(pattern)
                    if n > best_len or (n == best_len and allow):
                        best_len, best_allow = n, allow
        return best_allow

    def crawl_delay(self, token: str) -> float | None:
        return next((g.delay for g in self._groups_for(token) if g.delay is not None), None)


@lru_cache(maxsize=4096)
def _compile(pattern: str) -> re.Pattern:
    pat = pct_normalize(pattern, "/?:@!$&'()*+,;=%")
    anchored = pat.endswith("$")
    if anchored:
        pat = pat[:-1]
    rx = ".*".join(re.escape(part) for part in pat.split("*"))
    return re.compile(rx + ("$" if anchored else ""), re.DOTALL)


def parse(text: str) -> Robots:
    r = Robots()
    cur: Group | None = None
    in_agents = False
    for raw in text[:MAX_ROBOTS_BYTES].lstrip("﻿").splitlines():
        line = raw.split("#", 1)[0].strip()
        key, sep, val = line.partition(":")
        if not sep:
            continue
        key, val = key.strip().lower(), val.strip()
        if key == "user-agent":
            if not in_agents or cur is None:
                cur = Group()
                r.groups.append(cur)
            cur.agents.append(val.split("/")[0].strip().lower())
            in_agents = True
        elif key == "sitemap":
            if val:
                r.sitemaps.append(val)
        else:
            in_agents = False
            if cur is None:
                continue
            if key in ("allow", "disallow") and val:
                cur.rules.append((key == "allow", val))
            elif key == "crawl-delay":
                try:
                    cur.delay = float(val)
                except ValueError:
                    pass
    return r


def from_status(status: int | None, body: str) -> Robots:
    """RFC 9309 s2.3.1: 2xx parse; 4xx (except 429) or too many redirects = unavailable, allow all;
    5xx/429/network failure = unreachable, disallow all."""
    if status is not None and 200 <= status < 300:
        return parse(body)
    if status is not None and 300 <= status < 500 and status != 429:
        return Robots(mode="allow_all")
    return Robots(mode="disallow_all")
