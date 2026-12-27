"""Forwarding audit entries out of AgentCanvas to a SIEM, reliably (ASVS V16.4.3).

Every change is written to AgentCanvas's own audit log through `AuditRepo.add`, the one write path (requests in
`api/audit.py`, SCIM and the sign-in token's groups from their services). Security-relevant entries (the actions
below), or every entry with `AGENTCANVAS_AUDIT_FORWARD_ALL`, also leave the server, in every sign-in mode:

- always, as one structured log line each (`audit.event` on the `agentcanvas.audit` logger, INFO), for the log
  shipper that already collects the server's logs into a SIEM;
- to each configured destination, through the outbox: `AuditRepo.add` writes one `audit_outbox` row per destination
  in the same transaction as the entry, so an entry that was recorded is never lost on the way out. The destinations:
  - `webhook` (`AGENTCANVAS_AUDIT_SINK_URL`, `AGENTCANVAS_AUDIT_SINK_SECRET`): a CloudEvent signed with
    `AgentCanvas-Signature` (`t=<unix time>,v1=<HMAC-SHA256 of "<t>.<body>">`, as Matura signs its webhooks);
  - `splunk` (`AGENTCANVAS_AUDIT_SPLUNK_HEC_URL`, `AGENTCANVAS_AUDIT_SPLUNK_HEC_TOKEN`): Splunk's HTTP Event Collector;
  - `matura` (Matura mode with `AGENTCANVAS_MATURA_AUDIT_URL`): the CloudEvent signed like Matura's webhooks
    (`Matura-Signature`), the placeholder for Matura's coming audit ingest API;
  - `syslog` (`AGENTCANVAS_AUDIT_SYSLOG_ADDRESS`): RFC 5424 messages over TLS (RFC 5425) or TCP, octet-counted
    (RFC 6587), each carrying the entry as CEF or as JSON;
  - `sentinel` (`AGENTCANVAS_AUDIT_SENTINEL_*`): Microsoft Sentinel, through Azure Monitor's Logs Ingestion API;
  - `datadog` (`AGENTCANVAS_AUDIT_DATADOG_*`): Datadog Logs;
  - `s3` (`AGENTCANVAS_AUDIT_S3_*`): JSON-lines files in an S3 bucket, optionally under S3 Object Lock.

Every destination is the operator's (server settings, never an organisation's): it is reached through the pinned
client (`adapters/langchain/pinned.py`), which checks the address it connects to and refuses a link-local or cloud
metadata one, in every edition; private addresses (a SIEM on the company's network) stay reachable.

`AuditForwarder` runs on every API server: it claims due outbox rows (locked with SKIP LOCKED and leased, so two
servers never send the same row at once), sends them, deletes what was delivered, and retries a failure with a
growing delay. After the last attempt the row is kept as `dead` (counted, alerted on) for an operator to retry
(`python -m agentcanvas.audit retry`). A delivery can repeat (a server that stops between sending and recording it):
the event's id is the audit entry's, so a receiver can drop the copy.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import random
import re
import socket
import ssl
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx
from sqlalchemy import delete, func, select, update

from agentcanvas import observability, version
from agentcanvas.db.models import AuditLog, AuditOutbox
from agentcanvas.log import get_logger
from agentcanvas.vendor.matura import sign

log = get_logger(__name__)
audit_log = get_logger("agentcanvas.audit")

# route names (the audit log's `action`) that change who can do what, what runs in production, or what was approved.
# tests/test_audit_forwarding.py fails when a new write route is neither here nor listed there as routine.
SECURITY_ACTIONS = frozenset({
    "publish", "unpublish", "rotate_key",  # workflows published to an environment, their keys
    # a version whose workspace commit is gone from the history: its runs are refused (services/version_code.py)
    "run_code_missing",
    "create_deployment_key", "revoke_deployment_key",
    "rotate_callback_secret",  # the secret that signs a deployment's run callbacks
    "put_deployment_oauth",  # who may sign in to a deployment's endpoints and API, and with which issuer
    "update_share", "regenerate_share",  # public share links of deployments
    # links to a run's summary page (HELP-7): a run's input and result, for the organisation or anyone
    "create_summary_link", "revoke_summary_link", "create_app_summary_link", "revoke_app_summary_link",
    "put_app",  # who in the organisation finds a deployment's app, and runs it (HELP-6)
    "create_trigger", "enable_trigger",  # webhooks and schedules: a way in that runs workflows without a person
    "put_secret", "delete_secret",  # project secrets
    "put_variable", "delete_variable",  # project variables: where an environment's runs send (DEV-2)
    "put_client", "delete_client", "callback", "delete_connection",  # OAuth app credentials and connected accounts
    # where flow steps send from (their keys and passwords), and what they sent: data leaving the organisation
    "create_action_connection", "update_action_connection", "delete_action_connection", "flow_action",
    "put_sandbox",  # what the project's code may reach (network, limits)
    # which Drive folder or S3 bucket a knowledge base copies files from (with the service connection or the keys)
    "create_knowledge_source", "update_knowledge_source", "delete_knowledge_source",
    "decide", "resume_thread", "api_resume", "share_resume",  # approvals of paused runs (inbox, canvas, API, share)
    "decide_mine",  # the same, by someone who only runs apps and whom the step names (Waiting for me)
    "decide_by_link",  # an approval decided with the link an approval e-mail carried
    "slack_interaction",  # an approval decided with a Slack button (HELP-5a)
    "put_slack_channel", "delete_slack_channel",  # a deployment's Slack app: a way in, its bot token (HELP-5a)
    "teams_messages",  # an approval decided with a Teams card's button (HELP-5b; other messages are not recorded)
    "put_teams_channel", "delete_teams_channel",  # a deployment's Teams bot: a way in, its client secret (HELP-5b)
    "approval_escalated",  # nobody decided an approval in time: its step handed it to another role
    "edit_state",  # a conversation's state changed by hand, past what was approved
    "stop_all_runs", "hold_runs", "release_run_hold",  # the organisation's kill switch, and holds on new runs
    "set_member", "remove_member", "accept_invitation",  # members and roles (dev and oidc modes)
    "put_project_member", "delete_project_member",  # who works in a project, with what role
    "put_org_settings", "create_policy", "replace_policy", "delete_policy",  # organisation settings and policies
    "put_setup",  # the project's model: what every draft that follows it calls (and what is published next)
    "put_run_policy",  # the approved models and connectors every run start checks
    # the organisation's model registry: approved and blocked models, the prices budgets and caps count, the regions
    # and retention policies read, and whether a run may call a model without a price
    "put_org_model", "delete_org_model", "put_model_approval", "put_model_registry_settings",
    # the organisation's guards on every run, and where their outside checking services are (with their keys)
    "create_org_guard", "replace_org_guard", "delete_org_guard",
    "create_guard_connection", "update_guard_connection", "delete_guard_connection",
    "put_notifications",  # where approval notifications (and what they say) go
    # outside code and workflows coming in (a pack's import), and the packs the whole organisation is offered
    "import_pack", "add_gallery_item", "delete_gallery_item",
    # the organisation's block library (DEV-9b): code every project may pin, and code coming into a project by a pin
    "publish_library_version", "delete_library_version", "pin_library",
    "delete_project", "delete_workflow", "erase",  # deletions that cannot be undone (memory erasure)
    "connect", "disconnect", "push", "push_to_github",  # workflow code sent to a git remote
    "set_gate", "delete_gate",  # release gates
    "apply_manifest", "import_project",  # projects as code: can change triggers, gates, variables and policies at once
    "apply_recipe", "fix_go_live",  # outcome wizards, the Go-live checklist: make triggers and alerts, turn them on
    "promote", "rollback", "approve_release", "reject_release",  # what runs in an environment, and who approved it
    # staged rollouts (AIQ-03): a candidate on part of the traffic, moved on, stopped, or rolled back by a rule
    "start_rollout", "advance_rollout", "abort_rollout", "rollout_rolled_back",
    "create_incident", "update_incident",  # the AI incident register: what went wrong, and what was reported (AIQ-11)
    "set_rule", "delete_rule",  # who must approve a release to an environment
    "create_webhook", "update_webhook", "delete_webhook",  # where the organisation's events are sent
    "put_notify_rules",  # where a workflow's results and failures are sent
    "put_org_connector", "put_credentials", "authorize_connector",  # business connectors: switched on, keys, accounts
    "update_service_connection", "delete_service_connection",  # who may use which of the organisation's accounts
    "connector_from_openapi", "delete_org_connector",  # the organisation's own connectors: hosts they may reach
    "create_role", "update_role", "delete_role",  # custom roles: what members may do (SEC-4)
    "put_encryption_key", "delete_encryption_key", "rewrap_encryption_key",  # the organisation's own key (SEC-7a)
    "put_trace_export", "delete_trace_export",  # where traces (and the data in them) are sent
    "set_project_workspace",  # a project moved between Matura workspaces
    "create_token", "revoke_my_token", "revoke_org_token",  # personal API tokens
    # service accounts, their tokens, and tokens traded for a workload's identity (SEC-5)
    "create_service_account", "update_service_account", "delete_service_account", "create_service_account_token",
    "revoke_service_account_token", "token_exchange",
    "sign_in", "auth_logout", "backchannel_logout",  # web sign-ins and sign-outs (cookie sessions), bearer sign-ins
    "sign_in_refused",  # a sign-in refused in an organisation (services/read_audit.py)
    "saml_acs", "saml_slo_post",  # SAML sign-ins and the provider's sign-outs (their rows: sign_in, backchannel_logout)
    "sign_out_everywhere", "end_my_session", "sign_out_member",  # sessions ended by the person or an admin
    "create_scim_token", "delete_scim_token",  # who may provision members over SCIM
    "scim_create_user", "scim_set_active", "scim_delete_user", "scim_role_sync",  # the identity provider over SCIM
    "scim_create_group", "scim_replace_group", "scim_patch_group", "scim_delete_group",
    "sso_role_sync", "sso_member_removed",  # roles from the sign-in token's groups
    "put_spending_caps", "spend_cap_warning", "spend_cap_reached",  # spending caps, and spending reaching them
    "put_deployment_limits",  # what each end user of a deployment may call and spend
    "put_project_run_limit", "put_deployment_run_limit",  # their own share of the run queue (OPS-4)
    "mcp_tool_drift",  # an app connector's server changed tools a deployment pinned (runs leave them out)
    "delete_organization", "cancel_organization_deletion", "purge_organization",  # offboarding (E-7)
    "create_legal_hold", "release_legal_hold",  # what is kept from retention, erasure and deletion (SEC-6a)
    "erase_member", "erase_end_user", "api_erase_end_user",  # data-subject erasure (E-7)
    "export_member", "export_end_user", "api_export_end_user",  # and access (E-7)
    "create_org_export", "create_org_export_link", "download_org_export",  # the organisation's data leaving
    "audit_outbox_retried", "audit_outbox_discarded",  # undelivered entries sent again or dropped (command line)
    "update_system_record",  # a deployment's AI-system record: its risk class, owner and purpose
    # the service operator (OPS-7a), in the organisation concerned: its creation, quotas, suspension, support access,
    # and what the operator read about it
    "operator_create_org", "operator_set_quotas", "operator_suspend_org", "operator_resume_org",
    "operator_grant_support", "operator_end_support", "support_access_ended",
    "operator_list_orgs", "operator_read_org", "operator_usage",
})  # fmt: skip

# reads (GET routes, by name) the audit log records at `audit_reads = sensitive` (SEC-6a, `api/audit.note_read`): what
# runs said and did, conversations' state, files and exports leaving, the log itself, and who holds which credential.
# They are security-relevant: forwarded like the actions above
AUDITED_READS = frozenset({
    "get_run", "run_events", "open_trace", "thread_runs",  # a run's input, output, steps and trace
    "get_thread", "thread_history", "thread_checkpoint",  # a conversation's state
    "download_file", "get_app_run_file", "download_table",  # files and tables leaving
    "export_dataset", "items",  # a dataset's examples, long-term memories
    "audit_log",  # the audit log (its export reads it a page at a time)
    "org_tokens", "list_service_account_tokens", "list_deployment_keys",  # who holds which credential
    "list_secrets",  # the names of a project's secrets
    "export_pack", "download_gallery_pack",  # a workflow with its code and dataset leaving as a file (COMP-10)
})  # fmt: skip

FORWARDED, FORWARD_FAILED, FORWARD_DEAD, OUTBOX = (
    observability.AUDIT_FORWARDED, observability.AUDIT_FORWARD_FAILED, observability.AUDIT_FORWARD_DEAD,
    observability.AUDIT_OUTBOX,
)  # fmt: skip

BATCH = 20  # rows claimed at a time
LEASE_S = 300.0  # a claimed row is another server's again after this (the one that claimed it stopped)
BASE_DELAY_S, MAX_DELAY_S = 5.0, 3600.0  # the first retry's delay, doubling up to an hour
ROUND_BUDGET_S = 60.0  # the most one round spends delivering a backlog; the rest is the next round's
GAUGE_EVERY_S = 30.0  # how often the outbox is counted for the gauge


@dataclass(frozen=True)
class AuditEvent:
    org_id: str | None
    actor_id: str | None
    action: str
    target: str
    detail: dict[str, Any]
    ip: str | None = None
    at: datetime = field(default_factory=lambda: datetime.now(UTC))
    id: int | None = None  # the audit entry's id: the same on every delivery of it
    # its place in the organisation's hash chain: the SIEM's copy shows if the stored chain is ever rewritten
    prev_hash: str | None = None
    row_hash: str | None = None

    @classmethod
    def of(cls, row: AuditLog) -> AuditEvent:
        return cls(
            row.org_id, row.actor_id, row.action, row.target, dict(row.detail or {}), row.ip,
            row.created_at or datetime.now(UTC), row.id, row.prev_hash, row.row_hash,
        )  # fmt: skip

    def data(self) -> dict[str, Any]:
        out = asdict(self)
        out["at"] = self.at.isoformat()
        return out


def log_event(event: AuditEvent) -> None:
    """The structured log line: what a log shipper sends on to a SIEM."""
    audit_log.info(
        "audit.event", id=event.id, org_id=event.org_id, actor_id=event.actor_id, action=event.action,
        target=event.target, detail=event.detail, ip=event.ip, at=event.at.isoformat(),
    )  # fmt: skip


class Destination(Protocol):
    """Where entries go. One may also have `send_batch(events)`, which delivers several at once (all or none)."""

    name: str

    async def send(self, event: AuditEvent) -> None:
        """Deliver one entry; raise when it was not accepted."""
        ...

    async def aclose(self) -> None: ...


TIMEOUT_S = 10.0


def http_client(timeout: float = TIMEOUT_S) -> httpx.AsyncClient:
    """The client every destination's requests go through: pinned to the address it checked as it connected (never a
    link-local or cloud metadata one), the operator's proxies kept, no redirects."""
    from agentcanvas.adapters.langchain import pinned

    return pinned.no_metadata_async_client(timeout=timeout, follow_redirects=False)


