"""What a caller outside the organisation reads when it stops a run (agentcanvas/outside.py): never the admin's
reason, a policy's or a safety rule's name, a cap's amount or a server setting; the organisation's members do."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select, update
from test_form_trigger import _form
from test_protocols import rpc
from test_publish import bearer, make_greeter
from test_runs_v1 import events
from test_triggers import signed

from agentcanvas import outside
from agentcanvas.db.models import Organization, Run, WorkflowVersion
from agentcanvas.errors import SpendingCapReached

WHO = "ada@example.com"
SECRET = "Zanzibar"  # in every reason and name below: what must not leave
INSIDE = re.compile(rf"{SECRET}|AGENTCANVAS_|organisation's polic|\d USD|usr_dev|admin|Settings >", re.I)


async def entrances(api: Any) -> dict[str, Callable[[], Awaitable[Any]]]:
    """Every public way to start a run of one published greeter."""
    wf = await make_greeter(api)
    pub = (await api.post(f"/v1/workflows/{wf}/publish", json={})).json()
    dep, auth = f"/v1/deployments/{pub['deployment']['id']}", bearer(pub["api_key"])
    share = (await api.put(f"{dep}/share", json={"enabled": True})).json()["token"]
    form = (await _form(api, wf, fields=["who"]))["secret"]
    hook = (await api.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook"})).json()
    body = json.dumps({"who": WHO}).encode()
    data = {"message": {"role": "user", "messageId": "m1", "parts": [{"kind": "data", "data": {"who": WHO}}]}}
    chat = {"threadId": "th-outside", "runId": "r1", "messages": [{"id": "u1", "role": "user", "content": WHO}]}
    tool = {"name": "greeter", "arguments": {"who": WHO}}
    said = {"message": WHO, "visitor": "visitor-ada-0123456789"}
    return {
        "share": lambda: api.post(f"/v1/share/{share}/runs/stream", json=said),
        "form": lambda: api.post(f"/v1/forms/{form}", json={"values": {"who": WHO}}),
        "webhook": lambda: api.post(hook["url"], content=body, headers=signed(hook["secret"], body)),
        "wait": lambda: api.post(f"{dep}/runs/wait", json={"input": {"who": WHO}}, headers=auth),
        "stream": lambda: api.post(f"{dep}/runs/stream", json={"input": {"who": WHO}}, headers=auth),
        "start": lambda: api.post(f"{dep}/runs", json={"input": {"who": WHO}}, headers=auth),
        "ag-ui": lambda: api.post(f"{dep}/ag-ui", json=chat, headers=auth),
        "mcp": lambda: api.post(f"{dep}/mcp", json=rpc("tools/call", tool), headers=auth),
        "a2a": lambda: api.post(f"{dep}/a2a", json=rpc("message/send", data), headers=auth),
        "editor": lambda: api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": WHO}}),
    }


async def _hold(app: Any, api: Any) -> None:
    await api.post("/v1/org/runs/stop", json={"reason": f"{SECRET} leaks data", "hold": True})


async def _policy(app: Any, api: Any) -> None:
    body = {"name": SECRET, "scope": "workflow", "require": "false", "description": "greeters are retired"}
    assert (await api.post("/v1/org/policies", json=body)).status_code == 201


async def _guard(app: Any, api: Any, stage: str = "input") -> None:
    body = {"name": SECRET, "provider": "pii", "settings": {"types": ["email"]}, "stage": stage, "action": "block"}
    assert (await api.post("/v1/org/guards", json=body)).status_code == 201


async def _cap(app: Any, api: Any) -> None:
    async def reached(*_: Any, **__: Any) -> list[dict[str, Any]]:
        raise SpendingCapReached(
            f"project '{SECRET}' reached its day spending cap (5 of 4 USD): new runs start again tomorrow, or once an "
            "admin raises the cap in Settings > Spending", retry_after=60, scope="project", period="day",
        )  # fmt: skip

    app.state.runner.start_checks = [reached]


@pytest.mark.parametrize("stop", [_hold, _policy, _guard, _cap])
async def test_no_public_entrance_gives_the_reason_away(app, api_client, stop):
    ways = await entrances(api_client)
    await stop(app, api_client)
    for name, call in ways.items():
        r = await call()
        if name == "editor":  # a member: the whole reason
            assert r.status_code >= 400 and SECRET in r.json()["detail"], r.text
            continue
        assert f"Hello {WHO}" not in r.text and not INSIDE.search(r.text), f"{name}: {r.text}"
        if "problem+json" in r.headers["content-type"]:
            assert not {"policies", "errors", "hold_id"} & set(r.json()), f"{name}: {r.text}"
    # what the sender is not told, the trigger tells the members
    trigs = (await api_client.get(f"/v1/workflows/{await _workflow(api_client)}/triggers")).json()
    assert all(SECRET in (t["last_error"] or "") for t in trigs), trigs


async def test_a_failing_steps_own_words_stay_inside(app, api_client):
    """A step's exception may quote a row, a prompt or an address: the members read it, callers what kind it was."""
    code = f"def run(state):\n    raise ValueError('order {SECRET} of {WHO}: too old')\n"
    assert (await api_client.put("/v1/projects/prj_default/files/scripts/fail.py", json={"content": code})).is_success
    ways = await entrances(api_client)  # published with the code as it is now
    async with app.state.db.sessionmaker() as s:
        for ver in (await s.scalars(select(WorkflowVersion))).all():
            ver.ir = {**ver.ir, "nodes": [{**n, "type": "core.script", "config": {"import_path": "scripts.fail:run"}}
                                          for n in ver.ir["nodes"]]}  # fmt: skip
        await s.commit()
    for name in ("wait", "stream", "mcp", "a2a", "ag-ui", "share"):
        r = await ways[name]()
        said = "Sorry, something went wrong" if name == "share" else "the run failed (ValueError)"
        assert said in r.text, f"{name}: {r.text}"
        assert SECRET not in r.text and "too old" not in r.text, f"{name}: {r.text}"
    async with app.state.db.sessionmaker() as s:  # what the members' pages show
        errors = (await s.scalars(select(Run.error))).all()
    assert len(errors) >= 6 and all(SECRET in (e or "") for e in errors), errors


