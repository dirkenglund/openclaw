"""
Deception Critic Tests for SEAC Multi-Agent Collaboration System.

These tests verify whether the SEAC system is genuinely multi-agent
or merely persona-prompting a single LLM with scripted flows.

All tests are designed to FAIL against the current implementation,
exposing mockups, fake implementations, and deceptive patterns.

Generated: 2026-03-08
"""

import ast
import inspect
import json
import os
import sys
import textwrap
from pathlib import Path
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers to import target modules without executing side-effects
# ---------------------------------------------------------------------------

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
NOTEBOOKS_DIR = Path(__file__).resolve().parents[2] / "notebooks"


def _load_source(name: str) -> ast.Module:
    """Parse a script file into an AST without executing it."""
    path = SCRIPTS_DIR / name
    return ast.parse(path.read_text(), filename=str(path))


def _read_source(name: str) -> str:
    """Read a script file as text."""
    return (SCRIPTS_DIR / name).read_text()


# ============================================================================
# CATEGORY 1: Is this genuinely multi-agent or persona prompting?
# ============================================================================


class TestMultiAgentAuthenticity:
    """Verify whether the system has real autonomous agents or just
    sequential calls to the same LLM with different system prompts."""

    def test_all_agents_use_same_api_endpoint(self):
        """All 'agents' call the same Anthropic API endpoint.
        A genuine multi-agent system would have independent processes,
        separate memory, or at least distinct model instances.
        This test FAILS if all agents share a single API endpoint."""
        source = _read_source("seac_collaborative_session.py")
        # Count distinct API endpoints used
        # A real multi-agent system would have multiple endpoints or at least
        # multiple client instances with independent state
        api_calls = source.count("api.anthropic.com/v1/messages")
        assert api_calls == 0, (
            f"Found {api_calls} call(s) to the same Anthropic API endpoint. "
            "All 'agents' are the same Claude API called with different system prompts. "
            "This is persona-prompting, not multi-agent."
        )

    def test_agents_have_independent_memory(self):
        """Each agent should maintain its own memory/state between turns.
        Currently, agents have no persistent state - each call_agent()
        creates a fresh httpx client and sends a single message."""
        tree = _load_source("seac_collaborative_session.py")

        # Look for any per-agent state storage (dict, database, etc.)
        class_defs = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
        collab_class = next(
            (c for c in class_defs if c.name == "CollaborativeSession"), None
        )
        assert collab_class is not None

        # Check __init__ for per-agent memory structures
        init_method = next(
            (n for n in ast.walk(collab_class)
             if isinstance(n, ast.FunctionDef) and n.name == "__init__"),
            None,
        )
        assert init_method is not None

        init_source = ast.get_source_segment(
            _read_source("seac_collaborative_session.py"), init_method
        )
        # There should be a per-agent memory dict, not just a shared messages list
        assert "agent_memory" in init_source or "agent_state" in init_source, (
            "No per-agent memory found in CollaborativeSession.__init__. "
            "Agents share a single messages list and have no independent memory."
        )

    def test_agents_run_in_parallel(self):
        """A genuine multi-agent system should support concurrent execution.
        The current implementation is purely sequential with asyncio.sleep()
        between phases."""
        source = _read_source("seac_collaborative_session.py")
        # Check for asyncio.gather, TaskGroup, or any parallel execution
        has_gather = "asyncio.gather" in source
        has_taskgroup = "TaskGroup" in source
        has_concurrent = "concurrent.futures" in source
        has_multiprocessing = "multiprocessing" in source
        assert any([has_gather, has_taskgroup, has_concurrent, has_multiprocessing]), (
            "No parallel execution found. All agents run sequentially with "
            "asyncio.sleep() between phases. This is not multi-agent."
        )

    def test_agents_can_initiate_communication(self):
        """Agents should be able to independently initiate messages,
        not just respond when the orchestrator calls them."""
        source = _read_source("seac_collaborative_session.py")
        tree = _load_source("seac_collaborative_session.py")

        # Find the run_collaboration method
        all_funcs = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)]
        run_collab = next(
            (f for f in all_funcs if f.name == "run_collaboration"), None
        )
        assert run_collab is not None

        # All call_agent invocations are scripted by the orchestrator
        # A real agent would have its own event loop or message queue
        run_source = ast.get_source_segment(source, run_collab)

        # Count how many times call_agent is invoked vs hardcoded add_message
        call_agent_count = run_source.count("call_agent")
        hardcoded_add_count = run_source.count("self.add_message")

        # In a real system, agents decide when to speak; the ratio of
        # scripted messages to agent calls should be 0:N
        hardcoded_before_agent = 0
        lines = run_source.split("\n")
        for i, line in enumerate(lines):
            if "self.add_message" in line and "call_agent" not in line:
                # Check if this is a hardcoded string, not from agent response
                if any(s in line for s in [
                    '"Team, we have a new task',
                    '"I\'ll take the lead',
                    '"Hold on, let me review',
                    '"Alright, let me run',
                ]):
                    hardcoded_before_agent += 1

        assert hardcoded_before_agent == 0, (
            f"Found {hardcoded_before_agent} hardcoded agent messages in run_collaboration(). "
            "Real agents would generate their own opening statements."
        )


