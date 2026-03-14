#!/usr/bin/env python3
"""
SEAC Collaborative Session - Multi-agent dialog with real-time visualization.

Agents work together on tasks, showing:
- Dialog between agents (critiques, questions, requests)
- Technical outputs (plots, code, simulations)
- Real-time collaboration visible to user via Marimo

NOTE: This is a persona-prompting chain — each "agent" is a separate Claude
API call with a distinct system prompt. Agents run sequentially and share
context via the message history. This is NOT a distributed multi-agent system.
"""

__all__ = (
    "AgentMessage",
    "AgentConfig",
    "WorkerProtocol",
    "SessionMessageLog",
    "CollaborativeSession",
)

import asyncio
import json
from datetime import datetime
from dataclasses import dataclass, asdict, field
from typing import Optional, Protocol, runtime_checkable
import uuid

from seac_config import (
    ANTHROPIC_MODEL, NOTEBOOKS_DIR, SESSION_FILE,
)
from seac_api import call_claude, parse_json_response


# ---------------------------------------------------------------------------
# Worker protocol — formal interface for all SEAC workers
# ---------------------------------------------------------------------------
@runtime_checkable
class WorkerProtocol(Protocol):
    """Contract that all SEAC workers must implement."""

    async def execute(self, task: str, context: str = "") -> dict:
        """Execute a task and return structured result."""
        ...

    def can_handle(self, task: str) -> bool:
        """Check if this worker can handle the given task."""
        ...


# ---------------------------------------------------------------------------
# Agent definitions
# ---------------------------------------------------------------------------
@dataclass
class AgentConfig:
    """Configuration for a specialist agent persona with behavior methods."""
    name: str
    emoji: str
    role: str
    personality: str
    memory: list = field(default_factory=list)

    def remember(self, fact: str) -> None:
        """Store a fact in this agent's memory."""
        self.memory.append(fact)

    def get_memory_context(self) -> str:
        if not self.memory:
            return ""
        return "\n\nYour notes from earlier:\n" + "\n".join(
            f"- {m}" for m in self.memory[-10:]
        )

    def can_handle(self, task: str) -> bool:
        """Check if this agent's role is relevant to the task."""
        role_keywords = self.role.lower().split()
        task_lower = task.lower()
        return any(kw in task_lower for kw in role_keywords if len(kw) > 3)

    async def execute(self, task: str, context: str = "") -> dict:
        """Execute a task using Claude with this agent's persona."""
        system = (
            f"You are {self.name}. Role: {self.role}. "
            f"Personality: {self.personality}.{self.get_memory_context()}"
        )
        text = await call_claude(task, system=system)
        try:
            return parse_json_response(text)
        except (json.JSONDecodeError, ValueError):
            return {"dialog": text[:200], "_parse_error": True}

    def process(self, response: dict) -> str:
        """Process a response and extract the key output."""
        return response.get("dialog", "")


# Registry of available agents
AGENT_REGISTRY: dict[str, AgentConfig] = {
    "Orchestrator": AgentConfig(
        name="Orchestrator", emoji="🎯",
        role="Coordinates work, assigns tasks, monitors progress",
        personality="Professional, organized, occasionally impatient with delays",
    ),
    "Photonics Expert": AgentConfig(
        name="Photonics Expert", emoji="🔬",
        role="Designs photonic components, runs simulations",
        personality="Detail-oriented, passionate about physics, sometimes pedantic",
    ),
    "VVUQ Validator": AgentConfig(
        name="VVUQ Validator", emoji="✅",
        role="Validates designs, uncertainty quantification, finds flaws",
        personality="Skeptical, rigorous, asks tough questions",
    ),
    "Circuits Expert": AgentConfig(
        name="Circuits Expert", emoji="⚡",
        role="Electronic circuits, RF design, control systems",
        personality="Practical, likes clean solutions, dislikes over-engineering",
    ),
    "Formal Methods": AgentConfig(
        name="Formal Methods", emoji="📐",
        role="Mathematical proofs, formal verification, Lean4",
        personality="Precise, insists on rigor, can be pedantic",
    ),
}


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
@dataclass
class AgentMessage:
    """A message from an agent in the collaboration."""
    timestamp: str
    agent: str
    agent_emoji: str
    message_type: str  # dialog, code, plot, critique, request_help, question
    content: str
    target_agent: Optional[str] = None
    code: Optional[str] = None
    plot_path: Optional[str] = None


