#!/bin/bash
# Launch SEAC (Science & Engineering Agent Collaborative) workers
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$HOME/.local/log/seac"
mkdir -p "$LOG_DIR"

echo "🚀 Launching SEAC Agent Collective"
echo "=================================="

# Load secrets
export NEO4J_MARKETPLACE_PASSWORD=$(gcloud secrets versions access latest --secret="NEO4J_MARKETPLACE_PASSWORD" 2>/dev/null)
export OPENCLAW_GATEWAY_TOKEN=$(cat ~/.openclaw/.gateway-token 2>/dev/null)

if [ -z "$NEO4J_MARKETPLACE_PASSWORD" ]; then
    echo "Error: Could not load NEO4J_MARKETPLACE_PASSWORD from Google Secrets"
    exit 1
fi

# SEAC Agent IDs
AGENTS=(
    "seac-coordinator"
    "seac-photonics"
    "seac-physics"
    "seac-mathematics"
    "seac-systems"
    "seac-circuits"
    "seac-vvuq"
    "seac-lean"
    "seac-critic"
)

# Function to start an agent worker
start_agent() {
    local agent_id=$1
    local log_file="$LOG_DIR/${agent_id}.log"

    echo "Starting $agent_id..."

    # Kill existing process if running
    pkill -f "seac_worker.py --agent $agent_id" 2>/dev/null || true

    # Start worker in background
    nohup python "$SCRIPT_DIR/seac_worker.py" --agent "$agent_id" --poll-interval 60 \
        >> "$log_file" 2>&1 &

    echo "  PID: $! | Log: $log_file"
}

# Function to stop all agents
stop_all() {
    echo "Stopping all SEAC agents..."
    pkill -f "seac_worker.py" 2>/dev/null || true
    echo "All agents stopped."
}

# Function to show status
show_status() {
    echo "SEAC Agent Status:"
    echo "=================="
    for agent in "${AGENTS[@]}"; do
        pid=$(pgrep -f "seac_worker.py --agent $agent" 2>/dev/null || echo "")
        if [ -n "$pid" ]; then
            echo "  ✅ $agent (PID: $pid)"
        else
            echo "  ❌ $agent (not running)"
        fi
    done
}

# Parse command
case "${1:-start}" in
    start)
        echo "Starting all SEAC agents..."
        for agent in "${AGENTS[@]}"; do
            start_agent "$agent"
            sleep 1  # Stagger startup
        done
        echo ""
        echo "✅ All SEAC agents started!"
        echo "   Logs: $LOG_DIR/"
        ;;
    stop)
        stop_all
        ;;
    status)
        show_status
        ;;
    restart)
        stop_all
        sleep 2
        $0 start
        ;;
    logs)
        agent="${2:-seac-coordinator}"
        tail -f "$LOG_DIR/${agent}.log"
        ;;
    *)
        echo "Usage: $0 {start|stop|status|restart|logs [agent-id]}"
        echo ""
        echo "Commands:"
        echo "  start   - Start all SEAC agents"
        echo "  stop    - Stop all SEAC agents"
        echo "  status  - Show agent status"
        echo "  restart - Restart all agents"
        echo "  logs    - Tail logs for an agent (default: seac-coordinator)"
        exit 1
        ;;
esac
