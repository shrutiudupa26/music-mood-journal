"""Web app — Claude agent routes prompts to MCP tools and renders Prefab UI.

Start BOTH processes:

  Terminal 1 (MCP server — 3 tools only):
    .venv\\Scripts\\fastmcp.exe run server.py --transport streamable-http --port 8000

  Terminal 2 (Web app — command router + Prefab renderer):
    .venv\\Scripts\\python.exe webapp.py
"""

from __future__ import annotations

import webbrowser

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse
from starlette.routing import Route

from commands import page_playlists, page_trending, page_vibe_board, run_command
from logging_config import setup_logger
from ui import home_page

logger = setup_logger("webapp-http")


def _html(page) -> HTMLResponse:
    return HTMLResponse(page.html())


async def home(request: Request) -> HTMLResponse:
    return _html(home_page())


async def run_cmd(request: Request) -> HTMLResponse | RedirectResponse:
    if request.method == "POST":
        form = await request.form()
        command = str(form.get("command", ""))
    else:
        command = request.query_params.get("command", "")
    logger.info("HTTP /run command=%r", command)
    result = await run_command(command)

    if result.kind == "redirect" and result.redirect_url:
        logger.info("HTTP redirect → %s", result.redirect_url)
        return RedirectResponse(url=result.redirect_url, status_code=303)

    return HTMLResponse(result.page.html() if result.page else "")


async def trending(request: Request) -> HTMLResponse:
    return _html(await page_trending())


async def playlists(request: Request) -> HTMLResponse:
    return _html(await page_playlists())


async def vibe_board(request: Request) -> HTMLResponse:
    playlist_ref = request.query_params.get("id") or request.query_params.get("name")
    return _html(await page_vibe_board(playlist_ref))


app = Starlette(
    routes=[
        Route("/", home),
        Route("/run", run_cmd, methods=["GET", "POST"]),
        Route("/trending", trending),
        Route("/playlists", playlists),
        Route("/vibe-board", vibe_board),
    ],
    debug=True,
)


if __name__ == "__main__":
    url = "http://127.0.0.1:3000"
    print("Web app (MCP client) → http://127.0.0.1:3000")
    print("Requires MCP server at http://127.0.0.1:8000/mcp")
    print("  fastmcp run server.py --transport streamable-http --port 8000")
    webbrowser.open(url)
    uvicorn.run(app, host="127.0.0.1", port=3000)