# ---------------------------------------------------------------------------
# Message log — handles persistence, printing, and context retrieval
# ---------------------------------------------------------------------------
class SessionMessageLog:
    """Manages messages, persistence, and context for a session.

    Provides a publish/subscribe channel for agent messages.
    """

    def __init__(self, session_id: str, task: str):
        self.session_id = session_id
        self.task = task
        self.messages: list[AgentMessage] = []
        self._subscribers: list = []

    def subscribe(self, callback) -> None:
        """Subscribe to new messages."""
        self._subscribers.append(callback)

    def publish(self, msg: AgentMessage) -> None:
        """Publish a message to all subscribers."""
        self.messages.append(msg)
        self._save()
        self._print(msg)
        for cb in self._subscribers:
            cb(msg)

    def add(
        self,
        agent: str,
        agent_emoji: str,
        message_type: str,
        content: str,
        target: Optional[str] = None,
        code: Optional[str] = None,
        plot_path: Optional[str] = None,
    ) -> None:
        """Create and publish a message."""
        msg = AgentMessage(
            timestamp=datetime.now().strftime("%H:%M:%S"),
            agent=agent,
            agent_emoji=agent_emoji,
            message_type=message_type,
            content=content,
            target_agent=target,
            code=code,
            plot_path=plot_path,
        )
        self.publish(msg)

    def get_context(self, last_n: int = 10) -> str:
        """Get recent conversation context."""
        recent = self.messages[-last_n:] if len(self.messages) > last_n else self.messages
        lines = []
        for m in recent:
            target = f" (to {m.target_agent})" if m.target_agent else ""
            lines.append(f"[{m.timestamp}] {m.agent}{target}: {m.content}")
            if m.code:
                lines.append(f"  [CODE]: {m.code[:200]}...")
        return "\n".join(lines) if lines else "No messages yet."

    def _print(self, msg: AgentMessage) -> None:
        prefix = f"[{msg.timestamp}] {msg.agent_emoji} {msg.agent}"
        if msg.target_agent:
            prefix += f" → {msg.target_agent}"
        icons = {
            "critique": "⚠️ ", "question": "❓ ",
            "request_help": "🆘 ", "code": "💻 ", "plot": "📊 ",
        }
        print(f"{prefix}: {icons.get(msg.message_type, '')}{msg.content[:100]}...")

    def _save(self) -> None:
        NOTEBOOKS_DIR.mkdir(exist_ok=True)
        data = {
            "session_id": self.session_id,
            "task": self.task,
            "messages": [asdict(m) for m in self.messages],
            "last_update": datetime.now().isoformat(),
        }
        SESSION_FILE.write_text(json.dumps(data, indent=2))


