"""Memory inspector (M4-T12, FR-MEM-04): browse, search and delete long-term memories; erase a namespace.

Runs keep each organisation's memories under its own root ("org:<id>", see the adapter's `org_prefix`). The
inspector works inside the caller's organisation only: namespaces are shown and taken without that root."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.adapters.spi import MemoryAbility, require
from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.runs import runner
from agentcanvas.errors import Forbidden, InvalidInput
from agentcanvas.runtime.runner import Runner
from agentcanvas.services import legal_holds
from agentcanvas.services.data_subjects import NAMESPACES

router = APIRouter(prefix="/memory", tags=["memory"])


class NamespaceOut(BaseModel):
    namespace: str  # "memories/user/usr_x"
    parts: list[str]


class MemoryItem(BaseModel):
    namespace: list[str]
    key: str
    value: dict[str, Any]
    created_at: str | None = None
    updated_at: str | None = None


def _root(user: CurrentUser) -> tuple[str, ...]:
    return (f"org:{user.org_id}",)


def _labels(namespace: str) -> tuple[str, ...]:
    """The labels of a "a/b/c" namespace. The store refuses a label with a period or a control character (langgraph
    checkpoint 4.3 raises on them, which was a 500): they are a 422 here."""
    parts = tuple(p for p in namespace.strip("/").split("/") if p)
    if any("." in p or any(ord(c) < 32 for c in p) for p in parts):
        raise InvalidInput("a namespace label cannot contain a period or a control character")
    return parts


def _parse(namespace: str, user: CurrentUser, *, allow_empty: bool = False) -> tuple[str, ...]:
    """The store namespace for `namespace`, inside the caller's organisation."""
    parts = _labels(namespace)
    if not parts and not allow_empty:
        raise InvalidInput("namespace is required, e.g. memories/user/<user id>")
    # only admins look into other users' memories
    if user.role != "admin" and user.id not in parts:
        raise Forbidden("you can only inspect your own memories")
    return _root(user) + parts


def _memory(r: Runner) -> MemoryAbility:
    return require(r.adapter, "memory_store", MemoryAbility)


async def _refuse_held(session: AsyncSession, memory: MemoryAbility, org_id: str, prefix: tuple[str, ...]) -> None:
    """Deleting memories a legal hold keeps is refused (409 `legal-hold`), as erasing a held member or end user is:
    an organisation-wide hold keeps every memory, a member or end user hold the namespaces that name them. Erasing a
    prefix touches every namespace under it, so each is checked."""
    held = await legal_holds.held(session, org_id)
    what = "these memories cannot be deleted"
    held.refuse_org(what)
    if not (held.users or held.end_users):
        return
    for ns in [prefix, *[tuple(n) for n in await memory.memory_namespaces(prefix, limit=NAMESPACES)]]:
        held.refuse(what, held.covering_namespace(ns))


@router.get("/namespaces", response_model=list[NamespaceOut])
async def namespaces(
    prefix: str = "",
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(200),
) -> list[NamespaceOut]:
    if user.role == "admin":
        found = await _memory(r).memory_namespaces(_parse(prefix, user, allow_empty=True), limit=pages.reach)
    else:  # everyone else sees only the namespaces that are theirs
        parts = _labels(prefix)
        found = await _memory(r).memory_namespaces(_root(user) + parts, limit=10_000)
        found = sorted(ns for ns in found if user.id in ns[len(_root(user)) :])
    own = [ns[len(_root(user)) :] for ns in sorted(pages.offset(found))]
    return [NamespaceOut(namespace="/".join(ns), parts=list(ns)) for ns in own]


@router.get("/items", response_model=list[MemoryItem])
async def items(
    namespace: str,
    q: str | None = None,
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(50),
) -> list[MemoryItem]:
    found = await _memory(r).memory_items(_parse(namespace, user), q or None, pages.reach)
    return [MemoryItem(**{**i, "namespace": i["namespace"][len(_root(user)) :]}) for i in pages.offset(found)]


@router.delete("/items", status_code=204)
async def delete_item(
    namespace: str,
    key: str,
    request: Request,
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Delete one memory. Refused (409 `legal-hold`) while a legal hold keeps its namespace."""
    ns = _parse(namespace, user)
    held = await legal_holds.held(session, user.org_id)
    held.refuse("this memory cannot be deleted", held.covering_namespace(ns))
    await _memory(r).memory_delete(ns, key)
    note(request, target=f"namespace={namespace}", key=key)
    return Response(status_code=204)


@router.delete("/namespaces")
async def erase(
    namespace: str,
    request: Request,
    r: Runner = Depends(runner),
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Delete every memory under a namespace prefix (e.g. all of one user's memories). Refused (409 `legal-hold`)
    while a legal hold keeps any namespace under it: the whole organisation, or a member or end user it names."""
    prefix = _parse(namespace, user)
    await _refuse_held(session, _memory(r), user.org_id, prefix)
    deleted = await _memory(r).memory_erase(prefix)
    note(request, target=f"namespace={namespace}", deleted=deleted)
    return {"deleted": deleted}
