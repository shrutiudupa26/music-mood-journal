"""Command router — Claude LLM decides which MCP tools to call."""



from __future__ import annotations



from dataclasses import dataclass

from typing import Literal



from claude_agent import SessionCache, run_prompt

from logging_config import setup_logger

from mcp_client import call_tool

from prefab_ui.app import PrefabApp



from ui import error_page, help_page, home_page, playlists_page, vibe_board_page



logger = setup_logger("webapp")



SESSION = SessionCache()





@dataclass

class CommandResult:

    kind: Literal["prefab", "redirect", "error"]

    page: PrefabApp | None = None

    redirect_url: str | None = None





def _redirect_for(prompt: str, tools_called: list[str], last_playlist_index: str | None, redirect_url: str | None) -> str | None:

    if redirect_url:

        return redirect_url

    if not last_playlist_index:

        return None

    if "show_vibe_board" in tools_called:

        return f"/vibe-board?id={last_playlist_index}"

    lower = prompt.lower()

    wants_board = any(

        phrase in lower

        for phrase in ("vibe board", "prefab", "dashboard", "open the", "show the", "assignment")

    )

    created = "manage_mood_playlist" in tools_called and "fetch_trending_tracks" in tools_called

    if wants_board and created:

        return f"/vibe-board?id={last_playlist_index}"

    return None





async def run_command(command: str) -> CommandResult:

    text = command.strip()

    logger.info("PROMPT %r", text)

    if not text:

        return CommandResult("prefab", home_page())



    lower = text.lower()

    if lower in {"help", "?"}:

        return CommandResult("prefab", help_page())



    try:

        result = await run_prompt(text, SESSION)

        logger.info("Claude called tools: %s", " → ".join(result.tools_called) or "(none)")

        redirect = _redirect_for(text, result.tools_called, result.last_playlist_index, result.redirect_url)

        if redirect:

            logger.info("Redirect → %s", redirect)

            return CommandResult("redirect", redirect_url=redirect)

        return CommandResult("prefab", page=result.page)

    except ValueError as exc:

        logger.error("Agent config error: %s", exc)

        return CommandResult("prefab", error_page("Configuration error", str(exc)))

    except RuntimeError as exc:

        logger.error("MCP error: %s", exc)

        return CommandResult("prefab", error_page("MCP error", str(exc)))

    except Exception as exc:

        logger.error("Agent error: %s", exc)

        detail = str(exc)

        if "mood_playlists.json" in detail or "Expecting value" in detail:

            detail = "mood_playlists.json is missing or corrupt. It has been reset — try your command again."

        return CommandResult("prefab", error_page("Agent error", detail))





async def page_trending() -> PrefabApp:

    result = await run_prompt("Search the web for 10 trending songs worldwide.", SESSION)

    if result.redirect_url:

        data = await call_tool("manage_mood_playlist", {"action": "list"})

        return vibe_board_page(data["playlists"])

    return result.page or home_page()





async def page_playlists() -> PrefabApp:

    data = await call_tool("manage_mood_playlist", {"action": "list"})

    return playlists_page(data["playlists"])





async def page_vibe_board(playlist_id: str | None = None) -> PrefabApp:

    data = await call_tool("manage_mood_playlist", {"action": "list"})

    return vibe_board_page(data["playlists"], playlist_id)


