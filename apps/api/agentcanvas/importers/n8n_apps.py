"""n8n's app nodes and triggers as our business-app steps (`connector.action`) and triggers.

`app_step` reads one node's settings (as n8n's node sources write them: Slack 2, Gmail 2, Google Sheets 3 and 4,
Airtable 2, GitHub 1, Microsoft Outlook 2 and Teams 2, Jira 1, Google Calendar 1) and gives the connector, its
action, its fields as templates, and how a later `$json.<x>` finds its value in the app's answer. What does not map
raises `Unmapped` with the reason, and stays a placeholder. `app_tool` does it for an app node plugged into an AI Agent
(`slackTool`): the actions the agent may take, for a `connector.app` block. `schedules` and `app_trigger` do the same
for triggers. Nothing here reads a node's `credentials`: a step uses the connection made here.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from agentcanvas.importers import obj, steps

Path = tuple[str | int, ...]
Text = Callable[[Any], str]  # an n8n parameter as a template
Way = Callable[[Path], Path | None]  # where n8n's `$json.<path>` is in our answer; None: it is not there


class Unmapped(Exception):
    """Why a node's settings do not become an app step (shown in the report)."""


@dataclass
class AppStep:
    connector: str
    action: str
    args: dict[str, str]
    way: Way
    many: bool = False  # n8n ran what follows once per item; here the answer is one list
    notes: list[str] = field(default_factory=list)
    step_notes: list[str] = field(default_factory=list)  # those that only say something about a step


# n8n node -> (connector, the app's name)
APPS = {
    "slack": ("slack", "Slack"), "gmail": ("gmail", "Gmail"), "googleSheets": ("google_sheets", "Google Sheets"),
    "airtable": ("airtable", "Airtable"), "github": ("github", "GitHub"),
    "microsoftOutlook": ("outlook", "Outlook"), "microsoftTeams": ("microsoft_teams", "Microsoft Teams"),
    "jira": ("jira", "Jira"), "googleCalendar": ("google_calendar", "Google Calendar"),
    # the app is here, its settings are written too differently to map
    "googleDrive": ("google_drive", "Google Drive"), "notion": ("notion", "Notion"), "hubspot": ("hubspot", "HubSpot"),
    "linear": ("linear", "Linear"), "asana": ("asana", "Asana"), "zendesk": ("zendesk", "Zendesk"),
    "stripe": ("stripe", "Stripe"), "twilio": ("twilio", "Twilio"), "salesforce": ("salesforce", "Salesforce"),
    "serviceNow": ("servicenow", "ServiceNow"), "microsoftExcel": ("excel", "Excel"),
    "microsoftSharePoint": ("sharepoint", "SharePoint"),
}  # fmt: skip
STEP = "a Do something in an app step"


# ---- reading n8n's parameters ----
def located(value: Any, *, named: bool = False) -> Any:
    """What a resource locator (`{"__rl": true, "mode": "id", "value": …}`) names: its value, or (`named`) the name
    shown for it when it was picked from a list. A plain value is itself."""
    if not isinstance(value, dict):
        return value
    if named and value.get("mode") == "list":
        return value.get("cachedResultName")
    return value.get("value")


def in_address(value: Any, pattern: str) -> Any:
    """`located`, with the id taken out of a web address (`mode: url`, or an address pasted as the id)."""
    got = located(value)
    found = re.search(pattern, got) if isinstance(got, str) else None
    return found.group(1) if found else got


def rows_of(value: Any, *names: str) -> list[dict[str, Any]]:
    """The rows of an n8n fixed collection (`{"values": [{…}]}`)."""
    for name in names:
        value = obj(value).get(name)
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _same(*names: str) -> Way:
    """The answer has these fields under n8n's names."""
    return lambda path: path if path and path[0] in names else None


def _renamed(**names: str) -> Way:
    return lambda path: (names[path[0]], *path[1:]) if path and path[0] in names else None  # type: ignore[index]


def _nothing(_: Path) -> None:
    return None


def _people(value: Any, text: Text) -> str:
    """Addresses typed with commas between them, or given as a list, as the JSON list an action takes."""
    parts = [text(v) for v in value] if isinstance(value, list) else steps.split_list(text(value))
    return steps.json_list(p for p in parts if p) if any(parts) else ""


def _plain(html: str) -> str:
    """The text of an HTML message; its expressions stay."""
    text = re.sub(r"<(?:br|/p|/div|/li|/h\d)\b[^>]*>", "\n", html, flags=re.I)
    return re.sub(r"[ \t]*\n\s*", "\n", re.sub(r"</?[a-zA-Z!][^<>{}]*>", "", text)).strip() or html