def _host() -> str:
    """This server's name as syslog and Datadog want it: printable ASCII, at most 255 characters."""
    return "".join(c for c in socket.gethostname() if 33 <= ord(c) <= 126)[:255] or "-"


class WebhookDestination:
    """POSTs entries to `url` as CloudEvents signed with `secret` in the `header` header."""

    name = "webhook"
    header = "agentcanvas-signature"

    def __init__(self, url: str, secret: str, source: str = "agentcanvas", client: httpx.AsyncClient | None = None):
        self.url, self.secret, self.source = url, secret, source
        self.client = client or http_client(5.0)

    @staticmethod
    def cloudevent(event: AuditEvent, source: str) -> dict[str, Any]:
        data = event.data()
        return {
            "specversion": "1.0", "id": f"audit-{event.id}", "source": source,
            "type": f"agentcanvas.audit.{event.action}", "time": data["at"], "tenantid": event.org_id,
            "datacontenttype": "application/json", "data": data,
        }  # fmt: skip

    async def send(self, event: AuditEvent) -> None:
        body = json.dumps(self.cloudevent(event, self.source), default=str).encode()
        r = await self.client.post(
            self.url, content=body,
            headers={"content-type": "application/cloudevents+json", self.header: sign(self.secret, body)},
        )  # fmt: skip
        r.raise_for_status()

    async def aclose(self) -> None:
        await self.client.aclose()


