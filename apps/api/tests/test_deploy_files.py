"""The deployment files say what the operator guide says: the Helm chart rendered in its variants (helm template, when
helm is installed) and the compose files read as YAML. Static checks only: nothing is started."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CHART = ROOT / "infra" / "helm" / "agentcanvas"
CI_VALUES = CHART / "ci" / "test-values.yaml"
HELM = shutil.which("helm") or next(
    (str(p) for p in [Path.home() / ".local" / "bin" / "helm"] if os.access(p, os.X_OK)), None
)
needs_helm = pytest.mark.skipif(HELM is None, reason="helm is not installed")


def helm(*sets: str, values: Path | None = CI_VALUES) -> subprocess.CompletedProcess[str]:
    args = [str(HELM), "template", "agentcanvas", str(CHART)]
    if values:
        args += ["-f", str(values)]
    for s in sets:
        args += ["--set", s]
    return subprocess.run(args, capture_output=True, text=True, timeout=60, check=False)


def render(*sets: str) -> list[dict[str, Any]]:
    done = helm(*sets)
    assert done.returncode == 0, done.stderr
    return [d for d in yaml.safe_load_all(done.stdout) if d]


def find(docs: list[dict[str, Any]], kind: str, suffix: str) -> dict[str, Any] | None:
    return next((d for d in docs if d["kind"] == kind and d["metadata"]["name"].endswith(suffix)), None)


def pod_spec(docs: list[dict[str, Any]], suffix: str, kind: str = "Deployment") -> dict[str, Any]:
    doc = find(docs, kind, suffix)
    assert doc, f"no {kind} *{suffix}"
    return doc["spec"]["template"]["spec"]


def env_of(deployment: dict[str, Any], container: int = 0) -> dict[str, Any]:
    spec = deployment["spec"]["template"]["spec"]["containers"][container]
    return {e["name"]: e.get("value", e.get("valueFrom")) for e in spec.get("env", [])}


def compose(name: str) -> dict[str, Any]:
    return yaml.safe_load((ROOT / "infra" / name).read_text())


def test_every_page_location_sends_hsts_over_https_and_a_permissions_policy():
    """HARDENING 2a: the web image's pages send Strict-Transport-Security when the request came over https (an empty
    value otherwise, which nginx leaves out) and a Permissions-Policy that turns off what the app never uses."""
    import re

    template = (ROOT / "infra" / "nginx.conf").read_text()
    hsts = re.search(r"map \$forwarded_proto \$hsts \{(.*?)\}", template, re.S)
    assert hsts is not None and re.search(r'https\s+"max-age=31536000";', hsts.group(1))
    assert re.search(r'default\s+"";', hsts.group(1))  # plain http: no header
    pages = [b for b in re.split(r"\n  location ", template) if "Content-Security-Policy" in b]
    assert len(pages) >= 4
    for block in pages:
        assert "add_header Strict-Transport-Security $hsts always;" in block, block[:80]
        # a share link's chat page may use the microphone itself (voice, COMP-12); no other page may
        share = block.startswith("~ ^/s/")
        mic = r"microphone=\(self\)" if share else r"microphone=\(\)"
        policy = r'add_header Permissions-Policy "camera=\(\), ' + mic + r", geolocation=\(\)"
        assert re.search(policy, block), block[:40]
    assert sum(b.startswith("~ ^/s/") for b in pages) == 1


def test_the_web_images_access_lines_hide_a_webhooks_secret_address():
    """HELP-3: `/api/v1/hooks/<trigger>/<token>` is a credential; the web image logs it as `…/<trigger>/***`."""
    import re

    template = (ROOT / "infra" / "nginx.conf").read_text()
    m = re.search(r"map \$request \$logged_request \{\s*~(\S+)\s", template)
    assert m is not None and "log_format agentcanvas" in template and '"$logged_request"' in template
    assert "access_log /var/log/nginx/access.log agentcanvas;" in template
    pattern = re.compile(m.group(1).replace("?<", "?P<"))  # nginx's PCRE named groups, in Python's spelling
    found = pattern.match("POST /api/v1/hooks/trg_1/hk_secret?x=1 HTTP/1.1")
    assert found and found["hook_head"] + "***" + found["hook_tail"] == "POST /api/v1/hooks/trg_1/***?x=1 HTTP/1.1"
    assert pattern.match("POST /api/v1/hooks/trg_1 HTTP/1.1") is None


@needs_helm
def test_the_chart_signs_in_with_oidc_by_default_and_with_matura_when_asked():
    api = find(render(), "Deployment", "-api")
    assert api and env_of(api)["AGENTCANVAS_AUTH_MODE"] == "oidc"
    assert not any(k.startswith("AGENTCANVAS_MATURA_") for k in env_of(api))
    docs = render("config.authMode=matura", "config.matura.url=https://matura.example.com",
                  "config.matura.publicUrl=https://matura.example.com")  # fmt: skip
    for kind, name in [("Deployment", "-api"), ("Job", "-migrate-1")]:
        doc = find(docs, kind, name)
        assert doc, name
        env = env_of(doc)
        assert env["AGENTCANVAS_AUTH_MODE"] == "matura"
        assert env["AGENTCANVAS_MATURA_URL"] == env["AGENTCANVAS_MATURA_PUBLIC_URL"] == "https://matura.example.com"
    bad = helm("config.authMode=dev")
    assert bad.returncode != 0 and "config.authMode must be oidc or matura" in bad.stderr


@needs_helm
def test_the_sandbox_pods_may_run_another_image_such_as_the_browser_one():
    """Local app connectors in the sandbox need the API image built WITH_BROWSER: only the sandbox pods run it."""
    docs = render()
    api_image = pod_spec(docs, "-api")["containers"][0]["image"]
    assert pod_spec(docs, "-sandbox")["containers"][0]["image"] == api_image
    browser = render("sandbox.image=registry.example.com/agentcanvas-api:browser")
    assert pod_spec(browser, "-sandbox")["containers"][0]["image"] == "registry.example.com/agentcanvas-api:browser"
    assert pod_spec(browser, "-api")["containers"][0]["image"] == api_image
    compose = yaml.safe_load((ROOT / "infra" / "compose.prod.yml").read_text())
    assert compose["services"]["sandbox"]["image"] == "${SANDBOX_IMAGE:-${API_IMAGE:-agentcanvas-api:latest}}"


@needs_helm
def test_remote_script_execution_without_the_sandbox_service_is_refused():
    bad = helm("sandbox.enabled=false")
    assert bad.returncode != 0 and "set sandbox.enabled=true" in bad.stderr
    docs = render("sandbox.enabled=false", "config.scriptExecution=docker")
    assert not find(docs, "Deployment", "-sandbox") and not find(docs, "Deployment", "-egress")
    api = find(docs, "Deployment", "-api")
    assert api and "AGENTCANVAS_SANDBOX_URL" not in env_of(api)


@needs_helm
def test_no_published_image_is_assumed_and_the_secret_message_names_every_required_key():
    bad = helm("image.api.repository=")
    assert bad.returncode != 0 and "image.api.repository is required" in bad.stderr
    bad = helm("secrets.existingSecret=")
    assert bad.returncode != 0
    for key in ["DATABASE_URL", "AGENTCANVAS_SECRET_KEY", "LANGGRAPH_AES_KEY", "AGENTCANVAS_SANDBOX_TOKEN",
                "AGENTCANVAS_EGRESS_SECRET"]:  # fmt: skip
        assert key in bad.stderr, key
    bad = helm("secrets.existingSecret=", "sandbox.egress.enabled=false")
    assert "AGENTCANVAS_SANDBOX_TOKEN" in bad.stderr and "AGENTCANVAS_EGRESS_SECRET" not in bad.stderr
    api = find(render(), "Deployment", "-api")
    assert api and api["spec"]["template"]["spec"]["containers"][0]["image"].startswith(
        "registry.example.com/agentcanvas-api:"
    )


def test_the_operator_guide_lists_every_key_the_chart_requires():
    guide = (ROOT / "docs" / "user-guide" / "deploy.md").read_text()
    helpers = (CHART / "templates" / "_helpers.tpl").read_text()
    for key in ["DATABASE_URL", "AGENTCANVAS_SECRET_KEY", "LANGGRAPH_AES_KEY", "AGENTCANVAS_SANDBOX_TOKEN",
                "AGENTCANVAS_EGRESS_SECRET"]:  # fmt: skip
        assert f'"{key}"' in helpers and f"| `{key}` |" in guide, key


@needs_helm
def test_components_with_two_or_more_replicas_get_a_disruption_budget_and_spread_across_nodes():
    docs = render()
    for component in ["api", "web", "sandbox", "egress"]:
        pdb = find(docs, "PodDisruptionBudget", f"-{component}")
        assert pdb and pdb["spec"]["minAvailable"] == 1, component
        assert pdb["spec"]["selector"]["matchLabels"]["app.kubernetes.io/component"] == component
        spread = pod_spec(docs, f"-{component}")["topologySpreadConstraints"]
        assert spread[0]["topologyKey"] == "kubernetes.io/hostname", component
        assert spread[0]["labelSelector"]["matchLabels"]["app.kubernetes.io/component"] == component
    docs = render("api.replicas=1", "topologySpread.enabled=false")  # one replica: a budget would block every drain
    assert not find(docs, "PodDisruptionBudget", "-api") and find(docs, "PodDisruptionBudget", "-web")
    assert "topologySpreadConstraints" not in pod_spec(docs, "-api")


def trusted(value: str | None, var: str = "TRUSTED_PROXIES_REAL_IP") -> subprocess.CompletedProcess[str]:
    """The web image's start-up step that turns TRUSTED_PROXIES into nginx's set_real_ip_from directives and the
    entries of the geo block that decides whether X-Forwarded-Proto is believed."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")} | ({"TRUSTED_PROXIES": value} if value is not None else {})
    script = ROOT / "infra" / "web" / "19-trusted-proxies.envsh"
    return subprocess.run(["sh", "-c", f'. "{script}" && printf %s "${var}"'], capture_output=True,
                          text=True, env=env, timeout=10, check=False)  # fmt: skip


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell")
def test_the_web_image_trusts_every_listed_proxy_range_and_nothing_else():
    assert trusted(None).stdout == "set_real_ip_from 127.0.0.1/32; "
    assert trusted("10.0.0.0/8").stdout == "set_real_ip_from 10.0.0.0/8; "
    many = "10.0.0.0/8 172.16.0.0/12,192.168.0.0/16"
    assert trusted(many).stdout == (
        "set_real_ip_from 10.0.0.0/8; set_real_ip_from 172.16.0.0/12; set_real_ip_from 192.168.0.0/16; "
    )
    # the geo block takes "range value;" entries: several ranges once broke the start of nginx ("invalid number
    # of the geo parameters") with the chart's default of three
    assert trusted(many, "TRUSTED_PROXIES_GEO").stdout == "10.0.0.0/8 1; 172.16.0.0/12 1; 192.168.0.0/16 1; "
    bad = trusted("10.0.0.0/8; return 200")
    assert bad.returncode != 0 and "not an address range" in bad.stderr
    template = (ROOT / "infra" / "nginx.conf").read_text()
    assert "${TRUSTED_PROXIES_REAL_IP}" in template and "${TRUSTED_PROXIES_GEO}" in template
    assert "${TRUSTED_PROXIES}" not in template  # the raw list is never pasted into a directive


