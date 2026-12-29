"""The help under a run's error is about that error: the first rule that matches wins, so a rule for the AI provider
must not catch a missing mailbox, a customer system's 401 or a step's own time limit."""

from __future__ import annotations

import pytest

from agentcanvas.validation.help import run_error_help

CASES = [
    # what the run said, what its help must speak of
    ("ActionError: 'send_reply' failed: the connection 'Support mailbox' does not exist in this project "
     "(Settings > Mailboxes and webhooks)", "connection this project does not have"),
    ("ActionError: no mail server: choose an e-mail connection on the step, or ask the operator to set "
     "AGENTCANVAS_SMTP_HOST and AGENTCANVAS_SMTP_FROM", "connection this project does not have"),
    ("ActionError: 'send_follow_up': nobody to send to (the To setting is empty)", "no address to send to"),
    ("ActionError: 'send_reply': 'jo' is not an e-mail address", "empty or not usable"),
    ("ActionError: the mail server: SMTPAuthenticationError: (535, b'bad credentials') (after 1 s); it may have taken "
     "the message", "The mail server did not take"),
    ("ActionError: could not reach the mail server: ConnectionRefusedError: [Errno 111] Connection refused",
     "The mail server did not take"),
    ("ActionError: crm.example.com answered HTTP 401: Unauthorized", "refused the sign-in"),
    ("ActionError: Zendesk answered 403: forbidden", "refused the sign-in"),
    ("ToolException: HTTP 401 from api.example.com: invalid api_key", "refused the sign-in"),
    ("ActionError: crm.example.com answered HTTP 404: Not Found", "not there"),
    ("ActionError: Slack answered 429: too many requests", "asks you to wait"),
    ("ActionError: crm.example.com did not answer in time or broke off (ReadTimeout); it may have received the request",
     "not the AI model"),
    ("NotFound: knowledge base 'handbook' not found in this project; add it on the Knowledge page", "knowledge base"),
    ("NodeTimeoutError: Node 'plan_itinerary' exceeded its run timeout of 60.000s (elapsed: 60.002s).",
     "its own time limit"),
    ("ConnectorOff: Slack is not switched on: an admin switches it on in Settings > Connectors", "business app"),
    ("MCPError: Not Found", "tool server (MCP)"),
    ("McpError: Connection refused", "tool server (MCP)"),
    ("OpenAIInvalidRequestError: Error code: 400 - {'error': {'message': 'only text output is supported'}}",
     "kind of answer"),
    ("KeyError: \"secret 'CRM_KEY' is not set for this project\"", "secret or variable"),
    ("RuntimeError: scripts/tidy.js failed: Cannot read properties of undefined (reading 'x')", "code step"),
    # still about the AI model or its provider
    ("NotFoundError: Error code: 404 - {'error': {'message': \"model 'qwen9' not found\"}}", "this model name"),
    ("AuthenticationError: Error code: 401 - invalid x-api-key", "refused the API key"),
    ("RateLimitError: Error code: 429 - rate limit reached", "too many requests"),
    ("PermissionDeniedError: Error code: 403 - this key may not use the model", "does not let this key"),
    ("APITimeoutError: Request timed out.", "did not answer in time"),
    ("APIConnectionError: Connection error.", "most often the AI model's"),
    ("UndefinedError: 'question' is undefined", "no value yet"),
    ("WorkflowHasErrors: E010 'reply' has no prompt; the workflow has errors", "still has problems"),
]  # fmt: skip


@pytest.mark.parametrize(("error", "says"), CASES, ids=[c[0][:60] for c in CASES])
def test_the_help_is_about_this_error(error, says):
    found = run_error_help(error)
    assert found and says in found["what"], found


@pytest.mark.parametrize("error", ["ValidationError: 1 validation error for Invoice\ntotal\n  Input should be a number",
                                   "the project does not exist"])  # fmt: skip
def test_an_error_of_another_kind_gets_no_help_rather_than_a_wrong_one(error):
    assert run_error_help(error) is None


def test_a_steps_time_limit_is_raised_where_it_is_set():
    found = run_error_help("NodeTimeoutError: Node 'draft' exceeded its run timeout of 60.000s")
    assert found and "Runtime policies" in found["fix"] and "AI model block" not in found["fix"]
