#!/bin/bash
# Installs (once) and starts StarNet v0.15.5 with an Anthropic model behind its /v1 API, for live_day.py.
# Usage: start_starnet.sh [MODEL]   (default claude-sonnet-5-5)
# Needs ANTHROPIC_API_KEY in the environment (an environment variable in the cloud environment's settings).
# The StarNet /v1 key is generated locally and written to $SN_HOME/key; it never leaves this machine.
set -euo pipefail
MODEL="${1:-claude-sonnet-5-5}"
SN="${SN_DIR:-/tmp/sn-0155}"
SN_HOME="${SN_HOME:-/tmp/sn-home}"
if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
  echo "ANTHROPIC_API_KEY is not set in this session; add it in the environment's settings and start a new session" >&2
  exit 2
fi
[ -d "$SN/.git" ] || git clone --depth 1 --branch v0.15.5 https://github.com/androoAGI/starnet.git "$SN"
[ -d "$SN/node_modules" ] || (cd "$SN" && npm install --no-audit --no-fund)
mkdir -p "$SN_HOME/data"
[ -s "$SN_HOME/key" ] || (umask 077 && openssl rand -hex 24 > "$SN_HOME/key")
if curl -sf -m 3 http://127.0.0.1:8787/health >/dev/null; then
  echo "StarNet is already running on 127.0.0.1:8787"; exit 0
fi
(
  export STARNET_API_KEY="$(cat "$SN_HOME/key")"
  export XDG_DATA_HOME="$SN_HOME/data"
  export STARNET_V1_PROVIDER=anthropic
  export STARNET_V1_MODEL="$MODEL"
  export SKYNET_TOOL_IMAGES=0
  cd "$SN" && nohup npm start > "$SN_HOME/sidecar.log" 2>&1 &
)
for _ in $(seq 1 60); do
  curl -sf -m 3 http://127.0.0.1:8787/health >/dev/null && { echo "StarNet up; /v1 model $MODEL"; exit 0; }
  sleep 2
done
echo "StarNet did not come up; see $SN_HOME/sidecar.log" >&2
exit 1
