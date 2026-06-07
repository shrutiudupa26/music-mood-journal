"""In-app YouTube embed player (full tracks, no Spotify previews).

Uses the YouTube IFrame Player API so we can detect, in the browser, when a
video is blocked from embedded playback (onError 101/150 — "playback on other
sites disabled"). Such blocks are NOT detectable server-side (oEmbed returns
200 and InnerTube needs bot-verification), so the player tries several
candidate video IDs and auto-skips any that error, falling back to a
"Watch on YouTube" thumbnail only if every candidate fails.
"""

from __future__ import annotations

import json
from urllib.parse import quote_plus

from youtube_resolve import youtube_video_id, youtube_watch_url

# Permissions / sandbox the YouTube IFrame player needs inside the Prefab iframe.
PLAYER_ALLOW = (
    "accelerometer; autoplay; clipboard-write; encrypted-media; "
    "fullscreen; picture-in-picture; web-share"
)
PLAYER_SANDBOX = (
    "allow-scripts allow-same-origin allow-presentation allow-popups "
    "allow-popups-to-escape-sandbox"
)


def youtube_search_url(name: str, artist: str) -> str:
    query = quote_plus(f"{name} {artist} official".strip())
    return f"https://www.youtube.com/results?search_query={query}"


def watch_link(url: str) -> str | None:
    """Direct YouTube watch page — opens in a new tab if embed is blocked."""
    return youtube_watch_url(url)


def embed_src(url: str, *, name: str = "", artist: str = "") -> str | None:
    """Single nocookie embed src (used as a simple fallback)."""
    video_id = youtube_video_id(url)
    if not video_id:
        return None
    return f"https://www.youtube-nocookie.com/embed/{video_id}?rel=0&modestbranding=1"


def player_app_html(
    video_ids: list[str],
    *,
    name: str = "",
    artist: str = "",
    watch_url: str | None = None,
) -> str | None:
    """Self-contained IFrame-API player.

    Verifies candidates HIDDEN behind a clean loading state and reveals the
    player only once a candidate actually cues — so YouTube's raw "Video
    unavailable" screen is never shown. If every candidate is blocked, a
    polished thumbnail card with a Watch-on-YouTube button is shown instead.
    """
    ids = [v for v in (video_ids or []) if v and len(v) == 11]
    if not ids:
        return None

    title = name or "this track"
    sub = artist or ""
    fallback = watch_url or f"https://www.youtube.com/watch?v={ids[0]}"
    ids_json = json.dumps(ids)
    poster = f"https://i.ytimg.com/vi/{ids[0]}/hqdefault.jpg"

    return f"""<!doctype html>
<html>
<head><meta charset="utf-8" />
<style>
  :root {{ --r: 12px; }}
  html, body {{ margin:0; height:100%; background:#0f0f12;
    font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; }}
  #stage {{ position:relative; width:100%; height:220px; border-radius:var(--r); overflow:hidden; }}
  #player {{ width:100%; height:100%; border:0; opacity:0; transition:opacity .25s ease; }}
  #player.ready {{ opacity:1; }}

  /* loading overlay */
  #loading {{ position:absolute; inset:0; display:flex; flex-direction:column; gap:10px;
    align-items:center; justify-content:center; color:#e8e8ef;
    background:linear-gradient(135deg,#1b1b22,#2a2230); text-align:center; padding:14px; }}
  #loading.hidden {{ display:none; }}
  .spinner {{ width:30px; height:30px; border:3px solid rgba(255,255,255,.18);
    border-top-color:#ff5c5c; border-radius:50%; animation:spin .8s linear infinite; }}
  @keyframes spin {{ to {{ transform:rotate(360deg); }} }}
  #loading .t {{ font-size:14px; font-weight:600; }}
  #loading .s {{ font-size:12px; color:#a9a9b8; }}

  /* graceful fallback card */
  #fallback {{ position:absolute; inset:0; display:none; text-decoration:none; }}
  #fallback.show {{ display:block; }}
  #fallback img {{ width:100%; height:100%; object-fit:cover; filter:brightness(.45); }}
  #fallback .cta {{ position:absolute; inset:0; display:flex; flex-direction:column; gap:10px;
    align-items:center; justify-content:center; color:#fff; text-align:center; padding:14px; }}
  #fallback .t {{ font-size:15px; font-weight:700; }}
  #fallback .s {{ font-size:12px; color:#d9d9e3; }}
  #fallback .btn {{ margin-top:4px; font-size:13px; font-weight:600; color:#fff;
    background:#ff0000; padding:8px 16px; border-radius:22px; display:inline-flex; gap:6px; align-items:center; }}
</style>
</head>
<body>
  <div id="stage">
    <div id="player"></div>
    <div id="loading">
      <div class="spinner"></div>
      <div class="t">Loading player…</div>
      <div class="s">{sub}</div>
    </div>
    <a id="fallback" href="{fallback}" target="_blank" rel="noopener">
      <img src="{poster}" alt="" />
      <span class="cta">
        <span class="t">{title}</span>
        <span class="s">In-app preview unavailable for this upload</span>
        <span class="btn">▶ Watch on YouTube</span>
      </span>
    </a>
  </div>
<script>
(function () {{
  var ids = {ids_json};
  var idx = 0, player = null, revealed = false, done = false;

  function el(id) {{ return document.getElementById(id); }}

  function reveal() {{
    if (done) return;
    revealed = true; done = true;
    el('loading').classList.add('hidden');
    el('player').classList.add('ready');
  }}

  function showFallback() {{
    if (done) return;
    done = true;
    el('loading').classList.add('hidden');
    el('player').style.display = 'none';
    el('fallback').classList.add('show');
  }}

  function tryNext() {{
    idx += 1;
    if (idx < ids.length && player) {{
      player.cueVideoById(ids[idx]);
    }} else {{
      showFallback();
    }}
  }}

  window.onYouTubeIframeAPIReady = function () {{
    player = new YT.Player('player', {{
      height: '220', width: '100%',
      host: 'https://www.youtube-nocookie.com',
      videoId: ids[0],
      playerVars: {{ rel: 0, modestbranding: 1, playsinline: 1, autoplay: 0 }},
      events: {{
        onStateChange: function (e) {{
          // CUED (5) or PLAYING (1) => this candidate works: reveal it.
          if (e.data === 5 || e.data === 1) reveal();
        }},
        onError: function (e) {{
          // 101/150 embedding disabled, 100 removed/private, 2 bad id, 5 html5, 153.
          if (!revealed) tryNext();
        }}
      }}
    }});
  }};

  // Safety net: if the API never calls back (e.g. sandbox quirk), reveal anyway.
  setTimeout(function () {{ if (!done) reveal(); }}, 9000);

  var tag = document.createElement('script');
  tag.src = 'https://www.youtube.com/iframe_api';
  document.head.appendChild(tag);
}})();
</script>
</body>
</html>"""
