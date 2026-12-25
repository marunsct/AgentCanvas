// Shared by mixed.js, queue.js and soak.js (OPS-10): a workflow to run, one streamed run, a list read, and a summary
// written as JSON (SUMMARY=<file>) for infra/load/report.py. Against compose prod with demo models
// (infra/load/compose.load.yml): dev sign-in, so no token, and no model provider is called.
import http from "k6/http";
import { check, fail } from "k6";
import { Rate, Trend } from "k6/metrics";

export const BASE = __ENV.BASE_URL || "http://localhost:8080/api";
export const JSON_HEADERS = { "Content-Type": "application/json" };

export const firstByte = new Trend("first_byte_ms", true);
export const runTime = new Trend("run_ms", true);
export const readTime = new Trend("read_ms", true);
export const finished = new Rate("runs_finished");

export function ok(res, what) {
  if (res.status < 200 || res.status > 299) fail(`${what}: ${res.status} ${res.body}`);
  return res.json();
}

// the classify-and-route template: two model calls, a router and two set steps; no approval step, so runs finish
export function workflow(project = "prj_default") {
  return ok(
    http.post(`${BASE}/v1/projects/${project}/workflows`,
      JSON.stringify({ name: `Load ${Date.now()}`, template: "classify_and_route" }), { headers: JSON_HEADERS }),
    "create the workflow",
  ).id;
}

export function project(name) {
  return ok(http.post(`${BASE}/v1/projects`, JSON.stringify({ name }), { headers: JSON_HEADERS }), "project").id;
}

// k6 reads a stream's body only when it ends: the first byte is RUN_STARTED, the duration the whole run
export function streamRun(wf, tag) {
  const res = http.post(
    `${BASE}/v1/workflows/${wf}/runs/stream`,
    JSON.stringify({ input: { request: `Invoice question ${tag}` } }),
    { headers: JSON_HEADERS, timeout: "300s", tags: { name: "runs/stream" } },
  );
  firstByte.add(res.timings.waiting);
  runTime.add(res.timings.duration);
  const good = check(res, {
    "status 200": (r) => r.status === 200,
    "run finished": (r) => typeof r.body === "string" && r.body.includes('"RUN_FINISHED"'),
  });
  finished.add(good);
  return good;
}

const READS = ["/v1/threads?limit=20", "/v1/projects/prj_default/workflows", "/v1/org/queue"];

export function readList(i) {
  const res = http.get(`${BASE}${READS[i % READS.length]}`, { tags: { name: "reads" } });
  readTime.add(res.timings.duration);
  check(res, { "read 200": (r) => r.status === 200 });
}

export function summaryOutput(data) {
  const out = { stdout: `\nruns_finished ${JSON.stringify(data.metrics.runs_finished?.values)}\n` +
    `first_byte_ms ${JSON.stringify(data.metrics.first_byte_ms?.values)}\nrun_ms ${JSON.stringify(data.metrics.run_ms?.values)}\n` };
  if (__ENV.SUMMARY) out[__ENV.SUMMARY] = JSON.stringify(data, null, 2);
  return out;
}

export const TREND_STATS = ["avg", "med", "p(90)", "p(95)", "p(99)", "max"];
