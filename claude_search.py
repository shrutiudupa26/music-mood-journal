"""Claude API — web search for music tracks and YouTube URLs."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import anthropic

from logging_config import setup_logger

logger = setup_logger("claude-search")

DEFAULT_MODEL = "claude-sonnet-4-6"
WEB_SEARCH_TOOL = {"type": "web_search_20250305", "name": "web_search", "max_uses": 5}


def _client() -> anthropic.Anthropic:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY is not set in .env")
    return anthropic.Anthropic(api_key=api_key)


def _model() -> str:
    return os.getenv("CLAUDE_MODEL", DEFAULT_MODEL)


def _response_text(response: anthropic.types.Message) -> str:
    parts: list[str] = []
    for block in response.content:
        if block.type == "text":
            parts.append(block.text)
    combined = "\n".join(parts).strip()
    if not combined:
        raise ValueError("Claude returned no text response")
    return combined


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1:
        raise ValueError("Claude did not return a JSON array")
    return json.loads(text[start : end + 1])


def _extract_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("Claude did not return a JSON object")
    return json.loads(text[start : end + 1])


def _parse_playcount(value: Any) -> int:
    """Coerce view counts like 125000000, '125,000,000', '125M', '1.2B' to an int."""
    if isinstance(value, (int, float)):
        return max(0, int(value))
    if not isinstance(value, str):
        return 0
    text = value.strip().lower().replace(",", "").replace("views", "").replace("+", "")
    text = re.sub(r"^[^0-9]*", "", text)  # drop leading junk like '~' or '$'
    match = re.match(r"^([0-9]*\.?[0-9]+)\s*([kmb])?", text)
    if not match:
        return 0
    number = float(match.group(1))
    multiplier = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get(match.group(2) or "", 1)
    return max(0, int(number * multiplier))


def _normalize_tracks(raw: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    tracks: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("title") or "Unknown Track")
        artist = str(item.get("artist") or item.get("artist_name") or "Unknown Artist")
        url = str(item.get("url") or item.get("link") or "")
        playcount = _parse_playcount(item.get("playcount", item.get("plays", 0)))
        tracks.append(
            {
                "name": name,
                "artist": artist,
                "playcount": playcount,
                "url": url,
                "query": query,
            }
        )
    return tracks


def search_tracks(query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Use Claude with web search to find real songs matching the query."""
    limit = max(1, min(int(limit), 20))

    prompt = f"""Search the web for {limit} real, currently popular songs matching this request:

"{query}"

Return ONLY a JSON array (no markdown, no explanation) with exactly {limit} objects:
[
  {{"name": "Song Title", "artist": "Artist Name", "playcount": 0, "url": "https://..."}}
]

Rules:
- Use real song titles and artists from your web search
- Prefer results that match genres/regions in the query (e.g. bollywood, romantic, hindi)
- url MUST be a YouTube watch link (https://www.youtube.com/watch?v=... or https://youtu.be/...)
- Do NOT use Spotify or other links — we play full songs via YouTube embed only
- url must be the OFFICIAL music video for that exact song — NOT a workout mix, jukebox, mashup, or compilation
- playcount = the approximate CURRENT YouTube view count of that official video, as a plain
  integer with no commas or units (e.g. 125000000 for ~125M views). Estimate it from your web
  search. Use 0 ONLY if you genuinely cannot find any view figure."""

    logger.info("Claude web search query=%r model=%s", query, _model())

    response = _client().messages.create(
        model=_model(),
        max_tokens=4096,
        tools=[WEB_SEARCH_TOOL],
        messages=[{"role": "user", "content": prompt}],
    )

    tracks = _normalize_tracks(_extract_json_array(_response_text(response)), query)[:limit]

    from youtube_resolve import resolve_tracks

    tracks = resolve_tracks(tracks)
    logger.info("Claude returned %s tracks (YouTube URLs verified)", len(tracks))
    if not tracks:
        raise ValueError("Claude returned an empty track list")
    return tracks
