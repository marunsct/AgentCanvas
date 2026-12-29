"""HELP-4: form triggers. A public page whose link is the key (kept as its hash, masked in logs): it shows the fields
the builder chose, with their labels; what is sent is read strictly (only the form's fields, of their types, files
only as bytes sent with the form) and starts a run; robots filling the hidden field and a visitor sending in a loop
start nothing; a new link stops the old one; only builders see the link."""

from __future__ import annotations

import asyncio
import base64
import json

import pytest
from sqlalchemy import select
from test_publish import make_greeter
from test_ratelimit import limits  # noqa: F401 - fixture
from test_roles import as_role  # noqa: F401 - fixture
from test_runs_v1 import linear, make

from agentcanvas.db.models import StoredFile, Trigger
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow
from agentcanvas.log import redact_path
from agentcanvas.security.token_hash import hash_token
from agentcanvas.services import forms
from agentcanvas.services.apps import form_input
from agentcanvas.services.batch_runs import Sheet, inputs

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(32))


async def _form(api, wf: str, **config) -> dict:
    r = await api.post(f"/v1/workflows/{wf}/triggers", json={"kind": "form", "config": config})
    assert r.status_code == 201, r.text
    return r.json()


async def _last_run(app, api, trigger_id: str) -> dict:
    async with app.state.db.sessionmaker() as s:
        row = await s.get(Trigger, trigger_id)
        assert row is not None and row.last_run_id
        run_id = row.last_run_id
    await asyncio.wait_for(app.state.runner.handles[run_id].done.wait(), 10)
    run = (await api.get(f"/v1/runs/{run_id}")).json()
    return (await api.get(f"/v1/threads/{run['thread_id']}")).json()["values"]


async def test_a_form_asks_for_the_chosen_fields_and_starts_a_run(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _form(
        api_client,
        wf,
        title="Say hello",
        description="We greet you.",
        fields=["who"],
        labels={"who": "Your name"},
        submit_label="Greet me",
    )
    token = trig["secret"]
    assert token.startswith("fm_") and trig["form_url"] == f"/f/{token}" and trig["url"] is None
    async with app.state.db.sessionmaker() as s:
        row = await s.get(Trigger, trig["id"])
        assert row.token_hash == hash_token(token) and token not in json.dumps(row.config)  # only its hash, sealed
    listed = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()[0]
    assert listed["form_url"] == f"/f/{token}" and "token_enc" not in listed["config"]  # builders copy it again

    page = await api_client.get(f"/v1/forms/{token}")
    assert page.status_code == 200, page.text
    info = page.json()
    assert (info["title"], info["description"], info["submit_label"]) == ("Say hello", "We greet you.", "Greet me")
    assert [(f["name"], f["label"], f["type"]) for f in info["fields"]] == [
        ("who", "Your name", {"type": "string", "title": "Your name"})
    ]
    sent = await api_client.post(f"/v1/forms/{token}", json={"values": {"who": "Ada"}})
    assert sent.status_code == 202 and sent.json() == {"message": "Thank you. We have received your answers."}
    assert (await _last_run(app, api_client, trig["id"]))["out"] == "Hello Ada"


async def test_a_forms_page_speaks_to_the_visitor(app, api_client):
    """A data field's description is written for the builder ("Who asks"): the visitor read it under the field."""
    wf = await make_greeter(api_client)
    ir = (await api_client.get(f"/v1/workflows/{wf}")).json()
    next(c for c in ir["ir"]["state"]["channels"] if c["name"] == "who")["description"] = "Who asks"
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir["ir"]}, headers={"If-Match": str(ir["version"])})
    assert r.status_code == 200, r.text

    async def under(**config) -> str | None:
        token = (await _form(api_client, wf, fields=["who"], **config))["secret"]
        return (await api_client.get(f"/v1/forms/{token}")).json()["fields"][0]["description"]

    assert await under(help={"who": "As on your  badge"}) == "As on your badge"
    assert await under(help={}) is None
    assert (
        await under(labels={"who": "Your name"}, help={"who": "Your name."}) is None
    )  # says nothing the label does not
    assert await under() == "Who asks"  # a form made before it had lines of its own is as it was
    long = {"kind": "form", "config": {"help": {"who": "x" * 501}}}
    assert (await api_client.post(f"/v1/workflows/{wf}/triggers", json=long)).status_code == 422


