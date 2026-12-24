"""Row-level security on AgentCanvas's own tables (TS26, Matura contract §4 rule 4; doc 18 T5; SEC-1).

On Postgres every organisation-owned table has the policy `agentcanvas_tenant` (migration `a3c7e9b1d5f2`): a row is
visible, and may be written, only when it belongs to the organisation named by the setting `matura.tenant_id`. Tables
with an `org_id` compare it directly; the others reach it through their parent (a workflow through its project, a
run through its thread, and so on), so a child row can never be read or written in another organisation either.

Two settings decide what a connection sees:

| `agentcanvas.all_tenants` | `matura.tenant_id` | rows visible                                                   |
|---------------------------|--------------------|----------------------------------------------------------------|
| `on`                      | (any)              | every organisation's: background work, named cross-org reads   |
| not `on`                  | an organisation id | that organisation's only                                       |
| not `on`                  | unset or empty     | none (fails closed)                                            |

The API's own connections start with `agentcanvas.all_tenants=on` (a startup option, see `Database`, and the API
role's own default, see `app_role`, which survives a pooler that drops startup options), so the background jobs
named in `BACKGROUND_JOBS` see every organisation. Every request narrows its database session to one organisation
for every transaction (`scope`) as soon as its caller is known, in every sign-in mode: a person signed in through
`oidc` or `matura`, the `dev` administrator, a personal API token, the SCIM token, a deployment key, a share link
and a signed webhook. Every other session opened while serving it, or by work it started (`TenantSession`), is
narrowed too, so a query that forgets its `org_id` filter still returns nothing of another tenant. A read that must
cross organisations while serving a request names itself with `all_tenants(session, why)`.

The setting keeps the name `matura.tenant_id` (the Matura contract's) whatever the sign-in mode.

Postgres superusers and roles with `BYPASSRLS` skip every policy: connect the API as an ordinary role (the
migration forces the policies on the tables' owner too; `python -m agentcanvas.doctor` warns about such a role).
SQLite has no row-level security; there the API's own filters are the only isolation, as before.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from agentcanvas.db import held

POLICY = "agentcanvas_tenant"
ALL_TENANTS = "agentcanvas.all_tenants"
TENANT = "matura.tenant_id"

# table -> (column, parent table); parent None: the column is the organisation id itself
TENANT_TABLES: dict[str, tuple[str, str | None]] = {
    "project": ("org_id", None),
    "org_policy": ("org_id", None),
    "org_data_key": ("org_id", None),
    "audit_log": ("org_id", None),
    "audit_outbox": ("org_id", None),
    "audit_anchor": ("org_id", None),
    "audit_checkpoint": ("org_id", None),
    "answer_cache": ("project_id", "project"),
    "model_spend": ("project_id", "project"),
    "project_member": ("project_id", "project"),
    "personal_token": ("org_id", None),
    "service_account": ("org_id", None),
    "spend_cap_alert": ("org_id", None),
    "scim_group": ("org_id", None),
    "org_notifier": ("org_id", None),
    "approval_notice": ("org_id", None),
    "digest_notice": ("org_id", None),
    "oauth_connection": ("org_id", None),
    "oauth_connection_project": ("connection_id", "oauth_connection"),
    "oauth_flow": ("org_id", None),
    "oauth_client": ("org_id", None),
    "org_connector": ("org_id", None),
    "gallery_item": ("org_id", None),
    "library_version": ("org_id", None),
    "org_role": ("org_id", None),
    "run_hold": ("org_id", None),
    "legal_hold": ("org_id", None),
    "guard_connection": ("org_id", None),
    "org_guard": ("org_id", None),
    "guard_event": ("org_id", None),
    "org_model": ("org_id", None),
    "model_stat": ("org_id", None),
    "ai_incident": ("org_id", None),
    "idempotency_key": ("org_id", None),
    "workflow": ("project_id", "project"),
    "secret": ("project_id", "project"),
    "connection": ("project_id", "project"),
    "data_table": ("project_id", "project"),
    "project_variable": ("project_id", "project"),
    "prompt": ("project_id", "project"),
    "prompt_version": ("prompt_id", "prompt"),
    "data_row": ("table_id", "data_table"),
    "knowledge_base": ("project_id", "project"),
    "event_log": ("project_id", "project"),
    "event_dedup": ("project_id", "project"),
    "stored_file": ("project_id", "project"),
    "workflow_version": ("workflow_id", "workflow"),
    "test_case": ("workflow_id", "workflow"),
    "deployment": ("workflow_id", "workflow"),
    "thread": ("workflow_id", "workflow"),
    "dataset": ("workflow_id", "workflow"),
    "evaluator": ("workflow_id", "workflow"),
    "experiment": ("workflow_id", "workflow"),
    "release_gate": ("workflow_id", "workflow"),
    "run_score": ("workflow_id", "workflow"),
    "eval_alert": ("workflow_id", "workflow"),
    "red_team_schedule": ("workflow_id", "workflow"),
    "cost_alert": ("workflow_id", "workflow"),
    "annotation_queue": ("workflow_id", "workflow"),
    "trigger": ("workflow_id", "workflow"),
    "copilot_conversation": ("workflow_id", "workflow"),
    "git_link": ("workflow_id", "workflow"),
    "dataset_version": ("dataset_id", "dataset"),
    "experiment_result": ("experiment_id", "experiment"),
    "knowledge_document": ("kb_id", "knowledge_base"),
    "knowledge_chunk": ("kb_id", "knowledge_base"),
    "knowledge_source": ("kb_id", "knowledge_base"),
    "knowledge_miss": ("kb_id", "knowledge_base"),
    "deployment_share": ("deployment_id", "deployment"),
    "deployment_app": ("deployment_id", "deployment"),
    "batch_run": ("deployment_id", "deployment"),
    "batch_item": ("batch_id", "batch_run"),
    "deployment_key": ("deployment_id", "deployment"),
    "share_thread": ("deployment_id", "deployment"),
    "online_evaluator": ("deployment_id", "deployment"),
    "online_job": ("deployment_id", "deployment"),
    "deployment_rollout": ("deployment_id", "deployment"),
    "run": ("thread_id", "thread"),
    "run_callback": ("run_id", "run"),
    "run_summary_link": ("run_id", "run"),
    "run_event": ("run_id", "run"),
    "run_search": ("workflow_id", "workflow"),
    "run_digest": ("project_id", "project"),
    "spend_archive": ("workflow_id", "workflow"),
    "presence": ("workflow_id", "workflow"),
    "interrupt_task": ("thread_id", "thread"),
    "a2a_reply": ("thread_id", "thread"),
    "annotation_item": ("queue_id", "annotation_queue"),
    "annotation": ("item_id", "annotation_item"),
    "scim_group_member": ("group_id", "scim_group"),
    "org_export": ("org_id", None),
    "org_export_part": ("export_id", "org_export"),
    "environment_rule": ("org_id", None),
    "release_request": ("workflow_id", "workflow"),
    "deployment_release": ("deployment_id", "deployment"),
    "run_notify_rule": ("workflow_id", "workflow"),
    "run_notice": ("org_id", None),
    "event_subscription": ("org_id", None),
    "event_delivery": ("org_id", None),
    "channel_binding": ("deployment_id", "deployment"),
    "channel_thread": ("binding_id", "channel_binding"),
    "channel_reply": ("org_id", None),
}
# tables without a policy, and why
EXEMPT: dict[str, str] = {
    "organization": "the organisation list itself; the organisation picker reads every one the user belongs to",
    "app_user": "people, shared between organisations",
    "auth_session": "a person's web sign-ins (cookie sessions), read before the request's organisation is known",
    "membership": "who belongs where; sign-in reads all of a user's memberships",
    "rate_window": "request counters keyed by deployment or webhook, holding no organisation data",
    "saml_replay": "hashes of SAML assertions and workload identity tokens already used, read before the organisation is",
    "content_seal_progress": "how far the operator's run content backfill got, per table: primary keys, no content",
}
# work that is no request's and keeps seeing every organisation (its connections stay in all-tenants mode): each
# finds what is due in any organisation, then acts on one row at a time
BACKGROUND_JOBS: dict[str, str] = {
    "cron": "services/triggers.py CronScheduler: schedules and red-team schedules that are due, in every organisation",
    "timers": "services/timers.py TimerJob: Wait steps whose time came or whose event arrived",
    "handover": "services/redeploy.py HandoverJob: runs left by a server that stopped, and redeploys",
    "experiments": "services/experiments.py ExperimentJob: experiments left by a server that stopped",
    "batch_runs": "services/batch_runs.py BatchJob: the rows of bulk runs still to start, in every organisation",
    "retention": "services/retention.py RetentionJob: what each organisation's retention period has expired",
    "offboarding": "services/offboarding.py OffboardingJob: organisations whose deletion is due, and old exports",
    "notifier": "services/notifier.py NotifierJob: approval and digest notices still to send",
    "digests": "services/digest.py DigestJob: each project's weekly run digest",
    "crawl": "services/knowledge.py crawl job: knowledge sources due for a refresh",
    "knowledge_sync": "services/knowledge_sync.py SyncJob: Google Drive folders and S3 buckets due for a sync",
    "callbacks": "services/callbacks.py: run callbacks still to deliver",
    "channel_replies": "services/channels.py SlackReplies: answers and approvals still to post to Slack or Teams",
    "online": "services/online.py: online evaluation metrics of every deployment, and the runs waiting to be scored",
    "incidents": "services/incidents.py IncidentJob: guard spikes of high-risk systems, drafted as AI incidents",
    "rollout": "services/rollout.py RolloutJob: staged rollouts of every deployment, compared and moved on or back",
    "run_events": "runtime/event_stream.py EventStream: writes runs' events, deletes those of runs ended a while ago",
    "secrets": "services/secrets.py: each project's secrets, kept in step across servers",
    "audit_forward": "services/audit_sink.py AuditForwarder: the audit outbox, to its destinations",
    "audit_checkpoint": "services/audit_checkpoint.py CheckpointJob: each organisation's chain head, to the bucket",
    "read_audit": "services/read_audit.py ReadAudit: reads and refused sign-ins noted by requests, written in batches",
    "matura_feed": "services/matura.py MaturaFeed: Matura's change feed (organisations, members, workspaces)",
    "startup": "api/main.py lifespan: migrations, seed data, paused runs and A2A replies kept across restarts",
}


def policy_condition(table: str) -> str:
    column, parent = TENANT_TABLES[table]
    if parent is None:
        own = f"{column} = current_setting('{TENANT}', true)"
    else:  # the parent's own policy applies inside the subquery, so the check follows the chain up to the project
        own = f'EXISTS (SELECT 1 FROM {parent} p WHERE p.id = "{table}".{column})'
    return f"current_setting('{ALL_TENANTS}', true) = 'on' OR {own}"


def connect_options(url: str, connect_args: dict[str, Any] | None = None) -> dict[str, Any]:
    """Connection arguments that start every API connection in all-tenants mode (Postgres only)."""
    args = dict(connect_args or {})
    if url.startswith("postgresql"):
        args["options"] = (args.get("options", "") + f" -c {ALL_TENANTS}=on").strip()
    return args


REQUEST_ORG: ContextVar[str | None] = ContextVar("agentcanvas_request_org", default=None)
TENANT_ORG = "tenant_org"  # session.info: the organisation the session is narrowed to (`scope`)
WIDENED = "all_tenants"  # session.info: inside `all_tenants`, how deep
_NARROW = text("SELECT set_config(:tenant, :org, true), set_config(:all_tenants, 'off', true)").bindparams(
    tenant=TENANT, all_tenants=ALL_TENANTS
)
_WIDEN = text("SELECT set_config(:all_tenants, 'on', true)").bindparams(all_tenants=ALL_TENANTS)


class TenantSession(Session):
    """The API's sessions. One opened while a request is being served (or by work it started) is narrowed to the
    request's organisation like the request's own session, not left in all-tenants mode."""


held.track(TenantSession)  # which of them hold a connection (`Runner.start` gives them back first)


@event.listens_for(TenantSession, "after_begin")
def _narrow_request_sessions(session: Session, _transaction: Any, connection: Any) -> None:
    if connection.dialect.name != "postgresql" or session.info.get(WIDENED):
        return
    org = session.info.get(TENANT_ORG) or REQUEST_ORG.get()  # its own organisation first (`scope`)
    if org is not None:
        connection.execute(_NARROW, {"org": org})


def _postgres(session: AsyncSession) -> bool:
    return session.bind is not None and session.bind.dialect.name == "postgresql"


async def scope(session: AsyncSession, org_id: str) -> None:
    """Limit `session` to one organisation: now, if a transaction is open, and at the start of every later one.
    Every other session opened by this task, and by tasks it starts, is limited to it too (`TenantSession`).

    `set_config(..., true)` lasts until the transaction ends, so a pooled connection goes back to all-tenants mode
    on its own. Outside Postgres only the organisation whose key encrypts run content is set (`db/sealed.py`).
    """
    from agentcanvas.db.sealed import CONTENT_ORG
    from agentcanvas.security import run_content

    CONTENT_ORG.set(org_id)  # run content written while serving it is the organisation's (SEC-8)
    await run_content.ready(org_id, quiet=True)
    if not _postgres(session):
        return
    REQUEST_ORG.set(org_id)  # other sessions this request opens are narrowed too (TenantSession)
    if not isinstance(session.sync_session, TenantSession) and TENANT_ORG not in session.info:
        event.listen(session.sync_session, "after_begin", _narrow_request_sessions)  # a session made elsewhere
    session.info[TENANT_ORG] = org_id
    if session.in_transaction() and not session.info.get(WIDENED):
        await session.execute(_NARROW, {"org": org_id})


def scoped_to(session: AsyncSession) -> str | None:
    """The organisation `session` is narrowed to, if any."""
    return session.info.get(TENANT_ORG)


@asynccontextmanager
async def all_tenants(session: AsyncSession, why: str) -> AsyncIterator[None]:
    """A read that must see more than the request's organisation, named: inside the block `session`, and every
    session this task opens, see every organisation; afterwards the request's own narrowing is back.

    Use it only for a read that has its own check of who may see what it finds (a person's memberships in other
    organisations, say), and say why in `why`, as `BACKGROUND_JOBS` does for work that is no request's.
    """
    del why  # documentation at the call site; searchable with `all_tenants(`
    request_org = REQUEST_ORG.set(None)
    depth = session.info.get(WIDENED, 0)
    session.info[WIDENED] = depth + 1
    try:
        if _postgres(session) and session.in_transaction() and depth == 0:
            await session.execute(_WIDEN)
        yield
    finally:
        REQUEST_ORG.reset(request_org)
        if depth:
            session.info[WIDENED] = depth
        else:
            session.info.pop(WIDENED, None)
    # after a failure the transaction is rolled back, and the next one is narrowed when it begins
    org = session.info.get(TENANT_ORG)
    if not depth and org is not None and _postgres(session) and session.in_transaction():
        await session.execute(_NARROW, {"org": org})


async def sees_no_rows(engine: Any) -> bool:
    """True when the API's connections would find every table empty: an ordinary role whose connections do not start
    in all-tenants mode, as when a pooler (PgBouncer) drops the startup option and the role has no default of its
    own. Always False outside Postgres."""
    if engine.dialect.name != "postgresql":
        return False
    async with engine.connect() as conn:
        found = await conn.execute(
            text(
                f"SELECT current_setting('{ALL_TENANTS}', true) IS DISTINCT FROM 'on'"
                " AND NOT (rolsuper OR rolbypassrls) FROM pg_roles WHERE rolname = current_user"
            )
        )
        return bool(found.scalar())


async def bypasses_policies(engine: Any) -> bool:
    """True when the API's database role skips row-level security (a superuser or a role with BYPASSRLS), as the
    official Postgres image's POSTGRES_USER does. Always False outside Postgres."""
    if engine.dialect.name != "postgresql":
        return False
    async with engine.connect() as conn:
        found = await conn.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"))
        return bool(found.scalar())


_TABLES = text(
    "SELECT c.relname, pg_has_role(current_user, c.relowner, 'MEMBER') AS owned, c.relrowsecurity AS protected"
    " FROM pg_class c WHERE c.relnamespace = to_regnamespace(current_schema()) AND c.relkind IN ('r', 'p')"
    " AND c.relname = ANY(:tables) ORDER BY c.relname"
)


async def _tenant_tables(engine: Any) -> list[Any]:
    """The organisation-owned tables of the database, with what `_TABLES` says of each. [] outside Postgres."""
    if engine.dialect.name != "postgresql":
        return []
    async with engine.connect() as conn:
        return list((await conn.execute(_TABLES, {"tables": sorted(TENANT_TABLES)})).all())


async def owned_tables(engine: Any) -> list[str]:
    """The organisation-owned tables the API's database role owns, itself or as a member of the role that does: an
    owner is held by the policies (they are forced), but it may drop them or switch them off."""
    return [t.relname for t in await _tenant_tables(engine) if t.owned]


async def unprotected_tables(engine: Any) -> list[str]:
    """The organisation-owned tables whose row-level security is switched off."""
    return [t.relname for t in await _tenant_tables(engine) if not t.protected]
