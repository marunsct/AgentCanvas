import json
import os
import pathlib
import shutil
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from worker_db import recreate, worker_url

from agentcanvas.db import held
from agentcanvas.db.session import async_url, run_alembic
from agentcanvas.ir.models import Workflow
from agentcanvas.settings import Settings

held.STRICT = True  # code that starts a run while its session has unsaved changes or a lock fails (db/held.py)
ROOT = pathlib.Path(__file__).parents[1]
SHARED_DATABASE_URL = os.getenv("TEST_DATABASE_URL")  # set in CI to run against Postgres
WORKER = os.getenv("PYTEST_XDIST_WORKER")  # gw0, gw1, … under `pytest -n`
TEST_DATABASE_URL = worker_url(SHARED_DATABASE_URL, WORKER) if SHARED_DATABASE_URL else None
if TEST_DATABASE_URL and TEST_DATABASE_URL != SHARED_DATABASE_URL:
    os.environ["TEST_DATABASE_URL"] = TEST_DATABASE_URL  # before any test module reads it (worker_db.py)
TABLES = [
    "matura_inbox",
    "matura_sync_cursor",
    "matura_app_role",
    "matura_role_grant",
    "matura_membership",
    "matura_user",
    "matura_workspace",
    "matura_tenant",
    "rate_window",
    "saml_replay",
    "release_gate",
    "experiment_result",
    "experiment",
    "evaluator",
    "dataset_version",
    "dataset",
    "test_case",
    "event_dedup",
    "event_log",
    "audit_outbox",
    "audit_anchor",
    "audit_checkpoint",
    "audit_log",
    "interrupt_task",
    "a2a_reply",
    "answer_cache",
    "run",
    "thread",
    "trigger",
    "deployment",
    "workflow_version",
    "workflow",
    "secret",
    "connection",
    "project",
    "membership",
    "app_user",
    "organization",
]
RUNTIME_TABLES = [
    "event_dedup",
    "event_log",
    "checkpoints",
    "checkpoint_writes",
    "checkpoint_blobs",
    "store",
]  # LangGraph persistence data


# Postgres: the API connects as this ordinary role (no superuser, no BYPASSRLS) instead of the owner, so row-level
# security applies to every test as it does in production (SEC-1), e.g. TEST_DATABASE_ROLE=agentcanvas_test_app.
# The owner (TEST_DATABASE_URL) still migrates the database and empties it between tests.
APP_ROLE = os.getenv("TEST_DATABASE_ROLE") if SHARED_DATABASE_URL else None
_ROLE_READY: set[str] = set()


async def _ordinary_role(owner_url: str) -> str:
    """The database URL of APP_ROLE, made (once per database) after migrating as the owner."""
    import asyncio

    from sqlalchemy.engine import make_url

    from agentcanvas.db.app_role import ensure
    from agentcanvas.db.session import run_alembic

    assert APP_ROLE
    if owner_url not in _ROLE_READY:
        await asyncio.to_thread(run_alembic, async_url(owner_url), "upgrade", "head")
        await asyncio.to_thread(ensure, owner_url, APP_ROLE, APP_ROLE)
        _ROLE_READY.add(owner_url)
    return make_url(owner_url).set(username=APP_ROLE, password=APP_ROLE).render_as_string(hide_password=False)


def pytest_configure(config):
    if SHARED_DATABASE_URL and TEST_DATABASE_URL and TEST_DATABASE_URL != SHARED_DATABASE_URL:
        recreate(SHARED_DATABASE_URL, TEST_DATABASE_URL)


@pytest.fixture(autouse=True)
def no_server_cloud_identity(monkeypatch):
    """The machine running the tests may have an AWS profile or run on a cloud VM: the model menus and the editor
    would offer Bedrock and Vertex AI models as if the server had a cloud identity. Tests that need one say so."""
    monkeypatch.setattr("agentcanvas.cloudmodels.server_identity", lambda *a, **k: False)