# ---- one function per app ----
def _slack(p: dict[str, Any], text: Text, _: Text) -> AppStep:
    what = _what(p, "message", message="post", reaction="add")
    channel = text(located(p.get("channelId")) or located(p.get("channel")))
    if what == ("message", "post"):
        if p.get("select") == "user":
            if obj(p.get("user")).get("mode") == "username":
                raise Unmapped(
                    "it writes to a person by user name; here a message goes to a channel's or a person's ID"
                )
            channel = text(located(p.get("user")))
        notes = []
        if p.get("messageType") in ("block", "attachment"):
            if not p.get("text"):
                raise Unmapped("its message is made of Slack blocks or attachments; here it is text")
            notes.append("its Slack blocks or attachments were left out, the text stayed")
        options = {**obj(p.get("otherOptions"))}
        thread = obj(obj(options.get("thread_ts")).get("replyValues")).get("thread_ts")
        return AppStep("slack", "post_message", {"channel": channel, "text": text(p.get("text")),
                       "thread_ts": text(thread)},
                       lambda path: ("ts",) if path in (("message_timestamp",), ("message", "ts")) else
                       _same("ts", "channel")(path), notes=notes)  # fmt: skip
    if what in (("channel", "history"), ("message", "history")):
        limit = p.get("limit") if not p.get("returnAll") else 100
        return AppStep("slack", "read_messages", {"channel": channel, "limit": _count(limit, 100)},
                       _same("ts", "user", "text", "thread_ts", "reply_count"), many=True)  # fmt: skip
    if what in (("channel", "getAll"), ("channel", "list")):
        return AppStep("slack", "list_channels", {}, _same("id", "name", "is_private", "num_members"), many=True)
    if what == ("reaction", "add"):
        return AppStep("slack", "add_reaction", {"channel": channel, "timestamp": text(p.get("timestamp")),
                       "name": text(p.get("name")).strip(":")}, _nothing)  # fmt: skip
    raise Unmapped(_no_action("Slack", *what))


def _what(p: dict[str, Any], resource: str, **usual: str) -> tuple[str, str]:
    """(resource, operation): n8n leaves out what is the default (`resource`, and `usual`: each one's operation)."""
    res = str(p.get("resource") or resource)
    return res, str(p.get("operation") or usual.get(res) or "")


def _count(value: Any, most: int) -> str:
    return str(min(most, value)) if isinstance(value, int) and not isinstance(value, bool) and value > 0 else ""


def _no_action(app: str, resource: str, operation: str) -> str:
    return f"its action, {operation[:40] or 'the usual one'} of {resource[:40]}, is not one the {app} connector has"


MAIL = {  # n8n's names for an e-mail's fields -> ours, as Read an e-mail gives them
    "id": "id", "threadId": "thread_id", "labelIds": "label_ids", "From": "from", "To": "to", "Cc": "cc",
    "Subject": "subject", "Date": "date", "from": "from", "to": "to", "cc": "cc", "subject": "subject", "date": "date",
    "snippet": "snippet", "text": "text", "textPlain": "text", "messageId": "message_id",
}  # fmt: skip


def mail_way(path: Path) -> Path | None:
    """`$json.From`, `$json.from.text` or `$json.from.value[0].address` as Read an e-mail's fields."""
    if not path or path[0] not in MAIL:
        return None
    if len(path) == 1 or path[1:] == ("text",) or path[1] == "value":
        return (MAIL[str(path[0])],)
    return None


def _gmail(p: dict[str, Any], text: Text, _: Text) -> AppStep:
    resource, op = _what(p, "message", message="send", draft="create")
    options = obj(p.get("options")) or obj(p.get("additionalFields"))
    sent = _renamed(id="id", threadId="threadId", labelIds="labelIds")
    message = text(p.get("message"))
    html = p.get("emailType", "html") == "html" and bool(message)
    body = {"text": _plain(message) if html else message, "html": message if html else ""}
    notes = ["its attachments were left out"] if options.get("attachmentsUi") else []
    if (resource == "message" and op == "send") or (resource == "draft" and op == "create"):
        to = p.get("sendTo") or p.get("toList") or options.get("sendTo") or options.get("toList")
        args = {"to": _people(to, text), "cc": _people(options.get("ccList"), text),
                "bcc": _people(options.get("bccList"), text), "subject": text(p.get("subject")), **body}  # fmt: skip
        if options.get("replyTo"):
            notes.append("its Reply-To address was left out")
        if resource == "message":
            return AppStep("gmail", "send_email", args, sent, notes=notes)
        args["thread_id"] = text(options.get("threadId"))
        return AppStep("gmail", "create_draft", args, _same("id", "message"), notes=notes)
    if op == "reply" and resource in ("message", "thread"):
        return AppStep("gmail", "reply", {"id": text(p.get("messageId")), **body}, sent, notes=notes)
    if (resource, op) == ("message", "get"):
        return AppStep("gmail", "read_email", {"id": text(p.get("messageId"))}, mail_way)
    if (resource, op) == ("message", "getAll"):
        query, label, notes = mail_filters(obj(p.get("filters")), text)
        return AppStep("gmail", "search_emails", {"query": query, "label": label}, _same("id", "threadId"),
                       many=True, notes=notes, step_notes=[
                           "it gives the e-mails' ids: put Read an e-mail after it for their texts"])  # fmt: skip
    if (resource, op) == ("message", "markAsRead"):
        return AppStep("gmail", "mark_as_read", {"id": text(p.get("messageId"))}, sent)
    if (resource, op) == ("message", "markAsUnread"):
        return AppStep("gmail", "add_label", {"id": text(p.get("messageId")), "label": "UNREAD"}, sent)
    if resource == "message" and op in ("addLabels", "removeLabels"):
        labels = p.get("labelIds")
        if isinstance(labels, list) and len(labels) > 1:
            raise Unmapped("it changes several labels at once; a step here changes one")
        label = labels[0] if isinstance(labels, list) and labels else labels if isinstance(labels, str) else ""
        return AppStep("gmail", "add_label" if op == "addLabels" else "remove_label",
                       {"id": text(p.get("messageId")), "label": text(label)}, sent)  # fmt: skip
    if (resource, op) == ("thread", "get"):
        return AppStep("gmail", "read_thread", {"thread_id": text(p.get("threadId"))}, _same("id", "messages"))
    if op == "sendAndWait":
        raise Unmapped("it waits for a person's answer: use an Ask for approval step")
    raise Unmapped(_no_action("Gmail", resource, op))


