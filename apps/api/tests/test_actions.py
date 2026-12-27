"""HELP-1a: flow steps that act (HTTP request, Send email). Test runs preview and never send; a live send happens
once across retries and resumes; a run makes at most its cap of actions; the kill switch stops them; addresses are
checked like the HTTP tool's; every live action is audited; the validator warns when AI-written text is sent
without an approval."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any, ClassVar

import httpx
import pytest
from sqlalchemy import select, update
from test_experiments import finished
from test_runs_v1 import events, linear, make

from agentcanvas.adapters.langchain import actions as acts
from agentcanvas.adapters.langchain import nodes
from agentcanvas.adapters.langchain.actions import (
    ActionContext,
    ActionError,
    ActionGateway,
    ActionRefused,
    Connection,
    LocalActions,
    perform,
    run_mode,
)
from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.adapters.langchain.testing import DemoResources
from agentcanvas.db.models import AuditLog, EventDedup, InterruptTask, Thread
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime import previews
from agentcanvas.validation import validate

CHANNELS = ("who", "to", "tags", "reply", "response", "email_result", "decision", "doc")
DRAFT = {"id": "n_set", "type": "core.set", "name": "draft", "config": {"values": {"reply": "Hello {{ state.who }}"}}}


def http_step(nid: str = "n_http", **config: Any) -> dict:
    return {"id": nid, "type": "action.http", "name": nid.removeprefix("n_"), "config": {
        "method": "POST", "url": "https://api.example.com/tickets", "output": "response",
        "body": {"title": "{{ state.reply }}", "tags": "{{ state.tags }}"}, **config}}  # fmt: skip


def email_step(**config: Any) -> dict:
    return {"id": "n_mail", "type": "action.email", "name": "send_reply", "config": {
        "to": "{{ state.to }}", "subject": "About {{ state.who }}", "body": "{{ state.reply }}",
        "output": "email_result", **config}}  # fmt: skip


class Service:
    """The web service the steps call: records each request, answers with the given statuses in turn (then 201), or
    raises the given exceptions."""

    def __init__(self, *answers: int | Exception):
        self.answers, self.got = list(answers), []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.got.append(request)
        answer = self.answers.pop(0) if self.answers else 201
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, json={"id": "T-1"})


@pytest.fixture
def service(app) -> Service:
    s = Service()
    app.state.actions.transport = httpx.MockTransport(s.handle)
    return s


class FakeSMTP:
    """A mail server: keeps what it was sent and who signed in."""

    sent: ClassVar[list[tuple[Any, list[str]]]] = []
    logins: ClassVar[list[tuple[str, str]]] = []

    def __init__(self, *a: Any) -> None:
        self.args = a

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *exc: Any) -> None:
        return None

    def login(self, user: str, password: str) -> None:
        FakeSMTP.logins.append((user, password))

    def send_message(self, msg: Any, to_addrs: list[str]) -> dict:
        FakeSMTP.sent.append((msg, list(to_addrs)))
        return {}

    def noop(self) -> None:
        return None


@pytest.fixture
def smtp(monkeypatch) -> type[FakeSMTP]:
    FakeSMTP.sent, FakeSMTP.logins = [], []
    monkeypatch.setattr(acts, "smtp_connect", FakeSMTP)
    return FakeSMTP


async def _run(api, wf: str, body: dict) -> list[dict]:
    r = await api.post(f"/v1/workflows/{wf}/runs/stream", json=body)
    assert r.status_code == 200, r.text
    return events(r.text)


def _state(evs: list[dict]) -> dict:
    fin = evs[-1]
    assert fin["type"] == "RUN_FINISHED", fin
    return fin["output"]


async def _audit(app) -> list[AuditLog]:
    async with app.state.db.sessionmaker() as s:
        return list((await s.scalars(select(AuditLog).where(AuditLog.action == "flow_action"))).all())


async def _connection(api, **body: Any) -> dict:
    r = await api.post("/v1/projects/prj_default/action-connections", json=body)
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------------------------------------- HTTP request ---
async def test_a_live_http_request_is_sent_once_with_its_fields_and_audited(app, api_client, service):
    wf = await make(api_client, linear(DRAFT, http_step(), channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": {"who": "Ada", "tags": ["vip", "billing"]}})
    out = _state(evs)["response"]
    assert out["ok"] and out["status"] == "sent" and out["status_code"] == 201 and out["body"] == {"id": "T-1"}
    [req] = service.got
    assert req.method == "POST" and str(req.url) == "https://api.example.com/tickets"
    assert json.loads(req.content) == {"title": "Hello Ada", "tags": ["vip", "billing"]}  # a list stays a list
    [ev] = [e for e in evs if e.get("name") == "ac.action"]
    assert ev["canvas_node_id"] == "n_http" and ev["value"]["mode"] == "live" and ev["value"]["status"] == "sent"
    [row] = await _audit(app)
    assert row.detail["status"] == "sent" and row.detail["kind"] == "http" and row.detail["status_code"] == 201
    assert "api.example.com/tickets" in row.detail["summary"] and row.org_id == "org_default"


async def test_a_dry_run_and_test_runs_preview_and_never_send(app, api_client, service, smtp):
    wf = await make(api_client, linear(DRAFT, http_step(), email_step(), channels=CHANNELS))
    body = {"input": {"who": "Ada", "to": "ada@example.com"}, "dry_run": True, "mode": "debug"}
    evs = await _run(api_client, wf, body)
    state = _state(evs)
    assert state["response"]["status"] == "preview" and state["response"]["summary"].startswith("Would send POST")
    assert state["response"]["request"]["body"]["title"] == "Hello Ada"
    assert state["email_result"]["status"] == "preview" and state["email_result"]["email"]["to"] == ["ada@example.com"]
    previews = [e["value"] for e in evs if e.get("name") == "ac.action"]
    assert [p["mode"] for p in previews] == ["preview", "preview"]
    assert previews[1]["would_send"]["body"] == "Hello Ada"
    # a test case or experiment run (origin "test") previews too, with no dry run asked for
    ir = Workflow.model_validate((await api_client.get(f"/v1/workflows/{wf}")).json()["ir"])
    h = await app.state.runner.start(ir, input={"who": "Bo", "to": "bo@example.com"}, origin="test")
    await asyncio.wait_for(h.done.wait(), 10)
    assert service.got == [] and smtp.sent == []  # nothing left the server
    assert await _audit(app) == []  # previews are not actions
    # the key-less demo server previews every run
    assert run_mode(DemoResources()) == "preview" and run_mode(Resources()) == "live"


async def test_a_step_that_may_have_sent_is_not_sent_again_when_the_run_continues(app, api_client, service):
    """The request left and the answer never came (a timeout): whether it arrived is unknown, so running the step
    again from the same checkpoint does not send it twice."""
    service.answers = [httpx.ReadTimeout("slow")]
    wf = await make(api_client, linear(DRAFT, http_step(), channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": {"who": "Ada"}, "thread_id": "th_once"})
    assert evs[-1]["type"] == "RUN_ERROR" and "may have received the request" in evs[-1]["message"]
    again = await api_client.post("/v1/threads/th_once/continue")
    out = _state(events(again.text))["response"]
    assert out["status"] == "duplicate" and out["ok"]
    assert len(service.got) == 1  # once
    assert [r.detail["status"] for r in await _audit(app)] == ["failed", "duplicate"]


async def test_retries_do_not_turn_a_send_nobody_answered_into_a_success(app, api_client, service):
    service.answers = [httpx.ReadTimeout("slow")]
    step = http_step()
    step["policies"] = {"retry": {"max_attempts": 3, "initial_interval": 0}}
    wf = await make(api_client, linear(DRAFT, step, channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": {"who": "Ada"}})
    assert evs[-1]["type"] == "RUN_ERROR" and "may have received the request" in evs[-1]["message"]
    assert len(service.got) == 1


async def test_a_send_that_never_left_is_tried_again(app, api_client, service):
    service.answers = [httpx.ConnectError("refused")]
    wf = await make(api_client, linear(DRAFT, http_step(), channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": {"who": "Ada"}, "thread_id": "th_retry"})
    assert evs[-1]["type"] == "RUN_ERROR" and "could not reach api.example.com" in evs[-1]["message"]
    again = await api_client.post("/v1/threads/th_retry/continue")
    assert _state(events(again.text))["response"]["status"] == "sent"
    assert len(service.got) == 2  # the first never arrived
    async with app.state.db.sessionmaker() as s:  # one claim kept: the send that happened
        assert len((await s.scalars(select(EventDedup).where(EventDedup.handler == "action"))).all()) == 1


async def test_a_failure_can_go_on_into_the_answer_field(app, api_client, service):
    service.answers = [500]
    wf = await make(api_client, linear(DRAFT, http_step(on_error="continue"), channels=CHANNELS))
    out = _state(await _run(api_client, wf, {"input": {"who": "Ada"}}))["response"]
    assert out["ok"] is False and out["status"] == "failed" and "HTTP 500" in out["error"]


async def test_a_run_makes_at_most_its_cap_of_actions(app, api_client, service):
    app.state.actions.settings = app.state.settings.model_copy(update={"max_actions_per_run": 2})
    steps = [http_step(f"n_h{i}") for i in range(3)]
    wf = await make(api_client, linear(DRAFT, *steps, channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": {"who": "Ada"}})
    assert evs[-1]["type"] == "RUN_ERROR" and "made its 2 actions" in evs[-1]["message"]
    assert len(service.got) == 2
    assert [r.detail["status"] for r in await _audit(app)] == ["sent", "sent", "refused"]


async def test_a_stopped_run_sends_nothing_more():
    class Stopped(ActionGateway):
        async def stopped(self, run_id: str | None) -> bool:
            return True

    ctx = ActionContext(node_id="n", name="send", gateway=Stopped(), mode="live", run_id="run_1", thread_id="t",
                        task="send:1")  # fmt: skip
    with pytest.raises(ActionRefused, match="being stopped"):
        await perform("http", http_step()["config"], {"reply": "x"}, ctx)
    assert await Stopped().claim("k", "run_1")  # nothing was claimed by the refused send


@pytest.mark.parametrize(
    ("url", "config", "error"),
    [
        ("http://127.0.0.1:9/x", {}, "private or internal address"),
        ("http://169.254.169.254/latest", {"allow_private_network": True}, "cloud metadata"),
        ("https://{{ state.who }}/x", {"allowed_domains": ["api.example.com"]}, "not one of the step's allowed"),
        ("https://user:pw@api.example.com/x", {}, "no user name or password"),
    ],
)
async def test_addresses_are_checked_like_the_http_tool(url: str, config: dict, error: str):
    gw = LocalActions({})  # no transport: the real address checks (literal addresses: no DNS needed)
    ctx = ActionContext(node_id="n", name="call", gateway=gw, mode="live")
    with pytest.raises(ActionError, match=error):
        await perform("http", {**http_step()["config"], "url": url, **config}, {"who": "evil.example.net"}, ctx)


async def test_a_connection_signs_in_and_its_key_goes_only_to_its_hosts(app, api_client, service):
    await _connection(api_client, name="Tickets", kind="http_auth", config={"scheme": "bearer",
                      "hosts": ["api.example.com"]}, secret={"token": "tok_s3cret"})  # fmt: skip
    wf = await make(api_client, linear(DRAFT, http_step(connection="Tickets"), channels=CHANNELS))
    assert _state(await _run(api_client, wf, {"input": {"who": "Ada"}}))["response"]["status"] == "sent"
    assert service.got[0].headers["authorization"] == "Bearer tok_s3cret"
    assert "tok_s3cret" not in json.dumps([r.detail for r in await _audit(app)])
    other = http_step("n_other", connection="Tickets", url="https://elsewhere.example.org/x",
                      allowed_domains=["elsewhere.example.org"])  # fmt: skip
    wf2 = await make(api_client, linear(DRAFT, other, channels=CHANNELS))
    evs = await _run(api_client, wf2, {"input": {"who": "Ada"}})
    assert evs[-1]["type"] == "RUN_ERROR" and "may only be used for api.example.com" in evs[-1]["message"]
    assert not evs[-1]["message"].startswith("ActionError")  # in words, without our class's name in front
    assert len(service.got) == 1


# ------------------------------------------------------------------------------------------------- e-mail ----
async def test_an_email_is_sent_through_its_connection_with_threading_and_attachments(
    app, api_client, smtp, monkeypatch
):
    await _connection(api_client, name="Support mailbox", kind="smtp", config={
        "host": "smtp.example.com", "port": 587, "username": "support", "from": "support@example.com"},
        secret={"password": "pw_s3cret"})  # fmt: skip
    doc = {"kind": "file", "name": "invoice.txt", "media_type": "text/plain", "data": "SGVsbG8="}
    step = email_step(connection="Support mailbox", cc="boss@example.com", from_name="Support team",
                      reply_to_message="abc@mail.example.com", attachments=["doc"])  # fmt: skip
    wf = await make(api_client, linear(DRAFT, step, channels=CHANNELS))
    monkeypatch.setattr(nodes, "_resolve", public_dns)
    out = _state(await _run(api_client, wf, {"input": {"who": "Ada", "to": "ada@example.com", "doc": doc}}))
    result = out["email_result"]
    assert result["status"] == "sent" and result["recipients"] == 2 and result["message_id"].startswith("<")
    [(msg, to)] = smtp.sent
    assert to == ["ada@example.com", "boss@example.com"] and smtp.logins == [("support", "pw_s3cret")]
    assert msg["From"] == "Support team <support@example.com>" and msg["Subject"] == "Re: About Ada"
    sent_at = msg["Date"].datetime
    assert sent_at.utcoffset() is not None and abs((datetime.now(UTC) - sent_at).total_seconds()) < 60
    assert msg["Message-ID"] == result["message_id"] and msg["Message-ID"].endswith("@example.com>")
    assert msg["In-Reply-To"] == "<abc@mail.example.com>" and msg["References"] == "<abc@mail.example.com>"
    [part] = list(msg.iter_attachments())
    assert part.get_filename() == "invoice.txt" and part.get_content() == "Hello"
    assert msg.get_body(("plain",)).get_content().strip() == "Hello Ada"


async def test_an_email_without_a_connection_uses_the_server_s_mail_server_and_its_allow_list(app, api_client, smtp):
    app.state.actions.settings = app.state.settings.model_copy(update={
        "smtp_host": "mail.internal", "smtp_from": "AgentCanvas <bot@example.com>",
        "action_email_domains": ["example.com"]})  # fmt: skip
    wf = await make(api_client, linear(DRAFT, email_step(), channels=CHANNELS))
    out = _state(await _run(api_client, wf, {"input": {"who": "Ada", "to": "ada@sub.example.com"}}))
    assert out["email_result"]["status"] == "sent" and smtp.sent[0][0]["From"] == "bot@example.com"
    evs = await _run(api_client, wf, {"input": {"who": "Eve", "to": "eve@elsewhere.org"}})
    assert evs[-1]["type"] == "RUN_ERROR" and "may only send to addresses at example.com" in evs[-1]["message"]
    assert len(smtp.sent) == 1
    assert [r.detail["status"] for r in await _audit(app)] == ["sent", "refused"]


def test_a_domain_may_have_letters_of_any_alphabet():
    """It goes out as mail servers take it, and an allow-list reads it the same way however either is written."""
    typed = ["a@müller.example", "Bo <b@пример.рф>", "c@xn--mller-kva.example", "d@Straße.example"]
    assert acts.checked_addresses(acts.addresses(typed), "mail") == [
        "a@xn--mller-kva.example", "b@xn--e1afmkfd.xn--p1ai", "c@xn--mller-kva.example", "d@xn--strae-oqa.example",
    ]  # fmt: skip
    for domains in (["müller.example"], ["xn--mller-kva.example"]):
        assert acts.domain_allowed("a@müller.example", domains) and acts.domain_allowed(
            "a@post.müller.example", domains
        )
        assert not acts.domain_allowed("a@muller.example", domains)
    assert not acts.domain_allowed("a@\u0435xample.com", ["example.com"])  # its first letter is Cyrillic
    assert not acts.domain_allowed("a@example.com", ["-ü-"])  # an entry that is no domain allows nothing
    for bad in ("a@ü", "a@mü ller.example", "a@-ü-.example", "a@müller.example\nBcc: x@example.org"):
        with pytest.raises(ActionError, match="is not an e-mail address"):
            acts.checked_addresses([bad], "mail")


async def test_bad_addresses_are_refused_before_anything_is_sent(smtp):
    ctx = ActionContext(node_id="n", name="mail", gateway=LocalActions({}), mode="live")
    for to in ("not-an-address", "a@example.com\nBcc: x@evil.org"):
        with pytest.raises(ActionError, match="is not an e-mail address"):
            await perform("email", email_step()["config"], {"to": to, "reply": "x", "who": "y"}, ctx)
    assert smtp.sent == []


async def public_dns(host: str, port: int) -> list[str]:
    """Every name resolves to a public address (the fake mail server is never really connected to)."""
    return ["93.184.216.34"]


# --------------------------------------------------------------------------------------------- validation ----
def _wf(*nodes: dict, edges: list[tuple[str, str]], resources: list | None = None, wiring: list | None = None):
    es = [{"id": f"e{i}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
          for i, (a, b) in enumerate(edges)]  # fmt: skip
    es += [{"id": f"w{i}", "kind": "wiring", "source": {"node": a}, "target": {"node": b, "port": p}}
           for i, (a, b, p) in enumerate(wiring or [])]  # fmt: skip
    return Workflow.model_validate({"id": "wf_v", "name": "v", "state": {"channels": [{"name": c} for c in CHANNELS]},
                                    "nodes": list(nodes), "edges": es, "resources": resources or []})  # fmt: skip


AI = {"id": "n_ai", "type": "core.llm", "name": "write", "config": {"prompt": "Reply to {{ state.who }}",
                                                                    "output": "reply"}}  # fmt: skip
MODEL = [{"id": "r_m", "type": "model.chat", "name": "m", "config": {"model": "openai:gpt-5.5"}}]
APPROVE = {"id": "n_ok", "type": "core.approval", "name": "check", "config": {"show": "reply", "output": "decision"}}


def test_sending_ai_written_text_without_an_approval_is_warned_about():
    unchecked = _wf(AI, email_step(), edges=[("START", "n_ai"), ("n_ai", "n_mail"), ("n_mail", "END")],
                    resources=MODEL, wiring=[("r_m", "n_ai", "model")])  # fmt: skip
    [w] = [d for d in validate(unchecked) if d.code == "W130"]
    assert w.node_id == "n_mail" and "'reply' (written by 'write')" in w.message
    checked = _wf(AI, APPROVE, email_step(), edges=[("START", "n_ai"), ("n_ai", "n_ok"), ("n_ok", "n_mail"),
                  ("n_mail", "END")], resources=MODEL, wiring=[("r_m", "n_ai", "model")])  # fmt: skip
    assert not [d for d in validate(checked) if d.code == "W130"]
    plain = _wf(DRAFT, email_step(), edges=[("START", "n_set"), ("n_set", "n_mail"), ("n_mail", "END")])
    assert not [d for d in validate(plain) if d.code == "W130"]  # a fixed text, not AI's


def test_a_row_kept_in_a_project_table_is_not_warned_about_but_one_sent_to_a_webhook_is():
    """HELP-9: a template that files what an AI sorted into a Tables table opens without a warning: the row never
    leaves the project. The same row sent to a webhook leaves it, so it needs an approval like any send."""

    def row(**where: str) -> dict:
        return {"id": "n_row", "type": "action.add_row", "name": "file_it",
                "config": {"values": {"reply": "{{ state.reply }}"}, "output": "response", **where}}  # fmt: skip

    def w130(step: dict) -> list:
        wf = _wf(AI, step, edges=[("START", "n_ai"), ("n_ai", "n_row"), ("n_row", "END")], resources=MODEL,
                 wiring=[("r_m", "n_ai", "model")])  # fmt: skip
        return [d for d in validate(wf) if d.code == "W130"]

    assert not w130(row(table="Replies"))
    assert w130(row(connection="Zapier"))


def test_a_templated_host_needs_allowed_domains():
    step = http_step(url="https://{{ state.who }}.example.com/x")
    found = validate(_wf(step, edges=[("START", "n_http"), ("n_http", "END")]))
    assert [d.code for d in found if d.code.startswith("E13")] == ["E130"]
    step = http_step(url="https://{{ state.who }}.example.com/x", allowed_domains=["example.com"])
    assert not [d for d in validate(_wf(step, edges=[("START", "n_http"), ("n_http", "END")])) if d.code == "E130"]


async def test_an_unknown_connection_is_a_warning_in_the_editor_and_an_error_when_publishing(app, api_client):
    """HELP-9: a template names the connection it needs; it opens with a warning (test runs preview the step), and
    publishing refuses it until the connection exists. A connection of the wrong kind is always an error."""
    from agentcanvas.services.workflows import WorkflowService

    def found(diags: Any, code: str) -> list[dict]:
        return [d for d in (diags.get("diagnostics", diags) if isinstance(diags, dict) else diags) if d["code"] == code]

    wf = await make(api_client, linear(DRAFT, email_step(connection="Nope"), channels=CHANNELS))
    diags = (await api_client.post(f"/v1/workflows/{wf}/validate")).json()
    assert not found(diags, "E131")
    assert found(diags, "W132") and "named 'Nope'" in found(diags, "W132")[0]["message"]
    ir = Workflow.model_validate((await api_client.get(f"/v1/workflows/{wf}")).json()["ir"])
    async with app.state.db.sessionmaker() as s:
        publishing = await WorkflowService(s, app.state.settings)._validate(ir, "prj_default", environment="prod")
    assert [d for d in publishing if d.code == "E131" and "no connection named 'Nope'" in d.message]
    await _connection(api_client, name="Nope", kind="http_auth", config={"hosts": ["api.example.com"]},
                      secret={"token": "t"})  # fmt: skip
    diags = (await api_client.post(f"/v1/workflows/{wf}/validate")).json()
    assert found(diags, "E131") and "is a http_auth connection" in found(diags, "E131")[0]["message"]
    assert not found(diags, "W132")


# ------------------------------------------------------------------------------------------- exported apps ----
async def test_an_exported_app_reads_its_connection_from_the_environment():
    gw = LocalActions(
        {
            "AGENTCANVAS_CONNECTION_SUPPORT_MAILBOX": json.dumps(
                {"kind": "smtp", "config": {"host": "h"}, "secret": {"password": "pw_hidden"}}
            ),
            "AGENTCANVAS_MAX_ACTIONS_PER_RUN": "3",
        }
    )
    conn = await gw.connection("Support mailbox")
    assert isinstance(conn, Connection) and conn.kind == "smtp" and conn.secret == {"password": "pw_hidden"}
    assert "pw_hidden" not in repr(conn)  # the secret is never printed
    assert (await gw.policy()).limit == 3
    assert await gw.claim("k", "r") and not await gw.claim("k", "r")


# ------------------------------------------------------- a test that pauses stays a test, whoever answers it ---
ASK = {"id": "n_ok", "type": "core.approval", "name": "decide", "config": {"show": "reply", "output": "decision"}}
# nothing may send after an approval whose decision no step read (E135)
READ = {"id": "n_read", "type": "core.set", "name": "read", "config": {
    "values": {"doc": "{{ state.decision }}"}}}  # fmt: skip


async def _paused(app, api_client, **start: Any) -> tuple[str, str]:
    """(thread, inbox item) of a run that waits for an approval before it sends."""
    wf = await make(api_client, linear(DRAFT, ASK, READ, http_step(), email_step(), channels=CHANNELS))
    ir = Workflow.model_validate((await api_client.get(f"/v1/workflows/{wf}")).json()["ir"])
    h = await app.state.runner.start(ir, input={"who": "Ada", "to": "ada@example.com"}, **start)
    await asyncio.wait_for(h.done.wait(), 10)
    [item] = [i for i in (await api_client.get("/v1/inbox")).json() if i["thread_id"] == h.thread_id]
    return h.thread_id, item["id"]


async def _approve(app, api_client, item: str, thread_id: str) -> list[dict]:
    r = await api_client.post(f"/v1/inbox/{item}/decision?stream=true", json={"value": True})
    assert r.status_code == 200, r.text
    evs = events(r.text)
    assert evs[-1]["type"] == "RUN_FINISHED" and evs[-1].get("output"), evs[-1]
    return evs


@pytest.mark.parametrize("start", [{"origin": "test"}, {"origin": "test", "dry_run": True}, {"dry_run": True}], ids=str)
async def test_approving_a_test_in_the_inbox_sends_nothing(app, api_client, service, smtp, start):
    """The wizard's sample says "Nothing is sent"; approving it in the Inbox started an ordinary run that sent."""
    thread_id, item = await _paused(app, api_client, **start)
    [shown] = [i for i in (await api_client.get("/v1/inbox")).json() if i["id"] == item]
    assert shown["preview"] is True  # the Inbox says so before anyone decides
    evs = await _approve(app, api_client, item, thread_id)
    assert evs[-1]["output"]["response"]["status"] == "preview"
    assert evs[-1]["output"]["email_result"]["status"] == "preview"
    assert service.got == [] and smtp.sent == [] and await _audit(app) == []


