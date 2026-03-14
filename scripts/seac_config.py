"""
SEAC shared configuration - single source of truth for all SEAC modules.

All configurable values live here. No hardcoded paths, URIs, or magic
strings in individual modules.
"""
import os
from pathlib import Path

__all__ = (
    "NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD",
    "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "API_TIMEOUT",
    "DISCORD_BOT_TOKEN",
    "PROJECT_ROOT", "SCRIPTS_DIR", "OUTPUT_DIR", "NOTEBOOKS_DIR",
    "SESSION_FILE",
    "POLL_INTERVAL_ORCHESTRATOR", "POLL_INTERVAL_WORKER",
    "PLOT_COLORS", "VIEWER_THEME",
)

# --- Paths (relative to project root) ---
PROJECT_ROOT = Path(__file__).parent.parent
SCRIPTS_DIR = Path(__file__).parent
OUTPUT_DIR = PROJECT_ROOT / "outputs"
NOTEBOOKS_DIR = PROJECT_ROOT / "notebooks"
SESSION_FILE = NOTEBOOKS_DIR / "live_session.json"

# --- Neo4j ---
NEO4J_URI = os.getenv("NEO4J_MARKETPLACE_URI")
NEO4J_USER = os.getenv("NEO4J_MARKETPLACE_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_MARKETPLACE_PASSWORD")

# --- Anthropic ---
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = "claude-sonnet-4-20250514"
API_TIMEOUT = 120.0

# --- Discord ---
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")

# --- Polling intervals (seconds) ---
POLL_INTERVAL_ORCHESTRATOR = 15
POLL_INTERVAL_WORKER = 30

# --- Plot / viewer theme ---
PLOT_COLORS = ['#E74C3C', '#3498DB', '#2ECC71', '#9B59B6', '#F39C12']

VIEWER_THEME = {
    "dialog": {"emoji": "💬", "bg": "#2d2d2d", "fg": "#ffffff"},
    "critique": {"emoji": "⚠️", "bg": "#ff6b6b", "fg": "#ffffff"},
    "question": {"emoji": "❓", "bg": "#4ecdc4", "fg": "#000000"},
    "request_help": {"emoji": "🆘", "bg": "#ffe66d", "fg": "#000000"},
    "code": {"emoji": "💻", "bg": "#1a1a2e", "fg": "#00ff00"},
}
