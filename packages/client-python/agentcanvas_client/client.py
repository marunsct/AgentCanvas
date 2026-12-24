"""`Client` and `AsyncClient`: the generated operations on a connection (hand-written)."""

from __future__ import annotations

import asyncio
import inspect
import threading
import time
from collections.abc import Awaitable, Callable
from typing import Any, cast

from . import models as m
from ._async import AsyncOperations
from ._sync import SyncOperations

RENEW_BEFORE = 300.0  # a traded token is renewed this long before it ends (or halfway, when it is shorter-lived)
_EXCHANGE = "/v1/auth/token-exchange"


def _exchange_body(service_account_id: str, subject_token: str, **limits: Any) -> m.TokenExchangeIn:
    body: m.TokenExchangeIn = {"service_account_id": service_account_id, "subject_token": subject_token}
    for name in ("scopes", "project_ids", "environments"):
        if limits.get(name) is not None:
            body[name] = list(limits[name])
    return body


class _Traded:
    """A traded token and when to renew it."""

    def __init__(self) -> None:
        self.token: str | None = None
        self.renew_at = self.ends_at = 0.0

    @property
    def due(self) -> bool:
        return self.token is None or time.monotonic() >= self.renew_at

    def keep(self, answer: m.TokenExchangeOut, asked_at: float) -> str:
        lasts = float(answer["expires_in"])
        self.token = answer["access_token"]
        self.renew_at, self.ends_at = asked_at + max(lasts - RENEW_BEFORE, lasts / 2), asked_at + lasts
        return self.token

    def still(self) -> str | None:
        """The token in hand when a renewal failed: used until it ends (the renewal is tried again in a minute)."""
        self.renew_at = time.monotonic() + 60
        return self.token if time.monotonic() < self.ends_at else None


class Client(SyncOperations):
    """The AgentCanvas API, one method per operation.

        from agentcanvas_client import Client

        with Client("https://agentcanvas.example.com/api", token="act_…") as api:
            wf = api.get_workflow("wf_…")
            for version in api.iter_list_versions(wf["id"], limit=50):
                ...

    `base_url` and `token` default to `AGENTCANVAS_URL` and `AGENTCANVAS_TOKEN`; `token` can be a function, asked before
    each request for a token that is renewed. `timeout` is how long an answer is waited for, in seconds. `org_id` sends
    `X-Org-Id` (the organisation to act in). `retry` says how requests that were not done are sent again; `http` (an
    httpx.Client) or `transport` replaces the connection, for a proxy, certificates or tests.
    """

    @classmethod
    def from_workload_identity(
        cls,
        base_url: str | None = None,
        *,
        service_account_id: str,
        subject_token: str | Callable[[], str],
        scopes: list[str] | None = None,
        project_ids: list[str] | None = None,
        environments: list[str] | None = None,
        **kwargs: Any,
    ) -> Client:
        """A client with a one-hour service-account token, traded for the workload's own identity token (GitHub
        Actions' OIDC token, a Kubernetes service account's): no stored secret (`POST /v1/auth/token-exchange`).

        The token is renewed before it ends. A process that runs for longer than an hour gives `subject_token` as a
        function that answers a current identity token (it reads the projected file again, say): an identity token
        given as text is traded again as it is, which its issuer's expiry may refuse."""
        client = cls(base_url, token="", **kwargs)
        traded, lock = _Traded(), threading.Lock()

        def token() -> str:
            with lock:
                if not traded.due:
                    return cast(str, traded.token)
                asked_at = time.monotonic()
                try:
                    subject = subject_token() if callable(subject_token) else subject_token
                    body = _exchange_body(
                        service_account_id, subject, scopes=scopes, project_ids=project_ids, environments=environments
                    )
                    return traded.keep(client.request("POST", _EXCHANGE, json=body, anonymous=True), asked_at)
                except Exception:
                    if (current := traded.still()) is None:
                        raise
                    return current

        token()  # a trade that is refused says so now
        client.token = token
        return client


class AsyncClient(AsyncOperations):
    """`Client` for asyncio: every operation is a coroutine, `iter_…` methods are async iterators.

    async with AsyncClient("https://agentcanvas.example.com/api", token="act_…") as api:
        async for event in await api.api_run_stream("dep_…", {"input": {"question": "Hi"}}):
            print(event.json())
    """

    @classmethod
    async def from_workload_identity(
        cls,
        base_url: str | None = None,
        *,
        service_account_id: str,
        subject_token: str | Callable[[], str | Awaitable[str]],
        scopes: list[str] | None = None,
        project_ids: list[str] | None = None,
        environments: list[str] | None = None,
        **kwargs: Any,
    ) -> AsyncClient:
        """`Client.from_workload_identity`, for asyncio (`subject_token` may be a coroutine function)."""
        client = cls(base_url, token="", **kwargs)
        traded, lock = _Traded(), asyncio.Lock()

        async def token() -> str:
            async with lock:
                if not traded.due:
                    return cast(str, traded.token)
                asked_at = time.monotonic()
                try:
                    subject = subject_token() if callable(subject_token) else subject_token
                    if inspect.isawaitable(subject):
                        subject = await subject
                    body = _exchange_body(
                        service_account_id, subject, scopes=scopes, project_ids=project_ids, environments=environments
                    )
                    return traded.keep(await client.request("POST", _EXCHANGE, json=body, anonymous=True), asked_at)
                except Exception:
                    if (current := traded.still()) is None:
                        raise
                    return current

        await token()  # a trade that is refused says so now
        client.token = token
        return client
