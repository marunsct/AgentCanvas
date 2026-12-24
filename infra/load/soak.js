// Soak (OPS-10): a steady VUS users for HOLD (2 hours by default), as mixed.js. The pass is a flat line: the API's
// memory and the database's connections sampled beside it (.github/workflows/load.yml writes them every minute with
// docker stats and pg_stat_activity) end where they settled after the first minutes, and runs keep finishing.
//   k6 run -e VUS=20 -e HOLD=2h -e SUMMARY=soak.json infra/load/soak.js
import { workflow, streamRun, readList, summaryOutput, TREND_STATS } from "./lib/common.js";

export const options = {
  scenarios: { soak: { executor: "constant-vus", vus: Number(__ENV.VUS || 20), duration: __ENV.HOLD || "2h" } },
  thresholds: { runs_finished: ["rate>0.99"], first_byte_ms: ["p(99)<2500"], http_req_failed: ["rate<0.01"] },
  summaryTrendStats: TREND_STATS,
};

export function setup() {
  return { wf: workflow() };
}

export default function (data) {
  if (__ITER % 5 === 4) readList(__ITER);
  else streamRun(data.wf, `${__VU}-${__ITER}`);
}

export function handleSummary(data) {
  return summaryOutput(data);
}