class MaturaDestination(WebhookDestination):
    """The placeholder until Matura has an audit ingest API: signed like Matura's own webhooks."""

    name = "matura"
    header = "matura-signature"


class SplunkHecDestination:
    """Splunk's HTTP Event Collector: one event per entry, `sourcetype` agentcanvas:audit."""

    name = "splunk"

    def __init__(self, url: str, token: str, source: str = "agentcanvas", client: httpx.AsyncClient | None = None):
        self.url, self.token, self.source = url, token, source
        self.client = client or http_client(5.0)

    def body(self, event: AuditEvent) -> dict[str, Any]:
        return {
            "time": round(event.at.timestamp(), 3), "source": self.source, "sourcetype": "agentcanvas:audit",
            "event": event.data(),
        }  # fmt: skip

    async def send(self, event: AuditEvent) -> None:
        r = await self.client.post(self.url, json=self.body(event), headers={"authorization": f"Splunk {self.token}"})
        r.raise_for_status()

    async def aclose(self) -> None:
        await self.client.aclose()


# ------------------------------------------------------------------------------------- severity, CEF ----
# the entries a SOC looks at first: data or access gone for good, the kill switch, keys, who administers, refused
# sign-ins, entries dropped undelivered, an operator's support access. CEF severity 8 (high); other security events
# 5, sensitive reads 3, the rest 1
HIGH_ACTIONS = frozenset({
    "stop_all_runs", "hold_runs", "delete_project", "delete_workflow", "erase", "erase_member", "erase_end_user",
    "api_erase_end_user", "delete_organization", "purge_organization", "sign_in_refused", "put_encryption_key",
    "delete_encryption_key", "rewrap_encryption_key", "audit_outbox_discarded", "mcp_tool_drift", "spend_cap_reached",
    "set_member", "remove_member", "create_role", "update_role", "delete_role", "create_scim_token",
    "scim_delete_user", "sso_member_removed", "operator_grant_support", "operator_suspend_org", "release_legal_hold",
})  # fmt: skip


