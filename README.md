# 🎵 Music Mood Journal

A natural-language music journaling app built on the **Model Context Protocol (MCP)**. You type a request in plain English ("search the web for 5 energetic Bollywood workout songs, save them as a playlist, and show the vibe board"), and a **Claude agent decides which MCP tools to call**, in what order, with what arguments — then renders the result as an interactive **Prefab UI vibe board** with in-app YouTube playback.

---

## ✨ Features

- **Natural-language command box** — describe what you want; you never pick tools manually.
- **Claude-driven tool orchestration** — Claude reads your prompt and chains the MCP tools itself (search → save → visualize).
- **Live web search for songs** — tracks are discovered via Claude's web-search API, including approximate YouTube view counts.
- **Mood playlists with full CRUD** — create, read, update, delete, and list playlists, persisted to a local JSON file.
- **Five moods**, each with its own color and emoji: `happy` 😊 · `sad` ❤️ · `energetic` ⚡ · `chill` 🌿 · `focused` 🎯.
- **Auto-generated creative playlist names** — Claude names each playlist (e.g. "⚡ Thunder Circuit") and guarantees uniqueness.
- **Robust YouTube resolution** — instead of trusting hallucinated links, the app scrapes YouTube's real search results, verifies each video via the oEmbed endpoint, matches the title, and **rejects compilations/jukeboxes by duration** (anything over 12 minutes).
- **In-app player with graceful fallback** — a client-side YouTube IFrame player cycles through candidate videos, auto-skips any that block embedding, and shows a polished "Watch on YouTube" thumbnail card if none can play (never YouTube's raw error screen).
- **Interactive vibe board** — a Prefab UI dashboard with a 2-up card grid, per-track popularity bars, a popularity histogram, total/average plays, and a computed **vibe score**.

### How the vibe score is calculated

The vibe score (5–100) combines playlist size and popularity:

- **Count factor** — up to 45 points, scaling toward a 10-track playlist.
- **Play factor** — up to 55 points, based on average plays per track (saturating at ~500k average).

This is why playlists with real YouTube view counts score higher than sparse or low-view ones.

---

## 🏗️ Architecture

The system runs as **two processes**:

```
┌─────────────────────────┐         ┌──────────────────────────────┐
│  Web app (webapp.py)    │  MCP    │  MCP server (server.py)      │
│  Starlette + Prefab UI  │ ──────▶ │  FastMCP, 3 tools            │
│  Claude agent router    │         │   1. fetch_trending_tracks   │
│  http://127.0.0.1:3000  │         │   2. manage_mood_playlist    │
└─────────────────────────┘         │   3. show_vibe_board         │
                                     │  http://127.0.0.1:8000/mcp   │
                                     └──────────────────────────────┘
```

1. The **web app** serves the command box and renders pages. It hands your prompt to the **Claude agent** (`claude_agent.py`).
2. The Claude agent decides which **MCP tools** to invoke and calls them on the MCP server via `mcp_client.py`.
3. The **MCP server** exposes exactly three tools and persists playlists to `mood_playlists.json`.

### The three MCP tools

| Tool | Purpose |
| --- | --- |
| `fetch_trending_tracks` | Search the internet for real songs via Claude's web-search API. |
| `manage_mood_playlist` | Create / read / update / delete / list playlists in `mood_playlists.json`. |
| `show_vibe_board` | Render the Prefab UI dashboard (MCP App) for a saved playlist. |

---

## 🧰 Tech stack

- **Python 3.10+**
- **[FastMCP](https://github.com/jlowin/fastmcp)** — MCP server + Prefab UI (`fastmcp[apps]`)
- **Anthropic Claude** — agent reasoning + web search (`anthropic`)
- **Starlette + Uvicorn** — the web app HTTP layer
- **httpx**, **python-dotenv**

---

## 🚀 Getting started

### 1. Clone and create a virtual environment

```bash
git clone <your-repo-url>
cd music-mood-journal
python -m venv .venv
```

Activate it:

```bash
# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure your API key

Copy the example env file and add your Anthropic API key:

```bash
cp .env.example .env
```

```ini
ANTHROPIC_API_KEY=sk-ant-...
CLAUDE_MODEL=claude-sonnet-4-6
```

### 4. Run both processes

**Terminal 1 — MCP server (3 tools):**

```bash
fastmcp run server.py --transport streamable-http --port 8000
```

**Terminal 2 — Web app:**

```bash
python webapp.py
```

Then open **http://127.0.0.1:3000** (the web app opens it automatically).

---

## 💬 Usage examples

Paste any of these into the command box:

- **Full demo (uses all 3 tools):**
  > Search the web for 5 high-energy Bollywood workout songs, save them as an energetic mood playlist with a short note explaining why they fit that mood, then open the Prefab vibe board for that playlist.
- Search the web for 10 Bollywood romantic songs.
- From the cached tracks, save songs 1, 3, and 5 as a happy mood playlist with notes, then show the vibe board.
- List all my saved mood playlists.
- Show the vibe board for playlist 1.

When a playlist is created or you ask to see it, the app automatically redirects to `/vibe-board`.

---

## 📁 Project structure

```
music-mood-journal/
├── server.py            # MCP server — defines the 3 tools
├── webapp.py            # Starlette web app (command box + pages)
├── claude_agent.py      # Claude orchestrator: prompt → tool calls
├── claude_search.py     # Claude web search → normalized track list
├── mcp_client.py        # Calls MCP tools from the web app
├── commands.py          # Routes commands + decides redirects
├── youtube_resolve.py   # Scrape + verify YouTube IDs, duration filter
├── player_embed.py      # Self-contained IFrame player with fallback
├── vibe_board_ui.py     # Prefab UI: vibe board, cards, vibe score
├── ui.py                # Prefab shell, nav, command box
├── playlist_names.py    # Creative + unique playlist naming
├── app_style.py         # Global CSS
├── logging_config.py    # Logging setup
├── mcp.json             # MCP server config (for MCP clients)
├── requirements.txt
├── .env.example
└── mood_playlists.json  # Local data store (git-ignored)
```

---

## 🔍 Notes & caveats

- **Two processes are required** — the web app needs the MCP server running at `http://127.0.0.1:8000/mcp`.
- **Playback is YouTube-only and runs in the browser.** Whether a given upload allows embedding is decided client-side; the player auto-skips blocked candidates and falls back to a "Watch on YouTube" card.
- **YouTube resolution uses public search scraping** (no API key). It can break if YouTube changes its result markup. A `RESOLVER_VERSION` bump forces already-saved playlists to re-resolve when the logic improves.
- `mood_playlists.json`, `.env`, `logs/`, and `.venv/` are **git-ignored** — your data and secrets stay local.

---

## 🔐 Environment variables

| Variable | Description | Default |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | Your Anthropic Claude API key (required). | — |
| `CLAUDE_MODEL` | Claude model used by the agent and search. | `claude-sonnet-4-6` |
