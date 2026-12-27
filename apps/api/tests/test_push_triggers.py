"""FIX-12: instant app triggers. A webhook trigger that stands for an app trigger (`config.source`): the app's
signature is checked, only the trigger's event starts a run, and the run gets the item the polled trigger gives. Every
delivery is written as the app documents it and signed as it signs; no network."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from connector_kit import ALICE, cclient, enable, settings  # noqa: F401 - fixtures
from test_app_triggers import finished
from test_publish import greeter

from agentcanvas.connectors.manifest import builtin
from agentcanvas.services import push_triggers

ISSUE = {"id": 9, "number": 42, "title": "Broken", "state": "open", "user": {"login": "octocat"},
         "html_url": "https://github.com/acme/app/issues/42", "created_at": "2027-01-04T09:00:00Z"}  # fmt: skip
REPO = {"full_name": "Acme/app"}
GITHUB = {"connector": "github", "trigger": "new_issue", "params": {"owner": "acme", "repo": "app"}}
SLACK = {"connector": "slack", "trigger": "new_message", "params": {"channel": "C1"}}
TICKET = {
    "account_id": 1, "id": "ev1", "subject": "zen:ticket:4211", "time": "2027-01-04T09:00:00Z", "event": {},
    "type": "zen:event-type:ticket.created",
    "detail": {"id": "4211", "subject": "Refund", "description": "Hello", "status": "NEW", "priority": "NORMAL",
               "type": "QUESTION", "requester_id": "3711", "assignee_id": None, "group_id": "36", "external_id": "77",
               "tags": ["refund"], "via": {"channel": "EMAIL"}, "created_at": "2027-01-04T09:00:00Z"},
}  # fmt: skip


def mac(secret: str, payload: bytes) -> bytes:
    return hmac.new(secret.encode(), payload, hashlib.sha256).digest()


def signed(app: str, secret: str, body: dict, **headers: str) -> tuple[bytes, dict[str, str]]:
    raw, ts = json.dumps(body).encode(), str(int(time.time()))
    if app == "github":
        extra = {"X-Hub-Signature-256": "sha256=" + mac(secret, raw).hex()}
    elif app == "stripe":
        extra = {"Stripe-Signature": f"t={ts},v1=" + mac(secret, f"{ts}.".encode() + raw).hex()}
    elif app == "slack":
        extra = {"X-Slack-Request-Timestamp": ts,
                 "X-Slack-Signature": "v0=" + mac(secret, f"v0:{ts}:".encode() + raw).hex()}  # fmt: skip
    else:
        extra = {"X-Zendesk-Webhook-Signature-Timestamp": ts, "X-Zendesk-Webhook-Signature":
                 base64.b64encode(mac(secret, ts.encode() + raw)).decode()}  # fmt: skip
    return raw, {"Content-Type": "application/json", **extra, **headers}


@pytest.fixture
async def wf(cclient) -> str:  # noqa: F811
    cclient.headers.update(ALICE)
    wf_id = (await cclient.post("/v1/projects/prj_default/workflows", json={"name": "Greeter"})).json()["id"]
    r = await cclient.put(f"/v1/workflows/{wf_id}", json={"ir": greeter(wf_id, "Hello")}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    return wf_id


async def make(c, wf_id: str, source: dict, mapping: str, secret: str | None = None) -> tuple[dict, str]:
    app = source["connector"]
    r = await c.post(f"/v1/workflows/{wf_id}/triggers", json={
        "kind": "webhook", **({"secret": secret} if secret else {}),
        "config": {"auth": "preset", "preset": app, "source": source, "input_mapping": {"who": mapping}}})  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json(), secret or r.json()["secret"]


async def send(c, trig: dict, secret: str, body: dict, **headers: str):
    raw, head = signed(trig["config"]["preset"], secret, body, **headers)
    return await c.post(trig["url"], content=raw, headers=head)


async def test_a_github_issue_starts_a_run_at_once_with_the_polled_item(app, cclient, wf):  # noqa: F811
    await enable(cclient, "github")
    trig, secret = await make(cclient, wf, GITHUB, "{{ body.title }} by {{ body.user.login }}")
    assert trig["kind"] == "webhook" and trig["config"]["source"] == GITHUB
    # no service connection is needed: the app calls us
    r = await send(cclient, trig, secret, {"action": "opened", "issue": ISSUE, "repository": REPO},
                   **{"X-GitHub-Event": "issues", "X-GitHub-Delivery": "d1"})  # fmt: skip
    assert r.status_code == 202, r.text
    assert await finished(app, api=cclient, run_ids=[r.json()["run_id"]]) == ["Hello Broken by octocat"]
    # delivered again: once is enough
    again = await send(cclient, trig, secret, {"action": "opened", "issue": ISSUE, "repository": REPO},
                       **{"X-GitHub-Event": "issues", "X-GitHub-Delivery": "d1"})  # fmt: skip
    assert again.status_code == 200 and again.json()["duplicate"]


async def test_a_github_event_sent_as_a_form_starts_its_run_too(app, cclient, wf):  # noqa: F811
    """GitHub's page for a new webhook has "application/x-www-form-urlencoded" chosen."""
    await enable(cclient, "github")
    trig, secret = await make(cclient, wf, GITHUB, "{{ body.title }} by {{ body.user.login }}")
    event = json.dumps({"action": "opened", "issue": ISSUE, "repository": REPO})
    raw = urlencode({"payload": event}).encode()
    headers = {"Content-Type": "application/x-www-form-urlencoded", "X-GitHub-Event": "issues",
               "X-GitHub-Delivery": "f1", "X-Hub-Signature-256": "sha256=" + mac(secret, raw).hex()}  # fmt: skip
    r = await cclient.post(trig["url"], content=raw, headers=headers)
    assert r.status_code == 202, r.text
    assert await finished(app, api=cclient, run_ids=[r.json()["run_id"]]) == ["Hello Broken by octocat"]
    odd = urlencode({"payload": "{not json"}).encode()
    headers |= {"X-GitHub-Delivery": "f2", "X-Hub-Signature-256": "sha256=" + mac(secret, odd).hex()}
    r = await cclient.post(trig["url"], content=odd, headers=headers)
    assert r.status_code == 202 and r.json()["run_id"] is None and r.json()["ignored"]


