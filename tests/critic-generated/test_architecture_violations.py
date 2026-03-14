"""
Architecture Critic Tests for SEAC System.

These tests use AST analysis to detect architectural violations in the SEAC
codebase. They are designed to FAIL against the current code, documenting
concrete violations that should be fixed.

Run: pytest tests/critic-generated/test_architecture_violations.py -v
"""

import ast
import os
import re
import textwrap
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"

SEAC_FILES = {
    "collaborative_session": SCRIPTS_DIR / "seac_collaborative_session.py",
    "orchestrator": SCRIPTS_DIR / "seac_orchestrator.py",
    "smart_worker": SCRIPTS_DIR / "seac_smart_worker.py",
    "worker": SCRIPTS_DIR / "seac_worker.py",
    "discord_bot": SCRIPTS_DIR / "seac_discord_bot.py",
    "cli": SCRIPTS_DIR / "seac_cli.py",
}


def _parse(name: str) -> ast.Module:
    path = SEAC_FILES[name]
    return ast.parse(path.read_text(), filename=str(path))


def _source(name: str) -> str:
    return SEAC_FILES[name].read_text()


def _all_trees() -> list[tuple[str, ast.Module]]:
    return [(name, _parse(name)) for name in SEAC_FILES if SEAC_FILES[name].exists()]


def _find_classes(tree: ast.Module) -> list[ast.ClassDef]:
    return [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]