def security_txt(env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """The web image's start-up step for /.well-known/security.txt, then nginx's response with its values filled in."""
    template = (ROOT / "infra" / "nginx.conf").read_text()
    body = re.search(r'location = /\.well-known/security\.txt \{[^}]*?return 200 "([^"]*)";', template, re.S)
    assert body is not None
    text = body.group(1).replace("\\n", "\n").replace("${SECURITY_CONTACT}", "%s").replace("${SECURITY_POLICY}", "%s")
    script = ROOT / "infra" / "web" / "19-security-txt.envsh"
    return subprocess.run(
        ["sh", "-c", f'. "{script}" && printf "$1" "$SECURITY_CONTACT" "$SECURITY_POLICY"', "sh", text],
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")} | (env or {}),
        timeout=10,
        check=False,
    )


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell")
def test_the_web_image_serves_a_security_txt_that_has_not_expired():
    """RFC 9116: Contact and Expires (less than a year ahead) are required, as text/plain in UTF-8. The default contact
    is the repository's private advisory form, the one .github/SECURITY.md names."""
    from datetime import UTC, datetime, timedelta

    template = (ROOT / "infra" / "nginx.conf").read_text()
    block = template.split("location = /.well-known/security.txt {", 1)[1].split("\n  }", 1)[0]
    assert "default_type text/plain;" in block and "charset utf-8;" in block
    done = security_txt()
    assert done.returncode == 0, done.stderr
    fields = dict(line.split(": ", 1) for line in done.stdout.splitlines())
    assert set(fields) == {"Contact", "Expires", "Policy", "Preferred-Languages"}
    policy = (ROOT / ".github" / "SECURITY.md").read_text()
    assert fields["Contact"] == "https://github.com/marunsct/AgentCanvas/security/advisories/new"
    assert f"<{fields['Contact']}>" in policy
    assert fields["Policy"].endswith("/blob/main/.github/SECURITY.md")
    expires = datetime.fromisoformat(fields["Expires"])
    now = datetime.now(UTC)
    # renew it in nginx.conf (to under a year from the release) when this fails
    assert now + timedelta(days=30) < expires <= now + timedelta(days=366), f"security.txt expires {expires}"
    assert "19-security-txt.envsh" in (ROOT / "infra" / "Dockerfile.web").read_text()


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell")
def test_the_security_txt_contact_is_the_operators_and_cannot_change_the_nginx_configuration():
    own = security_txt({"SECURITY_CONTACT": "mailto:security@example.com", "SECURITY_POLICY": "https://example.com/p"})
    assert "Contact: mailto:security@example.com\n" in own.stdout and "Policy: https://example.com/p\n" in own.stdout
    for bad in ['https://x.example"; return 200 "owned', "https://a b", "https://a;b", "https://a$b", "http://a"]:
        done = security_txt({"SECURITY_CONTACT": bad})
        assert done.returncode != 0 and "SECURITY_CONTACT" in done.stderr, bad
    assert security_txt({"SECURITY_POLICY": "mailto:a@b.c"}).returncode != 0  # the policy is a web page


@needs_helm
def test_the_chart_passes_the_security_contact_only_when_set():
    assert "SECURITY_CONTACT" not in env_of(find(render(), "Deployment", "-web") or {})
    web = env_of(find(render("web.securityContact=mailto:security@example.com"), "Deployment", "-web") or {})
    assert web["SECURITY_CONTACT"] == "mailto:security@example.com" and "SECURITY_POLICY" not in web


@needs_helm
def test_the_chart_trusts_every_private_range_by_default():
    web = find(render(), "Deployment", "-web")
    assert web and env_of(web)["TRUSTED_PROXIES"] == "10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"


@needs_helm
def test_the_sandbox_reaches_the_egress_proxy_only_and_no_dns():
    docs = render()
    policy = find(docs, "NetworkPolicy", "-sandbox")
    assert policy
    (rule,) = policy["spec"]["egress"]
    assert rule["ports"] == [{"port": 3128}]
    assert rule["to"][0]["podSelector"]["matchLabels"]["app.kubernetes.io/component"] == "egress"
    api = find(docs, "Deployment", "-api")
    assert api and env_of(api)["AGENTCANVAS_EGRESS_PROXY_RESOLVE"] == "true"  # the API hands over the ClusterIP
    offline = find(render("sandbox.egress.enabled=false"), "NetworkPolicy", "-sandbox")
    assert offline and offline["spec"]["egress"] == []


# the variables compose.prod.yml requires, with throwaway values, for `docker compose config`
PROD_ENV = {
    "POSTGRES_PASSWORD": "x", "POSTGRES_APP_PASSWORD": "y", "AGENTCANVAS_SECRET_KEY": "k" * 64,
    "LANGGRAPH_AES_KEY": "a" * 32, "AGENTCANVAS_SANDBOX_TOKEN": "t" * 32, "AGENTCANVAS_EGRESS_SECRET": "e" * 32,
}  # fmt: skip


@pytest.mark.parametrize(
    "files", [["compose.prod.yml"], ["compose.local.yml"], ["compose.local.yml", "compose.matura.yml"]]
)
def test_the_service_a_backup_copies_the_workspaces_through_mounts_them(files):
    """backup.sh and restore.sh use `migrate` when the stack has one, else `api`. With Matura, `migrate` did not mount
    the workspaces: the backup archived the image's empty folder and the restore unpacked into a throwaway container,
    both reporting success."""
    services: dict[str, dict[str, Any]] = {}
    for name in files:  # as `docker compose -f a -f b` merges them, for the keys read here
        for service, config in yaml.safe_load((ROOT / "infra" / name).read_text())["services"].items():
            services[service] = {**services.get(service, {}), **(config or {})}
    tools = "migrate" if "migrate" in services else "api"
    mounts = [str(v).split(":")[1] for v in services[tools].get("volumes", []) if ":" in str(v)]
    assert "/data/workspaces" in mounts, (files, tools)


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker is not installed")
@pytest.mark.parametrize("name", ["compose.prod.yml", "compose.local.yml", "docker-compose.yml"])
def test_the_compose_files_are_valid(name):
    """`docker compose config` only reads the file: nothing is started."""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "/tmp")} | PROD_ENV
    done = subprocess.run(["docker", "compose", "-f", str(ROOT / "infra" / name), "config", "-q"], env=env,
                          capture_output=True, text=True, timeout=60, check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(("name", "env_file"), [("compose.prod.yml", ".env.prod"), ("compose.local.yml", ".env.local")])
def test_the_api_reads_every_setting_of_the_env_file_and_the_sandbox_none(name, env_file):
    services = compose(name)["services"]
    api_files = [f["path"] for f in services["api"]["env_file"]]
    assert api_files == [env_file] and services["api"]["env_file"][0]["required"] is False
    for other in ["sandbox", "egress", "postgres", "web"]:
        assert "env_file" not in services[other], other  # the sandbox and the proxy get only their own secret
    assert services["egress"]["environment"]["AGENTCANVAS_EGRESS_ALLOW_PRIVATE"].startswith("${")
    if name == "compose.prod.yml":
        assert [f["path"] for f in services["migrate"]["env_file"]] == [env_file]
        assert services["api"]["environment"]["POSTGRES_PASSWORD"] == ""  # the owner's password is not the API's


@pytest.mark.parametrize("name", ["compose.prod.yml", "compose.local.yml"])
def test_the_sandbox_health_check_holds_no_token_for_workspace_code_to_read(name):
    """L1: a health check runs in the container as the user workspace code runs as, with the container's environment:
    the code could read AGENTCANVAS_SANDBOX_TOKEN from the check's /proc/<pid>/environ while it ran."""
    test = compose(name)["services"]["sandbox"]["healthcheck"]["test"]
    assert test[:4] == ["CMD", "env", "-i", "/app/.venv/bin/python"], test
    assert "8090/healthz" in test[-1]


def test_the_production_api_runs_locked_down_and_the_web_port_stays_on_this_host():
    prod = compose("compose.prod.yml")["services"]
    for name in ["api", "migrate"]:
        svc = prod[name]
        assert svc["read_only"] == "${API_READ_ONLY:-true}" and svc["cap_drop"] == ["ALL"], name
        assert "no-new-privileges:true" in svc["security_opt"] and svc["mem_limit"] and svc["pids_limit"], name
        assert {t.split(":")[0] for t in svc["tmpfs"]} == {"/tmp", "/home/app"}, name
    assert prod["web"]["ports"] == ["${WEB_BIND:-127.0.0.1}:${WEB_PORT:-8080}:8080"]  # plain HTTP: not 0.0.0.0
    for name in ["compose.prod.yml", "compose.local.yml"]:
        image = compose(name)["services"]["postgres"]["image"]
        assert "pgvector/pgvector:pg16@sha256:" in image, name  # a digest, not a tag that moves


@pytest.mark.parametrize("name", ["compose.prod.yml", "compose.local.yml"])
def test_the_copies_of_published_versions_files_are_on_the_disk_not_in_memory(name):
    """They were in /tmp: a tmpfs in compose prod, inside the container's memory limit, shared with exports."""
    doc = compose(name)
    api = doc["services"]["api"]
    folder = api["environment"]["AGENTCANVAS_VERSION_CODE_DIR"]
    (source, mount), *_ = [v.split(":")[:2] for v in api["volumes"] if folder.startswith(v.split(":")[1] + "/")]
    assert source in doc["volumes"] and not [t for t in api.get("tmpfs", []) if mount.startswith(t.split(":")[0])]
    # a new named volume takes the owner of the image's folder: the API's user must be able to write there
    assert f"chown app:app /data/workspaces {mount}" in (ROOT / "infra" / "Dockerfile.api").read_text()


def test_the_development_services_listen_on_this_computer_only():
    services = compose("docker-compose.yml")["services"]
    assert "redis" not in services  # nothing in the API uses it
    for name, svc in services.items():
        for port in svc.get("ports", []):
            assert port.startswith("127.0.0.1:"), (name, port)  # development passwords: never on the network
    assert "redis" not in (ROOT / "Makefile").read_text().split("\ninfra:", 1)[1].split("\n\n", 1)[0]


def test_backups_hold_the_workspaces_and_a_restore_creates_the_api_role_before_the_data():
    scripts = ROOT / "infra" / "scripts"
    for script in ["backup.sh", "restore.sh"]:
        done = subprocess.run(["sh", "-n", str(scripts / script)], capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    backup, restore = (scripts / "backup.sh").read_text(), (scripts / "restore.sh").read_text()
    assert "pg_dump" in backup and "tar -C /data/workspaces -czf -" in backup
    assert "--no-owner" not in backup  # the owners of the API's own tables come back with the data
    role, data = restore.index("agentcanvas.db.app_role"), restore.index("pg_restore")
    assert role < data < restore.index("tar -xzf - -C /data/workspaces") < restore.index("up -d --wait $migrate api")
    for key in ["AGENTCANVAS_SECRET_KEY", "AGENTCANVAS_KMS_KEY", "LANGGRAPH_AES_KEY"]:
        assert key in backup and f"`{key}`" in (ROOT / "docs" / "user-guide" / "deploy.md").read_text(), key


FAKE_COMPOSE = """#!/bin/sh
# docker compose, as far as backup.sh and restore.sh use it: every call is written down
echo "$*" >> "$CALLS"
case "$*" in
  "config --services") printf '%s\\n' $SERVICES ;;
  *pg_dump*) printf 'PGDMP the database' ;;
  *alembic_version*) printf 'c5e1a9b3d7f4\\r\\n' ;;
  *"tar -C /data/workspaces -czf -"*) printf 'the workspaces' ;;
  *importlib.metadata*) echo 0.32.3 ;;
  *pg_restore*) cat > "$CALLS.restored" ;;
esac
"""


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell")
def test_restarts_of_the_docker_app_keep_the_dump_from_before_the_last_migration(tmp_path):
    """The Docker app dumps its database at every start: three restarts after an upgrade pushed out the one dump from
    before it."""
    service = compose("compose.local.yml")["services"]["predump"]
    folder = tmp_path / "backups"
    folder.mkdir()
    script = service["command"][0].replace("$$", "$").replace("/backups/", f"{folder}/")
    for tool, body in (("psql", "echo new"), ("pg_dump", 'for f; do :; done; echo dump > "$f"')):
        (tmp_path / tool).write_text(f"#!/bin/sh\n{body}\n")
        (tmp_path / tool).chmod(0o755)
    for i, name in enumerate(["01-older", "02-old", "03-new", "04-new", "05-new", "06-new"]):
        f = folder / f"pre-migrate-202612{name}.dump"
        f.write_text("x")
        os.utime(f, (1000 + i, 1000 + i))
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "PREMIGRATE_DUMP": "true", "PREMIGRATE_KEEP": "3"}
    done = subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    left = sorted(f.name for f in folder.iterdir())
    assert len(left) == 4 and "pre-migrate-20261202-old.dump" in left  # the newest three, and that one
    assert "pre-migrate-20261206-new.dump" in left and "pre-migrate-20261205-new.dump" in left


def _sh(script: Path, *args: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["sh", str(script), *map(str, args)], env=env, capture_output=True, text=True, check=False)


def _backup_tools(tmp_path: Path, services: str) -> tuple[dict[str, str], Path]:
    fake = tmp_path / "compose"
    fake.write_text(FAKE_COMPOSE)
    fake.chmod(0o755)
    calls = tmp_path / "calls"
    return {**os.environ, "COMPOSE": str(fake), "CALLS": str(calls), "SERVICES": services}, calls


@pytest.mark.parametrize(("services", "tools"), [("postgres migrate api web", "migrate"), ("postgres api web", "api")])
def test_a_backup_of_any_compose_stack_writes_a_manifest_that_the_restore_checks(tmp_path, services, tools):
    """backup.sh knew only compose prod: the Docker app (make backup) has no `migrate` service to mount the
    workspaces, and no API role to create. The manifest says what the backup is and lets the restore refuse a
    damaged file before it drops the database."""
    scripts = ROOT / "infra" / "scripts"
    env, calls = _backup_tools(tmp_path, services)
    dump = tmp_path / "out" / "nightly.dump"
    dump.parent.mkdir()
    done = _sh(scripts / "backup.sh", dump, env=env)
    assert done.returncode == 0, done.stderr
    manifest = json.loads((tmp_path / "out" / "nightly.manifest.json").read_text())
    assert manifest["version"] == "0.32.3" and manifest["alembic_revision"] == "c5e1a9b3d7f4"
    archive = tmp_path / "out" / "nightly.workspaces.tar.gz"
    assert archive.read_text() == "the workspaces"
    for f in (dump, archive):
        entry = manifest["files"][f.name]
        assert entry == {"bytes": f.stat().st_size, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
    assert f"run --rm --no-deps -T {tools} tar -C /data/workspaces -czf -" in calls.read_text()

    calls.unlink()
    done = _sh(scripts / "restore.sh", dump, env=env)
    assert done.returncode == 0, done.stderr
    assert "release 0.32.3" in done.stdout and "database revision c5e1a9b3d7f4" in done.stdout
    made = calls.read_text().splitlines()
    assert ("run --rm --no-deps -T migrate python -m agentcanvas.db.app_role" in made) == (tools == "migrate")
    assert made[-2] == ("up -d --wait migrate api web" if tools == "migrate" else "up -d --wait api web")
    assert made[-1] == "exec -T api python -m agentcanvas.ops.verify"  # what the database names and is not there
    assert (tmp_path / "calls.restored").read_text() == "PGDMP the database"

    calls.unlink()
    dump.write_bytes(b"PGDMP a damaged copy")
    done = _sh(scripts / "restore.sh", dump, env=env)
    assert done.returncode == 1 and "does not match its sha256" in done.stderr
    assert not calls.exists()  # refused before it stopped anything


FAKE_DOCKER = """#!{python}
# docker and docker compose, as far as upgrade.sh uses them: containers are lines of $STATE (id service image)
import os, sys
from pathlib import Path
state, calls, a = Path(os.environ["STATE"]), Path(os.environ["CALLS"]), sys.argv[1:]
rows = [line.split() for line in state.read_text().splitlines()]
with calls.open("a") as f:
    f.write(" ".join(a) + "\\n")
save = lambda rows: state.write_text("".join(" ".join(r) + "\\n" for r in rows))
new = os.environ["NEW"]
if a[0] == "compose":
    a = a[1:]
    if a[:2] == ["config", "--services"]:
        print("sandbox egress postgres migrate api web".replace(" ", "\\n"))
    elif a[:2] == ["config", "--images"]:
        print(new)
    elif a[0] == "ps" and a[1] in ("-q", "-aq"):
        print("\\n".join(r[0] for r in rows if r[1] == a[2]))
    elif a[0] == "exec":
        sys.exit(int(os.environ.get("OLD_WEB", "0")))
    elif a[0] == "up":
        name = a[-1]
        have = [r for r in rows if r[1] == name]
        if "--scale" in a:
            assert "--no-recreate" in a and "--no-deps" in a
            want = int(a[a.index("--scale") + 1].split("=")[1])
            at = len(calls.read_text().splitlines())
            rows += [[f"{{name}}-{{at}}-{{i}}", name, new] for i in range(want - len(have))]
            save(rows)
            sys.exit(1 if name == os.environ.get("BROKEN") else 0)
        elif have[0][2] != new:
            save([r for r in rows if r[1] != name] + [[name + "-new", name, new]])
elif a[0] == "rm":
    save([r for r in rows if r[0] != a[-1]])
"""


@pytest.fixture
def running_stack(tmp_path):
    (tmp_path / "docker").write_text(FAKE_DOCKER.format(python=sys.executable))
    (tmp_path / "docker").chmod(0o755)
    (tmp_path / "state").write_text(
        "s1 sandbox old\ns2 sandbox old\ne1 egress old\np1 postgres pg\na1 api old\na2 api old\nw1 web old\n"
    )
    env = {
        **os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "COMPOSE": "docker compose", "NEW": "new",
        "STATE": str(tmp_path / "state"), "CALLS": str(tmp_path / "calls"), "SKIP_BACKUP": "1", "SETTLE_S": "0",
    }  # fmt: skip
    state = tmp_path / "state"
    return env, lambda: [line.split() for line in state.read_text().splitlines()], tmp_path / "calls"


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell")
def test_an_upgrade_of_compose_replaces_one_container_at_a_time_after_migrating(running_stack):
    env, rows, calls = running_stack
    done = _sh(ROOT / "infra" / "scripts" / "upgrade.sh", env=env)
    assert done.returncode == 0, done.stderr
    after = rows()
    assert sorted(r[1] for r in after) == ["api", "api", "egress", "postgres", "sandbox", "sandbox", "web"]
    assert {r[2] for r in after if r[1] != "postgres"} == {"new"} and ["p1", "postgres", "pg"] in after
    made = [c for c in calls.read_text().splitlines() if c.startswith(("compose run", "compose up", "stop", "rm"))]
    assert made[0] == "compose run --rm --no-deps -T migrate"  # before any new server starts
    api = made[made.index("rm e1") + 1 : -1]
    assert [c.split()[0] for c in api] == ["compose", "stop", "rm"] * 2  # never fewer than two, never more than three
    assert all("--scale api=3 --wait" in c for c in api if c.startswith("compose"))
    assert [c for c in api if c.startswith("stop")] == ["stop -t 90 a1", "stop -t 90 a2"]
    assert made[-1].endswith(" web") and "--no-deps" in made[-1]


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell")
def test_an_upgrade_whose_new_server_does_not_start_leaves_the_old_ones_serving(running_stack):
    env, rows, calls = running_stack
    done = _sh(ROOT / "infra" / "scripts" / "upgrade.sh", env={**env, "BROKEN": "api"})
    assert done.returncode == 1 and "The old ones go on serving" in done.stderr
    assert [" ".join(r) for r in rows() if r[1] in ("api", "web")] == ["a1 api old", "a2 api old", "w1 web old"]
    calls.unlink()
    # a web server that keeps the addresses it saw at its start would answer 502 once the old servers are gone
    done = _sh(ROOT / "infra" / "scripts" / "upgrade.sh", env={**env, "OLD_WEB": "1"})
    assert done.returncode == 1 and "does not look the API's address up again" in done.stderr
    assert "run --rm" not in calls.read_text() and " up " not in calls.read_text()


def test_the_alerts_watch_series_the_api_exports_and_link_to_runbooks_that_exist():
    import re

    import agentcanvas.api.main  # noqa: F401 - the app imports every service, which registers its metrics
    from agentcanvas import observability

    rules = yaml.safe_load((ROOT / "infra" / "observability" / "alerts.yaml").read_text())["groups"][0]["rules"]
    down = next(r for r in rules if r["alert"] == "AgentCanvasApiDown")
    assert "job=" not in down["expr"]  # the scrape job's name is the operator's (kubernetes-pods), not ours
    (metric,) = re.findall(r"absent\((\w+)\)", down["expr"])
    assert f"\n{metric} " in observability.generate_latest().decode()  # exported unlabelled, from start-up
    guide = (ROOT / "docs" / "user-guide" / "operations.md").read_text()
    slugs = {
        re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", guide, re.M)
    }
    for rule in rules:
        if link := rule["annotations"].get("runbook"):
            assert link.split("#", 1)[1] in slugs, (rule["alert"], link)
    assert "| API pods crash-loop at startup" in guide and "JWKS outage" in guide
    exported = set(re.findall(r"^# TYPE (\w+) ", observability.generate_latest().decode(), re.M))
    for rule in rules:  # a renamed metric would leave an alert that never fires
        for name in re.findall(r"\b(agentcanvas_\w+)", rule["expr"]):
            base = re.sub(r"_(total|bucket|count|sum)$", "", name)
            assert base in exported or name in exported, (rule["alert"], name)
    jobs = " ".join(r["expr"] for r in rules if r["alert"].startswith("AgentCanvasBackgroundJob"))
    assert "agentcanvas_job_failures_total" in jobs and "agentcanvas_job_last_success_timestamp_seconds" in jobs


def test_postgres_accepts_every_connection_the_default_api_replicas_may_open():
    import re

    from agentcanvas.adapters.langchain.persistence import POOL_SIZE
    from agentcanvas.settings import Settings

    prod = compose("compose.prod.yml")["services"]
    command = " ".join(prod["postgres"]["command"])
    allowed = int(re.search(r"max_connections=\$\{POSTGRES_MAX_CONNECTIONS:-(\d+)\}", command).group(1))  # type: ignore[union-attr]
    replicas = int(re.search(r":-(\d+)", str(prod["api"]["deploy"]["replicas"])).group(1))  # type: ignore[union-attr]
    pool, overflow = (Settings.model_fields[f].default for f in ("db_pool_size", "db_max_overflow"))
    per_replica = pool + overflow + POOL_SIZE
    assert replicas * per_replica + 10 <= allowed, (replicas, per_replica, allowed)
    guide = (ROOT / "docs" / "user-guide" / "deploy.md").read_text()
    assert f"{pool} + {overflow} + {POOL_SIZE} = {per_replica}" in guide  # the guide's sum is the code's defaults


def test_the_nightly_copilot_evaluation_uses_a_listed_model_and_says_when_it_skips():
    import json
    import re

    workflow = (ROOT / ".github" / "workflows" / "copilot-evals.yml").read_text()
    (default,) = re.findall(r"vars\.COPILOT_EVAL_MODEL \|\| '([^']+)'", workflow)
    catalog = json.loads((ROOT / "apps" / "api" / "agentcanvas" / "registry" / "models.json").read_text())
    models = catalog if isinstance(catalog, list) else catalog.get("models", catalog)
    assert default == "anthropic:claude-haiku-5-5" and default in json.dumps(models)
    assert "title=Copilot evaluation skipped" in workflow and "GITHUB_STEP_SUMMARY" in workflow


def test_workflow_steps_before_the_checkout_do_not_run_in_a_directory_the_checkout_makes():
    """A job whose default working directory is inside the repository cannot run a step before actions/checkout:
    the runner fails to start bash there (the nightly Copilot evaluation went red every night on "Is there a key?")."""
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for name, job in yaml.safe_load(path.read_text())["jobs"].items():
            default = job.get("defaults", {}).get("run", {}).get("working-directory")
            if not default or default == ".":
                continue
            for step in job["steps"]:
                if "actions/checkout" in step.get("uses", ""):
                    break
                if "run" in step:
                    where = f"{path.name}:{name}: {step.get('name', step['run'][:40])}"
                    assert step.get("working-directory") == ".", where


@pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")
def test_local_ci_reports_a_stage_that_left_checks_out_as_skipped_not_passed():
    script = (ROOT / "scripts" / "ci-local.sh").read_text()
    head = script[script.index("declare -a OK") : script.index("\nskip()")]  # the bookkeeping, not the stages
    probe = (
        head
        + """
whole() { true; }
part() { partial "charts not linted"; }
broken() { false; }
stage whole whole; stage part part; stage broken broken
printf 'OK=%s|SKIP=%s|BAD=%s' "${OK[*]}" "${SKIP[*]}" "${BAD[*]}"
"""
    )
    done = subprocess.run(["bash", "-c", probe], capture_output=True, text=True, timeout=30, check=False)
    out = done.stdout.rsplit("\n", 1)[-1]
    assert out == "OK=whole|SKIP=part (passed in part: charts not linted)|BAD=broken", done.stdout + done.stderr
    assert 'partial "SQLite only, no Postgres"' in script and script.count('partial "') >= 4


@pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")
def test_local_ci_fails_a_stage_when_any_of_its_commands_fails_not_only_the_last():
    """bash ignores `set -e` inside an `if` condition: a stage of two commands used to pass when the first failed
    (pip-audit's findings, `helm lint --strict`), because only the last one's status counted."""
    script = (ROOT / "scripts" / "ci-local.sh").read_text()
    head = script[script.index("declare -a OK") : script.index("\nskip()")]
    probe = (
        head
        + """
first_fails() { ( false ); ( true ); }
func_fails() { f() { false; echo after; true; }; f; }
fine() { ( true ); ( true ); }
stage first first_fails; stage func func_fails; stage fine fine
printf 'OK=%s|BAD=%s' "${OK[*]}" "${BAD[*]}"
"""
    )
    done = subprocess.run(["bash", "-c", probe], capture_output=True, text=True, timeout=30, check=False)
    out = done.stdout.rsplit("\n", 1)[-1]
    assert out == "OK=fine|BAD=first func", done.stdout + done.stderr
    assert "after" not in done.stdout  # the stage stops at its first failure


def test_ci_runs_actions_by_commit_and_the_docs_build_with_pinned_versions():
    import re

    files = [*(ROOT / ".github" / "workflows").glob("*.yml"), *(ROOT / ".github" / "actions").glob("*/action.yml")]
    for workflow in files:
        for line in workflow.read_text().splitlines():
            if line.lstrip().startswith("#") or "uses:" not in line:
                continue
            if re.search(r"uses:\s+\./\.github/actions/[\w-]+(\s|$)", line):
                continue  # this repository's own action, run from the same checkout: no tag to move
            # a tag can be moved to other code; a commit cannot
            assert re.search(r"@[0-9a-f]{40}  # v\d+\.\d+\.\d+", line), (workflow.name, line)
    for path in [".github/workflows/ci.yml", ".github/workflows/docs-site.yml", "scripts/ci-local.sh", "Makefile"]:
        text = (ROOT / path).read_text()
        assert "mkdocs-material" in text and "--with mkdocs-material " not in text, path
        assert "mkdocs==1.6.1" in text and "mkdocs-material==9.8.1" in text, path


@pytest.mark.parametrize("size", [16, 24, 32])
def test_every_aes_key_size_the_guides_allow_encrypts_checkpoints(monkeypatch, size):
    from agentcanvas.adapters.langchain.persistence import checkpoint_serde

    monkeypatch.setenv("LANGGRAPH_AES_KEY", "k" * size)
    serde = checkpoint_serde()
    kind, blob = serde.dumps_typed({"a": 1})
    assert "aes" in kind and serde.loads_typed((kind, blob)) == {"a": 1}
    for path in ["docs/user-guide/deploy.md", "docs/user-guide/operations.md",
                 "infra/.env.prod.example"]:  # fmt: skip
        assert "exactly 32" not in (ROOT / path).read_text(), path


@needs_helm
@pytest.mark.parametrize(
    "sets",
    [
        ("sandbox.enabled=false", "config.scriptExecution=subprocess"),
        ("sandbox.egress.enabled=false",),
        ("networkPolicy.enabled=false",),
        ("config.authMode=matura", "config.matura.url=https://matura.example.com"),
        ("migrations.enabled=false", "workspaces.persistence.enabled=false", "podDisruptionBudget.enabled=false"),
    ],
)
def test_the_chart_renders_in_each_variant(sets):
    docs = render(*sets)
    kinds = {d["kind"] for d in docs}
    assert {"Deployment", "Service"} <= kinds
    api = find(docs, "Deployment", "-api")
    assert api and env_of(api)["AGENTCANVAS_AUTH_MODE"] in ("oidc", "matura")
    if "networkPolicy.enabled=false" in sets:
        assert "NetworkPolicy" not in kinds
    if "sandbox.egress.enabled=false" in sets:
        assert not find(docs, "Deployment", "-egress") and "AGENTCANVAS_EGRESS_PROXY" not in env_of(api)


def test_the_guide_says_how_to_upgrade_and_scale_each_way_of_running():
    guide = (ROOT / "docs" / "user-guide" / "deploy.md").read_text()
    upgrades = guide.split("## Upgrades", 1)[1].split("\n## ", 1)[0]
    assert "docker compose -f infra/compose.prod.yml --env-file infra/.env.prod up -d --wait" in upgrades
    assert "every API replica at once" in upgrades and "helm upgrade" in upgrades
    assert "## Scaling" in guide and "API_REPLICAS" in guide.split("## Scaling", 1)[1]


def test_the_reference_schema_names_the_folder_the_migrations_are_in():
    import re

    for path in ["infra/schema.sql", "scripts/export_schema_sql.sh"]:
        (folder,) = re.findall(r"Alembic migrations \((apps/api/[\w/]+)\)", (ROOT / path).read_text())
        assert (ROOT / folder).is_dir() and any((ROOT / folder).glob("*.py")), (path, folder)


def test_the_audit_covers_every_dependency_tree_the_images_ship_and_the_scan_sees_them():
    """The audit read only uv.lock and the web app, and the scanned API image was built without FRAMEWORKS or Mastra,
    so the framework environments and the Mastra npm tree the Docker app ships were never checked by either gate."""
    audit = (ROOT / "scripts" / "audit-deps.sh").read_text()
    assert "apps/api/framework-locks/*.txt" in audit and "--require-hashes" in audit
    assert "adapters/mastra && npm audit --omit=dev --audit-level moderate" in audit
    assert "pnpm audit --prod --audit-level moderate" in audit  # fast-uri's moderate advisories passed at high
    assert "scripts/audit-deps.sh" in (ROOT / "scripts" / "ci-local.sh").read_text()
    assert "scripts/audit-deps.sh" in (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    images = re.sub(r"\\\n\s*", "", (ROOT / "scripts" / "ci-images.sh").read_text())  # one line per command
    build = next(line for line in images.splitlines() if "Dockerfile.api" in line and "docker build" in line)
    assert "--build-arg FRAMEWORKS=all" in build and "--build-arg WITH_MASTRA=true" in build


def test_the_web_image_installs_with_the_web_apps_pnpm_settings():
    """pnpm-workspace.yaml holds the web app's overrides (fast-uri past its advisories): an image that installed without
    it would fail the frozen install, or with a looser lock ship the vulnerable release."""
    copy = next(
        line for line in (ROOT / "infra" / "Dockerfile.web").read_text().splitlines() if "pnpm-lock.yaml" in line
    )
    assert "apps/web/pnpm-workspace.yaml" in copy
    settings = yaml.safe_load((ROOT / "apps" / "web" / "pnpm-workspace.yaml").read_text())
    assert settings["overrides"]["fast-uri@>=3.0.0 <3.1.9"] == "3.1.9"


def test_the_web_image_ci_and_developers_run_the_pnpm_package_json_names():
    """The web image took whatever pnpm 10.x was newest on the day of the build (`corepack prepare pnpm@10`), CI took
    `version: 10`, and nothing checked what was downloaded: the same commit could install differently a week later."""
    manager = json.loads((ROOT / "apps" / "web" / "package.json").read_text()).get("packageManager", "")
    assert re.fullmatch(r"pnpm@\d+\.\d+\.\d+\+sha512\.[0-9a-f]{128}", manager), manager
    web = (ROOT / "infra" / "Dockerfile.web").read_text()
    assert "corepack install" in web and "pnpm@" not in web and "PNPM_VERSION" not in web
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    setups = workflow.count("uses: pnpm/action-setup@")
    assert setups and "version: 10" not in workflow
    assert workflow.count("package_json_file: apps/web/package.json") == setups  # every job that sets pnpm up


def test_the_image_drops_the_pip_of_the_python_it_downloads_for_crewai():
    """uv's standalone CPython 3.13 (for CrewAI, which does not support 3.14) ships pip, and pip vendors msgpack,
    urllib3 and setuptools releases with known HIGH advisories that the image scan reports and that nothing upgrades.
    The image installs every package with uv, so that pip and ensurepip's bundled wheels are removed."""
    lines = (ROOT / "infra" / "Dockerfile.api").read_text().split("\nRUN ")
    (crewai,) = [step for step in lines if "UV_PYTHON_INSTALL_DIR=/app/.python" in step]
    assert "/app/.python/cpython-*/lib/python3.*/site-packages/pip" in crewai
    assert "/app/.python/cpython-*/lib/python3.*/ensurepip/_bundled" in crewai


def _stages(dockerfile: str) -> dict[str, str]:
    """Each named stage of a Dockerfile: its name and its instructions (comments dropped)."""
    out: dict[str, str] = {}
    for part in re.split(r"^FROM ", dockerfile, flags=re.M)[1:]:
        header, _, body = part.partition("\n")
        out[header.split(" AS ")[-1].strip()] = "\n".join(
            line for line in body.splitlines() if not line.lstrip().startswith("#")
        )
    return out


def test_a_code_change_does_not_reinstall_the_framework_environments():
    """`COPY . .` came before the seven framework steps, so any change to the API's code reinstalled every framework
    (several GB with FRAMEWORKS=all). They are built in a stage that sees only their locks, and the runtime stage puts
    them, the API's environment and the code in /app as separate layers, slowest-changing first."""
    stages = _stages((ROOT / "infra" / "Dockerfile.api").read_text())
    frameworks = re.sub(r"\s*\\\n\s*", " ", stages["frameworks"])  # one line per instruction
    assert re.findall(r"^(?:COPY|ADD) .*", frameworks, re.M) == ["COPY framework-locks/ framework-locks/"]
    assert frameworks.count("uv pip sync --require-hashes") == 7 and "uv pip sync" not in stages["build"]
    copies = re.findall(r"^COPY .*/app.*$", stages["runtime"], re.M)
    assert copies == [
        "COPY --from=frameworks --chown=app:app /app /app",
        "COPY --from=build --chown=app:app /app/.venv /app/.venv",
        "COPY --chown=app:app . /app",
    ]


def test_dependabot_leaves_the_framework_locks_to_their_script():
    """The weekly uv update for apps/api also rewrote the hashed requirement files in framework-locks/ (PR #92): it
    moved packages in place without the new ones they need (openai 3 without httpx2 for LlamaIndex) and past a hold
    (litellm 1.108 for Google ADK), so every ADK and LlamaIndex run in an image built from them failed. Those files
    come only from `scripts/framework_versions.py lock`, which resolves each framework's pins."""
    updates = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())["updates"]
    (api,) = [u for u in updates if u["package-ecosystem"] == "uv" and u["directory"] == "/apps/api"]
    assert "framework-locks/**" in api.get("exclude-paths", [])
    assert (ROOT / "apps" / "api" / "framework-locks").is_dir()


def test_dependency_updates_wait_for_a_new_release_to_age_before_taking_it():
    """A hijacked release is usually found and pulled within days. Without a cooldown, that week's Dependabot pull
    request could carry it, and local CI cannot know a release is malicious before an advisory exists. Security
    updates are not delayed by a cooldown."""
    updates = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())["updates"]
    late = [
        u["directory" if "directory" in u else "directories"]
        for u in updates
        if u.get("cooldown", {}).get("default-days", 0) < 7
    ]
    assert not late, f"no 7-day cooldown: {late}"
    # semver-major-days is accepted by the language ecosystems only: GitHub rejects the whole file when docker,
    # docker-compose or github-actions carry it
    no_major = {"docker", "docker-compose", "github-actions"}
    for u in updates:
        has_major = "semver-major-days" in u["cooldown"]
        assert has_major != (u["package-ecosystem"] in no_major), u["package-ecosystem"]
    pnpm = yaml.safe_load((ROOT / "apps" / "web" / "pnpm-workspace.yaml").read_text())
    assert pnpm.get("minimumReleaseAge", 0) >= 7 * 24 * 60  # minutes; resolving anew locally (pnpm add, pnpm update)


@needs_helm
def test_every_pod_runs_without_a_service_account_token_and_on_a_read_only_root():
    """The API, web and migrate pods mounted a Kubernetes API token and could write anywhere in the image, while
    compose prod ran the API read-only and the chart's sandbox and egress pods already had both: a code-execution
    bug in the API (it parses imports, PDFs and OCR input) could plant files in the image or call the cluster's API."""
    docs = render()
    pods = [(d["metadata"]["name"], d["spec"]["template"]["spec"]) for d in docs if d["kind"] in ("Deployment", "Job")]
    assert {name.rsplit("-", 1)[-1] for name, _ in pods} >= {"api", "web", "sandbox", "egress"}
    for name, spec in pods:
        assert spec.get("automountServiceAccountToken") is False, name
        assert spec["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}, name
        for c in spec["containers"]:
            security = c["securityContext"]
            assert security.get("readOnlyRootFilesystem") is True, f"{name}/{c['name']}"
            assert security["capabilities"]["drop"] == ["ALL"] and security["allowPrivilegeEscalation"] is False
    mounts = {m["mountPath"]: m["name"] for m in pod_spec(docs, "-api")["containers"][0]["volumeMounts"]}
    assert {"/tmp", "/home/app"} <= set(mounts)  # what compose prod gives it as tmpfs
    assert {"/tmp", "/etc/nginx/conf.d"} <= {
        m["mountPath"] for m in pod_spec(docs, "-web")["containers"][0]["volumeMounts"]
    }
    # no recursive chown of every workspace's git objects on each API pod start
    assert pod_spec(docs, "-api")["securityContext"]["fsGroupChangePolicy"] == "OnRootMismatch"
    off = render("api.readOnlyRootFilesystem=false")
    assert pod_spec(off, "-api")["containers"][0]["securityContext"]["readOnlyRootFilesystem"] is False


def test_the_web_bundle_ships_its_licence_notices_and_each_image_gets_an_sbom():
    """The minified bundle dropped every licence comment, so React, xyflow and CodeMirror (MIT) and elkjs (EPL-2.0)
    shipped without the notices their licences require, and no image had a bill of materials for a customer's review."""
    vite = (ROOT / "apps" / "web" / "vite.config.ts").read_text()
    assert 'license: { fileName: "third-party-licenses.txt" }' in vite
    images = (ROOT / "scripts" / "ci-images.sh").read_text()
    assert "/third-party-licenses.txt" in images  # probed on the running web image
    assert "--format cyclonedx" in images and ".cdx.json" in images
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "--format cyclonedx" in workflow and "/third-party-licenses.txt" in workflow


def test_the_gates_run_the_python_the_api_image_ships():
    """With no .python-version, `uv sync` and `uv run` (and so the suite, ruff and pyright, locally and in CI) used
    uv's default Python, 3.13, while the image runs 3.14: a change could pass every gate and fail only in the image."""
    image = re.search(r"^FROM python:(\d+\.\d+)-slim", (ROOT / "infra" / "Dockerfile.api").read_text(), re.M)
    pinned = ROOT / "apps" / "api" / ".python-version"
    assert image and pinned.is_file() and pinned.read_text().strip() == image.group(1)


def test_the_pooler_runbook_fits_the_driver_and_the_row_level_security_the_api_uses():
    """The runbook advised asyncpg settings (the API uses psycopg) and said transaction pooling just works, while
    PgBouncer refuses the startup option that lets background work see every organisation."""
    row = next(
        line
        for line in (ROOT / "docs" / "user-guide" / "operations.md").read_text().splitlines()
        if line.startswith("| DB connection exhaustion")
    )
    assert "asyncpg" not in row and "statement_cache_size" not in row
    for needed in ("max_prepared_statements", "ignore_startup_parameters = options", "agentcanvas.all_tenants"):
        assert needed in row, needed
    assert "AGENTCANVAS_PERSISTENCE_URL" in row  # its startup holds a session lock, which transaction pooling breaks


def test_the_documented_production_builds_include_every_framework_like_the_docker_app():
    """The Docker app builds with every framework; the production commands built without the arguments, so the image
    held only LangGraph and the OpenAI Agents SDK and CrewAI, ADK, Mastra... workflows failed at run time."""
    local = yaml.safe_load((ROOT / "infra" / "compose.local.yml").read_text())["services"]["api"]["build"]["args"]
    assert local["FRAMEWORKS"] == "${FRAMEWORKS:-all}" and local["WITH_MASTRA"] == "${WITH_MASTRA:-true}"
    for path in ["docs/user-guide/deploy.md", "infra/compose.prod.yml"]:
        builds = [
            line for line in (ROOT / path).read_text().splitlines() if "docker build -f infra/Dockerfile.api" in line
        ]
        assert builds, path
        for line in builds:
            assert "--build-arg FRAMEWORKS=all" in line and "--build-arg WITH_MASTRA=true" in line, (path, line)


def test_the_grace_period_covers_the_stream_wait_the_drain_and_the_work_after_it():
    """api/shutdown.py: the pod must not be killed before what the drain left is saved (scores, index, traces)."""
    from agentcanvas.api.shutdown import AFTER_DRAIN_S, PRESTOP_S, STREAM_WAIT_S
    from agentcanvas.settings import Settings

    dockerfile = (ROOT / "infra" / "Dockerfile.api").read_text()
    assert f'"--timeout-graceful-shutdown", "{STREAM_WAIT_S}"' in dockerfile
    template = (CHART / "templates" / "api.yaml").read_text()
    assert f'command: ["sleep", "{PRESTOP_S}"]' in template
    drain = Settings.model_fields["drain_grace_s"].default
    needed = PRESTOP_S + max(STREAM_WAIT_S, drain) + AFTER_DRAIN_S + 15  # room for a slow database or exporter
    values = yaml.safe_load((CHART / "values.yaml").read_text())
    assert values["api"]["terminationGracePeriodSeconds"] >= needed
    compose = yaml.safe_load((ROOT / "infra" / "compose.prod.yml").read_text())
    assert int(compose["services"]["api"]["stop_grace_period"].rstrip("s")) >= needed


def test_the_version_is_the_same_everywhere_and_the_image_carries_its_commit():
    """One release number: the package (pyproject.toml, what the API reports), the web app, the Helm chart's appVersion
    and the published API description. The API image records the commit it was built from (GIT_SHA build argument)."""
    import json
    import tomllib

    version = tomllib.loads((ROOT / "apps" / "api" / "pyproject.toml").read_text())["project"]["version"]
    web = json.loads((ROOT / "apps" / "web" / "package.json").read_text())["version"]
    chart = yaml.safe_load((ROOT / "infra" / "helm" / "agentcanvas" / "Chart.yaml").read_text())["appVersion"]
    spec = json.loads((ROOT / "packages" / "ir-schema" / "openapi.json").read_text())["info"]["version"]
    assert web == chart == spec == version
    for image in ("api", "web"):
        runtime = (ROOT / "infra" / f"Dockerfile.{image}").read_text().split("AS runtime", 1)[1]
        assert 'ARG GIT_SHA=""' in runtime and 'org.opencontainers.image.revision="${GIT_SHA}"' in runtime
        assert f'ARG VERSION="{version}"' in runtime and 'org.opencontainers.image.version="${VERSION}"' in runtime
    assert "AGENTCANVAS_GIT_SHA=${GIT_SHA}" in (ROOT / "infra" / "Dockerfile.api").read_text()  # GET /v1/version
    assert 'GIT_SHA="${GIT_SHA}" pnpm build' in (ROOT / "infra" / "Dockerfile.web").read_text()  # Settings > About


def test_the_migration_step_lets_a_rolled_back_api_start():
    """compose's `migrate` service and the Helm hook Job run `python -m agentcanvas.db.migrate`, which leaves a database
    a later release migrated alone: a bare `alembic upgrade head` fails there, and the API waits for this step."""
    migrate = " ".join(compose("compose.prod.yml")["services"]["migrate"]["command"])
    job = (ROOT / "infra" / "helm" / "agentcanvas" / "templates" / "migrate-job.yaml").read_text()
    for command in (migrate, job):
        assert "python -m agentcanvas.db.migrate && python -m agentcanvas.db.app_role" in command
        assert "alembic upgrade head" not in command


def test_the_web_app_imports_only_what_its_image_build_has():
    """The web image builds (tsc -b && vite build) from apps/web plus the few folders Dockerfile.web copies. A source
    or test file importing anything else (apps/api/agentcanvas/registry/nodes/*.json) passed every local check and
    broke `make docker-up`."""
    web = ROOT / "apps" / "web"
    docker = (ROOT / "infra" / "Dockerfile.web").read_text()
    copied = [ROOT / m for m in re.findall(r"^COPY (?:--\S+ )*(\S+?)/? \S+$", docker, re.M) if not m.startswith("--")]
    outside = []
    for f in (web / "src").rglob("*.ts*"):
        for spec in re.findall(r"""^\s*import\b[^"'\n]*["'](\.\.?/[^"']+)["']""", f.read_text(), re.M):
            target = (f.parent / spec).resolve()
            if not target.is_relative_to(web) and not any(target.is_relative_to(c) for c in copied):
                outside.append(f"{f.relative_to(ROOT)}: {spec}")
    assert not outside, f"not in the web image's build (copy it in Dockerfile.web or import a copied file): {outside}"


def test_entrypoint_scripts_that_set_template_variables_run_before_the_substitution():
    """nginx's entrypoint runs /docker-entrypoint.d/ in name order and fills the templates in
    20-envsubst-on-templates.sh. A script named after it (19-security-txt.envsh) set SECURITY_CONTACT too late:
    the variable stayed in the config and nginx refused to start ("unknown security_contact variable")."""
    docker = (ROOT / "infra" / "Dockerfile.web").read_text()
    template = (ROOT / "infra" / "nginx.conf").read_text()
    used = set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)\}", template))
    late = []
    for src, dest in re.findall(r"^COPY (?:--\S+ )*(\S+\.envsh) /docker-entrypoint\.d/(\S+)$", docker, re.M):
        sets = set(re.findall(r"^\s*export\s+([A-Z][A-Z0-9_]*)", (ROOT / src).read_text(), re.M))
        if sets & used and dest >= "20-envsubst-on-templates.sh":
            late.append(dest)
    assert not late, f"rename to sort before 20-envsubst-on-templates.sh: {late}"


