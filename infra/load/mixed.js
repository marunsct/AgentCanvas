// Mixed load (OPS-10): VUS users back to back; four in five iterations stream a run, one in five reads a list.
// Against compose prod with demo models (infra/load/compose.load.yml), through nginx:
//   k6 run infra/load/mixed.js                              # 50 users for 5 minutes
//   k6 run -e VUS=5 -e HOLD=20s infra/load/mixed.js         # the CI smoke (ci.yml images)
//   k6 run -e VUS=200 -e HOLD=10m -e SUMMARY=mixed.json infra/load/mixed.js
// The thresholds are the SLOs' (docs/user-guide/slo.md) seen from the client: fewer than 1 % of runs fail and the
// stream starts within 2.5 s for 99 % of them.
import { BASE, workflow, streamRun, readList, summaryOutput, TREND_STATS } from "./lib/common.js";

const VUS = Number(__ENV.VUS || 50);
const HOLD = __ENV.HOLD || "5m";

export const options = {
  scenarios: {
    mixed: {
      executor: "ramping-vus",
      startVUs: 0,
      stages: [
        { duration: __ENV.RAMP || "30s", target: VUS },
        { duration: HOLD, target: VUS },
        { duration: "10s", target: 0 },
      ],
      gracefulRampDown: "60s",
    },
  },
  thresholds: {
    runs_finished: ["rate>0.99"],
    first_byte_ms: ["p(99)<2500"],
    http_req_failed: ["rate<0.01"],
  },
  summaryTrendStats: TREND_STATS,
};

export function setup() {
  return { wf: workflow(), base: BASE };
}

export default function (data) {
  if (__ITER % 5 === 4) readList(__ITER);
  else streamRun(data.wf, `${__VU}-${__ITER}`);
}

export function handleSummary(data) {
  return summaryOutput(data);
}