async def test_what_is_not_the_event_is_answered_and_starts_nothing(app, cclient, wf):  # noqa: F811
    await enable(cclient, "github")
    trig, secret = await make(cclient, wf, GITHUB, "{{ body.title }}")
    for i, (event, body, why) in enumerate((
        ("ping", {"zen": "Keep it logically awesome.", "repository": REPO}, "ping"),
        ("issues", {"action": "closed", "issue": ISSUE, "repository": REPO}, "closed"),
        ("issues", {"action": "opened", "issue": ISSUE, "repository": {"full_name": "acme/web"}}, "another repository"),
        ("issue_comment", {"action": "created", "issue": ISSUE, "repository": REPO}, "issue_comment"),
        ("issues", {"action": "opened", "repository": REPO}, "without its item"),
    )):  # fmt: skip
        r = await send(cclient, trig, secret, body, **{"X-GitHub-Event": event, "X-GitHub-Delivery": f"d{i}"})
        assert r.status_code == 202 and r.json()["run_id"] is None and why in r.json()["ignored"], r.text
    # the signature comes first, whatever the event
    r = await send(cclient, trig, "wrong", {"zen": "x"}, **{"X-GitHub-Event": "ping"})
    assert r.status_code == 401 and "ignored" not in r.json()
    # listening keeps the item, not an event that is not one
    await cclient.post(f"/v1/triggers/{trig['id']}/listen", json={"on": True})
    r = await send(cclient, trig, secret, {"zen": "x"}, **{"X-GitHub-Event": "ping", "X-GitHub-Delivery": "p"})
    assert "ignored" in r.json()
    r = await send(cclient, trig, secret, {"action": "opened", "issue": ISSUE, "repository": REPO},
                   **{"X-GitHub-Event": "issues", "X-GitHub-Delivery": "d9"})  # fmt: skip
    assert r.json()["sample"] is True
    assert (await cclient.get(f"/v1/triggers/{trig['id']}/sample")).json()["body"]["number"] == 42