def severity(action: str) -> int:
    """The entry's CEF severity (0-10)."""
    if action in HIGH_ACTIONS:
        return 8
    if action in SECURITY_ACTIONS:
        return 5
    if action in AUDITED_READS:
        return 3
    return 1


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _cef_header(value: Any) -> str:
    return _CONTROL.sub("", str(value)).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def _cef_value(value: Any) -> str:
    text = _CONTROL.sub("", str(value)).replace("\\", "\\\\").replace("=", "\\=")
    return text.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\r")


def _address(ip: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address((ip or "").strip())) if ip else None
    except ValueError:
        return None


CEF_DETAIL_MAX = 4000  # a custom string field's length in ArcSight's and QRadar's CEF


def cef(event: AuditEvent, host: str = "-") -> str:
    """The entry as a CEF event (`CEF:0|AgentCanvas|AgentCanvas|<version>|<action>|<name>|<severity>|<fields>`): the
    organisation, target, detail (JSON) and the chain's hashes in labelled custom fields."""
    detail = json.dumps(event.detail, default=str, separators=(",", ":"), ensure_ascii=False)
    fields: list[tuple[str, Any]] = [
        ("rt", int(event.at.timestamp() * 1000)), ("externalId", event.id), ("act", event.action),
        ("suser", event.actor_id), ("src", _address(event.ip)), ("dvchost", host),
        ("cs1Label", "organisation"), ("cs1", event.org_id), ("cs2Label", "target"), ("cs2", event.target),
        ("cs3Label", "detail"), ("cs3", detail[:CEF_DETAIL_MAX]), ("cs4Label", "rowHash"), ("cs4", event.row_hash),
        ("cs5Label", "prevHash"), ("cs5", event.prev_hash),
    ]  # fmt: skip
    head = "|".join(
        _cef_header(v)
        for v in ("CEF:0", "AgentCanvas", "AgentCanvas", version.VERSION, event.action, f"audit {event.action}",
                  severity(event.action))
    )  # fmt: skip
    return head + "|" + " ".join(f"{k}={_cef_value(v)}" for k, v in fields if v is not None and v != "")


# --------------------------------------------------------------------------------------------- syslog ----
Connect = Callable[[str, int, "ssl.SSLContext | None", "str | None"], Awaitable[tuple[Any, Any]]]


def syslog_address(address: str) -> tuple[str, str, int]:
    """`tls://host:port` or `tcp://host:port` -> (scheme, host, port); ValueError otherwise."""
    m = re.fullmatch(r"(tls|tcp)://(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.-]+):(\d{1,5})", address.strip())
    if not m or not 0 < int(m.group(3)) < 65536:
        raise ValueError(f"AGENTCANVAS_AUDIT_SYSLOG_ADDRESS is tls://host:port or tcp://host:port, not {address!r}")
    return m.group(1), m.group(2).strip("[]"), int(m.group(3))


async def _open(host: str, port: int, context: ssl.SSLContext | None, server_hostname: str | None) -> tuple[Any, Any]:
    """A connection to the address `host` resolves to, checked first (never a link-local or metadata one)."""
    from agentcanvas.adapters.langchain.pinned import public_addresses
    from agentcanvas.security.addresses import answering

    ip = await answering(await public_addresses(host, port, private=True), port)
    return await asyncio.open_connection(ip, port, ssl=context, server_hostname=server_hostname)