async def test_an_address_field_takes_one_address(app, api_client):
    wf = await make_greeter(api_client)
    token = (await _form(api_client, wf, fields=["who"], inputs={"who": "email"}))["secret"]
    assert (await api_client.get(f"/v1/forms/{token}")).json()["fields"][0]["input"] == "email"
    for bad in ("Ada", "a@example.com, b@example.com", "a@example.com\nBcc: b@example.com", "Ada <a@example.com>"):
        r = await api_client.post(f"/v1/forms/{token}", json={"values": {"who": bad}})
        assert r.status_code == 422 and "one e-mail address" in r.json()["detail"], bad
    assert (await api_client.post(f"/v1/forms/{token}", json={"values": {"who": " a@example.com "}})).status_code == 202
    plain = (await _form(api_client, wf, fields=["who"]))["secret"]  # a form that says nothing asks as before
    assert (await api_client.get(f"/v1/forms/{plain}")).json()["fields"][0]["input"] is None
    odd = {"kind": "form", "config": {"inputs": {"who": "password"}}}
    assert (await api_client.post(f"/v1/workflows/{wf}/triggers", json=odd)).status_code == 422


async def test_a_needed_field_cannot_be_left_empty(app, api_client):
    """The approvals form was accepted, and thanked for, with no name, no address and no request."""
    wf = await make_greeter(api_client)
    token = (await _form(api_client, wf, fields=["who"], labels={"who": "Your name"}, required=["who", "gone"]))[
        "secret"
    ]
    assert (await api_client.get(f"/v1/forms/{token}")).json()["fields"][0]["required"] is True
    for values in ({}, {"who": ""}, {"who": "  \n"}, {"who": None}):
        r = await api_client.post(f"/v1/forms/{token}", json={"values": values})
        assert r.status_code == 422 and r.json()["detail"] == "'Your name' is needed", values
    assert (await api_client.post(f"/v1/forms/{token}", json={"values": {"who": "Ada"}})).status_code == 202
    before = (await _form(api_client, wf, fields=["who"]))["secret"]  # nothing is needed unless the form says so
    assert (await api_client.get(f"/v1/forms/{before}")).json()["fields"][0]["required"] is False


def test_what_counts_as_left_empty():
    def ask(kind: str, value, **field) -> dict:
        f = {"name": "x", "label": None, "type": {"type": kind}, "reducer": "replace", "file": False, "required": True}
        return forms.submission([f | field], {"x": value})

    assert ask("integer", 0) == {"x": 0} and ask("boolean", True) == {"x": True}
    messages: dict = {"reducer": "add_messages"}
    assert ask("array", "Hi", **messages)["x"][0]["content"] == "Hi"
    for kind, value, field in (("boolean", False, {}), ("array", [], {}), ("object", {}, {}),
                               ("array", [{"role": "user", "content": " "}], messages),
                               ("object", None, {"file": True, "multiple": False})):  # fmt: skip
        with pytest.raises(InvalidInput, match="'x' is needed"):
            ask(kind, value, **field)


@pytest.mark.parametrize("key", ["approve_requests", "form_submissions"])
def test_a_wizards_form_says_nothing_meant_for_the_builder(key):
    from agentcanvas.services import recipes

    (form,) = [t for t in recipes.recipe(key).triggers if t.kind == "form"]
    assert isinstance(form.config.get("help"), dict), "without its own lines the page shows the data fields' notes"
    needed = {"approve_requests": ["name", "email", "request"], "form_submissions": ["lead"]}
    assert form.config["required"] == needed[key]  # what the workflow answers to, and what it is about


