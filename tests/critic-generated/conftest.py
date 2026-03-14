"""Shared fixtures for critic-generated tests."""
import pytest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent.parent.parent / "scripts"
NOTEBOOKS_DIR = Path(__file__).parent.parent.parent / "notebooks"
PROJECT_ROOT = Path(__file__).parent.parent.parent

SEAC_FILES = {
    "collaborative_session": SCRIPTS_DIR / "seac_collaborative_session.py",
    "discord_bot": SCRIPTS_DIR / "seac_discord_bot.py",
    "orchestrator": SCRIPTS_DIR / "seac_orchestrator.py",
    "smart_worker": SCRIPTS_DIR / "seac_smart_worker.py",
    "viewer": NOTEBOOKS_DIR / "live_collaboration_viewer.py",
}


@pytest.fixture
def seac_sources():
    """Return dict of SEAC source file contents."""
    sources = {}
    for name, path in SEAC_FILES.items():
        if path.exists():
            sources[name] = path.read_text()
    return sources


@pytest.fixture
def session_json():
    """Return parsed live_session.json if it exists."""
    import json
    session_file = NOTEBOOKS_DIR / "live_session.json"
    if session_file.exists():
        return json.loads(session_file.read_text())
    return None