class SyslogDestination:
    """RFC 5424 messages to a syslog receiver over one long-lived TLS (RFC 5425) or TCP connection, each framed with
    its length (octet counting, RFC 6587), carrying the entry as CEF or JSON. Syslog has no acknowledgement: an entry
    is delivered once the connection took it."""

    name = "syslog"

    def __init__(
        self, address: str, fmt: str = "cef", ca_file: str | None = None, facility: int = 13, *,
        connect: Connect | None = None, host: str | None = None,
    ):  # fmt: skip
        self.scheme, self.host, self.port = syslog_address(address)
        if fmt not in ("cef", "json"):
            raise ValueError("AGENTCANVAS_AUDIT_SYSLOG_FORMAT is cef or json")
        self.format, self.facility = fmt, facility
        self.context: ssl.SSLContext | None = None
        if self.scheme == "tls":
            self.context = ssl.create_default_context(cafile=ca_file)
            self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.connect: Connect = connect or _open
        self.hostname = host or _host()
        self._conn: tuple[Any, Any] | None = None
        self._lock = asyncio.Lock()

    def message(self, event: AuditEvent) -> bytes:
        sev = severity(event.action)
        level = 4 if sev >= 7 else 5 if sev >= 5 else 6  # warning, notice, informational
        at = event.at if event.at.tzinfo else event.at.replace(tzinfo=UTC)
        stamp = at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        body = (
            cef(event, self.hostname) if self.format == "cef"
            else json.dumps(event.data(), default=str, separators=(",", ":"), ensure_ascii=False)
        )  # fmt: skip
        pri = self.facility * 8 + level
        return f"<{pri}>1 {stamp} {self.hostname} agentcanvas {os.getpid()} audit - {body}".encode()

    def frame(self, event: AuditEvent) -> bytes:
        msg = self.message(event)
        return str(len(msg)).encode() + b" " + msg

    async def _connection(self) -> Any:
        if self._conn is not None:
            reader, writer = self._conn
            if not (reader.at_eof() or writer.is_closing()):  # the receiver closed it: open another
                return writer
            await self._drop()
        hostname = self.host if self.context is not None else None
        self._conn = await asyncio.wait_for(self.connect(self.host, self.port, self.context, hostname), TIMEOUT_S)
        return self._conn[1]

    async def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            conn[1].close()
            try:
                await asyncio.wait_for(conn[1].wait_closed(), 2.0)
            except (OSError, TimeoutError):
                pass

    async def send(self, event: AuditEvent) -> None:
        await self.send_batch([event])

    async def send_batch(self, events: Sequence[AuditEvent]) -> None:
        data = b"".join(self.frame(e) for e in events)
        async with self._lock:
            for attempt in (1, 2):  # a connection the receiver dropped since: once more on a new one
                try:
                    writer = await self._connection()
                    writer.write(data)
                    await asyncio.wait_for(writer.drain(), TIMEOUT_S)
                    return
                except (OSError, TimeoutError):
                    await self._drop()
                    if attempt == 2:
                        raise

    async def aclose(self) -> None:
        await self._drop()


# ----------------------------------------------------------------------------------- Microsoft Sentinel ----
class SentinelDestination:
    """Microsoft Sentinel's Log Analytics workspace, through Azure Monitor's Logs Ingestion API: the entries of a batch
    in one POST to the data collection rule's stream, as rows with the columns below (docs: Security events)."""

    name = "sentinel"
    API_VERSION = "2023-01-01"
    # data collection endpoints (and workspaces' own ingestion endpoints), in the public and sovereign clouds: the
    # server's Azure token is sent nowhere else
    HOSTS = (".ingest.monitor.azure.com", ".ingest.monitor.azure.us", ".ingest.monitor.azure.cn")
    # what the token is for: each cloud has an audience of its own, https://monitor.azure.<com|us|cn>
    SCOPE = "https://monitor.azure.{cloud}//.default"

    def __init__(
        self, endpoint: str, dcr_id: str, stream: str, *, credential: Any = None,
        client: httpx.AsyncClient | None = None,
    ):  # fmt: skip
        url = httpx.URL(endpoint.strip().rstrip("/"))
        if url.scheme != "https" or not url.host.endswith(self.HOSTS):
            raise ValueError(
                "AGENTCANVAS_AUDIT_SENTINEL_ENDPOINT must be a data collection endpoint, "
                f"https://<name>.<region>.ingest.monitor.azure.com, not {endpoint!r}"
            )
        if not re.fullmatch(r"dcr-[0-9a-f]{32}", dcr_id.strip()):
            raise ValueError("AGENTCANVAS_AUDIT_SENTINEL_DCR_ID must be the rule's immutable id, dcr-<32 hex digits>")
        if not re.fullmatch(r"(Custom|Microsoft)-[A-Za-z0-9_]{1,200}", stream):
            raise ValueError("AGENTCANVAS_AUDIT_SENTINEL_STREAM must be a stream such as Custom-AgentCanvasAudit_CL")
        self.url = f"{url}/dataCollectionRules/{dcr_id.strip()}/streams/{stream}?api-version={self.API_VERSION}"
        self.scope = self.SCOPE.format(cloud=url.host.rpartition(".")[2])
        if credential is None:
            from agentcanvas.security.kms_http import AzureCredential

            credential = AzureCredential()
        self.credential = credential
        self.client = client or http_client()

    @staticmethod
    def record(event: AuditEvent) -> dict[str, Any]:
        return {
            "TimeGenerated": event.data()["at"], "AuditId": event.id, "OrgId": event.org_id, "ActorId": event.actor_id,
            "Action": event.action, "Target": event.target, "Detail": event.detail, "SourceIp": event.ip,
            "Severity": severity(event.action), "PrevHash": event.prev_hash, "RowHash": event.row_hash,
        }  # fmt: skip

    async def send(self, event: AuditEvent) -> None:
        await self.send_batch([event])

    async def send_batch(self, events: Sequence[AuditEvent]) -> None:
        token = await asyncio.to_thread(self.credential.token, self.scope)
        body = json.dumps([self.record(e) for e in events], default=str).encode()
        r = await self.client.post(
            self.url, content=body, headers={"authorization": f"Bearer {token}", "content-type": "application/json"}
        )
        r.raise_for_status()

    async def aclose(self) -> None:
        await self.client.aclose()


# ---------------------------------------------------------------------------------------------- Datadog ----
DATADOG_SITE = re.compile(r"(?:[a-z0-9-]+\.)?(?:datadoghq\.com|datadoghq\.eu|ddog-gov\.com)")


def _tag(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_\-./:]", "_", str(value))[:200]