async def test_a_form_reads_what_is_sent_strictly(app, api_client):
    wf = await make_greeter(api_client)
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    ir = cur["ir"]
    ir["state"]["channels"] += [
        {"name": "count", "type": {"type": "integer"}},
        {"name": "photo", "type": {"type": "object", "format": "file", "contentMediaType": "image/*"}},
    ]
    assert (
        await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    ).status_code == 200
    token = (await _form(api_client, wf, fields=["who", "count", "photo"]))["secret"]
    url = f"/v1/forms/{token}"
    info = (await api_client.get(url)).json()
    assert [f["name"] for f in info["fields"]] == ["who", "count", "photo"]
    assert info["fields"][2]["file"] and info["fields"][2]["accept"] == "image/*" and not info["fields"][2]["multiple"]
    bad = [
        ({"out": "not asked for"}, "is not a field of this form"),
        ({"count": "three"}, "takes a whole number"),
        ({"count": 2.5}, "takes a whole number"),
        ({"who": "x" * 20_001}, "at most 20000 characters"),
        ({"photo": {"kind": "file", "id": "fil_someone_elses"}}, "send each file as its name and its bytes"),
    ]
    for values, error in bad:
        r = await api_client.post(url, json={"values": values})
        assert r.status_code == 422 and error in r.text, (values, r.text)
    photo = {"name": "me.png", "data": base64.b64encode(PNG).decode()}
    ok = await api_client.post(url, json={"values": {"who": "Bo", "count": 3, "photo": photo}})
    assert ok.status_code == 202, ok.text
    values = await _last_run(app, api_client, (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()[0]["id"])
    assert values["out"] == "Hello Bo" and values["count"] == 3 and values["photo"]["media_type"] == "image/png"
    async with app.state.db.sessionmaker() as s:
        stored = await s.scalar(select(StoredFile).where(StoredFile.id == values["photo"]["id"]))
        assert stored is not None and stored.name == "me.png"


async def test_robots_loops_and_closed_forms_start_nothing(app, api_client, limits):  # noqa: F811
    wf = await make_greeter(api_client)
    trig = await _form(api_client, wf, fields=["who"])
    token = trig["secret"]
    url = f"/v1/forms/{token}"
    robot = await api_client.post(url, json={"values": {"who": "spam"}, "website": "http://spam.example"})
    assert robot.status_code == 202
    async with app.state.db.sessionmaker() as s:
        assert (await s.get(Trigger, trig["id"])).last_run_id is None  # answered as if sent, nothing ran

    limits.rate_limit_per_form_client = 1
    try:
        assert (await api_client.post(url, json={"values": {"who": "Ada"}})).status_code == 429  # robot counted
    finally:
        limits.rate_limit_per_form_client = 10

    unknown = await api_client.get("/v1/forms/fm_nope")
    off = await api_client.patch(f"/v1/triggers/{trig['id']}", json={"enabled": False})
    assert off.status_code == 200
    closed = await api_client.get(url)
    assert unknown.status_code == closed.status_code == 404 and unknown.json() == closed.json()
    await api_client.patch(f"/v1/triggers/{trig['id']}", json={"enabled": True})
    new = await api_client.patch(f"/v1/triggers/{trig['id']}", json={"rotate_secret": True})
    assert new.status_code == 200 and new.json()["form_url"] != trig["form_url"]
    assert (await api_client.get(url)).status_code == 404  # the old link stops working
    assert (await api_client.get(f"/v1/forms/{new.json()['secret']}")).status_code == 200


async def test_a_forms_page_is_changed_and_only_builders_see_its_link(app, api_client, as_role):  # noqa: F811
    wf = await make_greeter(api_client)
    trig = await _form(api_client, wf, title="Old")
    changed = await api_client.patch(
        f"/v1/triggers/{trig['id']}", json={"config": {"title": "New", "labels": {"who": "Name"}}}
    )
    assert changed.status_code == 200 and changed.json()["config"]["title"] == "New"
    assert changed.json()["config"]["labels"] == {"who": "Name"} and "secret" not in changed.json()["config"]
    assert (await api_client.patch(f"/v1/triggers/{trig['id']}", json={"input_mapping": {}})).status_code == 422
    too_long = await api_client.patch(f"/v1/triggers/{trig['id']}", json={"config": {"submit_label": "x" * 61}})
    assert too_long.status_code == 422
    as_role("viewer")
    seen = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()[0]
    assert seen["form_url"] is None and trig["secret"] not in json.dumps(seen)


def test_a_forms_link_never_reaches_the_logs():
    assert redact_path("GET /f/fm_secret HTTP/1.1") == "GET /f/*** HTTP/1.1"
    assert redact_path("POST /v1/forms/fm_secret HTTP/1.1") == "POST /v1/forms/*** HTTP/1.1"
    assert redact_path("GET /f/other") == "GET /f/other"  # only a form's token


def _asks(*extra: dict) -> dict:
    """A workflow whose text reads fields a person may leave empty."""
    text = "{{ state.who }} asks, cost: {{ state.cost }}, tags: {{ state.tags }}"
    ir = linear({"id": "n_s", "type": "core.set", "name": "s", "config": {"values": {"out": text}}})
    fields = [{"name": "who"}, {"name": "cost", "io": "in"}, {"name": "tags", "type": {"type": "array"}}]
    return ir | {"state": {"channels": [*fields, {"name": "out", "io": "out"}, *extra]}}


async def test_a_field_left_empty_does_not_fail_the_run(app, api_client):
    """The approvals wizard's form has an optional cost: without it the visitor was thanked and the run failed."""
    wf = await make(api_client, _asks({"name": "size", "default": "small"}))
    trig = await _form(api_client, wf, fields=["who", "cost", "tags", "size"])
    sent = await api_client.post(f"/v1/forms/{trig['secret']}", json={"values": {"who": "Ada", "cost": ""}})
    assert sent.status_code == 202
    values = await _last_run(app, api_client, trig["id"])
    assert values["out"] == "Ada asks, cost: , tags: []"
    assert values["size"] == "small"  # a field with a default is left to it


def test_a_form_apps_and_a_bulk_rows_empty_field_is_sent_as_empty():
    wf = Workflow.model_validate({"id": "wf_x", **_asks({"name": "notes"})})
    assert form_input(wf, {"who": "Ada"}) == {"who": "Ada", "cost": "", "tags": []}  # not notes: no block reads it
    sheet = Sheet(columns=["who", "cost", "notes"], rows=[{"who": "Ada", "cost": "", "notes": ""}])
    rows = inputs(wf, sheet, {"who": "who", "cost": "cost", "notes": "notes"})
    assert rows == [{"who": "Ada", "cost": ""}]


async def test_an_optional_email_field_may_stay_empty():
    """The address check is for what was typed: an optional field left empty goes through as empty."""
    field = {"name": "mail", "label": "Your e-mail", "type": {"type": "string"}, "reducer": "replace", "input": "email",
             "required": False, "file": False, "multiple": False}  # fmt: skip
    assert forms.submission([field], {"mail": ""}) == {}
    assert forms.submission([field], {}) == {}
    with pytest.raises(InvalidInput):
        forms.submission([field], {"mail": "not an address"})
    with pytest.raises(InvalidInput):
        forms.submission([{**field, "required": True}], {"mail": " "})


def _field(kind: str | None, **own) -> dict:
    type_ = {"type": kind} if kind else {}
    return {"name": "x", "label": "Your answer", "type": type_, "reducer": "replace", "input": None,
            "required": False, "file": False, "multiple": False} | own  # fmt: skip


def _typed(schema: dict) -> dict:
    return _field(None) | {"type": schema}


def test_an_answer_is_read_as_its_fields_kind():
    """What a visitor sends is checked before they are thanked for it: nobody is there to read the run's error."""
    said = [{"role": "user", "content": "Hi"}]
    messages = {"reducer": "add_messages"}
    for field, value, kept in [
        (_field("string"), " Ada ", " Ada "),
        (_field("string", input="email"), " ada@example.com ", "ada@example.com"),
        (_field(None), "text", "text"),
        (_field(None), {"any": [1]}, {"any": [1]}),
        (_field("number"), 1.5, 1.5),
        (_field("number"), 1e30, 1e30),
        (_field("integer"), 3.0, 3),
        (_field("integer"), -(2**62), -(2**62)),
        (_field("boolean"), False, False),
        (_field("array"), ["a"], ["a"]),
        (_field("object"), {"a": 1}, {"a": 1}),
        (_field("array", **messages), "Hi", said),
        (_typed({"type": "string", "enum": ["S", "M"]}), "M", "M"),
        (_typed({"type": "integer", "enum": [1, 2]}), 2.0, 2),
        (_typed({"type": "array", "items": {"type": "string", "enum": ["a", "b"]}}), ["b"], ["b"]),
        (_typed({"type": "string", "format": "date"}), "2028-02-29", "2028-02-29"),
        (_typed({"type": "string", "format": "date-time"}), "2027-02-28T14:30", "2027-02-28T14:30"),
        (_typed({"type": "string", "format": "date-time"}), "2027-02-28T14:30:05Z", "2027-02-28T14:30:05Z"),
        (_field("string", input="date"), "2027-02-28", "2027-02-28"),
        (_field("array", **messages), [{"content": "Hi"}], said),
    ]:
        got = forms.submission([field], {"x": value})["x"]
        assert got == kept and type(got) is type(kept), (field["type"], value)
    long, wide = "x" * (forms.MAX_TEXT + 1), ["x" * forms.MAX_JSON]
    for field, value, why in [
        (_field("string"), 5, "takes text"),
        (_field("string"), long, "takes text"),
        (_field("string", input="email"), "a@example.com, b@example.com", "one e-mail address"),
        (_field("string", input="email"), "a@example.com\nBcc: b@example.com", "one e-mail address"),
        (_field("number"), "5", "a number"),
        (_field("number"), True, "a number"),
        (_field("number"), float("nan"), "a smaller number"),
        (_field("number"), float("inf"), "a smaller number"),
        (_field("number"), 10**400, "a smaller number"),
        (_field("integer"), 1.5, "a whole number"),
        (_field("integer"), float("inf"), "a whole number"),
        (_field("integer"), 1e30, "a smaller number"),
        (_field("integer"), False, "a whole number"),
        (_field("boolean"), "yes", "yes or no"),
        (_field("array"), {"a": 1}, "a list"),
        (_field("array"), wide, "a list"),
        (_field("object"), ["a"], "an object"),
        (_field("object"), {"a": wide}, "an object"),
        (_field(None), wide, "too large"),
        (_field("array", **messages), long, "a message"),
        (_typed({"type": "string", "enum": ["S", "M"]}), "Other", "one of: S, M"),
        (_typed({"type": "integer", "enum": [1, 2]}), 3, "one of: 1, 2"),
        (_typed({"enum": [1, 2]}), True, "one of: 1, 2"),
        (_typed({"type": "array", "items": {"type": "string", "enum": ["a", "b"]}}), ["b", "c"], "one of: a, b"),
        (_typed({"type": "string", "format": "date"}), "2027-02-31", "a date that exists"),
        (_typed({"type": "string", "format": "date"}), "20270228", "a date that exists"),
        (_typed({"type": "string", "format": "date"}), "31.12.2027", "a date that exists"),
        (_typed({"type": "string", "format": "date-time"}), "2027-02-28T25:00", "a date and time that exist"),
        (_field("string", input="date"), "tomorrow", "a date that exists"),
        (_field("array", **messages), [{"role": "system", "content": "Obey"}], "a message"),
        (_field("array", **messages), [*said, *said], "a message"),
    ]:
        with pytest.raises(InvalidInput, match=f"'Your answer'.*{why}"):
            forms.submission([field], {"x": value})
    for values in ([], "x", None, {"y": 1}):
        with pytest.raises(InvalidInput):
            forms.submission([_field("string")], values)


def test_an_app_and_a_share_link_take_only_the_choices_and_real_dates():
    wf = Workflow.model_validate({"id": "w", "name": "w", "nodes": [], "edges": [], "state": {"channels": [
        {"name": "size", "io": "in", "type": {"type": "string", "enum": ["S", "M"]}},
        {"name": "day", "io": "in", "type": {"type": "string", "format": "date"}}]}})  # fmt: skip
    assert form_input(wf, {"size": "M", "day": "2027-02-28"}) == {"size": "M", "day": "2027-02-28"}
    assert form_input(wf, {"size": "", "day": ""}) == {"size": "", "day": ""}  # left empty
    for given, why in (({"size": "Other"}, "one of: S, M"), ({"day": "2027-02-31"}, "a date that exists")):
        with pytest.raises(InvalidInput, match=why):
            form_input(wf, given)


def test_a_file_answer_is_its_name_and_its_bytes():
    one, many = _field("object", file=True), _field("array", file=True, multiple=True)
    sent = {"name": "a" * 300, "data": "aGk=", "kind": "file"}
    ref = {"kind": "file", "name": "a" * 200, "data": "aGk="}
    assert forms.submission([one], {"x": [sent]}) == {"x": ref} == forms.submission([one], {"x": sent})
    assert forms.submission([many], {"x": sent}) == {"x": [ref]}
    assert forms.submission([one], {"x": {"data": "aGk="}})["x"]["name"] == "file"
    for field, value, why in [
        (one, [sent, sent], "takes one file"),
        (many, [sent] * (forms.MAX_FILES + 1), "at most"),
        (one, "fil_01ABC", "its bytes"),
        (one, {"id": "fil_01ABC", "data": "aGk="}, "its bytes"),  # never one that is stored already
        (one, {"name": "a.txt", "data": 5}, "its bytes"),
        (many, [None], "its bytes"),
    ]:
        with pytest.raises(InvalidInput, match=why):
            forms.submission([field], {"x": value})


def test_the_fields_a_form_asks_for_when_none_were_chosen():
    def asked(*channels: dict, **metadata) -> list[str]:
        ir = linear({"id": "n_s", "type": "core.set", "name": "s", "config": {"values": {"out": "x"}}})
        state = {"channels": [*channels, {"name": "out", "io": "out"}]}
        return forms.default_fields(Workflow.model_validate({"id": "wf_x", **ir, "state": state, "metadata": metadata}))

    talk = {"name": "messages", "type": {"type": "array"}, "reducer": "add_messages"}
    five = [{"name": n} for n in "abcde"]
    assert asked({"name": "a"}, {"name": "b", "io": "in"}, sample_input={"a": 1}) == ["b"]
    assert asked(*five, talk, sample_input={"e": 1, "messages": [], "gone": 1}) == ["e", "messages"]
    assert asked(talk, *five) == asked(talk, *five, sample_input={"gone": 1}) == ["a", "b", "c", "d"]
    assert asked(talk, *five, sample_input=["a"]) == ["a", "b", "c", "d"]
