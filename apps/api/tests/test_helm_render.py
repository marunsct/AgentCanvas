"""The Helm chart checks itself (OPS-8): every ci/<feature>-values.yaml renders, values.schema.json refuses a misspelt
key, the API's liveness probe is the one answered on the event loop, no pod gets the <SERVICE>_PORT variables that a
release named agentcanvas would turn into misspelt AGENTCANVAS_* settings, and `helm test` runs the doctor.
Static checks with `helm template` (skipped when helm is not installed): nothing is started."""

from __future__ import annotations

import re
import subprocess
from datetime import UTC, datetime, timedelta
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


def named(stderr: str) -> str:
    """Helm's refusal with the value's path as one writes it: 3.18 says `at '/api/replicas'`, 3.17 `api.replicas`."""
    return re.sub(r"at '/([^']*)'", lambda m: m[1].replace("/", "."), stderr)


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
                   "worker-values.yaml", "worker-keda-values.yaml", "sandbox-values.yaml",
                   "sandbox-keda-values.yaml"]:  # fmt: skip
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
        (rule,) = [r for r in policy["spec"]["ingress"] if r["ports"] == [{"port": port}]]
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
        (("sandbox.seccompProfile.type=Unconfined",), "sandbox.seccompProfile.type"),
        (("sandbox.autoscaling.targetBusy=2",), "sandbox.autoscaling.targetBusy"),
    ],
)
def test_the_values_schema_refuses_a_misspelt_or_wrong_value(sets, message):
    done = template(CI_VALUES, sets=sets)
    assert done.returncode != 0 and message in named(done.stderr), done.stderr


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
@pytest.mark.parametrize(
    ("sets", "shared"),
    [
        ((), True),  # two replicas by default
        (("api.replicas=1",), False),  # one server streams its own runs
        (("api.replicas=1", "api.autoscaling.enabled=true"), True),  # the autoscaler may add more
        (("config.extraEnv.AGENTCANVAS_RUN_EVENTS=local",), "local"),  # the operator's own choice wins
    ],
)
def test_several_api_pods_without_workers_share_their_runs_events(sets, shared):
    """Without the worker tier each API pod runs the runs it starts; with more than one, a run's stream must be
    readable on whichever pod the load balancer picks (OPS-2b), so the chart sets AGENTCANVAS_RUN_EVENTS=shared."""
    (api,) = [
        d for d in docs_of(CI_VALUES, sets=sets) if d["kind"] == "Deployment" and d["metadata"]["name"].endswith("-api")
    ]
    names = [e["name"] for e in api["spec"]["template"]["spec"]["containers"][0]["env"]]
    assert names.count("AGENTCANVAS_RUN_EVENTS") == (1 if shared else 0)  # never twice
    assert _env(api).get("AGENTCANVAS_RUN_EVENTS") == ("shared" if shared is True else shared or None)


@needs_helm
def test_with_the_worker_tier_the_api_pods_need_not_be_told_to_share():
    docs = docs_of(CI_VALUES, CHART / "ci" / "worker-values.yaml")
    for name in ("-api", "-worker"):  # servers in the api and worker roles always share (settings.shares_run_events)
        assert "AGENTCANVAS_RUN_EVENTS" not in _env(find(docs, "Deployment", name))