class DatadogDestination:
    """Datadog Logs (`/api/v2/logs` of the site's intake): a batch in one POST, each entry under the `audit`
    attribute, tagged with its organisation and action."""

    name = "datadog"

    def __init__(
        self, api_key: str, site: str = "datadoghq.com", env: str = "", *, client: httpx.AsyncClient | None = None
    ):
        site = site.strip().lower()
        if not DATADOG_SITE.fullmatch(site):
            raise ValueError(f"AGENTCANVAS_AUDIT_DATADOG_SITE must be a Datadog site (e.g. datadoghq.eu), not {site!r}")
        self.url = f"https://http-intake.logs.{site}/api/v2/logs"
        self.api_key, self.env = api_key, env
        self.hostname = _host()
        self.client = client or http_client()

    def entry(self, event: AuditEvent) -> dict[str, Any]:
        tags = [f"org_id:{_tag(event.org_id)}", f"action:{_tag(event.action)}"] + (
            [f"env:{_tag(self.env)}"] if self.env else []
        )
        return {
            "ddsource": "agentcanvas", "service": "agentcanvas", "hostname": self.hostname, "ddtags": ",".join(tags),
            "status": "warn" if severity(event.action) >= 7 else "info",
            "message": f"audit {event.action} {event.target}"[:1000], "audit": event.data(),
        }  # fmt: skip

    async def send(self, event: AuditEvent) -> None:
        await self.send_batch([event])

    async def send_batch(self, events: Sequence[AuditEvent]) -> None:
        body = json.dumps([self.entry(e) for e in events], default=str).encode()
        r = await self.client.post(
            self.url, content=body, headers={"dd-api-key": self.api_key, "content-type": "application/json"}
        )
        r.raise_for_status()

    async def aclose(self) -> None:
        await self.client.aclose()


# --------------------------------------------------------------------------------------------- S3 bucket ----
def s3_store(settings: Any, bucket: str, prefix: str, what: str, transport: Any = None) -> Any:
    """An S3 bucket reached with the blob store's address and credentials (`AGENTCANVAS_BLOB_S3_*`), through the
    pinned transport (never a link-local or metadata address)."""
    from agentcanvas.adapters.langchain.pinned import no_metadata_transport
    from agentcanvas.storage import blob

    if not settings.blob_s3_endpoint:
        raise ValueError(f"{what} needs AGENTCANVAS_BLOB_S3_ENDPOINT (and the AGENTCANVAS_BLOB_S3_* credentials)")
    creds = blob.CredentialChain(
        settings.blob_s3_region, settings.blob_s3_access_key_id, settings.blob_s3_secret_access_key
    )
    return blob.S3BlobStore(
        settings.blob_s3_endpoint, bucket, settings.blob_s3_region, prefix, creds,
        virtual_hosted=settings.blob_s3_virtual_hosted, transport=transport or no_metadata_transport(),
    )  # fmt: skip