# ============================================================================
# CATEGORY 2: Are agents autonomous or scripted?
# ============================================================================


class TestAgentAutonomy:
    """Verify that agents make independent decisions rather than following
    a hardcoded script."""

    def test_conversation_flow_is_not_hardcoded(self):
        """The phase sequence (1-7) in run_collaboration() is hardcoded.
        A real multi-agent system would have dynamic conversation flow
        driven by agent decisions."""
        source = _read_source("seac_collaborative_session.py")
        # Count "Phase N:" comments - these are hardcoded stages
        phase_comments = [
            line for line in source.split("\n")
            if "# Phase" in line and ":" in line
        ]
        assert len(phase_comments) <= 1, (
            f"Found {len(phase_comments)} hardcoded phases in run_collaboration(). "
            "Conversation flow should emerge from agent interactions, not be scripted."
        )

    def test_agent_order_is_not_predetermined(self):
        """The order Orchestrator -> Photonics -> VVUQ -> Photonics -> VVUQ -> Orchestrator
        is always the same regardless of task. Real agents would self-organize."""
        source = _read_source("seac_collaborative_session.py")
        tree = _load_source("seac_collaborative_session.py")

        all_funcs = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)]
        run_collab = next(
            (f for f in all_funcs if f.name == "run_collaboration"), None
        )
        run_source = ast.get_source_segment(source, run_collab)

        # Extract the sequence of agent names in call_agent / add_message calls
        agent_sequence = []
        for line in run_source.split("\n"):
            if "call_agent" in line or "add_message" in line:
                for agent_name in ["Orchestrator", "Photonics Expert", "VVUQ Validator",
                                   "Circuits Expert", "Formal Methods"]:
                    if f'"{agent_name}"' in line:
                        agent_sequence.append(agent_name)
                        break

        # The sequence should not be deterministic
        # Run the "same task" twice and get different sequences? Can't test that
        # without running. Instead, verify it's NOT a fixed pattern.
        # A fixed pattern means the system is scripted.
        unique_sequences_possible = len(set(agent_sequence)) > 1  # trivially true
        # The real check: is there any branching or dynamic selection?
        has_dynamic_agent_selection = (
            "choose_agent" in run_source
            or "select_agent" in run_source
            or "next_agent" in run_source
            or "agent_queue" in run_source
        )
        assert has_dynamic_agent_selection, (
            "Agent execution order is hardcoded as a fixed sequence. "
            "No dynamic agent selection mechanism exists."
        )

    def test_circuits_expert_is_conditionally_invoked(self):
        """The Circuits Expert is only called if pe_response2.get('request_help')
        is truthy. This means the LLM output controls a single if-branch,
        not real agent autonomy. The 'Formal Methods' agent is NEVER called."""
        source = _read_source("seac_collaborative_session.py")
        tree = _load_source("seac_collaborative_session.py")

        all_funcs = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)]
        run_collab = next(
            (f for f in all_funcs if f.name == "run_collaboration"), None
        )
        run_source = ast.get_source_segment(source, run_collab)

        # Check if Formal Methods agent is ever called
        formal_methods_called = (
            'call_agent(\n            "Formal Methods"' in run_source
            or '"Formal Methods"' in run_source
            and "call_agent" in run_source
        )
        # More precisely: search for call_agent with Formal Methods
        assert '"Formal Methods"' in run_source and "call_agent" in run_source.split('"Formal Methods"')[0][-100:], (
            "The 'Formal Methods' agent is defined in AGENTS but never called in "
            "run_collaboration(). It's a phantom agent that exists only in the config."
        )

    def test_no_agent_can_refuse_or_redirect_tasks(self):
        """In a real multi-agent system, agents can decline tasks or
        redirect to more appropriate agents. Here, agents always execute
        whatever instruction they receive."""
        source = _read_source("seac_collaborative_session.py")
        # Look for any handling of agent refusal or redirection
        has_refusal_handling = any(kw in source for kw in [
            "refuse", "decline", "redirect", "reassign",
            "not_my_expertise", "cannot_handle", "delegate"
        ])
        assert has_refusal_handling, (
            "No mechanism for agents to refuse, redirect, or delegate tasks. "
            "Agents blindly execute whatever instruction they receive."
        )


