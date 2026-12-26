"""Business connector manifests: the shipped ones load, schema.json is current, and a manifest that could reach
somewhere it should not, or would fail at run time, is refused when it is loaded."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from agentcanvas import connectors
from agentcanvas.connectors.manifest import builtin, json_schema, parse
from agentcanvas.errors import InvalidInput
from agentcanvas.registry import HERE

GOOD = {
    "id": "acme",
    "title": "Acme",
    "description": "test",
    "category": "Test",
    "auth": {"type": "api_key"},
    "params": [{"name": "subdomain", "title": "Subdomain", "pattern": "^[a-z0-9-]{1,63}$", "example": "demo"}],
    "base_url": "https://{{ params.subdomain }}.acme.test/api",
    "allowed_hosts": ["{{ params.subdomain }}.acme.test"],
    "test": "me",
    "actions": [
        {
            "name": "me",
            "title": "Me",
            "description": "me",
            "effect": "read",
            "request": {"method": "GET", "path": "/me"},
        }
    ],
}


def bad(**change) -> dict:
    m = copy.deepcopy(GOOD)
    for path, value in change.items():
        target = m
        keys = path.split("__")
        for k in keys[:-1]:
            target = target[int(k)] if k.isdigit() else target[k]
        target[keys[-1]] = value
    return m


def test_the_shipped_manifests_load_and_the_schema_file_is_current():
    assert set(builtin()) >= {"slack", "github", "airtable"}
    on_disk = json.loads((HERE / "connectors" / "schema.json").read_text())
    assert on_disk == json_schema(), "run: uv run python -m agentcanvas.connectors.manifest"


def test_a_good_manifest_parses():
    m = parse(GOOD)
    assert m.action("me") is not None and m.scopes() == []


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"params__0__pattern": "[a-z]+"}, "anchored"),
        ({"params__0__example": "Not Valid!"}, "example"),
        ({"base_url": "http://demo.acme.test/api"}, "https"),
        ({"base_url": "https://evil.test/api"}, "allowed host"),
        ({"allowed_hosts": ["*"]}, "host name"),
        ({"allowed_hosts": ["10.0.0.1"]}, "host name"),
        ({"test": "nothing"}, "not a read action"),
        ({"actions__0__effect": "write"}, "not a read action"),
        ({"actions__0__request": {"method": "GET", "path": "me"}}, "starts with /"),
        ({"actions__0__request": {"method": "GET", "path": "/me", "url": "https://x.acme.test"}}, "not both"),
        ({"actions__0__request": {"method": "GET", "path": "/me", "headers": {"Authorization": "x"}}}, "header"),
        ({"actions__0__request": {"method": "GET", "path": "/{{ args.x "}}, "template"),
        ({"actions__0__input_schema": {"type": "array"}}, "object schema"),
        ({"actions__0__input_schema": {"type": "object", "properties": {"a": {"type": "nope"}}}}, "JSON Schema"),
        ({"actions": [GOOD["actions"][0], GOOD["actions"][0]]}, "repeat"),
        (
            {
                "auth": {
                    "type": "oauth2",
                    "issuer": "https://acme.test",
                    "authorize_url": "http://acme.test/a",
                    "token_url": "https://acme.test/t",
                }
            },
            "https",
        ),
        (
            {
                "auth": {
                    "type": "oauth2",
                    "issuer": "https://acme.test",
                    "authorize_url": "https://acme.test/a",
                    "token_url": "https://acme.test/t",
                    "send_resource": True,
                }
            },
            "send_resource",
        ),
        ({"hooks": ["run_anything"]}, "hooks"),
        ({"id": "Acme Corp"}, "id"),
    ],
)
def test_a_manifest_that_could_misbehave_is_refused(change, says):
    with pytest.raises(InvalidInput) as err:
        parse(bad(**change))
    assert says.lower() in str(err.value).lower(), str(err.value)


def test_paginate_needs_where_the_items_are():
    m = bad()
    m["actions"][0]["paginate"] = {"style": "cursor", "cursor_path": "next", "cursor_param": "c"}
    with pytest.raises(InvalidInput, match="items_path"):
        parse(m)


def test_an_organisation_s_own_manifest_may_not_name_hooks():
    with pytest.raises(InvalidInput, match="hooks"):
        connectors.custom({**GOOD, "hooks": ["sign"]})
    assert connectors.custom(GOOD).id == "acme"


def test_a_setting_must_match_its_pattern_before_it_goes_into_a_host():
    m = parse(GOOD)
    assert connectors.check_params(m, {"subdomain": "demo"}) == {"subdomain": "demo"}
    for hostile in ("evil.test/x", "demo.evil.test#", "a@b", "x" * 64):
        with pytest.raises(InvalidInput):
            connectors.check_params(m, {"subdomain": hostile})
    with pytest.raises(InvalidInput, match="no setting"):
        connectors.check_params(m, {"other": "x"})
    with pytest.raises(connectors.ConnectorOff):
        connectors.check_params(m, {})


def test_an_upgrade_gives_no_agent_a_new_action_that_changes_something():
    """An app block that lists no actions may take "every action", some without asking a person (`approval: none`): a
    write action added to a connector in use is offered only to a block that lists it (`opt_in`)."""
    from pathlib import Path

    from agentcanvas.connectors import blocks

    known = set((Path(__file__).parent / "data" / "connector_writes_by_default.txt").read_text().split())
    offered = {
        f"{m.id}.{a.name}"
        for m in builtin().values()
        for a in blocks.chosen({"connector": m.id, "approval": "none"})
        if a.effect == "write"
    }
    assert offered == known, "a new write action needs opt_in: true (only a new connector's belong in the list)"
    github = blocks.chosen({"connector": "github", "approval": "none"})
    assert "merge_pull_request" not in [a.name for a in github] and "get_pull_request" in [a.name for a in github]
    listed = {"connector": "github", "actions": ["merge_pull_request"]}
    assert [a.name for a in blocks.chosen(listed)] == ["merge_pull_request"]


def test_airtable_s_help_names_the_scope_its_pickers_need():
    """Without schema.bases:read Airtable answers 403 when someone chooses a base or a table from a list."""
    page = (Path(__file__).parents[3] / "docs/user-guide/connectors/airtable.md").read_text()
    for said in (builtin()["airtable"].auth.help, page):
        assert all(s in said for s in ("data.records:read", "data.records:write", "schema.bases:read"))
