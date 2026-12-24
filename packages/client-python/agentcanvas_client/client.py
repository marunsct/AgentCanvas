"""`Client` and `AsyncClient`: the generated operations on a connection (hand-written)."""

from __future__ import annotations

from typing import Any

from . import models as m
from ._async import AsyncOperations
from ._sync import SyncOperations


def _exchange_body(service_account_id: str, subject_token: str, **limits: Any) -> m.TokenExchangeIn:
    body: m.TokenExchangeIn = {"service_account_id": service_account_id, "subject_token": subject_token}
    for name in ("scopes", "project_ids", "environments"):
        if limits.get(name) is not None:
            body[name] = list(limits[name])
    return body


class Client(SyncOperations):
    """The AgentCanvas API, one method per operation.

        from agentcanvas_client import Client

        with Client("https://agentcanvas.example.com/api", token="act_…") as api:
            wf = api.get_workflow("wf_…")
            for version in api.iter_list_versions(wf["id"], limit=50):
                ...

    `base_url` and `token` default to `AGENTCANVAS_URL` and `AGENTCANVAS_TOKEN`. `org_id` sends `X-Org-Id` (the
    organisation to act in). `retry` says how requests that were not done are sent again; `http` (an httpx.Client) or
    `transport` replaces the connection, for a proxy, certificates or tests.
    """

    @classmethod
    def from_workload_identity(
        cls,
        base_url: str | None = None,
        *,
        service_account_id: str,
        subject_token: str,
        scopes: list[str] | None = None,
        project_ids: list[str] | None = None,
        environments: list[str] | None = None,
        **kwargs: Any,
    ) -> Client:
        """A client with a one-hour service-account token, traded for the workload's own identity token (GitHub
        Actions' OIDC token, a Kubernetes service account's): no stored secret (`POST /v1/auth/token-exchange`)."""
        client = cls(base_url, token="", **kwargs)
        body = _exchange_body(
            service_account_id, subject_token, scopes=scopes, project_ids=project_ids, environments=environments
        )
        client.token = client.token_exchange(body)["access_token"]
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
        subject_token: str,
        scopes: list[str] | None = None,
        project_ids: list[str] | None = None,
        environments: list[str] | None = None,
        **kwargs: Any,
    ) -> AsyncClient:
        """`Client.from_workload_identity`, for asyncio."""
        client = cls(base_url, token="", **kwargs)
        body = _exchange_body(
            service_account_id, subject_token, scopes=scopes, project_ids=project_ids, environments=environments
        )
        client.token = (await client.token_exchange(body))["access_token"]
        return client