def mail_filters(filters: dict[str, Any], text: Text) -> tuple[str, str, list[str]]:
    """Gmail filters as a search, a label id and what was left out."""
    query = [text(filters.get("q"))]
    if filters.get("sender"):
        query.append(f"from:({text(filters['sender'])})")
    if filters.get("readStatus") in ("read", "unread"):
        query.append(f"is:{filters['readStatus']}")
    labels = [x for x in filters.get("labelIds") or [] if isinstance(x, str)] \
        if isinstance(filters.get("labelIds"), list) else []  # fmt: skip
    notes = ["only the first of its labels was kept"] if len(labels) > 1 else []
    return " ".join(q for q in query if q), text(labels[0]) if labels else "", notes


SHEET_ID = r"/spreadsheets/d/([A-Za-z0-9_-]+)"


def sheet_of(p: dict[str, Any], text: Text) -> tuple[str, str, list[str]]:
    """(spreadsheet id, sheet name, notes). A sheet picked from a list is stored by number, with its name beside it."""
    book = in_address(p.get("documentId") if p.get("documentId") is not None else p.get("sheetId"), SHEET_ID)
    given = p.get("sheetName")
    name = given.get("cachedResultName") if isinstance(given, dict) and given.get("mode") != "name" else located(given)
    notes = [] if name or not located(given) else ["the file names its sheet by number only"]
    return text(book), text(name), notes


def _sheet_way(path: Path) -> Path | None:
    if path == ("row_number",):
        return ("row",)
    return ("fields", *path) if path else None


def _quoted(sheet: str) -> str:
    """A sheet's name as a range: in quotes, or Google reads one called Q4 as a cell of the first sheet."""
    return f"'{sheet if '{{' in sheet else sheet.replace(chr(39), chr(39) * 2)}'" if sheet else ""


def _sheets(p: dict[str, Any], text: Text, column: Text) -> AppStep:
    resource, op = _what(p, "sheet", sheet="read")
    if resource != "sheet":
        raise Unmapped(_no_action("Google Sheets", resource, op))
    book, sheet, notes = sheet_of(p, text)
    if op in ("read", "readRows", "getRows"):
        if rows_of(p.get("filtersUI"), "values") or rows_of(p.get("filters"), "conditions"):
            notes.append("its filter was left out, so it reads every row")
        return AppStep("google_sheets", "read_rows", {"spreadsheet_id": book, "sheet": sheet}, _sheet_way, many=True,
                       notes=notes)  # fmt: skip
    if op == "append":
        cells = columns_of(p, text, column, every=True)
        notes.append(f"it writes the columns in this order: {', '.join(cells)[:300]}; check it is the sheet's")
        return AppStep("google_sheets", "append_row", {
            "spreadsheet_id": book, "range": _quoted(sheet),
            "values": steps.json_list(cells.values()),
        }, _nothing, notes=notes)  # fmt: skip
    if op in ("appendOrUpdate", "update", "upsert"):
        raise Unmapped("it finds the row to change by a column's value; the Google Sheets connector writes to a "
                       "range or adds a row")  # fmt: skip
    raise Unmapped(_no_action("Google Sheets", resource, op))


def columns_of(p: dict[str, Any], text: Text, column: Text, *, every: bool = False) -> dict[str, str]:
    """The columns a node writes and their values: typed in one by one, or taken from the item by name. `every`:
    those it leaves empty too, so that a row's cells stay under their headings."""
    columns = obj(p.get("columns"))
    known = [str(c.get("id") or c.get("displayName")) for c in rows_of(columns, "schema")
             if (c.get("id") or c.get("displayName")) and not c.get("removed")]  # fmt: skip
    if columns.get("mappingMode") == "autoMapInputData" or p.get("dataMode") == "autoMapInputData":
        if not known:
            raise Unmapped("it writes whatever columns arrive, and the file does not say which")
        return {c: column(c) for c in known if c != "row_number"}
    given = obj(columns.get("value"))
    if given:
        order = [c for c in known if c in given or every] + [str(c) for c in given if c not in known]
        return {c: text(given.get(c)) for c in order if c != "row_number"}
    old = rows_of(p.get("fieldsUi"), "fieldValues") or rows_of(p.get("fieldsUi"), "values")
    if not old:
        raise Unmapped("the file does not say what it writes")
    return {str(r.get("fieldId") or r.get("column") or i + 1): text(r.get("fieldValue")) for i, r in enumerate(old)}


