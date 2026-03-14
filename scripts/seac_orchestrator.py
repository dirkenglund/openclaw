#!/usr/bin/env python3
"""
SEAC Orchestrator - LLM-powered task formalization and delegation.

1. Receives raw requests from Discord/API
2. Uses Claude to formalize into structured specs
3. Breaks down into subtasks
4. Delegates to appropriate specialist agents
5. Monitors progress
"""

__all__ = (
    "FormalSpec",
    "formalize_request",
    "create_formal_contract",
    "delegate_subtasks",
    "orchestrate_request",
    "collect_results",
    "review_deliverable",
)

import asyncio
import json
from datetime import datetime
from dataclasses import dataclass, asdict
from pathlib import Path

from seac_config import (
    OUTPUT_DIR, POLL_INTERVAL_ORCHESTRATOR,
)
from seac_api import call_claude, parse_json_response, get_neo4j_driver, send_discord


@dataclass
class FormalSpec:
    """Formalized task specification."""
    title: str
    domain: str
    requirements: list[str]
    constraints: list[str]
    deliverables: list[str]
    acceptance_criteria: list[str]
    estimated_complexity: str
    subtasks: list[dict]


async def formalize_request(raw_request: str) -> FormalSpec:
    """Use Claude to formalize a raw request into structured specification."""

    system_prompt = """You are a technical project manager specializing in silicon photonics, circuits, and formal verification.

Take raw requests and formalize them into structured specifications.

ALWAYS respond with valid JSON in this exact format:
{
    "title": "Brief descriptive title",
    "domain": "photonics|circuits|verification|quantum|general",
    "requirements": ["List of functional requirements"],
    "constraints": ["Physical/technical constraints"],
    "deliverables": ["Expected outputs"],
    "acceptance_criteria": ["How to verify success"],
    "estimated_complexity": "simple|medium|complex",
    "subtasks": [
        {"title": "Subtask 1", "agent": "Photonics Expert", "description": "What to do"},
        {"title": "Subtask 2", "agent": "VVUQ Validator", "description": "Validate the design"}
    ]
}

Available agents:
- Photonics Expert: Silicon photonics, waveguides, ring resonators, gratings, WDM
- Circuits Expert: Analog/digital circuits, SPICE simulation, amplifiers
- VVUQ Validator: Verification, validation, uncertainty quantification
- Formal Methods: Lean4 proofs, theorem proving
- Code Reviewer: Security audits, code quality

Be specific and technical."""

    prompt = f"Formalize this request:\n\nREQUEST: {raw_request}\n\nRespond with JSON only."
    response = await call_claude(prompt, system_prompt)

    try:
        data = parse_json_response(response)
        return FormalSpec(
            title=data.get("title", "Untitled Task"),
            domain=data.get("domain", "general"),
            requirements=data.get("requirements", []),
            constraints=data.get("constraints", []),
            deliverables=data.get("deliverables", []),
            acceptance_criteria=data.get("acceptance_criteria", []),
            estimated_complexity=data.get("estimated_complexity", "medium"),
            subtasks=data.get("subtasks", []),
        )
    except (json.JSONDecodeError, ValueError) as e:
        print(f"[Orchestrator] JSON parse error: {e}")
        return FormalSpec(
            title=raw_request[:50],
            domain="general",
            requirements=[raw_request],
            constraints=[],
            deliverables=["Design document", "Implementation"],
            acceptance_criteria=["Meets requirements"],
            estimated_complexity="medium",
            subtasks=[{"title": "Execute task", "agent": "General", "description": raw_request}],
        )


async def create_formal_contract(
    spec: FormalSpec,
    requester: str,
    discord_channel: str = None,
    driver=None,
) -> str:
    """Create a formal contract in Neo4j from the specification."""
    import uuid
    contract_id = f"formal-{uuid.uuid4().hex[:8]}"

    driver = driver or get_neo4j_driver()
    if not driver:
        raise RuntimeError("Neo4j driver not available")

    async with driver.session() as session:
        await session.run("""
            CREATE (c:Contract {
                contract_id: $contract_id,
                title: $title,
                domain: $domain,
                requirements: $requirements,
                constraints: $constraints,
                deliverables: $deliverables,
                acceptance_criteria: $acceptance_criteria,
                complexity: $complexity,
                status: "FORMALIZED",
                created_at: datetime(),
                created_by: $requester,
                discord_channel: $discord_channel,
                is_formal: true
            })
        """,
            contract_id=contract_id,
            title=spec.title,
            domain=spec.domain,
            requirements=spec.requirements,
            constraints=spec.constraints,
            deliverables=spec.deliverables,
            acceptance_criteria=spec.acceptance_criteria,
            complexity=spec.estimated_complexity,
            requester=requester,
            discord_channel=discord_channel,
        )

        # Batch-create subtasks with UNWIND
        if spec.subtasks:
            subtasks_data = [
                {
                    "subtask_id": f"{contract_id}-{i+1}",
                    "title": s.get("title", f"Subtask {i+1}"),
                    "description": s.get("description", ""),
                    "agent": s.get("agent", "General"),
                    "sequence": i + 1,
                }
                for i, s in enumerate(spec.subtasks)
            ]
            await session.run("""
                MATCH (parent:Contract {contract_id: $parent_id})
                UNWIND $subtasks AS sub
                CREATE (s:Contract {
                    contract_id: sub.subtask_id,
                    title: sub.title,
                    description: sub.description,
                    assigned_agent: sub.agent,
                    status: "PENDING",
                    sequence: sub.sequence,
                    created_at: datetime()
                })
                CREATE (parent)-[:HAS_SUBTASK]->(s)
            """, parent_id=contract_id, subtasks=subtasks_data)

    return contract_id


