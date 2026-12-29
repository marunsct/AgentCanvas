"""Control-database models (build-guide/05 §3; authoritative DDL mirrored in infra/schema.sql).

Portable across PostgreSQL (production) and SQLite (local edition, tests): JSON columns use
JSONB on Postgres, `inet` becomes text, `bytea` becomes a blob.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Dialect,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.sql.functions import FunctionElement
from sqlalchemy.types import TypeDecorator

from agentcanvas.db.sealed import SealedJson, SealedText


class UtcDateTime(TypeDecorator[datetime]):
    """A timestamp read back in UTC with its timezone: SQLite stores none, and a time without one reads as local
    time in a browser (a workflow changed a minute ago showed as "9 hours ago" in Tokyo)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        # SQLite keeps the wall clock and drops the offset: `?since=10:00+02:00` would compare as 10:00 UTC
        return value.astimezone(UTC) if value is not None and value.tzinfo is not None else value

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


# None is SQL NULL, not the JSON value null: else `column IS NOT NULL` matches rows that hold nothing (a resume's
# recording, which a "the conversation's last fresh run" lookup then took for the run with the question)
Json = JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")
BigId = BigInteger().with_variant(Integer(), "sqlite")  # SQLite autoincrement needs INTEGER


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: Json, list[Any]: Json, datetime: UtcDateTime()}


class _Moment(FunctionElement[datetime]):
    """The database's time with its fractions, as an insert's value: SQLite's CURRENT_TIMESTAMP, which a column's
    default there cannot do without rebuilding the table, has whole seconds. Written as SQLAlchemy writes a datetime."""

    type = UtcDateTime()
    inherit_cache = True


@compiles(_Moment)
def _moment(element: Any, compiler: Any, **kw: Any) -> str:
    return "CURRENT_TIMESTAMP"


@compiles(_Moment, "sqlite")
def _moment_sqlite(element: Any, compiler: Any, **kw: Any) -> str:
    return "strftime('%Y-%m-%d %H:%M:%f000', 'now')"


def _now() -> Mapped[datetime]:
    return mapped_column(UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), nullable=False)


class Organization(Base):
    __tablename__ = "organization"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    # days a conversation is kept after its last activity (M8-T4); NULL = AGENTCANVAS_RETENTION_DAYS, 0 = forever
    retention_days: Mapped[int | None] = mapped_column(Integer)
    # where workflows are published (dev, staging, prod...); None: any name, the web app offers the usual three
    environments: Mapped[list[str] | None] = mapped_column(Json, nullable=True)
    # its own values for server settings (services/org_settings.py): local MCP, rate limits, two retentions
    settings: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    # OIDC groups claim -> roles (G-13): {"claim", "roles": {"<group>": "<role>"}, "unmatched": "keep"|"remove"} (see
    # services/sso_groups.py); SQL NULL: roles are managed by hand
    sso_groups: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    # SCIM provisioning (G-13): the SHA-256 of the identity provider's bearer token (NULL: SCIM is off), and its start
    scim_token_hash: Mapped[str | None] = mapped_column(Text, unique=True)
    scim_token_prefix: Mapped[str | None] = mapped_column(Text)
    scim_token_created_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # deletion (E-7): suspended at once (nothing reaches it any more), deleted by a background job after
    # `delete_after`; the row then stays as a tombstone (`deleted_at`) holding the deletion's audit entries
    suspended_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    delete_after: Mapped[datetime | None] = mapped_column(UtcDateTime())
    deletion_requested_by: Mapped[str | None] = mapped_column(Text)
    purge_lease_until: Mapped[datetime | None] = mapped_column(UtcDateTime())  # the replica deleting it now
    deleted_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # suspended by the service's operator (OPS-7a, `services/operator.py`): refused like one being deleted, but only
    # the operator resumes it, and nothing is deleted. Who (their email) and why, shown to its members
    operator_suspended_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    operator_suspended_by: Mapped[str | None] = mapped_column(Text)
    operator_suspend_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class OrgDataKey(Base):
    """An organisation's data key, wrapped by the master key (KMS envelope encryption, S11)."""

    __tablename__ = "org_data_key"
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True)
    master_key_id: Mapped[str] = mapped_column(Text)  # which master key wrapped it ("local:…", "aws:…", "gcp:…")
    wrapped_key: Mapped[bytes] = mapped_column(LargeBinary)
    # the organisation's own key (BYOK: "aws:…", "gcp:…", "azure:…", "vault:…") that wraps it; None: the server's
    master_spec: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    rotated_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class AppUser(Base):
    __tablename__ = "app_user"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    oidc_subject: Mapped[str] = mapped_column(Text, unique=True)
    email: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    preferences: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)  # theme, Simple mode...
    created_at: Mapped[datetime] = _now()
    # "sign out everywhere" and an admin's sign-out: the identity provider's tokens issued (`iat`) before it are
    # refused, and every server-side session (`auth_session`) is ended
    sessions_valid_after: Mapped[datetime | None] = mapped_column(UtcDateTime())


class Membership(Base):
    __tablename__ = "membership"
    __table_args__ = (
        CheckConstraint("role IN ('admin','builder','reviewer','viewer','user')", name="membership_role"),
        Index("membership_user_idx", "user_id"),  # a person's memberships, read on every signed-in request
    )
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(Text)
    # false: an invitation to someone who already belongs to another organisation, until they accept it (S11)
    accepted: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime())  # the default organisation
    # SCIM (G-13): `active: false` suspends the membership without deleting it; the provider's own id for the person
    suspended: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    scim_external_id: Mapped[str | None] = mapped_column(Text)
    # a custom or ready-made role on top of `role`, its base (SEC-4, `security/permissions.py`); NULL: `role` itself
    custom_role: Mapped[str | None] = mapped_column(Text)
    # support access (OPS-7a): the operator's own viewer seat, gone at this time (and deleted by the retention job);
    # the organisation's admins see it among the members, with the reason, and may remove it sooner
    support_until: Mapped[datetime | None] = mapped_column(UtcDateTime())
    support_reason: Mapped[str | None] = mapped_column(Text)


class Project(Base):
    __tablename__ = "project"
    __table_args__ = (UniqueConstraint("org_id", "name"), Index("project_workspace_idx", "org_id", "workspace_id"))
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    # the Matura workspace the project belongs to (TS26, Matura mode only); NULL = none, the whole organisation's
    workspace_id: Mapped[str | None] = mapped_column(String)
    # first-run setup: {"default_model": {"model", "base_url"?, "api_key"?}, "setup_done": bool}
    settings: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    # grows with every secret change: each instance reloads its decrypted copy when it is behind (S22)
    secrets_version: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    # AGENTCANVAS_WORKSPACE_STORAGE=object (OPS-5b): the workspace commit whose git bundle the blob store keeps
    # (`workspaces/<project>/<commit>.bundle`); every server brings its own copy up to it. NULL: none published yet
    workspace_head: Mapped[str | None] = mapped_column(String(64))
    # the event handlers that started a workflow's draft before a release rule asked for an environment, and the hash
    # of their file then: {"events.leads:on_lead": sha256} (services/draft_triggers.py). NULL: a project from before
    # this was kept; its handlers are noted at its next event
    draft_handlers: Mapped[dict[str, str] | None] = mapped_column(Json, default=dict)
    created_at: Mapped[datetime] = _now()


