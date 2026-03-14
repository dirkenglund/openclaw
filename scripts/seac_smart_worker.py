#!/usr/bin/env python3
"""
SEAC Smart Worker - Executes awarded contracts and posts results.

1. Polls Neo4j for awarded contracts
2. Routes to domain-specific executors
3. Generates artifacts (code, plots)
4. Posts progress to Discord
"""

__all__ = (
    "execute_photonics_task",
    "execute_verification_task",
    "execute_circuits_task",
    "execute_code_review_task",
)

import asyncio
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from pathlib import Path
from datetime import datetime

from seac_config import OUTPUT_DIR, POLL_INTERVAL_WORKER, PLOT_COLORS
from seac_api import call_claude, send_discord, get_neo4j_driver


def generate_filter_response_plot(
    contract_id: str,
    output_dir: Path,
    description: str = "",
    kappa_values: list[float] | None = None,
    alpha: float = 0.98,
    fsr_nm: float = 3.2,
    channel_centers: list[float] | None = None,
) -> Path:
    """Generate a ring resonator filter response plot.

    Args:
        contract_id: Contract identifier for labeling.
        output_dir: Directory to save the plot.
        description: Task description to customize the plot title.
        kappa_values: Power coupling coefficients to sweep.
        alpha: Round-trip field amplitude (includes loss).
        fsr_nm: Free spectral range in nm.
        channel_centers: WDM channel center wavelengths in nm.

    Returns:
        Path to the saved plot file.
    """
    kappa_values = kappa_values or [0.01, 0.04, 0.1, 0.25]
    channel_centers = channel_centers or [1549.2, 1550.0, 1550.8, 1551.6]

    fig, axes = plt.subplots(2, 2, figsize=(12, 10))
    title = description[:60] if description else f'Photonic Filter Design: {contract_id}'
    fig.suptitle(title, fontsize=14, fontweight='bold')

    # Panel 1: Through-port spectrum
    ax1 = axes[0, 0]
    detuning = np.linspace(-2, 2, 1000)
    for kappa_sq in kappa_values:
        t = np.sqrt(1 - kappa_sq)
        phi = 2 * np.pi * detuning
        num = alpha**2 + t**2 - 2 * alpha * t * np.cos(phi)
        den = 1 + (alpha * t)**2 - 2 * alpha * t * np.cos(phi)
        T_dB = 10 * np.log10(np.clip(num / den, 1e-6, 1))
        ax1.plot(detuning, T_dB, linewidth=2, label=f'kappa^2={kappa_sq:.2f}')

    ax1.set_xlabel('Detuning (FSR)')
    ax1.set_ylabel('Through Port (dB)')
    ax1.set_title('Ring Resonator Through-Port Response')
    ax1.legend(loc='lower right')
    ax1.grid(True, alpha=0.3)
    ax1.set_ylim(-30, 2)

    # Panel 2: Drop port (WDM channels)
    ax2 = axes[0, 1]
    wavelengths_nm = np.linspace(1548, 1556, 2000)
    kappa_sq = kappa_values[2] if len(kappa_values) > 2 else 0.1
    t = np.sqrt(1 - kappa_sq)
    colors = PLOT_COLORS

    for i, lambda_res in enumerate(channel_centers[:4]):
        phi = 2 * np.pi * (wavelengths_nm - lambda_res) / fsr_nm
        num = kappa_sq**2 * alpha
        den = (1 - t**2 * alpha)**2 + 4 * t**2 * alpha * np.sin(phi / 2)**2
        T_drop = num / den
        T_drop = T_drop / np.max(T_drop)
        T_drop_dB = 10 * np.log10(np.clip(T_drop, 1e-6, 1))
        ax2.fill_between(wavelengths_nm, -40, T_drop_dB, alpha=0.3, color=colors[i % 4])
        ax2.plot(wavelengths_nm, T_drop_dB, color=colors[i % 4], linewidth=1.5,
                 label=f'Ch{i+1}: {lambda_res:.1f} nm')

    ax2.set_xlabel('Wavelength (nm)')
    ax2.set_ylabel('Drop Port (dB)')
    ax2.set_title(f'{len(channel_centers)}-Channel WDM Filter')
    ax2.legend(loc='upper right', fontsize=9)
    ax2.grid(True, alpha=0.3)
    ax2.set_ylim(-35, 2)

    # Panel 3: Q-factor vs coupling
    ax3 = axes[1, 0]
    kappa_range = np.linspace(0.01, 0.5, 100)
    Q = np.pi / (2 * kappa_range + 0.01)
    ax3.semilogy(kappa_range, Q, 'b-', linewidth=2)
    ax3.set_xlabel('Coupling Coefficient kappa')
    ax3.set_ylabel('Q Factor')
    ax3.set_title('Q Factor vs Coupling')
    ax3.grid(True, alpha=0.3)

    # Panel 4: Layout schematic
    ax4 = axes[1, 1]
    ax4.set_xlim(0, 100)
    ax4.set_ylim(0, 60)
    ax4.plot([10, 90], [15, 15], 'b-', linewidth=3)
    ax4.plot([10, 90], [45, 45], 'b-', linewidth=3)
    for i, (x, y) in enumerate([(30, 30), (50, 30), (70, 30)]):
        circle = plt.Circle((x, y), 8, fill=False, color='red', linewidth=2)
        ax4.add_patch(circle)
        ax4.text(x, y, f'R{i+1}', ha='center', va='center', fontsize=8)
    ax4.annotate('Input', xy=(5, 15), fontsize=10)
    ax4.annotate('Through', xy=(85, 15), fontsize=10)
    ax4.annotate('Drop', xy=(85, 45), fontsize=10)
    ax4.set_title('Lattice Filter Layout')
    ax4.set_aspect('equal')
    ax4.axis('off')

    plt.tight_layout()
    output_dir.mkdir(exist_ok=True)
    plot_file = output_dir / f"{contract_id}_filter_response.png"
    plt.savefig(plot_file, dpi=150, bbox_inches='tight', facecolor='white')
    plt.close()
    return plot_file


