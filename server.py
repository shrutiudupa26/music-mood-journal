"""Music Mood Journal — MCP server (3 tools only).

Run:
    fastmcp run server.py --transport streamable-http --port 8000

Tools:
    1. fetch_trending_tracks  — Claude API web search
    2. manage_mood_playlist   — CRUD on mood_playlists.json
    3. show_vibe_board        — Prefab UI dashboard (MCP Apps)
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastmcp import FastMCP
from prefab_ui.app import PrefabApp
from prefab_ui.components import Column

from logging_config import setup_logger
from claude_search import search_tracks
from playlist_names import ensure_playlist_names, ensure_unique_name, generate_playlist_name
from youtube_resolve import repair_tracks_if_needed, resolve_tracks
from vibe_board_ui import (
    MOOD_COLORS,
    display_name,
    render_empty_board,
    render_not_found,
    render_playlist_board,
    render_playlists_overview,
    resolve_playlist,
)

load_dotenv()

logger = setup_logger("mcp-server")

PLAYLISTS_PATH = Path(__file__).parent / "mood_playlists.json"

VALID_MOODS = set(MOOD_COLORS)

mcp = FastMCP("Music Mood Journal")


def _save_playlists(playlists: list[dict[str, Any]]) -> None:
    with PLAYLISTS_PATH.open("w", encoding="utf-8") as handle:
        json.dump(playlists, handle, indent=2)


def _load_playlists() -> list[dict[str, Any]]:
    if not PLAYLISTS_PATH.exists():
        return []
    raw = PLAYLISTS_PATH.read_text(encoding="utf-8").strip()
    if not raw:
        logger.warning("mood_playlists.json is empty — resetting to []")
        _save_playlists([])
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.error("mood_playlists.json is invalid JSON (%s) — resetting to []", exc)
        _save_playlists([])
        return []
    playlists = data if isinstance(data, list) else []
    file_changed = ensure_playlist_names(playlists)
    for entry in playlists:
        entry_tracks = entry.get("tracks") or []
        if entry_tracks and repair_tracks_if_needed(entry_tracks):
            file_changed = True
    if file_changed:
        _save_playlists(playlists)
    return playlists


def _resolve_entry(playlists: list[dict[str, Any]], ref: str) -> dict[str, Any] | None:
    entry, _ = resolve_playlist(playlists, ref)
    return entry


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@mcp.tool()
def fetch_trending_tracks(query: str = "top trending songs worldwide", limit: int = 10) -> list[dict[str, Any]]:
    """Search for tracks using Claude API with web search (internet tool)."""
    search_query = query.strip() or "top trending songs worldwide"
    limit = max(1, min(int(limit), 20))
    logger.info("TOOL fetch_trending_tracks claude query=%r limit=%s", search_query, limit)
    tracks = search_tracks(search_query, limit=limit)
    logger.info("TOOL fetch_trending_tracks returned %s tracks", len(tracks))
    return tracks


@mcp.tool()
def manage_mood_playlist(
    action: str,
    playlist_id: str | None = None,
    mood: str | None = None,
    name: str | None = None,
    tracks: list[dict[str, Any]] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Create, read, update, delete, or list mood playlists in mood_playlists.json.

    playlist_id accepts UUID, numeric index (1-based), or playlist name.
    """
    action = action.lower().strip()
    logger.info(
        "TOOL manage_mood_playlist action=%s mood=%s playlist_id=%s name=%s track_count=%s",
        action,
        mood,
        playlist_id,
        name,
        len(tracks) if tracks else 0,
    )
    playlists = _load_playlists()

    if action == "list":
        return {"playlists": playlists, "count": len(playlists)}

    if action == "create":
        if not mood:
            raise ValueError("mood is required for create")
        if mood not in VALID_MOODS:
            raise ValueError(f"Invalid mood. Choose from: {', '.join(sorted(VALID_MOODS))}")

        display_name = ensure_unique_name(
            (name or "").strip(),
            playlists,
            mood=mood,
            tracks=tracks or [],
            notes=notes,
        )
        resolved_tracks = resolve_tracks(tracks or [])
        entry = {
            "playlist_id": str(uuid.uuid4()),
            "name": display_name,
            "mood": mood,
            "tracks": resolved_tracks,
            "notes": notes or "",
            "timestamp": _utc_now(),
        }
        playlists.append(entry)
        _save_playlists(playlists)
        logger.info(
            "CRUD create playlist_id=%s name=%r mood=%s tracks=%s",
            entry["playlist_id"],
            entry["name"],
            mood,
            len(entry["tracks"]),
        )
        return {"message": "Playlist created", "playlist": entry}

    if action in {"read", "get"}:
        if not playlist_id:
            raise ValueError("playlist_id is required for read")
        entry = _resolve_entry(playlists, playlist_id)
        if entry is None:
            raise ValueError(f"Playlist not found: {playlist_id}")
        return {"playlist": entry}

    if action == "update":
        if not playlist_id:
            raise ValueError("playlist_id is required for update")
        entry = _resolve_entry(playlists, playlist_id)
        if entry is None:
            raise ValueError(f"Playlist not found: {playlist_id}")

        if name is not None and name.strip():
            proposed = ensure_unique_name(
                name.strip(),
                [p for p in playlists if p is not entry],
                mood=entry.get("mood", "happy"),
                tracks=entry.get("tracks") or [],
                notes=entry.get("notes"),
            )
            entry["name"] = proposed
        if mood is not None:
            if mood not in VALID_MOODS:
                raise ValueError(f"Invalid mood. Choose from: {', '.join(sorted(VALID_MOODS))}")
            entry["mood"] = mood
        if tracks is not None:
            entry["tracks"] = resolve_tracks(tracks)
        if notes is not None:
            entry["notes"] = notes
        entry["timestamp"] = _utc_now()
        _save_playlists(playlists)
        return {"message": "Playlist updated", "playlist": entry}

    if action == "delete":
        if not playlist_id:
            raise ValueError("playlist_id is required for delete")
        entry = _resolve_entry(playlists, playlist_id)
        if entry is None:
            raise ValueError(f"Playlist not found: {playlist_id}")
        target_id = entry["playlist_id"]
        playlists = [item for item in playlists if item.get("playlist_id") != target_id]
        _save_playlists(playlists)
        return {"message": "Playlist deleted", "playlist_id": target_id, "name": entry.get("name")}

    raise ValueError("action must be one of: create, read, update, delete, list")


@mcp.tool(app=True)
def show_vibe_board(playlist_id: str | None = None) -> PrefabApp:
    """Render the Prefab vibe board dashboard for a saved mood playlist."""
    logger.info("TOOL show_vibe_board playlist_id=%s", playlist_id)
    playlists = _load_playlists()

    with Column(gap=6, css_class="p-6") as view:
        if not playlist_id or not str(playlist_id).strip():
            if not playlists:
                render_empty_board()
            else:
                render_playlists_overview(playlists)
            title = "Your Mood Playlists" if playlists else "Music Mood Journal"
        else:
            entry, number = resolve_playlist(playlists, str(playlist_id).strip())
            if entry is None:
                render_not_found(str(playlist_id), playlists)
                title = "Not Found"
            else:
                render_playlist_board(entry, playlist_number=number)
                title = display_name(entry, index=number)

    return PrefabApp(view=view, title=title)