@needs_helm
def test_the_enterprise_profile_reaches_the_api_and_the_workers_and_its_values_file_is_complete(monkeypatch, tmp_path):
    """Both tiers run the same image and command, so both refuse to start; with the keys the values file names in the
    Secret, neither does."""
    from agentcanvas.security import profile
    from agentcanvas.settings import Settings

    assert "AGENTCANVAS_PROFILE" not in _env(find(docs_of(CI_VALUES), "Deployment", "-api"))
    docs = docs_of(CI_VALUES, CHART / "ci" / "enterprise-values.yaml")
    monkeypatch.chdir(tmp_path)  # no .env beside the tests
    secret = {
        "DATABASE_URL": "postgresql://agentcanvas_app:x@db:5432/agentcanvas", "AGENTCANVAS_SECRET_KEY": "k" * 64,
        "AGENTCANVAS_SANDBOX_TOKEN": "t" * 32, "AGENTCANVAS_KMS_KEY": "aws:arn:aws:kms:eu-west-1:1:key/a",
        "AGENTCANVAS_OIDC_CLIENT_SECRET": "s" * 32,
    }  # fmt: skip
    for component in ("-api", "-worker"):
        for name, value in {**_env(find(docs, "Deployment", component)), **secret}.items():
            if name.startswith("AGENTCANVAS_") or name == "DATABASE_URL":
                monkeypatch.setenv(name, value or "")
        assert Settings().profile == "enterprise" and profile.problems(Settings()) == [], component
        monkeypatch.delenv("AGENTCANVAS_KMS_KEY")
        assert [p.setting for p in profile.problems(Settings())] == ["kms_key"], component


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
    # full of runs that wait for a model: no queue, little CPU. The runs going keep those workers, as KEDA's query does
    going = next(m for m in hpa["spec"]["metrics"] if m["type"] == "Pods")
    assert going["pods"]["metric"]["name"] == "agentcanvas_runs_active"
    assert going["pods"]["target"] == {"type": "AverageValue", "averageValue": "3"}
    assert find(docs, "PodDisruptionBudget", "-worker")


@needs_helm
def test_keda_scales_the_workers_on_the_queue():
    docs = docs_of(CI_VALUES, CHART / "ci" / "worker-keda-values.yaml")
    scaled = find(docs, "ScaledObject", "-worker")
    assert scaled and not find(docs, "HorizontalPodAutoscaler", "-worker")  # KEDA makes its own
    (trigger,) = scaled["spec"]["triggers"]
    assert trigger["type"] == "prometheus" and "agentcanvas_run_queue_depth" in trigger["metadata"]["query"]
    assert "agentcanvas_runs_active" in trigger["metadata"]["query"]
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


@needs_helm
def test_copies_of_published_versions_files_have_a_volume_of_their_own_with_room_for_their_limit():
    """They shared the 1 GiB /tmp with exports and uploads; a pod whose emptyDir is over its limit is evicted."""
    docs = docs_of(CI_VALUES, CHART / "ci" / "worker-values.yaml")
    found = [find(docs, "Deployment", "-api"), find(docs, "Deployment", "-worker"), find(docs, "Pod", "-doctor")]
    for doc in found:
        assert doc
        spec = doc["spec"] if doc["kind"] == "Pod" else doc["spec"]["template"]["spec"]
        (container,) = spec["containers"]
        env = {e["name"]: e.get("value") for e in container["env"]}
        mounts = {m["mountPath"]: m["name"] for m in container["volumeMounts"]}
        assert env["AGENTCANVAS_VERSION_CODE_DIR"] == "/data/versions/code"
        (volume,) = [v for v in spec["volumes"] if v["name"] == mounts["/data/versions"]]
        limit, cap = volume["emptyDir"]["sizeLimit"], int(env["AGENTCANVAS_VERSION_CODE_MAX_MB"])
        assert limit == f"{env['AGENTCANVAS_VERSION_CODE_VOLUME_MB']}Mi" and cap * 10 <= int(limit[:-2]) * 9
        assert "medium" not in volume["emptyDir"]  # the node's disk, not the pod's memory
    done = template(CI_VALUES, sets=("versionCode.maxMb=2000",))
    assert done.returncode != 0 and "versionCode.volumeMb" in done.stderr
    own = docs_of(CI_VALUES, sets=("config.extraEnv.AGENTCANVAS_VERSION_CODE_MAX_MB=700",))
    api = find(own, "Deployment", "-api")
    names = [e["name"] for e in api["spec"]["template"]["spec"]["containers"][0]["env"]] if api else []
    assert names.count("AGENTCANVAS_VERSION_CODE_MAX_MB") == 1


