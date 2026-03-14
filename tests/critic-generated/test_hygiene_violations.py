"""
Code Hygiene Critic Tests - Inline styles, hardcoded values, config extraction.

CLAUDE.md Rule: "Streamline and optimize codebase for efficiency and simplicity;
aim to reduce net code"

These tests detect hygiene violations in the SEAC system.
"""
import re
import pytest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent.parent.parent / "scripts"
NOTEBOOKS_DIR = Path(__file__).parent.parent.parent / "notebooks"


def _read_script(name: str) -> str:
    return (SCRIPTS_DIR / name).read_text()


def _read_notebook(name: str) -> str:
    return (NOTEBOOKS_DIR / name).read_text()


# ---------------------------------------------------------------------------
# HYG-01: Inline styles in Marimo notebook
# ---------------------------------------------------------------------------
class TestInlineStyles:
    """HTML in Marimo notebooks should use CSS classes, not inline styles."""

    def test_no_inline_styles_in_viewer(self):
        """
        Hygiene: live_collaboration_viewer.py contains extensive inline CSS
        via style= attributes in HTML strings (lines 80-109). These should
        be extracted to a CSS class or <style> block at minimum.
        """
        src = _read_notebook("live_collaboration_viewer.py")
        # Count inline style attributes in HTML strings
        style_count = len(re.findall(r'style="[^"]{20,}"', src))
        assert style_count <= 2, (
            f"live_collaboration_viewer.py has {style_count} inline style "
            "attributes with 20+ chars each. Extract to CSS classes."
        )

    def test_no_hardcoded_colors_in_viewer(self):
        """
        Hygiene: Hardcoded hex colors (#2d2d2d, #ff6b6b, etc.) scattered
        through the viewer. Should use CSS custom properties or a theme dict.
        """
        src = _read_notebook("live_collaboration_viewer.py")
        hex_colors = re.findall(r'#[0-9a-fA-F]{6}', src)
        assert len(hex_colors) <= 3, (
            f"live_collaboration_viewer.py has {len(hex_colors)} hardcoded "
            f"hex colors: {hex_colors[:5]}. Use a theme dict or CSS vars."
        )


# ---------------------------------------------------------------------------
# HYG-02: Hardcoded file paths
# ---------------------------------------------------------------------------
class TestHardcodedPaths:
    """File paths should be configurable, not hardcoded."""

    def test_no_absolute_user_paths_in_scripts(self):
        """
        Hygiene: Multiple scripts hardcode /Users/englund/Projects/... paths.
        These break on any other machine. Use relative paths or env vars.
        """
        violations = []
        for name in ["seac_collaborative_session.py", "seac_orchestrator.py",
                      "seac_smart_worker.py", "seac_discord_bot.py"]:
            src = _read_script(name)
            matches = re.findall(r'/Users/englund/[^\s\'"]+', src)
            if matches:
                violations.append((name, matches))

        assert len(violations) == 0, (
            f"Hardcoded user paths in {len(violations)} files: "
            f"{[(n, p[:2]) for n, p in violations]}. "
            "Use Path(__file__).parent or env vars."
        )

    def test_viewer_no_hardcoded_session_path(self):
        """
        Hygiene: live_collaboration_viewer.py hardcodes the session file
        path as an absolute path. Should be relative to notebook location.
        """
        src = _read_notebook("live_collaboration_viewer.py")
        has_absolute = bool(re.search(r'Path\s*\(\s*"/Users/', src))
        assert not has_absolute, (
            "Viewer hardcodes absolute path to session file. "
            "Use Path(__file__).parent / 'live_session.json' instead."
        )


# ---------------------------------------------------------------------------
# HYG-03: Missing __all__ exports
# ---------------------------------------------------------------------------
class TestModuleExports:
    """Modules should declare __all__ for clean imports."""

    @pytest.mark.parametrize("filename", [
        "seac_collaborative_session.py",
        "seac_orchestrator.py",
        "seac_smart_worker.py",
    ])
    def test_module_has_all_declaration(self, filename):
        """
        Hygiene: Modules should declare __all__ to make their public API
        explicit and enable safe star-imports.
        """
        src = _read_script(filename)
        assert "__all__" in src, (
            f"{filename} has no __all__ declaration. "
            "Define __all__ to make public API explicit."
        )


# ---------------------------------------------------------------------------
# HYG-04: Inconsistent string formatting
# ---------------------------------------------------------------------------
class TestStringFormatting:
    """Use consistent string formatting (f-strings preferred)."""

    @pytest.mark.parametrize("filename", [
        "seac_collaborative_session.py",
        "seac_orchestrator.py",
        "seac_smart_worker.py",
    ])
    def test_no_percent_formatting(self, filename):
        """
        Hygiene: Use f-strings consistently, not mixed % formatting.
        """
        src = _read_script(filename)
        # Look for old-style % formatting
        percent_formats = re.findall(r'%[sd]\b|%\([a-z_]+\)[sd]', src)
        assert len(percent_formats) == 0, (
            f"{filename} uses old-style % formatting {len(percent_formats)} times. "
            "Use f-strings for consistency."
        )


# ---------------------------------------------------------------------------
# HYG-05: Shared config module missing
# ---------------------------------------------------------------------------
class TestSharedConfig:
    """Common configuration should live in a shared module."""

    def test_shared_config_module_exists(self):
        """
        Hygiene: There should be a seac_config.py or similar shared module
        for Neo4j URIs, API endpoints, model names, output dirs, etc.
        """
        config_candidates = [
            SCRIPTS_DIR / "seac_config.py",
            SCRIPTS_DIR / "seac_common.py",
            SCRIPTS_DIR / "config.py",
            SCRIPTS_DIR / "shared.py",
        ]
        has_config = any(f.exists() for f in config_candidates)
        assert has_config, (
            "No shared config module found. Create seac_config.py with: "
            "NEO4J_URI, ANTHROPIC_MODEL, OUTPUT_DIR, API_TIMEOUT, etc."
        )

    def test_shared_api_module_exists(self):
        """
        Hygiene: Claude API and Discord API helpers are duplicated.
        Should exist in a shared module.
        """
        api_candidates = [
            SCRIPTS_DIR / "seac_api.py",
            SCRIPTS_DIR / "seac_common.py",
            SCRIPTS_DIR / "api_helpers.py",
        ]
        has_api = any(f.exists() for f in api_candidates)
        assert has_api, (
            "No shared API helper module found. Create seac_api.py with: "
            "call_claude(), send_discord(), get_neo4j_driver()"
        )