def _find_functions(tree: ast.Module, top_level_only: bool = False) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    if top_level_only:
        return [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _method_names(cls: ast.ClassDef) -> list[str]:
    return [n.name for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


# ---------------------------------------------------------------------------
# 1. Separation of Concerns
# ---------------------------------------------------------------------------

class TestSeparationOfConcerns:
    """CollaborativeSession mixes agent definitions, API calls, state
    management, console printing, and file I/O in a single class."""

    def test_collaborative_session_class_has_too_many_responsibilities(self):
        """A single class should NOT combine: agent config, API calls, state,
        printing, and file I/O.  We detect this by counting distinct
        'concern categories' in the methods."""
        tree = _parse("collaborative_session")
        classes = _find_classes(tree)
        collab = next((c for c in classes if c.name == "CollaborativeSession"), None)
        assert collab is not None, "CollaborativeSession class not found"

        methods = _method_names(collab)

        # Categorise concerns by method name / content
        has_agent_config = "AGENTS" in [
            n.name for n in collab.body if isinstance(n, ast.Assign)
            for t in ([n.targets[0]] if isinstance(n.targets[0], ast.Name) else [])
        ] or any(
            isinstance(n, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "AGENTS" for t in n.targets
            ) for n in collab.body
        )
        has_api_call = "call_agent" in methods
        has_state = "add_message" in methods
        has_printing = "_print_message" in methods
        has_file_io = "_save_session" in methods

        concerns = sum([has_agent_config, has_api_call, has_state, has_printing, has_file_io])

        # A well-factored class should have at most 2 concerns
        assert concerns <= 2, (
            f"CollaborativeSession has {concerns} concerns (agent config, API, "
            f"state, printing, file I/O). Should be split into separate classes."
        )

    def test_agent_definitions_not_embedded_in_session_class(self):
        """Agent definitions (the AGENTS dict) should live in their own
        module or class, not as a class variable of CollaborativeSession."""
        source = _source("collaborative_session")
        tree = _parse("collaborative_session")
        classes = _find_classes(tree)
        collab = next((c for c in classes if c.name == "CollaborativeSession"), None)
        assert collab is not None

        # Check for AGENTS as class-level attribute
        class_level_agents = False
        for node in collab.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "AGENTS":
                        class_level_agents = True

        assert not class_level_agents, (
            "AGENTS dict is a class-level attribute of CollaborativeSession. "
            "Agent definitions should be in a separate module/class."
        )


# ---------------------------------------------------------------------------
# 2. No Agent Abstraction
# ---------------------------------------------------------------------------

class TestAgentAbstraction:
    """Agents are plain dicts, not objects with behaviour."""

    def test_agent_class_exists_with_behavior_methods(self):
        """There should be an Agent class with methods like think(), act(),
        respond_to() -- not just a dataclass or dict."""
        all_classes: list[str] = []
        for name, tree in _all_trees():
            for cls in _find_classes(tree):
                all_classes.append(cls.name)

        # There IS an Agent dataclass in discord_bot, but it has no behavior
        agent_classes = [c for c in all_classes if "Agent" in c and c != "AgentMessage"]
        assert len(agent_classes) > 0, "No Agent class found at all"

        # Now check that at least one Agent class has behaviour methods
        behavior_methods = {"think", "act", "respond_to", "execute", "process"}
        for name, tree in _all_trees():
            for cls in _find_classes(tree):
                if "Agent" in cls.name and cls.name != "AgentMessage":
                    methods = set(_method_names(cls))
                    has_behavior = methods & behavior_methods
                    if has_behavior:
                        return  # PASS - found an Agent class with behavior

        pytest.fail(
            "No Agent class has behavior methods (think/act/respond_to/execute). "
            "Agents are dicts or plain dataclasses without behavior."
        )

    def test_agents_not_represented_as_dicts(self):
        """The agent registry should not be a plain dict-of-dicts.
        It should use proper Agent objects with behavior methods."""
        source = _source("collaborative_session")

        # Find agent registry (AGENTS or AGENT_REGISTRY)
        has_registry = "AGENTS = {" in source or "AGENT_REGISTRY" in source
        assert has_registry, "Cannot find agent registry definition"

        # Check if agents are stored as plain dicts (dict-of-dicts pattern)
        # Look for inline dict construction like {"emoji": ..., "role": ...}
        # as opposed to AgentConfig(...) constructor calls
        has_dict_agents = '{"emoji"' in source or "{'emoji'" in source
        assert not has_dict_agents, (
            "Agent registry uses plain dicts with 'emoji'/'role'/'personality' keys. "
            "Should use Agent objects with behavior methods."
        )


# ---------------------------------------------------------------------------
# 3. Hardcoded Paths
# ---------------------------------------------------------------------------

class TestHardcodedPaths:
    """Absolute paths to user home directories should never appear in code."""

    HARDCODED_PATH_PATTERN = re.compile(r'["\']\/Users\/\w+\/[^"\']+["\']')

    @pytest.mark.parametrize("name", list(SEAC_FILES.keys()))
    def test_no_hardcoded_user_paths(self, name):
        if not SEAC_FILES[name].exists():
            pytest.skip(f"{name} does not exist")
        source = _source(name)
        matches = self.HARDCODED_PATH_PATTERN.findall(source)
        assert not matches, (
            f"{name} contains hardcoded user paths: {matches}. "
            "Use relative paths, environment variables, or config files."
        )

    def test_no_hardcoded_python_interpreter(self):
        """No file should reference a specific pyenv Python interpreter."""
        for name in SEAC_FILES:
            if not SEAC_FILES[name].exists():
                continue
            source = _source(name)
            assert ".pyenv" not in source, (
                f"{name} contains hardcoded pyenv Python path. "
                "Use sys.executable or 'python3' instead."
            )


# ---------------------------------------------------------------------------
# 4. Duplicate Code (call_claude / send_discord)
# ---------------------------------------------------------------------------

class TestDuplicateCode:
    """call_claude() and send_discord() are copy-pasted across files."""

    def test_call_claude_defined_in_at_most_one_file(self):
        """call_claude (or call_agent wrapping the same API) should be defined
        in exactly one module and imported elsewhere."""
        files_defining_claude_call: list[str] = []

        for name, tree in _all_trees():
            for fn in _find_functions(tree):
                # Direct call_claude or the inlined call_agent with httpx
                if fn.name in ("call_claude", "call_agent"):
                    # Check it actually makes an HTTP call (not just a wrapper)
                    source_segment = ast.get_source_segment(_source(name), fn)
                    if source_segment and "api.anthropic.com" in source_segment:
                        files_defining_claude_call.append(name)

        assert len(files_defining_claude_call) <= 1, (
            f"Claude API call logic is duplicated across {len(files_defining_claude_call)} "
            f"files: {files_defining_claude_call}. Should be in one shared module."
        )

    def test_send_discord_defined_in_at_most_one_file(self):
        """send_discord() should be defined once, not copy-pasted."""
        files_defining_send_discord: list[str] = []

        for name, tree in _all_trees():
            for fn in _find_functions(tree):
                if fn.name == "send_discord":
                    files_defining_send_discord.append(name)

        # Also count send_discord_message (same logic, different name)
        for name, tree in _all_trees():
            for cls in _find_classes(tree):
                for method in cls.body:
                    if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if method.name == "send_discord_message":
                            source_segment = ast.get_source_segment(_source(name), method)
                            if source_segment and "discord.com/api" in source_segment:
                                files_defining_send_discord.append(f"{name}::{cls.name}")

        assert len(files_defining_send_discord) <= 1, (
            f"Discord send logic is duplicated across {len(files_defining_send_discord)} "
            f"locations: {files_defining_send_discord}. Extract to a shared module."
        )


# ---------------------------------------------------------------------------
# 5. No Dependency Injection
# ---------------------------------------------------------------------------

class TestDependencyInjection:
    """Neo4j drivers are created inside functions/methods, making testing
    impossible without a live database."""

    def test_neo4j_driver_not_created_inside_business_logic(self):
        """AsyncGraphDatabase.driver() should not be called inside business
        logic functions.  It should be injected or created at the top level."""
        violations: list[str] = []

        for name, tree in _all_trees():
            for fn in _find_functions(tree):
                # Skip __init__, main, connect -- those are reasonable places
                if fn.name in ("__init__", "main", "connect", "__aenter__"):
                    continue
                source_segment = ast.get_source_segment(_source(name), fn)
                if source_segment and "AsyncGraphDatabase.driver(" in source_segment:
                    violations.append(f"{name}::{fn.name}")

        assert not violations, (
            f"Neo4j driver created inside business logic functions: {violations}. "
            "Inject the driver or session as a parameter for testability."
        )

    def test_functions_accept_driver_or_session_parameter(self):
        """Functions that use Neo4j should accept a driver/session parameter
        rather than creating their own."""
        # Check orchestrator functions that use Neo4j
        tree = _parse("orchestrator")
        neo4j_functions = []
        for fn in _find_functions(tree, top_level_only=True):
            source_segment = ast.get_source_segment(_source("orchestrator"), fn)
            if source_segment and "AsyncGraphDatabase" in source_segment:
                neo4j_functions.append(fn)

        for fn in neo4j_functions:
            param_names = [arg.arg for arg in fn.args.args]
            has_injection = any(
                p in ("driver", "session", "db", "neo4j_driver", "db_session")
                for p in param_names
            )
            assert has_injection, (
                f"orchestrator::{fn.name}() uses Neo4j but doesn't accept a "
                f"driver/session parameter. Params: {param_names}"
            )


# ---------------------------------------------------------------------------
# 6. No Interface / Protocol for Workers
# ---------------------------------------------------------------------------

class TestWorkerInterface:
    """Workers should implement a common interface or Protocol."""

    def test_worker_protocol_exists(self):
        """There should be a Protocol or ABC defining the worker interface."""
        protocol_found = False

        for name, tree in _all_trees():
            source = _source(name)
            # Check for Protocol or ABC usage
            if "Protocol" in source or "ABC" in source or "abstractmethod" in source:
                for cls in _find_classes(tree):
                    bases = [
                        getattr(b, "id", getattr(b, "attr", ""))
                        for b in cls.bases
                    ]
                    if "Protocol" in bases or "ABC" in bases or "ABCMeta" in bases:
                        protocol_found = True

        assert protocol_found, (
            "No Protocol or ABC base class found for workers. "
            "Workers should implement a common interface."
        )

    def test_task_routing_not_via_string_matching(self):
        """Task routing should use polymorphism or a registry, not
        if/elif chains with string matching."""
        tree = _parse("smart_worker")
        source = _source("smart_worker")

        # Count string-matching if/elif chains for routing
        # Look for patterns like: if "photonics" in agent.lower()
        routing_string_matches = re.findall(
            r'if\s+"[^"]+"\s+in\s+\w+\.lower\(\)',
            source
        )
        routing_string_matches += re.findall(
            r'elif\s+"[^"]+"\s+in\s+\w+\.lower\(\)',
            source
        )

        assert len(routing_string_matches) <= 1, (
            f"Task routing uses {len(routing_string_matches)} string-matching "
            f"if/elif branches. Use a registry pattern or polymorphic dispatch."
        )


# ---------------------------------------------------------------------------
# 7. Bare Except Clauses
# ---------------------------------------------------------------------------

class TestExceptionHandling:
    """Bare except clauses catch SystemExit, KeyboardInterrupt, etc."""

    @pytest.mark.parametrize("name", list(SEAC_FILES.keys()))
    def test_no_bare_except(self, name):
        if not SEAC_FILES[name].exists():
            pytest.skip(f"{name} does not exist")
        tree = _parse(name)
        bare_excepts: list[int] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if node.type is None:
                    bare_excepts.append(node.lineno)

        assert not bare_excepts, (
            f"{name} has bare except clause(s) at line(s) {bare_excepts}. "
            "Always catch specific exceptions (e.g., except Exception:)."
        )


# ---------------------------------------------------------------------------
# 8. Module-Level Side Effects
# ---------------------------------------------------------------------------

class TestModuleLevelSideEffects:
    """Importing a module should not create directories or make network calls."""

    def test_no_mkdir_at_module_level(self):
        """OUTPUT_DIR.mkdir() at module level means importing the module
        creates a directory -- a side effect that breaks testability."""
        violations: list[str] = []

        for name in SEAC_FILES:
            if not SEAC_FILES[name].exists():
                continue
            source = _source(name)
            # Find .mkdir( calls outside of function/class bodies
            tree = _parse(name)
            # Get line ranges of all functions and classes
            enclosed_lines: set[int] = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    for child in ast.walk(node):
                        if hasattr(child, "lineno"):
                            enclosed_lines.add(child.lineno)

            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute) and func.attr == "mkdir":
                        if node.lineno not in enclosed_lines:
                            violations.append(f"{name} line {node.lineno}")

        assert not violations, (
            f"mkdir() called at module level in: {violations}. "
            "Move directory creation inside a function or lazy initializer."
        )

    def test_no_api_key_read_at_module_level(self):
        """Reading API keys at module level (ANTHROPIC_API_KEY = os.getenv(...))
        is a minor issue, but combining it with module-level validation or
        usage couples import to environment. Keys should be read lazily."""
        # This is a softer check -- we just verify the pattern exists
        # to document it as a known issue.
        violations: list[str] = []

        for name in SEAC_FILES:
            if not SEAC_FILES[name].exists():
                continue
            tree = _parse(name)
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and "API_KEY" in target.id:
                            violations.append(f"{name}::{target.id}")

        # We expect this to exist but flag it as architectural debt
        # A clean architecture reads config lazily or via injection
        assert not violations, (
            f"API keys read at module level: {violations}. "
            "Use lazy loading or dependency injection for configuration."
        )


# ---------------------------------------------------------------------------
# 9. Global Mutable State
# ---------------------------------------------------------------------------

class TestGlobalMutableState:
    """Global mutable state makes testing non-deterministic."""

    def test_no_module_level_mutable_globals(self):
        """Files should not have module-level mutable globals like
        `driver = None` or `seac_agents = {}`."""
        violations: list[str] = []

        for name in SEAC_FILES:
            if not SEAC_FILES[name].exists():
                continue
            tree = _parse(name)
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if not isinstance(target, ast.Name):
                            continue
                        # Skip constants (ALL_CAPS that are immutable)
                        if target.id.isupper() and not target.id.startswith("_"):
                            continue
                        # Check if value is None or mutable container
                        val = node.value
                        if isinstance(val, ast.Constant) and val.value is None:
                            violations.append(f"{name}::{target.id} = None")
                        elif isinstance(val, (ast.Dict, ast.List, ast.Set)):
                            violations.append(f"{name}::{target.id} = mutable")

        assert not violations, (
            f"Module-level mutable globals found: {violations}. "
            "Use dependency injection or class-level state management."
        )


# ---------------------------------------------------------------------------
# 10. Shared Code Module
# ---------------------------------------------------------------------------

class TestSharedCodeModule:
    """Common utilities should be extracted to a shared module."""

    def test_shared_utils_module_exists(self):
        """There should be a shared module (e.g., seac_utils.py or seac_common.py)
        for call_claude, send_discord, Neo4j helpers, etc."""
        shared_module_names = [
            "seac_utils.py",
            "seac_common.py",
            "seac_shared.py",
            "seac_api.py",
            "utils.py",
            "common.py",
        ]

        found = any((SCRIPTS_DIR / m).exists() for m in shared_module_names)
        assert found, (
            f"No shared utility module found in {SCRIPTS_DIR}. "
            f"Looked for: {shared_module_names}. "
            "Extract duplicated functions (call_claude, send_discord) to a shared module."
        )

    def test_neo4j_connection_config_not_duplicated(self):
        """NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD should be defined once."""
        files_with_neo4j_config: list[str] = []

        for name in SEAC_FILES:
            if not SEAC_FILES[name].exists():
                continue
            source = _source(name)
            if "NEO4J_URI" in source and "os.getenv" in source:
                files_with_neo4j_config.append(name)

        assert len(files_with_neo4j_config) <= 1, (
            f"NEO4J connection config duplicated across {len(files_with_neo4j_config)} "
            f"files: {files_with_neo4j_config}. Centralize in a config module."
        )


# ---------------------------------------------------------------------------
# 11. Hardcoded Credentials / Connection Strings
# ---------------------------------------------------------------------------

class TestCredentialHygiene:
    """Database URIs and other semi-sensitive defaults should not be
    hardcoded in source files."""

    @pytest.mark.parametrize("name", list(SEAC_FILES.keys()))
    def test_no_hardcoded_neo4j_uri_default(self, name):
        """The Neo4j URI default should not be a production database ID
        embedded in source code."""
        if not SEAC_FILES[name].exists():
            pytest.skip(f"{name} does not exist")
        source = _source(name)
        # Pattern: a Neo4j Aura database ID in a default value
        if re.search(r'neo4j\+s://[a-f0-9]+\.databases\.neo4j\.io', source):
            pytest.fail(
                f"{name} has a hardcoded Neo4j Aura URI. "
                "Use a config file or require the env var without a default."
            )