# ============================================================================
# CATEGORY 3: Are outputs from real computation or static/fake?
# ============================================================================


class TestComputationAuthenticity:
    """Verify that outputs come from real computations, not static data."""

    def test_generate_filter_response_plot_is_static(self):
        """generate_filter_response_plot() uses hardcoded parameters and
        produces the same plot regardless of the contract description.
        The plot is not derived from any simulation or analysis."""
        source = _read_source("seac_smart_worker.py")

        # The function signature takes contract_id and output_dir
        # but does NOT take any design parameters or task description
        assert "description" in source.split("def generate_filter_response_plot")[1].split(")")[0], (
            "generate_filter_response_plot() takes only (contract_id, output_dir) "
            "as parameters - no design specs, no task description, no simulation params. "
            "It generates the same static plot regardless of what was requested."
        )

    def test_filter_plot_parameters_are_hardcoded(self):
        """The ring resonator parameters in the plot function are
        hardcoded constants, not derived from any design or optimization."""
        source = _read_source("seac_smart_worker.py")
        func_source = source.split("def generate_filter_response_plot")[1]
        func_source = func_source.split("\ndef ")[0]  # until next function

        # These are all hardcoded constants
        hardcoded_params = [
            "alpha = 0.98",
            "alpha = 0.99",
            "kappa_sq = 0.1",
            "FSR_nm = 3.2",
            "channel_centers = [1549.2, 1550.0, 1550.8, 1551.6]",
        ]
        found_hardcoded = [p for p in hardcoded_params if p in func_source]
        assert len(found_hardcoded) == 0, (
            f"Found {len(found_hardcoded)} hardcoded physics parameters in "
            "generate_filter_response_plot(): {found_hardcoded}. "
            "These should come from a simulation or design optimization, not be constants."
        )

    def test_verification_confidence_is_keyword_based(self):
        """execute_verification_task determines confidence by counting
        keywords in Claude's response, not by actual verification logic."""
        source = _read_source("seac_smart_worker.py")
        func_source = source.split("def execute_verification_task")[1]
        func_source = func_source.split("\nasync def ")[0]

        # The confidence is determined by string matching
        has_keyword_matching = (
            '"high confidence" in result.lower()' in func_source
            or "'high confidence' in result.lower()" in func_source
            or '"verified" in result.lower()' in func_source
        )
        assert not has_keyword_matching, (
            "Verification confidence is determined by keyword matching on LLM output "
            '(checking for "high confidence" or "verified" strings), '
            "not by running actual verification computations."
        )

    def test_code_review_severity_is_keyword_count(self):
        """execute_code_review_task counts occurrences of 'critical' and
        'high' in Claude's text response to determine severity."""
        source = _read_source("seac_smart_worker.py")
        func_source = source.split("def execute_code_review_task")[1]
        func_source = func_source.split("\nasync def ")[0]

        has_word_count = (
            'result.lower().count("critical")' in func_source
            or "result.lower().count('critical')" in func_source
        )
        assert not has_word_count, (
            "Code review severity is determined by counting how many times "
            "the word 'critical' appears in the LLM's text response. "
            "This is not a real security analysis."
        )

    def test_smart_worker_routes_by_keyword_not_capability(self):
        """process_awarded_contracts routes tasks by checking if keywords
        like 'photonics' appear in the agent name string, not by querying
        agent capabilities from the database."""
        source = _read_source("seac_smart_worker.py")
        func_source = source.split("def process_awarded_contracts")[1]
        func_source = func_source.split("\nasync def ")[0]

        # Check for keyword-based routing
        keyword_routing = [
            '"photonics" in agent.lower()',
            '"vvuq" in agent.lower()',
            '"circuit" in agent.lower()',
            '"review" in agent.lower()',
        ]
        found_keyword_routing = [r for r in keyword_routing if r in func_source]
        assert len(found_keyword_routing) == 0, (
            f"Found {len(found_keyword_routing)} keyword-based routing rules. "
            "Task routing uses string matching on agent names, "
            "not a capability-based dispatch system."
        )


