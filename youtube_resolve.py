"""Validate and fix YouTube URLs so embeds match the actual song."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote, quote_plus
from urllib.request import Request, urlopen

from logging_config import setup_logger

logger = setup_logger("youtube-resolve")

_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

# Titles like "GYM MIX NON STOP JUKEBOX" — wrong for a single track embed.
COMPILATION_HINTS = (
    "jukebox",
    "non stop",
    "nonstop",
    "non-stop",
    "mashup",
    "mix 202",
    "workout mix",
    "gym song",
    "full album",
    "audio playlist",
    "ultimate mix",
    "party mix",
    "remix mix",
    "1 hour",
    "hour mix",
    "compilation",
    "medley",
    "continuous",
)

STOP_WORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "of",
        "from",
        "feat",
        "ft",
        "featuring",
        "official",
        "video",
        "song",
        "lyrical",
        "lyrics",
        "remix",
        "version",
        "audio",
        "hd",
        "4k",
    }
)


def youtube_video_id(url: str) -> str | None:
    if not url:
        return None
    patterns = (
        r"youtube\.com/watch\?v=([a-zA-Z0-9_-]{11})",
        r"youtu\.be/([a-zA-Z0-9_-]{11})",
        r"youtube\.com/embed/([a-zA-Z0-9_-]{11})",
        r"music\.youtube\.com/watch\?v=([a-zA-Z0-9_-]{11})",
    )
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def youtube_watch_url(url: str) -> str | None:
    video_id = youtube_video_id(url)
    if video_id:
        return f"https://www.youtube.com/watch?v={video_id}"
    return None


def _normalize(text: str) -> str:
    # NFKD folds fancy Unicode (e.g. mathematical bold "𝐊𝐚𝐥𝐚") down to ASCII letters.
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _song_tokens(name: str) -> list[str]:
    tokens = [t for t in _normalize(name).split() if t and t not in STOP_WORDS and len(t) > 1]
    return tokens[:6]


def _artist_tokens(artist: str) -> list[str]:
    artist = re.sub(r"\([^)]*\)", " ", artist)
    tokens = [t for t in _normalize(artist).split(",")[0].split() if t and t not in STOP_WORDS and len(t) > 2]
    return tokens[:3]


def _looks_like_compilation(title: str) -> bool:
    lower = title.lower()
    return any(hint in lower for hint in COMPILATION_HINTS)


def title_matches_track(title: str, name: str, artist: str) -> bool:
    """True when the YouTube title plausibly matches this song (not a random mix)."""
    if not title.strip():
        return False

    norm_title = _normalize(title)
    song = _song_tokens(name)
    if not song:
        return False

    matched = sum(1 for token in song if token in norm_title)
    need = min(2, len(song))
    if matched < need:
        return False

    if _looks_like_compilation(title):
        core = _normalize(re.sub(r"\([^)]*\)", " ", name))
        if core not in norm_title and not all(t in norm_title for t in song):
            return False

    return True


def oembed_status(url: str) -> tuple[str, str | None]:
    """Probe a YouTube URL via oEmbed.

    Returns (status, title) where status is one of:
      "ok"             — video exists and embedding is allowed
      "embed_disabled" — owner disabled embedding (HTTP 401)
      "not_found"      — private / removed / region-blocked (HTTP 404/403)
      "error"          — network or unexpected error (treat as unknown)
    """
    video_id = youtube_video_id(url)
    if not video_id:
        return "not_found", None
    oembed_url = (
        "https://www.youtube.com/oembed?"
        f"url={quote(f'https://www.youtube.com/watch?v={video_id}')}&format=json"
    )
    request = Request(oembed_url, headers={"User-Agent": "music-mood-journal/1.0"})
    try:
        with urlopen(request, timeout=10) as response:
            data = json.loads(response.read().decode())
        title = str(data.get("title") or "").strip()
        return "ok", title or None
    except HTTPError as exc:
        if exc.code == 401:
            return "embed_disabled", None
        if exc.code in (403, 404):
            return "not_found", None
        logger.warning("oEmbed HTTP %s for %s", exc.code, video_id)
        return "error", None
    except Exception as exc:
        logger.warning("oEmbed failed for %s: %s", video_id, exc)
        return "error", None


def fetch_oembed_title(url: str) -> str | None:
    return oembed_status(url)[1]


def is_embeddable(url: str) -> bool:
    """True only when oEmbed confirms the video exists AND allows embedding."""
    return oembed_status(url)[0] == "ok"


def _candidate_is_good(name: str, artist: str, url: str) -> bool:
    """Embeddable + title matches this song (and not a compilation)."""
    status, title = oembed_status(url)
    if status != "ok":
        logger.info("Candidate rejected for %r: %s (%s)", name, status, youtube_video_id(url))
        return False
    if not (title and title_matches_track(title, name, artist)):
        logger.info("Candidate title mismatch for %r: %r", name, (title or "?")[:60])
        return False
    return True


# Back-compat alias used elsewhere.
def _url_is_valid(name: str, artist: str, url: str) -> bool:
    return _candidate_is_good(name, artist, url)


CANDIDATE_LIMIT = 5
# Single songs are short; anything longer is almost certainly a compilation/jukebox.
MAX_TRACK_SECONDS = 12 * 60
# Bump to force already-saved playlists to re-resolve (e.g. when filtering improves).
RESOLVER_VERSION = 2


def _duration_to_seconds(text: str | None) -> int | None:
    if not text:
        return None
    try:
        seconds = 0
        for part in text.split(":"):
            seconds = seconds * 60 + int(part)
        return seconds
    except ValueError:
        return None


def search_youtube_results(query: str, limit: int = 8) -> list[tuple[str, int | None]]:
    """Scrape YouTube results for REAL (video_id, duration_seconds) pairs."""
    url = f"https://www.youtube.com/results?search_query={quote_plus(query)}&sp=EgIQAQ%3D%3D"
    request = Request(url, headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urlopen(request, timeout=15) as response:
            html = response.read().decode("utf-8", "ignore")
    except Exception as exc:
        logger.warning("YouTube search scrape failed for %r: %s", query, exc)
        return []

    out: list[tuple[str, int | None]] = []
    seen: set[str] = set()
    for chunk in html.split('"videoRenderer"')[1:]:
        id_match = re.search(r'"videoId":"([\w-]{11})"', chunk)
        if not id_match:
            continue
        vid = id_match.group(1)
        if vid in seen:
            continue
        seen.add(vid)
        dur_match = re.search(r'"lengthText":\{"accessibility".*?"simpleText":"([\d:]+)"', chunk)
        out.append((vid, _duration_to_seconds(dur_match.group(1) if dur_match else None)))
        if len(out) >= limit:
            break
    return out


def search_youtube_ids(query: str, limit: int = 6) -> list[str]:
    """Real video IDs only (back-compat helper)."""
    return [vid for vid, _ in search_youtube_results(query, limit=limit)]


def _search_queries(name: str, artist: str) -> list[str]:
    movie = re.search(r"\(([^)]+)\)", artist)
    movie_bit = movie.group(1) if movie else ""
    artist_main = re.sub(r"\([^)]*\)", " ", artist).split(",")[0].strip()
    base = re.sub(r"\s+", " ", f"{name} {artist_main} {movie_bit}").strip()
    return [
        f"{base} official video song",
        f"{base} song",
        re.sub(r"\s+", " ", f"{name} {movie_bit} official").strip(),
    ]


def resolve_track_candidates(name: str, artist: str, url: str, limit: int = CANDIDATE_LIMIT) -> list[str]:
    """Return several real, title-matching, single-song video IDs (best first).

    Filters out compilations/jukeboxes by duration and rejects title mismatches.
    Whether each one actually allows embedded playback is decided in the browser
    (the player auto-skips blocked ones).
    """
    chosen: list[str] = []
    seen: set[str] = set()
    for query in _search_queries(name, artist):
        for vid, seconds in search_youtube_results(query):
            if len(vid) != 11 or vid in seen:
                continue
            seen.add(vid)
            if seconds is not None and seconds > MAX_TRACK_SECONDS:
                logger.info("Skip %r %s — too long (%ss, likely compilation)", name, vid, seconds)
                continue
            status, title = oembed_status(f"https://www.youtube.com/watch?v={vid}")
            if status == "ok" and title and title_matches_track(title, name, artist):
                chosen.append(vid)
            if len(chosen) >= limit:
                break
        if len(chosen) >= limit:
            break

    # Only fall back to whatever URL we already had if search found nothing usable.
    if not chosen:
        current = youtube_video_id(url)
        if current:
            chosen.append(current)
    return chosen


def resolve_track_url(name: str, artist: str, url: str) -> str:
    """Single best URL (back-compat). Prefers a real title-matching video."""
    ids = resolve_track_candidates(name, artist, url, limit=1)
    if ids:
        return f"https://www.youtube.com/watch?v={ids[0]}"
    vid = youtube_video_id(url)
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    return f"https://www.youtube.com/results?search_query={quote(f'{name} {artist} official')}"


def resolve_tracks(tracks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach a list of real candidate video IDs to each track so the browser
    player can skip any that block embedded playback. Already-verified tracks
    are left untouched (keeps load-time repair fast)."""
    if not tracks:
        return []

    resolved: list[dict[str, Any]] = []
    for track in tracks:
        if not isinstance(track, dict):
            continue
        name = str(track.get("name") or "Unknown Track")
        artist = str(track.get("artist") or "Unknown Artist")
        url = str(track.get("url") or "")

        existing = track.get("candidates")
        if (
            track.get("resolver_v") == RESOLVER_VERSION
            and isinstance(existing, list)
            and existing
        ):
            resolved.append(dict(track))
            continue

        ids = resolve_track_candidates(name, artist, url)
        if ids:
            logger.info("Resolved %r -> %s candidate(s): %s", name, len(ids), ids[0])
            resolved.append(
                {
                    **track,
                    "candidates": ids,
                    "url": f"https://www.youtube.com/watch?v={ids[0]}",
                    "url_verified": True,
                    "resolver_v": RESOLVER_VERSION,
                }
            )
        else:
            logger.warning("No video candidates for %r — search link only", name)
            resolved.append(
                {
                    **track,
                    "candidates": [],
                    "url": f"https://www.youtube.com/results?search_query={quote(f'{name} {artist} official')}",
                    "url_verified": True,
                    "resolver_v": RESOLVER_VERSION,
                }
            )

    return resolved


def repair_tracks_if_needed(tracks: list[dict[str, Any]]) -> bool:
    """Fix unverified or mismatched URLs in place. Returns True if anything changed."""
    before = json.dumps(tracks, sort_keys=True)
    fixed = resolve_tracks(tracks)
    tracks.clear()
    tracks.extend(fixed)
    return json.dumps(tracks, sort_keys=True) != before
