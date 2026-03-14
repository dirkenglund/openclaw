"""
Performance Critic Tests - Memory, N+1, algorithms, resource management.

CLAUDE.md Rule: "Always run tests in containers with --memory=4g limit"
CLAUDE.md Rule: "Add timeout = 30 to pyproject.toml for all projects"

These tests detect performance violations in the SEAC system.
"""
import ast
import re
import pytest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent.parent.parent / "scripts"


def _read(name: str) -> str:
    return (SCRIPTS_DIR / name).read_text()


# ---------------------------------------------------------------------------
# PERF-01: Neo4j N+1 query pattern
# ---------------------------------------------------------------------------
class TestNeo4jQueryPatterns:
    """Detect N+1 query patterns in Neo4j usage."""

    def test_smart_worker_no_n_plus_one(self):
        """
        Performance: seac_smart_worker.py queries contracts in a loop, then
        makes ANOTHER query per contract to update status. This is N+1.
        Should use UNWIND or batch updates.
        """
        src = _read("seac_smart_worker.py")
        tree = ast.parse(src)

        # Find for-loops that contain session.run calls
        for node in ast.walk(tree):
            if isinstance(node, ast.For):
                for_src = ast.get_source_segment(src, node) or ""
                session_runs = for_src.count("session.run")
                if session_runs >= 2:
                    pytest.fail(
                        f"N+1 query pattern: for-loop at line {node.lineno} "
                        f"contains {session_runs} session.run() calls. "
                        "Use UNWIND or batch the queries."
                    )

    def test_orchestrator_no_n_plus_one(self):
        """
        Performance: seac_orchestrator.py creates subtasks one-at-a-time in
        a loop (lines 188-209). Should use UNWIND for batch creation.
        """
        src = _read("seac_orchestrator.py")
        # Look for loop containing CREATE within session.run
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.For):
                for_src = ast.get_source_segment(src, node) or ""
                if "session.run" in for_src and "CREATE" in for_src:
                    pytest.fail(
                        f"N+1 pattern at line {node.lineno}: "
                        "Creating subtasks one-by-one in a loop. "
                        "Use UNWIND $subtasks AS sub CREATE (s:Contract {...}) instead."
                    )


# ---------------------------------------------------------------------------
# PERF-02: No connection pooling / driver reuse
# ---------------------------------------------------------------------------
class TestConnectionManagement:
    """Neo4j drivers should be created once, not per-function."""

    def test_orchestrator_driver_reuse(self):
        """
        Performance: seac_orchestrator.py creates a NEW Neo4j driver in each
        function (create_formal_contract, delegate_subtasks,
        process_negotiating_contracts). Each driver creation involves TLS
        handshake. Should create once and reuse.
        """
        src = _read("seac_orchestrator.py")
        driver_creations = src.count("AsyncGraphDatabase.driver(")
        assert driver_creations <= 1, (
            f"seac_orchestrator.py creates {driver_creations} Neo4j drivers. "
            "Create one at module/class level and reuse it."
        )

    def test_smart_worker_driver_reuse(self):
        """
        Performance: seac_smart_worker.py creates a new driver per poll cycle.
        """
        src = _read("seac_smart_worker.py")
        driver_creations = src.count("AsyncGraphDatabase.driver(")
        assert driver_creations <= 1, (
            f"seac_smart_worker.py creates {driver_creations} Neo4j drivers. "
            "Create one and reuse."
        )


# ---------------------------------------------------------------------------
# PERF-03: httpx.AsyncClient created per-request
# ---------------------------------------------------------------------------
class TestHttpClientReuse:
    """HTTP clients should be reused, not created per-request."""

    @pytest.mark.parametrize("filename", [
        "seac_collaborative_session.py",
        "seac_orchestrator.py",
        "seac_smart_worker.py",
    ])
    def test_httpx_client_not_created_per_call(self, filename):
        """
        Performance: Each API call creates a new httpx.AsyncClient via
        `async with httpx.AsyncClient() as client:`. This creates a new
        connection pool per request. Should create once and reuse.
        """
        src = _read(filename)
        # Count how many times AsyncClient is constructed
        client_creations = len(re.findall(r'httpx\.AsyncClient\(\)', src))
        assert client_creations <= 1, (
            f"{filename} creates {client_creations} httpx.AsyncClient instances. "
            "Create a shared client and reuse across requests."
        )


# ---------------------------------------------------------------------------
# PERF-04: Sequential API calls where parallel is possible
# ---------------------------------------------------------------------------
class TestParallelization:
    """Independent API calls should run in parallel."""

    def test_collaborative_session_uses_gather(self):
        """
        Performance: seac_collaborative_session.py calls agents sequentially
        with `await asyncio.sleep(1)` between each. Independent agents
        (e.g., Circuits Expert and VVUQ Validator) could run in parallel
        via asyncio.gather().
        """
        src = _read("seac_collaborative_session.py")
        has_gather = "asyncio.gather" in src
        has_taskgroup = "TaskGroup" in src
        assert has_gather or has_taskgroup, (
            "seac_collaborative_session.py makes all agent calls sequentially "
            "with sleep(1) between them. Use asyncio.gather() for independent "
            "agent calls to reduce total latency."
        )

    def test_no_gratuitous_sleep(self):
        """
        Performance: seac_collaborative_session.py has 7x `await asyncio.sleep(1)`
        adding 7+ seconds of dead time. These are artificial delays, not rate limiting.
        """
        src = _read("seac_collaborative_session.py")
        sleep_count = len(re.findall(r'await\s+asyncio\.sleep\s*\(\s*1\s*\)', src))
        assert sleep_count <= 2, (
            f"seac_collaborative_session.py has {sleep_count} gratuitous "
            "asyncio.sleep(1) calls adding {sleep_count}+ seconds of dead time. "
            "Remove or replace with actual synchronization."
        )


# ---------------------------------------------------------------------------
# PERF-05: Unbounded data loading
# ---------------------------------------------------------------------------
class TestBoundedQueries:
    """Queries must have LIMIT clauses to prevent OOM."""

    def test_discord_bot_queries_have_limits(self):
        """
        Performance: Neo4j queries that return collections must have LIMIT
        to prevent loading unbounded data.
        """
        src = _read("seac_discord_bot.py")
        # Find MATCH...RETURN patterns without LIMIT
        queries = re.findall(r'MATCH.*?RETURN.*?(?:LIMIT|\'\'\'|""")', src, re.DOTALL)
        for q in queries:
            if "RETURN" in q and "LIMIT" not in q and q.count("RETURN") == 1:
                # Only flag queries that return collections (not single nodes)
                if "single()" not in src[src.index(q):src.index(q) + 200]:
                    pass  # Some queries use .single() which is fine