@needs_helm
def test_the_api_can_run_as_a_service_account_with_a_cloud_identity():
    """AWS Bedrock and Vertex AI models (and a KMS master key) use the API pods' cloud identity: IRSA or GKE Workload
    Identity, which is an annotation on the service account the pods run as."""
    assert "serviceAccountName" not in pod_spec(render(), "-api") and not find(render(), "ServiceAccount", "-api")
    docs = render(
        "api.serviceAccount.create=true",
        "api.serviceAccount.annotations.iam\\.gke\\.io/gcp-service-account=runs@acme.iam.gserviceaccount.com",
    )
    account = find(docs, "ServiceAccount", "-api")
    assert account and account["automountServiceAccountToken"] is False
    assert account["metadata"]["annotations"] == {"iam.gke.io/gcp-service-account": "runs@acme.iam.gserviceaccount.com"}
    spec = pod_spec(docs, "-api")
    assert spec["serviceAccountName"] == account["metadata"]["name"] and spec["automountServiceAccountToken"] is False
    existing = render("api.serviceAccount.name=bedrock-caller")
    assert pod_spec(existing, "-api")["serviceAccountName"] == "bedrock-caller"
    assert not find(existing, "ServiceAccount", "-api")


def test_every_make_target_is_phony():
    makefile = (ROOT / "Makefile").read_text()
    targets = set(re.findall(r"^([a-z0-9][a-z0-9-]*):", makefile, re.M))
    phony = set(re.search(r"^\.PHONY:((?:.*\\\n)*.*)$", makefile, re.M)[1].replace("\\\n", " ").split())  # type: ignore[index]
    assert targets - phony == set() and phony - targets == set()
    assert {"docker-matura-logs", "backup", "restore", "docker-doctor"} <= targets