async def _workflow(api: Any) -> str:
    listed = (await api.get("/v1/projects/prj_default/workflows")).json()
    return next(w["id"] for w in listed["items"] if w["name"] == "Greeter")


async def test_a_suspended_organisations_reason_is_for_its_members(app, api_client):
    ways = await entrances(api_client)
    async with app.state.db.sessionmaker() as s:
        await s.execute(
            update(Organization).where(Organization.id == "org_default")
            .values(operator_suspended_at=datetime.now(UTC), operator_suspend_reason=f"{SECRET} unpaid")
        )  # fmt: skip
        await s.commit()
    for name, call in ways.items():
        r = await call()
        assert r.status_code >= 400 or "error" in r.text, f"{name}: {r.text}"
        if name == "editor":
            assert SECRET in r.json()["detail"], r.text
        else:
            assert not INSIDE.search(r.text) and "org_default" not in r.text, f"{name}: {r.text}"


async def test_a_run_that_only_breaks_a_warning_policy_does_not_name_it(app, api_client):
    ways = await entrances(api_client)
    body = {"name": SECRET, "scope": "workflow", "require": "false", "runtime": "warn"}
    assert (await api_client.post("/v1/org/policies", json=body)).status_code == 201
    for name in ("stream", "ag-ui", "share"):
        r = await ways[name]()
        assert f"Hello {WHO}" in r.text and SECRET not in r.text, f"{name}: {r.text}"
    assert SECRET in (await ways["editor"]()).text


async def test_a_withheld_answer_names_no_rule_outside(app, api_client):
    ways = await entrances(api_client)
    await _guard(app, api_client, "output")
    for name in ("wait", "stream", "mcp", "a2a", "ag-ui", "share"):
        r = await ways[name]()
        assert f"Hello {WHO}" not in r.text and not INSIDE.search(r.text), f"{name}: {r.text}"
    last = events((await ways["editor"]()).text)[-1]
    assert last["code"] == "guard_blocked" and SECRET in last["message"]


def test_the_servers_own_run_errors_are_neutral_outside():
    from agentcanvas.runtime.runner import STOPPED_BY_ADMIN
    from agentcanvas.runtime.step_limit import explained

    for text in (
        explained("stopped after 6 steps", 40, 6),
        "stopped: ran longer than 5 s, the longest a run may take here (AGENTCANVAS_MAX_RUN_SECONDS, or the "
        "organisation's lower limit); give the workflow a time limit",
        f"spending cap reached: project '{SECRET}' spent 5 of 4 USD this day",
        STOPPED_BY_ADMIN,
    ):
        assert not INSIDE.search(outside.run_error(text)), text
    # the workflow's own: what kind of error it was, never its text
    assert outside.run_error("ValueError: no such order") == "the run failed (ValueError)"
    assert outside.run_error("Slack: channel_not_found") == "the run failed (Slack)"
    assert outside.run_error(f"could not read {SECRET}") == "the run failed"
    assert outside.run_error(f"{SECRET} row 7", cancelled=True) == "The run was stopped."
    check = f"GuardrailError: Safety check 'shape' stopped the run: '{SECRET}' does not fit"
    assert outside.run_error(check) == "Safety check 'shape' stopped the run"
    limits = (
        "budget exceeded: 5 of 4 USD for this workflow this day",
        "budget exceeded: ran longer than 3 s",
        "stopped after 50 steps without reaching END",
        "stopped: 'Ask' ran 50 times without reaching END",
        "waited 30 s for a free run slot (the organisation's runs-at-once limit) and gave up; try again later",
    )
    for text in limits:
        said = outside.run_error(text)
        assert said != text and not re.search(r"\d|USD|Ask|organisation", said), said
    for text in ("cancelled by user", "nothing to resume on this conversation"):  # what a caller can act on
        assert outside.run_error(text) == text
    for text in ("ValueError: x", check, *limits):  # an answer may pass more than one entrance
        assert outside.run_error(outside.run_error(text)) == outside.run_error(text)
    noted = f"[withheld: this tool's answer broke your organisation's safety rule '{SECRET}'] and more"
    assert outside.names_hidden({"a": [noted]}) == {
        "a": ["[withheld: this tool's answer broke a safety rule] and more"]
    }
