"""LAST-C: n8n's app nodes, web requests and triggers become app steps, HTTP request steps and triggers of ours, with
their settings; what does not map stays a placeholder that says why; and no credential in a file is ever kept."""

from __future__ import annotations

import json
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from agentcanvas import connectors
from agentcanvas.connectors import blocks
from agentcanvas.connectors.manifest import builtin
from agentcanvas.expr import eval_condition, render_template
from agentcanvas.importers import TRIGGERS, import_document, n8n_apps, steps
from agentcanvas.ir.models import Workflow
from agentcanvas.services.triggers import Cron, map_input
from agentcanvas.validation import validate

P = "/v1/projects/prj_default"
FILES = Path(__file__).parent / "importers"
SHEET = "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms"
HOSTILE = 'Ana "x", "y": {{ 7 * 7 }}\n\\'


def _load(name: str) -> dict:
    return json.loads((FILES / f"{name}.json").read_text())


def _read(doc: dict) -> tuple[Workflow, list[str], list[dict]]:
    _, ir, report, _ = import_document(doc, wf_id="wf_new")
    return Workflow.model_validate(ir), report, ir["metadata"].get(TRIGGERS, [])


def _node(name: str, kind: str, /, **parameters: Any) -> dict:
    return {"name": name, "type": f"n8n-nodes-base.{kind}", "parameters": parameters, "position": [0, 0]}


def _flow(*nodes: dict, **extra: Any) -> dict:
    links = {a["name"]: {"main": [[{"node": b["name"], "type": "main", "index": 0}]]}
             for a, b in pairwise(nodes)}  # fmt: skip
    return {"nodes": list(nodes), "connections": links, **extra}


def _step(wf: Workflow, name: str) -> dict:
    return next(n.config for n in wf.nodes if n.name == name)


def _args(wf: Workflow, name: str, /, **state: Any) -> dict:
    """What the step hands its action, checked by the action's own schema."""
    config = _step(wf, name)
    act = builtin()[config["connector"]].action(config["action"])
    assert act is not None
    args = blocks.coerce(act.input_schema, {k: render_template(v, state) for k, v in config["arguments"].items()})
    connectors.check_args(act, args)
    return args


def test_a_webhook_a_sheet_an_e_mail_and_a_slack_message():
    wf, report, (hook,) = _read(_load("n8n_lead_webhook"))
    assert hook["kind"] == "webhook" and hook["config"]["auth"] == "token"
    body = {"name": HOSTILE, "email": "ana@example.com"}
    state = map_input(hook["config"]["input_mapping"], body, keep_types=True, headers={"x-form": "contact"})
    assert state == {**body, "x_form": "contact"}
    assert _args(wf, "add_to_sheet", **state) == {
        "spreadsheet_id": SHEET, "range": "'Leads'", "values": [HOSTILE, "ana@example.com", "Website", ""],
    }  # fmt: skip
    mail = _args(wf, "welcome_mail", **{**state, "name": "Ana"})
    assert mail["to"] == ["ana@example.com"] and mail["cc"] == ["sales@example.com", "desk@example.com"]
    assert mail["subject"] == "Welcome, Ana" and mail["html"].startswith("<p>Hello Ana,</p>")
    assert mail["text"] == "Hello Ana,\nthank you for writing."
    sent = _args(wf, "tell_sales", **state, welcome_mail_result={"id": "m9"})
    assert sent["channel"] == "C0123456789" and sent["text"].endswith("(contact), e-mail m9")
    preview = {"ok": True, "status": "preview", "summary": "…"}  # a test run sends nothing, and goes on
    assert _args(wf, "tell_sales", **state, welcome_mail_result=preview)["text"].endswith("e-mail ")
    assert any("Name, Email, Source, Notes" in line for line in report)
    assert any("New secret address" in line for line in report)


def test_a_schedule_and_web_requests():
    wf, report, (cron,) = _read(_load("n8n_schedule_http"))
    assert cron == {"kind": "cron", "name": "Every weekday", "config": {
        "schedule": "30 8 * * 1,2,3,4,5", "timezone": "Europe/Lisbon", "input": {}}}  # fmt: skip
    asked = _step(wf, "read_stock")
    assert asked["method"] == "GET" and asked["query"] == {"warehouse": "lisbon"}
    assert asked["headers"] == {"Accept": "application/json"}
    got = {"status": "sent", "body": {"item": {"count": 3, "sku": "A1", "name": 'Nut "M4"'}}}
    rule = _step(wf, "low")["cases"][0]["when"]
    assert eval_condition(rule, {"read_stock_result": got})
    assert not eval_condition(rule, {"read_stock_result": {"status": "preview", "body": None}})
    order = _step(wf, "order_more")
    sent = json.loads(render_template(order["raw_body"], {"read_stock_result": got}))
    assert sent == {"sku": "A1", "note": 'From Nut "M4"', "count": 20, "client_secret": ""}
    assert render_template(order["url"], {"read_stock_result": got}) == "https://api.example.com/v1/orders/A1"
    assert not any("rewrite it" in line for line in report)


