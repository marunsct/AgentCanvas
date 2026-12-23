#!/usr/bin/env bash
# Beside the browser suite in CI: if the API stops answering, write down why, while it is still stuck. The suite only
# sees "Signing in…" and timeouts; this asks the API once a second three ways at once:
#   /livez            an `async def` route with no dependency: answered on the event loop itself
#   /v1/auth/config   a plain function: answered from the thread pool (anyio's 40 threads)
#   the same through the web server's proxy
# so a stall says which stopped: the event loop (both API probes), the thread pool (only the plain one) or the proxy.
# After two misses in a row it records the API's thread stacks with native frames (py-spy dump --native), its asyncio
# tasks (python -m asyncio pstree), and the machine's load and memory; it raises a GitHub warning annotation, and
# when the API answers again it writes down how long the stall lasted. The workflow prints the file after the suite
# and uploads it as an artifact.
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
PROBES=$(mktemp -d)
trap 'rm -rf "$PROBES"' EXIT
: > "$OUT"

answers() { curl -s -o /dev/null -m 2 -w "%{http_code}" "$1" 2>/dev/null; }
# GitHub reads workflow commands from the step's output: a stall shows on the run's summary page, not only in the log
annotate() { [ -n "${GITHUB_ACTIONS:-}" ] && echo "::$1 title=e2e watchdog::$2"; echo "$(date -u +%T) $2" >> "$OUT"; }

for _ in $(seq 1 900); do  # the suite starts both servers first
  [ "$(answers "http://127.0.0.1:$API_PORT/healthz")" = 200 ] && [ "$(answers "http://localhost:$WEB_PORT/")" = 200 ] && break
  sleep 1
done
echo "watching the API on :$API_PORT (event loop: /livez, thread pool: /v1/auth/config) and the proxy on :$WEB_PORT from $(date -u +%T)" >> "$OUT"

misses=0 reports=0 last=-30 stalled_at="" stalls=0 first_miss=0
for _ in $(seq 1 3600); do
  ss -ltn "sport = :$API_PORT" | grep -q LISTEN || break  # the suite stopped the API
  answers "http://127.0.0.1:$API_PORT/livez" > "$PROBES/loop" &
  answers "http://127.0.0.1:$API_PORT/v1/auth/config" > "$PROBES/pool" &
  answers "http://localhost:$WEB_PORT/api/v1/auth/config" > "$PROBES/proxy" &
  wait
  loop=$(cat "$PROBES/loop") pool=$(cat "$PROBES/pool") proxy=$(cat "$PROBES/proxy")
  if [ "$loop" = 200 ] && [ "$pool" = 200 ] && [ "$proxy" = 200 ]; then
    if [ -n "$stalled_at" ]; then
      annotate notice "the API answers again: recovered after $((SECONDS - stalled_at)) s"
      stalled_at=""
    fi
    misses=0
  else
    misses=$((misses + 1))
    [ $misses -eq 1 ] && first_miss=$SECONDS
  fi
  if [ $misses -eq 2 ]; then
    if [ "$loop" != 200 ] && [ "$pool" != 200 ]; then what="the event loop is blocked (/livez and /v1/auth/config do not answer)"
    elif [ "$pool" != 200 ]; then what="the thread pool is stuck (/livez answers, /v1/auth/config does not)"
    elif [ "$loop" != 200 ]; then what="/livez does not answer but /v1/auth/config does"
    else what="the web server's proxy does not answer (the API does)"; fi
    stalled_at=$first_miss stalls=$((stalls + 1))
    annotate warning "the API stopped answering: $what; see the e2e-watchdog artifact"
  fi
  if [ $misses -ge 2 ] && [ $reports -lt 3 ] && [ $((SECONDS - last)) -ge 30 ]; then
    reports=$((reports + 1)) last=$SECONDS
    pid=$(ss -ltnpH "sport = :$API_PORT" | grep -oE 'pid=[0-9]+' | head -1 | cut -d= -f2)
    {
      echo "=== $(date -u +%T): no answer twice in a row (event loop /livez: $loop, thread pool /v1/auth/config: $pool, through the proxy: $proxy); API pid ${pid:-?}"
      echo "--- load and memory"; uptime; free -m; ps -eo pid,ppid,pcpu,pmem,rss,etime,args --sort=-pcpu | head -15 | cut -c1-200
      if [ -n "$pid" ]; then
        echo "--- the API's threads, with native frames (py-spy dump --native)"
        $SUDO timeout 30 "$PY_SPY" dump --native --pid "$pid" 2>&1 || $SUDO timeout 30 "$PY_SPY" dump --pid "$pid" 2>&1
        echo "--- the API's asyncio tasks (python -m asyncio pstree)"; $SUDO timeout 30 "$PYTHON" -m asyncio pstree "$pid" 2>&1 | head -200
        echo "--- the API's open files and child processes"
        $SUDO ls -l "/proc/$pid/fd" 2>&1 | awk '{print $NF}' | sort | uniq -c | sort -rn | head -10
        ps --ppid "$pid" -o pid,stat,etime,args 2>&1 | cut -c1-200
      fi
    } >> "$OUT" 2>&1
  fi
  sleep 1
done
[ -n "$stalled_at" ] && annotate warning "the API had not answered for $((SECONDS - stalled_at)) s when the watchdog stopped"
echo "stopped watching at $(date -u +%T); $stalls stall(s), $reports report(s)" >> "$OUT"
