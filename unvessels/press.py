"""Watches UN press releases for 1718 Committee vessel announcements.

The 1718 Designated Vessels List PDF sits behind a bot challenge that blocks
every automated download (GitHub runners included), but press.un.org is open.
The 1718 Committee announces every vessel designation, amendment and removal
there, so a new vessel-related 1718 press release means the PDF needs a
manual refresh: the build marks the feed "pending" until it is uploaded.
"""
from __future__ import annotations

import html
import re
import urllib.request

LIST_URL = "https://press.un.org/en/content/security-council/press-release"
BASE = "https://press.un.org"
UA = "un-sanctioned-vessels feed (+https://github.com/nelson920515/un-sanctioned-vessels)"

LINK_RE = re.compile(r'href="(/en/(\d{4})/sc(\d+)\.doc\.htm)"[^>]*>(.*?)</a>', re.S)


def _get(url: str, timeout: int = 60) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def is_challenge(doc: str) -> bool:
    """press.un.org answers some automated requests with a JavaScript bot
    challenge instead of the page (all list pages after the first, and most
    single releases). It is not worked around: such a page counts as unread."""
    return "<title>Client Challenge</title>" in doc or "_fs-ch-" in doc


def list_releases(fetch=_get) -> list[dict]:
    """The releases on the first list page (about a month of Security Council
    press releases), newest first: [{'number': 16519, 'url': ..., 'title': ...}].
    Later list pages are behind the bot challenge, so they are not read."""
    doc = fetch(LIST_URL)
    if is_challenge(doc):
        raise RuntimeError("press.un.org answered the press-release list with a bot challenge")
    seen: dict[int, dict] = {}
    for path, _year, num, title in LINK_RE.findall(doc):
        n = int(num)
        if n not in seen:
            seen[n] = {"number": n, "url": BASE + path, "title": _text(title)}
    if not seen:
        raise RuntimeError("no Security Council press releases found on press.un.org (page layout changed?)")
    return sorted(seen.values(), key=lambda r: r["number"], reverse=True)


def is_1718(title: str) -> bool:
    t = title.lower()
    return "1718" in t or "democratic people" in t or "dprk" in t


def vessel_related(body: str) -> bool:
    b = body.lower()
    return "vessel" in b and ("imo" in b or "designated vessels list" in b or "port entry" in b or "deflag" in b or "de-flag" in b)


def check(last_seen: int, fetch=_get) -> tuple[int, list[dict], str]:
    """Returns (newest number seen, 1718 releases newer than last_seen that
    need a person, gap note).

    A 1718 release is flagged when its text mentions a vessel change, and also
    when its text cannot be read (bot challenge, error): then it is flagged
    with unread=True, because a missed vessel designation is worse than a
    person checking one release. The gap note is set when the list page no
    longer reaches back to last_seen, so releases in between were not seen.
    With last_seen 0 (first run) nothing is flagged: the current PDF is taken
    as up to date."""
    releases = list_releases(fetch=fetch)
    newest = max(r["number"] for r in releases)
    if last_seen <= 0:
        return newest, [], ""
    oldest = min(r["number"] for r in releases)
    gap = ""
    if oldest > last_seen + 1 and newest > last_seen:
        gap = (f"The UN press-release page now starts at SC/{oldest}, so releases between SC/{last_seen + 1} "
               f"and SC/{oldest - 1} could not be checked automatically.")
    flagged = []
    for r in releases:
        if r["number"] <= last_seen or not is_1718(r["title"]):
            continue
        try:
            doc = fetch(r["url"])
            unread = is_challenge(doc)
        except Exception:
            doc, unread = "", True
        body = "" if unread else _text(doc)
        if unread or vessel_related(body):
            r = dict(r)
            r["unread"] = unread
            r["imos"] = sorted(set(re.findall(r"IMO[^0-9]{0,20}(\d{7})", body)))
            flagged.append(r)
    return newest, flagged, gap