def _airtable(p: dict[str, Any], text: Text, column: Text) -> AppStep:
    resource, op = _what(p, "record", record="get")
    if resource != "record":
        raise Unmapped(_no_action("Airtable", resource, op))
    base = p.get("base") if p.get("base") is not None else p.get("application")
    where = {
        "base_id": text(in_address(base, r"airtable\.com/(app[A-Za-z0-9]+)")),
        "table": text(in_address(p.get("table"), r"airtable\.com/app[A-Za-z0-9]+/(tbl[A-Za-z0-9]+)")),
    }

    def way(path: Path) -> Path | None:
        if not path:
            return None
        return path if path[0] in ("id", "createdTime", "fields") else ("fields", *path)

    def fields() -> dict[str, str]:
        return {k: v for k, v in columns_of(p, text, column).items() if k != "id"}

    if op in ("get", "read"):
        return AppStep("airtable", "get_record", {**where, "record_id": text(p.get("id"))}, way)
    if op in ("search", "list"):
        options = obj(p.get("options")) or obj(p.get("additionalOptions"))
        notes = ["its sorting was left out"] if rows_of(p.get("sort"), "property") else []
        formula = p.get("filterByFormula") or options.get("filterByFormula")
        return AppStep("airtable", "list_records", {**where, "view": text(located(options.get("view"))),
                       "filter": text(formula)}, way, many=True, notes=notes)  # fmt: skip
    if op == "create":
        return AppStep("airtable", "create_record", {**where, "fields": steps.json_object(fields())}, way)
    match = obj(p.get("columns")).get("matchingColumns")
    match = [str(m) for m in match] if isinstance(match, list) else []
    if op == "update" and match == ["id"]:
        record = columns_of(p, text, column).get("id", "")
        return AppStep("airtable", "update_record", {**where, "record_id": record,
                       "fields": steps.json_object(fields())}, way)  # fmt: skip
    if op == "upsert" and match and "id" not in match and len(match) <= 3:
        return AppStep("airtable", "upsert_record", {**where, "fields": steps.json_object(fields()),
                       "match_on": steps.json_list(match)}, _nothing)  # fmt: skip
    if op in ("update", "upsert"):
        raise Unmapped("how it finds the record to change does not match a step here (Change a record takes its id, "
                       "Add or change a record up to three fields)")  # fmt: skip
    if op in ("deleteRecord", "delete"):
        return AppStep("airtable", "delete_record", {**where, "record_id": text(p.get("id"))}, _same("id", "deleted"))
    raise Unmapped(_no_action("Airtable", resource, op))


def repository(p: dict[str, Any], text: Text) -> dict[str, str]:
    return {"owner": text(in_address(p.get("owner"), r"github\.com/([A-Za-z0-9-]+)")),
            "repo": text(in_address(p.get("repository"), r"github\.com/[A-Za-z0-9-]+/([A-Za-z0-9._-]+)"))}  # fmt: skip


def _github(p: dict[str, Any], text: Text, _: Text) -> AppStep:
    resource, op = _what(p, "issue", issue="create")
    where = repository(p, text)
    number = text(p.get("issueNumber"))

    def named(value: Any, key: str) -> str:
        found = [text(r.get(key)) for r in value if isinstance(r, dict)] if isinstance(value, list) else []
        return steps.json_list(f for f in found if f) if any(found) else ""

    issue = _same("number", "html_url", "title", "state")
    if (resource, op) == ("issue", "create"):
        notes = ["who it is assigned to was left out: Change an issue sets it"] if p.get("assignees") else []
        return AppStep("github", "create_issue", {**where, "title": text(p.get("title")), "body": text(p.get("body")),
                       "labels": named(p.get("labels"), "label")}, issue, notes=notes)  # fmt: skip
    if (resource, op) == ("issue", "createComment"):
        return AppStep("github", "comment_on_issue", {**where, "number": number, "body": text(p.get("body"))},
                       _same("id", "html_url"))  # fmt: skip
    if (resource, op) == ("issue", "get"):
        return AppStep("github", "get_issue", {**where, "number": number}, _same(
            "number", "title", "state", "html_url", "body", "user", "labels", "assignees", "comments", "created_at",
            "updated_at", "closed_at"))  # fmt: skip
    if (resource, op) == ("issue", "edit"):
        e = obj(p.get("editFields"))
        return AppStep("github", "update_issue", {
            **where, "number": number, "title": text(e.get("title")), "body": text(e.get("body")),
            "state": text(e.get("state")), "state_reason": text(e.get("state_reason")),
            "labels": named(e.get("labels"), "label"), "assignees": named(e.get("assignees"), "assignee"),
        }, issue)  # fmt: skip
    if (resource, op) == ("repository", "getIssues"):
        f = obj(p.get("getRepositoryIssuesFilters"))
        return AppStep("github", "list_issues", {**where, "state": text(f.get("state")),
                       "labels": text(f.get("labels"))},
                       _same("number", "title", "state", "html_url", "created_at"), many=True)  # fmt: skip
    raise Unmapped(_no_action("GitHub", resource, op))


def outlook_way(path: Path) -> Path | None:
    """`$json.subject` of n8n's simplified e-mail; its `from` is the address."""
    if path == ("from",):
        return ("from", "emailAddress", "address")
    return path if path and path[0] in ("id", "subject", "bodyPreview", "conversationId", "hasAttachments", "isRead",
                                        "receivedDateTime", "body", "from", "toRecipients") else None  # fmt: skip


