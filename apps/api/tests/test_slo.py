"""OPS-10: the service level objectives (docs/user-guide/slo.md) and the rules that watch them
(infra/observability/slo-rules.yaml): every series they read is one the API exports, the thresholds they count
against are bucket edges of those histograms, the chart ships the same rules, and each alert links to a runbook.
`scripts/slo-check.sh` runs promtool's own checks and unit tests on the rules (CI `images`)."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from prometheus_client.parser import text_string_to_metric_families
from test_deploy_files import needs_helm, render
from test_observability import sample, scrape
from test_publish import make_greeter

ROOT = Path(__file__).resolve().parents[3]
RULES = ROOT / "infra" / "observability" / "slo-rules.yaml"
CHART = ROOT / "infra" / "helm" / "agentcanvas"


def rules() -> list[dict]:
    return [r for g in yaml.safe_load(RULES.read_text())["groups"] for r in g["rules"]]


def _edges(histogram) -> set[str]:
    """A histogram's bucket edges as Prometheus writes them in `le` ("2.5", "30.0", "+Inf")."""
    return {s.labels["le"] for m in histogram.collect() for s in m.samples if s.name.endswith("_bucket")}


async def test_a_run_reports_how_long_its_workflow_took_to_send_its_first_event(api_client):
    wf = await make_greeter(api_client)
    before = await scrape(api_client)
    run = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
    assert run.status_code == 200 and "RUN_FINISHED" in run.text
    after = await scrape(api_client)
    name = "agentcanvas_run_first_event_seconds"
    assert sample(after, f"{name}_count") - sample(before, f"{name}_count") == 1  # once per run, not per event
    took = sample(after, f"{name}_sum") - sample(before, f"{name}_sum")
    assert 0 <= took < 10
    # the SLO counts runs under 2.5 s: an edge of the histogram, so the share is exact
    assert sample(after, f"{name}_bucket", le="2.5") - sample(before, f"{name}_bucket", le="2.5") == 1


def test_the_slo_rules_read_series_the_api_exports_at_thresholds_that_are_bucket_edges():
    import agentcanvas.api.main  # noqa: F401 - the app imports every service, which registers its metrics
    from agentcanvas import observability

    text = observability.generate_latest().decode()
    exported = set(re.findall(r"^# TYPE (\w+) ", text, re.M))
    edges: dict[str, set[str]] = {}  # a labelled histogram has no samples until it is used: its edges from here
    for family in text_string_to_metric_families(text):
        for s in family.samples:
            if s.name.endswith("_bucket") and "le" in s.labels:
                edges.setdefault(s.name, set()).add(s.labels["le"])
    edges.setdefault("agentcanvas_run_queue_wait_seconds_bucket", set()).update(_edges(observability.RUN_QUEUE_WAIT))
    edges.setdefault("agentcanvas_run_first_event_seconds_bucket", set()).update(_edges(observability.RUN_FIRST_EVENT))
    seen = set()
    for rule in rules():
        expr = rule["expr"]
        for name in re.findall(r"\b(agentcanvas_\w+)", expr):
            base = re.sub(r"_(total|bucket|count|sum)$", "", name)
            assert base in exported or name in exported, (rule.get("record") or rule.get("alert"), name)
            seen.add(base)
        for metric, le in re.findall(r'\b(agentcanvas_\w+_bucket)\{[^}]*le="([^"]+)"', expr):
            assert le in edges.get(metric, set()), (metric, le, "not a bucket edge: the share would be estimated")
    for sli in (
        "agentcanvas_http_requests",
        "agentcanvas_runs_finished",
        "agentcanvas_run_first_event_seconds",
        "agentcanvas_run_queue_wait_seconds",
    ):
        assert sli in seen, sli


def test_every_slo_has_recording_rules_for_each_window_its_burn_rate_alerts_use():
    recorded = {r["record"] for r in rules() if "record" in r}
    alerts = [r for r in rules() if "alert" in r]
    for slo in ("availability", "run_success", "first_event", "queue_wait"):
        mine = [a for a in alerts if a["labels"].get("slo") == slo]
        # multi-window, multi-burn-rate (Google SRE workbook): two pages (fast), two tickets (slow)
        assert sorted(a["labels"]["severity"] for a in mine) == ["page", "page", "ticket", "ticket"], slo
        for a in mine:
            used = set(re.findall(r"\b(agentcanvas:slo_[\w:]+)", a["expr"]))
            assert used and used <= recorded, (a["alert"], used - recorded)
            assert f"agentcanvas:slo_objective:{slo}" in used, a["alert"]  # the target is read, not repeated
            windows = set(re.findall(rf"agentcanvas:slo_{slo}:error_ratio_rate(\w+)", a["expr"]))
            assert len(windows) == 2, a["alert"]  # a long and a short window, both over the line
            assert a["annotations"]["runbook"] == "docs/user-guide/slo.md#when-an-slo-alert-fires", a["alert"]


def test_the_slo_guide_states_the_targets_the_rules_use():
    guide = (ROOT / "docs" / "user-guide" / "slo.md").read_text()
    assert "## When an SLO alert fires" in guide
    objectives = {
        r["record"]: r["expr"] for r in rules() if r.get("record", "").startswith("agentcanvas:slo_objective")
    }
    assert len(objectives) == 4
    for record, expr in objectives.items():
        value = float(re.fullmatch(r"vector\(([\d.]+)\)", expr.strip()).group(1))  # type: ignore[union-attr]
        assert f"`{record}`" in guide and f"{value * 100:g} %" in guide, record


def test_the_chart_ships_the_same_slo_rules():
    """The chart reads only its own files: files/slo-rules.yaml is a copy, as files/alerts.yaml is."""
    assert (CHART / "files" / "slo-rules.yaml").read_text() == RULES.read_text()


@needs_helm
def test_the_chart_renders_the_slo_rules_beside_the_alerts_unless_switched_off():
    docs = render("observability.prometheusRule.enabled=true", "observability.prometheusRule.labels.release=kps")
    rules_ = {d["metadata"]["name"]: d for d in docs if d["kind"] == "PrometheusRule"}
    assert set(rules_) == {"agentcanvas", "agentcanvas-slo"}
    slo = rules_["agentcanvas-slo"]
    assert slo["metadata"]["labels"]["release"] == "kps"  # the same selector as the alerts
    assert slo["spec"] == yaml.safe_load(RULES.read_text())
    docs = render("observability.prometheusRule.enabled=true", "observability.prometheusRule.slo=false")
    assert [d["metadata"]["name"] for d in docs if d["kind"] == "PrometheusRule"] == ["agentcanvas"]


def test_the_dashboards_slo_row_reads_rules_that_are_recorded():
    import json

    dashboard = json.loads((ROOT / "infra" / "observability" / "grafana-dashboard.json").read_text())
    recorded = {r["record"] for r in rules() if "record" in r}
    used = {
        name
        for panel in dashboard["panels"]
        for target in panel.get("targets", [])
        for name in re.findall(r"\b(agentcanvas:slo_[\w:]+)", target["expr"])
    }
    assert len(used) >= 12 and used <= recorded, used - recorded  # each SLO's 30-day and 1-hour share, objective
    ids = [p["id"] for p in dashboard["panels"]]
    assert len(ids) == len(set(ids))