@pytest.mark.skipif(shutil.which("make") is None, reason="make is not installed")
@pytest.mark.parametrize(
    ("given", "local", "frameworks", "mastra"),
    [
        ({}, "", "all", "true"),
        ({}, 'FRAMEWORKS="crewai,agno"\n', "crewai,agno", "false"),  # infra/.env.local is respected
        ({"FRAMEWORKS": "mastra"}, "FRAMEWORKS=crewai\n", "mastra", "true"),  # the command line still wins
    ],
)
def test_make_docker_up_takes_the_frameworks_from_the_local_settings(tmp_path, given, local, frameworks, mastra):
    """`make docker-up` exported FRAMEWORKS=all, and the shell's environment wins over --env-file in compose, so a
    FRAMEWORKS in infra/.env.local was never used."""
    (tmp_path / "infra").mkdir()
    (tmp_path / "Makefile").write_text((ROOT / "Makefile").read_text())
    if local:
        (tmp_path / "infra" / ".env.local").write_text(f"WEB_PORT=7788\n{local}")
    env = {k: v for k, v in os.environ.items() if k not in ("FRAMEWORKS", "MAKEFLAGS", "MFLAGS")}
    args = ["make", "-s", "-n", "docker-up", *(f"{k}={v}" for k, v in given.items())]
    done = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert f'FRAMEWORKS="{frameworks}"' in done.stdout and f"WITH_MASTRA={mastra}" in done.stdout
    assert "port web 8080" in done.stdout  # the address it prints is the port Docker published


