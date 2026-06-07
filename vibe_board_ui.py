"""Shared Prefab vibe board UI — used by MCP server and web app."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from prefab_ui.components import (
    Alert,
    AlertDescription,
    AlertTitle,
    Badge,
    Card,
    CardContent,
    CardDescription,
    CardFooter,
    CardHeader,
    CardTitle,
    Column,
    Embed,
    Grid,
    H1,
    H2,
    H3,
    Histogram,
    Lead,
    Link,
    Metric,
    Muted,
    P,
    Progress,
    Ring,
    Row,
    Separator,
)
from prefab_ui.components import Text as PrefabText

from player_embed import (
    PLAYER_SANDBOX,
    player_app_html,
    watch_link,
    youtube_search_url,
)
from youtube_resolve import youtube_video_id

MOOD_COLORS: dict[str, str] = {
    "happy": "#ffd166",
    "sad": "#4ecdc4",
    "energetic": "#ff6b35",
    "chill": "#06d6a0",
    "focused": "#9b5de5",
}

MOOD_EMOJIS: dict[str, str] = {
    "happy": "😊",
    "sad": "❤️",
    "energetic": "⚡",
    "chill": "🌿",
    "focused": "🎯",
}


def format_timestamp(timestamp: str) -> str:
    if not timestamp:
        return "Unknown"
    try:
        dt = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y · %H:%M UTC")
    except ValueError:
        return timestamp


def total_plays(tracks: list[dict[str, Any]]) -> int:
    return sum(int(track.get("playcount") or 0) for track in tracks)


def vibe_score(tracks: list[dict[str, Any]]) -> int:
    if not tracks:
        return 0
    count_factor = min(len(tracks) / 10, 1.0) * 45
    avg_plays = total_plays(tracks) / len(tracks)
    play_factor = min(avg_plays / 500_000, 1.0) * 55
    return max(5, min(100, int(count_factor + play_factor)))


def mood_variant(mood: str) -> str:
    return {
        "happy": "warning",
        "sad": "info",
        "energetic": "destructive",
        "chill": "success",
        "focused": "default",
    }.get(mood, "secondary")


def resolve_playlist(playlists: list[dict[str, Any]], ref: str) -> tuple[dict[str, Any] | None, int | None]:
    ref = ref.strip()
    if not ref:
        return None, None

    for index, entry in enumerate(playlists, start=1):
        if entry.get("playlist_id") == ref:
            return entry, index

    lower = ref.lower()
    for index, entry in enumerate(playlists, start=1):
        name = (entry.get("name") or "").strip()
        if name and name.lower() == lower:
            return entry, index

    slug = lower.replace("-", " ")
    for index, entry in enumerate(playlists, start=1):
        name = (entry.get("name") or "").strip().lower()
        if name and name.replace(" ", "-") == lower.replace(" ", "-"):
            return entry, index
        if name and slug in name:
            return entry, index

    if ref.isdigit():
        idx = int(ref)
        if 1 <= idx <= len(playlists):
            return playlists[idx - 1], idx

    return None, None


def playlist_ref(entry: dict[str, Any], index: int | None) -> str:
    """Preferred human-friendly ref for URLs (index is simplest)."""
    return str(index) if index else entry.get("playlist_id", "")


def display_name(entry: dict[str, Any], *, index: int | None = None) -> str:
    name = (entry.get("name") or "").strip()
    if name:
        return name
    mood = entry.get("mood", "playlist")
    prefix = f"#{index} " if index else ""
    return f"{prefix}{mood.title()} playlist"


def playlist_index(playlists: list[dict[str, Any]], ref: str) -> str | None:
    _, index = resolve_playlist(playlists, ref)
    return str(index) if index else None


def render_track_card(track: dict[str, Any], *, rank: int, mood: str, max_plays: int) -> None:
    name = track.get("name", "Unknown Track")
    artist = track.get("artist", "Unknown Artist")
    url = track.get("url") or ""
    plays = int(track.get("playcount") or 0)
    share = int((plays / max_plays) * 100) if max_plays else 0
    candidates = track.get("candidates") or ([youtube_video_id(url)] if youtube_video_id(url) else [])
    candidates = [c for c in candidates if c]
    direct_watch = watch_link(url)
    player_html = player_app_html(candidates, name=name, artist=artist, watch_url=direct_watch)

    with Card():
        with CardHeader():
            CardTitle(f"#{rank} {name}")
            CardDescription(artist)
        with CardContent():
            with Column(gap=3):
                Progress(value=share, variant=mood_variant(mood), size="sm")
                PrefabText(f"{plays:,} plays · {share}% of top track")
                if player_html:
                    Embed(
                        html=player_html,
                        width="100%",
                        height="226px",
                        sandbox=PLAYER_SANDBOX,
                    )
                else:
                    Link("▶ Find on YouTube", href=youtube_search_url(name, artist), target="_blank")
                    Muted("No direct YouTube link — search opens in a new tab.")
        with CardFooter():
            if direct_watch and youtube_video_id(url):
                Link("Open on YouTube ↗", href=direct_watch, target="_blank")
            else:
                Link("Search on YouTube ↗", href=youtube_search_url(name, artist), target="_blank")


def render_playlist_board(
    entry: dict[str, Any],
    *,
    playlist_number: int | None = None,
    link_base: str = "/vibe-board?id=",
) -> None:
    mood = entry.get("mood", "happy")
    color = MOOD_COLORS.get(mood, "#ffd166")
    emoji = MOOD_EMOJIS.get(mood, "🎵")
    tracks = entry.get("tracks") or []
    notes = entry.get("notes") or ""
    timestamp = entry.get("timestamp", "")
    playlist_id = entry.get("playlist_id", "")
    total = total_plays(tracks)
    vibe = vibe_score(tracks)
    play_counts = [int(track.get("playcount") or 0) for track in tracks]
    max_plays = max(play_counts, default=1)

    title_name = display_name(entry, index=playlist_number)

    with Column(gap=2, css_class="w-full max-w-full"):
        H1(title_name, style={"color": color})
        with Row(gap=2):
            Badge(f"{mood.upper()} MOOD", variant=mood_variant(mood))
            if playlist_number is not None:
                Link("← All playlists", href="/vibe-board")

    Lead("Saved mood playlist with in-app YouTube players.")
    Muted(
        f"Saved {format_timestamp(timestamp)} · #{playlist_number or '?'} · ID {playlist_id[:8]}…"
        if playlist_id
        else f"Saved {format_timestamp(timestamp)}"
    )

    with Grid(columns=4, gap=3, css_class="vibe-metrics w-full max-w-full"):
        with Card():
            with CardContent():
                Metric(label="Tracks", value=len(tracks), description="Songs in this playlist")
        with Card():
            with CardContent():
                Metric(label="Total plays", value=f"{total:,}", description="Combined popularity")
        with Card():
            with CardContent():
                Metric(
                    label="Avg plays",
                    value=f"{total // len(tracks):,}" if tracks else "0",
                    description="Per track",
                )
        with Card():
            with CardContent():
                with Column(gap=2):
                    Muted("Vibe score")
                    Ring(
                        value=vibe,
                        label=f"{vibe}%",
                        variant="success" if vibe >= 60 else "info",
                        size="sm",
                    )

    if play_counts:
        with Card():
            with CardHeader():
                CardTitle("Popularity distribution")
                CardDescription("Play counts across your picks")
            with CardContent():
                Histogram(values=play_counts, bins=min(5, len(play_counts)), color=color)

    H2("Track lineup", style={"color": color})
    if not tracks:
        with Alert(variant="info"):
            AlertTitle("Empty playlist")
            AlertDescription("Ask Claude to add tracks via manage_mood_playlist update.")
    else:
        with Grid(columns=2, gap=4, css_class="vibe-track-grid w-full max-w-full"):
            for rank, track in enumerate(tracks, start=1):
                render_track_card(track, rank=rank, mood=mood, max_plays=max_plays)

    Separator()
    H3("Journal notes")
    if notes.strip():
        with Alert(variant="success"):
            AlertTitle("Why this mood?")
            AlertDescription(notes)
    else:
        Muted("No notes yet.")


def render_playlists_overview(playlists: list[dict[str, Any]], *, link_base: str = "/vibe-board?id=") -> None:
    mood_counts: dict[str, int] = {}
    total_tracks = 0
    for entry in playlists:
        mood = entry.get("mood", "happy")
        mood_counts[mood] = mood_counts.get(mood, 0) + 1
        total_tracks += len(entry.get("tracks") or [])

    H1("🎵 Your Mood Playlists", style={"color": "#9b5de5"})
    Lead("Click a playlist to view all songs and play in-app.")

    with Grid(columns=3, gap=3, css_class="vibe-metrics w-full max-w-full"):
        with Card():
            with CardContent():
                Metric(label="Playlists", value=len(playlists), description="Saved moods")
        with Card():
            with CardContent():
                Metric(label="Total tracks", value=total_tracks, description="Across all moods")
        with Card():
            with CardContent():
                Metric(
                    label="Top mood",
                    value=max(mood_counts, key=mood_counts.get).title() if mood_counts else "—",
                    description="Most saved",
                )

    with Row(gap=2):
        for mood, count in sorted(mood_counts.items()):
            Badge(f"{MOOD_EMOJIS.get(mood, '🎵')} {mood} ×{count}", variant=mood_variant(mood))

    with Grid(columns=2, gap=4, css_class="w-full"):
        for index, entry in enumerate(playlists, start=1):
            mood = entry.get("mood", "happy")
            emoji = MOOD_EMOJIS.get(mood, "🎵")
            color = MOOD_COLORS.get(mood, "#ffd166")
            track_count = len(entry.get("tracks") or [])
            vibe = vibe_score(entry.get("tracks") or [])
            track_names = ", ".join(t.get("name", "?") for t in (entry.get("tracks") or [])[:3])
            title = display_name(entry, index=index)
            with Card():
                with CardHeader():
                    CardTitle(title, style={"color": color})
                    CardDescription(f"#{index} · {mood.title()} · {format_timestamp(entry.get('timestamp', ''))}")
                with CardContent():
                    with Row(gap=4):
                        Ring(value=vibe, label=f"{vibe}%", variant="info", size="sm")
                        with Column(gap=1):
                            PrefabText(f"{track_count} tracks")
                            PrefabText(f"{total_plays(entry.get('tracks') or []):,} total plays")
                            if track_names:
                                Muted(track_names + ("…" if track_count > 3 else ""))
                with CardFooter():
                    Link(f"Open {title} →", href=f"{link_base}{index}")


def render_empty_board() -> None:
    H1("Vibe Board", style={"color": "#9b5de5"})
    Lead("No playlists yet — run a command from Home.")
    Link("← Home", href="/")
    with Alert(variant="info"):
        AlertTitle("Get started")
        AlertDescription("Ask Claude to search for songs, save a mood playlist, and open the vibe board.")


def render_not_found(playlist_id: str, playlists: list[dict[str, Any]], *, link_base: str = "/vibe-board?id=") -> None:
    H1("Playlist not found", style={"color": "#ff6b35"})
    P(f'No playlist matches "{playlist_id}".')
    for index, entry in enumerate(playlists, start=1):
        title = display_name(entry, index=index)
        mood = entry.get("mood", "?")
        Link(f"{index}. {title}", href=f"{link_base}{index}")