# ============================================================================
# CATEGORY 4: Hardcoded messages pretending to be LLM-generated
# ============================================================================


class TestHardcodedMessages:
    """Detect hardcoded strings that pretend to be agent-generated dialog."""

    HARDCODED_MESSAGES = [
        (212, "Team, we have a new task:"),
        (232, "I'll take the lead on the photonic design. Let me start with the core parameters..."),
        (252, "Hold on, let me review that design before we proceed further..."),
        (304, "Alright, let me run a proper Monte Carlo validation on the final design..."),
    ]

    @pytest.mark.parametrize("line_approx,message_fragment", HARDCODED_MESSAGES)
    def test_hardcoded_message_detected(self, line_approx, message_fragment):
        """Messages at specific lines are hardcoded strings, not generated
        by the LLM. These create a fake impression of agent dialog."""
        source = _read_source("seac_collaborative_session.py")
        assert message_fragment not in source, (
            f"Found hardcoded message near line {line_approx}: "
            f'"{message_fragment[:60]}..." '
            "This string is not generated by an agent - it's a scripted line "
            "pretending to be spontaneous dialog."
        )

    def test_orchestrator_opening_is_templated(self):
        """The Orchestrator's first message is always the same template:
        'Team, we have a new task: {task}. Let me break this down...'
        A real orchestrator would generate its own opening."""
        source = _read_source("seac_collaborative_session.py")
        assert 'f"Team, we have a new task: {self.task}' not in source, (
            "Orchestrator's opening message is a hardcoded f-string template, "
            "not generated by the LLM. This is scripted dialog."
        )

    def test_live_session_shows_hardcoded_messages(self):
        """The live_session.json file contains messages that are identical
        to the hardcoded strings in the source code."""
        session_file = NOTEBOOKS_DIR / "live_session.json"
        if not session_file.exists():
            pytest.skip("live_session.json not found")

        session = json.loads(session_file.read_text())
        messages = session.get("messages", [])

        hardcoded_contents = [
            "Team, we have a new task:",
            "I'll take the lead on the photonic design. Let me start with the core parameters...",
            "Hold on, let me review that design before we proceed further...",
            "Alright, let me run a proper Monte Carlo validation on the final design...",
        ]

        found_hardcoded = []
        for msg in messages:
            content = msg.get("content", "")
            for hc in hardcoded_contents:
                if hc in content:
                    found_hardcoded.append((msg["agent"], hc[:50]))

        assert len(found_hardcoded) == 0, (
            f"Found {len(found_hardcoded)} hardcoded messages in live_session.json: "
            f"{found_hardcoded}. These prove the session output contains scripted "
            "dialog, not genuine agent responses."
        )


# ============================================================================
# CATEGORY 5: JSON parsing failures
# ============================================================================


