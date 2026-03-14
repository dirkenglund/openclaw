"""
Code Quality Critic Tests - DRY, complexity, coverage, type safety.

CLAUDE.md Rule: "Streamline and optimize codebase for efficiency and simplicity"
CLAUDE.md Rule: "Tests should be efficient to run and run in parallel when possible"

These tests detect code quality violations in the SEAC system.
"""
import ast
import re
import pytest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent.parent.parent / "scripts"


def _read(name: str) -> str:
    return (SCRIPTS_DIR / name).read_text()


# ---------------------------------------------------------------------------
# QUAL-01: DRY violations - duplicated functions
# ---------------------------------------------------------------------------
class TestDRYViolations:
    """Detect copy-pasted code across SEAC modules."""

    def test_call_claude_not_duplicated(self):
        """
        Quality: call_claude() is defined in at least 3 files with nearly
        identical logic. Should be in a shared module.
        """
        files_with_call_claude = []
        for name in ["seac_collaborative_session.py", "seac_orchestrator.py",
                      "seac_smart_worker.py"]:
            src = _read(name)
            if re.search(r'async def call_claude\b|async def call_agent\b', src):
                files_with_call_claude.append(name)

        assert len(files_with_call_claude) <= 1, (
            f"Claude API call function duplicated in {len(files_with_call_claude)} files: "
            f"{files_with_call_claude}. Extract to a shared module."
        )

    def test_send_discord_not_duplicated(self):
        """
        Quality: send_discord() is copy-pasted across orchestrator and
        smart_worker with nearly identical logic.
        """
        files_with_send_discord = []
        for name in ["seac_orchestrator.py", "seac_smart_worker.py",
                      "seac_discord_bot.py"]:
            src = _read(name)
            if "async def send_discord" in src:
                files_with_send_discord.append(name)

        assert len(files_with_send_discord) <= 1, (
            f"send_discord() duplicated in {len(files_with_send_discord)} files: "
            f"{files_with_send_discord}. Extract to shared module."
        )

    def test_neo4j_config_not_duplicated(self):
        """
        Quality: NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD are defined in 4 files.
        Should be in a shared config module.
        """
        files_with_neo4j_config = []
        for name in ["seac_discord_bot.py", "seac_orchestrator.py",
                      "seac_smart_worker.py"]:
            src = _read(name)
            if "NEO4J_URI" in src and "NEO4J_USER" in src:
                files_with_neo4j_config.append(name)

        assert len(files_with_neo4j_config) <= 1, (
            f"Neo4j config duplicated in {len(files_with_neo4j_config)} files: "
            f"{files_with_neo4j_config}. Extract to shared config."
        )


# ---------------------------------------------------------------------------
# QUAL-02: Missing type hints
# ---------------------------------------------------------------------------
class TestTypeAnnotations:
    """Public functions should have return type annotations."""

    @pytest.mark.parametrize("filename", [
        "seac_collaborative_session.py",
        "seac_orchestrator.py",
        "seac_smart_worker.py",
    ])
    def test_public_functions_have_return_types(self, filename):
        """Quality: Public async functions should have return type annotations."""
        src = _read(filename)
        tree = ast.parse(src)

        missing_annotations = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                # Skip private/dunder methods
                if node.name.startswith("_"):
                    continue
                if node.returns is None:
                    missing_annotations.append(node.name)

        # Allow up to 2 missing (e.g., main)
        assert len(missing_annotations) <= 2, (
            f"{filename} has {len(missing_annotations)} public functions "
            f"without return types: {missing_annotations[:5]}"
        )


# ---------------------------------------------------------------------------
# QUAL-03: Magic strings / numbers
# ---------------------------------------------------------------------------
class TestMagicValues:
    """Magic values should be named constants."""

    def test_no_magic_model_strings(self):
        """
        Quality: Model name 'claude-sonnet-4-20250514' appears in multiple
        files. Should be a shared constant MODEL_NAME.
        """
        model_occurrences = []
        for name in ["seac_collaborative_session.py", "seac_orchestrator.py",
                      "seac_smart_worker.py"]:
            src = _read(name)
            models = re.findall(r'"claude-[a-z]+-\d+-\d+"', src)
            if models:
                model_occurrences.append((name, models))

        total = sum(len(m) for _, m in model_occurrences)
        assert total <= 1, (
            f"Model name string appears {total} times across files: "
            f"{model_occurrences}. Define MODEL_NAME constant once."
        )

    def test_no_magic_timeout_values(self):
        """
        Quality: Timeout values (60.0, 120.0, 30.0) scattered across files.
        Should be named constants.
        """
        timeout_files = []
        for name in ["seac_collaborative_session.py", "seac_orchestrator.py",
                      "seac_smart_worker.py"]:
            src = _read(name)
            timeouts = re.findall(r'timeout\s*=\s*\d+\.?\d*', src)
            if len(timeouts) > 0:
                timeout_files.append((name, timeouts))

        total = sum(len(t) for _, t in timeout_files)
        assert total <= 1, (
            f"Timeout magic numbers in {len(timeout_files)} files: {timeout_files}. "
            "Define API_TIMEOUT, POLL_INTERVAL constants."
        )


