"""
Security Critic Tests - OWASP, injection, auth, credential handling.

CLAUDE.md Rule: "Be careful not to introduce security vulnerabilities such as
command injection, XSS, SQL injection, and other OWASP top 10 vulnerabilities."

These tests detect security violations in the SEAC multi-agent system.
"""
import ast
import re
import pytest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent.parent.parent / "scripts"


def _read(name: str) -> str:
    return (SCRIPTS_DIR / name).read_text()


# ---------------------------------------------------------------------------
# SEC-01: Hardcoded credentials / connection strings
# ---------------------------------------------------------------------------
class TestHardcodedCredentials:
    """No credentials or connection URIs should be hardcoded in source."""

    @pytest.mark.parametrize("filename", [
        "seac_collaborative_session.py",
        "seac_discord_bot.py",
        "seac_orchestrator.py",
        "seac_smart_worker.py",
    ])
    def test_no_hardcoded_neo4j_uri(self, filename):
        """
        Security: Neo4j Aura URIs like 'neo4j+s://675decc8...' must not be
        hardcoded. Use env vars exclusively with no default fallback URIs.
        """
        src = _read(filename)
        # Match neo4j+s:// URIs used as default values
        matches = re.findall(r'neo4j\+s://[a-z0-9]+\.databases\.neo4j\.io', src)
        assert len(matches) == 0, (
            f"{filename} hardcodes Neo4j URI: {matches}. "
            "Use os.getenv() without a production URI as default."
        )

    @pytest.mark.parametrize("filename", [
        "seac_collaborative_session.py",
        "seac_discord_bot.py",
        "seac_orchestrator.py",
        "seac_smart_worker.py",
    ])
    def test_no_api_key_in_source(self, filename):
        """Security: API keys must never appear as string literals."""
        src = _read(filename)
        # Look for anything that looks like a key value (sk-..., xox-..., etc.)
        key_patterns = [
            r'sk-[a-zA-Z0-9]{20,}',
            r'xox[bpsa]-[a-zA-Z0-9-]+',
            r'ghp_[a-zA-Z0-9]{36}',
        ]
        for pat in key_patterns:
            matches = re.findall(pat, src)
            assert len(matches) == 0, (
                f"{filename} contains what looks like a hardcoded API key: {matches[0][:20]}..."
            )


# ---------------------------------------------------------------------------
# SEC-02: Bare except swallows errors silently
# ---------------------------------------------------------------------------
class TestBareExcept:
    """Bare except: clauses can hide security-critical errors."""

    def test_no_bare_except_in_collaborative_session(self):
        """
        Security: seac_collaborative_session.py line 187 has `except:` which
        catches SystemExit, KeyboardInterrupt, and hides JSON parse failures.
        Must use `except (json.JSONDecodeError, ValueError):` instead.
        """
        src = _read("seac_collaborative_session.py")
        tree = ast.parse(src)
        bare_excepts = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                bare_excepts.append(node.lineno)
        assert len(bare_excepts) == 0, (
            f"Bare except: at lines {bare_excepts}. "
            "Use specific exception types to avoid swallowing security errors."
        )


# ---------------------------------------------------------------------------
# SEC-03: Command injection via subprocess
# ---------------------------------------------------------------------------
class TestCommandInjection:
    """Subprocess calls must not interpolate user input."""

    def test_collab_command_no_shell_injection(self):
        """
        Security: The !collab Discord command passes user description to
        subprocess.Popen as a command argument. If description contains
        shell metacharacters, this could be exploited.
        Must use shlex.quote() or validate input.
        """
        src = _read("seac_discord_bot.py")
        # Check that subprocess.Popen is NOT called with shell=True
        assert "shell=True" not in src, (
            "seac_discord_bot.py uses shell=True in subprocess call — "
            "command injection risk from Discord user input"
        )
        # Even without shell=True, user input goes directly as argv
        # Check if any sanitization exists
        has_shlex = "shlex" in src
        has_sanitize = "sanitize" in src.lower() or "escape" in src.lower()
        has_validation = re.search(r'if\s+not\s+.*\.isalnum', src)
        assert has_shlex or has_sanitize or has_validation, (
            "seac_discord_bot.py passes Discord user input directly to "
            "subprocess without sanitization. Use shlex.quote() or validate."
        )