def _pod(doc: dict[str, Any]) -> dict[str, Any]:
    spec = doc["spec"]["jobTemplate"]["spec"] if doc["kind"] == "CronJob" else doc["spec"]
    return spec["template"]["spec"]


def _pod_labels(doc: dict[str, Any]) -> dict[str, str]:
    if doc["kind"] == "Pod":
        return doc["metadata"]["labels"]
    spec = doc["spec"]["jobTemplate"]["spec"] if doc["kind"] == "CronJob" else doc["spec"]
    return spec["template"]["metadata"]["labels"]


@needs_helm
def test_every_pod_with_the_apis_cloud_identity_carries_its_pod_labels():
    """OPS-11: AKS Workload Identity mutates only pods labelled azure.workload.identity/use, so the label goes on every
    pod that runs as the API's service account (API, workers, backup, pre-upgrade dump, helm test), never on the
    others (web, sandbox, egress, migrations), and never into a Deployment's selector (that would orphan its pods)."""
    docs = docs_of(CI_VALUES, CHART / "ci" / "workload-identity-values.yaml")
    label = "azure.workload.identity/use"
    with_account, without = set(), set()
    for d in docs:
        if d["kind"] not in POD_KINDS:
            continue
        name = f"{d['kind']}/{d['metadata']['name']}"
        spec = d["spec"] if d["kind"] == "Pod" else _pod(d)
        (with_account if spec.get("serviceAccountName") else without).add(name)
        assert (_pod_labels(d).get(label) == "true") == bool(spec.get("serviceAccountName")), name
        if d["kind"] == "Deployment":
            assert label not in d["spec"]["selector"]["matchLabels"], name
    assert {"Deployment/agentcanvas-api", "Deployment/agentcanvas-worker", "Pod/agentcanvas-doctor"} <= with_account
    assert any(n.startswith("CronJob/") for n in with_account) and any(n.startswith("Job/") for n in with_account)
    assert "Deployment/agentcanvas-web" in without
    # no service account of the chart's or the user's: no labels, whatever podLabels says
    docs = docs_of(CI_VALUES, sets=("api.serviceAccount.podLabels.team=a",))
    assert all("team" not in _pod_labels(d) for d in docs if d["kind"] in POD_KINDS)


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
    for doc, label in ((nightly, []), (before, ["--label", "pre-upgrade", "--keep", "5"])):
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
    # latest is never a backup made since this upgrade began
    at = fetch["command"].index("--before")
    assert abs(datetime.now(UTC) - datetime.strptime(fetch["command"][at + 1], "%Y%m%dT%H%M%S%z")) < timedelta(hours=1)
    script = database["command"][2]
    assert "sh /work/backup/restore-database.sh" in script  # tests/test_ops_restore_postgres.py runs it
    assert {"name": "WAIT_S", "value": "120"} in database["env"]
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
    assert done.returncode != 0 and "restore.from" in named(done.stderr), done.stderr


@needs_helm
def test_nothing_runs_before_a_restore_that_could_spoil_or_stop_it():
    """The pre-upgrade dump would back up the damaged data and be the newest backup, which `latest` then restored; the
    migrate hook would run the migration that failed again, and Helm would stop before the restore Job exists."""
    files = (CI_VALUES, CHART / "ci" / "restore-values.yaml")
    docs = docs_of(*files, sets=("migrations.preDump=true",))
    before = [
        d["metadata"]["name"] for d in docs if "pre-" in d["metadata"].get("annotations", {}).get("helm.sh/hook", "")
    ]
    assert before == []
    normal = docs_of(*files, sets=("migrations.preDump=true", "restore.enabled=false"))
    assert find(normal, "Job", "-predump-1") and find(normal, "Job", "-migrate-1")
    # everything that writes to the database is at 0 or suspended, whatever else is on
    for d in docs:
        if d["kind"] in ("Deployment", "StatefulSet") and "agentcanvas-secrets" in yaml.safe_dump(d["spec"]):
            env = _pod(d)["containers"][0].get("envFrom")
            assert not env or d["spec"]["replicas"] == 0, d["metadata"]["name"]
    keda = docs_of(*files, sets=("worker.keda.enabled=true", "worker.keda.serverAddress=http://p:9090"))
    assert not [d for d in keda if d["kind"] == "ScaledObject" and "worker" in d["metadata"]["name"]]