def _outlook(p: dict[str, Any], text: Text, _: Text) -> AppStep:
    resource, op = _what(p, "message", message="send")
    more = obj(p.get("additionalFields"))
    if (resource, op) == ("message", "send"):
        notes = ["its attachments were left out"] if more.get("attachments") else []
        plain = str(more.get("bodyContentType") or "html").lower() == "text"
        return AppStep("outlook", "send_email", {
            "to": _people(p.get("toRecipients"), text), "cc": _people(more.get("ccRecipients"), text),
            "bcc": _people(more.get("bccRecipients"), text), "subject": text(p.get("subject")),
            "body": text(p.get("bodyContent")), "html": "false" if plain else "true",
        }, _nothing, notes=notes)  # fmt: skip
    if (resource, op) == ("message", "reply"):
        return AppStep("outlook", "reply", {"message_id": text(located(p.get("messageId"))),
                       "text": text(p.get("message"))}, _nothing)  # fmt: skip
    if (resource, op) == ("message", "get"):
        return AppStep("outlook", "read_email", {"message_id": text(located(p.get("messageId")))}, outlook_way)
    raise Unmapped(_no_action("Outlook", resource, op))


def _teams(p: dict[str, Any], text: Text, _: Text) -> AppStep:
    resource, op = _what(p, "channelMessage", channelMessage="create")
    if (resource, op) != ("channelMessage", "create"):
        raise Unmapped(_no_action("Microsoft Teams", resource, op))
    args = {"team_id": text(located(p.get("teamId"))), "channel_id": text(located(p.get("channelId"))),
            "text": text(p.get("message")), "format": "html" if p.get("contentType") == "html" else ""}  # fmt: skip
    way = _same("id", "createdDateTime", "webUrl")
    if first := text(obj(p.get("options")).get("makeReply")):
        return AppStep("microsoft_teams", "reply_to_message", {**args, "message_id": first}, way)
    return AppStep("microsoft_teams", "post_message", args, way)


def _jira(p: dict[str, Any], text: Text, _: Text) -> AppStep:
    resource, op = _what(p, "issue", issue="create")
    key = text(p.get("issueKey"))

    def more(name: str) -> dict[str, str]:
        f = obj(p.get(name))
        labels = [text(x) for x in f["labels"]] if isinstance(f.get("labels"), list) else []
        return {"description": text(f.get("description")), "labels": steps.json_list(labels) if labels else ""}

    if (resource, op) == ("issue", "create"):
        kind = p.get("issueType")
        return AppStep("jira", "create_issue", {
            "project": text(located(p.get("project"))), "issue_type": text(located(kind, named=True)),
            "summary": text(p.get("summary")), **more("additionalFields")}, _same("id", "key"))  # fmt: skip
    if (resource, op) == ("issue", "get"):
        return AppStep("jira", "get_issue", {"issue": key}, _same("id", "key", "fields"))
    if (resource, op) == ("issue", "update"):
        return AppStep("jira", "update_issue", {
                       "issue": key, "summary": text(obj(p.get("updateFields")).get("summary")),
                       **more("updateFields")}, _nothing)  # fmt: skip
    if (resource, op) == ("issue", "getAll"):
        return AppStep("jira", "search_issues", {"jql": text(obj(p.get("options")).get("jql"))},
                       _same("id", "key", "fields"), many=True)  # fmt: skip
    if resource == "issueComment" and op == "add":
        return AppStep("jira", "add_comment", {"issue": key, "body": text(p.get("comment"))}, _same("id", "created"))
    raise Unmapped(_no_action("Jira", resource, op))


def _calendar(p: dict[str, Any], text: Text, _: Text) -> AppStep:
    resource, op = _what(p, "event", event="create")
    calendar, event = text(located(p.get("calendar"))), text(p.get("eventId"))
    names = ("id", "status", "summary", "description", "location", "start", "end", "htmlLink", "attendees", "organizer")
    if (resource, op) == ("event", "create"):
        more = obj(p.get("additionalFields"))
        start, end = text(p.get("start")), text(p.get("end"))
        notes = ["the people it invites were left out: add them on the step"] if more.get("attendees") else []
        if more.get("allday") in ("yes", True):
            when = {"start_date": start if "{{" in start else start[:10], "end_date": end if "{{" in end else end[:10]}
        else:
            when = {"start": start, "end": end}
            notes.append("check that its start and end carry a time offset (…T09:00:00+01:00)")
        return AppStep("google_calendar", "create_event", {
            "calendar": calendar, "summary": text(more.get("summary")), "description": text(more.get("description")),
            "location": text(more.get("location")), **when},
            _same("id", "status", "summary", "start", "end", "htmlLink"), step_notes=notes)  # fmt: skip
    if (resource, op) == ("event", "get"):
        return AppStep("google_calendar", "get_event", {"calendar": calendar, "event_id": event}, _same(*names))
    if (resource, op) == ("event", "delete"):
        return AppStep("google_calendar", "delete_event", {"calendar": calendar, "event_id": event}, _nothing)
    raise Unmapped(_no_action("Google Calendar", resource, op))