@pytest.fixture(autouse=True)
def a_slow_machine_stops_no_step(monkeypatch):
    """A condition and a template stop after 1 s of clock time: a CI machine that stands still for that long made runs
    fail in tests about something else. The tests of the limits set their own."""
    monkeypatch.setattr("agentcanvas.expr.CEL_SECONDS", 30.0)
    monkeypatch.setattr("agentcanvas.expr.RENDER_SECONDS", 30.0)


@pytest.fixture(autouse=True)
def no_real_mcp_registry(monkeypatch):
    """The registry browser's default address is the public MCP registry: no test may reach it (or any server it
    would probe). Tests that browse give a fake one (tests/test_mcp_registry.py)."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"tests do not reach {request.url.host}", request=request)

    monkeypatch.setattr(
        "agentcanvas.services.mcp_registry.client_factory",
        lambda public_only=False: httpx.AsyncClient(transport=httpx.MockTransport(refuse)),
    )
    from agentcanvas.services import mcp_registry

    mcp_registry.forget()


@pytest.fixture(autouse=True)
def no_real_gallery(monkeypatch):
    """No test reaches a public gallery index or its packs; tests that browse one give a fake (tests/test_packs.py)."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"tests do not reach {request.url.host}", request=request)

    monkeypatch.setattr(
        "agentcanvas.services.packs.client_factory",
        lambda public_only=False: httpx.AsyncClient(transport=httpx.MockTransport(refuse)),
    )
    from agentcanvas.services import packs

    packs.forget()


@pytest.fixture
def triage() -> Workflow:
    return Workflow.model_validate(json.loads((ROOT / "examples/support_triage.ir.json").read_text()))


async def _truncate(url: str) -> None:
    engine = create_async_engine(async_url(url))
    async with engine.begin() as conn:
        # only tables that exist: the database may still be at an older revision (the app migrates it)
        present = [t for t in TABLES if (await conn.execute(text(f"SELECT to_regclass('public.{t}')"))).scalar()]
        if present:
            await conn.execute(text(f"TRUNCATE {', '.join(present)} CASCADE"))
        for table in RUNTIME_TABLES:  # thread ids repeat across tests: stale checkpoints would leak in
            if (await conn.execute(text(f"SELECT to_regclass('public.{table}')"))).scalar():
                await conn.execute(text(f"TRUNCATE {table} CASCADE"))  # `store` has vectors referencing it
    await engine.dispose()


@pytest.fixture(scope="session")
def migrated_sqlite(tmp_path_factory) -> pathlib.Path | None:
    """An empty SQLite database at the newest migration, made once per test process and copied for each test: the
    migrations are most of what starting a server costs. (Migrating itself: test_startup_migrations.py and CI.)"""
    if TEST_DATABASE_URL:
        return None
    path = tmp_path_factory.mktemp("migrated") / "test.db"
    run_alembic(f"sqlite+aiosqlite:///{path}", "upgrade", "head")
    assert not path.with_name("test.db-wal").exists()  # all of it is in the one file
    return path


@pytest.fixture
async def settings(tmp_path, migrated_sqlite) -> Settings:
    extra: dict[str, Any] = {}
    if TEST_DATABASE_URL:
        await _truncate(TEST_DATABASE_URL)
        url = TEST_DATABASE_URL
        if APP_ROLE:
            url, extra = await _ordinary_role(TEST_DATABASE_URL), {"auto_migrate": False}
    else:
        assert migrated_sqlite is not None
        shutil.copyfile(migrated_sqlite, tmp_path / "test.db")
        url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    # no runs-at-once limit (the server's default is 50): the suites start runs freely, and a test that stops a
    # server's queue (a drain) and plays the next server with the same app would wait for it; test_run_queue.py
    # covers limits
    return Settings(
        env="test",
        database_url=url,
        workspaces_dir=str(tmp_path / "workspaces"),
        version_code_dir=str(tmp_path / "versions"),
        max_concurrent_runs=0,
        **extra,
    )


@pytest.fixture
async def app(settings):
    from agentcanvas.api.main import create_app

    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def api_client(app) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
