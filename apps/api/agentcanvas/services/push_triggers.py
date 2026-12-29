"""Instant app triggers (FIX-12): the app calls a webhook when something happens, instead of being read every minute.

An app trigger is offered as instant when its app signs its webhooks in a way there is a preset for
(`registry/webhook_presets.json`) and sends an event that means the same as the polled trigger. It is a **webhook
trigger** whose config names what it stands for (`source`: connector, trigger, params), so everything a webhook has
applies: the app's signature is checked before anything is read, a delivery seen before is refused, the address and
secret are shown as for any webhook. On top of that, each delivery is:

- **filtered**: only the event the trigger is about, in the repository or channel its settings name, starts a run.
  Anything else the app sends is answered 202 `{"ignored": ...}`, so the app does not send it again;
- **shaped** into the item the polled trigger gives (`body` in the field mapping), so a mapping made for one works for
  the other, and the connector's own sample item can be mapped before the first event.

The webhook is made at the app by a person, who pastes the address there: AgentCanvas registers nothing at the app.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from agentcanvas import connectors
from agentcanvas.connectors.manifest import builtin
from agentcanvas.errors import InvalidInput
from agentcanvas.services import webhook_auth


class PushSource(BaseModel):
    """What an instant app trigger stands for: the polled trigger of a business connector."""

    connector: str = Field(min_length=1, max_length=100, description="the business connector, e.g. github")
    trigger: str = Field(min_length=1, max_length=100, description="its trigger, e.g. new_issue")
    params: dict[str, Any] = Field(default_factory=dict, description="the trigger's settings, as for an app trigger")


# (the delivery's body, its headers in lower case, the trigger's settings) -> the item, or why it is not one
Shape = Callable[[dict[str, Any], dict[str, str], dict[str, Any]], dict[str, Any] | str]


@dataclass(frozen=True)
class Push:
    preset: str  # how the app signs (registry/webhook_presets.json)
    events: tuple[str, ...]  # what to subscribe to at the app, as the app names it
    shape: Shape


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _github_issue(body: dict[str, Any], headers: dict[str, str], params: dict[str, Any]) -> dict[str, Any] | str:
    event = headers.get("x-github-event", "")
    if event not in ("issues", "pull_request") or body.get("action") != "opened":
        return f"{event or 'this event'} {body.get('action') or ''}".strip() + " is not a new issue"
    where = str(_dict(body.get("repository")).get("full_name") or "")
    if where.lower() != f"{params.get('owner')}/{params.get('repo')}".lower():
        return "another repository"
    if event == "issues":
        return _dict(body.get("issue"))
    pull = _dict(body.get("pull_request"))  # GitHub's list of issues has the pull requests too, marked like this
    return {**pull, "pull_request": {k: pull.get(k) for k in ("url", "html_url", "diff_url", "patch_url")}}


def _stripe_payment(body: dict[str, Any], headers: dict[str, str], params: dict[str, Any]) -> dict[str, Any] | str:
    return body if body.get("type") == "payment_intent.succeeded" else f"{body.get('type')} is not a payment"


def _stripe_customer(body: dict[str, Any], headers: dict[str, str], params: dict[str, Any]) -> dict[str, Any] | str:
    if body.get("type") != "customer.created":
        return f"{body.get('type')} is not a new customer"
    return _dict(_dict(body.get("data")).get("object"))


def _slack_message(body: dict[str, Any], headers: dict[str, str], params: dict[str, Any]) -> dict[str, Any] | str:
    event = _dict(body.get("event"))
    if body.get("type") != "event_callback" or event.get("type") != "message":
        return "not a message"
    if event.get("channel") != params.get("channel"):
        return "another channel"
    subtype = event.get("subtype")
    if subtype in ("message_changed", "message_deleted", "message_replied"):
        return "a change to an earlier message"
    if event.get("thread_ts") not in (None, event.get("ts")) and subtype != "thread_broadcast":
        return "a reply in a thread"  # the channel's history, which is what is polled, does not hold them either
    by = event.get("app_id") or _dict(event.get("bot_profile")).get("app_id")
    if by and by == body.get("api_app_id"):
        return "a message the app posted itself"  # the polled trigger leaves them out too (its `own`)
    return event


def _zendesk_ticket(body: dict[str, Any], headers: dict[str, str], params: dict[str, Any]) -> dict[str, Any] | str:
    if body.get("type") != "zen:event-type:ticket.created":
        return f"{body.get('type')} is not a new ticket"
    ticket = dict(_dict(body.get("detail")))
    # the event writes ids as text and states in capitals; the API, which is what is polled, as numbers and small
    for key, value in ticket.items():
        if (key == "id" or key.endswith("_id")) and key != "external_id" and isinstance(value, str) and value.isdigit():
            ticket[key] = int(value)
    for key in ("status", "priority", "type"):
        if isinstance(ticket.get(key), str):
            ticket[key] = ticket[key].lower()
    via = _dict(ticket.get("via"))
    if isinstance(via.get("channel"), str):
        ticket["via"] = {**via, "channel": via["channel"].lower()}
    return ticket


PUSHES: dict[tuple[str, str], Push] = {
    ("github", "new_issue"): Push("github", ("Issues", "Pull requests"), _github_issue),
    ("slack", "new_message"): Push("slack", ("message.channels", "message.groups"), _slack_message),
    ("stripe", "new_customer"): Push("stripe", ("customer.created",), _stripe_customer),
    ("stripe", "new_payment"): Push("stripe", ("payment_intent.succeeded",), _stripe_payment),
    ("zendesk", "new_ticket"): Push("zendesk", ("Ticket created",), _zendesk_ticket),
}


def checked(source: PushSource) -> PushSource:
    """`source`, naming a trigger its app can call a webhook for, with settings the trigger takes."""
    manifest = builtin().get(source.connector)
    push = PUSHES.get((source.connector, source.trigger))
    trigger = manifest.trigger(source.trigger) if manifest is not None else None
    if manifest is None or push is None or trigger is None:
        names = ", ".join(f"{c}.{t}" for c, t in PUSHES)
        raise InvalidInput(
            f"'{source.connector}.{source.trigger}' cannot be instant: make an app trigger, which reads the app about "
            f"once a minute (instant: {names})"
        )
    connectors.check_args(trigger, source.params)
    return source


def item(source: dict[str, Any], body: Any, headers: dict[str, str]) -> dict[str, Any] | str:
    """The new item a signed delivery is about, as the polled trigger gives it; else, in words, why it is not one."""
    push = PUSHES.get((str(source.get("connector")), str(source.get("trigger"))))
    if isinstance(body, dict) and isinstance(body.get("payload"), str) and len(body) == 1:
        try:  # GitHub's other content type, a form with the event in one field: the one its page has chosen already
            body = webhook_auth.read_json(body["payload"])
        except ValueError:
            pass
    if push is None or not isinstance(body, dict):
        return "not an event of this trigger"
    found = push.shape(body, {k.lower(): v for k, v in headers.items()}, _dict(source.get("params")))
    return found or "an event without its item"