def test_a_gmail_trigger_reads_the_e_mail_its_steps_use():
    wf, report, (trig,) = _read(_load("n8n_gmail_trigger"))
    assert trig["config"]["params"] == {"label": "INBOX"}
    sample = builtin()["gmail"].trigger("new_email").sample  # type: ignore[union-attr]
    state = map_input(trig["config"]["input_mapping"], sample, keep_types=True)
    assert _args(wf, "new_mail_read", **state) == {"id": sample["id"]}
    names = {n.id: n.name for n in wf.nodes} | {"START": "START", "END": "END"}
    flow = {(names[e.source.node], names[e.target.node]) for e in wf.edges if e.kind == "flow"}
    assert {("START", "new_mail_read"), ("new_mail_read", "write_answer"), ("write_answer", "reply")} <= flow
    assert ("START", "write_answer") not in flow
    prompt = next(n.config["prompt"] for n in wf.nodes if n.name == "write_answer")
    assert "{{ state.new_mail_email.subject }}" in prompt
    assert any("subject:help" in line for line in report)


SLACK_KEY = "xoxb-" + "1234567890-abcdefghij"
SECRETS = ["PLAIN-QUERY-KEY-1", "PLAIN-HEADER-KEY-22", "PLAIN-BODY-KEY-333", "q8YtR2vKc1LwZx9P", "httpHeaderAuth",
           SLACK_KEY, "ghp_" + "a" * 36, "hunter2hunter2", "PLAIN-SET-KEY-4444", "userinfo-pass"]  # fmt: skip


def test_no_credential_in_a_file_is_kept_or_reported():
    lead, stock = _load("n8n_lead_webhook"), _load("n8n_schedule_http")
    post = _node("Post", "httpRequest", method="POST", url="https://ana:userinfo-pass@api.example.com/x?token=hunter2hunter2",
                 sendBody=True, bodyParameters={"parameters": [
                     {"name": "password", "value": "hunter2hunter2"},
                     {"name": "note", "value": SLACK_KEY},
                     {"name": "session_token", "value": "={{ $json.token }}"}]})  # fmt: skip
    odd = _flow(
        _node("Start", "manualTrigger"),
        _node("Config", "set", assignments={"assignments": [
            {"name": "apiKey", "value": "PLAIN-SET-KEY-4444"}, {"name": "region", "value": "eu"}]}),
        post,
        _node("Say", "slack", channelId="C1", text="the key is ghp_" + "a" * 36),
        _node("Bad", "slack", channelId="C1", text="={{ $json.x + '" + SLACK_KEY + "' }}"),
    )  # fmt: skip
    for doc in (lead, stock, odd):
        _, ir, report, _ = import_document(doc, wf_id="wf_new")
        text = json.dumps([ir, report], ensure_ascii=False)
        assert not [s for s in SECRETS if s in text]
    wf, report, _ = _read(odd)
    config = _step(wf, "post")
    assert config["url"] == "https://api.example.com/x"
    assert config["body"] == {"session_token": "{{ state.token }}"}  # a value of the run is no credential of the file
    assert _step(wf, "config")["values"] == {"api_key": "", "region": "eu"}
    assert any("'password'" in line and "Sign in with" in line for line in report)