async def test_an_ordinary_run_still_sends_once_it_is_approved(app, api_client, service):
    wf = await make(api_client, linear(DRAFT, ASK, READ, http_step(), channels=CHANNELS))
    ir = Workflow.model_validate((await api_client.get(f"/v1/workflows/{wf}")).json()["ir"])
    h = await app.state.runner.start(ir, input={"who": "Ada"})
    await asyncio.wait_for(h.done.wait(), 10)
    [item] = (await api_client.get("/v1/inbox")).json()
    assert item["preview"] is False
    evs = await _approve(app, api_client, item["id"], h.thread_id)
    assert evs[-1]["output"]["response"]["status"] == "sent" and len(service.got) == 1


async def test_a_test_paused_before_the_upgrade_sends_nothing_either(app, api_client, service, smtp):
    """Its conversation kept nothing yet: the run it continues says it was a test."""
    thread_id, item = await _paused(app, api_client, origin="test")
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Thread).where(Thread.id == thread_id).values(preview=None))
        await s.commit()
    await _approve(app, api_client, item, thread_id)
    assert service.got == [] and smtp.sent == []


async def test_a_handed_over_dry_run_goes_on_as_one(app, api_client, service, smtp):
    """Another server continues it with no input and without knowing how it was started."""
    thread_id, _ = await _paused(app, api_client, dry_run=True)
    async with app.state.db.sessionmaker() as s:
        thread = await s.get(Thread, thread_id)
        assert await previews.continued(s, thread, "user", False) == ("user", True)