class S3Destination:
    """JSON-lines files in a bucket, one per organisation and batch: `<prefix>/<org>/<yyyy>/<mm>/<dd>/<first id>-<last
    id>.jsonl` (`_server` for entries of no organisation). A batch sent again writes the same names. With
    `retention_days`, each file is locked (S3 Object Lock, compliance mode) for that long."""

    name = "s3"

    def __init__(self, store: Any, retention_days: int = 0):
        self.store, self.retention_days = store, retention_days

    @staticmethod
    def key(org_id: str | None, events: Sequence[AuditEvent]) -> str:
        at = events[0].at if events[0].at.tzinfo else events[0].at.replace(tzinfo=UTC)
        org = org_id if org_id and re.fullmatch(r"[A-Za-z0-9._-]{1,200}", org_id) else "_server"
        first, last = events[0].id or 0, events[-1].id or 0
        return f"{org}/{at.astimezone(UTC):%Y/%m/%d}/{first:012d}-{last:012d}.jsonl"

    async def send(self, event: AuditEvent) -> None:
        await self.send_batch([event])

    async def send_batch(self, events: Sequence[AuditEvent]) -> None:
        by_org: dict[str | None, list[AuditEvent]] = defaultdict(list)
        for e in events:
            by_org[e.org_id].append(e)
        for org_id, group in by_org.items():
            body = b"".join(
                json.dumps(e.data(), default=str, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
                for e in group
            )
            key = self.key(org_id, group)
            if self.retention_days:
                until = datetime.now(UTC) + timedelta(days=self.retention_days)
                await self.store.put_locked(key, body, "COMPLIANCE", until)
            else:
                await self.store.put(key, body)

    async def aclose(self) -> None:
        await self.store.aclose()


def _syslog_local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def configured(settings: Any) -> list[str]:
    """The destinations the settings name, for people; nothing is opened or checked (`destinations_for` does)."""
    sinks = {
        "CloudEvents webhook": settings.audit_sink_url, "Splunk": settings.audit_splunk_hec_url,
        "syslog": settings.audit_syslog_address, "Sentinel": settings.audit_sentinel_endpoint,
        "Datadog": settings.audit_datadog_api_key, "S3": settings.audit_s3_bucket,
        "Matura": settings.auth_mode == "matura" and settings.matura_audit_url and settings.matura_webhook_secret,
    }  # fmt: skip
    return [name for name, value in sinks.items() if value]


def destinations_for(settings: Any) -> list[Destination]:
    """The destinations the settings configure; a half-configured one stops the start with what is missing."""
    out: list[Destination] = []
    if settings.audit_sink_url:
        if not settings.audit_sink_secret:
            raise ValueError("AGENTCANVAS_AUDIT_SINK_URL needs AGENTCANVAS_AUDIT_SINK_SECRET to sign the events")
        out.append(WebhookDestination(settings.audit_sink_url, settings.audit_sink_secret))
    if settings.audit_splunk_hec_url:
        if not settings.audit_splunk_hec_token:
            raise ValueError("AGENTCANVAS_AUDIT_SPLUNK_HEC_URL needs AGENTCANVAS_AUDIT_SPLUNK_HEC_TOKEN")
        if settings.env in ("staging", "prod") and not settings.audit_splunk_hec_url.startswith("https://"):
            raise ValueError("AGENTCANVAS_AUDIT_SPLUNK_HEC_URL must be https:// here: the token would travel in clear")
        out.append(SplunkHecDestination(settings.audit_splunk_hec_url, settings.audit_splunk_hec_token))
    if settings.auth_mode == "matura" and settings.matura_audit_url and settings.matura_webhook_secret:
        out.append(MaturaDestination(settings.matura_audit_url, settings.matura_webhook_secret))
    if settings.audit_syslog_address:
        scheme, host, _ = syslog_address(settings.audit_syslog_address)
        if scheme == "tcp" and settings.env in ("staging", "prod") and not _syslog_local(host):
            raise ValueError(
                "AGENTCANVAS_AUDIT_SYSLOG_ADDRESS must be tls:// here (tcp:// only to this host, a local relay): the "
                "entries would travel in clear"
            )
        out.append(SyslogDestination(
            settings.audit_syslog_address, settings.audit_syslog_format, settings.audit_syslog_ca_file,
            settings.audit_syslog_facility,
        ))  # fmt: skip
    if settings.audit_sentinel_endpoint or settings.audit_sentinel_dcr_id:
        if not (settings.audit_sentinel_endpoint and settings.audit_sentinel_dcr_id):
            raise ValueError("AGENTCANVAS_AUDIT_SENTINEL_ENDPOINT and AGENTCANVAS_AUDIT_SENTINEL_DCR_ID go together")
        out.append(SentinelDestination(
            settings.audit_sentinel_endpoint, settings.audit_sentinel_dcr_id, settings.audit_sentinel_stream
        ))  # fmt: skip
    if settings.audit_datadog_api_key:
        out.append(DatadogDestination(settings.audit_datadog_api_key, settings.audit_datadog_site, settings.env))
    if settings.audit_s3_bucket:
        store = s3_store(settings, settings.audit_s3_bucket, settings.audit_s3_prefix, "AGENTCANVAS_AUDIT_S3_BUCKET")
        out.append(S3Destination(store, settings.audit_s3_retention_days))
    return out


@dataclass(frozen=True)
class Forwarding:
    """What `AuditRepo.add` forwards: the names of the configured destinations, and whether every entry goes."""

    destinations: tuple[str, ...] = ()
    forward_all: bool = False

    def forwards(self, action: str) -> bool:
        return self.forward_all or action in SECURITY_ACTIONS or action in AUDITED_READS


_forwarding = Forwarding()


def install(forwarding: Forwarding) -> None:
    """Set at start-up from the settings (the API, and the command line tools)."""
    global _forwarding  # noqa: PLW0603 - one setting per process, chosen by the server
    _forwarding = forwarding


def forwarding() -> Forwarding:
    return _forwarding


def retry_delay(attempts: int) -> float:
    """Seconds before the next try after `attempts` failed ones: 5 s doubling to an hour, give or take a fifth so
    servers that failed together do not retry together."""
    return min(BASE_DELAY_S * 2 ** max(attempts - 1, 0), MAX_DELAY_S) * random.uniform(0.8, 1.2)


def _reason(exc: Exception) -> str:
    """What went wrong, short and without the request (its URL may carry a token)."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return f"{type(exc).__name__}: {exc}"[:300]


@dataclass
class _Claimed:
    outbox_id: int
    destination: str
    attempts: int
    event: AuditEvent


class AuditForwarder:
    """Delivers the outbox to the destinations (every API server runs one; they share the rows)."""

    def __init__(
        self, db: Any, destinations: Sequence[Destination], *, max_attempts: int = 24, interval_s: float = 2.0
    ):
        self.db, self.max_attempts, self.interval_s = db, max_attempts, interval_s
        self.destinations = {d.name: d for d in destinations}
        self._task: asyncio.Task | None = None
        self._counted_at = 0.0

    def start(self) -> None:
        observability.job_started("audit_forward")
        self._task = asyncio.create_task(self._loop(), name="audit_forward")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def aclose(self) -> None:
        await self.stop()
        for d in self.destinations.values():
            await d.aclose()

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("audit_forward"):
                    await self.drain()
            except Exception:
                log.exception("audit.forward_round_failed")
            await asyncio.sleep(self.interval_s)

    async def drain(self, now: datetime | None = None) -> int:
        """Deliver what is due, a batch at a time, within the round's time budget; the number delivered."""
        start, delivered = time.monotonic(), 0
        while time.monotonic() - start < ROUND_BUDGET_S:
            claimed, ok = await self.tick(now)
            delivered += ok
            if claimed < BATCH:
                break
        if time.monotonic() - self._counted_at > GAUGE_EVERY_S:
            await self.count()
        return delivered

    async def tick(self, now: datetime | None = None) -> tuple[int, int]:
        """One batch: claim due rows, send them, record the outcomes. (rows claimed, rows delivered)."""
        now = now or datetime.now(UTC)
        claimed = await self._claim(now)
        if not claimed:
            return 0, 0
        by_destination: dict[str, list[_Claimed]] = defaultdict(list)
        for c in claimed:
            by_destination[c.destination].append(c)
        outcomes: dict[int, str | None] = {}  # outbox id -> None (delivered) or why it failed
        await asyncio.gather(*(self._send(self.destinations[n], rows, outcomes) for n, rows in by_destination.items()))
        await self._settle(now, claimed, outcomes)
        return len(claimed), sum(1 for c in claimed if c.outbox_id in outcomes and outcomes[c.outbox_id] is None)

    async def _claim(self, now: datetime) -> list[_Claimed]:
        """Due rows of this server's destinations, leased so no other server sends them meanwhile. On Postgres the
        rows are locked while they are leased, and rows another server is leasing are skipped, not waited for."""
        if not self.destinations:
            return []
        async with self.db.sessionmaker() as s:
            ids = list(
                (
                    await s.scalars(
                        select(AuditOutbox.id)
                        .where(AuditOutbox.state == "pending", AuditOutbox.next_attempt_at <= now)
                        .where(AuditOutbox.destination.in_(list(self.destinations)))
                        .order_by(AuditOutbox.next_attempt_at, AuditOutbox.id)
                        .limit(BATCH)
                        .with_for_update(skip_locked=True)
                    )
                ).all()
            )
            if not ids:
                await s.rollback()
                return []
            # checked again as it is leased: SQLite has no row locks, so another server may have leased it since
            leased = await s.scalars(
                update(AuditOutbox)
                .where(AuditOutbox.id.in_(ids), AuditOutbox.state == "pending", AuditOutbox.next_attempt_at <= now)
                .values(attempts=AuditOutbox.attempts + 1, next_attempt_at=now + timedelta(seconds=LEASE_S))
                .returning(AuditOutbox.id)
            )
            ids = list(leased.all())
            rows = (
                await s.execute(
                    select(AuditOutbox.id, AuditOutbox.destination, AuditOutbox.attempts, AuditLog)
                    .join(AuditLog, AuditLog.id == AuditOutbox.audit_id)
                    .where(AuditOutbox.id.in_(ids))
                    .order_by(AuditOutbox.id)
                )
            ).all()
            await s.commit()
        return [_Claimed(oid, dest, attempts, AuditEvent.of(row)) for oid, dest, attempts, row in rows]

    async def _send(self, dest: Destination, rows: list[_Claimed], outcomes: dict[int, str | None]) -> None:
        """In order; after a failure the rest wait for the retry too (the destination is likely down). A destination
        that takes a batch gets them at once: its failure counts as the first row's attempt, the rest wait."""
        batch = getattr(dest, "send_batch", None)
        if batch is not None:
            try:
                await batch([c.event for c in rows])
            except Exception as exc:  # noqa: BLE001 - recorded on the row and retried
                outcomes[rows[0].outbox_id] = _reason(exc)
                return
            outcomes.update({c.outbox_id: None for c in rows})
            return
        for c in rows:
            try:
                await dest.send(c.event)
            except Exception as exc:  # noqa: BLE001 - recorded on the row and retried
                outcomes[c.outbox_id] = _reason(exc)
                return
            outcomes[c.outbox_id] = None

    async def _settle(self, now: datetime, claimed: list[_Claimed], outcomes: dict[int, str | None]) -> None:
        delivered = [c.outbox_id for c in claimed if c.outbox_id in outcomes and outcomes[c.outbox_id] is None]
        async with self.db.sessionmaker() as s:
            if delivered:
                await s.execute(delete(AuditOutbox).where(AuditOutbox.id.in_(delivered)))
            retry_at: dict[str, datetime] = {}
            for c in claimed:  # the failures first: the rows not tried wait as long as the one that failed
                why = outcomes.get(c.outbox_id)
                if c.outbox_id not in outcomes or why is None:
                    continue
                values: dict[str, Any] = {"last_error": why}
                if c.attempts >= self.max_attempts:
                    values["state"] = "dead"
                    FORWARD_DEAD.labels(destination=c.destination).inc()
                    log.error(
                        "audit.forward_dead", destination=c.destination, audit_id=c.event.id, action=c.event.action,
                        attempts=c.attempts, error=why,
                        hint="kept in the outbox: `python -m agentcanvas.audit retry` sends it again",
                    )  # fmt: skip
                else:
                    values["next_attempt_at"] = now + timedelta(seconds=retry_delay(c.attempts))
                    log.warning(
                        "audit.forward_failed", destination=c.destination, audit_id=c.event.id,
                        action=c.event.action, attempts=c.attempts, error=why,
                    )  # fmt: skip
                retry_at[c.destination] = values.get("next_attempt_at", now + timedelta(seconds=BASE_DELAY_S))
                FORWARD_FAILED.labels(destination=c.destination).inc()
                await s.execute(update(AuditOutbox).where(AuditOutbox.id == c.outbox_id).values(**values))
            untried = [c for c in claimed if c.outbox_id not in outcomes]
            for c in untried:  # not an attempt: give it back
                await s.execute(
                    update(AuditOutbox)
                    .where(AuditOutbox.id == c.outbox_id)
                    .values(attempts=AuditOutbox.attempts - 1, next_attempt_at=retry_at.get(c.destination, now))
                )
            await s.commit()
        for c in claimed:
            if c.outbox_id in delivered:
                FORWARDED.labels(destination=c.destination).inc()

    async def count(self) -> dict[tuple[str, str], int]:
        """The outbox by destination and state, into the gauge (every server reports the same numbers)."""
        async with self.db.sessionmaker() as s:
            rows = (
                await s.execute(
                    select(AuditOutbox.destination, AuditOutbox.state, func.count()).group_by(
                        AuditOutbox.destination, AuditOutbox.state
                    )
                )
            ).all()
        counts = {(name, state): 0 for name in self.destinations for state in ("pending", "dead")}
        counts.update({(d, st): n for d, st, n in rows})
        for (d, st), n in counts.items():
            OUTBOX.labels(destination=d, state=st).set(n)
        self._counted_at = time.monotonic()
        return counts