# ---------------------------------------------------------------------------
# QUAL-04: No-op functions (dead code)
# ---------------------------------------------------------------------------
class TestNoOpFunctions:
    """Functions with `pass` body are dead code and misleading."""

    def test_no_pass_only_functions(self):
        """
        Quality: seac_discord_bot.py has handle_specialist_channel() and
        handle_coordination() that are just `pass`. These are dead code
        pretending to be implemented features.
        """
        src = _read("seac_discord_bot.py")
        tree = ast.parse(src)

        pass_only_funcs = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                # Check if body is just a docstring + pass, or just pass
                body = node.body
                effective_body = [
                    s for s in body
                    if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
                ]
                if len(effective_body) == 1 and isinstance(effective_body[0], ast.Pass):
                    pass_only_funcs.append(node.name)

        assert len(pass_only_funcs) == 0, (
            f"Dead no-op functions: {pass_only_funcs}. "
            "Either implement them or remove them. "
            "No-op handlers create false impression of functionality."
        )


# ---------------------------------------------------------------------------
# QUAL-05: Error handling quality
# ---------------------------------------------------------------------------
class TestErrorHandling:
    """Error handling should be specific and actionable."""

    def test_api_errors_not_swallowed(self):
        """
        Quality: seac_collaborative_session.py returns {"dialog": "[Error: 500]"}
        on API failure (line 190). This swallows the error and the agent
        appears to have spoken. Should raise or return a distinct error type.
        """
        src = _read("seac_collaborative_session.py")
        # Check for error being returned as normal dialog
        has_error_as_dialog = bool(re.search(
            r'return\s*\{["\']dialog["\']\s*:\s*f?["\'].*Error.*["\']', src
        ))
        assert not has_error_as_dialog, (
            "API errors are returned as agent 'dialog' messages, making errors "
            "indistinguishable from real agent speech. Raise an exception or "
            "return a distinct error type."
        )

    def test_json_parse_failure_handling(self):
        """
        Quality: When JSON parsing fails in call_agent(), the raw text is
        returned as dialog. This means broken JSON appears as agent speech
        in the Marimo viewer (confirmed in live_session.json line 20).
        """
        src = _read("seac_collaborative_session.py")
        # The except clause returns raw text as dialog
        has_raw_fallback = bool(re.search(
            r'except.*:\s*\n\s*return\s*\{["\']dialog["\']\s*:\s*text\}', src
        ))
        assert not has_raw_fallback, (
            "JSON parse failure falls back to returning raw text as 'dialog'. "
            "This causes raw JSON to appear in the Marimo viewer as agent speech. "
            "Parse more carefully or show an error indicator."
        )


# ---------------------------------------------------------------------------
# QUAL-06 (Round 2): Parse error flag never checked
# ---------------------------------------------------------------------------
class TestParseErrorHandling:
    """Parse errors must be handled, not just flagged."""

    def test_parse_error_flag_is_actually_checked(self):
        """
        Quality (Round 2): seac_collaborative_session.py sets `_parse_error: True`
        in the response dict when JSON parsing fails, but _process_response()
        never checks this flag. The raw text just becomes dialog.
        """
        src = _read("seac_collaborative_session.py")
        has_flag_set = "_parse_error" in src
        has_flag_checked = bool(re.search(
            r'if\s+.*["\']_parse_error["\']|\.get\s*\(\s*["\']_parse_error["\']',
            src
        ))
        if has_flag_set:
            assert has_flag_checked, (
                "_parse_error flag is set on JSON parse failure but never checked. "
                "Either check it in _process_response() to show an error indicator, "
                "or remove the flag."
            )

    def test_unused_description_parameter(self):
        """
        Quality (Round 2): generate_filter_response_plot() was given a
        'description' parameter but execute_photonics_task() never passes it.
        """
        src = _read("seac_smart_worker.py")
        # Check if description is passed when calling generate_filter_response_plot
        call_pattern = re.findall(
            r'generate_filter_response_plot\s*\([^)]+\)', src
        )
        for call in call_pattern:
            if "description" not in call and "**" not in call:
                pytest.fail(
                    f"generate_filter_response_plot() has 'description' param but "
                    f"it's not passed in call: {call[:80]}"
                )


# ---------------------------------------------------------------------------
# QUAL-07 (Round 2): Inconsistent __all__ format
# ---------------------------------------------------------------------------
class TestConsistentExports:
    """Module exports should use consistent format."""

    def test_all_exports_use_same_format(self):
        """
        Quality (Round 2): Some files use __all__ = (...) (tuple) and
        seac_api.py uses __all__ = [...] (list). Should be consistent.
        """
        formats = {}
        for name in ["seac_api.py", "seac_config.py",
                      "seac_collaborative_session.py", "seac_orchestrator.py",
                      "seac_smart_worker.py"]:
            try:
                src = _read(name)
            except FileNotFoundError:
                continue
            if "__all__" not in src:
                continue
            if "__all__ = (" in src:
                formats[name] = "tuple"
            elif "__all__ = [" in src:
                formats[name] = "list"

        format_values = set(formats.values())
        assert len(format_values) <= 1, (
            f"Inconsistent __all__ formats: {formats}. "
            "Use tuples consistently."
        )
