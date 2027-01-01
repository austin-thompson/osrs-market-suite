"""Pure OSRS Wiki MediaWiki wikitext and Subject changes parser."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote as url_quote

from catalogue import validate_event_url

SOURCE = "OSRS Wiki"

_SUBJECT_CHANGE_START = re.compile(r"\{\{\s*Subject\s+changes\b", re.IGNORECASE)
_WIKI_LINK_RE = re.compile(r"\[\[([^|\]]+\|)?([^\]]+)\]\]")
_POLL_RE = re.compile(r"\bpoll\b", re.IGNORECASE)
_PROPOSAL_RE = re.compile(r"\b(dev(?:eloper)?\s+blog|proposal)\b", re.IGNORECASE)
_RELEASE_RE = re.compile(r"^(added|released|introduced)\b", re.IGNORECASE)


def _clean_wikitext(raw: str) -> str:
    text = _WIKI_LINK_RE.sub(r"\2", raw)
    text = re.sub(r"'''?", "", text)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    return " ".join(text.split()).strip()


def _parse_wiki_date(raw: str) -> int | None:
    clean = _clean_wikitext(raw)
    if not clean:
        return None
    for fmt in ("%d %B %Y", "%d %b %Y", "%Y-%m-%d", "%B %d, %Y"):
        try:
            dt = datetime.strptime(clean, fmt).replace(tzinfo=UTC)
            return int(dt.timestamp())
        except ValueError:
            continue
    return None


def _split_template_params(body: str) -> dict[str, str]:
    params: dict[str, str] = {}
    parts: list[str] = []
    depth_brace = 0
    depth_bracket = 0
    start = 0
    i = 0
    n = len(body)
    while i < n:
        ch = body[i : i + 2]
        if ch == "{{":
            depth_brace += 1
            i += 2
            continue
        if ch == "}}" and depth_brace > 0:
            depth_brace -= 1
            i += 2
            continue
        if ch == "[[":
            depth_bracket += 1
            i += 2
            continue
        if ch == "]]" and depth_bracket > 0:
            depth_bracket -= 1
            i += 2
            continue
        if body[i] == "|" and depth_brace == 0 and depth_bracket == 0:
            parts.append(body[start:i])
            start = i + 1
        i += 1
    parts.append(body[start:])
    for part in parts[1:]:
        if "=" not in part:
            continue
        key, val = part.split("=", 1)
        params[key.strip().lower()] = val.strip()
    return params


def _extract_subject_change_blocks(wikitext: str) -> list[str]:
    blocks: list[str] = []
    pos = 0
    n = len(wikitext)
    while pos < n:
        match = _SUBJECT_CHANGE_START.search(wikitext, pos)
        if match is None:
            break
        start = match.start()
        depth = 0
        i = start
        end = -1
        while i < n:
            pair = wikitext[i : i + 2]
            if pair == "{{":
                depth += 1
                i += 2
            elif pair == "}}":
                depth -= 1
                i += 2
                if depth == 0:
                    end = i
                    break
            else:
                i += 1
        if end == -1:
            break
        inner = wikitext[start + 2 : end - 2]
        header_part = inner.split("|", 1)[0].strip().lower()
        if header_part == "subject changes":
            blocks.append(inner)
        pos = end
    return blocks


def parse_subject_changes(wikitext: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int]] = set()
    for block in _extract_subject_change_blocks(wikitext):
        params = _split_template_params(block)
        published_at = _parse_wiki_date(params.get("date", ""))
        if published_at is None or published_at < 0:
            continue
        raw_update = _clean_wikitext(params.get("update", ""))
        summary = _clean_wikitext(params.get("change", ""))[:280]
        title = raw_update[:200] if raw_update else (summary[:200] or "Game update")
        if raw_update:
            slug = url_quote(raw_update.replace(" ", "_"), safe=":_(),-")
            raw_url = f"https://oldschool.runescape.wiki/w/Update:{slug}"
        else:
            raw_url = "https://oldschool.runescape.wiki/w/Game_updates"
        try:
            source_url = validate_event_url(raw_url)
        except ValueError:
            continue
        if _POLL_RE.search(title):
            stage = "poll"
        elif _PROPOSAL_RE.search(title):
            stage = "proposal"
        elif _RELEASE_RE.search(summary):
            stage = "release"
        else:
            stage = "update"
        dedup_key = (source_url, stage, published_at)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        entries.append(
            dict(
                title=title,
                source_url=source_url,
                stage=stage,
                published_at=published_at,
                summary=summary,
                source_label=SOURCE,
            )
        )
    entries.sort(key=lambda e: (e["published_at"], e["title"]))
    return entries


def parse_mediawiki_wikitext(payload: Any) -> str | None:
    """Return page wikitext, None for a confirmed missing page, or raise ValueError if malformed."""
    if not isinstance(payload, dict):
        raise ValueError("MediaWiki payload must be a JSON object")
    query = payload.get("query")
    if not isinstance(query, dict):
        raise ValueError("MediaWiki payload missing 'query' object")
    pages = query.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError("MediaWiki payload missing 'pages' list")
    page = pages[0]
    if not isinstance(page, dict):
        raise ValueError("MediaWiki page entry must be a JSON object")
    if page.get("missing") is True or page.get("invalid") is True:
        return None
    revisions = page.get("revisions")
    if not isinstance(revisions, list) or not revisions:
        raise ValueError("MediaWiki page missing 'revisions' list")
    rev = revisions[0]
    if not isinstance(rev, dict):
        raise ValueError("MediaWiki revision entry must be a JSON object")
    slots = rev.get("slots")
    if isinstance(slots, dict) and isinstance(slots.get("main"), dict):
        content = slots["main"].get("content")
        if isinstance(content, str):
            return content
        raise ValueError("MediaWiki revision slot missing string 'content'")
    content = rev.get("content")
    if isinstance(content, str):
        return content
    raise ValueError("MediaWiki revision missing string 'content'")