async def test_an_app_switched_off_starts_nothing(cclient, wf):  # noqa: F811
    trig, secret = await make(cclient, wf, GITHUB, "{{ body.title }}")
    assert "GitHub is not switched on" in trig["warnings"][0] or "GitHub is not switched on" in (
        await cclient.get(f"/v1/workflows/{wf}/triggers")).json()[0]["warnings"][0]  # fmt: skip
    r = await send(cclient, trig, secret, {"action": "opened", "issue": ISSUE, "repository": REPO},
                   **{"X-GitHub-Event": "issues"})  # fmt: skip
    assert r.status_code == 409 and "GitHub" not in r.json()["detail"]  # the sender is told less, the trigger says why
    (row,) = (await cclient.get(f"/v1/workflows/{wf}/triggers")).json()
    assert "GitHub is not switched on" in row["last_error"]


async def test_slack_messages_of_the_channel_once_the_address_is_checked(app, cclient, wf):  # noqa: F811
    await enable(cclient, "slack")
    trig, secret = await make(cclient, wf, SLACK, "{{ body.text }}", secret="slack-signing")
    r = await send(cclient, trig, secret, {"type": "url_verification", "challenge": "c3"})
    assert r.status_code == 200 and r.json() == {"challenge": "c3"}

    def message(event_id: str, **event) -> dict:
        return {"type": "event_callback", "event_id": event_id, "api_app_id": "A_ME",
                "event": {"type": "message", "channel": "C1", "user": "U1", "text": "hi", "ts": "10.1",
                          **event}}  # fmt: skip

    r = await send(cclient, trig, secret, message("e1"))
    assert await finished(app, api=cclient, run_ids=[r.json()["run_id"]]) == ["Hello hi"]
    for i, (event, why) in enumerate((
        ({"channel": "C2"}, "another channel"), ({"subtype": "message_changed"}, "earlier message"),
        ({"subtype": "message_deleted"}, "earlier message"), ({"thread_ts": "9.1"}, "thread"),
        ({"type": "reaction_added"}, "not a message"),
        ({"bot_id": "B1", "app_id": "A_ME"}, "posted itself"),  # or a workflow that answers would start itself
        ({"bot_id": "B1", "bot_profile": {"app_id": "A_ME"}}, "posted itself"),
    )):  # fmt: skip
        r = await send(cclient, trig, secret, message(f"n{i}", **event))
        assert r.status_code == 202 and why in r.json()["ignored"], r.text
    r = await send(cclient, trig, secret, message("e2", bot_id="B2", app_id="A_OTHER"))  # another app's message counts
    assert await finished(app, api=cclient, run_ids=[r.json()["run_id"]]) == ["Hello hi"]


async def test_stripe_and_zendesk_give_the_items_their_polled_triggers_give(app, cclient, wf):  # noqa: F811
    await enable(cclient, "stripe")
    await enable(cclient, "zendesk", {"subdomain": "acme"})
    customer = {"id": "evt_1", "type": "customer.created", "data": {"object": {"id": "cus_1", "name": "Ana"}}}
    paid = {"id": "evt_2", "type": "payment_intent.succeeded", "data": {"object": {"id": "pi_1", "amount": 4900}}}
    for source, mapping, body, said in (
        ({"connector": "stripe", "trigger": "new_customer"}, "{{ body.name }}", customer, "Hello Ana"),
        ({"connector": "stripe", "trigger": "new_payment"}, "{{ body.data.object.amount }}", paid, "Hello 4900"),
        ({"connector": "zendesk", "trigger": "new_ticket"}, "{{ body.id }} {{ body.status }}", TICKET,
         "Hello 4211 new"),
    ):  # fmt: skip
        trig, secret = await make(cclient, wf, source, mapping, secret="whsec_0123456789")
        r = await send(cclient, trig, secret, body)
        assert r.status_code == 202, r.text
        assert await finished(app, api=cclient, run_ids=[r.json()["run_id"]]) == [said]
    assert "ignored" in (await send(cclient, trig, secret, {**TICKET, "type": "zen:event-type:ticket.updated"})).json()


