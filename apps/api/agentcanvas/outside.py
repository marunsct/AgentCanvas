"""What someone outside the organisation is told when it stops a run: a visitor of a share page or a form, a chat app's
user, whoever sends a webhook or calls with a deployment's key.

The full reason (an admin's words on a hold, a policy's or a safety rule's name and what it found, a spending cap's
amount, a server setting) is for the organisation's members: the editor's answer, the trigger, the run, the audit log.
So is the text of an exception a step raised: it may quote a prompt, a row, an address or a file's path.
A refusal says so itself: its class (or the raise) names a message in `DomainError.outside`, and `api/problems.py`
answers with it unless a signed-in member asks, so a new entrance that knows nothing of this gives nothing away."""

from __future__ import annotations

import functools
import re
from typing import Any

from agentcanvas import i18n
from agentcanvas.errors import DomainError

KEPT = ("retry_after", "until", "code", "scope", "period", "challenge")  # what a program needs to know when to retry


def refusal(exc: DomainError) -> tuple[str, dict[str, Any]]:
    """A refusal's text (translatable) and extra fields, as an outside caller gets them."""
    if exc.outside is None:
        return exc.detail, exc.extra
    return i18n.said(exc.outside), {k: v for k, v in exc.extra.items() if k in KEPT}


# A run's error keeps no kind of its own in the database, so the server's own sentences are known by their words;
# tests/test_outside.py makes each of them for real
_RUN_ERRORS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"broke your organisation's safety rule '"), "outside.withheld"),
    (re.compile(r"^refused by your organisation's safety rule '"), "outside.guard"),
    (re.compile(r"^refused by your organisation's polic"), "outside.policy"),
    (re.compile(r"^spending cap reached: |reached its (day|month) spending cap \("), "outside.spending"),
    (re.compile(r"\(AGENTCANVAS_RECURSION_LIMIT\)"), "outside.steps"),
    (re.compile(r"\(AGENTCANVAS_[A-Z_]+[,)]"), "outside.tooLong"),
    (
        re.compile(r"^stopped after \d+ steps without reaching END|^stopped: '.*' ran \d+ times without"),
        "outside.steps",
    ),
    (re.compile(r"^'.*' changed since this version was published \("), "outside.policy"),  # a connector's tools
    (re.compile(r"^budget exceeded: "), "outside.budget"),
    (re.compile(r"^waited .* s for a free run slot"), "outside.busy"),
    (re.compile(r"^stopped by an admin"), "outside.stopped"),
)
# the server's sentences a caller may read as they are: what to do next, with nothing of the workflow in them
_PLAIN = re.compile(
    r"^(cancelled by user$|its conversation was deleted$|its server stopped|nothing to resume on this conversation$"
    r"|no one answered within \d+ days|the answer is for a question this conversation no longer asks"
    r"|several questions wait in this conversation|another server took this run over$|paused for a server restart)"
)
FAILED = "the run failed"
_NEUTRAL = re.compile(rf"^{FAILED}( \([A-Za-z_][A-Za-z0-9_]*\))?$")
_CHECK = re.compile(r"^(?:GuardrailError: )?(Safety check '.*?' stopped the run)", re.S)  # guardrails.stop_message
_KIND = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")  # an exception's name


_WITHHELD = re.compile(
    r"\[withheld: this (tool's answer |step's answer |)broke your organisation's safety rule '.*?'\]"
)


def names_hidden(value: Any) -> Any:
    """`value` (a run's output, what a pause asks) without the names of the safety rules that withheld parts of it."""
    if isinstance(value, str):
        if "[withheld: " not in value:
            return value
        return _WITHHELD.sub(lambda m: f"[withheld: this {m[1]}broke a safety rule]", value)
    if isinstance(value, dict):
        return {k: names_hidden(v) for k, v in value.items()}
    if isinstance(value, list):
        return [names_hidden(v) for v in value]
    return value


@functools.cache
def _said() -> frozenset[str]:
    """What `run_error` itself says: an answer may pass it at more than one entrance."""
    return frozenset(i18n.t(key, i18n.DEFAULT) for _, key in _RUN_ERRORS)


def run_error(message: Any, *, cancelled: bool = False) -> Any:
    """A failed (or `cancelled`) run's error as whoever called for the run gets it: the server's own sentences, and of
    anything else only what kind of error it was. The run's page has the whole message."""
    if not isinstance(message, str):
        return message
    for words, key in _RUN_ERRORS:
        if words.search(message):
            return i18n.t(key, i18n.DEFAULT)
    if _PLAIN.match(message) or _NEUTRAL.match(message) or message in _said():
        return message
    if check := _CHECK.match(message):  # the workflow's own check, without what it found
        return check[1]
    if cancelled:
        return i18n.t("outside.stopped", i18n.DEFAULT)
    kind, sep, _ = message.partition(": ")
    return f"{FAILED} ({kind})" if sep and _KIND.fullmatch(kind) else FAILED


def event(ev: dict[str, Any]) -> dict[str, Any] | None:
    """A run's event as a public stream carries it: no policy's or safety rule's name. None: it does not leave."""
    kind = ev.get("type")
    if kind == "RUN_ERROR":
        said = run_error(ev.get("message"), cancelled=ev.get("code") == "cancelled")
        return {**{k: v for k, v in ev.items() if k != "guard"}, "message": said}
    if kind == "STEP_FINISHED" and ev.get("error"):
        ev = {**ev, "error": run_error(ev["error"])}
    if kind == "CUSTOM" and ev.get("name") in ("ac.policy", "ac.cost_alert"):
        return None  # which of the organisation's policies the run breaks, what it spends and may spend
    if kind == "CUSTOM" and ev.get("name") == "ac.guard" and isinstance(value := ev.get("value"), dict):
        if value.get("source") == "org":
            return {**ev, "value": {k: v for k, v in value.items() if k not in ("guard", "guard_id")}}
    return names_hidden(ev)
