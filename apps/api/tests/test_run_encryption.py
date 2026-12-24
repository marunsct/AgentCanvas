"""SEC-8: run content encrypted at rest with each organisation's data key."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from test_publish import bearer
from test_share import publish

SECRET = "Ada-Lovelace-7731"


@pytest.fixture
async def settings(settings):
    return settings.model_copy(update={"encrypt_run_content": True})


async def raw(app, sql: str) -> str:
    async with app.state.db.engine.connect() as c:
        return " ".join(str(v) for row in (await c.execute(text(sql))).all() for v in row)


async def test_a_deployment_run_is_stored_encrypted_and_reads_back(app, api_client):
    _, dep, key = await publish(api_client)
    r = await api_client.post(f"/v1/deployments/{dep}/runs/wait", json={"input": {"who": SECRET}}, headers=bearer(key))
    assert r.status_code == 200, r.text
    assert SECRET in r.text
    stored = await raw(app, "SELECT context, recording, events, output, interrupts, pending FROM run")
    assert SECRET not in stored and "$enc" in stored
    assert SECRET not in await raw(app, "SELECT title FROM thread")