def _sandbox(docs: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The sandbox Deployment, its pod spec and its container."""
    deployment = find(docs, "Deployment", "-sandbox")
    assert deployment
    spec = deployment["spec"]["template"]["spec"]
    (container,) = spec["containers"]
    return deployment, spec, container


@needs_helm
def test_a_sandbox_pod_is_ready_only_while_its_slot_is_free_and_prometheus_reads_only_its_slots():
    """OPS-9: the Service sends calls only to pods that can take one at once; a busy one comes back when it is done.
    Liveness stays /healthz (busy is not dead). The metrics have a port of their own, the only one open to the
    scraper."""
    docs = docs_of(CI_VALUES)
    deployment, spec, container = _sandbox(docs)
    assert deployment["spec"]["replicas"] == 4
    ready, live = container["readinessProbe"], container["livenessProbe"]
    assert ready["httpGet"]["path"] == "/readyz" and ready["periodSeconds"] == 1 and ready["failureThreshold"] == 1
    assert live["httpGet"]["path"] == "/healthz"
    assert _env(deployment)["AGENTCANVAS_SANDBOX_METRICS_PORT"] == "8091"
    assert {"name": "metrics", "containerPort": 8091} in container["ports"]
    assert deployment["spec"]["template"]["metadata"]["annotations"]["prometheus.io/port"] == "8091"
    assert spec["terminationGracePeriodSeconds"] >= 600  # a leaving pod finishes its call
    policy = find(docs, "NetworkPolicy", "-sandbox")
    assert policy
    scrape = [r for r in policy["spec"]["ingress"] if "namespaceSelector" in r["from"][0]]
    assert [r["ports"] for r in scrape] == [[{"port": 8091}]]
    assert not find(docs, "HorizontalPodAutoscaler", "-sandbox") and not find(docs, "ScaledObject", "-sandbox")
    off = docs_of(CI_VALUES, sets=("observability.metrics.enabled=false",))
    _, _, container = _sandbox(off)
    assert [p["name"] for p in container["ports"]] == ["http"]
    policy = find(off, "NetworkPolicy", "-sandbox")
    assert policy and len(policy["spec"]["ingress"]) == 1


@needs_helm
def test_the_sandbox_scales_on_its_slots_in_use_and_the_calls_waiting():
    docs = docs_of(CI_VALUES, CHART / "ci" / "sandbox-values.yaml")
    deployment, _, _ = _sandbox(docs)
    assert "replicas" not in deployment["spec"]  # the HorizontalPodAutoscaler sets it
    hpa = find(docs, "HorizontalPodAutoscaler", "-sandbox")
    assert hpa and hpa["spec"]["minReplicas"] == 3 and hpa["spec"]["maxReplicas"] == 30
    targets = {
        (m.get("pods") or m.get("external"))["metric"]["name"]: (m.get("pods") or m.get("external"))["target"]
        for m in hpa["spec"]["metrics"]
    }
    assert targets == {
        "agentcanvas_sandbox_slots_busy": {"type": "AverageValue", "averageValue": "800m"},
        "agentcanvas_sandbox_waiting": {"type": "AverageValue", "averageValue": "800m"},
    }
    pdb = find(docs, "PodDisruptionBudget", "-sandbox")
    assert pdb  # minReplicas 3 pods: a budget
    done = template(CI_VALUES, CHART / "ci" / "sandbox-values.yaml", sets=("observability.metrics.enabled=false",))
    assert done.returncode != 0 and "observability.metrics.enabled" in done.stderr


@needs_helm
def test_keda_scales_the_sandbox_on_what_it_is_asked_for():
    docs = docs_of(CI_VALUES, CHART / "ci" / "sandbox-keda-values.yaml")
    scaled = find(docs, "ScaledObject", "-sandbox")
    assert scaled and not find(docs, "HorizontalPodAutoscaler", "-sandbox")
    (trigger,) = scaled["spec"]["triggers"]
    query = trigger["metadata"]["query"]
    assert "agentcanvas_sandbox_slots_busy" in query and "agentcanvas_sandbox_waiting" in query
    assert "or vector(0)" in query  # no waiting calls (no series yet) must not empty the sum
    assert trigger["metadata"]["threshold"] == "0.7"
    monitor = find(docs, "PodMonitor", "-sandbox")
    assert monitor and monitor["spec"]["podMetricsEndpoints"][0]["port"] == "metrics"
    deployment, _, _ = _sandbox(docs)
    assert "replicas" not in deployment["spec"] and "annotations" not in deployment["spec"]["template"]["metadata"]
    done = template(CI_VALUES, sets=("sandbox.keda.enabled=true",))
    assert done.returncode != 0 and "sandbox.keda.serverAddress" in done.stderr


@needs_helm
def test_the_sandbox_pods_are_hardened():
    """SEC-9: their own IPC and process namespaces, a bounded /dev/shm in memory, the runtime's seccomp profile; and
    on request a RuntimeClass (gVisor, Kata), a user namespace and the seccomp profile AgentCanvas ships."""
    _, spec, container = _sandbox(docs_of(CI_VALUES))
    assert spec["hostIPC"] is False and spec["hostPID"] is False
    assert "hostUsers" not in spec and "runtimeClassName" not in spec  # today's behaviour unless asked
    assert container["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}
    assert {"name": "shm", "mountPath": "/dev/shm"} in container["volumeMounts"]
    shm = next(v for v in spec["volumes"] if v["name"] == "shm")
    assert shm["emptyDir"] == {"medium": "Memory", "sizeLimit": "64Mi"}
    _, spec, container = _sandbox(docs_of(CI_VALUES, CHART / "ci" / "sandbox-values.yaml"))
    assert spec["runtimeClassName"] == "gvisor" and spec["hostUsers"] is False
    assert container["securityContext"]["seccompProfile"] == {
        "type": "Localhost", "localhostProfile": "agentcanvas/sandbox-seccomp.json"
    }  # fmt: skip
    done = template(CI_VALUES, sets=("sandbox.seccompProfile.type=Localhost",))
    assert done.returncode != 0 and "localhostProfile" in done.stderr


def test_the_charts_seccomp_profile_is_the_one_the_docker_sandbox_uses():
    from agentcanvas.sandbox.runners import SECCOMP_PROFILE

    assert (CHART / "files" / "sandbox-seccomp.json").read_text() == SECCOMP_PROFILE.read_text()


@needs_helm
def test_the_read_replicas_url_comes_from_the_secret_and_is_off_by_default():
    """It holds a password: as a plain value (config.extraEnv) it would be in the release and the pod's spec."""
    values = CHART / "ci" / "test-values.yaml"
    name = "AGENTCANVAS_DATABASE_READ_URL"

    def refs(*sets: str) -> dict[str, Any]:
        found = {}
        for kind, spec in pods(docs_of(values, sets=("worker.enabled=true", *sets))):
            for container in spec["containers"]:
                for env in container.get("env", []):
                    if env["name"] == name:
                        found[kind] = env["valueFrom"]["secretKeyRef"]
        return found

    assert refs() == {}
    on = refs("readReplica.enabled=true", "readReplica.secretKey=REPLICA_URL")
    assert {"Deployment/agentcanvas-api", "Deployment/agentcanvas-worker"} <= set(on)
    assert all(ref == {"name": "agentcanvas-secrets", "key": "REPLICA_URL"} for ref in on.values())