# ---- one node at a time ----
RL = {"__rl": True, "mode": "list"}
MAPPED = [
    ("slack", {"operation": "post", "channel": "#general", "text": "Hi"}, "post_message",
     {"channel": "#general", "text": "Hi"}),
    ("slack", {"channelId": {**RL, "value": "C1"}, "text": "Hi", "otherOptions": {"thread_ts": {"replyValues": {
        "thread_ts": "1.2"}}}}, "post_message", {"channel": "C1", "text": "Hi", "thread_ts": "1.2"}),
    ("slack", {"resource": "reaction", "operation": "add", "channelId": "C1", "timestamp": "1766570400.000100",
               "name": ":eyes:"}, "add_reaction",
     {"channel": "C1", "timestamp": "1766570400.000100", "name": "eyes"}),
    ("gmail", {"operation": "get", "messageId": "18d2"}, "read_email", {"id": "18d2"}),
    ("gmail", {"operation": "getAll", "filters": {"q": "invoice", "readStatus": "unread", "labelIds": ["INBOX"]}},
     "search_emails", {"query": "invoice is:unread", "label": "INBOX"}),
    ("gmail", {"operation": "markAsRead", "messageId": "18d2"}, "mark_as_read", {"id": "18d2"}),
    ("gmail", {"resource": "draft", "subject": "S", "message": "M", "emailType": "text",
               "options": {"sendTo": "a@example.com"}}, "create_draft",
     {"to": ["a@example.com"], "subject": "S", "text": "M"}),
    ("googleSheets", {"documentId": {"__rl": True, "mode": "url",
                                     "value": f"https://docs.google.com/spreadsheets/d/{SHEET}/edit#gid=0"},
                      "sheetName": {"__rl": True, "mode": "name", "value": "Leads"}}, "read_rows",
     {"spreadsheet_id": SHEET, "sheet": "Leads"}),
    ("airtable", {"operation": "search", "base": {**RL, "value": "appABCDEFGHIJKLMN"},
                  "table": {**RL, "value": "tblABCDEFGHIJKLMN"}, "filterByFormula": "{Score} > 5"}, "list_records",
     {"base_id": "appABCDEFGHIJKLMN", "table": "tblABCDEFGHIJKLMN", "filter": "{Score} > 5"}),
    ("airtable", {"operation": "upsert", "base": "appABCDEFGHIJKLMN", "table": "Leads", "columns": {
        "mappingMode": "defineBelow", "value": {"Email": "a@example.com", "Score": 9}, "matchingColumns": ["Email"],
        "schema": [{"id": "id"}, {"id": "Email"}, {"id": "Score"}, {"id": "Untouched"}]}}, "upsert_record",
     {"base_id": "appABCDEFGHIJKLMN", "table": "Leads", "fields": {"Email": "a@example.com", "Score": "9"},
      "match_on": ["Email"]}),
    ("github", {"owner": {**RL, "value": "acme"}, "repository": {"__rl": True, "mode": "url",
                "value": "https://github.com/acme/app"}, "title": "T", "body": "B", "labels": [{"label": "bug"}]},
     "create_issue", {"owner": "acme", "repo": "app", "title": "T", "body": "B", "labels": ["bug"]}),
    ("github", {"operation": "edit", "owner": "acme", "repository": "app", "issueNumber": 7,
                "editFields": {"state": "closed", "assignees": [{"assignee": "ana"}]}}, "update_issue",
     {"owner": "acme", "repo": "app", "number": 7, "state": "closed", "assignees": ["ana"]}),
    ("microsoftOutlook", {"toRecipients": "a@example.com,b@example.com", "subject": "S", "bodyContent": "<b>M</b>"},
     "send_email", {"to": ["a@example.com", "b@example.com"], "subject": "S", "body": "<b>M</b>", "html": True}),
    ("microsoftTeams", {"teamId": {**RL, "value": "11111111-2222-3333-4444-555555555555"},
                        "channelId": {**RL, "value": "19:abc@thread.tacv2"}, "message": "Hi"}, "post_message",
     {"team_id": "11111111-2222-3333-4444-555555555555", "channel_id": "19:abc@thread.tacv2", "text": "Hi"}),
    ("jira", {"project": "PROJ", "issueType": {**RL, "value": "10001", "cachedResultName": "Bug"}, "summary": "S",
              "additionalFields": {"description": "D"}}, "create_issue",
     {"project": "PROJ", "issue_type": "Bug", "summary": "S", "description": "D"}),
    ("googleCalendar", {"calendar": {**RL, "value": "team@example.com"}, "start": "2026-12-30T00:00:00",
                        "end": "2026-12-31T00:00:00", "additionalFields": {"summary": "Away", "allday": "yes"}},
     "create_event", {"calendar": "team@example.com", "summary": "Away", "start_date": "2026-12-30",
                      "end_date": "2026-12-31"}),
]  # fmt: skip


@pytest.mark.parametrize(
    ("kind", "parameters", "action", "args"), MAPPED, ids=lambda v: v if isinstance(v, str) else ""
)
def test_an_app_node_becomes_the_action_with_its_settings(kind, parameters, action, args):
    wf, _, _ = _read(_flow(_node("Start", "manualTrigger"), _node("It", kind, **parameters)))
    config = _step(wf, "it")
    assert config["action"] == action and config["identity"] == "auto" and _args(wf, "it") == args
    assert not [d for d in validate(wf) if d.severity == "error"]