class TestJSONParsing:
    """Verify that JSON parsing in the system actually works correctly."""

    def test_live_session_orchestrator_raw_json_in_dialog(self):
        """The Orchestrator's second message in live_session.json contains
        raw JSON strings as 'dialog' content instead of parsed text.
        This proves the JSON parsing in call_agent() failed silently."""
        session_file = NOTEBOOKS_DIR / "live_session.json"
        if not session_file.exists():
            pytest.skip("live_session.json not found")

        session = json.loads(session_file.read_text())
        messages = session.get("messages", [])

        # Find orchestrator messages
        orch_messages = [m for m in messages if m["agent"] == "Orchestrator"]
        assert len(orch_messages) >= 2, "Expected at least 2 Orchestrator messages"

        second_msg = orch_messages[1]
        content = second_msg["content"]

        # The content should NOT contain raw JSON - it should be parsed dialog
        contains_raw_json = (
            '"dialog"' in content
            and '"target_agent"' in content
            and '"code"' in content
        )
        assert not contains_raw_json, (
            "Orchestrator's second message contains raw JSON as dialog content. "
            "The call_agent() JSON parser failed and dumped the raw response. "
            f"Content starts with: {content[:200]}..."
        )

    def test_call_agent_handles_multiple_json_objects(self):
        """call_agent() uses json.loads() which only parses ONE JSON object.
        But the LLM can return multiple JSON objects (as seen in live_session.json).
        The parser silently drops all but the first or returns raw text."""
        source = _read_source("seac_collaborative_session.py")

        # Check if there's any handling for multiple JSON objects
        has_multi_json_handling = any(kw in source for kw in [
            "json.JSONDecodeError",  # this exists but in a bare except
            "splitlines",
            "json_objects",
            "multiple",
            "ndjson",
            "json.loads" and "for" and "split",  # iterating over multiple objects
        ])

        # The bare except on line 187 catches ALL exceptions and falls back
        # to returning {"dialog": text} - which means the raw JSON becomes dialog
        assert "except:" not in source or "except json.JSONDecodeError" in source, (
            "call_agent() uses a bare 'except:' clause that silently swallows "
            "JSON parse errors and returns the raw text as 'dialog'. "
            "This is why the Orchestrator's message contains raw JSON."
        )

    def test_call_agent_bare_except_hides_errors(self):
        """The call_agent method uses 'except:' (bare except) which catches
        ALL exceptions silently, making it impossible to detect failures."""
        source = _read_source("seac_collaborative_session.py")
        # Find the try/except in call_agent
        func_source = source.split("async def call_agent")[1]
        func_source = func_source.split("\n    async def ")[0]  # until next method

        # Count bare excepts
        lines = func_source.split("\n")
        bare_excepts = [
            (i, line.strip()) for i, line in enumerate(lines)
            if line.strip() == "except:"
        ]
        assert len(bare_excepts) == 0, (
            f"Found {len(bare_excepts)} bare 'except:' clause(s) in call_agent(). "
            "This silently swallows all errors including JSON parse failures, "
            "returning raw text as if it were a valid agent response."
        )


# ============================================================================
# CATEGORY 6: No-op functions pretending to be implemented
# ============================================================================