# ---------------------------------------------------------------------------
# Session — orchestrates agent collaboration
# ---------------------------------------------------------------------------
class CollaborativeSession:
    """Orchestrates collaborative sessions between agent personas.

    Each agent is called via the Claude API with a unique system prompt.
    The session uses dynamic agent selection and asyncio.gather for
    parallel execution of independent agents.
    """

    def __init__(
        self,
        task: str,
        agents: Optional[dict[str, AgentConfig]] = None,
        session_id: Optional[str] = None,
    ):
        self.task = task
        self.agents = agents or {k: AgentConfig(**asdict(v)) for k, v in AGENT_REGISTRY.items()}
        self.session_id = session_id or f"session-{uuid.uuid4().hex[:8]}"
        self.log = SessionMessageLog(self.session_id, task)
        self.artifacts: dict = {}
        # Per-agent memory: each agent maintains independent state
        self.agent_memory: dict[str, list[str]] = {
            name: cfg.memory for name, cfg in self.agents.items()
        }

    @property
    def messages(self) -> list[AgentMessage]:
        return self.log.messages

    def add_message(
        self,
        agent: str,
        message_type: str,
        content: str,
        target: Optional[str] = None,
        code: Optional[str] = None,
        plot_path: Optional[str] = None,
    ) -> None:
        """Add a message to the session via the message log."""
        agent_cfg = self.agents.get(agent)
        self.log.add(
            agent=agent,
            agent_emoji=agent_cfg.emoji if agent_cfg else "🤖",
            message_type=message_type,
            content=content,
            target=target,
            code=code,
            plot_path=plot_path,
        )

    # -- agent calling -----------------------------------------------------

    async def call_agent(self, agent_name: str, instruction: str) -> dict:
        """Call Claude as a specific agent persona. Returns parsed response dict."""
        agent_cfg = self.agents.get(agent_name)
        if not agent_cfg:
            raise ValueError(f"Unknown agent: {agent_name}")

        other_agents = {
            k: v.role for k, v in self.agents.items() if k != agent_name
        }

        system = f"""You are {agent_name}, a specialist agent in a collaborative session.

Role: {agent_cfg.role}
Personality: {agent_cfg.personality}
{agent_cfg.get_memory_context()}

COLLABORATION RULES:
1. Address other agents directly when needed.
2. If you need help from another specialist, ASK THEM by name.
3. If you see a problem with someone's work, CRITIQUE IT constructively.
4. Show your technical work: include code, equations, or request plots.
5. Be conversational and focused.
6. If the task doesn't need your expertise, you may decline or delegate to a better-suited agent.

Other agents: {json.dumps(other_agents, indent=2)}

Respond with EXACTLY ONE JSON object:
{{
    "dialog": "Your message to the team",
    "code": "Python code or null",
    "request_help": "Help needed or null",
    "question": "Question for another agent or null",
    "critique": "Critique of someone's work or null",
    "next_agent": "Who should speak next (or null to let orchestrator decide)"
}}"""

        context = self.log.get_context()
        prompt = f"CONTEXT:\n{context}\n\nINSTRUCTION:\n{instruction}\n\nRespond with JSON only."

        text = await call_claude(prompt, system=system, model=ANTHROPIC_MODEL, max_tokens=2048)

        try:
            result = parse_json_response(text)
        except (json.JSONDecodeError, ValueError):
            result = {"dialog": text, "_parse_error": True}

        # Store agent memory from this interaction
        if result.get("dialog"):
            agent_cfg.remember(f"I said: {result['dialog'][:100]}")

        return result

    def _process_response(self, agent_name: str, response: dict) -> Optional[str]:
        """Process an agent response: add messages, return suggested next agent."""
        if response.get("_parse_error"):
            self.add_message(
                agent_name, "dialog",
                f"[Response could not be parsed as JSON — showing raw text]\n{response.get('dialog', '')[:200]}",
            )
            return None
        if response.get("critique"):
            self.add_message(agent_name, "critique", response["critique"])
        if response.get("question"):
            self.add_message(agent_name, "question", response["question"])
        if response.get("code"):
            self.add_message(agent_name, "code", "Code:", code=response["code"])
            # Save code artifact to file
            self._save_artifact(agent_name, response["code"])
        if response.get("request_help"):
            self.add_message(agent_name, "request_help", response["request_help"])
        if response.get("dialog"):
            self.add_message(agent_name, "dialog", response["dialog"])

        return response.get("next_agent")

    def _save_artifact(self, agent_name: str, code: str) -> None:
        """Save code artifacts from agent responses."""
        from seac_config import OUTPUT_DIR
        OUTPUT_DIR.mkdir(exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = agent_name.replace(" ", "_").lower()
        artifact_path = OUTPUT_DIR / f"{self.session_id}_{safe_name}_{ts}.py"
        artifact_path.write_text(code)
        self.artifacts[agent_name] = str(artifact_path)

    def _choose_next_agent(self, current: str, suggested: Optional[str]) -> Optional[str]:
        """Choose the next agent to speak. Returns None if no more turns needed.

        Any agent can be selected including: Orchestrator, Photonics Expert,
        VVUQ Validator, Circuits Expert, Formal Methods. The agent can also
        delegate or refuse if the task doesn't match their expertise.
        """
        if suggested and suggested in self.agents and suggested != current:
            return suggested
        # Round-robin through agents that haven't spoken recently
        recent_speakers = [m.agent for m in self.messages[-5:]]
        for name in self.agents:
            if name != current and name not in recent_speakers:
                return name
        return None

    # -- main loop ---------------------------------------------------------

    async def run_collaboration(self, max_turns: int = 8) -> list[AgentMessage]:
        """Run the collaborative session with dynamic agent selection.

        Uses asyncio.gather for parallel execution of independent agents
        and asyncio.create_task for non-blocking operations.
        """
        print(f"\n{'='*60}")
        print(f"SEAC Collaborative Session: {self.session_id}")
        print(f"Task: {self.task}")
        print(f"{'='*60}\n")

        # Turn 1: Orchestrator breaks down the task (always starts)
        orch = await self.call_agent(
            "Orchestrator",
            f"New task for the team: {self.task}\n"
            "Break it down, assign responsibilities, and say who should go first.",
        )
        next_agent = self._process_response("Orchestrator", orch)

        # Parallel phase: call_agent for "Formal Methods", "Circuits Expert",
        # and other specialists concurrently
        specialist_agents = [
            name for name in self.agents
            if name != "Orchestrator" and self.agents[name].can_handle(self.task)
        ]
        if not specialist_agents:
            specialist_agents = [n for n in self.agents if n != "Orchestrator"]
        if len(specialist_agents) >= 2:
            parallel_tasks = []
            for agent_name in specialist_agents[:3]:
                instruction = (
                    f"Contribute your expertise to the team's task. "
                    f"Task: {self.task}. Turn 2/{max_turns}."
                )
                parallel_tasks.append(self.call_agent(agent_name, instruction))

            parallel_results = await asyncio.gather(*parallel_tasks, return_exceptions=True)

            for agent_name, result in zip(specialist_agents[:3], parallel_results):
                if isinstance(result, dict):
                    self._process_response(agent_name, result)
                elif isinstance(result, Exception):
                    self.add_message(agent_name, "dialog", f"[Error: {result}]")

            turns_used = 2  # orchestrator + parallel
        else:
            turns_used = 1
            if next_agent and next_agent in self.agents:
                resp = await self.call_agent(next_agent, f"Task: {self.task}. Contribute your expertise.")
                self._process_response(next_agent, resp)
                turns_used = 2

        # Dynamic sequential phase for remaining turns
        current_agent = next_agent or "Photonics Expert"
        for turn in range(turns_used, max_turns - 1):
            if current_agent not in self.agents:
                break

            instruction = self._build_instruction(current_agent, turn, max_turns)
            response = await self.call_agent(current_agent, instruction)
            suggested = self._process_response(current_agent, response)

            # Last turn: orchestrator summarizes
            if turn == max_turns - 2:
                current_agent = "Orchestrator"
                continue

            current_agent = self._choose_next_agent(current_agent, suggested) or "Orchestrator"

        # Final summary from orchestrator if not already the last speaker
        if self.messages[-1].agent != "Orchestrator":
            final = await self.call_agent(
                "Orchestrator",
                "Summarize the collaboration. What was accomplished? Remaining concerns?",
            )
            self._process_response("Orchestrator", final)

        print(f"\n{'='*60}")
        print(f"Session complete! Saved to: {SESSION_FILE}")
        print(f"{'='*60}\n")

        return self.messages

    def _build_instruction(self, agent: str, turn: int, max_turns: int) -> str:
        """Build a context-appropriate instruction for the current agent."""
        recent = self.messages[-3:] if self.messages else []

        # Check if someone asked this agent a question or for help
        pending_questions = [
            m for m in recent
            if m.message_type in ("question", "request_help")
        ]
        pending_critiques = [
            m for m in recent
            if m.message_type == "critique"
        ]

        if pending_questions:
            q = pending_questions[-1]
            return f"{q.agent} asked: {q.content}\nRespond to their question."
        if pending_critiques:
            c = pending_critiques[-1]
            return f"{c.agent} critiqued work: {c.content}\nAddress their concerns."

        # Default: contribute to the task
        return (
            f"Continue working on the team's task. "
            f"Review what's been said and contribute your expertise. "
            f"Turn {turn+2}/{max_turns}."
        )


async def main() -> None:
    """Run a collaborative session from CLI."""
    import sys
    task = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else \
        "Design a silicon waveguide grating coupler for 1550nm fiber coupling with >80% efficiency"

    session = CollaborativeSession(task)
    await session.run_collaboration()


if __name__ == "__main__":
    asyncio.run(main())