class ProjectMember(Base):
    """Who works in a project, with what role (E-10): one person (`user_id`) or one SCIM group (`group_id`, its
    members). With the organisation's projects private, only organisation admins and these see the project; otherwise
    a binding can only give someone more than their organisation role there (services/project_access.py)."""

    __tablename__ = "project_member"
    __table_args__ = (
        CheckConstraint("role IN ('admin','builder','reviewer','viewer','user')", name="project_member_role"),
        CheckConstraint("(user_id IS NULL) <> (group_id IS NULL)", name="project_member_principal"),
        UniqueConstraint("project_id", "user_id", name="project_member_user"),
        UniqueConstraint("project_id", "group_id", name="project_member_group"),
        Index("project_member_user_idx", "user_id"),
        Index("project_member_group_idx", "group_id"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    group_id: Mapped[str | None] = mapped_column(ForeignKey("scim_group.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(Text)
    custom_role: Mapped[str | None] = mapped_column(Text)  # a custom or ready-made role on top of `role` (SEC-4)
    created_by: Mapped[str | None] = mapped_column(Text)  # who added it (a user id)
    created_at: Mapped[datetime] = _now()


class OrgRole(Base):
    """An organisation's own role (SEC-4, Settings > Organisation > Roles): a built-in base role (its rank wherever
    roles are compared), plus the permissions it grants, minus those it denies (`security/permissions.py`). Members
    and project bindings name it by `key` in `custom_role`, beside the base in `role`."""

    __tablename__ = "org_role"
    __table_args__ = (
        CheckConstraint("base IN ('admin','builder','reviewer','viewer','user')", name="org_role_base"),
        UniqueConstraint("org_id", "key", name="org_role_key"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    base: Mapped[str] = mapped_column(Text)
    grants: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    denies: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class WorkflowRow(Base):
    __tablename__ = "workflow"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    draft_ir: Mapped[dict[str, Any]]
    layout: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    ir_hash: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class WorkflowVersion(Base):
    __tablename__ = "workflow_version"
    __table_args__ = (UniqueConstraint("workflow_id", "semver"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    semver: Mapped[str] = mapped_column(Text)
    ir: Mapped[dict[str, Any]]
    layout: Mapped[dict[str, Any]]
    ir_hash: Mapped[str] = mapped_column(Text)
    workspace_commit: Mapped[str | None] = mapped_column(Text)
    # its runs load the workspace's files of `workspace_commit` (workspace/versions.py). False for versions saved
    # before that existed: they run the project's code as it is now, until published again. Never inferred
    code_pinned: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    # its blocks that followed the project's model name the one it had when the version was saved
    # (services/version_model.py). False for versions saved before that existed: such blocks go on following the
    # project's model as it is now, until published again. Never inferred
    model_pinned: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    # what they kept: {model, base_url?, api_key? (a secret's name), blocks: {path: its config in the draft}}; none:
    # no block followed it
    project_model: Mapped[dict[str, Any] | None] = mapped_column(Json)
    message: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    # the Copilot proposals accepted since the version before: [{summary, accepted_by, accepted_at, changes}]
    copilot_changes: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class TestCase(Base):
    """A saved test case of a workflow (FR-EVAL-01): an input and what the run must produce."""

    __tablename__ = "test_case"
    __test__ = False  # not a pytest class
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    input: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    context: Mapped[dict[str, Any] | None] = mapped_column(Json)
    mocks: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    pins: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    expect: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    last_result: Mapped[dict[str, Any] | None] = mapped_column(Json)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class Deployment(Base):
    __tablename__ = "deployment"
    __table_args__ = (
        UniqueConstraint("workflow_id", "environment", name="deployment_once"),
        Index("deployment_version_idx", "version_id"),  # deleting a version (cascade)
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    version_id: Mapped[str] = mapped_column(ForeignKey("workflow_version.id", ondelete="CASCADE"))
    environment: Mapped[str] = mapped_column(Text, server_default=text("'prod'"), default="prod")
    # the single key of the previous release, copied to `deployment_key` (2026-11); kept, unused, so a server still
    # on that release accepts the key during an upgrade. A later migration drops both.
    api_key_hash: Mapped[str | None] = mapped_column(Text)
    key_prefix: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    created_at: Mapped[datetime] = _now()
    # signs the completion callbacks of its runs (services/callbacks.py), encrypted with the organisation's data key;
    # NULL until a builder creates one: until then runs cannot ask for a callback
    callback_secret: Mapped[str | None] = mapped_column(Text)
    # app connector name -> the tools its runs left out because the server changed them since publishing (E-4):
    # {"added", "changed", "outcome", "unpinned", "run_id", "seen_at"}; shown in the editor, cleared on publish
    tool_drift: Mapped[dict[str, Any] | None] = mapped_column(Json)
    # OAuth sign-in for its endpoints and API (E-11, services/deployment_oauth.py): {"issuer", "audience",
    # "scopes"}; NULL: off, only its keys work
    oauth: Mapped[dict[str, Any] | None] = mapped_column(Json)
    # its AI-system record (services/system_record.py): purpose, owner_id, risk_class, risk_rationale,
    # data_categories, end_user_facing, review_date, updated_by, updated_at; NULL until someone fills it in
    system_record: Mapped[dict[str, Any] | None] = mapped_column(Json)
    # limits per end user (services/enduser_limits.py): {"requests_per_minute", "runs_per_day", "usd_per_day"}, each
    # for one end user of the API or one visitor of its share link; NULL: none
    limits: Mapped[dict[str, Any] | None] = mapped_column(Json)
    # the most of its runs that go at once, for everyone together (runtime/admission.py, OPS-4); more wait in the run
    # queue. NULL: no limit of its own (the project's and the organisation's still hold)
    max_concurrent_runs: Mapped[int | None] = mapped_column(Integer)


class DeploymentKey(Base):
    """One of a deployment's API keys (E-8): `Authorization: Bearer ac_…` runs the deployment. A deployment may have
    several at once, so a key is replaced without downtime (make the new one, move callers, revoke the old one). Only
    the SHA-256 of the key is kept; it is shown once."""

    __tablename__ = "deployment_key"
    __table_args__ = (Index("deployment_key_deployment_idx", "deployment_id"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)  # dky_<ulid>
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    key_hash: Mapped[str] = mapped_column(Text, unique=True)
    prefix: Mapped[str] = mapped_column(Text)  # the first characters, shown to tell keys apart
    created_by: Mapped[str | None] = mapped_column(Text)  # the person who made it (none: from before E-8)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime())  # written at most once a minute
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


class DeploymentRelease(Base):
    """One change of the version a deployment serves (services/releases.py): a publish of the draft, a promotion of a
    version from another environment, or a rollback to one it served before. The deployment's release history; a
    rollback by default goes back to the release before the current one."""

    __tablename__ = "deployment_release"
    __table_args__ = (
        CheckConstraint("action IN ('publish','promote','rollback')", name="deployment_release_action"),
        Index("deployment_release_deployment_idx", "deployment_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # rel_<ulid>
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    # the version it now serves; NULL once that version is deleted (`semver` still says which it was)
    version_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_version.id", ondelete="SET NULL"), index=True)
    semver: Mapped[str] = mapped_column(Text)
    previous_version_id: Mapped[str | None] = mapped_column(Text)  # what it served before (NULL: nothing, or off)
    action: Mapped[str] = mapped_column(Text)
    from_environment: Mapped[str | None] = mapped_column(Text)  # a promotion's source environment
    released_by: Mapped[str | None] = mapped_column(Text)  # who asked for it (a user id)
    approved_by: Mapped[list[Any]] = mapped_column(Json, default=list)  # user ids, when the environment needs approval
    request_id: Mapped[str | None] = mapped_column(Text)  # the approved release request, if any
    message: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    created_at: Mapped[datetime] = _now()


class EnvironmentRule(Base):
    """What it takes to release into one of an organisation's environments (services/releases.py). No row: anyone
    who may publish publishes there directly, as before."""

    __tablename__ = "environment_rule"
    __table_args__ = (
        CheckConstraint("required_approvals >= 0 AND required_approvals <= 5", name="environment_rule_approvals"),
    )
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True)
    environment: Mapped[str] = mapped_column(Text, primary_key=True)
    # people other than the requester who must approve a release before it goes live (0: none)
    required_approvals: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    # project roles that may approve besides admins (admins of the organisation or the project always may)
    approver_roles: Mapped[list[Any]] = mapped_column(Json, default=list)
    allow_self: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # versions come only by promotion from this environment (NULL: from anywhere); publishing the draft is refused
    must_come_from: Mapped[str | None] = mapped_column(Text)
    direct_publish: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    request_ttl_hours: Mapped[int] = mapped_column(Integer, default=168, server_default=text("168"))
    updated_by: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = _now()


PENDING = text("status = 'pending'")


class ReleaseRequest(Base):
    """A release waiting for approval (services/releases.py): a pinned version for an environment whose rule asks for
    approvals, with the evidence the approvers decide on (diff, checklist, release gate, red team), taken when it
    was asked. Approving it enough times releases exactly that version."""

    __tablename__ = "release_request"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','rejected','withdrawn','expired')", name="release_request_status"
        ),
        CheckConstraint("action IN ('publish','promote','rollout')", name="release_request_action"),
        Index("release_request_workflow_idx", "workflow_id", "created_at"),
        Index("release_request_status_idx", "status", "expires_at"),
        # one request waits per workflow and environment at a time
        Index(
            "release_request_pending_once",
            "workflow_id",
            "environment",
            unique=True,
            postgresql_where=PENDING,
            sqlite_where=PENDING,
        ),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # rrq_<ulid>
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    version_id: Mapped[str] = mapped_column(ForeignKey("workflow_version.id", ondelete="CASCADE"), index=True)
    environment: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)  # publish | promote | rollout (approving starts a staged rollout, AIQ-03)
    from_environment: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="pending", server_default=text("'pending'"))
    requested_by: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    override_reason: Mapped[str | None] = mapped_column(Text)  # an admin published over a failed release gate
    # the environment's rule when it was asked: later changes of the rule apply to later requests
    required_approvals: Mapped[int] = mapped_column(Integer)
    approver_roles: Mapped[list[Any]] = mapped_column(Json, default=list)
    allow_self: Mapped[bool] = mapped_column(Boolean, default=False)
    approvals: Mapped[list[Any]] = mapped_column(Json, default=list)  # [{user_id, at, comment}]
    evidence: Mapped[dict[str, Any]] = mapped_column(Json, default=dict)
    live_version_id: Mapped[str | None] = mapped_column(Text)  # what the environment served when it was asked
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    decision_comment: Mapped[str | None] = mapped_column(Text)
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployment.id", ondelete="SET NULL"), index=True)
    noticed_at: Mapped[datetime | None] = mapped_column(UtcDateTime())  # announced to the approvers (claimed once)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


ROLLING = text("status IN ('pending','active')")


class DeploymentRollout(Base):
    """A staged rollout of a candidate version on a deployment (AIQ-03, services/rollout.py). `canary`: `percent` of
    new conversations run the candidate, the rest the live version (`deployment.version_id`, unchanged until the
    rollout completes); `shadow`: `percent` of the live version's fresh runs are run again on the candidate as dry
    runs nobody sees. `steps` are the percentages it moves through (`step` is where it is); `rules` say when it is
    rolled back on its own (error rate, guard blocks, online scores, an eval alert). `pending` waits for the
    environment's approvers (`request_id`); one rollout is pending or active per deployment."""

    __tablename__ = "deployment_rollout"
    __table_args__ = (
        CheckConstraint("mode IN ('canary','shadow')", name="deployment_rollout_mode"),
        CheckConstraint(
            "status IN ('pending','active','completed','aborted','rolled_back','cancelled')",
            name="deployment_rollout_status",
        ),
        CheckConstraint("percent >= 0 AND percent <= 100", name="deployment_rollout_percent"),
        Index("deployment_rollout_deployment_idx", "deployment_id", "created_at"),
        Index("deployment_rollout_candidate_idx", "candidate_version_id"),  # deleting a version (cascade)
        Index("deployment_rollout_status_idx", "status"),  # the controller reads the active ones
        Index("deployment_rollout_once", "deployment_id", unique=True, postgresql_where=ROLLING,
              sqlite_where=ROLLING),
    )  # fmt: skip
    id: Mapped[str] = mapped_column(String, primary_key=True)  # rol_<ulid>
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    candidate_version_id: Mapped[str] = mapped_column(ForeignKey("workflow_version.id", ondelete="CASCADE"))
    live_version_id: Mapped[str] = mapped_column(Text)  # what the deployment served when it started
    mode: Mapped[str] = mapped_column(Text)
    percent: Mapped[int] = mapped_column(Integer)
    steps: Mapped[list[Any]] = mapped_column(Json, default=list)
    step: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    rules: Mapped[dict[str, Any]] = mapped_column(Json, default=dict)
    status: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)  # why it ended (a rule it broke, who stopped it)
    stats: Mapped[dict[str, Any] | None] = mapped_column(Json)  # the last comparison the controller made
    request_id: Mapped[str | None] = mapped_column(Text)  # the release request its approvers decide (pending)
    message: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    started_by: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime())  # when it went active
    step_started_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    lease_until: Mapped[datetime | None] = mapped_column(UtcDateTime())  # a server checks it until then
    checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


class DeploymentShare(Base):
    """A deployment's public share link and chat widget (S23): anyone with the link can chat with the deployment.

    The token is a capability link (like an unlisted document link), revoked by switching sharing off or
    regenerating it. It is kept as the hashed-token convention says (`security/token_hash.py`): its SHA-256 to find
    the link, and encrypted with the organisation's data key so builders can copy it again (SEC-10)."""

    __tablename__ = "deployment_share"
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"), primary_key=True)
    token_hash: Mapped[str | None] = mapped_column(Text, unique=True)  # None: no link (never saved, or unpublished)
    token_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    # the token in clear, as kept before SEC-10: emptied on first use (or by `python -m agentcanvas.security.kms
    # rewrap`); the column goes in a later release
    legacy_token: Mapped[str | None] = mapped_column("token", Text, unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    title: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    greeting: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    suggestions: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    input_field: Mapped[str | None] = mapped_column(Text)  # None: picked from the workflow's inputs
    frame_origins: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)  # [] = any site
    # what the page says to tell visitors they chat with an AI (AI Act Art. 50(1)); '' = the default wording
    ai_notice: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    # the chat page offers voice (the browser's speech recognition and read-aloud): off until a builder switches it on
    voice: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    updated_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class DeploymentApp(Base):
    """A deployment as an app for the organisation's own people (HELP-6): a form (or a chat) in the Apps gallery that
    members run without build rights, the run-only `user` role included. `audience` says who finds it: `org` every
    member, `project` the members who see its project, `link` anyone of the organisation who has its address (not
    listed). Its runs are the deployment's, each person their own end user (`app:<deployment>:<user>`)."""

    __tablename__ = "deployment_app"
    __table_args__ = (
        CheckConstraint("mode IN ('form','chat')", name="deployment_app_mode"),
        CheckConstraint("audience IN ('org','project','link')", name="deployment_app_audience"),
    )
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    title: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    icon: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")  # one of the gallery's icon names
    category: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    mode: Mapped[str] = mapped_column(Text, server_default=text("'form'"), default="form")
    audience: Mapped[str] = mapped_column(Text, server_default=text("'org'"), default="org")
    # how the result shows: [{field, label, kind}] (kind auto|text|markdown|table|file|json); [] = every output field
    output_layout: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    submit_label: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    updated_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class BatchRun(Base):
    """A spreadsheet of inputs run through an app, one run a row (HELP-7). A member uploads a CSV on the app's page and
    says which column fills which field; the batch job (services/batch_runs.py) starts the rows' runs a few at a time,
    each the deployment's run with the member as its end user. `status` is the batch's own (running until every row
    has started and none is still running); a row's outcome is its run's."""

    __tablename__ = "batch_run"
    __table_args__ = (
        CheckConstraint("status IN ('running','done','cancelled')", name="batch_run_status"),
        Index("batch_run_deployment_idx", "deployment_id", "created_by", "created_at"),  # also the cascade
        Index(
            "batch_run_live_idx",
            "status",
            postgresql_where=text("status = 'running'"),
            sqlite_where=text("status = 'running'"),
        ),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # bat_<ulid>
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    org_id: Mapped[str] = mapped_column(Text)  # the deployment's organisation, kept to check its starter is a member
    created_by: Mapped[str] = mapped_column(Text)  # the member whose runs these are (a record, not a foreign key)
    name: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")  # the uploaded file's name
    status: Mapped[str] = mapped_column(Text, server_default=text("'running'"), default="running")
    total: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    concurrency: Mapped[int] = mapped_column(SmallInteger, server_default=text("2"), default=2)  # rows at once
    mapping: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)  # field -> column
    # why rows wait (a limit, a hold) or why the batch stopped, in a sentence; and until when rows wait
    note: Mapped[str | None] = mapped_column(Text)
    not_before: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # the server starting its rows this round: one at a time, whichever claims it (`lease_until`)
    lease_until: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()
    ended_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class BatchItem(Base):
    """One row of a batch (HELP-7): its input, and the conversation its run is on once it started (the latest run on
    that conversation is the row's outcome: an approval decided later, or a run continued after a restart, counts)."""

    __tablename__ = "batch_item"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','starting','started','not_started','cancelled')", name="batch_item_status"
        ),
        Index("batch_item_status_idx", "batch_id", "status"),
        Index("batch_item_thread_idx", "thread_id"),  # the Inbox: which bulk run a waiting row belongs to
    )
    batch_id: Mapped[str] = mapped_column(ForeignKey("batch_run.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)  # 1 = the file's first row after the header
    status: Mapped[str] = mapped_column(Text, server_default=text("'queued'"), default="queued")
    input: Mapped[dict[str, Any]] = mapped_column(SealedJson, server_default=text("'{}'"), default=dict)
    thread_id: Mapped[str | None] = mapped_column(Text)  # chosen before its run starts, so a retry finds it
    error: Mapped[str | None] = mapped_column(Text)  # why it did not start
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class RunSummaryLink(Base):
    """A link to one run's summary page (`/r/<token>`, HELP-7): what it was given, its result, the steps it took in
    words and its approvals, without the fields its maker hid or any field the workflow keeps out of traces. Only the
    token's SHA-256 is kept (shown once). `audience` org: members of the run's organisation, signed in; anyone: whoever
    has the link. It ends at `expires_at`, or when revoked."""

    __tablename__ = "run_summary_link"
    __table_args__ = (
        CheckConstraint("audience IN ('org','anyone')", name="run_summary_link_audience"),
        Index("run_summary_link_run_idx", "run_id"),  # a run's links, and the cascade
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # rsl_<ulid>
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    audience: Mapped[str] = mapped_column(Text, server_default=text("'org'"), default="org")
    hidden: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)  # field names
    show_steps: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class ChannelBinding(Base):
    """A deployment people talk to from a chat app (HELP-5a): a Slack app whose events and button presses come to
    `/v1/channels/slack/{id}/…` (services/channels.py). `secret_enc` holds the bot token and the signing secret,
    encrypted with the organisation's data key; `config` what is not secret (the workspace and the bot's user
    Slack said the token is for, whether approvals may be decided in Slack). One per deployment and kind."""

    __tablename__ = "channel_binding"
    __table_args__ = (
        CheckConstraint("kind IN ('slack','teams')", name="channel_binding_kind"),
        CheckConstraint("status IN ('new','ready','error')", name="channel_binding_status"),
        UniqueConstraint("deployment_id", "kind", name="channel_binding_once"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # chb_<ulid>: in the addresses Slack calls
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text, server_default=text("'slack'"), default="slack")
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    # new: waits for its token and secret; ready: Slack accepted the token; error: it did not (`last_error`)
    status: Mapped[str] = mapped_column(Text, server_default=text("'new'"), default="new")
    config: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class ChannelThread(Base):
    """A chat app's thread as one of the deployment's conversations (HELP-5a): a Slack thread (its workspace,
    channel and first message) and the AgentCanvas thread its messages continue. Deleted with the conversation."""

    __tablename__ = "channel_thread"
    __table_args__ = (
        UniqueConstraint("binding_id", "external_key", name="channel_thread_once"),
        Index("channel_thread_thread_idx", "thread_id"),  # a run's reply finds its Slack thread; deleting a thread
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    binding_id: Mapped[str] = mapped_column(ForeignKey("channel_binding.id", ondelete="CASCADE"))
    external_key: Mapped[str] = mapped_column(Text)  # slack: "<team>:<channel>:<thread ts>"
    thread_id: Mapped[str] = mapped_column(ForeignKey("thread.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(Text)  # where replies go (a Slack channel id)
    thread_ts: Mapped[str] = mapped_column(Text)  # the thread replies go in
    started_by: Mapped[str] = mapped_column(Text)  # the Slack user who started it (approving one's own runs)
    noticed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)  # AI notice shown
    created_at: Mapped[datetime] = _now()


class ChannelReply(Base):
    """One message to post to a chat app (HELP-5a), an outbox (services/outbox.py): a run's answer, a question it
    asks or an approval with its buttons, rendered and encrypted with the organisation's data key by the server the
    run ended on, then sent at least once by whichever server claims it."""

    __tablename__ = "channel_reply"
    __table_args__ = (
        CheckConstraint("status IN ('pending','delivered','failed')", name="channel_reply_status"),
        Index(
            "channel_reply_due_idx",
            "next_at",
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index("channel_reply_binding_idx", "binding_id"),
        Index("channel_reply_org_idx", "org_id"),  # deleting an organisation
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    binding_id: Mapped[str] = mapped_column(ForeignKey("channel_binding.id", ondelete="CASCADE"))
    run_id: Mapped[str | None] = mapped_column(String)  # no foreign key: retention deletes runs
    message: Mapped[bytes] = mapped_column(LargeBinary)  # encrypted JSON: where (channel, thread, ts) and what
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"), default=0)
    next_at: Mapped[datetime] = _now()
    last_status: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


class StoredFile(Base):
    """A file a person attached to a run (G-5): uploaded in the Run tab, through a share link, or sent inline to the
    API. Runs carry a reference (`agentcanvas/ir/files.py`), never the bytes; the bytes are read from here when a
    model is shown the file. Deleted with its project, or by the retention job once no run has used it for as long
    as the organisation keeps conversations."""

    __tablename__ = "stored_file"
    __table_args__ = (
        Index("stored_file_project_idx", "project_id", "last_used_at"),
        Index("stored_file_deployment_idx", "deployment_id"),  # deleting a deployment (cascade)
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # fil_<ulid>
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)  # the uploader's file name, without any folder
    media_type: Mapped[str] = mapped_column(Text)  # what the content is (sniffed), not what the uploader said
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(Text)
    # the bytes, or NULL when they are in the blob store under `blob_key` (OPS-5a, agentcanvas/storage/blob.py)
    data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    blob_key: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, server_default=text("'upload'"), default="upload")  # upload|share|api
    # a share link's visitor (S23): only the visitor who uploaded it may use it, and only on that link
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    visitor_hash: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    last_used_at: Mapped[datetime] = _now()


class ShareThread(Base):
    """A conversation a visitor of a share link started: only that visitor (holding the visitor secret whose hash
    is kept here) continues it, and only through the link it was started on."""

    __tablename__ = "share_thread"
    thread_id: Mapped[str] = mapped_column(ForeignKey("thread.id", ondelete="CASCADE"), primary_key=True)
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"), index=True)
    visitor_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    # what the visitor saw, so a reload brings the conversation back (G-15): [{role, text, run_id?, ...}]
    transcript: Mapped[list[Any]] = mapped_column(SealedJson, server_default=text("'[]'"), default=list)
    closed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)  # "New conversation"


class Thread(Base):
    __tablename__ = "thread"
    __table_args__ = (
        CheckConstraint("status IN ('idle','running','interrupted','error')", name="thread_status"),
        Index("thread_workflow_idx", "workflow_id", "updated_at"),
        Index("thread_updated_idx", "updated_at"),
        Index("thread_created_idx", "created_at", "id"),  # the Conversations list, newest first
        Index("thread_workflow_created_idx", "workflow_id", "created_at", "id"),
        Index("thread_deployment_idx", "deployment_id"),  # deleting a deployment (SET NULL), the kill switch
        # an end user's conversations (E-7: erasure and export requests)
        Index("thread_end_user_idx", "end_user", postgresql_where=text("end_user IS NOT NULL"),
              sqlite_where=text("end_user IS NOT NULL")),
    )  # fmt: skip
    id: Mapped[str] = mapped_column(String, primary_key=True)  # == LangGraph thread_id
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployment.id", ondelete="SET NULL"))
    title: Mapped[str | None] = mapped_column(SealedText)  # the first words of its first message
    status: Mapped[str] = mapped_column(Text, server_default=text("'idle'"), default="idle")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )
    # a paused run of a framework without its own checkpoints (runtime/paused.py), as that framework's JSON
    paused_state: Mapped[str | None] = mapped_column(SealedText)
    # the deployment API's end user ("api:<deployment>:<user_id>") who started it, when the caller named one
    end_user: Mapped[str | None] = mapped_column(Text)
    # OPS-12: when its checkpoints were last cut to the latest one (AGENTCANVAS_CHECKPOINT_PRUNE_DAYS); NULL = never
    pruned_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # it only shows what it would do: "test", "shadow" and "dry_run", joined with "+" (runtime/previews.py). Whatever
    # continues it does the same; NULL = its runs act
    preview: Mapped[str | None] = mapped_column(Text)


class Run(Base):
    __tablename__ = "run"
    __table_args__ = (
        CheckConstraint("mode IN ('normal','debug')", name="run_mode"),
        CheckConstraint("status IN ('running','success','interrupted','error','cancelled')", name="run_status"),
        Index("run_thread_idx", "thread_id", "started_at"),
        # the run queue and the heartbeat read only runs in flight
        Index(
            "run_live_idx",
            "queued",
            "priority",
            postgresql_where=text("status = 'running'"),
            sqlite_where=text("status = 'running'"),
        ),
        Index("run_started_idx", "started_at"),  # the spending report's period
        Index("run_version_idx", "workflow_version_id"),  # deleting a version (SET NULL)
        # OPS-12: the finished runs whose content is still in the row, oldest first (services/run_archive.py)
        Index(
            "run_archive_idx",
            "ended_at",
            postgresql_where=text("archived_at IS NULL AND ended_at IS NOT NULL"),
            sqlite_where=text("archived_at IS NULL AND ended_at IS NOT NULL"),
        ),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("thread.id", ondelete="CASCADE"))
    workflow_version_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_version.id", ondelete="SET NULL"))
    ir_hash: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text, server_default=text("'normal'"), default="normal")
    status: Mapped[str] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=text("0"), default=Decimal(0))
    # S26 model gateway: model answers taken from the answer cache, and model calls a backup model answered
    cache_hits: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    fallbacks: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    trace_url: Mapped[str | None] = mapped_column(Text)
    # run context (Runtime.context) — resumes reuse it: LangGraph does not checkpoint the context, and a
    # reviewer resuming someone else's run must not become the run's user (per-user memory namespaces)
    context: Mapped[dict[str, Any] | None] = mapped_column(SealedJson)
    # FR-X-13 cassette of a fresh run: its input, each model resource's replies, status, route and output
    recording: Mapped[dict[str, Any] | None] = mapped_column(SealedJson)
    # G-10: the run's events, compact (`runtime/trajectory.py`): the trajectory view once they left memory
    events: Mapped[list[Any] | None] = mapped_column(SealedJson)
    # a deployment run's answer and the pauses it ended with, whole: what its caller reads later, on any server.
    # Deferred: only the run's result reads them
    output: Mapped[dict[str, Any] | None] = mapped_column(SealedJson, deferred=True)
    interrupts: Mapped[list[Any] | None] = mapped_column(SealedJson, deferred=True)
    # FR-X-10: stopped by a server shutdown before it finished; the next instance continues the thread
    handover: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    # someone asked to stop it (Stop, Delete conversation, the F-5 kill switch), maybe on another instance: the one
    # running it stops it at the next heartbeat, with `stop_reason` (NULL before it was kept: the kill switch's)
    stop_requested: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    stop_reason: Mapped[str | None] = mapped_column(Text)
    # the run queue (with a concurrent-run limit): 1 high, 0 normal, -1 low; `queued` while it waits for a slot
    priority: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"), default=0)
    queued: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    # a waiting run's start arguments (its input, an answer, debug options): no checkpoint holds them before it takes
    # a slot, so a hand-over starts it again with these; emptied when it takes its slot
    pending: Mapped[dict[str, Any] | None] = mapped_column(SealedJson)
    # its place among runs of its priority (oldest first): the id of the run it continues, for a hand-over; else
    # empty, and its own id counts
    queue_key: Mapped[str | None] = mapped_column(Text)
    # how many events led to it (an event handler's run): a hand-over continues it at the same depth
    event_depth: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"), default=0)
    # how many times continuing it failed for a passing reason (the hand-over gives up after a few)
    handover_attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"), default=0)
    # the trigger that started it (no foreign key: deleting a trigger keeps its runs): a hand-over keeps it, so the run
    # is still its trigger's (its result messages; a waiting run is admitted again as the trigger would be now)
    trigger_id: Mapped[str | None] = mapped_column(String)
    # S12: refreshed while the run's instance is alive; a running run without a fresh heartbeat lost its instance
    heartbeat_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # S13: what the deployment API caller tagged the run with (online evaluator filters, annotation rules)
    labels: Mapped[dict[str, Any] | None] = mapped_column(Json)
    # the runner's origin: "user", "test" (experiments, test cases, Copilot test runs), … NULL before it was kept
    origin: Mapped[str | None] = mapped_column(Text)
    # the models that answered it ("provider:model", sorted), so its scores can be counted for them (AIQ-06b,
    # services/model_stats.py); NULL before it was kept, or when no model answered
    models: Mapped[list[Any] | None] = mapped_column(Json)
    # to the millisecond on SQLite too: how long a run took, and a canary's response times, count from here
    started_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=_Moment(), server_default=text("CURRENT_TIMESTAMP"), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # OPS-12: the blob of a finished run whose events and recording AGENTCANVAS_RUN_ARCHIVE_DAYS moved out of the row
    # (services/run_archive.py; `events` and `recording` are NULL then, and `hydrate` reads them back)
    archive_key: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class RunEvent(Base):
    """One event of a run, kept for a moment so that any server can stream it (OPS-2b, runtime/event_stream.py): the
    run's server writes its events here in small batches as they happen (masked, as every stream gets them), and a
    server that does not run it follows them from here. The last row of a run marks the end of its stream. Rows go a
    while after the run ended (AGENTCANVAS_RUN_EVENTS_KEEP_S); the run's own row keeps what lasts (`Run.events`)."""

    __tablename__ = "run_event"
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    payload: Mapped[dict[str, Any]] = mapped_column(SealedJson)
    created_at: Mapped[datetime] = _now()


class RunCallback(Base):
    """A deployment run's completion callback (E-2): the caller's `callback_url`, sent the run's result once it ended,
    signed with the deployment's callback secret and tried again with growing pauses until it answers 2xx. Every
    server delivers due ones; a conditional update gives each attempt to exactly one."""

    __tablename__ = "run_callback"
    __table_args__ = (
        CheckConstraint("status IN ('pending','delivered','failed')", name="run_callback_status"),
        # the delivery job reads only callbacks still to send
        Index(
            "run_callback_due_idx",
            "next_at",
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index("run_callback_deployment_idx", "deployment_id"),  # deleting a deployment (cascade)
    )
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), primary_key=True)
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"), default=0)
    next_at: Mapped[datetime] = _now()  # not before: the next attempt (or the end of the current one's lease)
    last_status: Mapped[int | None] = mapped_column(Integer)  # the HTTP status of the last attempt
    last_error: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


class SpendArchive(Base):
    """What the runs of deleted conversations spent (retention, or deleted by hand), per workflow, UTC hour, deployment
    and person, so day and month budgets and the spending report still count it. Written by `delete_thread_rows`;
    it goes with its workflow. '' is no deployment or no person."""

    __tablename__ = "spend_archive"
    __table_args__ = (Index("spend_archive_hour_idx", "hour"),)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), primary_key=True)
    hour: Mapped[datetime] = mapped_column(UtcDateTime(), primary_key=True)  # when the runs started, to the hour
    deployment_id: Mapped[str] = mapped_column(String, primary_key=True, default="")
    person: Mapped[str] = mapped_column(String, primary_key=True, default="")  # who started the conversation
    runs: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    tokens_in: Mapped[int] = mapped_column(BigInteger, server_default=text("0"), default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, server_default=text("0"), default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(14, 6), server_default=text("0"), default=Decimal(0))
    cache_hits: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    fallbacks: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)


class ModelSpend(Base):
    """What model calls outside runs spent, per project, UTC hour and kind: the Copilot's answers ("copilot"), AI
    judges scoring runs, experiments and evaluator tests ("judge"), model rerankers of knowledge searches outside
    runs ("rerank", AIQ-07) and models writing dataset examples ("dataset", AIQ-08c). Spending caps and the spending
    report count it with the runs; it goes with its project."""

    __tablename__ = "model_spend"
    __table_args__ = (Index("model_spend_hour_idx", "hour"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), primary_key=True)
    hour: Mapped[datetime] = mapped_column(UtcDateTime(), primary_key=True)
    kind: Mapped[str] = mapped_column(String, primary_key=True)  # "copilot" | "judge" | "rerank" | "dataset"
    calls: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    tokens_in: Mapped[int] = mapped_column(BigInteger, server_default=text("0"), default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, server_default=text("0"), default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(14, 6), server_default=text("0"), default=Decimal(0))


class ModelStat(Base):
    """How an organisation's model calls went, per UTC day and model (AIQ-06b, services/model_stats.py): how many
    calls runs made and how long they took. Routing by speed reads it ("fastest"); quality comes from run scores.
    Shadow runs of a rollout are not counted. Rows older than `model_stats.KEEP_DAYS` are deleted."""

    __tablename__ = "model_stat"
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    model: Mapped[str] = mapped_column(Text, primary_key=True)  # provider:model
    calls: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    # of those, the calls whose duration is known (LangGraph runs measure it), and their durations together
    timed: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    latency_ms: Mapped[int] = mapped_column(BigInteger, server_default=text("0"), default=0)


class RunDigest(Base):
    """A project's weekly run digest (F-11): what the week's runs did (failure groups, spend, latency, the most
    flagged runs), made once per project and UTC week (Monday to Monday) by whichever server inserts it first: the
    unique key is the claim. It goes with its project; digests older than a year are deleted."""

    __tablename__ = "run_digest"
    __table_args__ = (
        UniqueConstraint("project_id", "week_start", name="run_digest_once"),
        Index("run_digest_week_idx", "week_start"),  # deleting old ones
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    week_start: Mapped[datetime] = mapped_column(UtcDateTime())
    summary: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = _now()


class RunSearch(Base):
    """G-10: a finished run's input and answer, embedded for "find conversations where …". One row per run; it goes
    with its run (retention, deleting the conversation or the workflow). `model` is the embedding model that made
    the vector: a search ranks only the rows of the project's current model, `reindex` redoes the others."""

    __tablename__ = "run_search"
    __table_args__ = (Index("run_search_project_idx", "project_id", "created_at"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), unique=True)
    thread_id: Mapped[str] = mapped_column(Text, index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(SealedText)
    vector: Mapped[bytes | None] = mapped_column(LargeBinary)  # float32, little-endian
    model: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class Presence(Base):
    """G-4: a tab of the editor that has a workflow open (a session), refreshed by its heartbeat. Rows older than the
    TTL (`services/presence.py`) are not shown and are deleted by later heartbeats; the workflow's deletion takes
    them with it."""

    __tablename__ = "presence"
    __table_args__ = (Index("presence_seen_idx", "workflow_id", "seen_at"),)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), primary_key=True)
    session_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text)
    selected: Mapped[str | None] = mapped_column(Text)  # the block (node or resource id) the tab has selected
    version: Mapped[int | None] = mapped_column(Integer)  # the workflow version the tab has
    seen_at: Mapped[datetime] = _now()


class InterruptTask(Base):
    __tablename__ = "interrupt_task"
    __table_args__ = (
        CheckConstraint("kind IN ('tool_approval','approval','input','timer')", name="interrupt_kind"),
        # withdrawn: the conversation moved past the question (a state edit, a replay, a new message): unanswerable
        CheckConstraint("status IN ('pending','decided','expired','cancelled','withdrawn')", name="interrupt_status"),
        Index("interrupt_pending_idx", "status", "created_at"),
        Index("interrupt_thread_idx", "thread_id"),  # deleting a conversation or a run (cascade, retention)
        Index("interrupt_run_idx", "run_id"),
        # what the notifier escalates next (a step's own "escalate after"): only items that have such a time
        Index(
            "interrupt_escalate_idx",
            "escalate_at",
            postgresql_where=text("escalate_at IS NOT NULL"),
            sqlite_where=text("escalate_at IS NOT NULL"),
        ),
        # what the timer job wakes next (services/timers.py): only Wait steps still waiting
        Index(
            "interrupt_due_idx",
            "due_at",
            postgresql_where=text("status = 'pending' AND due_at IS NOT NULL"),
            sqlite_where=text("status = 'pending' AND due_at IS NOT NULL"),
        ),
        # the event waits an event of one type may wake (services/events.py)
        Index(
            "interrupt_event_idx",
            "wait_event",
            postgresql_where=text("status = 'pending' AND wait_event IS NOT NULL"),
            sqlite_where=text("status = 'pending' AND wait_event IS NOT NULL"),
        ),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # LangGraph interrupt id
    thread_id: Mapped[str] = mapped_column(ForeignKey("thread.id", ondelete="CASCADE"))
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"))
    canvas_node_id: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(SealedJson)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    # who may decide (services/approvers.py): the step's `approvers` setting as it was when the run paused, and the
    # role the item was escalated to when nobody decided in time
    approvers: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    assignee_role: Mapped[str | None] = mapped_column(Text)
    # the person whose run asked (a resumed run keeps the first one): with self-approval off, not the one to decide.
    # A plain id, not a foreign key: it is a record of who asked, kept as it was.
    requested_by: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[dict[str, Any] | None] = mapped_column(SealedJson)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # which announcement of it the notifier claimed (services/notifier.py): NULL not yet, "waiting" (or "off": its
    # organisation sends none, "quiet": a draft run its starter watches, "timer": a Wait step, nobody to tell)
    noticed: Mapped[str | None] = mapped_column(Text)
    # escalation (services/notifier.py): when its step's "escalate after" runs out (NULL: at the approval expiry, if
    # the step escalates at all), and when it was escalated to `assignee_role` (its expiry counts from then)
    escalate_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    escalated_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # when the notifier claimed its reminder before it expires or escalates (cleared by an escalation: the new
    # deadline gets its own)
    reminded_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # a Wait step (kind "timer", services/timers.py): when it is due (an event wait's timeout), the event type and key
    # that wake it sooner, and until when one server holds it while it starts the run that continues
    due_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    wait_event: Mapped[str | None] = mapped_column(Text)
    wait_key: Mapped[str | None] = mapped_column(Text)
    claimed_until: Mapped[datetime | None] = mapped_column(UtcDateTime())


class ApprovalNotice(Base):
    """One notification about an Inbox item to send on one channel (an outbox, services/notifier.py): claimed by one
    server at a time, retried with backoff until it is sent or gives up."""

    __tablename__ = "approval_notice"
    __table_args__ = (
        CheckConstraint("status IN ('pending','sent','failed','dropped')", name="approval_notice_status"),
        Index("approval_notice_due_idx", "status", "next_at"),
        Index("approval_notice_interrupt_idx", "interrupt_id"),
        Index("approval_notice_org_idx", "org_id"),  # deleting an organisation
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    interrupt_id: Mapped[str] = mapped_column(ForeignKey("interrupt_task.id", ondelete="CASCADE"))
    event: Mapped[str] = mapped_column(Text)  # waiting | escalated | reminder
    # email | slack | teams | webhook, or personal: the approvers who asked to be told (`preferences.approval_email`)
    channel: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    next_at: Mapped[datetime] = _now()  # due from then; a claim moves it on by a lease
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class DigestNotice(Base):
    """One weekly run digest to send on one channel (F-11), an outbox like `ApprovalNotice`: claimed by one server
    at a time, retried with backoff until it is sent or gives up."""

    __tablename__ = "digest_notice"
    __table_args__ = (
        CheckConstraint("status IN ('pending','sent','failed','dropped')", name="digest_notice_status"),
        Index("digest_notice_due_idx", "status", "next_at"),
        Index("digest_notice_digest_idx", "digest_id"),
        Index("digest_notice_org_idx", "org_id"),  # deleting an organisation
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    digest_id: Mapped[str] = mapped_column(ForeignKey("run_digest.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(Text)  # email | slack | webhook
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    next_at: Mapped[datetime] = _now()  # due from then; a claim moves it on by a lease
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class OrgNotifier(Base):
    """Where an organisation's approval notifications go (Settings > Organisation > Notifications). The Slack and
    Teams addresses and the webhook's signing secret are encrypted with the organisation's data key, like project
    secrets. A new organisation starts with `email` on (`new_org_notifier`); one from before that has no row, or its
    own choice, and keeps it."""

    __tablename__ = "org_notifier"
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True)
    email: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    email_to: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    webhook_url: Mapped[str | None] = mapped_column(Text)
    slack_url: Mapped[bytes | None] = mapped_column(LargeBinary)  # encrypted: the address holds Slack's token
    teams_url: Mapped[bytes | None] = mapped_column(LargeBinary)  # encrypted: a Teams workflow webhook, likewise
    webhook_secret: Mapped[bytes | None] = mapped_column(LargeBinary)  # encrypted: signs what the webhook gets
    # each project's weekly run digest goes to the same channels too (an organisation's opt-in)
    digest: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    # approval notifications carry Approve and Deny links (services/approval_links.py; an organisation's opt-in)
    actions: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


def new_org_notifier(org_id: str) -> OrgNotifier:
    """What a new organisation starts with (FIX-11): the people who may decide are told by e-mail, as soon as the
    server has a mail server. Everything else (Slack, Teams, a webhook, links that decide, digests) is a choice."""
    return OrgNotifier(org_id=org_id, email=True, email_to=[], digest=False, actions=False)


class A2AReply(Base):
    """What a remote A2A agent answered one step so far (`adapters/langchain/interop.py`): a step paused for the
    agent's question continues on the same remote task, on any replica and after a restart (G-9)."""

    __tablename__ = "a2a_reply"
    thread_id: Mapped[str] = mapped_column(ForeignKey("thread.id", ondelete="CASCADE"), primary_key=True)
    step: Mapped[str] = mapped_column(Text, primary_key=True)  # checkpoint namespace | canvas node id
    replies: Mapped[list[Any]] = mapped_column(SealedJson, server_default=text("'[]'"), default=list)
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class ContentSealProgress(Base):
    """How far the run content backfill got (SEC-8, `python -m agentcanvas.security.run_content seal`): per table, or
    table and organisation, the primary key of the last row it looked at (JSON), so a stopped one goes on from there."""

    __tablename__ = "content_seal_progress"
    name: Mapped[str] = mapped_column(Text, primary_key=True)  # "<table>" or "<table>@<organisation>"
    last_key: Mapped[str | None] = mapped_column(Text)
    done: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    sealed: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    updated_at: Mapped[datetime] = _now()


class AnswerCacheRow(Base):
    """A model answer kept by the gateway's answer cache (`adapters/langchain/answer_cache.py`), shared by replicas."""

    __tablename__ = "answer_cache"
    __table_args__ = (Index("answer_cache_expires_idx", "project_id", "expires_at"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String, primary_key=True)  # the request's hash
    answer: Mapped[dict[str, Any]] = mapped_column(SealedJson)  # the AIMessage
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())


def _per_environment(table: str) -> tuple[Index, Index, Index]:
    """One name per project for every environment (`environment` NULL), and one per environment that overrides it
    (DEV-2): two partial unique indexes, and the project's index a deleted project's cascade reads."""
    every, one = text("environment IS NULL"), text("environment IS NOT NULL")
    return (
        Index(f"{table}_name_default", "project_id", "name", unique=True, postgresql_where=every, sqlite_where=every),
        Index(f"{table}_name_env", "project_id", "environment", "name", unique=True, postgresql_where=one,
              sqlite_where=one),
        Index(f"{table}_project_idx", "project_id"),
    )  # fmt: skip


class Secret(Base):
    """A project secret (M5-T6). `environment` NULL: every environment's value; a name: that environment's own value,
    which deployment and trigger runs there use instead (DEV-2, `ProjectRegistry.secrets_for`)."""

    __tablename__ = "secret"
    __table_args__ = _per_environment("secret")
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    environment: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    # the value, encrypted; NULL for a reference (the value is read from a secret manager, never stored)
    ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # encrypted with the organisation's data key; false = written before envelope encryption (S10 and earlier)
    org_key: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    # where the value is read from (SEC-7b, services/secret_refs.py): vault://, azurekv://, awssm:// or gcpsm://
    reference: Mapped[str | None] = mapped_column(Text)
    # remind to rotate it this many days after `last_rotated_at` (NULL: the organisation's rotation_reminder_days)
    rotate_after_days: Mapped[int | None] = mapped_column(Integer)
    last_rotated_at: Mapped[datetime | None] = mapped_column(UtcDateTime())  # the value last set (NULL: created_at)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class Connection(Base):
    """An action connection of a project (HELP-1a, services/actions.py): where a flow step that acts sends from, e.g.
    an SMTP server (`kind` "smtp") or how to sign in to a web API ("http_auth"). `config` holds what may be shown;
    the secret part (a password, a token) is in `secret_enc`, encrypted with the organisation's data key."""

    __tablename__ = "connection"
    __table_args__ = _per_environment("connection")
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    # NULL: every environment's; a name: that environment's own connection of this name (DEV-2)
    environment: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    config: Mapped[dict[str, Any]]
    secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)  # encrypted JSON {field: value}
    # untested | ok | failed: how its last test went (`status_detail` says why it failed)
    status: Mapped[str] = mapped_column(Text, server_default=text("'untested'"), default="untested")
    status_detail: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class Variable(Base):
    """A project variable (DEV-2): a plain setting that differs between environments, such as a CRM's address.
    Blocks refer to it as {"$var": "CRM_URL"}; unlike a secret its value is shown. `environment` NULL: every
    environment's value; a name: that environment's own."""

    __tablename__ = "project_variable"
    __table_args__ = _per_environment("project_variable")
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    environment: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class Prompt(Base):
    """A project's saved prompt (AIQ-10): text that blocks' prompt settings take by name (`Node.prompts`), kept as
    numbered versions that never change. `labels` points names (production, staging ...) at version numbers; every
    prompt also has "latest", its newest version, which is not stored. A test run of a draft reads the version its
    block's label points at; publishing copies that text into the block, so published versions never change."""

    __tablename__ = "prompt"
    __table_args__ = (UniqueConstraint("project_id", "name", name="prompt_name"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    labels: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    latest: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)  # its newest version's number
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class PromptVersion(Base):
    """One version of a saved prompt: its text as it was saved, with a note on what changed. Never edited."""

    __tablename__ = "prompt_version"
    __table_args__ = (UniqueConstraint("prompt_id", "number", name="prompt_version_number"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    prompt_id: Mapped[str] = mapped_column(ForeignKey("prompt.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    text: Mapped[str] = mapped_column(Text)  # after every use of sqlalchemy's text() in this class: it shadows it
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()


class DataTable(Base):
    """A project's table (HELP-1b): rows that Add row steps write, like a simple spreadsheet. People see it on the
    Tables page and download it as CSV; builders make, rename, empty and delete tables. A step that names a table the
    project does not have yet makes it with its first row. `columns` is the order shown (a step's new column is added
    at the end)."""

    __tablename__ = "data_table"
    __table_args__ = (UniqueConstraint("project_id", "name", name="data_table_name"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    columns: Mapped[list[Any]] = mapped_column(Json, default=list)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class DataRow(Base):
    """A row of a project's table: column -> text. `run_id` and `step` say which run and step added it (none for a
    row added by hand); a run deleted later leaves its rows."""

    __tablename__ = "data_row"
    __table_args__ = (Index("data_row_table_idx", "table_id", "created_at"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    table_id: Mapped[str] = mapped_column(ForeignKey("data_table.id", ondelete="CASCADE"))
    values: Mapped[dict[str, Any]]
    run_id: Mapped[str | None] = mapped_column(Text)
    step: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class Dataset(Base):
    """Examples to evaluate a workflow on (FR-EVAL-02). Every change makes a new immutable `DatasetVersion`;
    experiments pin the version they ran on."""

    __tablename__ = "dataset"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    # S13: the LangSmith dataset it is synced with {dataset_id, name, url, pushed_version, pulled_version, synced_at}
    langsmith: Mapped[dict[str, Any] | None] = mapped_column(Json)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class DatasetVersion(Base):
    __tablename__ = "dataset_version"
    __table_args__ = (UniqueConstraint("dataset_id", "number", name="dataset_version_number"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("dataset.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    # [{id, input, context, reference, trajectory, split, metadata}] — the whole set, so a version never changes
    examples: Mapped[list[Any]]
    # counted when the version is written, so lists and the version history never load the examples to count them
    example_count: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    splits: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)  # split -> count
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class Evaluator(Base):
    """How runs of a workflow are scored (FR-EVAL-03); kinds and configs in `agentcanvas.evaluation`."""

    __tablename__ = "evaluator"
    __table_args__ = (UniqueConstraint("workflow_id", "name", name="evaluator_name"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    config: Mapped[dict[str, Any]]
    threshold: Mapped[float | None] = mapped_column(Float)  # passes at score >= threshold; None = kind default
    # AIQ-08b: its last calibration against people's labels (services/calibration.py): agreement, kappa, confusion,
    # the label source and a fingerprint of the settings that scored; None: never calibrated
    calibration: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class KnowledgeBase(Base):
    """Documents a workflow can search (S24 Knowledge Studio). `version` grows with every change, so each
    instance's search cache knows when to reload."""

    __tablename__ = "knowledge_base"
    __table_args__ = (UniqueConstraint("project_id", "name", name="knowledge_base_name"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    embedding: Mapped[dict[str, Any]]  # {"model": "builtin" | "<provider>:<model>", "base_url"?, "api_key"?}
    chunking: Mapped[dict[str, Any]]  # {"strategy", "size", "overlap"}
    stale: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    version: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    # web re-crawl (G-6): {"every_hours", "sitemaps": {sitemap url: [page urls]}, "last": {at, added, updated, ...}}
    recrawl: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    crawled_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)  # claimed by the crawl job
    # the reranker its searches reorder their passages with (AIQ-07): {"kind": "model", "model"} or {"kind": "http",
    # "url", "format", "model"?, "api_key"?: {"$secret"}}; None: the search's own order
    rerank: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class KnowledgeMiss(Base):
    """A question a Search knowledge step of a run found nothing for (no passage above its minimum score, AIQ-07):
    the knowledge base's unanswered-questions report. Deleted with its run, so it is kept as long as the run is."""

    __tablename__ = "knowledge_miss"
    __table_args__ = (Index("knowledge_miss_kb", "kb_id", "created_at"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_base.id", ondelete="CASCADE"))
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), index=True)
    query: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class KnowledgeSource(Base):
    """A folder (Google Drive) or bucket prefix (S3) a knowledge base keeps in step with (COMP-6): its documents are
    added, replaced and removed as the files there are (`services/knowledge_sync.py`). `config` names the folder, or
    the bucket and the project secrets holding its keys, never a key itself. A sync is claimed by moving `claimed_at`
    forward; `synced_at` is when the last one ended (`last`: what it did)."""

    __tablename__ = "knowledge_source"
    __table_args__ = (
        Index("knowledge_source_kb", "kb_id"),
        CheckConstraint("service_access IN ('everyone','all')", name="knowledge_source_service_access"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_base.id", ondelete="CASCADE"))
    connector: Mapped[str] = mapped_column(Text)  # a connector id with a knowledge section (google_drive), or s3
    name: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    config: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    every_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None: synced by hand only
    cursor: Mapped[Any] = mapped_column(Json, nullable=True)  # a provider's change cursor (sources that list deltas)
    # COMP-8: each document keeps who may read its file there (`knowledge_document.acl`), refreshed at every sync;
    # `service_access`: what runs no person started find (`everyone`: files everyone may read; `all`: every file)
    mirror_permissions: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    service_access: Mapped[str] = mapped_column(Text, server_default=text("'everyone'"), default="everyone")
    last: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_document"
    __table_args__ = (Index("knowledge_document_source", "source_id", "external_id", unique=True),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_base.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)  # upload | url | text | synced
    url: Mapped[str | None] = mapped_column(Text)
    # the extracted text, pages separated by form feeds, kept so a change of chunking re-chunks without the file
    content: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    sha256: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    status: Mapped[str] = mapped_column(Text, server_default=text("'ready'"), default="ready")  # ready | error
    error: Mapped[str | None] = mapped_column(Text)
    chunks: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()
    # a synced document (COMP-6): its source, the item's id there and its revision when it was fetched
    source_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_source.id", name="knowledge_document_source_fk", ondelete="CASCADE"), nullable=True
    )
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_rev: Mapped[str | None] = mapped_column(Text, nullable=True)
    # who may read it there (permission mirroring, COMP-8): principals (`knowledge_search.readable`); None: everyone
    acl: Mapped[Any] = mapped_column(Json, nullable=True)
    # what a search filter matches (AIQ-07): {"team": "sales", "year": 2026, "tags": ["policy", "travel"]}
    meta: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunk"
    __table_args__ = (Index("knowledge_chunk_kb", "kb_id", "doc_id", "ordinal"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_base.id", ondelete="CASCADE"))
    doc_id: Mapped[str] = mapped_column(ForeignKey("knowledge_document.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(Text)
    vector: Mapped[bytes | None] = mapped_column(LargeBinary)  # float32, little-endian


class Experiment(Base):
    """A workflow run over a pinned dataset version, once per target (the draft, a version, or either with model
    or prompt overrides), and scored by evaluators (FR-EVAL-04). Targets and evaluators are snapshots taken at
    creation, so later edits never change what an experiment measured."""

    __tablename__ = "experiment"
    __table_args__ = (
        CheckConstraint("status IN ('running','done','cancelled','error')", name="experiment_status"),
        Index("experiment_status_idx", "status", "heartbeat_at"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("dataset.id", ondelete="CASCADE"))
    dataset_version: Mapped[int] = mapped_column(Integer)
    split: Mapped[str | None] = mapped_column(Text)
    # [{label, version, version_id, overrides, ir}] — `ir` is the exact workflow each target runs
    targets: Mapped[list[Any]]
    evaluators: Mapped[list[Any]]  # [{name, kind, config, threshold}]
    concurrency: Mapped[int] = mapped_column(Integer, server_default=text("4"), default=4)
    # F-6: how many times each example runs per target (pass@k, pass^k, flaky examples)
    repetitions: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    # the project's workspace head when it started: workspace code changes behaviour without changing the IR
    workspace_commit: Mapped[str | None] = mapped_column(Text)
    # S13 FR-EVAL-07: a simulated user drives each example as a conversation (services/simulation.py)
    simulation: Mapped[dict[str, Any] | None] = mapped_column(Json)
    # N2: a red-team run's coverage, written by the server when it makes the attacks (services/red_teaming.py), never
    # by a request: {attacks: {example id: category}, judge, attacker, skipped}. None: not started as one, or before
    red_team: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    status: Mapped[str] = mapped_column(Text, server_default=text("'running'"), default="running")
    error: Mapped[str | None] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(Text)  # the instance working on it (S13); taking over changes it
    # refreshed by the instance working on it; a running experiment without a fresh heartbeat is taken over
    heartbeat_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()
    ended_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class ExperimentResult(Base):
    """One example run for one target of an experiment, with its scores."""

    __tablename__ = "experiment_result"
    __table_args__ = (
        CheckConstraint("status IN ('pending','running','done')", name="experiment_result_status"),
        UniqueConstraint("experiment_id", "target", "example_id", "repetition", name="experiment_result_example"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiment.id", ondelete="CASCADE"), index=True)
    target: Mapped[int] = mapped_column(Integer)  # index into Experiment.targets
    example_id: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)  # the example's place in the dataset version
    repetition: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)  # which run of the example
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    run_id: Mapped[str | None] = mapped_column(Text)
    thread_id: Mapped[str | None] = mapped_column(Text)
    run_status: Mapped[str | None] = mapped_column(Text)  # success / interrupted / error / cancelled / timeout
    error: Mapped[str | None] = mapped_column(Text)
    output: Mapped[dict[str, Any] | None] = mapped_column(SealedJson)
    trajectory: Mapped[list[Any] | None] = mapped_column(SealedJson)
    scores: Mapped[list[Any] | None] = mapped_column(Json)  # [{evaluator, score, passed, comment}]
    tokens_in: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    cost_usd: Mapped[float] = mapped_column(Float, server_default=text("0"), default=0.0)
    latency_ms: Mapped[int | None] = mapped_column(Integer)


class ReleaseGate(Base):
    """FR-EVAL-05: publishing this workflow to `environment` must pass an evaluation on `dataset_id` first."""

    __tablename__ = "release_gate"
    __table_args__ = (UniqueConstraint("workflow_id", "environment", name="release_gate_environment"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    environment: Mapped[str] = mapped_column(Text)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("dataset.id", ondelete="CASCADE"))
    min_scores: Mapped[dict[str, Any]]  # evaluator name -> minimum mean score; empty: every evaluator, its threshold
    max_regression: Mapped[float | None] = mapped_column(Float)  # largest allowed drop in pass rate vs. live
    # S13: what the gate measures with, fixed when an admin saves it (null on gates saved before: the latest
    # dataset version and the evaluators' current settings)
    dataset_version: Mapped[int | None] = mapped_column(Integer)
    evaluators: Mapped[list[Any] | None] = mapped_column(Json)  # [{name, kind, config, threshold}]
    # AIQ-05: a red-team run of this exact workflow must have held at least `red_team_min` of its attacks within the
    # last `red_team_days` days (both null: no red-team condition)
    red_team_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    red_team_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # N2: what that run must have covered (null: anything): the categories, how many scored attacks of each (without
    # categories: in all), and a judge ("any", or the provider:model it must be)
    red_team_categories: Mapped[list[Any] | None] = mapped_column(Json, nullable=True)
    red_team_min_attacks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    red_team_judge: Mapped[str | None] = mapped_column(Text, nullable=True)
    # AIQ-08b: every AI judge the gate measures with must be calibrated with its settings, with kappa at least this
    # (null: no calibration condition)
    judge_min_kappa: Mapped[float | None] = mapped_column(Float, nullable=True)
    # N6: on how many labelled runs (null: calibration.MIN_RUNS), and how old it may be (null: any age)
    judge_min_labels: Mapped[int | None] = mapped_column(Integer, nullable=True)
    judge_max_age_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # N6: compare the lower end of the 95% interval, not the estimate itself (services/stats.py)
    use_lower_bound: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    updated_at: Mapped[datetime] = _now()


class RedTeamSchedule(Base):
    """A red-team run of a deployment's live version on a cron schedule (AIQ-05), polled by the cron scheduler
    (`services/red_teaming.py`). `config` holds the attack settings (categories, attacks each, judge, policy, input
    field); `last_fired` the minute it last claimed, as a cron trigger's; `experiment_id` the run it waits for, whose
    share of attacks held below `min_held` opens an eval alert on the deployment (kind `red_team`)."""

    __tablename__ = "red_team_schedule"
    __table_args__ = (
        Index("red_team_schedule_workflow", "workflow_id"),
        Index("red_team_schedule_deployment", "deployment_id"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    schedule: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text, server_default=text("'UTC'"), default="UTC")
    config: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    min_held: Mapped[float] = mapped_column(Float, server_default=text("1.0"), default=1.0)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    last_fired: Mapped[str | None] = mapped_column(Text, nullable=True)
    experiment_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # the run in progress, not yet judged
    last: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)  # {at, experiment_id, held, ok, error}
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class GitLink(Base):
    """G-14: a workflow connected to a branch of a Git repository (pull requests out, imports back); DEV-8: on
    GitHub, GitLab, Bitbucket or Azure DevOps, their clouds or a self-managed server, with a token or a GitHub App."""

    __tablename__ = "git_link"
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), primary_key=True)
    provider: Mapped[str] = mapped_column(Text, default="github", server_default=text("'github'"))
    host: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))  # "" = the provider's cloud
    auth: Mapped[str] = mapped_column(Text, default="pat", server_default=text("'pat'"))  # pat | app (GitHub App)
    installation_id: Mapped[int | None] = mapped_column(BigInteger)  # auth app: the App's installation found
    repo: Mapped[str] = mapped_column(Text)  # owner/name (GitLab: group/…/project; Azure: org/project/repo)
    branch: Mapped[str] = mapped_column(Text)
    folder: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    token_secret: Mapped[str] = mapped_column(Text, default="GITHUB_TOKEN", server_default=text("'GITHUB_TOKEN'"))
    target: Mapped[str] = mapped_column(Text, default="local", server_default=text("'local'"))
    auto: Mapped[str] = mapped_column(Text, default="publish", server_default=text("'publish'"))  # off|publish|version
    repo_hash: Mapped[str | None] = mapped_column(Text)  # hash of the IR the branch held when we last pushed or pulled
    pr_number: Mapped[int | None] = mapped_column(Integer)
    pr_url: Mapped[str | None] = mapped_column(Text)
    last_version: Mapped[str | None] = mapped_column(Text)  # the version (or "draft") last pushed
    last_synced_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    last_error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class OnlineEvaluator(Base):
    """FR-EVAL-06: an evaluator scoring a sample of a deployment's finished runs in the background (S13)."""

    __tablename__ = "online_evaluator"
    __table_args__ = (UniqueConstraint("deployment_id", "evaluator_id", name="online_evaluator_once"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"), index=True)
    evaluator_id: Mapped[str] = mapped_column(ForeignKey("evaluator.id", ondelete="CASCADE"))
    sampling: Mapped[float] = mapped_column(Float)  # share of matching runs scored, 0-1
    filter: Mapped[dict[str, Any]]  # {"status": [..], "metadata": {key: value}}; empty: every run
    # drift rules: the mean over the last `window_minutes` below `alert_below`, or more than `alert_drop` below
    # the trailing 7-day mean, opens an alert (once `min_samples` runs were scored in the window)
    alert_below: Mapped[float | None] = mapped_column(Float)
    alert_drop: Mapped[float | None] = mapped_column(Float)
    window_minutes: Mapped[int] = mapped_column(Integer, server_default=text("60"), default=60)
    min_samples: Mapped[int] = mapped_column(Integer, server_default=text("5"), default=5)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class RunScore(Base):
    """A score given to a run after it finished: by an online evaluator, or by a person (S13)."""

    __tablename__ = "run_score"
    __table_args__ = (Index("run_score_deployment_idx", "deployment_id", "evaluator", "created_at"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"), index=True)
    thread_id: Mapped[str] = mapped_column(Text)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    evaluator: Mapped[str] = mapped_column(Text)  # the evaluator's name, or "feedback" / a rubric criterion
    source: Mapped[str] = mapped_column(Text)  # "online" | "feedback" | "annotation"
    score: Mapped[float | None] = mapped_column(Float)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    comment: Mapped[str] = mapped_column(Text, default="")
    # what scoring itself cost (an LLM judge's tokens); never added to the run's own cost
    judge_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    judge_cost_usd: Mapped[float] = mapped_column(Float, server_default=text("0"), default=0.0)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    # N5: when the run finished, which drift goes by (null: scored before this was kept, `created_at` stands in), and
    # whether a backfill scored it: past runs neither open nor resolve a drift alert
    run_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    backfilled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)


class EvalAlert(Base):
    """A drift alert of an online evaluator: open while its rule holds, resolved when it no longer does."""

    __tablename__ = "eval_alert"
    __table_args__ = (
        Index("eval_alert_open_idx", "deployment_id", "evaluator", "kind", "resolved_at"),
        # one open alert per rule, however many scoring tasks and pods see it break at once
        Index(
            "eval_alert_one_open",
            "deployment_id",
            "evaluator",
            "kind",
            unique=True,
            sqlite_where=text("resolved_at IS NULL"),
            postgresql_where=text("resolved_at IS NULL"),
        ),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    evaluator: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)  # "below" | "drop"
    message: Mapped[str] = mapped_column(Text)
    value: Mapped[float] = mapped_column(Float)  # the window mean that broke the rule
    baseline: Mapped[float | None] = mapped_column(Float)  # the trailing mean ("drop")
    created_at: Mapped[datetime] = _now()
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class OnlineJob(Base):
    """A finished deployment run waiting to be scored by online evaluators (AIQ-08a, services/online.py): written
    when the run finishes (or by a backfill), scored by a worker that claims it with a lease, so a restart loses
    none. Holds no run content: the worker reads the run's own row. Deleted with its run."""

    __tablename__ = "online_job"
    __table_args__ = (
        CheckConstraint("status IN ('pending','delivered','failed')", name="online_job_status"),
        CheckConstraint("source IN ('run','backfill')", name="online_job_source"),
        # the workers read only jobs still to score
        Index(
            "online_job_due_idx",
            "next_at",
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index("online_job_run_idx", "run_id"),  # deleting a run (cascade), a backfill's check
        Index("online_job_deployment_idx", "deployment_id"),  # deleting a deployment (cascade)
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # ojb_<ulid>
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"))
    deployment_id: Mapped[str] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    # the online evaluators that sampled the run when it was queued (one removed meanwhile is skipped)
    online_ids: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    # started with its own input (not a resume or a hand-over): its input is its own, not its conversation's first
    fresh: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    source: Mapped[str] = mapped_column(Text, server_default=text("'run'"), default="run")
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"), default=0)
    next_at: Mapped[datetime] = _now()  # not before: the next attempt (or the end of the current one's lease)
    last_status: Mapped[int | None] = mapped_column(Integer)  # unused (the outbox's HTTP status column)
    last_error: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


class CostAlert(Base):
    """A workflow's spending reached a share of its day or month budget (S26): raised once per period and share."""

    __tablename__ = "cost_alert"
    __table_args__ = (
        UniqueConstraint("workflow_id", "period", "period_start", "share", name="cost_alert_once"),
        Index("cost_alert_workflow_idx", "workflow_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    run_id: Mapped[str | None] = mapped_column(Text)  # the run whose spending crossed it
    period: Mapped[str] = mapped_column(Text)  # "day" | "month"
    period_start: Mapped[str] = mapped_column(String(10))  # UTC "2026-10-10" (day) or "2026-10" (month)
    share: Mapped[float] = mapped_column(Float)  # of the limit; 1.0 = the limit was reached and runs stop
    spent_usd: Mapped[float] = mapped_column(Float)
    limit_usd: Mapped[float] = mapped_column(Float)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class SpendCapAlert(Base):
    """An organisation's or a project's spending reached a share of its day or month cap: raised once per period and
    share, whichever run or server crossed it first."""

    __tablename__ = "spend_cap_alert"
    __table_args__ = (
        UniqueConstraint("org_id", "scope", "period", "period_start", "share", name="spend_cap_alert_once"),
        Index("spend_cap_alert_org_idx", "org_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    # "" for the organisation's cap, else the project's id (`project_id`, which goes with its project)
    scope: Mapped[str] = mapped_column(String)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str | None] = mapped_column(Text)  # the run whose spending crossed it
    period: Mapped[str] = mapped_column(Text)  # "day" | "month"
    period_start: Mapped[str] = mapped_column(String(10))  # UTC "2026-10-10" (day) or "2026-10" (month)
    share: Mapped[float] = mapped_column(Float)  # of the cap; 1.0 = the cap was reached and runs stop
    spent_usd: Mapped[float] = mapped_column(Float)
    limit_usd: Mapped[float] = mapped_column(Float)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class AnnotationQueue(Base):
    """A queue of runs for people to review (S13): fed by rules on production runs or by hand."""

    __tablename__ = "annotation_queue"
    __table_args__ = (UniqueConstraint("workflow_id", "name", name="annotation_queue_name"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text, default="")
    # [{"name", "description", "scale": points (2 = yes/no), "pass_at": normalised score that passes}]
    rubric: Mapped[list[Any]] = mapped_column(Json)
    # {"failed": bool, "thumbs_down": bool, "scores_below": {evaluator: threshold}}: production runs routed here
    rules: Mapped[dict[str, Any]]
    reviewers_per_item: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class AnnotationItem(Base):
    """One run waiting in (or done with) a queue."""

    __tablename__ = "annotation_item"
    __table_args__ = (
        UniqueConstraint("queue_id", "run_id", name="annotation_item_once"),
        Index("annotation_item_queue_idx", "queue_id", "status", "created_at"),
        Index("annotation_item_run_idx", "run_id"),  # deleting a run (cascade)
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    queue_id: Mapped[str] = mapped_column(ForeignKey("annotation_queue.id", ondelete="CASCADE"))
    run_id: Mapped[str] = mapped_column(ForeignKey("run.id", ondelete="CASCADE"))
    thread_id: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)  # "manual" | "failed" | "thumbs_down" | "score:<evaluator>"
    status: Mapped[str] = mapped_column(Text, default="pending")  # "pending" | "done"
    added_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class Annotation(Base):
    """A reviewer's scores (per rubric criterion) and comment on a queue item; one per reviewer and item."""

    __tablename__ = "annotation"
    __table_args__ = (UniqueConstraint("item_id", "reviewer", name="annotation_once"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("annotation_item.id", ondelete="CASCADE"), index=True)
    reviewer: Mapped[str] = mapped_column(Text)
    scores: Mapped[dict[str, Any]]  # criterion -> points (1..scale)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _now()


class RateWindow(Base):
    """Requests counted per limit key and fixed window (S12, S30): shared by every API instance."""

    __tablename__ = "rate_window"
    key: Mapped[str] = mapped_column(Text, primary_key=True)  # "deployment:<id>", "project:<id>", "hook:<id>"
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)  # unix time // window length
    count: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)


class IdempotencyKey(Base):
    """An `Idempotency-Key` a caller sent with a request that starts or releases something (DEV-3,
    api/idempotency.py): the request it came with (a hash), and once answered, the answer, kept for a day so a retry
    gets it again instead of a second run. The answer is encrypted with the organisation's data key: it can hold a
    run's output or a new API key."""

    __tablename__ = "idempotency_key"
    __table_args__ = (
        UniqueConstraint("org_id", "scope", "key"),
        CheckConstraint("state IN ('started','done')", name="idempotency_key_state"),
        Index("idempotency_key_expires_idx", "expires_at"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # idk_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(Text)  # the caller: "user:<id>", "deployment:<id>:<end user>", "hook:<id>"
    key: Mapped[str] = mapped_column(Text)  # as the caller sent it (printable ASCII, at most 255 characters)
    request_hash: Mapped[str] = mapped_column(Text)  # sha256 of method, path, query and body
    state: Mapped[str] = mapped_column(Text, server_default=text("'started'"), default="started")
    status_code: Mapped[int | None] = mapped_column(Integer)
    headers: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)  # the answer's own (Location...)
    body_enc: Mapped[bytes | None] = mapped_column(LargeBinary)  # NULL when done: too large to keep
    started_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)


class Trigger(Base):
    __tablename__ = "trigger"
    __table_args__ = (
        CheckConstraint("kind IN ('webhook','cron','email','form','channel','app')", name="trigger_kind"),
        Index("trigger_workflow_idx", "workflow_id"),
        Index("trigger_token_idx", "token_hash", unique=True),  # a form's link is looked up by its token's hash
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployment.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(Text)
    config: Mapped[dict[str, Any]]
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    # cron: the UTC minute ("YYYY-mm-ddTHH:MM") it last fired for, claimed atomically so replicas fire it once
    last_fired: Mapped[str | None] = mapped_column(String(16))
    # cron: the run it last started (no foreign key: retention deletes runs), and why its runs could not start, how
    # many times in a row (cleared by the next run that starts)
    last_run_id: Mapped[str | None] = mapped_column(String)
    last_error: Mapped[str | None] = mapped_column(Text)
    failures: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    created_at: Mapped[datetime] = _now()
    # webhook: "Listen for a test delivery" keeps the next delivery until this time, encrypted with the organisation's
    # data key (JSON: received_at, content_type, headers, body), for a day
    listen_until: Mapped[datetime | None] = mapped_column(UtcDateTime())
    sample_enc: Mapped[str | None] = mapped_column(Text)
    sample_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    # form (HELP-4): the SHA-256 of the token in the form's link (`/f/{token}`); its encrypted copy is config.token_enc
    token_hash: Mapped[str | None] = mapped_column(String(64))
    # app (COMP-5, services/app_triggers.py): where its app's items were read up to ({"cursor", "primed"}), and when it
    # was last polled (claimed in one conditional UPDATE, so one replica polls it at a time)
    state: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    polled_at: Mapped[datetime | None] = mapped_column(UtcDateTime())


class RunNotifyRule(Base):
    """Where a workflow's results and failure alerts go (HELP-2, services/run_notify.py): for its unattended runs (a
    schedule's, a webhook's, a published deployment's), or only one trigger's or deployment's. The address (e-mail
    addresses, a Slack, Teams or webhook URL and the webhook's signing secret) is encrypted with the organisation's
    data key; `target_hint` is what may be shown of it. `streak` counts failed runs in a row, `alerting` says a
    failure alert went out that a success has not answered yet (a "back to normal" message)."""

    __tablename__ = "run_notify_rule"
    __table_args__ = (
        CheckConstraint("channel IN ('email','slack','teams','webhook')", name="run_notify_rule_channel"),
        Index("run_notify_rule_workflow_idx", "workflow_id"),
        Index("run_notify_rule_trigger_idx", "trigger_id"),  # deleting a trigger (cascade)
        Index("run_notify_rule_deployment_idx", "deployment_id"),  # deleting a deployment (cascade)
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    trigger_id: Mapped[str | None] = mapped_column(ForeignKey("trigger.id", ondelete="CASCADE"))
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployment.id", ondelete="CASCADE"))
    # success | failure | could_not_start | recovery
    events: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    channel: Mapped[str] = mapped_column(Text)
    target: Mapped[bytes] = mapped_column(LargeBinary)  # encrypted JSON: {"to": [...]} or {"url", "secret"?}
    target_hint: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    consecutive: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"), default=1)
    template: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)  # fields, note
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    streak: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    alerting: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    alerted_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class RunNotice(Base):
    """One message of a `RunNotifyRule` to send (an outbox, services/outbox.py): written by the server the run ended
    on, with what it says already rendered and encrypted with the organisation's data key (a run's result can hold
    personal data), then delivered at least once by whichever server claims it."""

    __tablename__ = "run_notice"
    __table_args__ = (
        CheckConstraint("status IN ('pending','delivered','failed')", name="run_notice_status"),
        Index(
            "run_notice_due_idx",
            "next_at",
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index("run_notice_rule_idx", "rule_id", "created_at"),
        Index("run_notice_org_idx", "org_id"),  # deleting an organisation
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    rule_id: Mapped[str] = mapped_column(ForeignKey("run_notify_rule.id", ondelete="CASCADE"))
    run_id: Mapped[str | None] = mapped_column(String)  # no foreign key: retention deletes runs
    event: Mapped[str] = mapped_column(Text)  # success | failure | could_not_start | recovery | test
    message: Mapped[bytes] = mapped_column(LargeBinary)  # encrypted JSON (services/run_notify.py `Message`)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"), default=0)
    next_at: Mapped[datetime] = _now()
    last_status: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


class EventSubscription(Base):
    """An organisation's event webhook (DEV-4, services/outbound.py): an https address that is sent the event types
    it names (`types`), of every project or of one. Its signing secret is encrypted with the organisation's data
    key."""

    __tablename__ = "event_subscription"
    __table_args__ = (
        Index("event_subscription_org_idx", "org_id"),
        Index("event_subscription_project_idx", "project_id"),  # deleting a project (cascade)
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(Text)
    types: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    secret: Mapped[bytes] = mapped_column(LargeBinary)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class EventDelivery(Base):
    """One event to send to one `EventSubscription` (an outbox, services/outbox.py), kept as the delivery log: what
    was sent (`payload`, ids and statuses only), how each attempt went. A redelivery is a new row with the same
    `event_id`, so receivers can tell repeats apart."""

    __tablename__ = "event_delivery"
    __table_args__ = (
        CheckConstraint("status IN ('pending','delivered','failed')", name="event_delivery_status"),
        Index(
            "event_delivery_due_idx",
            "next_at",
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index("event_delivery_subscription_idx", "subscription_id", "created_at"),
        Index("event_delivery_org_idx", "org_id"),  # deleting an organisation
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    subscription_id: Mapped[str] = mapped_column(ForeignKey("event_subscription.id", ondelete="CASCADE"))
    event_id: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(Json)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"), default="pending")
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"), default=0)
    next_at: Mapped[datetime] = _now()
    last_status: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("audit_org_time_idx", "org_id", "created_at"),
        Index("audit_org_id_idx", "org_id", "id"),
        Index("audit_org_target_idx", "org_id", "target", "id"),  # what happened to one thing (system records)
    )
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    org_id: Mapped[str | None] = mapped_column(ForeignKey("organization.id"))
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    action: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    ip: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[datetime] = _now()
    # the organisation's hash chain (services/audit_chain.py): the previous entry's row_hash, and this entry's
    prev_hash: Mapped[str | None] = mapped_column(String(64))
    row_hash: Mapped[str | None] = mapped_column(String(64))


class AuditAnchor(Base):
    """Where retention left an organisation's audit chain: the last entry it deleted, so the oldest remaining one
    still links to something known (services/audit_chain.py)."""

    __tablename__ = "audit_anchor"
    __table_args__ = (Index("audit_anchor_org_idx", "org_id", "id"),)
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id"))
    through_id: Mapped[int] = mapped_column(BigInteger)  # entries up to this id were deleted
    last_hash: Mapped[str | None] = mapped_column(String(64))  # the row_hash of the last one deleted
    rows: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now()


class AuditCheckpoint(Base):
    """The last checkpoint of an organisation's audit chain written to the checkpoint bucket
    (services/audit_checkpoint.py): which entry it ends at, so servers know when the next one is due. The bucket
    holds every checkpoint and is what verifying trusts; this row only coordinates the servers."""

    __tablename__ = "audit_checkpoint"
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True)
    through_id: Mapped[int] = mapped_column(BigInteger)  # the last entry it covers
    head_hash: Mapped[str] = mapped_column(String(64))  # that entry's row_hash
    entries: Mapped[int] = mapped_column(BigInteger)  # the organisation's entries up to it
    object_key: Mapped[str] = mapped_column(Text)
    written_at: Mapped[datetime] = mapped_column(UtcDateTime())


class AuditOutbox(Base):
    """An audit entry still to be delivered to one destination (a SIEM webhook, Splunk), written in the same
    transaction as the entry: delivered rows are deleted, `dead` ones gave up after the last attempt."""

    __tablename__ = "audit_outbox"
    __table_args__ = (
        Index("audit_outbox_due_idx", "state", "next_attempt_at"),
        Index("audit_outbox_audit_idx", "audit_id"),
        CheckConstraint("state IN ('pending','dead')", name="audit_outbox_state"),
    )
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audit_log.id", ondelete="CASCADE"))
    org_id: Mapped[str | None] = mapped_column(ForeignKey("organization.id"))
    destination: Mapped[str] = mapped_column(String(32))
    state: Mapped[str] = mapped_column(String(16), default="pending", server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(UtcDateTime())
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class OrgPolicy(Base):
    """An organisation rule over workflows (FR-X-19): CEL predicates checked by the validator and at publish."""

    __tablename__ = "org_policy"
    __table_args__ = (
        UniqueConstraint("org_id", "name"),
        CheckConstraint("scope IN ('node','resource','workflow')", name="org_policy_scope"),
        CheckConstraint("severity IN ('error','warning')", name="org_policy_severity"),
        CheckConstraint("runtime IN ('off','warn','block')", name="org_policy_runtime"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    scope: Mapped[str] = mapped_column(Text)
    match: Mapped[str] = mapped_column(Text, server_default=text("'true'"), default="true")
    require: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text, server_default=text("'error'"), default="error")
    environments: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    # what it does when a run starts (services/policy_gate.py): off (the editor and publishing only), warn (the run
    # goes on and notes the breach) or block (the run is refused). Policies from before the gate warn
    runtime: Mapped[str] = mapped_column(Text, server_default=text("'block'"), default="block")
    runtime_since: Mapped[datetime] = _now()  # when `runtime` was last changed (an upgrade's own change included)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = _now()


class RunHold(Base):
    """New runs held (services/run_hold.py): while a hold is on, runs of the organisation, or of one workflow or
    deployment, are refused when they start; schedules and webhooks skip. It ends when released or at `until`."""

    __tablename__ = "run_hold"
    __table_args__ = (
        CheckConstraint("scope IN ('org','workflow','deployment')", name="run_hold_scope"),
        CheckConstraint("(scope = 'org') = (target_id IS NULL)", name="run_hold_target"),
        Index("run_hold_org_idx", "org_id", "released_at"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # rhd_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(Text)  # the workflow or deployment; NULL for the organisation
    reason: Mapped[str] = mapped_column(Text)
    until: Mapped[datetime | None] = mapped_column(UtcDateTime())  # NULL: until released
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    released_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    released_by: Mapped[str | None] = mapped_column(Text)


class LegalHold(Base):
    """Data kept while a legal matter is open (SEC-6a, services/legal_holds.py): the organisation's, or one project's,
    workflow's, deployment's, member's (`user`) or deployment end user's (`end_user`, the id its caller names).
    Retention, data-subject erasure and deletions leave what it covers alone until it is released. Never deleted."""

    __tablename__ = "legal_hold"
    __table_args__ = (
        CheckConstraint(
            "scope IN ('org','project','workflow','deployment','user','end_user')", name="legal_hold_scope"
        ),
        CheckConstraint("(scope = 'org') = (target_id IS NULL)", name="legal_hold_target"),
        Index("legal_hold_org_idx", "org_id", "released_at"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # lgh_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(Text)  # NULL for the organisation
    reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    released_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    released_by: Mapped[str | None] = mapped_column(Text)
    release_reason: Mapped[str | None] = mapped_column(Text)


class GuardConnection(Base):
    """Where an outside guard provider is (AIQ-02a, guards/): a Presidio analyzer, an Amazon Bedrock guardrail, an
    Azure AI Content Safety resource or a webhook. The organisation's, used by its guards (`OrgGuard`) and by
    External safety check blocks by name. `config` may be shown; the key is in `secret_enc`, encrypted with the
    organisation's data key, and never read back."""

    __tablename__ = "guard_connection"
    __table_args__ = (
        UniqueConstraint("org_id", "name"),
        CheckConstraint("provider IN ('presidio','bedrock','azure','webhook')", name="guard_connection_provider"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # gcn_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(Json)
    secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)  # encrypted JSON {field: value}
    # untested | ok | failed: how its last test went (`status_detail` says why it failed)
    status: Mapped[str] = mapped_column(Text, server_default=text("'untested'"), default="untested")
    status_detail: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class OrgGuard(Base):
    """A guard the organisation puts on runs (AIQ-02b, services/org_guards.py), which no workflow can leave out: at
    its `stage` (what people send in, what the AI sends out, what tools give an agent, what knowledge searches
    find) its `provider` checks the text, and the guard blocks it, hides what was found (`redact`) or notes it
    (`flag`). It applies to runs in its `environments` ([]: everywhere, drafts included; "draft" names drafts) and
    `projects` ([]: all)."""

    __tablename__ = "org_guard"
    __table_args__ = (
        UniqueConstraint("org_id", "name"),
        CheckConstraint("stage IN ('input','output','tool_result','retrieval')", name="org_guard_stage"),
        CheckConstraint(
            "provider IN ('pii','injection','moderation','presidio','bedrock','azure','webhook')",
            name="org_guard_provider",
        ),
        CheckConstraint("action IN ('block','redact','flag')", name="org_guard_action"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # ogd_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    stage: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    # an outside provider's connection; a connection in use cannot be deleted (the API refuses)
    connection_id: Mapped[str | None] = mapped_column(ForeignKey("guard_connection.id", ondelete="RESTRICT"))
    settings: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    action: Mapped[str] = mapped_column(Text)
    environments: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    projects: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    fail_open: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class OrgModel(Base):
    """An organisation's entry in its model registry (AIQ-06a, services/org_models.py, Settings > Models): a model of
    its own (`custom`: a fine-tune, a model behind its own gateway, a local model it prices), or what it says of a
    catalogue model: its own prices (negotiated, or 0 for a model on its own hardware), the day it stops using it
    and the model to move to, where it serves requests and whether the provider keeps prompts. A field left empty
    keeps the catalogue's. Which models are approved or blocked is not here: the organisation's approved lists
    (`Organization.settings["run_policy"]`, validation/allow_lists.py) say, and this page edits them."""

    __tablename__ = "org_model"
    __table_args__ = (UniqueConstraint("org_id", "model_id"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)  # omd_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    model_id: Mapped[str] = mapped_column(Text)  # provider:model, lower case
    custom: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    label: Mapped[str | None] = mapped_column(Text)
    price_in_per_mtok: Mapped[float | None] = mapped_column(Float)  # USD per 1M input tokens
    price_out_per_mtok: Mapped[float | None] = mapped_column(Float)
    price_cache_read_per_mtok: Mapped[float | None] = mapped_column(Float)
    price_cache_write_per_mtok: Mapped[float | None] = mapped_column(Float)
    context_window: Mapped[int | None] = mapped_column(Integer)
    vision: Mapped[bool | None] = mapped_column(Boolean)
    tools: Mapped[bool | None] = mapped_column(Boolean)
    reasoning: Mapped[bool | None] = mapped_column(Boolean)
    retires: Mapped[date | None] = mapped_column(Date)  # the organisation stops using it (W023 from then on)
    replacement: Mapped[str | None] = mapped_column(Text)  # the model to move to
    region: Mapped[str | None] = mapped_column(Text)
    zero_retention: Mapped[bool | None] = mapped_column(Boolean)
    notes: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class GuardEvent(Base):
    """One guard decision (AIQ-02b): an organisation guard's (`source` "org") or a safety block's ("block"), at a
    stage of a run, and what came of it. Never the text checked: only what kinds of problem were found. Kept as long
    as the organisation keeps conversations (services/retention.py)."""

    __tablename__ = "guard_event"
    __table_args__ = (
        Index("guard_event_org_idx", "org_id", "created_at"),
        CheckConstraint("outcome IN ('pass','flagged','redacted','blocked','error')", name="guard_event_outcome"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # gev_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    project_id: Mapped[str | None] = mapped_column(Text)
    workflow_id: Mapped[str | None] = mapped_column(Text)
    deployment_id: Mapped[str | None] = mapped_column(Text)
    run_id: Mapped[str | None] = mapped_column(Text)
    guard_id: Mapped[str | None] = mapped_column(Text)  # the organisation guard; NULL for a safety block
    guard: Mapped[str] = mapped_column(Text)  # its name, or the block's
    source: Mapped[str] = mapped_column(Text)  # org | block
    stage: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    categories: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now()


class AiIncident(Base):
    """One entry of the organisation's AI incident register (AIQ-11, services/incidents.py; the AI Act's serious
    incidents, Art. 73): written by a person, or drafted by the server for a high-risk system when it was rolled
    back, an online evaluator's alert opened or its guards blocked far more than usual. A draft waits for someone to
    open or dismiss it. Never deleted with its deployment: the register outlives what it is about."""

    __tablename__ = "ai_incident"
    __table_args__ = (
        CheckConstraint("status IN ('draft','open','closed','dismissed')", name="ai_incident_status"),
        CheckConstraint("severity IN ('low','medium','high','critical')", name="ai_incident_severity"),
        CheckConstraint("source IN ('manual','rollback','eval_alert','guard_spike')", name="ai_incident_source"),
        Index("ai_incident_org_idx", "org_id", "id"),
        Index("ai_incident_deployment_idx", "deployment_id"),  # deleting a deployment (SET NULL)
        # one draft per thing that caused it (an alert, a rollback, an hour's guard spike), however many servers see it
        UniqueConstraint("org_id", "source_ref", name="ai_incident_once"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # inc_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    deployment_id: Mapped[str | None] = mapped_column(ForeignKey("deployment.id", ondelete="SET NULL"))
    workflow_id: Mapped[str | None] = mapped_column(Text)  # kept as text: the register outlives the workflow
    environment: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    severity: Mapped[str] = mapped_column(Text, server_default=text("'medium'"), default="medium")
    # a serious incident in the AI Act's sense (harm to health, rights, property or critical infrastructure): it is
    # reported to the market surveillance authority, within 15 days of becoming aware of it
    serious: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    status: Mapped[str] = mapped_column(Text, server_default=text("'draft'"), default="draft")
    source: Mapped[str] = mapped_column(Text, server_default=text("'manual'"), default="manual")
    source_ref: Mapped[str | None] = mapped_column(Text)  # what drafted it (an alert id, a release id, …)
    root_cause: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    actions: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")  # what was done about it
    authority_ref: Mapped[str | None] = mapped_column(Text)  # the authority's reference once reported
    occurred_at: Mapped[datetime] = _now()
    reported_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_by: Mapped[str | None] = mapped_column(Text)  # None: drafted by the server
    updated_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class EventLog(Base):
    """Events delivered to a project's handlers (FR-X-22): what came in, what the handlers asked for."""

    __tablename__ = "event_log"
    __table_args__ = (Index("event_log_project_idx", "project_id", "created_at"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, server_default=text("'api'"), default="api")
    data: Mapped[dict[str, Any]] = mapped_column(SealedJson, server_default=text("'{}'"), default=dict)
    status: Mapped[str] = mapped_column(Text)  # handled | ignored | error
    results: Mapped[list[Any]] = mapped_column(SealedJson, server_default=text("'[]'"), default=list)
    created_at: Mapped[datetime] = _now()


class EventDedup(Base):
    """One row per (handler, dedup value): a redelivered event does not run the handler twice."""

    __tablename__ = "event_dedup"
    __table_args__ = (UniqueConstraint("project_id", "handler", "value"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"))
    handler: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    event_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class CopilotConversation(Base):
    """A person's Copilot chat about one workflow (S14). One is open per (workflow, user); "New chat" archives it,
    and an archived one can be reopened. `busy_until` is the lease of the turn answering now (one at a time)."""

    __tablename__ = "copilot_conversation"
    __table_args__ = (
        Index("copilot_conversation_open_once", "workflow_id", "user_id", unique=True,
              postgresql_where=text("archived_at IS NULL"), sqlite_where=text("archived_at IS NULL")),
        Index("copilot_conversation_by_person", "workflow_id", "user_id", "updated_at"),
    )  # fmt: skip
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(Text)
    messages: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    brief: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    proposals: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    usage: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    title: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)  # chosen for this conversation (within policy); null: the project's
    archived_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    busy_until: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class PersonalToken(Base):
    """A person's API token (G-13): `Authorization: Bearer act_…` acts as them in one organisation, with at most the
    role chosen when it was made. Only the SHA-256 of the token is kept; it is shown once."""

    __tablename__ = "personal_token"
    __table_args__ = (
        CheckConstraint("role IN ('admin','builder','reviewer','viewer','user')", name="personal_token_role"),
        Index("personal_token_owner_idx", "org_id", "user_id"),
        Index("personal_token_service_account_idx", "service_account_id"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    # the person; for a service account's token (`acs_…`, SEC-5), the account's own identity (`ServiceAccount.user_id`)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    prefix: Mapped[str] = mapped_column(Text)  # the first characters, shown to tell tokens apart
    role: Mapped[str] = mapped_column(Text)  # the most it may do; the person's role now applies when that is lower
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()
    # SEC-5: a service account's token; what the token may do, at most (permission keys, `security/permissions.py`,
    # or `operator`); the projects and the environments it is confined to. NULL: no narrowing
    service_account_id: Mapped[str | None] = mapped_column(ForeignKey("service_account.id", ondelete="CASCADE"))
    scopes: Mapped[list[Any] | None] = mapped_column(Json, nullable=True)
    project_ids: Mapped[list[Any] | None] = mapped_column(Json, nullable=True)
    environments: Mapped[list[Any] | None] = mapped_column(Json, nullable=True)
    # issued by `POST /v1/auth/token-exchange` for a workload's own identity token (short-lived, cleaned up)
    exchanged: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)


class ServiceAccount(Base):
    """An organisation's identity that is not a person (SEC-5): CI pipelines, the command line on a build server, a
    workload in Kubernetes. It holds a built-in role and, optionally, the permissions (`scopes`), projects and
    environments it is confined to; its tokens (`acs_…`, rows of `personal_token`) may narrow those further, never
    widen them. A workload may also trade its platform's own identity token (GitHub Actions, a Kubernetes service
    account) for a one-hour token, when one of `federations` trusts it (`services/workload_identity.py`).

    Everything it does is attributed to `user_id`, an `app_user` of its own (subject `service-account:<id>`, which
    no identity provider's subject can be: those are stored as `oidc:<sub>`) with no membership: it never counts as
    a member or a seat, and nobody can sign in as it."""

    __tablename__ = "service_account"
    __table_args__ = (
        CheckConstraint("role IN ('admin','builder','reviewer','viewer','user')", name="service_account_role"),
        UniqueConstraint("org_id", "name", name="service_account_name"),
        UniqueConstraint("user_id", name="service_account_user_id_key"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"), default="")
    role: Mapped[str] = mapped_column(Text)
    scopes: Mapped[list[Any] | None] = mapped_column(Json, nullable=True)
    project_ids: Mapped[list[Any] | None] = mapped_column(Json, nullable=True)
    environments: Mapped[list[Any] | None] = mapped_column(Json, nullable=True)
    # trusted outside identity tokens: [{issuer, audience, subject (a pattern, * any run of characters), claims}]
    federations: Mapped[list[Any]] = mapped_column(Json, server_default=text("'[]'"), default=list)
    disabled_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class AuthSession(Base):
    """A person signed in to the web app with an HttpOnly cookie (`session_mode = cookie`, services/sessions.py). Only
    the SHA-256 of the cookie is kept. A session is the person's, not an organisation's: they act in any organisation
    they belong to, as with a bearer token, so the table has no tenant policy (like `app_user`). No token of the
    identity provider is kept: the session is the API's own."""

    __tablename__ = "auth_session"
    __table_args__ = (
        CheckConstraint("method IN ('oidc','saml')", name="auth_session_method"),
        Index("auth_session_user_idx", "user_id"),
        Index("auth_session_idp_sid_idx", "idp_sid"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # ses_…: shown in the app, never a credential
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    method: Mapped[str] = mapped_column(Text)  # how they signed in: oidc, saml
    idp_sid: Mapped[str | None] = mapped_column(Text)  # the provider's session id (`sid`), for back-channel logout
    claims: Mapped[dict[str, Any] | None] = mapped_column(
        Json, nullable=True
    )  # the sign-in's claims (acr, amr, groups)
    ip: Mapped[str | None] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    revoked_reason: Mapped[str | None] = mapped_column(Text)  # signed out, everywhere, admin, idp


class SamlReplay(Base):
    """A SAML assertion that signed someone in (`auth_mode = saml`, security/saml.py), kept until its time limits have
    passed so the same assertion cannot sign in twice; and, likewise, a workload's identity token that was traded for
    a service account's (services/workload_identity.py). Only a hash of the issuer and the statement's id: no
    organisation data, so no tenant policy (like `rate_window`). The retention job deletes expired rows."""

    __tablename__ = "saml_replay"
    __table_args__ = (Index("saml_replay_expires_idx", "expires_at"),)
    # SHA-256 of the issuer and the assertion's ID (a token's jti)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())


class ScimGroup(Base):
    """A group the identity provider provisions over SCIM (G-13). Its `display_name` is looked up in the organisation's
    groups table (`organization.sso_groups`) for the role its members get."""

    __tablename__ = "scim_group"
    __table_args__ = (UniqueConstraint("org_id", "display_name"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), index=True)
    display_name: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class ScimGroupMember(Base):
    __tablename__ = "scim_group_member"
    group_id: Mapped[str] = mapped_column(ForeignKey("scim_group.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)


class OAuthConnection(Base):
    """A sign-in to an MCP server that needs one (G-7): one person's (`owner` is their user id) or the organisation's
    service identity (`owner = 'service'`). The tokens are encrypted with the organisation's data key."""

    __tablename__ = "oauth_connection"
    __table_args__ = (
        Index(
            "oauth_connection_name_default",
            "org_id",
            "owner",
            "resource",
            "name",
            unique=True,
            postgresql_where=text("environment IS NULL"),
            sqlite_where=text("environment IS NULL"),
        ),
        Index(
            "oauth_connection_name_env",
            "org_id",
            "owner",
            "resource",
            "environment",
            "name",
            unique=True,
            postgresql_where=text("environment IS NOT NULL"),
            sqlite_where=text("environment IS NOT NULL"),
        ),
        CheckConstraint("status IN ('active','reconnect')", name="oauth_connection_status"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), index=True)
    owner: Mapped[str] = mapped_column(Text)
    resource: Mapped[str] = mapped_column(Text)  # the MCP server's address, canonical
    # a business app may have several service connections (connectors/named.py): each has a name, is every project's or
    # that of the projects in `oauth_connection_project`, and every environment's (NULL) or one's own. Every other
    # connection is the one there is: "Default", for every project
    name: Mapped[str] = mapped_column(Text, server_default=text("'Default'"), default="Default")
    environment: Mapped[str | None] = mapped_column(Text)
    all_projects: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    issuer: Mapped[str] = mapped_column(Text)
    token_endpoint: Mapped[str] = mapped_column(Text)
    revocation_endpoint: Mapped[str | None] = mapped_column(Text)
    client_id: Mapped[str] = mapped_column(Text)
    client_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    access_token_enc: Mapped[bytes] = mapped_column(LargeBinary)
    refresh_token_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    scope: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"), default="active")
    # a business connector's connection (`resource` is `connector:<id>`): which connector, how it signs in (an API key
    # or a user name and password are kept in `access_token_enc`), and how its tokens are renewed (no `resource`
    # parameter, client authentication, token types). None: an MCP server's connection, as before
    meta: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class OAuthConnectionProject(Base):
    """A project that may use a service connection which is not every project's (`oauth_connection.all_projects`)."""

    __tablename__ = "oauth_connection_project"
    connection_id: Mapped[str] = mapped_column(ForeignKey("oauth_connection.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), primary_key=True, index=True)


class OAuthFlow(Base):
    """A sign-in in progress: made when the browser is sent to the authorization server, used up by the first answer
    that comes back (or discarded when it expires). `state_hash` is the SHA-256 of the `state` the browser carries."""

    __tablename__ = "oauth_flow"
    state_hash: Mapped[str] = mapped_column(String, primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(Text)  # who started it: only they can finish it
    owner: Mapped[str] = mapped_column(Text)
    resource: Mapped[str] = mapped_column(Text)
    issuer: Mapped[str] = mapped_column(Text)
    token_endpoint: Mapped[str] = mapped_column(Text)
    revocation_endpoint: Mapped[str | None] = mapped_column(Text)
    client_id: Mapped[str] = mapped_column(Text)
    client_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    iss_in_response: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    verifier_enc: Mapped[bytes] = mapped_column(LargeBinary)  # the PKCE code verifier
    return_to: Mapped[str] = mapped_column(Text, server_default=text("'/'"), default="/")
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())
    # RFC 8707's `resource` parameter goes to the token endpoint: MCP servers yes; business connectors no (their
    # providers know no such parameter, and `connector:<id>` is no address)
    send_resource: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    meta: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)  # copied to the connection's `meta`


class OAuthClient(Base):
    """AgentCanvas's client at an authorization server, once per organisation: a dynamic registration it made itself,
    or client credentials an admin entered (N-5). Entered credentials are for the MCP servers the admin entered them
    with (`resources`), never for another server that names the same sign-in server (CP-3)."""

    __tablename__ = "oauth_client"
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True)
    issuer: Mapped[str] = mapped_column(Text, primary_key=True)
    redirect_uri: Mapped[str] = mapped_column(Text, primary_key=True)
    client_id: Mapped[str] = mapped_column(Text)
    client_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    # entered by an admin: the MCP servers (canonical addresses) they are for. None: AgentCanvas registered itself
    resources: Mapped[list[Any] | None] = mapped_column(Json, nullable=True)
    created_at: Mapped[datetime] = _now()


class OrgConnector(Base):
    """A business connector as an organisation's admin set it up (Settings > Connectors): switched on or not, its
    settings (a Zendesk subdomain, a ServiceNow instance), and, for a connector the organisation made itself, its
    manifest. The OAuth client credentials are in `oauth_client` (their `resources` name `connector:<id>`)."""

    __tablename__ = "org_connector"
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"), primary_key=True)
    connector_id: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)
    params: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    manifest: Mapped[dict[str, Any] | None] = mapped_column(Json, nullable=True)  # None: the built-in one
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), server_default=text("CURRENT_TIMESTAMP"), onupdate=func.now(), nullable=False
    )


class GalleryItem(Base):
    """A pack in the organisation's own gallery (COMP-10, `services/packs.py`): an admin added it, everyone in the
    organisation may import it. The pack file is kept whole, its bytes here or in the blob store (`blob_key`,
    OPS-5a); `meta` is its pack.json without the file list (what it needs, the code it brings)."""

    __tablename__ = "gallery_item"
    __table_args__ = (UniqueConstraint("org_id", "name", "version", name="gallery_item_version"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)  # gal_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(Text)
    data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)  # NULL: in the blob store (`blob_key`)
    blob_key: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class LibraryVersion(Base):
    """A version of the organisation's block library (DEV-9b, `workspace/library.py`): its text files under a tag,
    never changed after. A project that pins it holds a copy in its workspace (`org/`), so removing a version here
    leaves the projects that pinned it as they are. `meta` lists the blocks, tools and scripts it offers and where it
    came from."""

    __tablename__ = "library_version"
    __table_args__ = (UniqueConstraint("org_id", "tag", name="library_version_tag"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)  # lib_<ulid>
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    tag: Mapped[str] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text, server_default="", default="")
    files: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict, deferred=True)
    meta: Mapped[dict[str, Any]] = mapped_column(Json, server_default=text("'{}'"), default=dict)
    digest: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(BigInteger)
    created_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class OrgExport(Base):
    """An export of an organisation's data (E-7, GDPR Art. 20 and 28(3)(g)): built by a background job on any
    replica (`lease_until`), kept as parts of a zip in `org_export_part` until `expires_at`, downloaded once through a
    short-lived link of which only the SHA-256 is kept."""

    __tablename__ = "org_export"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','building','ready','downloaded','expired','failed')", name="org_export_status"
        ),
        Index("org_export_org_idx", "org_id", "created_at"),
        Index("org_export_status_idx", "status"),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)  # oex_<ulid> (exp_ is an experiment)
    org_id: Mapped[str] = mapped_column(ForeignKey("organization.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(Text, server_default=text("'queued'"), default="queued")
    requested_by: Mapped[str | None] = mapped_column(Text)
    lease_until: Mapped[datetime | None] = mapped_column(UtcDateTime())
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    size: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    link_hash: Mapped[str | None] = mapped_column(Text, unique=True)
    link_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    downloaded_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = _now()


class OrgExportPart(Base):
    __tablename__ = "org_export_part"
    export_id: Mapped[str] = mapped_column(ForeignKey("org_export.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[bytes | None] = mapped_column(LargeBinary)  # NULL: in the blob store under `blob_key` (OPS-5a)
    blob_key: Mapped[str | None] = mapped_column(Text)