READERS: dict[str, Callable[[dict[str, Any], Text, Text], AppStep]] = {
    "slack": _slack, "gmail": _gmail, "googleSheets": _sheets, "airtable": _airtable, "github": _github,
    "microsoftOutlook": _outlook, "microsoftTeams": _teams, "jira": _jira, "googleCalendar": _calendar,
}  # fmt: skip


def app_step(kind: str, p: dict[str, Any], text: Text, column: Text) -> AppStep | None:
    """The app step an n8n node (`slack`, without n8n's prefix) becomes; None when it is no app we have."""
    if kind not in APPS:
        return None
    if kind not in READERS:
        raise Unmapped(f"the {APPS[kind][1]} node's settings are not read yet")
    return READERS[kind](p, text, column)


# ---- app nodes as an agent's tools ----
# n8n node -> (usual resource, {resource: its usual operation}, {resource: {operation: the actions that do it}}). n8n
# leaves the usual ones out of a file. An operation that no action does is not here: the report names the tool.
_RECORD = {"create": "create_record", "get": "get_record", "getAll": "query", "update": "update_record"}
TOOL_ACTIONS: dict[str, tuple[str, dict[str, str], dict[str, dict[str, str]]]] = {
    "slack": ("message", {"message": "post", "reaction": "add"}, {
        "message": {"post": "post_message", "history": "read_messages"},
        "channel": {"history": "read_messages", "getAll": "list_channels", "list": "list_channels"},
        "reaction": {"add": "add_reaction"}}),
    "gmail": ("message", {"message": "send", "draft": "create"}, {
        "message": {"send": "send_email", "reply": "reply", "get": "read_email", "getAll": "search_emails read_email",
                    "markAsRead": "mark_as_read", "markAsUnread": "add_label", "addLabels": "add_label",
                    "removeLabels": "remove_label"},
        "draft": {"create": "create_draft"},
        "thread": {"get": "read_thread", "getAll": "search_emails read_thread", "reply": "reply"}}),
    "googleSheets": ("sheet", {"sheet": "read"}, {
        "sheet": {"read": "read_rows", "readRows": "read_rows", "getRows": "read_rows", "append": "append_row"}}),
    "airtable": ("record", {"record": "get"}, {
        "record": {"get": "get_record", "read": "get_record", "search": "list_records", "list": "list_records",
                   "create": "create_record", "update": "update_record", "upsert": "upsert_record",
                   "delete": "delete_record", "deleteRecord": "delete_record"}}),
    "github": ("issue", {"issue": "create"}, {
        "issue": {"create": "create_issue", "createComment": "comment_on_issue", "get": "get_issue",
                  "edit": "update_issue"},
        "repository": {"getIssues": "list_issues", "getPullRequests": "list_pull_requests"}}),
    "microsoftOutlook": ("message", {"message": "send"}, {
        "message": {"send": "send_email", "reply": "reply", "get": "read_email",
                    "getAll": "list_emails search_emails"}}),
    "microsoftTeams": ("channelMessage", {"channelMessage": "create"}, {
        "channelMessage": {"create": "post_message", "getAll": "read_messages"},
        "channel": {"getAll": "list_channels"}}),
    "jira": ("issue", {"issue": "create"}, {
        "issue": {"create": "create_issue", "get": "get_issue", "getAll": "search_issues", "update": "update_issue",
                  "transitions": "list_transitions"},
        "issueComment": {"add": "add_comment"}}),
    "googleCalendar": ("event", {"event": "create", "calendar": "availability"}, {
        "event": {"create": "create_event", "get": "get_event", "getAll": "list_events",
                  "update": "update_event move_event", "delete": "delete_event"},
        "calendar": {"availability": "free_busy"}}),
    "googleDrive": ("file", {"file": "upload", "fileFolder": "search"}, {
        "file": {"upload": "upload_file", "createFromText": "upload_file", "download": "export_document read_file_text",
                 "list": "search_files"},
        "fileFolder": {"search": "search_files"}}),
    "notion": ("page", {"page": "create", "databasePage": "create", "block": "append"}, {
        "page": {"create": "create_page", "get": "get_page", "search": "search"},
        "databasePage": {"create": "add_database_item", "get": "get_page", "getAll": "query_database",
                         "update": "update_database_item"},
        "database": {"getAll": "search", "search": "search"},
        "block": {"append": "append_text", "getAll": "read_page_content"}}),
    "hubspot": ("contact", {"contact": "upsert", "deal": "create"}, {
        "contact": {"upsert": "find_contact_by_email create_contact update_contact", "getAll": "search_contacts",
                    "search": "search_contacts"},
        "deal": {"create": "create_deal", "get": "get_deal", "getAll": "search_deals", "search": "search_deals",
                 "update": "update_deal"}}),
    "linear": ("issue", {"issue": "create", "comment": "addComment"}, {
        "issue": {"create": "create_issue", "get": "get_issue", "getAll": "search_issues", "update": "update_issue"},
        "comment": {"addComment": "add_comment"}}),
    "asana": ("task", {"task": "create", "taskComment": "add"}, {
        "task": {"create": "create_task", "get": "get_task", "getAll": "list_tasks", "update": "update_task"},
        "taskComment": {"add": "add_comment"}, "project": {"getAll": "list_projects"}}),
    "zendesk": ("ticket", {"ticket": "create"}, {
        "ticket": {"create": "create_ticket", "get": "get_ticket", "getAll": "search_tickets",
                   "update": "update_ticket"}}),
    "stripe": ("balance", {"balance": "get", "customer": "get"}, {
        "balance": {"get": "get_balance"}, "charge": {"getAll": "list_payments"},
        "customer": {"create": "create_customer", "get": "get_customer", "getAll": "list_customers",
                     "update": "update_customer"}}),
    "twilio": ("sms", {"sms": "send"}, {"sms": {"send": "send_sms"}}),
    "salesforce": ("lead", {"lead": "create"}, {
        **dict.fromkeys(("account", "case", "contact", "customObject", "lead", "opportunity", "task"), _RECORD),
        "search": {"query": "query"}}),
    "serviceNow": ("user", {"incident": "get"}, {
        "incident": {"create": "create_incident", "get": "get_incident", "getAll": "search_incidents",
                     "update": "update_incident"}}),
    "microsoftExcel": ("workbook", {"workbook": "getAll", "table": "append", "worksheet": "getAll"}, {
        "workbook": {"getAll": "find_workbooks"}, "table": {"append": "add_table_rows", "getRows": "read_table_rows"},
        "worksheet": {"getAll": "list_worksheets", "readRows": "read_range", "update": "update_range"}}),
    "microsoftSharePoint": ("file", {}, {"file": {"upload": "upload_file"}}),
}  # fmt: skip
FROM_AI = "$fromAI"  # n8n's mark of a setting the model fills in
_NO_SETTING = {"resource", "operation", "authentication", "descriptionType", "toolDescription", "html", "format"}


