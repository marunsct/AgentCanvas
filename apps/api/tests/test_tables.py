"""HELP-1b: Add row and a project's tables. A live step adds its row to the project's table (made with the first row,
widened by a new column), or sends it to a webhook as flat JSON; a test run adds nothing; a retried run does not add
it twice. Everyone in the project reads tables and downloads them as CSV (formulas defused); builders make, rename,
empty and delete them; another organisation's are not found. An exported app keeps a table as a CSV file. The
business app step (COMP-3) gets the same preview, once-only and audit guarantees through its provider."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from test_actions import _audit, _connection, _run, _state
from test_roles import as_role  # noqa: F401 - fixture: act with another role
from test_runs_v1 import events, linear, make

from agentcanvas import connectors
from agentcanvas.adapters.langchain import actions as acts
from agentcanvas.adapters.langchain.actions import ActionContext, ActionGateway, LocalActions, perform
from agentcanvas.adapters.langchain.interpreter import abuild_graph
from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.db.models import DataRow, DataTable, Organization, Project
from agentcanvas.db.rls import TENANT_TABLES
from agentcanvas.ir.models import Workflow
from agentcanvas.services import tables
from agentcanvas.validation import validate

URL = "/v1/projects/prj_default/tables"
CHANNELS = ("name", "email", "score", "note", "row_result")
HOOK_URL = "https://hooks.zapier.com/hooks/catch/123/s3cretpath/"


def row_step(nid: str = "n_row", **config: Any) -> dict:
    step = {"id": nid, "type": "action.add_row", "name": nid.removeprefix("n_"), "config": {
        "table": "Leads", "values": {"Name": "{{ state.name }}", "Email": "{{ state.email }}"},
        "output": "row_result", **config}}  # fmt: skip
    step["config"] = {k: v for k, v in step["config"].items() if v is not None}
    return step


async def _tables(api) -> dict[str, dict]:
    return {t["name"]: t for t in (await api.get(URL)).json()}


async def test_a_live_step_makes_the_table_and_a_new_column_widens_it(app, api_client):
    wf = await make(api_client, linear(row_step(), channels=CHANNELS))
    out = _state(await _run(api_client, wf, {"input": {"name": "Ada", "email": "ada@example.com"}}))["row_result"]
    assert out["ok"] and out["status"] == "sent" and out["table"] == "Leads" and out["row_id"].startswith("trw_")
    wider = row_step(values={"Name": "{{ state.name }}", "Score": "{{ state.score }}"})
    wf2 = await make(api_client, linear(wider, channels=CHANNELS))
    await _run(api_client, wf2, {"input": {"name": "Bo", "score": 7}})
    leads = (await _tables(api_client))["Leads"]
    assert leads["columns"] == ["Name", "Email", "Score"] and leads["rows"] == 2
    page = (await api_client.get(f"{URL}/{leads['id']}/rows")).json()
    assert page["total"] == 2 and [r["values"] for r in page["rows"]] == [
        {"Name": "Bo", "Score": "7"},  # newest first; a number is kept as text
        {"Name": "Ada", "Email": "ada@example.com"},
    ]
    assert page["rows"][0]["step"] == "row" and page["rows"][0]["run_id"].startswith("run_")
    [audit, _] = await _audit(app)
    assert audit.detail["kind"] == "row" and audit.detail["table"] == "Leads" and audit.detail["status"] == "sent"


async def test_a_test_run_adds_nothing_and_a_retry_does_not_add_twice(app, api_client, monkeypatch):
    wf = await make(api_client, linear(row_step(), channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": {"name": "Ada"}, "dry_run": True, "mode": "debug"})
    out = _state(evs)["row_result"]
    assert out["status"] == "preview" and out["row"] == {"Name": "Ada", "Email": None} and out["row_id"] is None
    assert await _tables(api_client) == {}  # not even made
    # the row was added, then the run broke before the step finished: running on does not add it again
    calls = {"n": 0}
    real = acts.RowAction.send

    async def add_then_break(self, prepared, connection, ctx):
        calls["n"] += 1
        await real(self, prepared, connection, ctx)
        raise acts.ActionError("the server stopped", sent=None)

    monkeypatch.setattr(acts.RowAction, "send", add_then_break)
    evs = await _run(api_client, wf, {"input": {"name": "Ada"}, "thread_id": "th_row"})
    assert evs[-1]["type"] == "RUN_ERROR"
    again = _state(events((await api_client.post("/v1/threads/th_row/continue")).text))["row_result"]
    assert again["status"] == "duplicate" and calls["n"] == 1
    assert (await _tables(api_client))["Leads"]["rows"] == 1


async def test_a_row_can_go_to_a_webhook_as_flat_json(app, api_client):
    got: list[httpx.Request] = []
    app.state.actions.transport = httpx.MockTransport(lambda r: got.append(r) or httpx.Response(200, json={}))
    await _connection(api_client, name="Sheet", kind="webhook", secret={"url": HOOK_URL})
    wf = await make(api_client, linear(row_step(table=None, connection="Sheet"), channels=CHANNELS))
    out = _state(await _run(api_client, wf, {"input": {"name": "Ada", "email": "ada@example.com"}}))["row_result"]
    assert out["status"] == "sent" and out["status_code"] == 200
    assert json.loads(got[0].content) == {"Name": "Ada", "Email": "ada@example.com"}
    assert await _tables(api_client) == {}


async def test_the_csv_download_opens_in_a_spreadsheet_with_formulas_defused(app, api_client):
    wf = await make(api_client, linear(row_step(), channels=CHANNELS))
    await _run(api_client, wf, {"input": {"name": '=HYPERLINK("https://evil.example")', "email": "a@b.co"}})
    await _run(api_client, wf, {"input": {"name": "Bo, Jr.", "email": "bo@example.com"}})
    tid = (await _tables(api_client))["Leads"]["id"]
    r = await api_client.get(f"{URL}/{tid}/csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="Leads.csv"'
    assert r.text.startswith("\ufeff")
    rows = list(csv.reader(io.StringIO(r.text.lstrip("\ufeff"))))
    assert rows[0] == ["Name", "Email", "Added at", "Run"]
    assert rows[1][:2] == ['\'=HYPERLINK("https://evil.example")', "a@b.co"]  # oldest first; not a formula
    assert rows[2][:2] == ["Bo, Jr.", "bo@example.com"] and rows[2][3].startswith("run_")


async def test_builders_manage_tables_and_viewers_read_them(app, api_client, as_role):  # noqa: F811
    made = await api_client.post(URL, json={"name": "Tickets", "columns": ["Subject", "Status", "Subject"]})
    assert made.status_code == 201 and made.json()["columns"] == ["Subject", "Status"] and made.json()["rows"] == 0
    tid = made.json()["id"]
    assert (await api_client.post(URL, json={"name": "Tickets"})).status_code == 409
    assert (await api_client.post(URL, json={"name": "bad/name"})).status_code == 422
    renamed = await api_client.patch(f"{URL}/{tid}", json={"name": "Support tickets", "columns": ["Status", "Subject"]})
    assert renamed.status_code == 200 and renamed.json()["columns"] == ["Status", "Subject"]
    async with app.state.db.sessionmaker() as s:
        s.add_all([DataRow(id=f"trw_{i}", table_id=tid, values={"Subject": f"s{i}"}) for i in range(3)])
        await s.commit()
    as_role("viewer")
    assert (await api_client.get(URL)).status_code == 200
    assert (await api_client.get(f"{URL}/{tid}/rows")).json()["total"] == 3
    assert (await api_client.get(f"{URL}/{tid}/csv")).status_code == 200
    for call in (api_client.post(URL, json={"name": "X"}), api_client.patch(f"{URL}/{tid}", json={"name": "Y"}),
                 api_client.delete(f"{URL}/{tid}/rows/trw_0"), api_client.delete(f"{URL}/{tid}/rows"),
                 api_client.delete(f"{URL}/{tid}")):  # fmt: skip
        assert (await call).status_code == 403
    as_role("builder")
    assert (await api_client.delete(f"{URL}/{tid}/rows/trw_0")).status_code == 204
    assert (await api_client.get(f"{URL}/{tid}/rows")).json()["total"] == 2
    assert (await api_client.delete(f"{URL}/{tid}/rows")).status_code == 204
    assert (await _tables(api_client))["Support tickets"]["rows"] == 0
    assert (await api_client.delete(f"{URL}/{tid}")).status_code == 204
    assert await _tables(api_client) == {}


async def test_another_organisation_s_tables_are_not_found(app, api_client):
    async with app.state.db.sessionmaker() as s:
        s.add(Organization(id="org_other", name="Other"))
        await s.flush()
        s.add(Project(id="prj_other", org_id="org_other", name="Theirs"))
        await s.flush()
        s.add(DataTable(id="tbl_theirs", project_id="prj_other", name="Secret leads", columns=["Name"]))
        await s.commit()
    assert (await api_client.get("/v1/projects/prj_other/tables")).status_code == 404
    for path in ("/rows", "/csv"):
        assert (await api_client.get(f"{URL}/tbl_theirs{path}")).status_code == 404
    assert (await api_client.delete(f"{URL}/tbl_theirs")).status_code == 404
    # row-level security by project on Postgres, like their neighbours
    assert TENANT_TABLES["data_table"] == ("project_id", "project")
    assert TENANT_TABLES["data_row"] == ("table_id", "data_table")


async def test_a_step_reads_the_newest_rows_in_a_test_run_too_and_only_its_projects(app, api_client):
    read = {"id": "n_read", "type": "action.read_rows", "name": "read", "config": {
        "table": "Leads", "limit": 2, "output": "row_result"}}  # fmt: skip
    wf = await make(api_client, linear(read, channels=CHANNELS))
    # no such table here; another organisation's of that name is not it
    async with app.state.db.sessionmaker() as s:
        s.add(Organization(id="org_other", name="Other"))
        await s.flush()
        s.add(Project(id="prj_other", org_id="org_other", name="Theirs"))
        await s.flush()
        await tables.add_row(s, "prj_other", "Leads", {"Name": "Secret"}, run_id=None, step=None)
    evs = await _run(api_client, wf, {"input": {}})
    assert evs[-1]["type"] == "RUN_ERROR" and "no table 'Leads'" in evs[-1]["message"]
    async with app.state.db.sessionmaker() as s:
        for name in ("Ada", "Bo", "Cy"):
            await tables.add_row(s, "prj_default", "Leads", {"Name": name}, run_id=None, step=None)
    for body in ({"input": {}}, {"input": {}, "dry_run": True, "mode": "debug"}):
        out = _state(await _run(api_client, wf, body))["row_result"]
        assert out["status"] == "read" and out["columns"] == ["Name"] and out["total"] == 3
        assert [r["Name"] for r in out["rows"]] == ["Bo", "Cy"] and out["rows"][0]["added_at"]  # newest, oldest first
    assert await _audit(app) == []  # it changed nothing


def test_an_add_row_step_needs_one_place_for_its_row():
    def wf(**config: Any) -> Workflow:
        ir = linear(row_step(**config), channels=CHANNELS)
        return Workflow.model_validate({**ir, "id": "wf_v"})

    assert [d.code for d in validate(wf()) if d.code == "E132"] == []
    nowhere = [d.message for d in validate(wf(table=None)) if d.code == "E132"]
    assert nowhere == ["'row' adds its row to nowhere: choose one"]
    both = [d.message for d in validate(wf(connection="Sheet")) if d.code == "E132"]
    assert both == ["'row' adds its row to both a table and a connection: choose one"]


async def test_an_exported_app_keeps_a_table_as_a_csv_file(tmp_path):
    gw = LocalActions({"AGENTCANVAS_TABLES_DIR": str(tmp_path)})
    ctx = ActionContext(node_id="n", name="log", gateway=gw, mode="live")
    await perform("row", {"table": "Leads", "values": {"Name": "{{ state.name }}"}}, {"name": "@SUM(A1)"}, ctx)
    await perform("row", {"table": "Leads", "values": {"Name": "Bo", "Score": "7"}}, {}, ctx)
    rows = list(csv.reader((tmp_path / "Leads.csv").open(encoding="utf-8")))
    assert rows == [["Name", "Score"], ["'@SUM(A1)", ""], ["Bo", "7"]]
    got = await perform("rows", {"table": "Leads", "limit": 1}, {}, ctx)
    assert got["rows"] == [{"Name": "Bo", "Score": "7"}] and got["total"] == 2
    with pytest.raises(acts.ActionError, match="no table 'Nope' yet"):
        await perform("rows", {"table": "Nope"}, {}, ctx)


async def test_a_server_without_tables_says_where_to_send_the_row():
    ctx = ActionContext(node_id="n", name="log", gateway=ActionGateway(), mode="live")
    with pytest.raises(acts.ActionError, match="keeps no tables"):
        await perform("row", {"table": "Leads", "values": {"Name": "x"}}, {}, ctx)


# ------------------------------------------------------------------------------- business app steps (COMP-3) ---
@pytest.fixture
def app_calls(monkeypatch) -> list[tuple[str, str]]:
    seen: list[tuple[str, str]] = []

    async def execute(connector: str, action: str, args: dict | None = None, identity: str = "starter", **_: Any):
        seen.append((connector, action))
        return {"items": [{"number": 7}]} if action == "list_issues" else {"channel": "C1", "ts": "1.2"}

    monkeypatch.setattr(connectors, "execute", execute)
    return seen


def app_step_wf(action: str, arguments: dict[str, str]) -> Workflow:
    from test_catalog import ch, workflow

    step = {"connector": "slack" if action == "post_message" else "github", "action": action,
            "arguments": arguments, "output": "posted"}  # fmt: skip
    return workflow(channels=[ch("summary"), ch("posted", "object")], nodes=[("post", "connector.action", step)],
                    flow=[("START", "post"), ("post", "END")])  # fmt: skip


POST = {"channel": "C1", "text": "{{ state.summary }}"}


async def test_a_business_app_step_that_writes_previews_in_a_test_run_and_reads_still_run(app_calls):
    resources = Resources()
    resources.preview_actions = True  # as a test case, an experiment or the demo server
    out = await (await abuild_graph(app_step_wf("post_message", POST), resources)).ainvoke({"summary": "Shipped"})
    assert out["posted"]["status"] == "preview" and out["posted"]["summary"] == "Would post a message in Slack"
    assert out["posted"]["fields"] == {"channel": "C1", "text": "Shipped"} and app_calls == []
    reads = app_step_wf("list_issues", {"owner": "acme", "repo": "app"})
    out = await (await abuild_graph(reads, resources)).ainvoke({"summary": ""})
    assert out["posted"] == {"items": [{"number": 7}]} and app_calls == [("github", "list_issues")]


async def test_a_business_app_step_that_writes_is_not_repeated_and_is_audited(app_calls):
    class Recording(ActionGateway):
        def __init__(self) -> None:
            super().__init__()
            self.entries: list[dict] = []

        async def record(self, entry: dict[str, Any]) -> None:
            self.entries.append(entry)

    resources = Resources()
    resources.actions = Recording()
    graph = await abuild_graph(app_step_wf("post_message", POST), resources, checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "t1"}}
    out = await graph.ainvoke({"summary": "Shipped"}, cfg)
    assert out["posted"] == {"channel": "C1", "ts": "1.2"}  # the app's answer, as before
    ctx = ActionContext(node_id="n_post", name="post", gateway=resources.actions, mode="live", thread_id="t1",
                        task="post:x")  # fmt: skip
    step = {"connector": "slack", "action": "post_message", "args": {"channel": "C1", "text": "x"}}
    first, second = (await perform("connector", step, {}, ctx), await perform("connector", step, {}, ctx))
    assert first["status"] == "sent" and second["status"] == "duplicate"
    assert app_calls == [("slack", "post_message")] * 2  # the graph's send, then the step's once
    assert [e["status"] for e in resources.actions.entries] == ["sent", "sent", "duplicate"]
    assert resources.actions.entries[0]["kind"] == "connector"