async def test_which_triggers_can_be_instant_and_what_is_refused(cclient, wf):  # noqa: F811
    listed = (await cclient.get("/v1/webhook-push-triggers")).json()
    assert {(p["connector"], p["trigger"], p["preset"]) for p in listed} == {
        ("github", "new_issue", "github"), ("slack", "new_message", "slack"), ("stripe", "new_customer", "stripe"),
        ("stripe", "new_payment", "stripe"), ("zendesk", "new_ticket", "zendesk")}  # fmt: skip
    for config, said in (
        ({"auth": "preset", "preset": "github", "source": {"connector": "gmail", "trigger": "new_email"}}, "instant"),
        ({"auth": "preset", "preset": "stripe", "source": GITHUB}, "preset=github"),
        ({"auth": "token", "source": GITHUB}, "preset=github"),
        ({"auth": "preset", "preset": "github", "source": {**GITHUB, "params": {"owner": "acme"}}}, "repo"),
    ):
        r = await cclient.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook", "config": config})
        assert r.status_code == 422 and said in r.json()["detail"], r.text


def sample_of(connector: str, trigger: str) -> dict:
    found = builtin()[connector].trigger(trigger)
    assert found is not None
    return dict(found.sample)


def test_each_instant_trigger_is_a_connectors_own_and_gives_the_fields_of_its_sample():
    given = {
        ("github", "new_issue"): (
            {"action": "opened", "issue": ISSUE, "repository": REPO}, {"X-GitHub-Event": "issues"}),
        ("slack", "new_message"): ({"type": "event_callback", "event": {
            "type": "message", "channel": "C1", "user": "U1", "text": "hi", "ts": "1.1"}}, {}),
        ("stripe", "new_customer"): ({"type": "customer.created", "data": {"object":
            sample_of("stripe", "new_customer")}}, {}),
        ("stripe", "new_payment"): (sample_of("stripe", "new_payment"), {}),
        ("zendesk", "new_ticket"): (TICKET, {}),
    }  # fmt: skip
    assert set(given) == set(push_triggers.PUSHES)
    for (connector, trigger), (body, headers) in given.items():
        params = {"github": GITHUB, "slack": SLACK}.get(connector, {}).get("params", {})
        found = push_triggers.item({"connector": connector, "trigger": trigger, "params": params}, body, headers)
        assert isinstance(found, dict), found
        sample = sample_of(connector, trigger)
        missing = set(sample) - set(found) - {"updated_at"}
        assert not missing, f"{connector}.{trigger} lacks {missing}"
        for key in set(sample) & set(found):  # the same kinds of value too: ids are numbers where the API's are
            if sample[key] is not None and found[key] is not None:
                assert type(sample[key]) is type(found[key]), f"{connector}.{trigger}.{key}"


def test_a_pull_request_counts_as_an_issue_as_in_githubs_list():
    body = {"action": "opened", "repository": REPO, "pull_request": {"id": 5, "title": "Fix", "url": "u"}}
    found = push_triggers.item(GITHUB, body, {"X-GitHub-Event": "pull_request"})
    assert isinstance(found, dict) and found["title"] == "Fix" and found["pull_request"]["url"] == "u"


def test_projects_as_code_make_a_new_trigger_for_another_event():
    from agentcanvas.services.manifest import _replaced

    def spec(source: dict | None, **config):
        given = {"source": source} if source else {}
        return {"kind": "webhook", "environment": None, "enabled": True,
                "config": {"auth": "preset", "preset": "github", **given, **config}}  # fmt: skip

    other = {**GITHUB, "params": {"owner": "acme", "repo": "web"}}
    assert _replaced(spec(GITHUB), spec(other)) and _replaced(spec(None), spec(GITHUB))
    assert not _replaced(spec(GITHUB), spec(GITHUB, input_mapping={"who": "{{ body.title }}"}))