UNMAPPED = [
    ("slack", {"operation": "delete"}, "delete of message"),
    ("slack", {"channelId": "C1", "messageType": "block", "blocksUi": "{}"}, "blocks"),
    ("gmail", {"operation": "sendAndWait"}, "Ask for approval"),
    ("gmail", {"operation": "addLabels", "messageId": "1", "labelIds": ["A", "B"]}, "several labels"),
    ("googleSheets", {"operation": "appendOrUpdate"}, "finds the row to change"),
    ("googleSheets", {"operation": "append", "columns": {"mappingMode": "autoMapInputData"}}, "whatever columns"),
    ("airtable", {"operation": "update", "columns": {"matchingColumns": ["Email"]}}, "finds the record"),
    ("notion", {"resource": "databasePage"}, "Notion node's settings"),
    ("httpRequest", {"url": "={{ $json.url }}"}, "address"),
    ("httpRequest", {"url": "https://{{ $json.host }}/x"}, "which site"),
    ("httpRequest", {"url": "https://a.example.com", "method": "HEAD"}, "HEAD"),
    ("httpRequest", {"url": "https://a.example.com", "method": "POST", "sendBody": True,
                     "contentType": "multipart-form-data"}, "a file"),
]  # fmt: skip


@pytest.mark.parametrize(("kind", "parameters", "why"), UNMAPPED)
def test_what_does_not_map_stays_a_placeholder_that_says_why(kind, parameters, why):
    wf, report, _ = _read(_flow(_node("Start", "manualTrigger"), _node("It", kind, **parameters)))
    assert "TODO" in str(_step(wf, "it")["values"])
    assert any(why in line and "placeholder" in line for line in report), report


def test_a_setting_the_file_leaves_open_is_named():
    """An exported template often has no channel or spreadsheet: the step stays, and the editor asks for the rest."""
    rows = _node("Rows", "googleSheets", documentId={**RL, "value": ""}, sheetName="")
    wf, report, _ = _read(_flow(_node("Start", "manualTrigger"), rows))
    assert _step(wf, "rows")["arguments"] == {}
    assert any("does not say its spreadsheet id and sheet" in line for line in report)
    assert {d.code for d in validate(wf) if d.severity == "error"} == {"E062"}


def test_a_list_gives_its_first_item_and_says_so():
    wf, report, _ = _read(_flow(
        _node("Start", "manualTrigger"),
        _node("Rows", "googleSheets", documentId=SHEET, sheetName="Leads"),
        _node("Say", "slack", channelId="C1",
              text='={{ $json.Name }}, {{ $json["E-mail"] }}, row {{ $json.row_number }}'),
    ))  # fmt: skip
    rows = {"rows": [{"row": 2, "fields": {"Name": "Ana", "E-mail": "a@example.com"}}, {"row": 3, "fields": {}}]}
    assert _args(wf, "say", rows_result=rows)["text"] == "Ana, a@example.com, row 2"
    assert any("Repeat for each item" in line for line in report)


def test_expressions_reach_into_items_and_past_steps_that_only_pass_them_on():
    wf, report, (hook,) = _read(_flow(
        _node("Hook", "webhook", path="x", httpMethod="POST"),
        _node("Mark", "set", assignments={"assignments": [{"name": "seen", "value": "yes"}]}, includeOtherFields=True),
        _node("Say", "slack", channelId="C1", text=(
            "={{ $json.seen }} {{ $json.body.order.items[0].name }} {{ $node[\"Hook\"].json.body['the id'] }} "
            "{{ JSON.stringify($json.body.order) }} {{ $json.query.page }}")),
    ))  # fmt: skip
    body = {"order": {"items": [{"name": "Nut"}]}, "the id": 7}
    state = map_input(hook["config"]["input_mapping"], body, keep_types=True)
    text = _args(wf, "say", seen="yes", **state)["text"]
    assert text == 'yes Nut 7 {"items": [{"name": "Nut"}]} [$json.query.page]'
    assert [line for line in report if "rewrite it" in line] == [
        "'Say': the expression {{ $json.query.page }} was kept as text; rewrite it with state fields."
    ]


def test_text_that_only_looks_like_a_template_stays_text():
    wf, _, _ = _read(
        _flow(_node("Start", "manualTrigger"), _node("Say", "slack", channelId="C1", text="{{ 7 * 7 }} {% x %}"))
    )
    assert _args(wf, "say")["text"] == "{{ 7 * 7 }} {% x %}"


