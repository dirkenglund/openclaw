"""
SEAC Live Collaboration Viewer

Watch agents collaborate in real-time: dialog, critiques, code, and visualizations.
"""

import marimo

__generated_with = "0.10.0"
app = marimo.App(width="full")


@app.cell
def __():
    import marimo as mo
    import json
    from pathlib import Path
    import numpy as np
    import matplotlib.pyplot as plt

    return mo, json, Path, np, plt


@app.cell
def __(mo):
    mo.md("""
    # 🤖 SEAC Live Agent Collaboration

    **Watch multiple AI agents work together in real-time**

    Agents can: critique each other • ask questions • request help • share code
    """)


@app.cell
def __(mo, json, Path):
    session_file = Path(__file__).parent / "live_session.json"

    def load_messages():
        if session_file.exists():
            return json.loads(session_file.read_text())
        return {"messages": [], "task": "No active session"}

    # Auto-refresh
    refresh = mo.ui.refresh(default_interval="2s")
    mo.md(f"{refresh} *Auto-refreshing every 2 seconds*")

    return load_messages, refresh


@app.cell
def __(mo, load_messages, refresh):
    _ = refresh.value
    session = load_messages()

    mo.md(f"""
    ## 📋 Current Task

    **Session:** `{session.get("session_id", "unknown")}`

    > {session.get("task", "No task")}
    """)

    return (session,)


@app.cell
def __(mo, session, refresh):
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent / "scripts"))
    from seac_config import VIEWER_THEME
    sys.path.pop(0)

    _ = refresh.value
    messages = session.get("messages", [])

    default_theme = {"emoji": "🤖", "bg": "var(--msg-bg)", "fg": "var(--msg-fg)"}

    css = """<style>
    :root {
        --msg-bg: #333; --msg-fg: #fff;
        --code-bg: #0d1117; --code-fg: #58a6ff;
    }
    .seac-feed { font-family: monospace; max-height: 500px; overflow-y: auto; }
    .seac-msg { margin: 6px 0; padding: 10px; border-radius: 6px; }
    .seac-msg-ts { font-size: 0.75em; opacity: 0.7; }
    .seac-msg-agent { font-weight: bold; margin: 4px 0; }
    .seac-msg-body { font-size: 0.9em; }
    .seac-code { margin: 2px 0 6px 15px; padding: 8px; background: var(--code-bg);
                 color: var(--code-fg); border-radius: 4px; font-size: 0.8em;
                 white-space: pre-wrap; overflow-x: auto; max-height: 200px; }
    </style>"""

    html_parts = [css, '<div class="seac-feed">']

    for msg in messages:
        mtype = msg.get("message_type", "dialog")
        theme = VIEWER_THEME.get(mtype, default_theme)
        emoji = theme["emoji"]
        bg = theme["bg"]
        txt = theme["fg"]
        agent = msg.get("agent", "Unknown")
        agent_emoji = msg.get("agent_emoji", "🤖")
        ts = msg.get("timestamp", "??:??")
        content = msg.get("content", "")
        target = msg.get("target_agent")
        code = msg.get("code")

        target_str = f' → <b>{target}</b>' if target else ''

        html_parts.append(f'''
        <div class="seac-msg" style="background:{bg};color:{txt};border-left:3px solid {txt}">
            <div class="seac-msg-ts">[{ts}] {emoji}</div>
            <div class="seac-msg-agent">{agent_emoji} {agent}{target_str}</div>
            <div class="seac-msg-body">{content[:300]}{'...' if len(content) > 300 else ''}</div>
        </div>
        ''')

        if code:
            html_parts.append(f'''
            <div class="seac-code">
{code[:400]}{'...' if len(code) > 400 else ''}
            </div>
            ''')

    html_parts.append('</div>')
    mo.Html("".join(html_parts))


@app.cell
def __(mo, np, plt):
    # Live visualization example
    fig, ax = plt.subplots(figsize=(10, 3))

    wavelengths = np.linspace(1500, 1600, 101)
    efficiency = 85 * np.exp(-((wavelengths - 1550) / 20)**2)

    ax.fill_between(wavelengths, efficiency, alpha=0.3, color='blue')
    ax.plot(wavelengths, efficiency, 'b-', linewidth=2)
    ax.axhline(y=60, color='red', linestyle='--', alpha=0.7, label='70% target')
    ax.set_xlabel('Wavelength (nm)')
    ax.set_ylabel('Efficiency (%)')
    ax.set_title('📊 Grating Coupler Performance')
    ax.legend()
    ax.grid(True, alpha=0.3)
    ax.set_ylim([0, 100])

    mo.md("## 📈 Live Technical Output")
    fig


@app.cell
def __(mo):
    mo.md("""
    ---
    ## 🚀 How to Use

    ```bash
    # Start a new collaboration:
    cd scripts/
    export ANTHROPIC_API_KEY=$(gcloud secrets versions access latest --secret="ANTHROPIC_API_KEY")
    python seac_collaborative_session.py "Your design task here"
    ```

    Or use Discord: `!collab Design a ring resonator`
    """)


if __name__ == "__main__":
    app.run()
