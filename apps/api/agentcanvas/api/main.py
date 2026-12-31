"""AgentCanvas API application factory.

uvicorn agentcanvas.api.main:app --reload          # real models
uvicorn agentcanvas.dev.fake_server:app --reload   # scripted fake models (no keys)
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import os
import re
import sys
import time
from contextlib import asynccontextmanager
from typing import Any, cast

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from structlog.contextvars import bind_contextvars, clear_contextvars

from agentcanvas import connectors, observability, version
from agentcanvas.adapters import get_adapter, installed_adapters, model_service
from agentcanvas.adapters.langchain import interop
from agentcanvas.adapters.langchain.answer_cache import DatabaseAnswerCache
from agentcanvas.adapters.langchain.persistence import MemoryEmbedding
from agentcanvas.adapters.spi import MemoryAbility, require
from agentcanvas.api import idempotency
from agentcanvas.api.audit import log_refusal
from agentcanvas.api.audit import record as audit_record
from agentcanvas.api.conventions import ConventionHeaders, conventions_openapi
from agentcanvas.api.deps import release_sessions
from agentcanvas.api.limits import BodyLimit, RefuseClients
from agentcanvas.api.problems import (
    install_problem_handlers,
    no_connection,
    problem_responses,
    unexpected_error,
    whole_text,
)
from agentcanvas.api.ready import ReadyChecks
from agentcanvas.api.scim import router as scim_router
from agentcanvas.api.shutdown import WindDown
from agentcanvas.api.v1 import router as v1_router
from agentcanvas.api.v1 import runs as runs_module
from agentcanvas.api.v1.protocols import well_known as well_known_router
from agentcanvas.connectors.named import ConnectionGate
from agentcanvas.db.repositories import DEV_ORG, retire_dev_user, seed_dev
from agentcanvas.db.rls import bypasses_policies, sees_no_rows
from agentcanvas.db.session import Database
from agentcanvas.ids import new_id
from agentcanvas.log import configure_logging, get_logger, redact_path
from agentcanvas.registry import default_registry
from agentcanvas.runtime import masking, nesting
from agentcanvas.runtime import paused as paused_runs
from agentcanvas.runtime.admission import Admission
from agentcanvas.runtime.event_stream import EventStream
from agentcanvas.runtime.paused import DatabasePaused, DatabaseReplies, MemoryPaused
from agentcanvas.runtime.runner import Runner, StartCheck
from agentcanvas.security import profile, run_content
from agentcanvas.security.auth import check_auth_settings
from agentcanvas.security.kms import Keyring
from agentcanvas.services import (
    audit_checkpoint,
    audit_sink,
    dispatch,
    knowledge_rerank,
    oauth,
    prompts,
    read_audit,
    routing,
    run_hold,
    secret_refs,
)
from agentcanvas.services import projects as projects_module
from agentcanvas.services.actions import ActionService
from agentcanvas.services.app_triggers import PollScheduler
from agentcanvas.services.batch_runs import BatchJob
from agentcanvas.services.callbacks import CallbackJob
from agentcanvas.services.channels import SlackReplies
from agentcanvas.services.digest import DigestJob
from agentcanvas.services.events import EventService
from agentcanvas.services.experiments import ExperimentJob
from agentcanvas.services.files import FileStore
from agentcanvas.services.incidents import IncidentJob
from agentcanvas.services.knowledge import CrawlJob, Searcher, knowledge_embedder
from agentcanvas.services.knowledge_sync import SyncJob
from agentcanvas.services.mail_in import MailPoller
from agentcanvas.services.matura import MaturaFeed
from agentcanvas.services.model_stats import ModelStats
from agentcanvas.services.notifier import NotifierJob
from agentcanvas.services.offboarding import OffboardingJob
from agentcanvas.services.online import OnlineScorer
from agentcanvas.services.org_guards import OrgGuards
from agentcanvas.services.org_models import OrgModels
from agentcanvas.services.org_settings import OrgSettingsCache
from agentcanvas.services.outbound import EventWebhookJob
from agentcanvas.services.policy_gate import PolicyGate
from agentcanvas.services.presence import PresenceHub
from agentcanvas.services.projects import ProjectRegistry
from agentcanvas.services.ratelimit import RateLimiter
from agentcanvas.services.red_teaming import RedTeamScheduler
from agentcanvas.services.redeploy import HandoverJob
from agentcanvas.services.releases import ReleaseAnnouncer
from agentcanvas.services.retention import RetentionJob
from agentcanvas.services.rollout import RolloutJob
from agentcanvas.services.run_gate import RunGate
from agentcanvas.services.run_hold import RunHolds
from agentcanvas.services.run_notify import RunNotifyJob
from agentcanvas.services.run_search import RunSearchService
from agentcanvas.services.secrets import SecretCache
from agentcanvas.services.spend_caps import SpendCaps
from agentcanvas.services.timers import TimerJob
from agentcanvas.services.trace_export import Exporter, TraceExportHook
from agentcanvas.services.triggers import CronScheduler
from agentcanvas.services.version_code import VersionCode
from agentcanvas.settings import Settings, get_settings, setting_warnings
from agentcanvas.storage import blob
from agentcanvas.workspace import remote

log = get_logger(__name__)


def sandbox_hint(settings: Settings) -> str | None:
    """A warning for a staging or production server whose workspace code is not isolated from the API."""
    if settings.env in ("staging", "prod") and settings.script_execution in ("inprocess", "subprocess"):
        return (
            "workspace code runs as the API's user and can read its files; set AGENTCANVAS_SCRIPT_EXECUTION=remote "
            "(the sandbox service), docker or langsmith when people you do not trust can edit workspaces"
        )
    return None


def kms_hint(settings: Settings) -> str | None:
    """A warning for a staging or production server whose secrets master key is derived from its secret key."""
    if settings.env in ("staging", "prod") and not settings.kms_key:
        return (
            "AGENTCANVAS_KMS_KEY is empty, so the master key of project secrets is derived from "
            "AGENTCANVAS_SECRET_KEY: "
            "changing that key makes every secret unreadable unless the old one is kept in "
            "AGENTCANVAS_KMS_PREVIOUS_KEYS. Set AGENTCANVAS_KMS_KEY (file:, aws: or gcp:); see the deployment guide"
        )
    return None


# dependencies /readyz reports as `degraded`, not unready: only one part of the app needs them
DEGRADED_ONLY = ("sandbox", "blobs", "replica")
# the plans' work-item ids ("(S17)", "(M7-T3)", "(FR-X-13)", the hardening and enterprise plans' "(G-13)", "(SEC-4)")
# keep the code traceable; the API's readers do not need them
_REF = r"(?:S\d+|M\d+-T\d+|T\d+|FR-[A-Z]+-\d+|SP-\d+|TS\d+|[EFGNO]-\d+|(?:AIQ|COMP|DEV|FIX|HELP|OPS|SEC)-\d+)"
_REFS = re.compile(rf"\s*\({_REF}(?:[ ,;/]+{_REF})*\)")


def plain_openapi(app: FastAPI) -> dict[str, Any]:
    """The OpenAPI document with the planning ids taken out of its descriptions (cached like FastAPI's own)."""
    if app.openapi_schema is None:
        from fastapi.openapi.utils import get_openapi

        doc = get_openapi(title=app.title, version=app.version, routes=app.routes)

        def clean(node: object) -> object:
            if isinstance(node, dict):
                return {k: _REFS.sub("", v) if k in ("description", "summary") and isinstance(v, str) else clean(v)
                        for k, v in node.items()}  # fmt: skip
            if isinstance(node, list):
                return [clean(v) for v in node]
            return node

        app.openapi_schema = conventions_openapi(problem_responses(cast("dict[str, Any]", clean(doc))))
    return app.openapi_schema


# what a browser's script may read of an answer (CORS): the API's conventions (api/conventions.py) travel in these
EXPOSED_HEADERS = [
    "ETag", "Location", "x-request-id", "Link", "X-Next-Cursor", "Retry-After", "RateLimit-Limit",
    "RateLimit-Remaining", "RateLimit-Reset", "Idempotency-Replayed", "Deprecation", "Sunset",
]  # fmt: skip


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(json=settings.log_json, level=logging.getLevelNamesMapping()[settings.log_level.upper()])
    for event, hint in setting_warnings(settings, os.environ):  # a misspelt name, SMTP without a sender
        log.warning(event, hint=hint)
    profile.check(settings)  # AGENTCANVAS_PROFILE=enterprise: every setting that is not strict, at once
    check_auth_settings(settings)
    default_registry()  # a malformed AGENTCANVAS_MODEL_PRICES stops the start, not the first run that needs a price

    def _not_dumpable() -> None:
        """Linux: /proc/<this pid>/environ, mem and maps become readable by root only, and ptrace is refused, so a
        workspace script in a `subprocess` sandbox (same user) cannot read the database URL or keys from them."""
        if sys.platform != "linux":
            return
        try:
            import ctypes

            pr_set_dumpable = 4
            ctypes.CDLL(None, use_errno=True).prctl(pr_set_dumpable, 0, 0, 0, 0)
        except (OSError, AttributeError):
            log.warning("sandbox.dumpable_not_cleared")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(
            settings.database_url, settings.db_pool_size, settings.db_max_overflow, settings.database_read_url or None
        )
        if settings.auto_migrate:
            await db.migrate()
        else:
            await db.check_migrated()  # migrated by someone else: refuse a database they have not reached yet
        if await sees_no_rows(db.engine):  # otherwise every page is empty and cron, hand-over and retention idle
            raise RuntimeError(
                "the API's database connections do not start with agentcanvas.all_tenants=on, so row-level security "
                "hides every row: a connection pooler dropped the startup option. Run `python -m "
                "agentcanvas.db.app_role` as the owner (it gives the API's role that default), or connect directly"
            )
        await profile.check_database(settings, db.engine)  # enterprise: a role held by row-level security
        # where the database role must not skip row-level security, a server whose role does refuses to start
        rls_required = profile.enforced(settings) or (
            settings.auth_mode == "matura" and settings.env in ("staging", "prod")
        )
        if db.replica is not None:
            db.replica.refuses_bypass = rls_required
            await db.replica.check()  # one that does not answer does not stop the start: its reads go to the database
            if db.replica.hides_rows:
                raise RuntimeError(
                    "the connections of AGENTCANVAS_DATABASE_READ_URL do not start with agentcanvas.all_tenants=on, so "
                    "row-level security hides every row there and the lists would be empty: a pooler dropped the "
                    "startup option. Use the role of DATABASE_URL, or connect to the replica directly"
                )
            db.replica.start()  # `db.dispose` stops it
        if settings.seed_dev_data:
            async with db.sessionmaker() as s:
                await seed_dev(s)
        if settings.auth_mode in ("oidc", "matura", "saml"):
            async with db.sessionmaker() as s:
                await retire_dev_user(s)
        if await bypasses_policies(db.engine) or (db.replica is not None and db.replica.bypasses):
            # row-level security keeps organisations apart in every sign-in mode (db/rls.py); a superuser or BYPASSRLS
            # role skips it. A production server in Matura mode (its contract makes it the tenant boundary) and one
            # in the enterprise profile refuse to start with such a role
            hint = "connect the API as an ordinary role (NOSUPERUSER NOBYPASSRLS); keep the owner for migrations"
            if rls_required:
                raise RuntimeError(f"the database role bypasses row-level security: {hint}")
            log.warning("rls.bypassed", hint=hint)
        if profile.enforced(settings):
            log.info("profile.enforced", profile=settings.profile)
            if orgs := await profile.longer_retentions(settings, db):
                log.warning(
                    "profile.longer_retention", org_ids=orgs, days=settings.retention_days,
                    shortened=settings.retention_shorten_confirmed, hint=profile.longer_text(settings, orgs),
                )  # fmt: skip
        app.state.db = db
        # where attached files and export archives keep their bytes (OPS-5a); None: in the database
        app.state.blobs = blob.from_settings(settings)
        blob.install(app.state.blobs)
        # OPS-5b: with AGENTCANVAS_WORKSPACE_STORAGE=object each server's workspaces folder is a copy of the bundles
        # the blob store keeps, so no volume needs to be shared
        if settings.workspace_storage == "object":
            if app.state.blobs is None:
                raise RuntimeError(
                    "AGENTCANVAS_WORKSPACE_STORAGE=object keeps workspaces in the blob store: set "
                    "AGENTCANVAS_BLOB_STORE to s3 (or fs, a folder every server shares)"
                )
            ttl = 0.0 if settings.env == "test" else remote.HEAD_TTL_S
            remote.install(remote.WorkspaceSync(db, app.state.blobs, settings.workspaces_dir, ttl))
        paused_runs.install(DatabasePaused(db))  # paused runs of every replica, kept across restarts
        interop.install_replies(DatabaseReplies(db))  # and what remote A2A agents answered paused steps (G-9)
        if hint := sandbox_hint(settings):
            log.warning("sandbox.not_isolated", mode=settings.script_execution, hint=hint)
        if hint := kms_hint(settings):
            log.warning("kms.derived_from_secret_key", hint=hint)
        if settings.ignore_org_networks:
            log.warning(
                "networks.ignored", hint="organisations' IP allow-lists are off: unset AGENTCANVAS_IGNORE_ORG_NETWORKS"
            )
        if settings.script_execution == "subprocess":
            _not_dumpable()  # sandbox children run as this user: keep them from reading this process's memory
        observability.trace_engine(db.engine)
        adapter = get_adapter("langchain")  # the host framework: long-term memory, MCP browsing, model resolution
        others = {i: a for i, a in installed_adapters().items() if i != adapter.id}  # S20: other frameworks
        async with contextlib.AsyncExitStack() as stack:
            # the host framework's long-term memory gets a semantic index when the server names a model (F-7);
            # the adapter outlives this app, so a server without one clears the previous app's
            cast(Any, adapter).memory_embedding = (
                MemoryEmbedding(
                    settings.memory_embedding,
                    settings.memory_embedding_dims,
                    settings.memory_embedding_base_url or None,
                )
                if settings.memory_embedding
                else None
            )
            await stack.enter_async_context(adapter.persistence(settings.persistence_url or settings.database_url))
            for other in others.values():
                await stack.enter_async_context(other.persistence(settings.persistence_url or settings.database_url))
            app.state.models = model_service()
            if moved := await require(adapter, "memory_store", MemoryAbility).memory_adopt(
                DEV_ORG
            ):  # memories from before organisations (M7-T2)
                log.info("memory.adopted", org_id=DEV_ORG, items=moved)
            app.state.projects = ProjectRegistry(settings, adapter, getattr(app.state, "resources_class", None))
            projects_module.CURRENT = app.state.projects
            app.state.projects.db = db  # workspace changes lock across replicas through it (`workspace.locks`)
            app.state.keyring = Keyring.from_settings(settings)
            # SEC-8: run content encrypted with each organisation's data key (when it, or the server, asks for it)
            app.state.run_content = run_content.Policy(
                lambda: app.state.keyring, server_on=settings.encrypt_run_content, db=db
            )
            content_before = run_content.policy()  # another app in this process (tests play two servers)
            run_content.configure(app.state.run_content)
            await app.state.run_content.refresh()  # who encrypts, and every wrapped key: background work reads any
            content_stop = asyncio.Event()
            content_refresh = asyncio.create_task(run_content.refresher(content_stop), name="run_content:refresh")
            hosted = settings.edition == "hosted"
            app.state.oauth = oauth.Connections(
                app.state.keyring,
                settings.public_url or next(iter(settings.cors_origins), ""),
                public_only=hosted,
                connectors_public_only=connectors.public_only(settings),
            )  # sign-ins to app connectors (G-7); with no address for the web app, a sign-in says so when it starts
            app.state.oauth_tokens = oauth.ConnectionTokens(
                db, app.state.keyring, public_only=hosted, connectors_public_only=connectors.public_only(settings)
            )
            oauth.install(app.state.oauth_tokens)
            connectors.install(
                connectors.Runtime(
                    db, app.state.keyring, app.state.oauth_tokens, public_only=connectors.public_only(settings),
                    timeout=settings.connector_http_timeout_s, enabled=settings.connectors_enabled,
                )
            )  # fmt: skip
            nesting.install(settings.secret_key)  # runs' A2A and MCP calls name the run (one org's nested runs)
            # decrypted at startup, reloaded when another instance changed them (each project's secrets_version)
            projects_ = app.state.projects
            # SEC-7b: secrets read from a secret manager (references the server allows), kept for a TTL
            app.state.secret_refs = secret_refs.Resolver(
                settings.secret_refs, settings.secret_ref_ttl_s, public_only=hosted
            )
            app.state.secrets = SecretCache(
                db, lambda: app.state.keyring, projects_.secrets, environments=projects_.environment_secrets,
                variables=projects_.variables, on_change=projects_.values_changed, refs=app.state.secret_refs,
            )  # fmt: skip
            projects_.refused = app.state.secrets.refused
            projects_.unread_secrets = app.state.secrets.unread
            masking.provider = app.state.secrets.masked  # traces: each secret and its encoded forms (S-9)
            masking.install_langsmith()
            await app.state.secrets.sync()
            # S24: Search knowledge blocks read this server's knowledge bases
            # AIQ-07: model rerankers call the model service as AI judges do; HTTP ones go through the pinned client
            app.state.rerank_complete = knowledge_rerank.project_model(
                lambda: app.state.runner, app.state.projects.resources
            )
            app.state.projects.knowledge = Searcher(
                db, knowledge_embedder(adapter), lambda project_id: app.state.projects.secrets.get(project_id, {}),
                complete=app.state.rerank_complete, public_only=hosted,
                transport=lambda: getattr(app.state, "rerank_transport", None),
            )  # fmt: skip
            app.state.crawl = CrawlJob(
                db,
                knowledge_embedder(adapter),
                lambda project_id: app.state.projects.secrets.get(project_id, {}),
                transport=lambda: getattr(app.state, "knowledge_transport", None),
            )
            app.state.knowledge_sync = SyncJob(
                db, knowledge_embedder(adapter), lambda project_id: app.state.projects.secrets.get(project_id, {}),
                interval_s=settings.knowledge_sync_interval_s, max_bytes=int(settings.knowledge_sync_max_mb * 2**20),
                transport=lambda: getattr(app.state, "knowledge_sync_transport", None),
                public_only=settings.edition == "hosted",
            )  # fmt: skip
            app.state.projects.answer_cache = lambda project_id: DatabaseAnswerCache(db, project_id)
            app.state.projects.files = FileStore(db)  # G-5: file fields are read from the project's files
            runner = Runner(
                db,
                adapter,
                lambda thread_id, wf: _resources(app, thread_id, wf),
                adapters=others,
                models=app.state.models,
            )
            app.state.runner = runner
            # a version's runs load the workspace files it was made with (services/version_code.py)
            runner.code = app.state.version_code = VersionCode(db, app.state.projects, app.state.projects.versions)
            for level, hint in await asyncio.to_thread(app.state.projects.versions.problems):
                (log.error if level == "error" else log.warning)("workspace.versions_place", hint=hint)
            runner.environment_resources = lambda thread_id, wf, env: _resources(app, thread_id, wf, env)
            # runs report app connector tools changed since publishing (E-4) like any security-relevant entry
            runner.router = lambda session, wf, project_id, scored: routing.route_run(
                app, session, wf, project_id, scored
            )
            runner.prompts = prompts.resolve_run  # a draft's saved prompts, as their labels point now (AIQ-10)
            runner.max_steps = settings.recursion_limit
            runner.max_file_bytes = int(settings.max_upload_mb * 1024 * 1024)
            runner.max_project_file_bytes = int(settings.max_project_files_mb * 1024 * 1024)
            runner.prepare_hooks.append(lambda wf: app.state.secrets.refresh(app.state.projects.project_of(wf.id)))
            # the workspace code a run imports is the newest on this server too (OPS-5b; nothing to do on a volume)
            runner.prepare_hooks.append(lambda wf: remote.fresh(app.state.projects.project_of(wf.id)))
            # every run, whatever started it (triggers, events, hand-over), passes the security rules first
            app.state.org_settings = OrgSettingsCache(db)
            # flow steps that act (HELP-1a): each project's connections, once-only sends, cap and audit log
            app.state.actions = ActionService(db, app.state.keyring, settings, app.state.org_settings)
            app.state.projects.actions = app.state.actions

            async def concurrent_limit(project_id: str | None) -> int:
                return (await app.state.org_settings.for_project(settings, project_id)).max_concurrent_runs

            runner.admission = Admission(
                db, concurrent_limit, stale_after_s=settings.orphan_after_s, max_wait_s=settings.max_queue_wait_s
            )
            # OPS-2a: api servers check and save the runs they start and leave them to workers (services/dispatch.py);
            # each server begins at most AGENTCANVAS_MAX_RUNS_PER_SERVER runs at once
            role = settings.run_role
            runner.dispatch = role == "api"
            runner.max_runs = runner.admission.cap = settings.max_runs_per_server
            runner.admission.move_after_s = settings.dispatch_poll_s * dispatch.MOVE_AFTER_POLLS
            runner.remote_poll_s = 0.05 if settings.env == "test" else 0.5
            # OPS-2b: any server streams any run, live, through the shared run event stream
            runner.stream = EventStream(db, keep_s=settings.run_events_keep_s)
            runner.share_events = settings.shares_run_events

            async def max_run_seconds(project_id: str | None) -> float:  # the backstop of runs with no time limit
                return (await app.state.org_settings.for_project(settings, project_id)).max_run_seconds

            runner.max_run_seconds_of = max_run_seconds
            runner.close_timeout_s = settings.run_close_timeout_s
            # what an organisation or project may spend a day and a month: new runs are refused and runs stop at a cap
            app.state.spend_caps = runner.caps = SpendCaps(db, settings, ttl=0 if settings.env == "test" else 5.0)
            app.state.spend_caps.alert_hooks.append(observability.spend_cap_alert)
            runner.prepare_hooks.append(
                RunGate(
                    settings,
                    lambda wf: app.state.projects.run_registry(app.state.projects.project_of(wf.id)),
                    lambda wf: app.state.org_settings.for_project(settings, app.state.projects.project_of(wf.id)),
                    lambda wf: app.state.projects.run_revision(app.state.projects.project_of(wf.id)),
                )
            )
            # SEC-10: new runs an admin held (the kill switch's second half), then the organisation's policies and
            # approved models and connectors (AIQ-01), checked at every run start whatever started it
            app.state.run_holds = RunHolds(db, ttl=0 if settings.env == "test" else run_hold.TTL_S)

            async def held(start: StartCheck) -> list[dict[str, Any]]:
                # a run handed over was admitted when it started (Stop all runs stops it); a trigger's that never began
                # is admitted again, as the trigger's new runs are
                if not start.handed_over or start.readmitted:
                    await app.state.run_holds.refuse(start.org_id, start.workflow.id, start.deployment_id)
                return []

            runner.start_checks.append(held)
            app.state.policy_gate = PolicyGate(
                db,
                lambda project_id: app.state.projects.run_registry(project_id),  # noqa: PLW0108 - read when called
                lambda project_id: app.state.projects.run_revision(project_id),  # noqa: PLW0108 - read when called
                ttl=0 if settings.env == "test" else 5.0,
            )
            runner.start_checks.append(app.state.policy_gate)
            # a published workflow names a service connection its project may no longer use: refused, not run without it
            runner.start_checks.append(ConnectionGate(db))
            # AIQ-06a: each run is priced with its organisation's model registry, and one that may call a model
            # without a price under a USD limit is refused when the organisation says so
            app.state.org_models = OrgModels(db, app.state.spend_caps, ttl=0 if settings.env == "test" else 5.0)
            app.state.policy_gate.models = app.state.org_models.of_org
            runner.org_models = app.state.org_models  # AI judges' models: approved, priced as the organisation says
            runner.start_checks.append(app.state.org_models)
            # AIQ-06b: each run's model calls are counted (how many, how long), for blocks that pick the fastest or
            # the best rated of their models
            app.state.model_stats = ModelStats(
                db, app.state.org_models.org_of, ttl=0 if settings.env == "test" else 300.0
            )
            runner.finish_hooks.append(app.state.model_stats.on_run_finished)
            # AIQ-02b: the organisation's guards, in the same run-start check (environments as the policy gate reads
            # them): input before the run is saved, output before its last event, tools and knowledge on the way
            app.state.org_guards = OrgGuards(
                db, app.state.keyring, environment=app.state.policy_gate.environment,
                public_only=settings.edition == "hosted", ttl=0 if settings.env == "test" else 5.0,
            )  # fmt: skip
            runner.start_checks.append(app.state.org_guards)
            runner.finish_hooks.append(app.state.org_guards.on_run_finished)

            async def keep_start_decisions(start: StartCheck) -> None:  # a dispatched run's finish hooks run elsewhere
                if (rg := start.changes.get("guards")) is not None:
                    await app.state.org_guards.keep(rg)

            runner.dispatched_hooks.append(keep_start_decisions)
            app.state.projects.guards = app.state.org_guards
            app.state.events = EventService(db, runner, app.state.projects)
            runner.after_hooks.append(app.state.events.on_run_finished)
            runner.start_hooks.append(observability.run_started)
            runner.first_event_hooks.append(observability.first_event)
            runner.admission.left_hooks.append(observability.queue_left)
            observability.RUNS_QUEUED.set_function(runner.admission.waiting)
            observability.OLDEST_RUN.set_function(runner.oldest_run_s)
            observability.RUNS_OVERDUE.set_function(runner.overdue_runs)
            observability.RUN_ROOM.set_function(lambda: -1 if (room := runner.room()) is None else room)
            runner.finish_hooks.append(observability.run_finished)
            runner.alert_hooks.append(observability.cost_alert)
            # tests check drift after every score; servers at most every few seconds per evaluator
            app.state.online = OnlineScorer(db, runner, drift_every_s=0 if settings.env == "test" else 10.0)
            runner.finish_hooks.append(app.state.online.on_run_finished)
            app.state.incidents = IncidentJob(db)  # AIQ-11: guard spikes of high-risk systems, drafted as incidents
            # AIQ-03: staged rollouts. Shadow rollouts mirror live runs onto their candidate; the controller compares
            # candidates with live and rolls them back when a rule breaks (on the servers that run runs)
            app.state.rollouts = RolloutJob(db, runner)
            runner.finish_hooks.append(app.state.rollouts.on_run_finished)
            runner.after_hooks.append(app.state.rollouts.after_run)
            # G-10: finished runs are embedded for "find conversations where …" (the project's embedding model)
            app.state.run_search = RunSearchService(
                db, knowledge_embedder(adapter), lambda project_id: app.state.projects.secrets.get(project_id, {})
            )
            runner.finish_hooks.append(app.state.run_search.on_run_finished)
            app.state.presence = PresenceHub(db)  # G-4: who has a workflow open
            app.state.trace_export = TraceExportHook(
                db, app.state.projects, Exporter(public_only=settings.edition == "hosted")
            )
            runner.finish_hooks.append(app.state.trace_export.on_run_finished)
            # E-2: deployment runs' completion callbacks, delivered by every server
            app.state.callbacks = CallbackJob(db, runner, app.state.keyring, public_only=settings.edition == "hosted")
            runner.finish_hooks.append(app.state.callbacks.on_run_finished)
            # DEV-4: the organisation's event webhooks; HELP-2: result messages and failure alerts. One lifecycle hook
            # feeds both (services/run_notify.py), and both deliver from an outbox like the callbacks
            app.state.event_webhooks = EventWebhookJob(db, app.state.keyring, public_only=settings.edition == "hosted")
            app.state.run_notify = RunNotifyJob(db, app.state.keyring, settings)
            runner.finish_hooks.append(app.state.run_notify.on_run_finished)
            # HELP-5a: a Slack conversation's answers, questions and approvals, posted from an outbox like those
            app.state.slack_replies = SlackReplies(db, app.state.keyring)
            runner.finish_hooks.append(app.state.slack_replies.on_run_finished)
            if settings.sandbox_mcp:  # a run's app connector sandboxes stop when it ends
                from agentcanvas.sandbox.mcp import SESSIONS

                SESSIONS.limit = settings.sandbox_mcp_sessions

                async def stop_connectors(h: Any, *_: Any) -> None:
                    await SESSIONS.end("run", h.run_id)

                runner.finish_hooks.append(stop_connectors)
            app.state.cron = CronScheduler(
                db,
                runner,
                app.state.keyring,
                catchup_s=settings.cron_catchup_s,
                jitter_s=0.0 if settings.env == "test" else 2.0,
            )
            app.state.cron.start_failed_hooks.append(app.state.run_notify.could_not_start)
            # HELP-4: e-mail triggers that read a mailbox (each mailbox by one replica a round)
            app.state.mail = MailPoller(db, runner, app.state.keyring, settings, settings.mail_poll_s or 60)
            # COMP-5: app triggers (a new e-mail, row, issue or deal in a connected app), each by one replica a poll
            app.state.app_triggers = PollScheduler(
                db, runner, app.state.keyring, settings.app_trigger_interval_s or 60, settings.app_trigger_max_items
            )
            app.state.app_triggers.start_failed_hooks.append(app.state.run_notify.could_not_start)
            app.state.ratelimit = RateLimiter(db)
            app.state.retention = RetentionJob(
                db, runner, settings.retention_days, settings.retention_interval_s,
                audit_days=settings.audit_retention_days, memory_days=settings.memory_retention_days, server=settings,
            )  # fmt: skip
            app.state.offboarding = OffboardingJob(
                db, runner, app.state.projects, settings.workspaces_dir, settings.offboarding_interval_s,
                export_keep_hours=settings.org_export_keep_hours,
            )  # fmt: skip

            async def handover_target(s, thread_id, version_id):
                return await runs_module.handover_target(s, settings, thread_id, version_id)

            app.state.notifier = NotifierJob(db, app.state.keyring, settings)
            # F-10: Wait steps continue when due, or when their event arrives (on the version that paused)
            app.state.timers = TimerJob(db, runner, handover_target)
            app.state.events.timers = app.state.timers
            # F-11: each project's weekly run digest, made once by whichever server claims it
            app.state.digests = DigestJob(
                db, settings.digest_interval_s, lambda project_id: app.state.projects.secrets.get(project_id, {}),
                app.state.notifier, settings,
            )  # fmt: skip
            app.state.notifier.rounds.append(app.state.digests.deliver)  # sent through the approval channels
            app.state.notifier.rounds.append(ReleaseAnnouncer(app.state.notifier))  # releases waiting for approval
            app.state.handover = HandoverJob(
                db, runner, handover_target, settings.handover_interval_s, settings.orphan_after_s
            )
            app.state.experiments = ExperimentJob(db, runner, settings.handover_interval_s, settings.orphan_after_s)
            # HELP-7: bulk runs of an app, a few rows of each at a time, counted like the app's own runs
            from agentcanvas.api.v1.batches import admit_row

            app.state.batches = BatchJob(db, runner, functools.partial(admit_row, app.state), settings.batch_poll_s)
            runner.finish_hooks.append(app.state.batches.on_run_finished)
            # AIQ-05: red-team schedules, polled by the cron scheduler's tick
            app.state.cron.red_team = RedTeamScheduler(db, runner, app.state.experiments, app.state.projects.registry)
            # workers (and servers that do everything) take the runs api servers dispatched; with SQLite nobody does
            app.state.dispatch = (
                dispatch.DispatchJob(db, runner, settings.dispatch_poll_s) if role != "api" and db.is_postgres else None
            )
            runner.stream.start()  # in tests too: streams follow it
            app.state.loop_lag = observability.LoopLagMonitor()
            if settings.env != "test":  # tests drive the schedulers with explicit ticks
                app.state.loop_lag.start()  # `loop.blocked` names what holds the event loop, while it holds it
                if role != "api":  # what starts runs runs where runs run (an api server would only dispatch them)
                    app.state.experiments.start()
                    app.state.batches.start()
                    app.state.cron.start()
                    if settings.mail_poll_s > 0:
                        app.state.mail.start()
                    if settings.app_trigger_interval_s > 0 and settings.connectors_enabled:
                        app.state.app_triggers.start()
                    app.state.timers.start()
                    app.state.handover.start()
                    app.state.online.start()
                    app.state.incidents.start()
                    app.state.rollouts.start()
                if app.state.dispatch is not None:
                    app.state.dispatch.start()
                app.state.retention.start()
                app.state.notifier.start()
                app.state.digests.start()
                app.state.offboarding.start()
                app.state.crawl.start()
                app.state.knowledge_sync.start()  # like the crawl: any role (handover runs where runs run, above)
                app.state.callbacks.start()
                app.state.event_webhooks.start()
                app.state.run_notify.start()
                app.state.slack_replies.start()
                app.state.secrets.start()
            app.state.matura_feed = None
            if settings.auth_mode == "matura" and settings.matura_url:
                app.state.matura_feed = MaturaFeed(db, settings)
                app.state.offboarding.matura_api = app.state.matura_feed.api  # deletions Matura asked for: tell it
                if settings.env != "test":
                    app.state.matura_feed.start()
            # security-relevant entries (or all) also leave the server, through the outbox (services/audit_sink.py)
            destinations = audit_sink.destinations_for(settings)
            audit_sink.install(audit_sink.Forwarding(tuple(d.name for d in destinations), settings.audit_forward_all))
            app.state.audit_forward = audit_sink.AuditForwarder(
                db, destinations, max_attempts=settings.audit_forward_max_attempts,
                interval_s=settings.audit_forward_interval_s,
            )  # fmt: skip
            if settings.env != "test" and destinations:
                app.state.audit_forward.start()
            # signed checkpoints of each organisation's audit chain, to the Object Lock bucket when there is one
            app.state.audit_checkpoints = audit_checkpoint.CheckpointJob.from_settings(db, settings)
            if settings.env != "test" and app.state.audit_checkpoints is not None:
                app.state.audit_checkpoints.start()
            # reads, bearer sign-ins and refused sign-ins, noted by requests and written in batches (SEC-6a)
            app.state.read_audit = read_audit.ReadAudit(db)
            if settings.env != "test":
                app.state.read_audit.start()
            # with run content encrypted (SEC-8), checkpoints are encrypted with each organisation's key instead
            if settings.env in ("staging", "prod") and not os.getenv("LANGGRAPH_AES_KEY"):
                if not settings.encrypt_run_content:
                    log.warning("checkpoints.unencrypted", hint="set LANGGRAPH_AES_KEY (16, 24 or 32 characters)")
            log.info(
                "api.started", version=version.VERSION, commit=version.COMMIT, env=settings.env,
                edition=settings.edition, auth=settings.auth_mode, database=db.engine.dialect.name,
            )  # fmt: skip

            async def wind_down() -> None:
                """From the stop signal on (api/shutdown.py): no more work starts here, and the runs drain."""
                app.state.presence.close()  # endless streams end: uvicorn's wait for connections need not last
                await app.state.experiments.stop()  # before the drain: its runs are handed over with the rest
                await app.state.batches.stop()  # no more rows start; their runs drain with the rest
                if app.state.dispatch is not None:
                    await app.state.dispatch.stop()  # a draining server takes no more runs
                await app.state.cron.stop()
                await app.state.mail.stop()
                await app.state.app_triggers.stop()
                await app.state.timers.stop()
                await app.state.retention.stop()
                await app.state.incidents.stop()
                await app.state.rollouts.stop()
                await app.state.notifier.stop()
                await app.state.digests.stop()
                await app.state.offboarding.stop()
                await app.state.crawl.stop()
                await app.state.knowledge_sync.stop()
                await app.state.secrets.stop()
                await app.state.audit_forward.stop()  # what it has not sent stays in the outbox for the others
                if app.state.audit_checkpoints is not None:
                    await app.state.audit_checkpoints.stop()
                if app.state.matura_feed is not None:
                    await app.state.matura_feed.stop()
                await runner.drain(settings.drain_grace_s)  # FR-X-10: other instances continue what is left
                # after the drain: its ticks keep the heartbeat of runs finishing in the grace period (a draining
                # server neither sweeps nor claims), so no other server takes them for orphaned and runs them twice
                await app.state.handover.stop()
                await app.state.callbacks.stop()  # after the drain: the runs that ended in it are called back
                await app.state.event_webhooks.stop()
                await app.state.run_notify.stop()
                await app.state.slack_replies.stop()

            app.state.wind_down = WindDown(wind_down)
            try:
                with app.state.wind_down.on_signals():
                    yield
            finally:
                oauth.install(None)
                connectors.install(None)
                nesting.install(None)
                content_stop.set()
                await asyncio.gather(content_refresh, return_exceptions=True)
                await app.state.wind_down.begin()  # begun at the signal already, or now
                # after the drain: runs finishing in it are scored and indexed too, both at once (AFTER_DRAIN_S)
                await asyncio.gather(app.state.online.stop(), app.state.run_search.drain())
                await runner.shutdown()
                await runner.stream.stop()  # after the runs: their last events and ends are written
                await app.state.loop_lag.stop()
                await asyncio.to_thread(app.state.trace_export.exporter.shutdown)  # flushes queued traces
                await app.state.projects.aclose()
                await app.state.read_audit.aclose()  # what requests noted, written before the forwarder stops
                await app.state.audit_forward.aclose()
                audit_sink.install(audit_sink.Forwarding())
                if app.state.audit_checkpoints is not None:
                    await app.state.audit_checkpoints.aclose()
                if app.state.blobs is not None:
                    await app.state.blobs.aclose()
                if blob.current() is app.state.blobs:
                    blob.install(None)
                if (sync := remote.current()) is not None and sync.store is app.state.blobs:
                    remote.install(None)
                await db.dispose()
                paused_runs.install(MemoryPaused())  # this database is gone
                interop.install_replies(interop.MemoryReplies())
                if run_content.policy() is app.state.run_content:
                    run_content.configure(content_before)

    # interactive docs and the schema are for development only: elsewhere (staging and the hosted edition too) they map
    # the attack surface for anonymous callers (S15); signed-in callers read the document at /v1/openapi.json
    public_docs = settings.env in ("dev", "test") and settings.edition != "hosted"
    docs: dict = {} if public_docs else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="AgentCanvas API", version=version.VERSION, lifespan=lifespan,
                  dependencies=[Depends(whole_text)], **docs)  # fmt: skip
    app.state.settings = settings
    app.state.ready_checks = ReadyChecks(settings)  # /readyz: the workspaces folder and the sandbox service
    app.openapi = lambda: plain_openapi(app)  # type: ignore[method-assign]
    install_problem_handlers(app)
    observability.setup_tracing(app)
    idempotency.install(app)  # Idempotency-Key on the requests that create, start or release something (DEV-3)
    app.add_middleware(ConventionHeaders)  # RateLimit-* after a counted request, Deprecation on a deprecated route
    app.add_middleware(BodyLimit)  # 413 for bodies over 20 MB, whoever reaches the API
    if settings.refuse_clients:
        app.add_middleware(RefuseClients, networks=settings.refuse_clients)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=EXPOSED_HEADERS,
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or new_id("req")
        clear_contextvars()
        bind_contextvars(request_id=request_id)
        observability.tag_current_span(**{"request.id": request_id})
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            # a bug: the `Exception` handler answers outside this middleware, so the crash would miss the metric,
            # the header and the structured log (Starlette's traceback is plain text, unmasked, without the id).
            # Answer it here; nothing escapes, so the server logs it once, as JSON. (Or a middleware inside this one
            # got no database connection: the 503 a route's own would be answered with.)
            response = no_connection(exc)
            if response is None:
                log.exception("http.unhandled", method=request.method, route=observability.route_label(request.scope))
                response = unexpected_error(request_id)
        await release_sessions(request)  # streams keep no database connection
        route = observability.route_label(request.scope)
        observability.observe_request(request.method, route, response.status_code, time.perf_counter() - start)
        await audit_record(request, response)
        log_refusal(request, response)
        response.headers["x-request-id"] = request_id
        log.debug(
            "http.request",
            method=request.method,
            path=redact_path(request.url.path),
            status=response.status_code,
            ms=round((time.perf_counter() - start) * 1000, 1),
        )
        return response

    if settings.metrics_enabled:

        @app.get("/metrics", tags=["ops"], include_in_schema=False)
        def metrics() -> Response:
            """Prometheus metrics (M8-T3); scrape the API directly, the web image does not proxy it."""
            body, content_type = observability.metrics_response()
            return Response(body, media_type=content_type)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        """Liveness probe."""
        return {"status": "ok"}

    @app.get("/livez", tags=["ops"])
    async def livez() -> dict[str, str]:
        """Liveness probe answered on the event loop itself, with no dependency: `/healthz` is a plain function,
        answered from the thread pool, so it cannot tell a blocked event loop from a full thread pool."""
        return {"status": "ok"}

    @app.get("/readyz", tags=["ops"], responses={503: {"description": "a dependency does not answer"}})
    async def readyz(request: Request, verbose: bool = False) -> JSONResponse:
        """Readiness probe: the control database and the run store (checkpoints, memory) answer within 2 s, and the
        workspaces folder takes a file. The sandbox service (AGENTCANVAS_SCRIPT_EXECUTION=remote) and the blob store
        (AGENTCANVAS_BLOB_STORE fs or s3) are checked too but do not make the server unready: everything but
        workspace code (or attached files and exports) still works, and the lists read the database while its
        read-only copy (AGENTCANVAS_DATABASE_READ_URL) does not answer; taking every replica out of the load
        balancer for it would stop all of that as well; they are listed in `degraded`. `?verbose=1` lists each
        check's result."""

        async def database() -> None:
            async with request.app.state.db.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))

        async def store() -> None:
            await request.app.state.runner.adapter.store.alist_namespaces(limit=1)

        async def replica() -> str:  # its own check keeps the answer (db/replica.py)
            return request.app.state.db.replica.status()

        if request.app.state.runner.draining:  # shutting down: send no more traffic here (FR-X-10)
            return JSONResponse({"status": "draining"}, status_code=503)
        results: dict[str, str] = {}
        more = request.app.state.ready_checks
        checks = [("database", database), ("store", store), ("workspaces", more.workspaces),
                  ("sandbox", more.sandbox), ("blobs", more.blobs)]  # fmt: skip
        if request.app.state.db.replica is not None:
            checks.append(("replica", replica))
        for name, check in checks:
            try:
                results[name] = await asyncio.wait_for(check(), 2) or "ok"
            except Exception as exc:  # noqa: BLE001 - any failure means not ready
                log.warning("readyz.failed", dependency=name, error=repr(exc))
                results[name] = f"failed: {type(exc).__name__}"  # the class only: this answers anyone who asks
        failed = [n for n, r in results.items() if r.startswith("failed") and n not in DEGRADED_ONLY]
        degraded = [n for n, r in results.items() if r.startswith("failed") and n in DEGRADED_ONLY]
        body: dict[str, Any] = {"status": "unavailable", "failed": failed} if failed else {"status": "ready"}
        if degraded:
            body["degraded"] = degraded
        if verbose:
            body["checks"] = results
        return JSONResponse(body, status_code=503 if failed else 200)

    app.include_router(v1_router)
    app.include_router(scim_router)  # /scim/v2: the organisation's SCIM token (G-13)
    app.include_router(well_known_router)  # deployments' OAuth protected resource metadata (E-11, RFC 9728)
    return app


def _resources(app: FastAPI, thread_id: str, wf, environment: str | None = None):
    """Model/tool/script resolver for a thread: the workflow's project context (with `environment`, that
    environment's secrets, variables and connections: DEV-2). Tests may install `app.state.resources_factory`; the
    key-less dev server sets `app.state.resources_class`."""
    factory = getattr(app.state, "resources_factory", None)
    return factory(thread_id, wf) if factory else app.state.projects.for_workflow(wf, environment)


app = create_app()