@dataclass
class AppTool:
    connector: str
    actions: list[str]
    settings: dict[str, str]  # what n8n fixed for the agent, by the action's field: an app block fixes nothing
    lost: bool = False  # it fixed something these do not say
    notes: list[str] = field(default_factory=list)


def app_tool(kind: str, p: dict[str, Any]) -> AppTool | None:
    """The actions an app node plugged into an agent (`slack`, without n8n's prefix and `Tool`) lets it take; None when
    it is no app we have, `Unmapped` when no action does what it did."""
    if kind not in APPS:
        return None
    connector, app = APPS[kind]
    usual, operations, does = TOOL_ACTIONS[kind]
    resource, op = _what(p, usual, **operations)
    if op == "sendAndWait":
        raise Unmapped("it asked a person and waited; here an agent asks one before an action that changes something")
    actions = does.get(resource, {}).get(op, "").split()
    if not actions:
        raise Unmapped(_no_action(app, resource, op))
    if kind == "twilio" and p.get("toWhatsapp") is True:
        actions = ["send_whatsapp"]
    given = {k: v for k, v in p.items() if k not in _NO_SETTING and v not in (None, "", [], {}) and v is not False}
    plain = lambda v: v.removeprefix("=") if isinstance(v, str) else "" if v is None else str(v)  # noqa: E731
    try:
        step = READERS[kind](p, plain, lambda _: FROM_AI) if kind in READERS else None
    except Unmapped:  # as a step it lacks something; an agent fills it in
        step = None
    if step is None:
        return AppTool(connector, actions, {}, any(FROM_AI not in str(v) for v in given.values()))
    if step.action not in actions:  # a Teams message that answers another
        actions = [step.action]
    fixed = {k: v for k, v in step.args.items() if v.strip() and FROM_AI not in v and k not in _NO_SETTING}
    return AppTool(connector, actions, fixed, notes=step.notes)


# ---- triggers ----
@dataclass
class AppTrigger:
    connector: str
    trigger: str
    params: dict[str, str]
    way: Way
    notes: list[str] = field(default_factory=list)
    fixed: dict[str, str] = field(default_factory=dict)  # `$json.<name>` that is one of its settings


def _asked(value: Any) -> str:
    """A trigger's setting: written out (an expression has no run to read yet)."""
    if value is None or isinstance(value, dict | list):
        return ""
    return "" if str(value).startswith("=") else str(value)