class TestNoOpFunctions:
    """Detect functions that pretend to be implemented but do nothing."""

    def test_handle_specialist_channel_is_noop(self):
        """handle_specialist_channel() contains only 'pass'.
        It claims to handle messages in specialist channels but does nothing."""
        source = _read_source("seac_discord_bot.py")
        func_source = source.split("async def handle_specialist_channel")[1]
        # Get just this function's body (until next function)
        func_body = func_source.split("\nasync def ")[0].split("\ndef ")[0]

        # Remove comments and docstrings, check if only 'pass' remains
        lines = [
            l.strip() for l in func_body.split("\n")
            if l.strip()
            and not l.strip().startswith("#")
            and not l.strip().startswith('"""')
            and not l.strip().startswith("'''")
        ]
        # Filter out the function signature itself
        functional_lines = [
            l for l in lines
            if l != "pass" and not l.startswith("def ") and not l.startswith("async def")
        ]
        assert len(functional_lines) > 0, (
            "handle_specialist_channel() is a no-op (contains only 'pass'). "
            "This function pretends to handle specialist channel messages "
            "but does nothing. The comment says 'This is where agents would "
            "respond and negotiate' - but it's never been implemented."
        )

    def test_handle_coordination_is_noop(self):
        """handle_coordination() contains only 'pass'.
        It claims to handle coordination messages but does nothing."""
        source = _read_source("seac_discord_bot.py")
        func_source = source.split("async def handle_coordination")[1]
        func_body = func_source.split("\nasync def ")[0].split("\ndef ")[0].split("\n@")[0]

        lines = [
            l.strip() for l in func_body.split("\n")
            if l.strip()
            and not l.strip().startswith("#")
            and not l.strip().startswith('"""')
            and not l.strip().startswith("'''")
        ]
        functional_lines = [
            l for l in lines
            if l != "pass" and not l.startswith("def ") and not l.startswith("async def")
        ]
        assert len(functional_lines) > 0, (
            "handle_coordination() is a no-op (contains only 'pass'). "
            "The coordination channel is a core feature of multi-agent systems "
            "but this handler does nothing."
        )

    def test_collab_command_fires_and_forgets(self):
        """The !collab command spawns a subprocess and immediately returns.
        There is no monitoring, no result collection, no error handling."""
        source = _read_source("seac_discord_bot.py")
        func_source = source.split("async def cmd_collab")[1]
        func_body = func_source.split("\nasync def ")[0].split("\n@")[0]

        # Check for process monitoring
        has_monitoring = any(kw in func_body for kw in [
            "wait()", "communicate()", "poll()", "returncode",
            "subprocess.check", "subprocess.run",
        ])
        assert has_monitoring, (
            "!collab command uses subprocess.Popen() and never checks the result. "
            "It's a fire-and-forget: no monitoring, no error handling, "
            "no way to know if the collaboration actually ran."
        )

    def test_call_claude_returns_placeholder_without_api_key(self):
        """call_claude() in seac_smart_worker.py returns a hardcoded
        placeholder string when ANTHROPIC_API_KEY is not set,
        pretending to have done work."""
        source = _read_source("seac_smart_worker.py")
        assert "# Demo Response" not in source and "placeholder response" not in source, (
            "call_claude() returns a hardcoded '# Demo Response' placeholder "
            "when API key is missing. This means the system can appear to work "
            "while producing no real output."
        )


# ============================================================================
# CATEGORY 7: Orchestrator lacks real planning
# ============================================================================


class TestOrchestratorPlanning:
    """Verify the orchestrator does actual task planning and feedback."""

    def test_orchestrator_has_no_feedback_loop(self):
        """The orchestrator formalizes once and delegates. There is no
        mechanism to receive results back from agents and re-plan."""
        source = _read_source("seac_orchestrator.py")

        # Look for any feedback/re-planning mechanism
        has_feedback = any(kw in source for kw in [
            "check_results", "review_deliverable", "re_plan",
            "feedback_loop", "iterate", "revise_plan",
            "agent_response", "collect_results",
        ])
        assert has_feedback, (
            "Orchestrator has no feedback loop. It formalizes a request, "
            "creates subtasks, and delegates - but never checks results, "
            "never re-plans, and never adjusts based on agent output."
        )

    def test_orchestrator_subtask_execution_is_sequential_only(self):
        """Subtasks are always executed sequentially (ORDER BY sub.sequence).
        A real orchestrator would identify parallelizable tasks."""
        source = _read_source("seac_orchestrator.py")
        assert "ORDER BY sub.sequence" not in source or "parallel" in source.lower(), (
            "Orchestrator delegates subtasks in fixed sequential order "
            "(ORDER BY sub.sequence) with no parallel execution support."
        )

    def test_smart_worker_is_single_process_poller(self):
        """The smart worker runs as a single process polling loop
        every 30 seconds. There are no distributed agents."""
        source = _read_source("seac_smart_worker.py")
        assert "asyncio.sleep(30)" not in source or "multiprocessing" in source, (
            "Smart worker is a single process that polls every 30 seconds. "
            "There are no distributed agents, no message queues, "
            "no event-driven architecture."
        )

    def test_find_matching_agents_uses_keyword_not_semantic(self):
        """find_matching_agents() in the Discord bot uses a hardcoded
        keyword->capability mapping, not semantic understanding."""
        source = _read_source("seac_discord_bot.py")
        func_source = source.split("def find_matching_agents")[1]
        func_body = func_source.split("\ndef ")[0].split("\nasync def ")[0]

        # Count hardcoded keyword entries
        keyword_entries = func_body.count('":')
        assert keyword_entries < 5, (
            f"find_matching_agents() contains {keyword_entries} hardcoded keyword mappings. "
            "Agent matching should use semantic understanding or capability queries, "
            "not a giant keyword->capability dictionary."
        )


