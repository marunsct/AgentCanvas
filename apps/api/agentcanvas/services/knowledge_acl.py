"""Permission mirroring for knowledge sources (COMP-8): a run finds only the synced documents the person it acts for
may open in the app they came from.

A source that mirrors permissions (`knowledge_source.mirror_permissions`) reads, at every sync, who may read each file
there (the connector's `knowledge.permissions`), and keeps it on the file's document as a list of principals
(`knowledge_document.acl`; the vocabulary is in `knowledge_search.py`). A search then reads for a set of principals:

- a run a person started (or a person trying a search on the knowledge base's page): `anyone`, `user:<their verified
  address>`, `domain:<its domain>`, and `group:<id>` / `group:<name>` for each group the identity provider gives
  them over SCIM in the run's organisation (`scim_group`);
- a run no person started (a schedule, a webhook, a deployment's end user): `anyone` and `service`. A source's
  `service_access` decides what that finds: `everyone` (the default) adds nothing, so such runs find only files
  everyone may read; `all` adds `service` to each of its documents, so they find them all.

The lists are as fresh as the source's last sync: a permission taken away in the app reaches searches with the next
sync (every `every_hours` hours, or Sync now). A file whose permissions cannot be read is hidden until a sync reads
them (fail closed).
"""

from __future__ import annotations

import re
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import knowledge_search as ks
from agentcanvas.db.models import AppUser, ScimGroup, ScimGroupMember

ServiceAccess = Literal["everyone", "all"]
SERVICE_ACCESS: tuple[str, ...] = ("everyone", "all")
MAX_PRINCIPALS = 500  # per document: more are dropped (fewer readers, never more)
MAX_GROUPS = 1000  # a person's groups considered
_KINDS = ("user", "group", "domain")
_VALUE = re.compile(r"^[^\x00-\x1f\x7f]{1,320}$")


def principal(kind: str, value: Any) -> str | None:
    """`<kind>:<value>` in normal form (lower case, no spaces), or None for a value that cannot name anyone."""
    if kind not in _KINDS or not isinstance(value, str):
        return None
    v = value.strip().lower()
    if kind == "domain":
        v = v.lstrip("@")
    if not _VALUE.match(v) or (kind != "group" and (" " in v or (kind == "user") != ("@" in v))):
        return None  # a group's name may have spaces; an address or a domain has none
    return f"{kind}:{v}"


def normalise(found: Any) -> list[str]:
    """What a connector's permissions answer lists (`principals_path`), as a document's access list: known principals
    only, in normal form, sorted, at most `MAX_PRINCIPALS`. Anything else is dropped: a list that names no one hides
    the document from everyone (but `service`, where the source allows it)."""
    out: set[str] = set()
    for p in found if isinstance(found, list) else []:
        if not isinstance(p, str):
            continue
        if p.strip().lower() == ks.ANYONE:
            out.add(ks.ANYONE)
            continue
        kind, _, value = p.partition(":")
        if (norm := principal(kind.strip().lower(), value)) is not None:
            out.add(norm)
    return sorted(out)[:MAX_PRINCIPALS]


def with_service(acl: list[str], service_access: str) -> list[str]:
    """The list a document keeps: what the app said, with `service` when its source lets runs no person started read
    everything it holds."""
    kept = [p for p in acl if p != ks.SERVICE]
    return sorted([*kept, ks.SERVICE]) if service_access == "all" else kept


async def principals(session: AsyncSession, org_id: str | None, user_id: str | None) -> frozenset[str]:
    """Who a search reads for: the person's principals, or those of a run no person started (`user_id` None)."""
    if not user_id:
        return ks.UNATTENDED
    found: set[str] = {ks.ANYONE}
    email = await session.scalar(select(AppUser.email).where(AppUser.id == user_id))
    if email and (user := principal("user", email)) is not None:  # app_user.email is only ever a verified address
        found.add(user)
        if (domain := principal("domain", email.rsplit("@", 1)[-1])) is not None:
            found.add(domain)
    if org_id:
        rows = await session.execute(
            select(ScimGroup.display_name, ScimGroup.external_id)
            .join(ScimGroupMember, ScimGroupMember.group_id == ScimGroup.id)
            .where(ScimGroupMember.user_id == user_id, ScimGroup.org_id == org_id)
            .limit(MAX_GROUPS)
        )
        for name, external in rows.all():
            for value in (name, external):
                if (group := principal("group", value)) is not None:
                    found.add(group)
    return frozenset(found)


def key(reader: frozenset[str] | None) -> str:
    """A reader as a cache key's part: the same principals, the same key."""
    return "*" if reader is None else "\n".join(sorted(reader))