async def execute_photonics_task(contract_id: str, description: str) -> dict:
    """Execute a photonics design task."""
    await send_discord("photonics", f"Starting work on `{contract_id}`\n\n{description[:100]}...")

    design_response = await call_claude(
        f"Design request: {description}\n\nProvide:\n1. Key design parameters\n2. Python code\n3. Expected performance",
        system="You are a silicon photonics expert. Generate practical, working code.",
    )

    OUTPUT_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = OUTPUT_DIR / f"{contract_id}_{timestamp}_design.md"
    output_file.write_text(f"# Photonics Design: {contract_id}\n\n{design_response}")

    try:
        plot_file = generate_filter_response_plot(contract_id, OUTPUT_DIR, description=description)
    except Exception as e:
        print(f"[Smart Worker] Plot failed: {e}")
        plot_file = None

    summary = '\n'.join(design_response.split('\n')[:20])
    await send_discord("photonics",
        f"**Design Complete: `{contract_id}`**\n```\n{summary[:500]}\n```")

    if plot_file and plot_file.exists():
        await send_discord("photonics", f"Filter Response: `{contract_id}`", file_path=plot_file)

    return {"status": "completed", "output_file": str(output_file), "summary": summary[:200]}


async def execute_verification_task(contract_id: str, description: str) -> dict:
    """Execute a verification/validation task."""
    await send_discord("verification", f"Verifying: `{contract_id}`\n\n{description[:100]}...")

    result = await call_claude(
        f"Verify: {description}",
        system="You are a verification expert. Analyze rigorously. "
               "Provide: 1) Verification steps 2) Assumptions 3) Confidence 4) Caveats",
    )

    await send_discord("verification", f"**Verification: `{contract_id}`**\n```\n{result[:600]}\n```")
    return {"status": "completed", "result": result[:200]}


