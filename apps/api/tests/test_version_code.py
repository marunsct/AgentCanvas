"""A saved version runs the workspace code it was made with (`workspace/versions.py`), wherever it runs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import update
from test_publish import P, bearer, make_greeter

from agentcanvas.db.models import WorkflowVersion


async def ok(r: Any, status: int = 200) -> Any:
    got = await r if hasattr(r, "__await__") else r
    assert got.status_code == status, got.text
    return got.json()


def code(answer: str) -> dict:
    return {"content": f"def run(state):\n    return {{'out': '{answer}'}}\n"}


async def save(api, answer: str, path: str = "scripts/say.py") -> None:
    await ok(api.put(f"{P}/files/{path}", json=code(answer)))


async def speaker(api, answer: str = "one") -> str:
    """A workflow whose only step runs `scripts/say.py`."""
    await save(api, answer)
    wf = await make_greeter(api)
    doc = await ok(api.get(f"/v1/workflows/{wf}"))
    step = {"id": doc["ir"]["nodes"][0]["id"], "type": "core.script", "name": "say",
            "config": {"import_path": "scripts.say:run"}}  # fmt: skip
    ir = {**doc["ir"], "nodes": [step]}
    await ok(api.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(doc["version"])}))
    return wf


async def publish(api, wf: str, environment: str = "prod") -> dict:
    return await ok(api.post(f"/v1/workflows/{wf}/publish", json={"environment": environment}))


async def answer(api, published: dict, key: str | None = None) -> str:
    url = f"/v1/deployments/{published['deployment']['id']}/runs/wait"
    r = await ok(api.post(url, json={"input": {"who": "Ada"}}, headers=bearer(key or published["api_key"])))
    return r["output"]["out"]


async def unpin(app, wf: str) -> None:
    """The workflow's versions as a server upgraded from before code was pinned has them."""
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(WorkflowVersion).where(WorkflowVersion.workflow_id == wf).values(code_pinned=False))
        await s.commit()


async def test_publishing_again_pins_a_version_from_before(app, api_client):
    wf = await speaker(api_client)
    first = await publish(api_client, wf)
    again = await publish(api_client, wf)
    assert again["deployment"]["semver"] == first["deployment"]["semver"] == "1.0.0"  # nothing changed
    await unpin(app, wf)
    now = await publish(api_client, wf)
    assert now["deployment"]["semver"] == "1.1.0"
    versions = await ok(api_client.get(f"/v1/workflows/{wf}/versions"))
    assert [(v["semver"], v["code_pinned"]) for v in versions] == [("1.1.0", True), ("1.0.0", False)]
    assert versions[0]["workspace_commit"] == versions[1]["workspace_commit"]


async def test_a_version_keeps_files_changed_outside_the_editor(app, api_client):
    wf = await speaker(api_client)
    one = await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    root = Path(app.state.settings.workspaces_dir) / "prj_default"
    (root / "scripts/say.py").write_text(code("by hand")["content"])
    two = await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    assert two["workspace_commit"] != one["workspace_commit"] and two["code_pinned"]
    saved = await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 409)  # it is in the history now
    assert "nothing changed" in saved["detail"]
