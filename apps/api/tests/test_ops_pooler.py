"""The chart's connection pooler (`pooler.enabled`, agentcanvas/ops/pooler.py): the settings PgBouncer gets, who goes
through it and who does not, and row-level security through a real one in transaction mode, where a few connections to
Postgres serve every organisation in turn (needs TEST_DATABASE_URL and `pgbouncer` on the PATH)."""

from __future__ import annotations

import asyncio
import configparser
import os
import shutil
import socket
import subprocess
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from test_helm_render import CHART, docs_of, template
from test_matura import ACME, ANA, BEN, GLOBEX, as_user
from test_matura_rls import _client, _forget_default, _grant, _seed
from test_matura_rls import settings as settings  # Matura sign-in: requests narrowed to an organisation

from agentcanvas.api.main import create_app
from agentcanvas.db.models import Project
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.ops import pooler

URL = os.getenv("TEST_DATABASE_URL") or ""
ROLE = "agentcanvas_pooler_app"


def ini(text_: str) -> configparser.ConfigParser:
    parsed = configparser.ConfigParser(interpolation=None)
    parsed.read_string(text_)
    return parsed


def test_the_settings_keep_what_the_api_needs_of_a_pooler():
    made = pooler.files("postgresql://app:p%40ss%22w%2Frd@db.internal:5433/ac?sslmode=require", pool_size=20)
    got = ini(made["pgbouncer.ini"])
    main = got["pgbouncer"]
    assert main["pool_mode"] == "transaction" and int(main["max_prepared_statements"]) > 0
    assert "options" in main["ignore_startup_parameters"].split(",")
    assert main["server_tls_sslmode"] == "require" and main["default_pool_size"] == "20"
    assert got["databases"]["*"] == (
        "host='db.internal' port=5433 dbname='ac' connect_query='SET agentcanvas.all_tenants = on'"
    )
    assert made["userlist.txt"] == '"app" "p@ss""w/rd"\n' and "p@ss" not in made["pgbouncer.ini"]