def api_upstream(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """The web image's start-up step that splits API_UPSTREAM for nginx's upstream block, and what it exports."""
    script = ROOT / "infra" / "web" / "18-api-upstream.envsh"
    names = "API_UPSTREAM_SCHEME API_UPSTREAM_SERVER API_UPSTREAM_PATH API_UPSTREAM_RESOLVE API_RESOLVER_DIRECTIVE"
    show = " ".join(f'"${n}"' for n in names.split())
    return subprocess.run(
        ["sh", "-c", f'. "{script}" && printf "%s|" {show}'],
        capture_output=True, text=True, timeout=10, check=False,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")} | env,
    )  # fmt: skip


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell")
@pytest.mark.parametrize(
    ("env", "exported"),
    [
        ({"API_UPSTREAM": "http://api:8000", "API_RESOLVER": "127.0.0.11"},
         "http|api:8000|| resolve|resolver 127.0.0.11 valid=10s ipv6=off;|"),
        ({"API_UPSTREAM": "http://api:8000", "API_RESOLVER": "off"}, "http|api:8000||||"),
        ({"API_UPSTREAM": "https://api.internal/prefix/", "API_RESOLVER": "off"}, "https|api.internal:443|/prefix|||"),
        ({"API_UPSTREAM": "http://[fd00::5]:8000", "API_RESOLVER": "off"}, "http|[fd00::5]:8000||||"),
        ({"API_UPSTREAM": "http://agentcanvas-api.default.svc:80", "API_RESOLVER": "off"},
         "http|agentcanvas-api.default.svc:80||||"),
    ],
)  # fmt: skip
def test_the_web_image_reaches_the_api_through_an_upstream_that_compose_re_resolves(env, exported):
    """nginx kept the API's address from its own start: an API container recreated on its own (a new image, a changed
    setting) got a new address, and every request answered 502 until the web container was restarted too. Under
    Docker's DNS the upstream is looked up again every 10 s; elsewhere (Kubernetes Services) once, as before."""
    done = api_upstream(env)
    assert done.returncode == 0, done.stderr
    assert done.stdout == exported
    template = (ROOT / "infra" / "nginx.conf").read_text()
    assert "${API_UPSTREAM}" not in template and template.count("${API_UPSTREAM_SCHEME}://agentcanvas_api") == 3
    assert "server ${API_UPSTREAM_SERVER}${API_UPSTREAM_RESOLVE};" in template and "zone agentcanvas_api" in template
    docker = (ROOT / "infra" / "Dockerfile.web").read_text()
    assert "infra/web/18-api-upstream.envsh /docker-entrypoint.d/18-api-upstream.envsh" in docker


@pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX shell")
@pytest.mark.parametrize("bad", ["api:8000", "ftp://api", "http://api;evil", "http://api:8000/a b", "http://"])
def test_an_api_upstream_that_is_not_an_address_stops_the_web_image(bad):
    done = api_upstream({"API_UPSTREAM": bad, "API_RESOLVER": "off"})
    assert done.returncode != 0 and "API_UPSTREAM" in done.stderr


def test_compose_waits_for_the_api_to_be_ready_not_only_alive():
    """The API image's health check is what Compose's `depends_on: service_healthy` and `up --wait` use."""
    dockerfile = (ROOT / "infra" / "Dockerfile.api").read_text()
    check = dockerfile.split("\nHEALTHCHECK ", 1)[1].split("\nCMD [", 1)[0]
    assert "http://127.0.0.1:8000/readyz" in check and "/healthz" not in check


def test_the_charts_alert_rules_are_the_ones_in_infra_observability():
    """The PrometheusRule renders files/alerts.yaml (a chart reads only its own files): a copy of the alerts."""
    assert (CHART / "files" / "alerts.yaml").read_text() == (
        ROOT / "infra" / "observability" / "alerts.yaml"
    ).read_text()


@needs_helm
def test_monitoring_autoscaling_and_backups_are_off_unless_asked_for():
    docs = render()
    for kind in ("ServiceMonitor", "PrometheusRule", "HorizontalPodAutoscaler", "CronJob"):
        assert not [d for d in docs if d["kind"] == kind], kind
    assert find(docs, "Deployment", "-api")["spec"]["replicas"] == 2  # type: ignore[index]


@needs_helm
def test_the_chart_can_scale_the_api_watch_it_with_the_operator_and_back_it_up():
    docs = render(
        "observability.serviceMonitor.enabled=true", "observability.serviceMonitor.labels.release=kps",
        "observability.prometheusRule.enabled=true", "api.autoscaling.enabled=true", "api.autoscaling.minReplicas=3",
        "api.autoscaling.activeRunsPerPod=4", "backup.enabled=true", "secrets.migrateExistingSecret=owner",
    )  # fmt: skip
    api_service = find(docs, "Service", "-api")
    monitor = find(docs, "ServiceMonitor", "-api")
    assert api_service and monitor and monitor["metadata"]["labels"]["release"] == "kps"
    assert monitor["spec"]["selector"]["matchLabels"].items() <= api_service["metadata"]["labels"].items()
    assert monitor["spec"]["endpoints"][0]["port"] == api_service["spec"]["ports"][0]["name"] == "http"
    rule = next(d for d in docs if d["kind"] == "PrometheusRule")
    assert rule["spec"] == yaml.safe_load((ROOT / "infra" / "observability" / "alerts.yaml").read_text())

    hpa = find(docs, "HorizontalPodAutoscaler", "-api")
    assert hpa and hpa["spec"]["minReplicas"] == 3 and hpa["spec"]["scaleTargetRef"]["name"].endswith("-api")
    assert [m["type"] for m in hpa["spec"]["metrics"]] == ["Resource", "Pods"]
    assert "replicas" not in find(docs, "Deployment", "-api")["spec"]  # type: ignore[index]  # the HPA sets it
    assert find(docs, "PodDisruptionBudget", "-api")  # three replicas at least: a budget, as with api.replicas

    job = find(docs, "CronJob", "-backup")
    assert job is not None
    pod = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    (dump,) = pod["initContainers"]
    (container,) = pod["containers"]
    for c in (dump, container):  # the owner dumps every table
        assert [s["secretRef"]["name"] for s in c["envFrom"]][-1] == "owner"
    assert {m["mountPath"]: m.get("readOnly", False) for m in container["volumeMounts"]}["/data/workspaces"] is True
    script = dump["command"][2]
    assert "pg_dump --format=custom --enable-row-security" in script and "/work/db.dump" in script
    done = subprocess.run(["sh", "-n", "-c", script], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    # the API image adds the workspaces and the manifest (sha256, key ids) and keeps backup.keep (OPS-6)
    assert container["command"] == ["python", "-m", "agentcanvas.ops.backup", "--dump", "/work/db.dump"]
    env = {e["name"]: e.get("value") for e in container["env"]}
    assert env["AGENTCANVAS_BACKUP_TARGET"] == "fs" and env["AGENTCANVAS_BACKUP_DIR"] == "/backups"
    assert find(docs, "PersistentVolumeClaim", "-backups")


def test_the_web_server_passes_on_the_host_with_its_port():
    """`$host` has no port: on http://localhost:7777 the Live page, webhooks and agent cards named http://localhost."""
    template = (ROOT / "infra" / "nginx.conf").read_text()
    assert set(re.findall(r"proxy_set_header Host (\S+);", template)) == {"$public_host"}
    [body] = re.findall(r"map \$http_host \$public_host \{(.*?)\}", template, flags=re.S)
    assert re.findall(r"^\s*(\S+)\s+(\S+);$", body, flags=re.M) == [('""', "$host"), ("default", "$http_host")]