# ---- apps plugged into an agent ----
AI = "={{ /*n8n-auto-generated-fromAI-override*/ $fromAI('%s', ``, 'string') }}"
LC = "@n8n/n8n-nodes-langchain."


def _agent(*tools: dict, agents: tuple[str, ...] = ("Helper",)) -> dict:
    """The usual n8n agent workflow: a chat, an AI Agent and its model, with these tools plugged into each agent."""
    heads = [{"name": a, "type": LC + "agent", "parameters": {"options": {"systemMessage": "Help."}}} for a in agents]
    model = {"name": "Model", "type": LC + "lmChatOpenAi", "parameters": {"model": {"value": "gpt-4o-mini"}}}
    to = lambda kind: {kind: [[{"node": a, "type": kind, "index": 0} for a in agents]]}  # noqa: E731
    chat = {"name": "Chat", "type": LC + "chatTrigger", "parameters": {}}
    return {"nodes": [chat, *heads, model, *tools], "connections": {
        "Chat": {"main": to("main")["main"]}, "Model": to("ai_languageModel"),
        **{t["name"]: to("ai_tool") for t in tools}}}  # fmt: skip


def _apps_of(wf: Workflow, agent: str) -> dict[str, dict]:
    ident = next(n.id for n in wf.nodes if n.name == agent)
    plugged = {e.source.node for e in wf.edges if e.kind == "wiring" and e.target.node == ident}
    return {r.name: r.config for r in wf.resources if r.type == blocks.APP and r.id in plugged}


def test_an_agent_with_gmail_and_slack_tools_keeps_them_and_writes_ask_first():
    """The usual n8n agent: each app becomes one Business app block with only the actions its tools had."""
    wf, report, _ = _read(_agent(
        _node("Send mail", "gmailTool", sendTo=AI % "To", subject=AI % "Subject", message=AI % "Message", options={}),
        _node("Find mail", "gmailTool", operation="getAll", filters={"q": AI % "Search"}),
        _node("Tell the team", "slackTool", select="channel", text=AI % "Text",
              channelId={**RL, "value": "C0123456789"}, descriptionType="manual",
              toolDescription="Use it once an order is late.")
        | {"credentials": {"slackApi": {"id": "9", "name": SLACK_KEY}}},
    ))  # fmt: skip
    hand_made = {"identity": "auto", "approval": "writes"}
    assert _apps_of(wf, "helper") == {
        "gmail": {"connector": "gmail", "actions": ["send_email", "search_emails", "read_email"], **hand_made},
        "slack": {"connector": "slack", "actions": ["post_message"], **hand_made},
    }
    asks = [n for name, config in _apps_of(wf, "helper").items() for n in blocks.approval_names(name, config)]
    assert asks == ["gmail_send_email", "slack_post_message"]
    assert not [d for d in validate(wf) if d.severity == "error" or d.code in ("W060", "W061")]
    assert not any("was not imported" in line for line in report) and SLACK_KEY not in json.dumps(report)
    said = next(line for line in report if "'Tell the team'" in line)
    assert "“Post a message” of the Slack block 'slack', plugged into agent 'helper'; a person approves it" in said
    assert "channel: C0123456789; when to use it: Use it once an order is late." in said
    assert "fromAI" not in json.dumps(report) and any("Gmail and Slack" in line for line in report)


def test_each_agent_gets_only_its_own_actions_and_a_tool_switched_off_gives_none():
    doc = _agent(_node("Read", "slackTool", resource="channel", operation="history", channelId="C1"), agents=("A", "B"))
    doc["nodes"] += [_node("Post", "slackTool", channelId="C1", text=AI % "Text"),
                     _node("Off", "githubTool", operation="get") | {"disabled": True}]  # fmt: skip
    for name in ("Post", "Off"):
        doc["connections"][name] = {"ai_tool": [[{"node": "B", "type": "ai_tool", "index": 0}]]}
    wf, report, _ = _read(doc)
    (a,), (b,) = _apps_of(wf, "a").values(), _apps_of(wf, "b").values()
    assert a["actions"] == ["read_messages"] and b["actions"] == ["read_messages", "post_message"]
    assert any("'Off' (githubTool) was switched off" in line for line in report)


def test_every_app_and_action_an_agent_s_tool_can_become_exists():
    assert set(n8n_apps.TOOL_ACTIONS) == set(n8n_apps.APPS)
    for kind, (_, usual, does) in n8n_apps.TOOL_ACTIONS.items():
        manifest = builtin()[n8n_apps.APPS[kind][0]]
        for resource, operations in does.items():
            for operation, names in operations.items():
                assert names and all(manifest.action(n) for n in names.split()), (kind, resource, operation)
        assert all(op in does[res] for res, op in usual.items() if res in does), kind