# ---------------------------------------------------------------------------
# SEC-04: Error messages leak internal paths
# ---------------------------------------------------------------------------
class TestInformationLeakage:
    """Error responses must not leak server internals to Discord users."""

    def test_no_internal_paths_in_discord_responses(self):
        """
        Security: Discord bot responses should not expose internal file paths
        like /Users/englund/... to end users.
        """
        src = _read("seac_discord_bot.py")
        # Find strings sent via ctx.reply or message.reply that contain paths
        reply_pattern = re.findall(
            r'(?:ctx\.reply|message\.reply|await.*send)\s*\(\s*f?"([^"]*)"',
            src
        )
        for reply_str in reply_pattern:
            assert "/Users/" not in reply_str, (
                f"Discord response leaks internal path: '{reply_str[:80]}'"
            )

    def test_error_responses_dont_leak_stack_traces(self):
        """
        Security: The smart_worker prints full tracebacks. If these go to
        Discord, they leak internals. Verify traceback.print_exc() output
        doesn't get sent to Discord.
        """
        src = _read("seac_smart_worker.py")
        has_traceback = "traceback.print_exc()" in src
        # If traceback is used, ensure it's only to stdout, not Discord
        if has_traceback:
            # Check that send_discord is not called in the same except block
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    handler_src = ast.get_source_segment(src, node) or ""
                    if "traceback" in handler_src and "send_discord" in handler_src:
                        pytest.fail(
                            "smart_worker sends traceback info to Discord — "
                            "leaks internal server state to users"
                        )


# ---------------------------------------------------------------------------
# SEC-05: No rate limiting on API calls
# ---------------------------------------------------------------------------
class TestRateLimiting:
    """External API calls need rate limiting to prevent abuse."""

    def test_discord_bot_has_rate_limiting(self):
        """
        Security: The Discord bot creates Neo4j contracts on every matching
        message with no rate limit. A user could spam and create hundreds
        of contracts.
        """
        src = _read("seac_discord_bot.py")
        rate_limit_indicators = [
            "cooldown", "rate_limit", "throttle", "commands.cooldown",
            "bucket", "last_request", "time.time"
        ]
        has_rate_limit = any(ind in src for ind in rate_limit_indicators)
        assert has_rate_limit, (
            "seac_discord_bot.py has no rate limiting on contract creation. "
            "A user could spam !request to create unlimited Neo4j nodes."
        )


# ---------------------------------------------------------------------------
# SEC-06 (Round 2): Silent exception swallowing in shared API
# ---------------------------------------------------------------------------
class TestSilentExceptionSwallowing:
    """Exception handlers must not silently discard errors."""

    def test_seac_api_no_silent_except_pass(self):
        """
        Security (Round 2): seac_api.py:185 has `except Exception: pass`
        in send_discord(). This silently swallows ALL errors including
        authentication failures, permission errors, and network issues.
        At minimum, errors should be logged.
        """
        src = _read("seac_api.py")
        tree = ast.parse(src)

        silent_handlers = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                # Check if body is just `pass`
                if (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
                    silent_handlers.append(node.lineno)

        assert len(silent_handlers) == 0, (
            f"seac_api.py has silent `except: pass` at lines {silent_handlers}. "
            "Discord delivery failures should be logged, not silently swallowed."
        )


# ---------------------------------------------------------------------------
# SEC-07 (Round 2): Shared API module coverage
# ---------------------------------------------------------------------------
class TestSharedApiSecurity:
    """The new shared API module must also be checked for security."""

    def test_seac_api_no_hardcoded_uris(self):
        """Security (Round 2): seac_api.py should not hardcode any URIs."""
        src = _read("seac_api.py")
        neo4j_uris = re.findall(r'neo4j\+s://[a-z0-9]+\.databases\.neo4j\.io', src)
        assert len(neo4j_uris) == 0, (
            f"seac_api.py hardcodes Neo4j URI: {neo4j_uris}"
        )

    def test_seac_config_no_hardcoded_uris(self):
        """Security (Round 2): seac_config.py should not hardcode any URIs."""
        src = _read("seac_config.py")
        neo4j_uris = re.findall(r'neo4j\+s://[a-z0-9]+\.databases\.neo4j\.io', src)
        assert len(neo4j_uris) == 0, (
            f"seac_config.py hardcodes Neo4j URI: {neo4j_uris}"
        )