async def test_a_new_message_in_a_tested_conversation_does_what_its_sender_asked(app, api_client, service):
    """Only what continues a test is a test: a person who then runs the same conversation for real gets a real run."""
    wf = await make(api_client, linear(DRAFT, http_step(), channels=CHANNELS))
    ir = Workflow.model_validate((await api_client.get(f"/v1/workflows/{wf}")).json()["ir"])
    h = await app.state.runner.start(ir, input={"who": "Ada"}, origin="test")
    await asyncio.wait_for(h.done.wait(), 10)
    assert service.got == []
    h = await app.state.runner.start(ir, thread_id=h.thread_id, input={"who": "Ada"})
    await asyncio.wait_for(h.done.wait(), 10)
    assert len(service.got) == 1
    async with app.state.db.sessionmaker() as s:
        assert (await s.get(Thread, h.thread_id)).preview is None


async def test_the_tests_a_publish_runs_leave_no_question_in_the_inbox(app, api_client, service):
    """Each publish left one more "approve this" of its own saved test for the approvers to answer."""
    wf = await make(api_client, linear(DRAFT, ASK, READ, http_step(), channels=CHANNELS))
    case = {"name": "waits", "input": {"who": "Ada"}, "expect": {"status": "interrupted"}}
    r = await api_client.post(f"/v1/workflows/{wf}/test-cases", json=case)
    assert r.status_code == 201, r.text
    r = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert r.status_code in (200, 201), r.text
    [tests] = [c for c in r.json()["checklist"] if c["name"] == "tests"]
    assert tests["ok"] and "1/1" in tests["detail"]  # it ran, and stopped at the approval as it should
    assert (await api_client.get("/v1/inbox")).json() == []
    # a person who runs the test themself still gets to answer it
    await api_client.post(f"/v1/workflows/{wf}/test-cases/run", json={})
    assert [i["preview"] for i in (await api_client.get("/v1/inbox")).json()] == [True]


async def test_an_experiments_paused_runs_leave_no_question_in_the_inbox(app, api_client, service):
    """Five hundred examples of a flow with an approval were five hundred questions for its approvers."""
    wf = await make(api_client, linear(DRAFT, ASK, READ, http_step(), channels=CHANNELS))
    ds = (await api_client.post(f"/v1/workflows/{wf}/datasets", json={"name": "d"})).json()["id"]
    r = await api_client.post(f"/v1/datasets/{ds}/examples", json={"examples": [{"input": {"who": "Ada"}}]})
    assert r.status_code == 200, r.text
    r = await api_client.post(f"/v1/workflows/{wf}/experiments", json={"dataset_id": ds})
    assert r.status_code in (200, 201, 202), r.text
    exp = r.json()["id"]
    got = await finished(app, api_client, exp)
    assert got["status"] == "done", got
    async with app.state.db.sessionmaker() as s:
        assert [t.status for t in (await s.scalars(select(InterruptTask))).all()] == ["cancelled"]
    assert (await api_client.get("/v1/inbox")).json() == [] and service.got == []