@pytest.mark.parametrize(("kind", "parameters", "action"), [
    *((kind, p, action) for kind, p, action, _ in MAPPED),  # as a step does it, so does an agent
    ("notion", {"resource": "databasePage", "operation": "getAll"}, "query_database"),
    ("salesforce", {"resource": "opportunity", "operation": "update"}, "update_record"),
    ("twilio", {"toWhatsapp": True}, "send_whatsapp"),
    ("microsoftTeams", {"options": {"makeReply": "17"}}, "reply_to_message"),
    ("googleSheets", {"operation": "append", "columns": {"mappingMode": "autoMapInputData"}}, "append_row"),
])  # fmt: skip
def test_an_app_tool_gives_the_agent_the_action_of_its_node(kind, parameters, action):
    wf, _, _ = _read(_agent(_node("It", kind + "Tool", **parameters)))
    (config,) = _apps_of(wf, "helper").values()
    assert action in config["actions"]
    assert not [d for d in validate(wf) if d.severity == "error"]


@pytest.mark.parametrize(("kind", "parameters", "why"), [
    ("slackTool", {"operation": "delete"}, "a Business app block for Slack"),
    ("googleSheetsTool", {"operation": "appendOrUpdate"}, "a Business app block for Google Sheets"),
    ("gmailTool", {"operation": "sendAndWait"}, "asks one before an action"),
    ("telegramTool", {}, "no connector for it; use an App connector (MCP) or a Web API tool block"),
])  # fmt: skip
def test_a_tool_that_does_not_map_is_named_with_what_to_add(kind, parameters, why):
    wf, report, _ = _read(_agent(_node("It", kind, **parameters)))
    assert _apps_of(wf, "helper") == {}  # never a block without a list of actions: that means every action
    (line,) = [x for x in report if "'It'" in x]
    assert why in line and kind in line and "plugged into agent 'helper'" in line


def test_a_tool_of_something_that_is_no_agent_here_is_named():
    doc = _agent(_node("Post", "slackTool", channelId="C1", text="Hi"))
    doc["nodes"].append({"name": "Second", "type": LC + "agentTool", "parameters": {}})
    doc["connections"] |= {"Post": {"ai_tool": [[{"node": "Second", "type": "ai_tool", "index": 0}]]},
                           "Second": {"ai_tool": [[{"node": "Helper", "type": "ai_tool", "index": 0}]]}}  # fmt: skip
    _, report, _ = _read(doc)
    assert any("'Post'" in line and "'Second'" in line and "Business app block for Slack" in line for line in report)


def test_a_key_in_a_tool_s_settings_is_not_reported_even_in_part():
    _, report, _ = _read(_agent(_node("Say", "slackTool", channelId="C1", text="x" * 45 + " " + SLACK_KEY)))
    assert "xoxb" not in json.dumps(report)


# ---- triggers ----
@pytest.mark.parametrize(("rule", "want"), [
    ({}, "0 0 * * *"),
    ({"field": "minutes", "minutesInterval": 10}, "*/10 * * * *"),
    ({"field": "hours", "hoursInterval": 6, "triggerAtMinute": 15}, "15 */6 * * *"),
    ({"field": "days", "triggerAtHour": 7}, "0 7 * * *"),
    ({"field": "weeks", "triggerAtDay": [1, 0], "triggerAtHour": 9}, "0 9 * * 0,1"),
    ({"field": "months", "triggerAtDayOfMonth": 15, "triggerAtHour": 9}, "0 9 15 * *"),
    ({"field": "cronExpression", "expression": "0 30 6 * * 1-5"}, "30 6 * * 1-5"),
    ({"field": "cronExpression", "expression": "*/10 * * * *"}, "*/10 * * * *"),
    ({"field": "cronExpression", "expression": "*/10 * * * * *"}, ""),
    ({"field": "seconds", "secondsInterval": 30}, ""),
    ({"field": "weeks", "weeksInterval": 2}, ""),
    ({"field": "hours", "hoursInterval": 10**30}, ""),
])  # fmt: skip
def test_schedules(rule, want):
    ((cron, note),) = n8n_apps.schedules({"rule": {"interval": [rule]}})
    assert cron == want and (cron or note)
    if cron:
        Cron(cron)


