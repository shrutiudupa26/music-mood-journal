"""Shared web app styling."""

APP_CSS = """
html, body { overflow-x: hidden; background: #fbfbff; }
#root {
  max-width: 72rem;
  margin: 0 auto;
  padding: 1.5rem 1.25rem 3rem;
  overflow-x: hidden;
}
.nav-row a { font-weight: 600; }
.command-panel {
  border-radius: 14px;
  padding: 1rem 1.25rem;
  background: #fafafa;
  border: 1px solid #e8e8e8;
  max-width: 42rem;
}
.board-main {
  width: 100%;
  max-width: 100%;
  overflow-x: hidden;
  border-radius: 20px;
  padding: 1.5rem 1.75rem;
  background: linear-gradient(135deg, #f3eeff 0%, #fff4ec 55%, #ecfff8 100%);
  border: 1px solid rgba(155, 93, 229, 0.15);
  box-shadow: 0 8px 32px rgba(80, 40, 120, 0.08);
}
.vibe-metrics { width: 100%; max-width: 100%; }
.vibe-track-grid { width: 100%; max-width: 100%; }
"""