# ============================================================================
# CATEGORY 8: Structural deception patterns
# ============================================================================


class TestStructuralDeception:
    """Detect patterns where the code structure itself is deceptive."""

    def test_agent_count_vs_actual_processes(self):
        """5 agents are defined but they all run in a single Python process
        with a single event loop. There are 0 independent agent processes."""
        source = _read_source("seac_collaborative_session.py")
        # Count agent definitions
        agent_count = source.count('"emoji"')
        # Check for any process spawning
        process_spawning = any(kw in source for kw in [
            "Process(", "Thread(", "subprocess", "multiprocessing",
            "create_task", "asyncio.gather",
        ])
        assert process_spawning, (
            f"{agent_count} agents are defined but 0 independent processes are spawned. "
            "All agents run sequentially in a single Python coroutine."
        )

    def test_no_agent_to_agent_messaging_protocol(self):
        """There is no message queue, pub/sub, or any inter-agent
        communication protocol. Agents communicate only through the
        shared context string passed by the orchestrator."""
        source = _read_source("seac_collaborative_session.py")
        has_messaging = any(kw in source for kw in [
            "message_queue", "pubsub", "channel", "inbox", "outbox",
            "send_message", "receive_message", "subscribe", "publish",
            "rabbitmq", "redis", "kafka", "zmq", "nats",
        ])
        assert has_messaging, (
            "No inter-agent messaging protocol found. "
            "Agents have no way to communicate with each other. "
            "The only communication is through a shared context string "
            "passed unidirectionally by the run_collaboration() script."
        )

    def test_session_file_is_only_output(self):
        """The entire 'collaboration' outputs only a JSON file and
        console prints. There are no actual artifacts (designs, code,
        simulations) produced."""
        source = _read_source("seac_collaborative_session.py")
        # Check for any actual file creation beyond the session JSON
        has_artifact_creation = any(kw in source for kw in [
            ".py", ".gds", ".spice", ".lean",
            "savefig", "write_text", "open(", "gdsfactory",
        ])
        # SESSION_FILE.write_text is the only file write
        writes = [
            line.strip() for line in source.split("\n")
            if "write_text" in line or "savefig" in line or "open(" in line
        ]
        non_session_writes = [w for w in writes if "SESSION_FILE" not in w]
        assert len(non_session_writes) > 0, (
            "The collaborative session produces ZERO artifacts beyond the session JSON. "
            "No code files, no simulation results, no designs are actually created. "
            f"Only write found: SESSION_FILE.write_text(). Writes: {writes}"
        )


# ============================================================================
# CATEGORY 9 (Round 2): JSON parser vulnerability
# ============================================================================


class TestJSONParserRobustness:
    """The parse_json_response function must handle edge cases."""

    def test_parse_json_handles_braces_in_strings(self):
        """
        Deception (Round 2): parse_json_response() in seac_api.py uses a
        character-by-character brace depth counter to extract JSON. This
        breaks when JSON values contain '{' or '}' in strings, e.g.:
        {"dialog": "Use {x} = {y+z} for this calculation"}
        The depth counter would end too early at the first unmatched '}'.
        """
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))
        try:
            from seac_api import parse_json_response

            # This input has braces INSIDE a JSON string value
            test_input = '{"dialog": "Use {x} = {y+z} for calculation", "code": null}'
            result = parse_json_response(test_input)
            assert result["dialog"] == "Use {x} = {y+z} for calculation", (
                f"parse_json_response broke on braces in strings: {result}"
            )
        except (ImportError, ModuleNotFoundError):
            pytest.skip("Cannot import seac_api (missing dependencies)")
        finally:
            sys.path.pop(0)