APP_TRIGGERS = [
    ("googleSheetsTrigger", {"documentId": {**RL, "value": SHEET}, "sheetName": {**RL, "value": "gid=0",
     "cachedResultName": "Leads"}, "event": "rowAdded"}, "={{ $json.Email }}", "ana@example.com"),
    ("slackTrigger", {"trigger": ["message"], "channelId": {**RL, "value": "C0123456789"}},
     "={{ $json.text }} in {{ $json.channel }}", "Hello in C0123456789"),
    ("githubTrigger", {"owner": {**RL, "value": "acme"}, "repository": {**RL, "value": "app"}, "events": ["issues"]},
     "=#{{ $json.body.issue.number }} {{ $json.body.issue.title }}", "#42 Something is broken"),
    ("microsoftOutlookTrigger", {}, "={{ $json.subject }} from {{ $json.from }}", "Invoice 1042 from ana@example.com"),
    ("googleDriveTrigger", {"triggerOn": "specificFolder", "event": "fileCreated", "folderToWatch": {
        "__rl": True, "mode": "url", "value": "https://drive.google.com/drive/folders/1AbC"}}, "={{ $json.name }}",
     "Q4 report.pdf"),
    ("googleCalendarTrigger", {"calendarId": {**RL, "value": "team@example.com"}, "triggerOn": "eventCreated"},
     "={{ $json.summary }} {{ $json.start.dateTime }}", "Quarterly review 2026-12-30T10:00:00+01:00"),
]  # fmt: skip


@pytest.mark.parametrize(("kind", "parameters", "text", "want"), APP_TRIGGERS)
def test_app_triggers_fill_the_fields_their_steps_read(kind, parameters, text, want):
    wf, _, (trig,) = _read(_flow(_node("When", kind, **parameters), _node("Say", "slack", channelId="C1", text=text)))
    config = trig["config"]
    spec = builtin()[config["connector"]].trigger(config["trigger"])
    assert spec is not None
    connectors.check_args(spec, config["params"])
    assert _args(wf, "say", **map_input(config["input_mapping"], spec.sample, keep_types=True))["text"] == want


@pytest.mark.parametrize(("kind", "parameters", "why"), [
    ("slackTrigger", {"trigger": ["app_mention"], "channelId": "C1"}, "something else"),
    ("googleSheetsTrigger", {"event": "rowUpdate"}, "when a row changes"),
    ("googleSheetsTrigger", {"event": "rowAdded"}, "does not say its spreadsheet id"),
    ("githubTrigger", {"events": ["push"]}, "issues"),
    ("hubspotTrigger", {}, "HubSpot has an app trigger"),
    ("typeformTrigger", {}, "input fields"),
    ("formTrigger", {}, "add a form"),
    ("scheduleTrigger", {"rule": {"interval": [{"field": "seconds"}]}}, "one minute"),
])  # fmt: skip
def test_a_trigger_that_does_not_map_says_why_and_makes_none(kind, parameters, why):
    _, report, made = _read(_flow(_node("When", kind, **parameters), _node("Say", "slack", channelId="C1", text="Hi")))
    assert made == [] and any(why in line for line in report), report


# ---- the import route ----
async def test_importing_makes_the_triggers_switched_off_and_shows_no_secret(api_client):
    doc = _load("n8n_lead_webhook")
    doc["nodes"].append(_node("Nightly", "scheduleTrigger", rule={"interval": [{"field": "days"}]}))
    doc["nodes"].append(_node("Odd", "scheduleTrigger", rule={"interval": [
        {"field": "cronExpression", "expression": "99 * * * *"}]}))  # fmt: skip
    res = await api_client.post(f"{P}/workflows/import", json={"file": doc})
    assert res.status_code == 201, res.text
    out = res.json()
    assert TRIGGERS not in out["ir"]["metadata"] and "hk_" not in res.text
    assert any("'Odd' could not be made" in line for line in out["report"])
    made = (await api_client.get(f"/v1/workflows/{out['id']}/triggers")).json()
    assert {(t["kind"], t["enabled"]) for t in made} == {("webhook", False), ("cron", False)}
    hook = next(t for t in made if t["kind"] == "webhook")
    assert hook["config"]["input_mapping"]["email"] == "{{ body.email }}"
    # the person makes a new address, switches it on, and a delivery starts a run
    fresh = await api_client.patch(f"/v1/triggers/{hook['id']}", json={"rotate_secret": True, "enabled": True})
    address = fresh.json()["secret_url"]
    ran = await api_client.post(address, json={"name": "Ana", "email": "a@example.com"}, headers={"X-Form": "contact"})
    assert ran.status_code in (200, 202) and ran.json()["run_id"], ran.text


