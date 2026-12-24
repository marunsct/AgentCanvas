"""SEC-10: a Test button's failure says the error's class, the HTTP status and a fixed hint, never the server's
answer (the address field must not become a way to read what the API server can reach); Test buttons are
rate-limited and refused at a spending cap."""

from __future__ import annotations

import httpx

from agentcanvas.adapters.langchain.testing import DemoResources
from agentcanvas.security.outbound_errors import describe

URL = "/v1/projects/prj_default/setup"
BODY = {"model": "openai_compatible:m", "base_url": "http://10.0.0.5:8080/v1", "api_key": "sk-test-key-1"}


def test_only_the_class_the_status_and_a_hint():
    request = httpx.Request("GET", "http://10.0.0.5/v1/models")
    answer = httpx.Response(404, text="<h1>Internal wiki: db password hunter2</h1>", request=request)
    err = httpx.HTTPStatusError("Client error '404' <h1>Internal wiki: db password hunter2</h1>", request=request,
                                response=answer)  # fmt: skip
    said = describe(err)
    assert said.startswith("HTTPStatusError (404): not found") and "hunter2" not in said and "wiki" not in said

    class APIStatusError(Exception):  # like the OpenAI and Anthropic SDKs' errors
        status_code = 429

    assert describe(APIStatusError("rate limit: org-123 body")) == (
        "APIStatusError (429): rate-limited or out of credit: try again later, or check the account"
    )
    assert describe(RuntimeError("secret page text")) == "RuntimeError: the call failed"
    assert describe(httpx.ConnectError("[Errno 111] refused 10.0.0.5")).endswith("is this its address?")
    assert describe(httpx.ReadTimeout("slow")).endswith("did not answer in time")
    try:  # the SDK's error wraps the HTTP one
        try:
            raise err
        except httpx.HTTPStatusError as inner:
            raise ValueError("wrapped: " + str(inner)) from inner
    except ValueError as outer:
        assert describe(outer) == "ValueError (404): " + said.split(": ", 1)[1]
    assert describe(Exception("x" * 1000)) == "Exception: the call failed"


async def test_the_setup_test_does_not_echo_what_the_server_answered(api_client, app):
    class Echoing(DemoResources):
        def model(self, name, config):
            raise RuntimeError("Error code: 400 - {'error': 'AWS metadata: AKIA-something'}")

    app.state.projects.resources_class = Echoing
    r = (await api_client.post(f"{URL}/test", json=BODY)).json()
    assert r["ok"] is False and r["error"] == "RuntimeError: the call failed"


class Refusing(DemoResources):  # no network: every model call fails at once
    def model(self, name, config):
        raise RuntimeError("refused")


async def test_test_buttons_are_rate_limited(api_client, app, monkeypatch):
    from types import SimpleNamespace

    from agentcanvas.api.v1 import setup
    from agentcanvas.services import ratelimit

    monkeypatch.setattr(ratelimit, "time", SimpleNamespace(time=lambda: 1_800_000_030.0))  # inside one minute
    monkeypatch.setattr(setup, "TESTS_PER_MINUTE", 2)
    app.state.projects.resources_class = Refusing
    codes = [(await api_client.post(f"{URL}/test", json=BODY)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    r = await api_client.post("/v1/projects/prj_default/model-health/test", json={"model": "openai_compatible:m"})
    assert r.status_code == 429 and "connection test" in r.json()["detail"]


async def test_test_buttons_are_refused_at_a_spending_cap(api_client, app):
    from agentcanvas.errors import SpendingCapReached

    async def at_cap(project_id):
        raise SpendingCapReached("the organisation reached its day spending cap", retry_after=60)

    app.state.spend_caps.refuse = at_cap
    app.state.projects.resources_class = Refusing
    r = await api_client.post(f"{URL}/test", json=BODY)
    assert r.status_code == 429 and "spending cap" in r.json()["detail"]
