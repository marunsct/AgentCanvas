#!/usr/bin/env bash
# Beside the browser suite in CI: if the API stops answering, write down why, while it is still stuck. The suite only
# sees "Signing in…" and timeouts; this asks the API directly and through the web server's proxy once a second, and
# after two misses in a row (6 s) records which of the two stopped, the API's thread stacks (py-spy) and asyncio tasks
# (python -m asyncio pstree), and the machine's load and memory. The workflow prints the file after the suite.
#
#   scripts/e2e-watchdog.sh OUT [API_PORT] [WEB_PORT]
#
# Stack tools need to read another process's memory: sudo where ptrace is limited to parents (GitHub's runners). It
# ends when the API goes away (the suite is over) or after an hour.
set -uo pipefail
cd "$(dirname "$0")/.."
OUT=$1 API_PORT=${2:-8000} WEB_PORT=${3:-5173}
PYTHON=$PWD/apps/api/.venv/bin/python
PY_SPY=$(command -v py-spy || echo py-spy)  # its full path: sudo's own PATH leaves out uv's tool directory
SUDO=$(sudo -n true 2>/dev/null && echo "sudo -n" || echo "")
: > "$OUT"

answers() { curl -s -o /dev/null -m 2 -w "%{http_code}" "$1" 2>/dev/null; }

for _ in $(seq 1 900); do  # the suite starts both servers first
  [ "$(answers "http://127.0.0.1:$API_PORT/healthz")" = 200 ] && [ "$(answers "http://localhost:$WEB_PORT/")" = 200 ] && break
  sleep 1
done
echo "watching the API on :$API_PORT and the proxy on :$WEB_PORT from $(date -u +%T)" >> "$OUT"

misses=0 reports=0 last=-30
for _ in $(seq 1 3600); do
  ss -ltn "sport = :$API_PORT" | grep -q LISTEN || break  # the suite stopped the API
  api=$(answers "http://127.0.0.1:$API_PORT/v1/auth/config")
  proxy=$(answers "http://localhost:$WEB_PORT/api/v1/auth/config")
  if [ "$api" = 200 ] && [ "$proxy" = 200 ]; then misses=0; else misses=$((misses + 1)); fi
  if [ $misses -ge 2 ] && [ $reports -lt 3 ] && [ $((SECONDS - last)) -ge 30 ]; then
    reports=$((reports + 1)) last=$SECONDS
    pid=$(ss -ltnpH "sport = :$API_PORT" | grep -oE 'pid=[0-9]+' | head -1 | cut -d= -f2)
    {
      echo "=== $(date -u +%T): no answer for 6 s or more (the API directly: $api, through the proxy: $proxy); API pid ${pid:-?}"
      echo "--- load and memory"; uptime; free -m; ps -eo pid,ppid,pcpu,pmem,rss,etime,args --sort=-pcpu | head -15 | cut -c1-200
      if [ -n "$pid" ]; then
        echo "--- the API's threads (py-spy dump)"; $SUDO timeout 30 "$PY_SPY" dump --pid "$pid" 2>&1
        echo "--- the API's asyncio tasks (python -m asyncio pstree)"; $SUDO timeout 30 "$PYTHON" -m asyncio pstree "$pid" 2>&1 | head -200
      fi
    } >> "$OUT" 2>&1
  fi
  sleep 1
done
echo "stopped watching at $(date -u +%T); $reports report(s)" >> "$OUT"
