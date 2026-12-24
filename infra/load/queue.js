// The run queue under a burst (OPS-10): the organisation's runs-at-once limit set to LIMIT, then RUNS runs started at
// once, half in each of two projects. Every run must finish (none gives up waiting); the server's view of the waits
// is agentcanvas_run_queue_wait_seconds (Grafana, or infra/load/measure.py queue on one machine).
//   k6 run -e RUNS=200 -e LIMIT=20 infra/load/queue.js
import http from "k6/http";
import { BASE, JSON_HEADERS, ok, project, workflow, streamRun, summaryOutput, TREND_STATS } from "./lib/common.js";

const RUNS = Number(__ENV.RUNS || 100);
const LIMIT = Number(__ENV.LIMIT || 10);

export const options = {
  scenarios: {
    burst: { executor: "per-vu-iterations", vus: RUNS, iterations: 1, maxDuration: __ENV.MAX || "15m" },
  },
  thresholds: { runs_finished: ["rate>0.99"], http_req_failed: ["rate<0.01"] },
  summaryTrendStats: TREND_STATS,
};

export function setup() {
  ok(http.put(`${BASE}/v1/org/settings`, JSON.stringify({ limits: { max_concurrent_runs: LIMIT } }),
    { headers: JSON_HEADERS }), "set the runs-at-once limit");
  return { wfs: [workflow(), workflow(project(`Load B ${Date.now()}`))] };
}

export default function (data) {
  streamRun(data.wfs[__VU % 2], `q${__VU}`);
}

export function teardown() {
  http.put(`${BASE}/v1/org/settings`, JSON.stringify({ limits: { max_concurrent_runs: null } }),
    { headers: JSON_HEADERS });
}

export function handleSummary(data) {
  return summaryOutput(data);
}