async def delegate_subtasks(contract_id: str, driver=None) -> None:
    """Award subtasks to appropriate agents."""
    driver = driver or get_neo4j_driver()
    if not driver:
        return

    async with driver.session() as session:
        await session.run("""
            MATCH (parent:Contract {contract_id: $contract_id})-[:HAS_SUBTASK]->(sub:Contract)
            WHERE sub.status = 'PENDING'
            SET sub.status = 'AWARDED',
                sub.awarded_to = sub.assigned_agent,
                sub.awarded_at = datetime()
        """, contract_id=contract_id)

    print(f"[Orchestrator] Delegated subtasks for {contract_id}")


async def orchestrate_request(
    raw_request: str,
    requester: str = "system",
    discord_channel: str = None,
) -> str:
    """Main orchestration flow: formalize -> create contract -> delegate."""
    print(f"\n[Orchestrator] Received: {raw_request[:100]}...")

    spec = await formalize_request(raw_request)
    print(f"[Orchestrator] Formalized: {spec.title} ({spec.domain}, {spec.estimated_complexity})")

    OUTPUT_DIR.mkdir(exist_ok=True)
    contract_id = await create_formal_contract(spec, requester, discord_channel)

    spec_file = OUTPUT_DIR / f"{contract_id}_spec.json"
    spec_file.write_text(json.dumps(asdict(spec), indent=2))

    if discord_channel:
        spec_summary = "\n".join(f"- {r}" for r in spec.requirements[:5])
        subtask_list = "\n".join(
            f"  {i+1}. {s['title']} -> {s['agent']}"
            for i, s in enumerate(spec.subtasks[:5])
        )
        await send_discord(
            discord_channel,
            f"**Formal Specification Created**\n"
            f"Contract: `{contract_id}`\n"
            f"Title: **{spec.title}**\n"
            f"Domain: {spec.domain} | Complexity: {spec.estimated_complexity}\n\n"
            f"**Requirements:**\n{spec_summary}\n\n"
            f"**Work Breakdown:**\n{subtask_list}\n\n"
            f"Use `!approve {contract_id}` to start execution.",
        )

    await delegate_subtasks(contract_id)
    return contract_id


async def collect_results(contract_id: str, driver=None) -> list[dict]:
    """Collect deliverable results from completed subtasks — feedback loop."""
    driver = driver or get_neo4j_driver()
    if not driver:
        return []

    async with driver.session() as session:
        result = await session.run("""
            MATCH (parent:Contract {contract_id: $contract_id})-[:HAS_SUBTASK]->(sub:Contract)
            WHERE sub.status = 'COMPLETED'
            RETURN sub.contract_id as id, sub.title as title,
                   sub.deliverable_summary as summary, sub.assigned_agent as agent
        """, contract_id=contract_id)
        return [dict(r) async for r in result]


async def review_deliverable(contract_id: str, deliverable_summary: str, driver=None) -> dict:
    """Review a deliverable and decide whether to accept, revise, or re_plan."""
    review = await call_claude(
        f"Review this deliverable for contract {contract_id}:\n{deliverable_summary}\n\n"
        "Respond with JSON: {\"verdict\": \"accept|revise|re_plan\", \"feedback\": \"...\"}",
        system="You are a technical reviewer. Be rigorous.",
    )
    try:
        return parse_json_response(review)
    except (json.JSONDecodeError, ValueError):
        return {"verdict": "accept", "feedback": review[:200]}


async def process_negotiating_contracts() -> None:
    """Find NEGOTIATING contracts and orchestrate them."""
    driver = get_neo4j_driver()
    if not driver:
        return

    async with driver.session() as session:
        result = await session.run("""
            MATCH (c:Contract)
            WHERE c.status = 'NEGOTIATING'
            AND c.is_formal IS NULL
            RETURN c.contract_id as id, c.description as description,
                   c.created_by as requester, c.discord_channel as channel
            LIMIT 5
        """)
        contracts = [r async for r in result]

        for contract in contracts:
            await session.run("""
                MATCH (c:Contract {contract_id: $id})
                SET c.status = 'FORMALIZING'
            """, id=contract["id"])

            try:
                formal_id = await orchestrate_request(
                    contract["description"],
                    contract["requester"] or "unknown",
                    contract["channel"],
                )
                await session.run("""
                    MATCH (orig:Contract {contract_id: $orig_id})
                    MATCH (formal:Contract {contract_id: $formal_id})
                    SET orig.status = 'FORMALIZED',
                        orig.formal_contract_id = $formal_id
                    MERGE (orig)-[:FORMALIZED_AS]->(formal)
                """, orig_id=contract["id"], formal_id=formal_id)
            except Exception as e:
                print(f"[Orchestrator] Error: {e}")
                await session.run("""
                    MATCH (c:Contract {contract_id: $id})
                    SET c.status = 'NEGOTIATING'
                """, id=contract["id"])


async def main() -> None:
    """Run orchestrator loop."""
    print("SEAC Orchestrator Started")
    print("=" * 40)

    while True:
        try:
            await process_negotiating_contracts()
        except Exception as e:
            print(f"[Orchestrator] Error: {e}")
        await asyncio.sleep(POLL_INTERVAL_ORCHESTRATOR)


if __name__ == "__main__":
    asyncio.run(main())
