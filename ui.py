"""Web-app Prefab pages — command box on home; vibe board on /vibe-board only."""

from __future__ import annotations

from typing import Any, Callable
from urllib.parse import quote

from prefab_ui.app import PrefabApp
from prefab_ui.components import (
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
    Code,
    Column,
    Embed,
    Grid,
    H1,
    H3,
    Link,
    Muted,
    P,
    Row,
    Separator,
)
from claude_agent import ASSIGNMENT_SAMPLE_PROMPT
from prefab_ui.components import Text as PrefabText
from vibe_board_ui import (
    display_name,
    render_empty_board,
    render_not_found,
    render_playlist_board,
    render_playlists_overview,
    resolve_playlist,
)

from app_style import APP_CSS

# The command box lives in a sandboxed iframe (Prefab Embed). target="_top"
# + allow-top-navigation lets the POST navigate the whole page so the
# vibe board opens as /vibe-board instead of rendering inside the iframe.
COMMAND_FORM = """
<!doctype html>
<html>
<head><base target="_top" />
<style>
  body { margin:0; font-family: ui-sans-serif, system-ui, sans-serif; }
  .box { display:flex; flex-direction:column; gap:8px; }
  h3 { margin:0; font-size:16px; }
  input { width:100%; box-sizing:border-box; padding:10px 12px; border:1px solid #ccc;
    border-radius:8px; font-size:14px; }
  button { padding:10px 16px; background:#111; color:#fff; border:none; border-radius:8px;
    font-size:14px; cursor:pointer; }
  .hint { margin:0; font-size:13px; color:#666; }
</style>
</head>
<body>
  <div class="box">
    <h3>Command box</h3>
    <form action="/run" method="post" target="_top"
      style="display:flex;flex-direction:column;gap:8px">
      <input name="command" type="text" required
        placeholder="Search the web for 5 energetic Bollywood songs, save as energetic playlist, show vibe board" />
      <button type="submit">Run command</button>
    </form>
    <p class="hint">Claude picks MCP tools — saving a playlist opens the vibe board automatically.</p>
  </div>
</body>
</html>
"""

COMMAND_SANDBOX = (
    "allow-forms allow-same-origin allow-popups "
    "allow-top-navigation allow-top-navigation-by-user-activation"
)


def _prefab(title: str, view) -> PrefabApp:
    return PrefabApp(view=view, title=title, css=[APP_CSS])


def _shell_nav() -> None:
    with Row(gap=3, css_class="nav-row"):
        Link("Home", href="/")
        Link("Vibe Board", href="/vibe-board")
        Link("Playlists", href="/playlists")


def _command_panel() -> None:
    with Column(gap=2, css_class="command-panel"):
        Embed(html=COMMAND_FORM, width="100%", height="170px", sandbox=COMMAND_SANDBOX)


def shell_page(title: str, body: Callable[[], None]) -> PrefabApp:
    with Column(gap=5, css_class="w-full") as view:
        _shell_nav()
        _command_panel()
        Separator()
        body()
    return _prefab(title, view)


def board_page(title: str, body: Callable[[], None]) -> PrefabApp:
    """Vibe board only — no command box (avoids nested scroll/layout bugs)."""
    with Column(gap=4, css_class="w-full") as view:
        with Row(gap=3):
            _shell_nav()
            Link("Run command →", href="/")
        with Column(gap=4, css_class="board-main"):
            body()
    return _prefab(title, view)


def home_page() -> PrefabApp:
    def body() -> None:
        H1("🎵 Music Mood Journal", style={"color": "#9b5de5"})
        Muted("Web app → Claude agent → MCP server → tools.")

    return shell_page("Music Mood Journal", body)