@pytest.mark.parametrize(
    "url",
    ["", "sqlite:///x.db", "postgresql://app@db/ac", "postgresql://app:pw@db/", "postgresql://app:pw@db/ac?sslmode=on",
     "postgresql://app:pw@db/a%0Apool_mode = session"],
)  # fmt: skip
def test_an_address_it_cannot_serve_is_refused_without_the_password(url, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", url)
    assert pooler.main([str(tmp_path)]) == 1 and list(tmp_path.iterdir()) == []
    err = capsys.readouterr().err
    assert "DATABASE_URL" in err or "sslmode" in err
    assert ":pw@" not in err


def test_a_url_that_checks_the_servers_certificate_gets_the_authorities_to_check_it_with(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://app:pw@db/ac?sslmode=verify-full")
    assert pooler.main([str(tmp_path)]) == 0
    main = ini((tmp_path / "pgbouncer.ini").read_text())["pgbouncer"]
    assert main["server_tls_sslmode"] == "verify-full" and "CERTIFICATE" in Path(main["server_tls_ca_file"]).read_text()
    assert (tmp_path / "userlist.txt").stat().st_mode & 0o077 == 0  # the password is for its owner only
    assert pooler.main([str(tmp_path)]) == 0  # a container that starts again writes them again


@pytest.mark.skipif(shutil.which("helm") is None, reason="needs helm")
def test_the_chart_sends_the_servers_through_the_pooler_and_the_run_store_and_jobs_past_it():
    def env_of(doc, container=0):
        env = doc["spec"]["template"]["spec"]["containers"][container].get("env", [])
        return {e["name"]: (e.get("valueFrom") or {}).get("secretKeyRef", {}).get("key") for e in env}

    plain = docs_of(CHART / "ci" / "test-values.yaml")
    assert not [d for d in plain if d["metadata"]["name"].endswith("-pooler")]  # off by default
    assert all("DATABASE_URL" not in env_of(d) for d in plain if d["kind"] == "Deployment")

    docs = docs_of(CHART / "ci" / "test-values.yaml", CHART / "ci" / "pooler-values.yaml")
    by = {(d["kind"], d["metadata"]["name"].removeprefix("agentcanvas-")): d for d in docs}
    for tier in ("api", "worker"):
        env = env_of(by["Deployment", tier])
        assert env["DATABASE_URL"] == "POOLED_DATABASE_URL" and env["AGENTCANVAS_PERSISTENCE_URL"] == "DATABASE_URL"
    for (kind, name), doc in by.items():
        if kind == "Job":
            assert "POOLED_DATABASE_URL" not in env_of(doc).values(), name  # migrations: Postgres itself
    pod = by["Deployment", "pooler"]["spec"]["template"]["spec"]
    assert pod["volumes"][0]["emptyDir"]["medium"] == "Memory"  # the settings hold the password
    assert pod["initContainers"][0]["command"][:3] == ["python", "-m", "agentcanvas.ops.pooler"]
    port = by["Service", "pooler"]["spec"]["ports"][0]["port"]
    assert port == pod["containers"][0]["ports"][0]["containerPort"] == pooler.PORT
    allowed = by["NetworkPolicy", "pooler"]["spec"]["ingress"][0]["from"]
    who = {p["podSelector"]["matchLabels"]["app.kubernetes.io/component"] for p in allowed}
    assert who == {"api", "worker"} and ("PodDisruptionBudget", "pooler") in by


@pytest.mark.skipif(shutil.which("helm") is None, reason="needs helm")
def test_a_run_store_of_its_own_is_not_hidden_by_the_pooler():
    files = (CHART / "ci" / "test-values.yaml", CHART / "ci" / "pooler-values.yaml")
    refused = template(*files, sets=("config.extraEnv.AGENTCANVAS_PERSISTENCE_URL=postgresql://x",))
    assert refused.returncode != 0 and "pooler.runStoreKey" in refused.stderr


@contextmanager
def pgbouncer(folder: Path, url: str, pool_size: int):
    pooler.write(folder, url, pool_size=pool_size, max_clients=500)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    conf = folder / "pgbouncer.ini"
    conf.write_text(conf.read_text().replace(f"listen_port = {pooler.PORT}", f"listen_port = {port}"))
    with (folder / "log").open("w") as log:
        process = subprocess.Popen(["pgbouncer", str(conf)], stdout=log, stderr=log)
    try:
        yield make_url(url).set(host="127.0.0.1", port=port, query={}), process, folder / "log"
    finally:
        process.kill()
        process.wait()


@pytest.mark.skipif(not URL.startswith("postgres"), reason="row-level security needs Postgres")
@pytest.mark.skipif(shutil.which("pgbouncer") is None, reason="needs pgbouncer")
async def test_no_organisation_sees_anothers_rows_through_two_shared_connections(app, monkeypatch, tmp_path):
    """Requests of two organisations and background work at once, over two connections to Postgres, with list queries
    that forgot their organisation filter: each sees its own rows, because its setting lasts for its transaction."""
    async with await _client(app) as client:
        await _seed(client)
    owner = create_async_engine(app.state.db.url)
    async with owner.begin() as conn:
        await _grant(conn, ROLE, login=True)  # as a managed Postgres makes it: without all_tenants of its own
    await _forget_default(ROLE)
    direct = make_url(URL).set(drivername="postgresql", username=ROLE, password=ROLE)

    async def unfiltered(self, org_id, workspace_id=None):
        return list((await self.s.scalars(select(Project).order_by(Project.name))).all())

    folder = tmp_path / "pgbouncer"
    folder.mkdir()
    with pgbouncer(folder, direct.render_as_string(hide_password=False), pool_size=2) as (pooled, _, log):
        for _ in range(100):
            if "process up" in log.read_text():
                break
            await asyncio.sleep(0.05)
        restricted = create_app(
            app.state.settings.model_copy(
                update={
                    "database_url": pooled.render_as_string(hide_password=False), "auto_migrate": False,
                    "seed_dev_data": False, "persistence_url": "memory", "workspaces_dir": str(tmp_path / "ws"),
                }
            )
        )  # fmt: skip
        async with restricted.router.lifespan_context(restricted):
            monkeypatch.setattr(ProjectRepo, "list", unfiltered)
            both = {"Acme bots", "Globex bots"}

            async def request(client, org, user, mine):
                r = await client.get("/v1/projects", headers=as_user(user, org, "viewer"))
                assert r.status_code == 200 and [p["name"] for p in r.json()] == [mine], r.text

            async def background():
                async with restricted.state.db.sessionmaker() as s:
                    assert both <= {p.name for p in await unfiltered(ProjectRepo(s), None)}

            async with await _client(restricted) as client:
                await asyncio.gather(*(
                    work
                    for _ in range(40)
                    for work in (request(client, ACME, ANA, "Acme bots"), background(),
                                 request(client, GLOBEX, BEN, "Globex bots"))
                ))  # fmt: skip
            async with owner.connect() as conn:
                q = text("SELECT count(*) FROM pg_stat_activity WHERE usename = :r")
                assert (await conn.execute(q, {"r": ROLE})).scalar_one() <= 2
    await owner.dispose()
