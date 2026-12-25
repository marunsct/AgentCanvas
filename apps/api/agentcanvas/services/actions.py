"""Flow steps that act, on the server (HELP-1a, HELP-1b): action connections, the server's action gateway, and the
registry of kinds of action other parts of the server extend.

**Providers (the SPI).** A kind of action is an `ActionProvider` (adapters/langchain/actions.py) registered with
`register_provider`; a step type runs one with `register_step_type`. The built-ins are `http` (the HTTP request step),
`email` (Send email), `message` (Post message) and `row` (Add row). App connectors (COMP-3) register the provider
`connector` (connectors/blocks.py), whose `send` calls their connector; it gets the run (`ActionContext`) like the
built-ins, and the same preview, once-only claims, per-run cap, kill switch and audit around it.

**Connections.** A project's `connection` rows are where its steps send from: an SMTP server (`smtp`), how to sign
in to a web API (`http_auth`: an API key, a bearer token or a user name and password, for the hosts it lists only),
a Slack incoming webhook (`slack_webhook`) or bot (`slack_bot`), a Teams workflow webhook (`teams_webhook`), or any
webhook (`webhook`, which takes messages and rows). A mailbox (`imap`) is not for steps: e-mail triggers read the
mail that arrives in it (services/mail_in.py, HELP-4). What may be shown is kept in `config`; the secret part (a
password, a token, a webhook's address) in `secret_enc`, encrypted with the organisation's data key. Builders manage
them (api/v1/action_connections.py); nobody reads a secret back.

**The gateway.** `ServerActions` is a project's: it reads and decrypts its connections, claims each live send in
`event_dedup` (handler "action", value the send's key, event id the run), counts a run's live actions there, sees the
kill switch's mark on the run, and writes each live action to the audit log ("flow_action").
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.adapters.langchain import actions as acts
from agentcanvas.adapters.langchain.actions import (
    ActionError,
    ActionGateway,
    ActionProvider,
    Connection,
    Policy,
)
from agentcanvas.connectors import blocks as _blocks  # noqa: F401 - registers the business app provider ("connector")
from agentcanvas.db.models import AuditLog, EventDedup, Project, Run
from agentcanvas.db.models import Connection as ConnectionRow
from agentcanvas.db.repositories import AuditRepo
from agentcanvas.errors import InvalidInput
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.security.kms import Keyring
from agentcanvas.settings import Settings

log = get_logger(__name__)

HANDLER = "action"  # event_dedup.handler of the claims
AUDIT_ACTION = "flow_action"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,99}$")
HOST = re.compile(r"^(\*\.)?[A-Za-z0-9]([A-Za-z0-9-]{0,62})(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}))*\.?$")
SMTP_SECURITY = ("starttls", "tls", "none")
MAX_HOSTS = 20


# ------------------------------------------------------------------------------------------------ registry ---
def register_provider(provider: ActionProvider, *, replace: bool = False) -> ActionProvider:
    """Make a kind of action available to flow steps (see the module's docstring)."""
    return acts.register(provider, replace=replace)


def register_step_type(node_type: str, kind: str) -> None:
    acts.register_type(node_type, kind)


def providers() -> dict[str, ActionProvider]:
    return dict(acts.PROVIDERS)


# ---------------------------------------------------------------------------------------- connection kinds ---
KINDS: dict[str, dict[str, Any]] = {
    "smtp": {
        "label": "E-mail (SMTP server)",
        "config": ("host", "port", "security", "username", "from"),
        "secret": ("password",),
        "steps": ("action.email",),
    },
    "http_auth": {
        "label": "Web API sign-in",
        "config": ("scheme", "header", "username", "hosts", "test_url"),
        "secret": ("token", "password"),
        "steps": ("action.http",),
    },
    "slack_webhook": {
        "label": "Slack (incoming webhook)",
        "config": ("channel", "host"),
        "secret": ("url",),
        "steps": ("action.message",),
    },
    "slack_bot": {
        "label": "Slack (bot token)",
        "config": ("channel",),
        "secret": ("token",),
        "steps": ("action.message",),
    },
    "teams_webhook": {
        "label": "Microsoft Teams (workflow webhook)",
        "config": ("channel", "host"),
        "secret": ("url",),
        "steps": ("action.message",),
    },
    "webhook": {
        "label": "Webhook (Zapier, Make, Power Automate…)",
        "config": ("allow_private_network", "host"),
        "secret": ("url", "token"),
        "steps": ("action.message", "action.add_row"),
    },
    "imap": {
        "label": "Mailbox (IMAP, for e-mail triggers)",
        "config": ("host", "port", "security", "username", "address"),
        "secret": ("password",),
        "steps": (),
    },
}
URL_KINDS = ("slack_webhook", "teams_webhook", "webhook")  # their address is their secret
IMAP_SECURITY = ("tls", "starttls")


def _text(value: Any, what: str, *, required: bool = False, limit: int = 500) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise InvalidInput(f"the connection needs {what}")
        return None
    if not isinstance(value, str) or len(value) > limit or "\n" in value or "\r" in value:
        raise InvalidInput(f"{what} is not valid")
    return value.strip()


def check_connection(kind: str, config: dict[str, Any], secret: dict[str, Any]) -> tuple[dict[str, Any], dict]:
    """The connection's settings and secret as kept, or `InvalidInput` saying what is wrong. `secret` holds only the
    parts given now (the kept ones are merged by the caller first)."""
    if kind not in KINDS:
        raise InvalidInput(f"unknown connection kind '{kind}'; one of: {', '.join(KINDS)}")
    unknown = set(config) - set(KINDS[kind]["config"])
    if unknown:
        raise InvalidInput(f"a {kind} connection has no setting {', '.join(sorted(unknown))}")
    unknown = set(secret) - set(KINDS[kind]["secret"])
    if unknown:
        raise InvalidInput(f"a {kind} connection keeps no secret {', '.join(sorted(unknown))}")
    if kind == "smtp":
        host = _text(config.get("host"), "the mail server's host", required=True, limit=253)
        assert host is not None
        if not HOST.match(host) or host.startswith("*"):
            raise InvalidInput(f"'{host}' is not a host name")
        port = config.get("port", 587)
        if not isinstance(port, int) or not 1 <= port <= 65535:
            raise InvalidInput("the port is a number from 1 to 65535")
        security = config.get("security") or "starttls"
        if security not in SMTP_SECURITY:
            raise InvalidInput(f"security is one of: {', '.join(SMTP_SECURITY)}")
        sender = _text(config.get("from"), "a From address", required=True, limit=320)
        assert sender is not None
        if not acts.EMAIL.match(sender):
            raise InvalidInput(f"'{sender}' is not an e-mail address")
        out = {
            "host": host,
            "port": port,
            "security": security,
            "from": sender,
            "username": _text(config.get("username"), "the user name"),
        }
        if security == "none" and out["username"]:
            raise InvalidInput("a password is never sent without encryption: choose starttls or tls")
        return {k: v for k, v in out.items() if v is not None}, {k: v for k, v in secret.items() if v}
    if kind in URL_KINDS or kind == "slack_bot":
        return _check_messaging(kind, config, secret)
    if kind == "imap":
        return _check_imap(config, secret)
    scheme = config.get("scheme") or "bearer"
    if scheme not in acts.HTTP_AUTH_SCHEMES:
        raise InvalidInput(f"the sign-in is one of: {', '.join(acts.HTTP_AUTH_SCHEMES)}")
    hosts = config.get("hosts") or []
    if not isinstance(hosts, list) or not hosts or len(hosts) > MAX_HOSTS:
        raise InvalidInput(f"list the hosts the key may be sent to (1 to {MAX_HOSTS}), e.g. api.example.com")
    clean = []
    for given in hosts:
        h = str(given).strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
        if not HOST.match(h) or h.startswith("*") or "." not in h.rstrip("."):
            raise InvalidInput(f"'{h}' is not a host name (e.g. api.example.com)")
        clean.append(h.rstrip("."))
    out = {"scheme": scheme, "hosts": clean}
    if scheme == "api_key":
        header = _text(config.get("header"), "the header name", limit=100) or "X-API-Key"
        if not re.match(r"^[A-Za-z0-9-]+$", header):
            raise InvalidInput(f"'{header}' is not a header name")
        out["header"] = header
    if scheme == "basic":
        out["username"] = _text(config.get("username"), "the user name", required=True)
    test_url = _text(config.get("test_url"), "the test address", limit=2000)
    if test_url:
        from urllib.parse import urlsplit

        parts = urlsplit(test_url)
        if parts.scheme != "https" or not acts._host_allowed(parts.hostname or "", clean):
            raise InvalidInput("the test address is an https address on one of the connection's hosts")
        out["test_url"] = test_url
    return out, {k: v for k, v in secret.items() if v}


def _check_imap(config: dict[str, Any], secret: dict[str, Any]) -> tuple[dict[str, Any], dict]:
    """A mailbox's settings: its server (TLS, or STARTTLS: the password is never sent in the clear), the user that
    signs in, and the address mail is sent to (shown to people as where to send, the user name when it is one)."""
    host = _text(config.get("host"), "the mail server's host", required=True, limit=253)
    assert host is not None
    if not HOST.match(host) or host.startswith("*"):
        raise InvalidInput(f"'{host}' is not a host name")
    security = config.get("security") or "tls"
    if security not in IMAP_SECURITY:
        raise InvalidInput(f"security is one of: {', '.join(IMAP_SECURITY)}")
    port = config.get("port", 993 if security == "tls" else 143)
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise InvalidInput("the port is a number from 1 to 65535")
    username = _text(config.get("username"), "the user name", required=True, limit=320)
    address = _text(config.get("address"), "the mailbox's address", limit=320)
    if address is None and username and acts.EMAIL.match(username):
        address = username
    if address is not None and not acts.EMAIL.match(address):
        raise InvalidInput(f"'{address}' is not an e-mail address")
    out = {"host": host, "port": port, "security": security, "username": username, "address": address}
    return {k: v for k, v in out.items() if v is not None}, {k: v for k, v in secret.items() if v}


def _check_messaging(kind: str, config: dict[str, Any], secret: dict[str, Any]) -> tuple[dict[str, Any], dict]:
    """A Slack, Teams or webhook connection's settings: its address (the secret) is checked when given; `host` is
    kept from it, to show where it goes."""
    from urllib.parse import urlsplit

    from agentcanvas.services.notifier import check_slack_url, check_webhook_url

    out: dict[str, Any] = {}
    kept = {k: v for k, v in secret.items() if v}
    channel = _text(config.get("channel"), "the channel", limit=80)
    if channel:
        if kind == "slack_bot" and not acts.SLACK_CHANNEL.match(channel):
            raise InvalidInput(f"'{channel}' is not a Slack channel: #support, or its ID (C0…)")
        out["channel"] = channel
    if kind == "webhook" and config.get("allow_private_network") is not None:
        if not isinstance(config["allow_private_network"], bool):
            raise InvalidInput("allow_private_network is true or false")
        out["allow_private_network"] = config["allow_private_network"]
    url = kept.get("url")
    if url is not None:
        url = _text(url, "the address", required=True, limit=2000)
        assert url is not None
        if kind == "slack_webhook":
            url = check_slack_url(url)
        elif kind == "teams_webhook":
            parts = urlsplit(url)
            if parts.scheme != "https" or not acts._host_allowed(parts.hostname or "", acts.TEAMS_HOSTS):
                raise InvalidInput(
                    "a Teams workflow webhook address looks like https://….logic.azure.com/workflows/… or "
                    "https://….api.powerplatform.com/…: in Teams, add the workflow “Post to a channel when a webhook "
                    "request is received” and copy its address"
                )
        else:
            url = check_webhook_url(url, allow_private=bool(out.get("allow_private_network")))
        kept["url"] = url
        out["host"] = urlsplit(url).hostname
    if kind == "slack_bot" and kept.get("token") and not str(kept["token"]).startswith("xox"):
        raise InvalidInput("a Slack bot token starts with xoxb- (in the Slack app: OAuth & Permissions)")
    return out, kept


def missing_secret(kind: str, config: dict[str, Any], secret: dict[str, Any]) -> str | None:
    """What a connection still needs before it can be used (for its status), or None."""
    if kind in URL_KINDS:
        return None if secret.get("url") else "its address (the webhook URL)"
    if kind == "slack_bot":
        return None if secret.get("token") else "its bot token"
    if kind == "http_auth":
        need = "password" if config.get("scheme") == "basic" else "token"
        return None if secret.get(need) else f"its {need.replace('token', 'key or token')}"
    if kind == "smtp" and config.get("username") and not secret.get("password"):
        return "the password of its user"
    if kind == "imap" and not secret.get("password"):
        return "the password of its user"
    return None


async def decrypt(session: AsyncSession, keyring: Keyring, org_id: str, row: ConnectionRow) -> dict[str, Any]:
    if not row.secret_enc:
        return {}
    f = await keyring.fernet(session, org_id)
    return json.loads(f.decrypt(row.secret_enc))


async def encrypt(session: AsyncSession, keyring: Keyring, org_id: str, secret: dict[str, Any]) -> bytes | None:
    if not secret:
        return None
    f = await keyring.fernet(session, org_id)
    return f.encrypt(json.dumps(secret).encode())


async def test_connection(conn: Connection, *, public_only: bool, transport: Any = None) -> None:
    """Try a connection without sending anything: sign in to its mail server, or call its test address (or resolve
    its hosts). Raises `ActionError` saying what went wrong."""
    if conn.kind == "smtp":
        await acts.test_smtp({**conn.config, **conn.secret}, public_only=public_only)
        return
    if conn.kind == "http_auth":
        from agentcanvas.adapters.langchain.nodes import ToolException, _reachable_addresses, http_request

        hosts = [str(h) for h in conn.config.get("hosts") or []]
        try:
            if conn.config.get("test_url"):
                answer = await http_request(
                    "GET",
                    str(conn.config["test_url"]),
                    allowed=hosts,
                    who=f"the connection '{conn.name}'",
                    headers=acts.auth_headers(conn),
                    timeout=15,
                    max_bytes=4000,
                    transport=transport,
                )
                if answer.status_code >= 400:
                    raise ActionError(f"the test address answered HTTP {answer.status_code}")
            elif transport is None:
                for h in hosts:
                    await _reachable_addresses(h, 443, private_ok=not public_only)
        except ToolException as exc:
            raise ActionError(str(exc)) from None
        except ActionError:
            raise
        except Exception as exc:  # noqa: BLE001 - a network failure, said plainly
            raise ActionError(f"{type(exc).__name__}: {str(exc)[:200]}") from None
        return
    if conn.kind == "slack_bot":
        await _test_slack_bot(conn, transport)
        return
    if conn.kind == "imap":
        from agentcanvas.services import mail_in

        await mail_in.test_imap(conn, public_only=public_only)
        return
    if conn.kind in URL_KINDS:
        await _test_webhook(conn, public_only=public_only, transport=transport)
        return
    raise ActionError(f"no test for {conn.kind} connections")


async def _test_slack_bot(conn: Connection, transport: Any) -> None:
    """Ask Slack who the token is (auth.test): nothing is posted."""
    from agentcanvas.adapters.langchain.nodes import ToolException, http_request

    try:
        answer = await http_request(
            "POST", "https://slack.com/api/auth.test", allowed=["slack.com"], who=f"the connection '{conn.name}'",
            headers={"Authorization": f"Bearer {conn.secret.get('token') or ''}"}, timeout=15, max_bytes=4000,
            transport=transport,
        )  # fmt: skip
        got = json.loads(answer.text())
    except ToolException as exc:
        raise ActionError(str(exc)) from None
    except Exception as exc:  # noqa: BLE001 - a network failure, said plainly
        raise ActionError(f"{type(exc).__name__}: {str(exc)[:200]}") from None
    if not got.get("ok"):
        why = str(got.get("error") or "unknown_error")
        raise ActionError(f"Slack: {acts.SLACK_ERRORS.get(why, why)}")


async def _test_webhook(conn: Connection, *, public_only: bool, transport: Any) -> None:
    """A webhook is not called (that would post something): its address is checked and its host resolved. A Slack
    incoming webhook is sent an empty message, which Slack refuses without posting when the address is right."""
    from urllib.parse import urlsplit

    from agentcanvas.adapters.langchain.nodes import ToolException, _reachable_addresses, http_request

    url = str(conn.secret.get("url") or "")
    host = urlsplit(url).hostname or ""
    if not host:
        raise ActionError("the connection has no address yet")
    private_ok = bool(conn.config.get("allow_private_network")) and not public_only
    try:
        if conn.kind == "slack_webhook":
            answer = await http_request(
                "POST", url, allowed=list(acts.SLACK_HOSTS), who=f"the connection '{conn.name}'", json_body={},
                timeout=15, max_bytes=2000, transport=transport,
            )  # fmt: skip
            text = answer.text(200)
            if answer.status_code < 300 or (answer.status_code == 400 and ("no_text" in text or "payload" in text)):
                return
            raise ActionError(f"Slack answered HTTP {answer.status_code}: {text[:100]}")
        if transport is None:
            await _reachable_addresses(host, urlsplit(url).port or 443, private_ok=private_ok)
    except ToolException as exc:
        raise ActionError(str(exc)) from None
    except ActionError:
        raise
    except Exception as exc:  # noqa: BLE001 - a network failure, said plainly
        raise ActionError(f"{type(exc).__name__}: {str(exc)[:200]}") from None


# ------------------------------------------------------------------------------------------------- gateway ---
class ActionService:
    """The server's actions, shared by every project: `for_project` gives a project's gateway."""

    def __init__(self, db: Any, keyring: Keyring, settings: Settings, org_settings: Any = None):
        self.db, self.keyring, self.settings = db, keyring, settings
        self.org_settings = org_settings  # services.org_settings.OrgSettingsCache: the organisation's own limits
        self.transport: Any = None  # tests answer HTTP from a mock transport

    def for_project(self, project_id: str, environment: str | None = None) -> ServerActions:
        """The project's gateway; with `environment`, a connection that environment has of its own replaces the one
        of every environment with that name (DEV-2)."""
        return ServerActions(self, project_id, environment)


async def find_connection(s: AsyncSession, project_id: str, name: str, environment: str | None) -> ConnectionRow | None:
    """The connection a step names, as a run in `environment` sees it: the environment's own, else every
    environment's. None: every environment's only."""
    q = select(ConnectionRow).where(ConnectionRow.project_id == project_id, ConnectionRow.name == name)
    rows = list((await s.scalars(q)).all())
    own = next((r for r in rows if environment and r.environment == environment), None)
    return own or next((r for r in rows if r.environment is None), None)


class ServerActions(ActionGateway):
    """A project's action gateway (see the module's docstring)."""

    def __init__(self, service: ActionService, project_id: str, environment: str | None = None):
        super().__init__()
        self.service, self.project_id, self.environment = service, project_id, environment
        self.public_only = service.settings.edition == "hosted"
        self._org: str | None = None

    @property
    def transport(self) -> Any:  # type: ignore[override]
        return self.service.transport

    async def _org_id(self, s: AsyncSession) -> str | None:
        if self._org is None:
            self._org = await s.scalar(select(Project.org_id).where(Project.id == self.project_id))
        return self._org

    async def policy(self) -> Policy:
        settings = self.service.settings
        if self.service.org_settings is not None:
            settings = await self.service.org_settings.for_project(settings, self.project_id)
        return Policy(limit=int(settings.max_actions_per_run), email_domains=list(settings.action_email_domains))

    async def connection(self, name: str) -> Connection | None:
        async with self.service.db.sessionmaker() as s:
            row = await find_connection(s, self.project_id, name, self.environment)
            if row is None or row.kind not in KINDS:
                return None
            org_id = await self._org_id(s)
            secret = await decrypt(s, self.service.keyring, org_id or "", row) if org_id else {}
        return Connection(name=row.name, kind=row.kind, config=dict(row.config or {}), secret=secret, id=row.id)

    def smtp(self) -> dict[str, Any] | None:
        st = self.service.settings
        if not (st.smtp_host and st.smtp_from):
            return None
        return {
            "host": st.smtp_host,
            "port": st.smtp_port,
            "security": st.smtp_security,
            "username": st.smtp_username,
            "password": st.smtp_password,
            "from": _address_of(st.smtp_from),
        }

    async def claim(self, key: str, run_id: str | None) -> bool:
        async with self.service.db.sessionmaker() as s:
            s.add(
                EventDedup(
                    id=new_id("dd"), project_id=self.project_id, handler=HANDLER, value=key, event_id=run_id or ""
                )
            )
            try:
                await s.commit()
            except IntegrityError:
                return False
        return True

    async def release(self, key: str) -> None:
        async with self.service.db.sessionmaker() as s:
            await s.execute(
                delete(EventDedup).where(
                    EventDedup.project_id == self.project_id, EventDedup.handler == HANDLER, EventDedup.value == key
                )
            )
            await s.commit()

    async def count(self, run_id: str | None, mode: acts.Mode) -> int:
        if mode == "preview" or not run_id:
            return await super().count(run_id, mode)
        async with self.service.db.sessionmaker() as s:  # the claims this run made so far, and this one
            made = await s.scalar(
                select(func.count())
                .select_from(EventDedup)
                .where(
                    EventDedup.project_id == self.project_id,
                    EventDedup.handler == HANDLER,
                    EventDedup.event_id == run_id,
                )
            )
        return int(made or 0) + 1

    async def stopped(self, run_id: str | None) -> bool:
        if not run_id:
            return False
        async with self.service.db.sessionmaker() as s:
            return bool(await s.scalar(select(Run.stop_requested).where(Run.id == run_id)))

    async def screen(self, prepared: acts.Prepared, ctx: acts.ActionContext) -> acts.Prepared:
        """The organisation's output guards check the step's written text before it is sent (AIQ-02b): one that
        blocks refuses the step, one that redacts hides what it found in what is sent and in the preview."""
        from dataclasses import replace

        from agentcanvas.services import org_guards

        params, changed, got = await org_guards.screen_action(prepared.params, prepared.texts)
        if got.blocked is not None:
            raise acts.ActionRefused(
                f"'{ctx.name}' was not sent: it broke your organisation's safety rule '{got.blocked.name}' ({got.why})"
            )
        if not changed:
            return prepared
        return replace(prepared, params=params, shown=org_guards.replaced(prepared.shown, changed),
                       summary=org_guards.replaced(prepared.summary, changed))  # fmt: skip

    async def received(self, answer: Any) -> Any:
        """The organisation's tool-result guards check what the other side answered before the flow reads it."""
        from agentcanvas.adapters import toolguard
        from agentcanvas.services import org_guards

        out, blocked = await org_guards.tool_result(answer)
        return toolguard.withheld_step(blocked) if blocked else out

    async def add_row(self, table: str, row: dict[str, str], ctx: acts.ActionContext) -> dict[str, Any]:
        """Add a row to one of the project's tables (services/tables.py), made with its first row."""
        from agentcanvas.services import tables

        try:
            async with self.service.db.sessionmaker() as s:
                return await tables.add_row(s, self.project_id, table, row, run_id=ctx.run_id, step=ctx.name)
        except (tables.TableFull, InvalidInput) as exc:
            raise ActionError(f"'{ctx.name}': {exc}", sent=False) from None

    async def read_rows(self, table: str, limit: int, ctx: acts.ActionContext) -> dict[str, Any]:
        """The newest rows of one of the project's tables (services/tables.py), oldest first."""
        from agentcanvas.services import tables

        async with self.service.db.sessionmaker() as s:
            found = await tables.newest(s, self.project_id, table, limit)
        if found is None:
            raise ActionError(f"'{ctx.name}': this project has no table '{table}' (see Tables)", sent=False)
        return found

    async def record(self, entry: dict[str, Any]) -> None:
        detail = {k: acts.shown(v) for k, v in entry.items() if v is not None and k != "canvas_node_id"}
        detail["project_id"] = self.project_id
        try:
            async with self.service.db.sessionmaker() as s:
                org_id = await self._org_id(s)
                row = AuditLog(
                    org_id=org_id,
                    actor_id=None,
                    action=AUDIT_ACTION,
                    target=str(entry.get("run_id") or self.project_id),
                    detail=detail,
                    created_at=datetime.now(UTC),
                )
                await AuditRepo(s).add(row)
        except Exception:  # the action happened (or not) either way: say so in the log
            log.exception("action.audit_failed", project_id=self.project_id, status=entry.get("status"))


def _address_of(sender: str) -> str:
    """The address in a From setting such as "AgentCanvas <approvals@example.com>"."""
    found = acts.addresses(sender)
    return found[0] if found else sender