def vibe_board_page(playlists: list[dict[str, Any]], playlist_id: str | None = None) -> PrefabApp:
    def body() -> None:
        if not playlist_id or not str(playlist_id).strip():
            if not playlists:
                render_empty_board()
            else:
                render_playlists_overview(playlists)
        else:
            entry, number = resolve_playlist(playlists, str(playlist_id).strip())
            if entry is None:
                render_not_found(str(playlist_id), playlists)
            else:
                render_playlist_board(entry, playlist_number=number)

    title = "Vibe Board"
    if playlist_id and str(playlist_id).strip():
        entry, number = resolve_playlist(playlists, str(playlist_id).strip())
        if entry:
            title = display_name(entry, index=number)
    return board_page(title, body)


def tracks_page(
    tracks: list[dict[str, Any]],
    *,
    tag: str = "global",
    mood_hint: str | None = None,
    next_command: str | None = None,
) -> PrefabApp:
    def body() -> None:
        H1("Pick your songs", style={"color": "#ff6b35"})
        Muted(f"{len(tracks)} tracks via Claude web search: {tag}")
        with Grid(columns=2, gap=4, css_class="w-full"):
            for rank, track in enumerate(tracks, start=1):
                with Card():
                    with CardHeader():
                        CardTitle(f"#{rank} {track.get('name', '?')}")
                        CardDescription(track.get("artist", "?"))
                    with CardContent():
                        PrefabText(f"Plays: {track.get('playcount', 0):,}")
        cmd = next_command or (
            f"From the cached tracks, save songs 1, 3, and 5 as a {mood_hint or 'happy'} "
            "mood playlist with notes, then open the Prefab vibe board."
        )
        mood = mood_hint or "happy"
        Separator()
        H3("Save your picks")
        P("Use the command box above — e.g. add to playlist #1 or create a new one.")
        with Row(gap=2):
            Link(
                "Save 1,3,5 + vibe board",
                href=f"/run?command={quote(f'From the cached tracks, save songs 1, 3, and 5 as a {mood} mood playlist with notes, then show the Prefab vibe board.')}",
            )
        Muted(f'Example: "{cmd}"')

    return shell_page("Pick Songs", body)


def playlists_page(playlists: list[dict[str, Any]], *, status: str | None = None) -> PrefabApp:
    def body() -> None:
        H1("📋 Playlists", style={"color": "#9b5de5"})
        if status:
            P(status)
        Muted(f"{len(playlists)} saved in mood_playlists.json")
        if not playlists:
            Muted("None yet.")
        else:
            with Grid(columns=2, gap=4, css_class="w-full"):
                for index, entry in enumerate(playlists, start=1):
                    title = display_name(entry, index=index)
                    with Card():
                        with CardHeader():
                            CardTitle(title)
                            CardDescription(
                                f"#{index} · {entry.get('mood', '?').title()} · id {entry.get('playlist_id', '')[:8]}…"
                            )
                        with CardContent():
                            PrefabText(f"{len(entry.get('tracks') or [])} tracks")
                            Link("Open vibe board →", href=f"/vibe-board?id={index}")

    return shell_page("Playlists", body)


def agent_result_page(prompt: str, summary: str, tools_called: list[str]) -> PrefabApp:
    def body() -> None:
        H1("Claude agent", style={"color": "#9b5de5"})
        Muted("Your prompt")
        P(prompt)
        Separator()
        H3("Tools called")
        if tools_called:
            for index, name in enumerate(tools_called, start=1):
                P(f"{index}. {name}")
        else:
            Muted("No MCP tools were called.")
        Separator()
        H3("Summary")
        P(summary or "Done.")

    return shell_page("Agent Result", body)


def help_page() -> PrefabApp:
    def body() -> None:
        H1("Help", style={"color": "#9b5de5"})
        P("Write natural-language prompts in the command box above.")
        Separator()
        P("Assignment (all 3 tools):")
        Code(ASSIGNMENT_SAMPLE_PROMPT)
        Separator()
        P("Add to existing: Add songs 1 and 2 from the cache to playlist Thunder Circuit.")
        P("Delete: Delete playlist Thunder Circuit from my journal.")
        P("Logs: logs/journal.log")

    return shell_page("Help", body)


def error_page(title: str, message: str) -> PrefabApp:
    def body() -> None:
        H1(title, style={"color": "#ff6b35"})
        P(message)

    return shell_page(title, body)
