"""Claude LLM orchestrator — decides which MCP tools to call from natural language."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

import anthropic
from dotenv import load_dotenv
from prefab_ui.app import PrefabApp

from logging_config import setup_logger
from mcp_client import call_tool

load_dotenv()

logger = setup_logger("claude-agent")

DEFAULT_MODEL = "claude-sonnet-4-6"
MAX_TURNS = 12

VALID_MOODS = ("happy", "sad", "energetic", "chill", "focused")

SYSTEM_PROMPT = f"""You are the Music Mood Journal agent for a web application.
The user writes a natural-language request. YOU decide which MCP tools to call, in what order, with what arguments.

Available tools (each invokes the real MCP server):
1. fetch_trending_tracks — internet search for songs (Claude web search API)
2. manage_mood_playlist — CRUD on local mood_playlists.json
3. show_vibe_board — render the Prefab UI dashboard (required to show the vibe board)

Rules:
- ALWAYS call tools to fulfill requests. Never invent track lists or claim you saved data without calling tools.
- Valid moods: {", ".join(VALID_MOODS)}
- Full journal / assignment flows MUST use all three tools in order:
  fetch_trending_tracks → manage_mood_playlist(action=create) → show_vibe_board(playlist_id from create response)
- Pass the exact track objects returned by fetch_trending_tracks into manage_mood_playlist when creating.
- On create, omit name unless the user asked for a specific title — the server asks Claude for a unique creative playlist name automatically.
- Never reuse an existing playlist name; check saved_playlists in context.
- Include notes when creating a playlist (why the songs match the mood).
- After creating a playlist, ALWAYS call show_vibe_board with the new playlist_id.
- show_vibe_board playlist_id may be the UUID from create, a 1-based index (e.g. "1"), or the playlist name (e.g. "⚡ Thunder Circuit").
- Each playlist has a creative name field — use the name when talking to the user; UUID is internal only.
- If the user only wants to search/browse songs, call fetch_trending_tracks and stop (do not create yet).
- Session context may include cached tracks from a prior fetch in this browser session.
- Session context may list saved playlists — use manage_mood_playlist action=update to append tracks to an existing playlist (read current tracks first, merge, then update).
- When the user asks to open or show the vibe board, call show_vibe_board (the web app redirects to /vibe-board)."""

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "fetch_trending_tracks",
        "description": "Search the internet for real songs matching a query. Returns JSON track list.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query, e.g. bollywood romantic hits"},
                "limit": {
                    "type": "integer",
                    "description": "Number of tracks to return (1–20)",
                    "default": 10,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "manage_mood_playlist",
        "description": "Create, read, update, delete, or list mood playlists in mood_playlists.json.",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["create", "read", "update", "delete", "list"],
                },
                "playlist_id": {
                    "type": "string",
                    "description": "Playlist UUID, 1-based index, or playlist name.",
                },
                "mood": {"type": "string", "enum": list(VALID_MOODS)},
                "name": {
                    "type": "string",
                    "description": "Optional custom title. Usually omit — server uses Claude to generate a unique name.",
                },
                "tracks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "artist": {"type": "string"},
                            "playcount": {"type": "integer"},
                            "url": {"type": "string"},
                        },
                    },
                },
                "notes": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "show_vibe_board",
        "description": "Render the Prefab UI vibe board dashboard for a saved playlist.",
        "input_schema": {
            "type": "object",
            "properties": {
                "playlist_id": {
                    "type": "string",
                    "description": "Playlist UUID, 1-based index, or playlist name. Omit for overview.",
                },
            },
        },
    },
]

ASSIGNMENT_SAMPLE_PROMPT = (
    "For my MCP assignment demo: search the web for 5 high-energy Bollywood workout songs, "
    "save them as an energetic mood playlist in the local journal with a short note explaining "
    "why they fit that mood, then open the Prefab vibe board dashboard for that playlist."
)


@dataclass
class SessionCache:
    tracks: list[dict[str, Any]] = field(default_factory=list)
    query: str | None = None


@dataclass
class AgentRun:
    page: PrefabApp | None = None
    tools_called: list[str] = field(default_factory=list)
    assistant_summary: str = ""
    redirect_url: str | None = None
    last_playlist_index: str | None = None


@dataclass
class _RunState:
    cache: SessionCache
    user_prompt: str = ""
    tools_called: list[str] = field(default_factory=list)
    redirect_url: str | None = None
    last_created_playlist_id: str | None = None
    last_playlist_index: str | None = None
    last_fetch_tracks: list[dict[str, Any]] | None = None
    last_fetch_query: str | None = None
    last_playlists: list[dict[str, Any]] | None = None
    assistant_summary: str = ""


def _wants_vibe_board(prompt: str) -> bool:
    lower = prompt.lower()
    return any(
        phrase in lower
        for phrase in (
            "vibe board",
            "prefab",
            "dashboard",
            "open the",
            "show the",
            "show vibe",
            "open vibe",
            "assignment",
        )
    )


def _set_vibe_redirect(state: _RunState) -> None:
    if state.last_playlist_index:
        state.redirect_url = f"/vibe-board?id={state.last_playlist_index}"
    else:
        state.redirect_url = "/vibe-board"


def _client() -> anthropic.AsyncAnthropic:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY is not set in .env")
    return anthropic.AsyncAnthropic(api_key=api_key)


def _context_block(cache: SessionCache, playlists: list[dict[str, Any]]) -> str:
    payload: dict[str, Any] = {"session_cache": {}, "saved_playlists": []}
    if cache.tracks:
        payload["session_cache"] = {
            "last_fetch_query": cache.query,
            "track_count": len(cache.tracks),
            "tracks": cache.tracks,
        }
    payload["saved_playlists"] = [
        {
            "index": index,
            "name": entry.get("name"),
            "playlist_id": entry.get("playlist_id"),
            "mood": entry.get("mood"),
            "track_count": len(entry.get("tracks") or []),
        }
        for index, entry in enumerate(playlists, start=1)
    ]
    return json.dumps(payload, indent=2)


async def _execute_tool(name: str, arguments: dict[str, Any], state: _RunState) -> Any:
    logger.info("Claude chose tool %s args=%s", name, arguments)
    if name != "show_vibe_board":
        state.tools_called.append(name)

    if name == "fetch_trending_tracks":
        result = await call_tool(name, arguments)
        tracks = result if isinstance(result, list) else []
        state.last_fetch_tracks = tracks
        state.last_fetch_query = str(arguments.get("query") or "")
        state.cache.tracks = tracks
        state.cache.query = state.last_fetch_query
        return tracks

    if name == "manage_mood_playlist":
        result = await call_tool(name, arguments)
        if isinstance(result, dict):
            if result.get("playlists") is not None:
                state.last_playlists = result["playlists"]
            if result.get("playlist"):
                state.last_playlists = None
                if arguments.get("action") == "create":
                    created = result["playlist"]
                    state.last_created_playlist_id = created.get("playlist_id")
                    listed = await call_tool("manage_mood_playlist", {"action": "list"})
                    from vibe_board_ui import playlist_index

                    if state.last_created_playlist_id:
                        idx = playlist_index(listed.get("playlists") or [], state.last_created_playlist_id)
                        if idx:
                            state.last_playlist_index = idx
                    if state.last_playlist_index and _wants_vibe_board(state.user_prompt):
                        _set_vibe_redirect(state)
        return result

    if name == "show_vibe_board":
        # Web app renders /vibe-board — do NOT call MCP Prefab (avoids inline UI in /run response)
        state.tools_called.append(name)
        pid = arguments.get("playlist_id") or state.last_created_playlist_id
        if pid and not state.last_playlist_index:
            listed = await call_tool("manage_mood_playlist", {"action": "list"})
            from vibe_board_ui import playlist_index

            idx = playlist_index(listed.get("playlists") or [], str(pid))
            if idx:
                state.last_playlist_index = idx
        _set_vibe_redirect(state)
        return {"status": "redirect_to_vibe_board", "url": state.redirect_url}

    raise ValueError(f"Unknown tool: {name}")


async def run_prompt(user_prompt: str, cache: SessionCache) -> AgentRun:
    """Let Claude decide and execute MCP tool calls for a natural-language request."""
    client = _client()
    model = os.getenv("CLAUDE_MODEL", DEFAULT_MODEL)
    state = _RunState(cache=cache, user_prompt=user_prompt.strip())

    listed = await call_tool("manage_mood_playlist", {"action": "list"})
    playlists = listed.get("playlists") or []

    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": f"Session context:\n{_context_block(cache, playlists)}\n\nUser request:\n{user_prompt.strip()}",
        }
    ]

    for turn in range(MAX_TURNS):
        logger.info("Claude agent turn %s", turn + 1)
        response = await client.messages.create(
            model=model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=TOOL_DEFINITIONS,
            messages=messages,
        )

        text_parts: list[str] = []
        tool_uses: list[Any] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_uses.append(block)

        if text_parts:
            state.assistant_summary = "\n".join(text_parts).strip()

        if response.stop_reason == "end_turn" and not tool_uses:
            break

        if not tool_uses:
            if response.stop_reason == "end_turn":
                break
            continue

        messages.append({"role": "assistant", "content": response.content})

        tool_results: list[dict[str, Any]] = []
        for tool_use in tool_uses:
            if state.redirect_url:
                break
            try:
                result = await _execute_tool(tool_use.name, tool_use.input, state)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_use.id,
                        "content": json.dumps(result, default=str),
                    }
                )
            except Exception as exc:
                logger.error("Tool %s failed: %s", tool_use.name, exc)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_use.id,
                        "content": f"Error: {exc}",
                        "is_error": True,
                    }
                )
            if state.redirect_url:
                break

        if tool_results:
            messages.append({"role": "user", "content": tool_results})

        if state.redirect_url:
            logger.info("Redirect after show_vibe_board → %s", state.redirect_url)
            break

    from ui import agent_result_page, playlists_page, tracks_page

    if state.redirect_url:
        return AgentRun(
            redirect_url=state.redirect_url,
            tools_called=state.tools_called,
            assistant_summary=state.assistant_summary,
            last_playlist_index=state.last_playlist_index,
        )

    # Fallback: created playlist + user asked for vibe board but show_vibe_board was skipped
    if state.last_playlist_index and _wants_vibe_board(user_prompt):
        if "manage_mood_playlist" in state.tools_called or "fetch_trending_tracks" in state.tools_called:
            return AgentRun(
                redirect_url=f"/vibe-board?id={state.last_playlist_index}",
                tools_called=state.tools_called,
                assistant_summary=state.assistant_summary,
                last_playlist_index=state.last_playlist_index,
            )

    if state.last_fetch_tracks is not None and "manage_mood_playlist" not in state.tools_called:
        page = tracks_page(
            state.last_fetch_tracks,
            tag=state.last_fetch_query or "Claude search",
            next_command=(
                "Save tracks 1, 3, and 5 from the cached list as a happy mood playlist "
                "with notes, then show the Prefab vibe board."
            ),
        )
    elif state.last_playlists is not None:
        page = playlists_page(state.last_playlists, status=state.assistant_summary or None)
    else:
        page = agent_result_page(
            user_prompt,
            state.assistant_summary or "Done.",
            state.tools_called,
        )

    return AgentRun(
        page=page,
        tools_called=state.tools_called,
        assistant_summary=state.assistant_summary,
    )