async def execute_circuits_task(contract_id: str, description: str) -> dict:
    """Execute a circuit design task."""
    await send_discord("circuits", f"Designing circuit: `{contract_id}`\n\n{description[:100]}...")

    result = await call_claude(
        f"Design circuit: {description}",
        system="You are a circuit design expert. Provide component values, schematics, performance.",
    )

    OUTPUT_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = OUTPUT_DIR / f"{contract_id}_{timestamp}_circuit.md"
    output_file.write_text(f"# Circuit Design: {contract_id}\n\n{result}")

    await send_discord("circuits", f"**Circuit Design: `{contract_id}`**\n```\n{result[:600]}\n```")
    return {"status": "completed", "output_file": str(output_file)}


async def execute_code_review_task(contract_id: str, description: str) -> dict:
    """Execute a code review task."""
    await send_discord("reviews", f"Reviewing: `{contract_id}`\n\n{description[:100]}...")

    result = await call_claude(
        f"Review: {description}",
        system="You are a senior code reviewer. Analyze for security, performance, quality. Be direct.",
    )

    await send_discord("reviews", f"**Review: `{contract_id}`**\n```\n{result[:600]}\n```")
    return {"status": "completed", "result": result[:200]}


# Task executor registry
TASK_EXECUTORS = {
    "photonics": execute_photonics_task,
    "photonic": execute_photonics_task,
    "waveguide": execute_photonics_task,
    "silicon": execute_photonics_task,
    "vvuq": execute_verification_task,
    "verification": execute_verification_task,
    "validate": execute_verification_task,
    "circuit": execute_circuits_task,
    "analog": execute_circuits_task,
    "review": execute_code_review_task,
    "security": execute_code_review_task,
}


def _resolve_executor(agent: str, caps: list[str]):
    """Resolve the appropriate executor for a task."""
    search_terms = [agent.lower()] + [c.lower() for c in caps]
    for term in search_terms:
        for keyword, executor in TASK_EXECUTORS.items():
            if keyword in term:
                return executor
    return None


async def process_awarded_contracts() -> None:
    """Process contracts awarded to SEAC agents."""
    driver = get_neo4j_driver()
    if not driver:
        return

    async with driver.session() as session:
        result = await session.run("""
            MATCH (c:Contract)
            WHERE c.status = 'AWARDED'
            AND c.awarded_to IS NOT NULL
            AND NOT EXISTS { MATCH (c)-[:HAS_DELIVERABLE]->() }
            RETURN c.contract_id as id, c.description as description,
                   c.awarded_to as agent, c.required_capabilities as caps
            LIMIT 5
        """)
        contracts = [r async for r in result]

        for contract in contracts:
            contract_id = contract["id"]
            description = contract["description"] or ""
            agent = contract["agent"] or ""
            caps = contract["caps"] or []
            if isinstance(caps, str):
                caps = [caps]

            print(f"\n[Smart Worker] Processing: {contract_id} (agent: {agent})")

            executor = _resolve_executor(agent, caps)
            if executor:
                task_result = await executor(contract_id, description)
            else:
                await send_discord("general", f"Working on: `{contract_id}`\n{description[:200]}")
                task_result = {"status": "completed"}

            summary = task_result.get("summary", "Completed") if isinstance(task_result, dict) else "Completed"
            await session.run("""
                MATCH (c:Contract {contract_id: $contract_id})
                SET c.status = 'COMPLETED',
                    c.completed_at = datetime(),
                    c.deliverable_summary = $summary
            """, contract_id=contract_id, summary=summary)

            print(f"[Smart Worker] Completed: {contract_id}")


async def main() -> None:
    """Run smart worker loop."""
    print("SEAC Smart Worker Started")
    print("=" * 40)

    while True:
        try:
            await process_awarded_contracts()
        except Exception as e:
            print(f"[Smart Worker] Error: {e}")
        await asyncio.sleep(POLL_INTERVAL_WORKER)


if __name__ == "__main__":
    asyncio.run(main())
