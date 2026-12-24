"""The Helm chart checks itself (OPS-8): every ci/<feature>-values.yaml renders, values.schema.json refuses a misspelt
key, the API's liveness probe is the one answered on the event loop, no pod gets the <SERVICE>_PORT variables that a
release named agentcanvas would turn into misspelt AGENTCANVAS_* settings, and `helm test` runs the doctor.
Static checks with `helm template` (skipped when helm is not installed): nothing is started."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from agentcanvas.settings import unknown_env
from tests.test_deploy_files import CHART, CI_VALUES, HELM, ROOT, find, needs_helm

FEATURES = sorted((CHART / "ci").glob("*-values.yaml"))
POD_KINDS = ("Deployment", "Job", "CronJob", "Pod")


def template(
    *files: Path, sets: tuple[str, ...] = (), release: str = "agentcanvas"
) -> subprocess.CompletedProcess[str]:
    args = [str(HELM), "template", release, str(CHART)]
    for f in files:
        args += ["-f", str(f)]
    for s in sets:
        args += ["--set", s]
    return subprocess.run(args, capture_output=True, text=True, timeout=60, check=False)


def docs_of(*files: Path, sets: tuple[str, ...] = (), release: str = "agentcanvas") -> list[dict[str, Any]]:
    done = template(*files, sets=sets, release=release)
    assert done.returncode == 0, done.stderr
    return [d for d in yaml.safe_load_all(done.stdout) if d]


def pods(docs: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """(kind/name, pod spec) of everything that starts a pod."""
    out = []
    for d in docs:
        if d["kind"] not in POD_KINDS:
            continue
        spec = d["spec"]
        if d["kind"] == "CronJob":
            spec = spec["jobTemplate"]["spec"]
        if d["kind"] != "Pod":
            spec = spec["template"]["spec"]
        out.append((f"{d['kind']}/{d['metadata']['name']}", spec))
    return out


def service_link_names(docs: list[dict[str, Any]]) -> set[str]:
    """The variables the kubelet gives a pod for each Service of its namespace unless enableServiceLinks is false."""
    names = set()
    for d in docs:
        if d["kind"] != "Service":
            continue
        prefix = re.sub(r"[^A-Z0-9]", "_", d["metadata"]["name"].upper())
        names |= {f"{prefix}_SERVICE_HOST", f"{prefix}_SERVICE_PORT", f"{prefix}_PORT"}
        for port in d["spec"]["ports"]:
            proto = port.get("protocol", "TCP")
            base = f"{prefix}_PORT_{port['port']}_{proto}"
            names |= {base, f"{base}_PROTO", f"{base}_PORT", f"{base}_ADDR"}
            if port.get("name"):
                names.add(f"{prefix}_SERVICE_PORT_{port['name'].upper().replace('-', '_')}")
    return names


def test_ci_values_cover_each_optional_feature_and_the_gates_render_them_all():
    """Each optional feature has a values file CI renders (lint, template, kubeconform); CI and local CI run the same
    script, which loops over every file, so a new feature file is checked without editing the workflow."""
    names = {f.name for f in FEATURES}
    for needed in ["test-values.yaml", "hpa-values.yaml", "monitoring-values.yaml", "backup-values.yaml",
                   "no-networkpolicy-values.yaml", "existing-secret-values.yaml", "minimal-values.yaml",
                   "worker-values.yaml", "worker-keda-values.yaml"]:  # fmt: skip
        assert needed in names, needed
    script = (ROOT / "scripts" / "helm-check.sh").read_text()
    assert '"$CHART"/ci/*-values.yaml' in script and "kubeconform" in script and "--strict" in script
    assert "scripts/helm-check.sh" in (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "scripts/helm-check.sh" in (ROOT / "scripts" / "ci-local.sh").read_text()


@needs_helm
@pytest.mark.parametrize("values", FEATURES, ids=lambda p: p.name)
def test_every_ci_values_file_renders_and_no_pod_gets_service_links(values):
    docs = docs_of(CI_VALUES, values)
    found = pods(docs)
    assert found
    for name, spec in found:
        assert spec.get("enableServiceLinks") is False, name
        assert spec.get("automountServiceAccountToken") is False, name


@needs_helm
def test_the_api_is_live_while_its_event_loop_answers_and_ready_while_its_dependencies_do():
    """/healthz is answered from the thread pool, so a blocked event loop (every request waits) passed the liveness
    probe for ever; /livez is answered on the loop itself."""
    api = find(docs_of(CI_VALUES), "Deployment", "-api")
    assert api
    (container,) = api["spec"]["template"]["spec"]["containers"]
    assert container["livenessProbe"]["httpGet"]["path"] == "/livez"
    assert container["readinessProbe"]["httpGet"]["path"] == "/readyz"
    assert container["startupProbe"]["httpGet"]["path"] == "/healthz"
    # a minute of a blocked loop, not one slow answer, restarts the pod
    probe = container["livenessProbe"]
    assert probe["periodSeconds"] * probe.get("failureThreshold", 3) >= 60


@needs_helm
@pytest.mark.parametrize("values", FEATURES, ids=lambda p: p.name)
def test_a_release_named_agentcanvas_gives_the_api_no_setting_it_does_not_know(values):
    """With service links on, a release named agentcanvas gave every pod AGENTCANVAS_API_PORT,
    AGENTCANVAS_SANDBOX_SERVICE_HOST... (one set per Service), and the API and the doctor warned that each was a
    misspelt setting. The variables the chart sets itself must all be known too."""
    docs = docs_of(CI_VALUES, values)
    links = service_link_names(docs)
    assert any(n.startswith("AGENTCANVAS_") for n in links)  # the release name does make them look like settings
    for name, spec in pods(docs):
        if spec.get("enableServiceLinks") is not False:
            environ = dict.fromkeys(links, "x")
        else:
            environ = {}
        for c in spec["containers"]:
            environ |= {e["name"]: "x" for e in c.get("env", [])}
        assert unknown_env(environ) == [], name


@needs_helm
def test_helm_test_runs_the_doctor_with_the_apis_settings_and_may_reach_the_sandbox():
    docs = docs_of(CI_VALUES)
    doctor = find(docs, "Pod", "-doctor")
    assert doctor and doctor["metadata"]["annotations"]["helm.sh/hook"] == "test"
    (container,) = doctor["spec"]["containers"]
    assert container["command"] == ["python", "-m", "agentcanvas.doctor"]
    api = find(docs, "Deployment", "-api")
    assert api
    api_container = api["spec"]["template"]["spec"]["containers"][0]
    assert container["env"] == api_container["env"] and container["envFrom"] == api_container["envFrom"]
    assert container["image"] == api_container["image"]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert doctor["spec"]["restartPolicy"] == "Never"
    mounts = {m["mountPath"] for m in container["volumeMounts"]}
    assert "/data/workspaces" in mounts  # its writability is one of the checks
    for policy_name, port in [("-sandbox", 8090), ("-egress", 3128)]:
        policy = find(docs, "NetworkPolicy", policy_name)
        assert policy
        (rule,) = policy["spec"]["ingress"]
        components = {p["podSelector"]["matchLabels"]["app.kubernetes.io/component"] for p in rule["from"]}
        assert "doctor" in components and rule["ports"] == [{"port": port}]
    off = docs_of(CI_VALUES, sets=("tests.doctor.enabled=false",))
    assert not find(off, "Pod", "-doctor")
    policy = find(off, "NetworkPolicy", "-sandbox")
    assert policy
    sources = policy["spec"]["ingress"][0]["from"]
    assert [p["podSelector"]["matchLabels"]["app.kubernetes.io/component"] for p in sources] == ["api"]


@needs_helm
@pytest.mark.parametrize(
    ("sets", "message"),
    [
        (("api.replica=3",), "replica"),  # a misspelt key was ignored: the default stayed
        (("api.replicas=two",), "api.replicas"),
        (("backup.enabeld=true",), "enabeld"),
        (("config.edition=shared",), "config.edition"),
        (("config.scriptExecution=sandbox",), "config.scriptExecution"),
        (("topologySpread.whenUnsatisfiable=Maybe",), "whenUnsatisfiable"),
        (("unknownTopLevel=1",), "unknownTopLevel"),
    ],
)
def test_the_values_schema_refuses_a_misspelt_or_wrong_value(sets, message):
    done = template(CI_VALUES, sets=sets)
    assert done.returncode != 0 and message in done.stderr, done.stderr


def test_the_values_schema_describes_every_key_of_values_yaml():
    """A key added to values.yaml without the schema would make every install fail (additionalProperties: false)."""
    import json

    schema = json.loads((CHART / "values.schema.json").read_text())
    values = yaml.safe_load((CHART / "values.yaml").read_text())

    def walk(value: Any, node: dict[str, Any], path: str) -> None:
        if not isinstance(value, dict) or "properties" not in node:
            return
        for key, child in value.items():
            assert key in node["properties"], f"{path}{key} is not in values.schema.json"
            walk(child, node["properties"][key], f"{path}{key}.")

    walk(values, schema, "")


def _env(doc: dict[str, Any]) -> dict[str, str]:
    (container,) = doc["spec"]["template"]["spec"]["containers"]
    return {e["name"]: e.get("value") for e in container["env"]}


@needs_helm
def test_without_the_worker_tier_the_api_pods_run_their_runs():
    docs = docs_of(CI_VALUES)
    api = find(docs, "Deployment", "-api")
    assert api and _env(api)["AGENTCANVAS_ROLE"] == "all" and _env(api)["AGENTCANVAS_MAX_RUNS_PER_SERVER"] == "0"
    assert not find(docs, "Deployment", "-worker")
    done = template(CI_VALUES, sets=("api.role=api",))  # nobody would run the runs
    assert done.returncode != 0 and "worker.enabled" in done.stderr


@needs_helm
def test_the_worker_tier_runs_the_runs_the_api_pods_start():
    docs = docs_of(CI_VALUES, CHART / "ci" / "worker-values.yaml")
    api, worker = find(docs, "Deployment", "-api"), find(docs, "Deployment", "-worker")
    assert api and worker
    assert _env(api)["AGENTCANVAS_ROLE"] == "api"
    assert _env(worker)["AGENTCANVAS_ROLE"] == "worker" and _env(worker)["AGENTCANVAS_MAX_RUNS_PER_SERVER"] == "6"
    # the same settings otherwise: they share the database, secrets, sandbox and models
    same = {k: v for k, v in _env(api).items() if k not in ("AGENTCANVAS_ROLE", "AGENTCANVAS_MAX_RUNS_PER_SERVER")}
    assert {k: v for k, v in _env(worker).items() if k in same} == same
    spec = worker["spec"]["template"]["spec"]
    (container,) = spec["containers"]
    assert container["livenessProbe"]["httpGet"]["path"] == "/livez" and "replicas" not in worker["spec"]
    assert spec["terminationGracePeriodSeconds"] >= 60 and spec["topologySpreadConstraints"]
    # no Service sends requests to a worker; only Prometheus may reach one
    for svc in (d for d in docs if d["kind"] == "Service"):
        assert svc["spec"]["selector"].get("app.kubernetes.io/component") != "worker"
    policy = find(docs, "NetworkPolicy", "-worker")
    assert policy and [list(r["from"][0]) for r in policy["spec"]["ingress"]] == [["namespaceSelector"]]
    sandbox = find(docs, "NetworkPolicy", "-sandbox")
    assert sandbox
    sources = {
        p["podSelector"]["matchLabels"]["app.kubernetes.io/component"] for p in sandbox["spec"]["ingress"][0]["from"]
    }
    assert {"api", "worker"} <= sources  # workers run workspace code
    hpa = find(docs, "HorizontalPodAutoscaler", "-worker")
    assert hpa and hpa["spec"]["minReplicas"] == 2 and hpa["spec"]["maxReplicas"] == 12
    external = next(m for m in hpa["spec"]["metrics"] if m["type"] == "External")
    assert external["external"]["metric"]["name"] == "agentcanvas_run_queue_depth"
    assert external["external"]["target"]["averageValue"] == "3"
    assert find(docs, "PodDisruptionBudget", "-worker")


@needs_helm
def test_keda_scales_the_workers_on_the_queue():
    docs = docs_of(CI_VALUES, CHART / "ci" / "worker-keda-values.yaml")
    scaled = find(docs, "ScaledObject", "-worker")
    assert scaled and not find(docs, "HorizontalPodAutoscaler", "-worker")  # KEDA makes its own
    (trigger,) = scaled["spec"]["triggers"]
    assert trigger["type"] == "prometheus" and "agentcanvas_run_queue_depth" in trigger["metadata"]["query"]
    assert find(docs, "PodMonitor", "-worker")
    api = find(docs, "Deployment", "-api")
    assert api and _env(api)["AGENTCANVAS_ROLE"] == "all" and _env(api)["AGENTCANVAS_MAX_RUNS_PER_SERVER"] == "4"
    done = template(CI_VALUES, sets=("worker.enabled=true", "worker.keda.enabled=true"))
    assert done.returncode != 0 and "worker.keda.serverAddress" in done.stderr


@needs_helm
def test_object_workspaces_need_no_shared_volume():
    """OPS-5b: workspaces.storage object gives every API, worker and doctor pod an emptyDir of its own, no
    ReadWriteMany claim, and the settings that keep the workspaces in the bucket; it refuses to render without one."""
    docs = docs_of(CI_VALUES, CHART / "ci" / "object-workspaces-values.yaml")
    assert not [d for d in docs if d["kind"] == "PersistentVolumeClaim"]
    for suffix, kind in (("-api", "Deployment"), ("-worker", "Deployment")):
        doc = find(docs, kind, suffix)
        assert doc, suffix
        (volume,) = [v for v in doc["spec"]["template"]["spec"]["volumes"] if v["name"] == "workspaces"]
        assert volume == {"name": "workspaces", "emptyDir": {"sizeLimit": "5Gi"}}
        env = _env(doc)
        assert env["AGENTCANVAS_WORKSPACE_STORAGE"] == "object" and env["AGENTCANVAS_BLOB_STORE"] == "s3"
        assert env["AGENTCANVAS_BLOB_S3_BUCKET"] == "agentcanvas-ci" and env["AGENTCANVAS_BLOB_S3_PREFIX"] == "prod"
    doctor = find(docs, "Pod", "-doctor")
    assert doctor and {"name": "workspaces", "emptyDir": {"sizeLimit": "5Gi"}} in doctor["spec"]["volumes"]
    # the default keeps the shared claim and sets neither (the server's defaults: volume, db)
    default = docs_of(CI_VALUES)
    assert find(default, "PersistentVolumeClaim", "-workspaces")
    api = find(default, "Deployment", "-api")
    assert api and "AGENTCANVAS_WORKSPACE_STORAGE" not in _env(api) and "AGENTCANVAS_BLOB_STORE" not in _env(api)
    done = template(CI_VALUES, sets=("workspaces.storage=object",))
    assert done.returncode != 0 and "blobStore.kind=s3" in done.stderr
    done = template(CI_VALUES, sets=("blobStore.kind=s3",))
    assert done.returncode != 0 and "blobStore.s3.endpoint" in done.stderr


def _pod(doc: dict[str, Any]) -> dict[str, Any]:
    spec = doc["spec"]["jobTemplate"]["spec"] if doc["kind"] == "CronJob" else doc["spec"]
    return spec["template"]["spec"]


@needs_helm
def test_backups_go_to_a_bucket_and_one_is_made_before_each_upgrades_migrations():
    """OPS-6: backup.target s3 sends the nightly backup (and with migrations.preDump a pre-upgrade one, a hook before
    the migration's) to a bucket; no backup volume then. pg_dump runs in the Postgres image, the rest in the API's."""
    docs = docs_of(CI_VALUES, CHART / "ci" / "backup-s3-values.yaml")
    assert not find(docs, "PersistentVolumeClaim", "-backups")
    nightly, before = find(docs, "CronJob", "-backup"), find(docs, "Job", "-predump-1")
    migrate = find(docs, "Job", "-migrate-1")
    assert nightly and before and migrate
    hook = before["metadata"]["annotations"]
    assert hook["helm.sh/hook"] == "pre-upgrade"
    assert int(hook["helm.sh/hook-weight"]) < int(migrate["metadata"]["annotations"]["helm.sh/hook-weight"])
    for doc, label in ((nightly, []), (before, ["--label", "pre-upgrade"])):
        pod = _pod(doc)
        (container,) = pod["containers"]
        assert container["command"] == ["python", "-m", "agentcanvas.ops.backup", "--dump", "/work/db.dump", *label]
        env = {e["name"]: e.get("value") for e in container["env"]}
        assert (
            env["AGENTCANVAS_BACKUP_TARGET"] == "s3" and env["AGENTCANVAS_BACKUP_S3_BUCKET"] == "agentcanvas-ci-backups"
        )
        assert env["AGENTCANVAS_BACKUP_S3_PREFIX"] == "nightly" and env["AGENTCANVAS_BACKUP_KEEP"] == "30"
        assert env["AGENTCANVAS_WORKSPACE_STORAGE"] == "object"  # the bundles come from the bucket: no volume
        assert "/data/workspaces" not in {m["mountPath"] for m in container["volumeMounts"]}
        assert pod["serviceAccountName"].endswith("-api")  # the bucket through the API's role (IRSA)
    done = template(CI_VALUES, sets=("backup.enabled=true", "backup.target=s3"))
    assert done.returncode != 0 and "blobStore.s3.endpoint" in done.stderr


@needs_helm
def test_a_restore_stops_the_api_and_workers_then_checks_restores_and_migrates():
    docs = docs_of(CI_VALUES, CHART / "ci" / "restore-values.yaml")
    for suffix in ("-api", "-worker"):
        deployment = find(docs, "Deployment", suffix)
        assert deployment and deployment["spec"]["replicas"] == 0, suffix
    assert not [d for d in docs if d["kind"] == "HorizontalPodAutoscaler"]  # it would start them again
    cron = find(docs, "CronJob", "-backup")
    assert cron and cron["spec"]["suspend"] is True
    job = find(docs, "Job", "-restore-1")
    assert job and job["metadata"]["annotations"]["helm.sh/hook"] == "post-install,post-upgrade"
    assert job["spec"]["backoffLimit"] == 0
    pod = _pod(job)
    fetch, database = pod["initContainers"]
    assert fetch["command"][:6] == [
        "python", "-m", "agentcanvas.ops.restore", "fetch", "--from", "agentcanvas-20261224T031700Z-pre-upgrade",
    ]  # fmt: skip
    script = database["command"][2]
    assert "pg_stat_activity" in script and "pg_restore --clean --if-exists --no-owner" in script
    assert "--single-transaction" in script and "grep -v ' EXTENSION '" in script
    done = subprocess.run(["sh", "-n", "-c", script], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    (finish,) = pod["containers"]
    steps = finish["command"][2]
    assert steps.index("agentcanvas.db.migrate") < steps.index("agentcanvas.db.app_role") < steps.index("workspaces")
    assert {"name": "workspaces", "mountPath": "/data/workspaces"} in finish["volumeMounts"]
    for c in (fetch, database, finish):
        assert [s["secretRef"]["name"] for s in c["envFrom"]][-1] == "agentcanvas-migrate"
    off = docs_of(CI_VALUES)
    assert not find(off, "Job", "-restore-1") and find(off, "Deployment", "-api")["spec"]["replicas"] == 2  # type: ignore[index]
    done = template(CI_VALUES, sets=("restore.enabled=true", "restore.from=yesterday"))
    assert done.returncode != 0 and "restore.from" in done.stderr