def app_trigger(kind: str, p: dict[str, Any]) -> AppTrigger | None:
    """The app trigger an n8n trigger node becomes; None when it is not one of these; `Unmapped` when it cannot."""
    if kind == "gmailTrigger":
        query, label, notes = mail_filters(obj(p.get("filters")), _asked)
        if query:
            notes.append(f"its filter ({query[:120]}) was left out: put a Choose a path step first")
        return AppTrigger("gmail", "new_email", {"label": label},
                          _renamed(id="id", threadId="thread_id", labelIds="label_ids"), notes)  # fmt: skip
    if kind == "googleSheetsTrigger":
        event = str(p.get("event") or "anyUpdate")
        if event == "rowUpdate":
            raise Unmapped("it starts when a row changes; here a new row starts a run")
        book, sheet, notes = sheet_of(p, _asked)
        if event != "rowAdded":
            notes.append("it starts for new rows only, not for changed ones")
        return AppTrigger("google_sheets", "new_row", {"spreadsheet_id": book, "sheet": sheet}, _sheet_way, notes)
    if kind == "slackTrigger":
        events = p.get("trigger")
        events = [str(e) for e in events] if isinstance(events, list) else [str(events or "")]
        if p.get("watchWorkspace") or not {"message", "any_event"} & set(events):
            raise Unmapped("it watches something else than the messages of one channel")
        channel = _asked(located(p.get("channelId")))
        notes = ["it starts for new messages only"] if events != ["message"] else []
        return AppTrigger("slack", "new_message", {"channel": channel}, _same("type", "user", "text", "ts"), notes,
                          {"channel": channel} if channel else {})  # fmt: skip
    if kind == "githubTrigger":
        events = p.get("events") if isinstance(p.get("events"), list) else []
        if p.get("resource") == "organization" or not {"issues", "*"} & {str(e) for e in events or []}:
            raise Unmapped("it starts for something else than a repository's issues")
        notes = ["it starts for new issues only"]

        def issue(path: Path) -> Path | None:
            return path[2:] if path[:2] == ("body", "issue") and len(path) > 2 else None

        return AppTrigger("github", "new_issue", repository(p, _asked), issue, notes)
    if kind == "microsoftOutlookTrigger":
        notes = ["its filters were left out: it starts for every e-mail of the inbox"] if obj(p.get("filters")) else []
        return AppTrigger("outlook", "new_email", {}, outlook_way, notes)
    if kind == "googleCalendarTrigger":
        if p.get("triggerOn") != "eventCreated":
            raise Unmapped(
                "it starts when an event changes, begins, ends or is cancelled; here a new event starts a run"
            )
        return AppTrigger("google_calendar", "new_event", {"calendar": _asked(located(p.get("calendarId")))},
                          lambda path: path or None)  # fmt: skip
    if kind == "googleDriveTrigger":
        if p.get("triggerOn") != "specificFolder" or p.get("event") != "fileCreated":
            raise Unmapped("it starts for something else than a new file in a folder")
        folder = in_address(p.get("folderToWatch"), r"/folders/([A-Za-z0-9_-]+)")
        return AppTrigger("google_drive", "new_file", {"folder_id": _asked(folder)},
                          _same("id", "name", "mimeType", "createdTime", "modifiedTime", "webViewLink"))  # fmt: skip
    app = APPS.get(kind.removesuffix("Trigger"))
    if app is not None and kind.endswith("Trigger"):
        raise Unmapped(f"its settings are not read yet; if {app[1]} has an app trigger that fits, add it there")
    return None


def _whole(value: Any, default: int, least: int, most: int) -> int | None:
    """A number of a schedule: the default when it is not there, None when it is no number that fits."""
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, int | str) or not re.fullmatch(r"\d{1,4}", str(value)):
        return None
    return int(value) if least <= int(value) <= most else None


def schedules(p: dict[str, Any]) -> list[tuple[str, str]]:
    """A Schedule Trigger's rules as (cron expression, note), or ("", why it has none)."""
    rules = rows_of(p.get("rule"), "interval") or [{}]
    return [_schedule(r) for r in rules]


def _schedule(r: dict[str, Any]) -> tuple[str, str]:
    kind = str(r.get("field") or "days")
    unclear = ("", "its settings are not a schedule AgentCanvas can read")
    minute, hour = _whole(r.get("triggerAtMinute"), 0, 0, 59), _whole(r.get("triggerAtHour"), 0, 0, 23)
    if kind == "cronExpression":
        parts = str(r.get("expression") or "").removeprefix("=").split()
        if len(parts) == 6:  # n8n takes seconds first
            if not parts[0].isdigit():
                return "", "it runs more than once a minute; the shortest schedule here is one minute"
            parts = parts[1:]
        return (" ".join(parts), "") if len(parts) == 5 and "{{" not in "".join(parts) else unclear
    if kind == "seconds":
        return "", "it runs every few seconds; the shortest schedule here is one minute"
    if minute is None or hour is None:
        return unclear
    if kind == "minutes":
        every = _whole(r.get("minutesInterval"), 5, 1, 59)
        return (f"*/{every} * * * *", "") if every else unclear
    if kind == "hours":
        every = _whole(r.get("hoursInterval"), 1, 1, 23)
        return (f"{minute} {'*' if every == 1 else f'*/{every}'} * * *", "") if every else unclear
    if kind == "days":
        every = _whole(r.get("daysInterval"), 1, 1, 31)
        if not every:
            return unclear
        note = f"every {every} days is counted from the 1st of each month" if every > 1 else ""
        return f"{minute} {hour} {'*' if every == 1 else f'*/{every}'} * *", note
    if kind == "weeks":
        if _whole(r.get("weeksInterval"), 1, 1, 52) != 1:
            return "", "it runs every few weeks, which a schedule here cannot say"
        given = r.get("triggerAtDay")
        days = [_whole(d, 0, 0, 7) for d in (given if isinstance(given, list) and given else [0])[:7]]
        if None in days:
            return unclear
        return f"{minute} {hour} * * {','.join(str(d) for d in sorted({(d or 0) % 7 for d in days}))}", ""
    if kind == "months":
        every, day = _whole(r.get("monthsInterval"), 1, 1, 12), _whole(r.get("triggerAtDayOfMonth"), 1, 1, 31)
        if not every or not day:
            return unclear
        return f"{minute} {hour} {day} {'*' if every == 1 else f'*/{every}'} *", ""
    return unclear