async def test_a_file_cannot_bring_triggers_of_its_own(api_client):
    spec = json.loads((FILES.parent / "agentspec_sample.json").read_text())
    planted = {TRIGGERS: [{"kind": "cron", "config": {"schedule": "* * * * *"}, "name": "x"}]}
    spec["metadata"] = {**(spec.get("metadata") or {}), **planted}
    out = (await api_client.post(f"{P}/workflows/import", json={"file": spec})).json()
    assert TRIGGERS not in json.dumps(out.get("ir"))
    assert (await api_client.get(f"/v1/workflows/{out['id']}/triggers")).json() == []


# ---- Flowise and Langflow ----
def test_a_flowise_webhook_flow_with_requests_and_gmail():
    wf, report, (hook,) = _read(_load("flowise_webhook_http"))
    text = json.dumps([wf.model_dump(mode="json"), report, hook])
    assert "PLAIN-" not in text and "0a1b2c3d" not in text
    assert hook["config"]["auth"] == "token"
    state = map_input(
        hook["config"]["input_mapping"], {"order": {"id": "o 1"}, "email": "a@example.com"}, keep_types=True
    )
    ask = _step(wf, "look_up_order")
    assert ask["url"] == "https://api.example.com/orders/{{ state.id }}" and ask["query"] == {"full": "1"}
    assert ask["headers"] == {"Accept": "application/json"}
    answer = {"status": "sent", "body": {"state": "paid", "address": {"city": 'Lis"bon'}}}
    rule = _step(wf, "paid")["cases"][0]["when"]
    assert eval_condition(rule, {"look_up_order_result": answer})
    assert not eval_condition(rule, {"look_up_order_result": {"status": "preview", "body": None}})
    sent = render_template(_step(wf, "ship_it")["raw_body"], {**state, "look_up_order_result": answer})
    assert json.loads(sent) == {"order": "o 1", "to": {"city": 'Lis"bon'}}
    mail = _args(wf, "tell_the_customer", **state, ship_it_result={"status": "sent", "body": {"id": 9}})
    assert mail == {"to": ["a@example.com"], "subject": "Your order", "text": "It is on its way: 9"}


@pytest.mark.parametrize(("start", "want"), [
    ({"scheduleType": "cronExpression", "scheduleCronExpression": "0 9 * * 1-5"}, "0 9 * * 1-5"),
    ({"scheduleFrequency": "hourly", "scheduleOnMinute": "15"}, "15 * * * *"),
    ({"scheduleFrequency": "daily", "scheduleOnTime": "08:30"}, "30 8 * * *"),
    ({"scheduleFrequency": "weekly", "scheduleOnTime": "08:30", "scheduleOnDayOfWeek": "1,3"}, "30 8 * * 1,3"),
    ({"scheduleFrequency": "monthly", "scheduleOnTime": "08:30", "scheduleOnDayOfMonth": "1"}, "30 8 1 * *"),
    ({"scheduleFrequency": "weekly", "scheduleOnTime": "08:30"}, None),
])  # fmt: skip
def test_a_flowise_schedule(start, want):
    doc = _load("flowise_agentflow")
    begin = next(n for n in doc["nodes"] if n["data"]["name"] == "startAgentflow")
    begin["data"]["inputs"] = {"startInputType": "scheduleInput", "scheduleTimezone": "Europe/Berlin",
                               "scheduleDefaultInput": "Good morning", **start}  # fmt: skip
    _, report, made = _read(doc)
    if want is None:
        assert made == [] and any("could not be read" in line for line in report)
        return
    Cron(want)
    assert made[0]["config"] == {"schedule": want, "timezone": "Europe/Berlin", "input": {
        "messages": [{"role": "user", "content": "Good morning"}]}}  # fmt: skip


def test_a_langflow_api_request_becomes_a_step():
    wf, report, made = _read(_load("langflow_api_request"))
    step = _step(wf, "weather")
    assert step["url"] == "https://api.example.com/weather?city=Lisbon" and step["headers"] == {
        "User-Agent": "Langflow/1.0"
    }
    assert "PLAIN-" not in json.dumps([wf.model_dump(mode="json"), report]) and made == []
    prompt = next(n.config["prompt"] for n in wf.nodes if n.type == "core.llm")
    assert render_template(prompt, {"weather_result": {"body": "Sunny"}}) == "Say this in one sentence: Sunny"


def test_names_of_credentials():
    assert all(map(steps.names_secret, ["X-Api-Key", "accessToken", "Authorization", "client_secret", "apikey", "pwd"]))
    assert not any(map(steps.names_secret, ["author", "monkey", "keyword", "tokens_used_by", "Accept", "note"]))
