"""Release-review fixes in the deployment files (OPS-4, 6, 7, 9, 11, 12, 14): compose prod's web service, the Helm
chart's migrate Job and isolation notes, and the operator docs agreeing with the files. Static checks only."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any

import pytest
import yaml

from tests.test_deploy_files import ROOT, find, needs_helm, render

INFRA = ROOT / "infra"
CHART = INFRA / "helm" / "agentcanvas"
DEPLOY_MD = (ROOT / "docs" / "user-guide" / "deploy.md").read_text()
OPERATIONS_MD = (ROOT / "docs" / "user-guide" / "operations.md").read_text()
ENV_EXAMPLE = (INFRA / ".env.prod.example").read_text()


def prod() -> dict[str, Any]:
    return yaml.safe_load((INFRA / "compose.prod.yml").read_text())["services"]


def test_web_trusts_the_front_gateway_and_can_set_security_txt():
    """OPS-4: the proxy on the host reaches nginx from the `front` gateway; without TRUSTED_PROXIES every client
    shared one rate-limit bucket and no HSTS was sent."""
    env = prod()["web"]["environment"]
    assert env["TRUSTED_PROXIES"] == "${TRUSTED_PROXIES:-10.250.251.1/32}"
    assert env["SECURITY_CONTACT"].startswith("${SECURITY_CONTACT:-")
    assert env["SECURITY_POLICY"].startswith("${SECURITY_POLICY:-")
    assert "10.250.251.1" in DEPLOY_MD and "TRUSTED_PROXIES" in ENV_EXAMPLE and "10.250.251.1" in ENV_EXAMPLE


def test_web_and_postgres_are_locked_down():
    """OPS-12."""
    web, pg = prod()["web"], prod()["postgres"]
    assert web["read_only"] is True and web["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in web["security_opt"] and web["mem_limit"]
    assert {t.split(":")[0] for t in web["tmpfs"]} == {"/tmp", "/etc/nginx/conf.d"}
    assert all("uid=101" in t for t in web["tmpfs"])  # nginx-unprivileged runs as 101
    assert "no-new-privileges:true" in pg["security_opt"] and pg["mem_limit"]


def test_images_are_tagged_for_rollback():
    """OPS-9: the compose instructions build a tag, and the example shows API_IMAGE / WEB_IMAGE with it."""
    assert "-t agentcanvas-api:$TAG" in DEPLOY_MD and "-t agentcanvas-web:$TAG" in DEPLOY_MD
    assert not re.search(r"-t agentcanvas-(api|web)( |$)", DEPLOY_MD, re.M)
    assert re.search(r"^API_IMAGE=(\S+/)?agentcanvas-api:(?!latest)\S+$", ENV_EXAMPLE, re.M)  # GHCR or yours
    assert re.search(r"^WEB_IMAGE=(\S+/)?agentcanvas-web:(?!latest)\S+$", ENV_EXAMPLE, re.M)  # GHCR or yours


def test_the_example_env_names_the_public_url():
    """OPS-14: production deployment OAuth needs AGENTCANVAS_PUBLIC_URL."""
    assert re.search(r"^AGENTCANVAS_PUBLIC_URL=", ENV_EXAMPLE, re.M)


def test_docs_match_the_files():
    """OPS-14: the base image is python 3.14, and CI builds every framework."""
    assert "python:3.12-slim" not in (INFRA / "Dockerfile.api").read_text()
    assert "python:3.12-slim" not in OPERATIONS_MD
    assert "used by CI" not in OPERATIONS_MD
    assert "FROM python:3.14-slim" in (INFRA / "Dockerfile.api").read_text()


@needs_helm
def test_the_migrate_job_deadline_and_retries_are_values():
    """OPS-11."""
    job = find(render(), "Job", "-migrate-1")
    assert job and job["spec"]["activeDeadlineSeconds"] == 600 and job["spec"]["backoffLimit"] == 2
    job = find(render("migrations.activeDeadlineSeconds=1800", "migrations.backoffLimit=0"), "Job", "-migrate-1")
    assert job and job["spec"]["activeDeadlineSeconds"] == 1800 and job["spec"]["backoffLimit"] == 0
    assert "--timeout 15m" in DEPLOY_MD


@needs_helm
def test_only_the_migrate_job_mounts_the_owner_secret():
    """OPS-7: secrets.migrateExistingSecret keeps MIGRATE_DATABASE_URL away from the API pods."""

    def secrets(docs: list[dict[str, Any]], kind: str, suffix: str) -> list[str]:
        doc = find(docs, kind, suffix)
        assert doc
        container = doc["spec"]["template"]["spec"]["containers"][0]
        return [e["secretRef"]["name"] for e in container["envFrom"]]

    assert secrets(render(), "Job", "-migrate-1") == ["agentcanvas-secrets"]  # today's behaviour
    docs = render("secrets.migrateExistingSecret=agentcanvas-owner")
    assert secrets(docs, "Job", "-migrate-1") == ["agentcanvas-secrets", "agentcanvas-owner"]
    assert secrets(docs, "Deployment", "-api") == ["agentcanvas-secrets"]
    assert "migrateExistingSecret" in DEPLOY_MD


def test_the_chart_says_networkpolicy_needs_an_enforcing_cni():
    """OPS-6."""
    values = (CHART / "values.yaml").read_text()
    notes = (CHART / "templates" / "NOTES.txt").read_text()
    for text in (values, notes, DEPLOY_MD):
        assert "NetworkPolicy" in text and "kubectl exec" in text


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker is not installed")
def test_the_matura_compose_file_is_valid():
    """OPS-14: compose.matura.yml goes on top of compose.local.yml."""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "/tmp"), "MATURA_APP_SECRET": "s"}
    done = subprocess.run(
        ["docker", "compose", "-f", str(INFRA / "compose.local.yml"), "-f", str(INFRA / "compose.matura.yml"),
         "config", "-q"], env=env, capture_output=True, text=True, timeout=60, check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr
