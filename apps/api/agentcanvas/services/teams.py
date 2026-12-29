"""Talk to a deployment from Microsoft Teams (HELP-5b), beside Slack (services/channels.py, whose tables, outbox and
approval checks it shares).

A builder registers an Azure Bot of their own (single tenant), points its messaging endpoint at
`POST /v1/channels/teams/{binding}/messages`, and gives AgentCanvas three values: the bot's Microsoft App ID, its
tenant (directory) ID, and a client secret. The secret is encrypted with the organisation's data key
(`channel_binding.secret_enc`); the panel then offers a Teams app package to upload in Teams.

- **Every request is authenticated first** (Microsoft's "Authenticate requests from the Bot Connector service"): a
  bearer JWT signed with a key of the Bot Framework's OpenID metadata (`OPENID`; RS256 only), issued by
  `https://api.botframework.com`, for this bot's App ID (the audience), within its validity (five minutes of clock
  skew), signed by a key endorsed for Teams (`msteams`), and whose `serviceurl` claim is the activity's
  `serviceUrl`. The keys are cached for hours and fetched again when a token names a key not seen yet (at most once a
  minute), so Microsoft's key rotation needs nothing; an unknown binding is the same 401.
- **Messages**: a person writes to the bot (a personal chat), or mentions it in a channel or a group chat. A
  channel's thread, a group chat or a personal chat is one conversation of the deployment. The answer replaces
  "Working on it…" (an Adaptive Card the server posts with a client-credentials token, to the activity's
  `serviceUrl` only, which must be one of Microsoft's hosts).
- **Approvals**: an Adaptive Card with Approve and Deny (`Action.Submit`); Teams sends the press as a message whose
  `value` names the item. The person is matched to a member by the e-mail address Teams gives for them (the
  conversation's member, from the same tenant, never a guest), with the Inbox's checks (api/v1/channels.py).

Nothing here reaches any host but Microsoft's (the pinned-address HTTP path of the flow steps); tests answer from a
fake Microsoft (`BotKeys.transport`, `TeamsApi.transport`).
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import io
import json
import re
import struct
import time
import zipfile
import zlib
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

import jwt

from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.services.channels import (
    ASKS,
    GUARD_BLOCKED,
    MAX_IN,
    SORRY,
    STOPPED,
    TIMER,
    Bound,
    asked,
    cut,
)
from agentcanvas.services.share import answer_text, input_shape, question_of
from agentcanvas.services.webhook_auth import Refused

log = get_logger(__name__)

OPENID = "https://login.botframework.com/v1/.well-known/openidconfiguration"
ISSUER = "https://api.botframework.com"
SCOPE = "https://api.botframework.com/.default"
LOGIN = "https://login.microsoftonline.com/"
CHANNEL_ID = "msteams"
KEY_HOSTS = ["login.botframework.com"]
LOGIN_HOSTS = ["login.microsoftonline.com"]
# where Teams' Bot Connector lives (the activity's serviceUrl): the commercial cloud's hosts, Microsoft's own names
SERVICE_HOSTS = ["smba.trafficmanager.net", "botframework.com", "teams.microsoft.com"]
ALGORITHMS = {"RS256"}  # the only one Microsoft signs with; never `none` or an HMAC a public key could forge
LEEWAY_S = 300  # Microsoft: "industry-standard clock-skew is 5 minutes"
KEYS_TTL_S = 6 * 3600  # Microsoft: refresh the keys at least once every 24 hours
KEYS_MISS_S = 60  # a token naming an unknown key fetches the keys again, at most this often
KEYS_FAILED_S = 30  # after a failed fetch with nothing cached, the next try waits this long
MAX_TEXT = 5000  # characters of a reply
GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
CARD = "application/vnd.microsoft.card.adaptive"
ACCENT = (79, 70, 229)  # the app's colour in Teams (#4F46E5)
ERRORS = {
    "invalid_client": "Microsoft did not accept the client secret: create a new one (Certificates & secrets) and "
    "paste it",
    "unauthorized_client": "Microsoft does not know this App ID in that tenant: check the App ID and the tenant ID",
    "invalid_tenant": "Microsoft has no such tenant: copy the Directory (tenant) ID again",
    "unauthorized": "Teams did not accept the bot's sign-in: check the App ID, the tenant ID and the client secret",
    "forbidden": "Teams did not let the bot write there: is the app installed in that team or chat?",
    "not_found": "Teams has no such conversation or message",
    "ratelimited": "Teams asked to slow down",
    "unreachable": "Microsoft could not be reached",
    "bad_service": "Teams named an address that is not Microsoft's",
}
FILE = "application/vnd.microsoft.teams.file.download.info"  # a file sent to the bot in a personal chat
FINAL = {"invalid_client", "unauthorized_client", "invalid_tenant", "unauthorized", "forbidden", "not_found",
         "refused", "bad_service", "too_large"}  # fmt: skip
GONE = {"not_found"}  # a "Working on it…" to post anew


class TeamsError(Exception):
    """Microsoft refused a call, or could not be reached. `code` says which way, in a word."""

    def __init__(self, code: str, status: int | None = None):
        super().__init__(code)
        self.code, self.status = code, status

    @property
    def plain(self) -> str:
        return ERRORS.get(self.code, f"Teams answered {self.code}")


def service_ok(url: str) -> bool:
    """Whether `url` is a Bot Connector address of Microsoft's (the bot's token is sent there, nowhere else)."""
    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and not parts.username
        and not parts.password
        and parts.port in (None, 443)
        and any(host == h or host.endswith("." + h) for h in SERVICE_HOSTS)
    )


async def _get_json(url: str, hosts: list[str], transport: Any) -> dict[str, Any]:
    from agentcanvas.adapters.langchain.nodes import http_request

    answer = await http_request("GET", url, allowed=hosts, who="Teams", timeout=10, max_bytes=200_000,
                                transport=transport)  # fmt: skip
    if answer.status_code != 200:
        raise TeamsError(f"HTTP {answer.status_code}", answer.status_code)
    got = json.loads(answer.text())
    if not isinstance(got, dict):
        raise TeamsError("unreadable")
    return got


# ------------------------------------------------------------------------------------- Microsoft's keys ---
class BotKeys:
    """The Bot Framework's signing keys, from its OpenID metadata, shared by every binding (they are Microsoft's):
    cached for `KEYS_TTL_S`, fetched again when a token names a key not seen yet (at most every `KEYS_MISS_S`), and
    kept when a fetch fails (the keys rotate slowly; a stale list is better than refusing every message)."""

    transport: Any = None  # the class default tests set; never Microsoft in tests

    def __init__(self) -> None:
        self.keys: dict[str, dict[str, Any]] = {}
        self.algorithms: set[str] = set(ALGORITHMS)
        self.fetched = 0.0  # when the keys were last fetched (monotonic), 0: never
        self.tried = 0.0  # when a fetch was last tried
        self.fetches = 0
        self._lock = asyncio.Lock()

    def reset(self) -> None:
        self.keys, self.fetched, self.tried, self.fetches = {}, 0.0, 0.0, 0

    async def _fetch(self) -> None:
        self.tried = time.monotonic()
        self.fetches += 1
        meta = await _get_json(OPENID, KEY_HOSTS, BotKeys.transport)
        jwks_uri = str(meta.get("jwks_uri") or "")
        parts = urlsplit(jwks_uri)
        if parts.scheme != "https" or (parts.hostname or "") not in KEY_HOSTS:
            raise TeamsError("bad_keys_address")
        if meta.get("issuer") not in (None, ISSUER):
            raise TeamsError("bad_issuer")
        named = meta.get("id_token_signing_alg_values_supported")
        algorithms = (set(named) if isinstance(named, list) else set(ALGORITHMS)) & ALGORITHMS
        found = await _get_json(jwks_uri, KEY_HOSTS, BotKeys.transport)
        listed = found.get("keys")
        keys = {
            str(k["kid"]): k
            for k in (listed if isinstance(listed, list) else [])
            if isinstance(k, dict) and k.get("kid") and k.get("kty") == "RSA"
        }
        if not keys:
            raise TeamsError("no_keys")
        self.keys, self.algorithms, self.fetched = keys, algorithms, time.monotonic()

    def _due(self, kid: str) -> bool:
        now = time.monotonic()
        if not self.fetched:
            return now - self.tried >= KEYS_FAILED_S or not self.tried
        if now - self.fetched >= KEYS_TTL_S:
            return now - self.tried >= KEYS_FAILED_S
        return kid not in self.keys and now - self.tried >= KEYS_MISS_S

    async def key(self, kid: str) -> dict[str, Any] | None:
        """The key `kid` names, fetching the list again when it is due."""
        if self._due(kid):
            async with self._lock:
                if self._due(kid):
                    try:
                        await self._fetch()
                    except Exception as exc:  # noqa: BLE001 - the cached keys go on; logged, never raised
                        log.warning("teams.keys_fetch_failed", error=str(exc)[:200], cached=len(self.keys))
        return self.keys.get(kid)


KEYS = BotKeys()


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


async def verify(b: Bound | None, authorization: str, activity: dict[str, Any], keys: BotKeys = KEYS) -> dict:
    """The Bot Framework's checks of a request (its bearer JWT against the activity); returns the token's claims or
    raises `Refused`, an unknown binding too."""
    if b is None:
        raise Refused("no such binding")
    app_id = str((b.row.config or {}).get("app_id") or "")
    if not app_id:
        raise Refused("the App ID is not set yet")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise Refused("no bearer token")
    token = token.strip()
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise Refused("not a JWT") from None
    kid, alg = str(header.get("kid") or ""), str(header.get("alg") or "")
    jwk = await keys.key(kid) if kid else None
    if jwk is None:
        raise Refused("signed with a key that is not Microsoft's")
    if alg not in keys.algorithms:
        raise Refused("an algorithm Microsoft does not sign with")
    try:
        key = jwt.PyJWK(jwk, algorithm=alg).key
        claims = jwt.decode(
            token, key, algorithms=[alg], audience=app_id, issuer=ISSUER, leeway=LEEWAY_S,
            options={"require": ["exp", "iss", "aud"]},
        )  # fmt: skip
    except jwt.PyJWTError as exc:
        raise Refused(f"token refused: {type(exc).__name__}") from None
    channel = activity.get("channelId")
    endorsements = jwk.get("endorsements")
    if channel != CHANNEL_ID or not isinstance(endorsements, list) or channel not in endorsements:
        raise Refused("the key is not endorsed for Teams")
    service = claims.get("serviceurl", claims.get("serviceUrl"))
    if not isinstance(service, str) or service.lower() != str(activity.get("serviceUrl") or "").lower():
        raise Refused("the serviceUrl is not the token's")
    return claims


# ----------------------------------------------------------------------------------- the bot's own calls ---
_TOKENS: dict[str, tuple[str, float]] = {}  # (app, tenant, secret) fingerprint -> (access token, when it expires)


class TeamsApi:
    """The bot's calls: a client-credentials token from Microsoft's login (cached until shortly before it expires),
    then the Bot Connector at `service_url`, which must be Microsoft's. `transport`: tests answer from a fake."""

    transport: Any = None

    def __init__(self, app_id: str, tenant_id: str, password: str, service_url: str | None = None):
        self.app_id, self.tenant_id, self.service_url = app_id, tenant_id, service_url
        self._password = password

    def __repr__(self) -> str:
        return f"TeamsApi(app_id={self.app_id!r}, tenant_id={self.tenant_id!r})"

    async def token(self, fresh: bool = False) -> str:
        from agentcanvas.adapters.langchain.nodes import ToolException, http_request

        if not GUID.match(self.tenant_id or "") or not GUID.match(self.app_id or ""):
            raise TeamsError("unauthorized_client")
        key = hashlib.sha256(f"{self.app_id}\0{self.tenant_id}\0{self._password}".encode()).hexdigest()
        hit = _TOKENS.get(key)
        if hit and not fresh and hit[1] > time.monotonic() + 120:
            return hit[0]
        form = {"grant_type": "client_credentials", "client_id": self.app_id, "client_secret": self._password,
                "scope": SCOPE}  # fmt: skip
        try:
            answer = await http_request(
                "POST", f"{LOGIN}{self.tenant_id}/oauth2/v2.0/token", allowed=LOGIN_HOSTS, who="Teams", timeout=10,
                content=urlencode(form).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"},
                max_bytes=50_000, transport=TeamsApi.transport,
            )  # fmt: skip
        except ToolException:
            raise TeamsError("refused") from None
        except Exception as exc:
            raise TeamsError("unreachable") from exc
        try:
            got = json.loads(answer.text())
        except ValueError:
            got = {}
        got = _obj(got)
        if answer.status_code != 200 or not got.get("access_token"):
            listed = got.get("error_codes")
            codes: list[Any] = listed if isinstance(listed, list) else []
            error = str(got.get("error") or "")
            if 700016 in codes:
                error = "unauthorized_client"
            elif 90002 in codes or 900023 in codes:
                error = "invalid_tenant"
            if answer.status_code == 429:
                error = "ratelimited"
            raise TeamsError(error if error in ERRORS else f"HTTP {answer.status_code}", answer.status_code)
        expires = float(got.get("expires_in") or 3600)
        _TOKENS[key] = (str(got["access_token"]), time.monotonic() + expires)
        return str(got["access_token"])

    async def call(self, method: str, path: str, body: Any = None) -> dict[str, Any]:
        from agentcanvas.adapters.langchain.nodes import ToolException, http_request

        if not self.service_url or not service_ok(self.service_url):
            raise TeamsError("bad_service")
        url = self.service_url.rstrip("/") + path
        answer = None
        for attempt in (0, 1):
            token = await self.token(fresh=attempt == 1)
            try:
                answer = await http_request(
                    method, url, allowed=SERVICE_HOSTS, who="Teams", json_body=body, timeout=10, max_bytes=200_000,
                    headers={"Authorization": f"Bearer {token}"}, transport=TeamsApi.transport,
                )  # fmt: skip
            except ToolException:
                raise TeamsError("bad_service") from None
            except Exception as exc:
                raise TeamsError("unreachable") from exc
            if answer.status_code == 401 and attempt == 0:  # a token Microsoft revoked early: one fresh one
                continue
            break
        assert answer is not None
        status = answer.status_code
        if 200 <= status < 300:
            try:
                got = json.loads(answer.text() or "{}")
            except ValueError:
                got = {}
            return _obj(got)
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 413: "too_large", 429: "ratelimited"}.get(
            status, "refused" if 400 <= status < 500 else f"HTTP {status}"
        )
        raise TeamsError(code, status)

    async def send(self, conversation: str, activity: dict[str, Any]) -> str | None:
        got = await self.call("POST", f"/v3/conversations/{quote(conversation, safe='')}/activities", activity)
        return str(got.get("id") or "") or None

    async def update(self, conversation: str, activity_id: str, activity: dict[str, Any]) -> None:
        path = f"/v3/conversations/{quote(conversation, safe='')}/activities/{quote(activity_id, safe='')}"
        await self.call("PUT", path, {**activity, "id": activity_id})

    async def member(self, conversation: str, user_id: str) -> dict[str, Any]:
        path = f"/v3/conversations/{quote(conversation, safe='')}/members/{quote(user_id, safe='')}"
        return await self.call("GET", path)


def api_for(b: Bound) -> TeamsApi:
    cfg = b.row.config or {}
    return TeamsApi(str(cfg.get("app_id") or ""), str(cfg.get("tenant_id") or ""),
                    str(b.secret.get("app_password") or ""), cfg.get("service_url"))  # fmt: skip


# ---------------------------------------------------------------------------------------------- messages ---
@dataclass
class Incoming:
    """A person's message to the bot, or their press of a card's button (`value`)."""

    tenant: str
    conversation: str
    kind: str  # personal | channel | groupChat
    user: str  # the person's id in this bot's conversations ("29:…")
    aad: str  # their Entra object id
    name: str
    activity_id: str
    text: str
    service_url: str
    value: dict[str, Any] | None = None  # a card's Action.Submit
    files: bool = False  # it came with files or pictures, which are not read
    reply_to: str | None = None  # the card the button was on

    @property
    def key(self) -> str:
        return f"{self.tenant}:{self.conversation}"


_AT = re.compile(r"</?at>", re.I)
_TAG = re.compile(r"<[^<>]{0,500}>")


def plain(text: str, entities: Any, bot_id: str, text_format: str | None = None) -> str:
    """A person's Teams message as plain text: the bot's own mention dropped, other mentions as `@name`, markup and
    escapes undone."""
    out = text or ""
    for one in entities if isinstance(entities, list) else []:
        e = _obj(one)
        said, who = str(e.get("text") or ""), _obj(e.get("mentioned"))
        if e.get("type") == "mention" and said:
            out = out.replace(said, "" if who.get("id") == bot_id else f"@{who.get('name') or ''}")
    out = _AT.sub("", out)
    if text_format not in (None, "plain"):
        out = _TAG.sub(" ", out)
    out = html.unescape(out)
    return re.sub(r"[ \t\r\n]+", " ", out).strip()[:MAX_IN]


def _has_files(attachments: Any) -> bool:
    """Whether an activity carries files or pictures. Teams also attaches what is none: the message's own HTML, a
    quoted message, a card."""
    kinds = (
        [str(_obj(a).get("contentType") or "").lower() for a in attachments] if isinstance(attachments, list) else []
    )
    return any(k == FILE or k.startswith(("image/", "audio/", "video/")) for k in kinds)


def incoming(b: Bound, act: dict[str, Any]) -> Incoming | None:
    """The message an activity carries, if it is one to answer: a person's message in this bot's tenant (another
    tenant's, bots', and other kinds of activity are not)."""
    if act.get("type") != "message" or act.get("channelId") != CHANNEL_ID:
        return None
    conv, data, sender, recipient = (_obj(act.get(k)) for k in ("conversation", "channelData", "from", "recipient"))
    tenant = str(conv.get("tenantId") or _obj(data.get("tenant")).get("id") or "")
    expected = (b.row.config or {}).get("tenant_id")
    if not tenant or (str(expected or "").lower() != tenant.lower()):
        return None
    user, bot = str(sender.get("id") or ""), str(recipient.get("id") or "")
    conversation, activity_id = str(conv.get("id") or ""), str(act.get("id") or "")
    if not user or user == bot or sender.get("role") == "bot" or not conversation or not activity_id:
        return None
    if len(conversation) > 500 or len(user) > 200 or len(activity_id) > 200:
        return None
    value = act.get("value")
    press = value if isinstance(value, dict) and value.get("agentcanvas") == "decide" else None
    text = plain(str(act.get("text") or ""), act.get("entities"), bot, act.get("textFormat"))
    files = _has_files(act.get("attachments"))
    if press is None and not text and not files:
        return None
    return Incoming(
        tenant=tenant, conversation=conversation, kind=str(conv.get("conversationType") or "personal"), user=user,
        aad=str(sender.get("aadObjectId") or ""), name=str(sender.get("name") or "")[:100], activity_id=activity_id,
        text=text, service_url=str(act.get("serviceUrl") or ""), value=press, files=files,
        reply_to=str(act.get("replyToId") or "") or None,
    )  # fmt: skip


def end_user(dep_id: str, tenant: str, aad: str, user: str) -> str:
    """The run's end user: one Teams person of one tenant, for this deployment."""
    return f"teams:{dep_id}:{tenant}:{aad or user}"


def labels(binding_id: str, conversation: str, progress: str | None, notice: bool) -> dict[str, str]:
    """The run labels that say where its reply goes (the Runs page shows the run came from Teams)."""
    out = {"channel": "teams", "teams_binding": binding_id, "teams_conversation": conversation}
    if progress:
        out["teams_progress"] = progress
    if notice:
        out["teams_notice"] = "1"
    return out


# ------------------------------------------------------------------------------------------------ replies ---
@dataclass
class Reply:
    """One message to post in a Teams conversation (`replace`: the message it takes the place of). Kept encrypted
    in the outbox until it is sent."""

    conversation: str
    text: str
    card: dict[str, Any] | None = None
    replace: str | None = None

    def dump(self) -> bytes:
        return json.dumps(asdict(self)).encode()

    @classmethod
    def load(cls, raw: bytes) -> Reply:
        return cls(**json.loads(raw))


def activity(reply: Reply) -> dict[str, Any]:
    card = reply.card or card_of([text_block(reply.text)])
    return {"type": "message", "summary": cut(reply.text, 200),
            "attachments": [{"contentType": CARD, "content": card}]}  # fmt: skip


async def post(api: TeamsApi, reply: Reply) -> str | None:
    """Post a reply (in place of its message, or anew in the conversation); returns its activity id."""
    act = activity(reply)
    if reply.replace:
        try:
            await api.update(reply.conversation, reply.replace, act)
            return reply.replace
        except TeamsError as exc:
            if exc.code not in GONE:  # someone deleted "Working on it…": the answer is posted anew
                raise
    return await api.send(reply.conversation, act)


_LINK = re.compile(r"!?\[([^\[\]]*)\]\(\s*<?([^()\s<>]*)>?(?:\s+\"[^\"]*\")?\s*\)")


def safe(text: str) -> str:
    """Run text as a card shows it: a markdown link or image shows its address (never other words over it, never a
    picture fetched from anywhere)."""

    def one(m: re.Match[str]) -> str:
        label, target = m.group(1).strip(), m.group(2)
        return f"{label} ({target})" if label and label != target else target

    return _LINK.sub(one, text)


def text_block(text: str, **style: Any) -> dict[str, Any]:
    return {"type": "TextBlock", "text": cut(safe(text), MAX_TEXT) or " ", "wrap": True, **style}


def card_of(body: list[dict[str, Any]]) -> dict[str, Any]:
    return {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
            "version": "1.4", "body": body}  # fmt: skip


def decide_actions(iid: str) -> dict[str, Any]:
    """Approve and Deny for one item: Teams sends the press back as a message whose `value` is this data."""
    return {
        "type": "ActionSet", "id": f"decide:{iid}",
        "actions": [
            {"type": "Action.Submit", "title": "Approve", "style": "positive",
             "data": {"agentcanvas": "decide", "decision": "approve", "interrupt": iid}},
            {"type": "Action.Submit", "title": "Deny", "style": "destructive",
             "data": {"agentcanvas": "decide", "decision": "deny", "interrupt": iid}},
        ],
    }  # fmt: skip


def render(
    res: Any, wf: Workflow | None, interrupts: list[dict[str, Any]], code: str | None, notice: str | None
) -> tuple[str, dict[str, Any]]:
    """A finished run as a Teams card: the answer, the question it asks, or the approval it waits for (with Approve
    and Deny); `notice` (the AI notice) under it on a conversation's first reply."""
    body: list[dict[str, Any]] = []
    approvals = [i for i in interrupts if i.get("kind") in ("approval", "tool_approval")]
    questions = [i for i in interrupts if (i.get("kind") or "input") == "input"]
    if res.status == "error":
        text = GUARD_BLOCKED if code == "guard_blocked" else SORRY
        body.append(text_block(text))
    elif res.status == "cancelled":
        text = STOPPED
        body.append(text_block(text))
    elif approvals:
        text = "This needs an approval before it goes on."
        for i in approvals[:5]:
            payload: dict[str, Any] = i["payload"] if isinstance(i.get("payload"), dict) else {}
            body.append(text_block(question_of(i), weight="Bolder"))
            shown = asked(payload)
            if shown:  # a card breaks a line only at an empty one
                body.append(text_block(re.sub(r"\n+", "\n\n", shown)))
            body.append(decide_actions(str(i.get("id"))))
    elif questions:
        text = question_of(questions[0])
        body += [text_block(text), text_block(ASKS, isSubtle=True)]
    elif interrupts:  # a Wait step
        text = TIMER
        body.append(text_block(text))
    else:
        answer = answer_text(res.output, input_shape(wf, None)) if wf is not None and res.output else ""
        text = cut(answer or "Done.", MAX_TEXT)
        body.append(text_block(text))
    if notice:
        body.append(text_block(notice, isSubtle=True, size="Small"))
    return cut(text, MAX_TEXT), card_of(body)


def decided(question: str, pressed: str, name: str) -> Reply:
    """What an approval's card says once it is decided (its buttons gone)."""
    who = re.sub(r"[\[\]()*_`<>]", "", name).strip() or "a reviewer"
    done = f"{'Approved' if pressed == 'approve' else 'Denied'} by {who}."
    return Reply("", done, card_of([text_block(question, weight="Bolder"), text_block(done, isSubtle=True)]))


# ------------------------------------------------------------------------------------ the Teams app package ---
def manifest(name: str, app_id: str, website: str) -> dict[str, Any]:
    """The Teams app manifest (schema 1.17) for the bot: personal chats, teams' channels and group chats."""
    short = re.sub(r"\s+", " ", name).strip()[:30] or "AgentCanvas assistant"
    url = website.rstrip("/") or "https://agentcanvas.invalid"
    return {
        "$schema": "https://developer.microsoft.com/en-us/json-schemas/teams/v1.17/MicrosoftTeams.schema.json",
        "manifestVersion": "1.17",
        "version": f"1.0.{int(time.time()) // 60}",  # higher at each download: an updated package is accepted
        "id": app_id.lower(),
        "developer": {"name": "AgentCanvas", "websiteUrl": url, "privacyUrl": url, "termsOfUseUrl": url},
        "name": {"short": short, "full": cut(f"{short} (AgentCanvas)", 100)},
        "description": {
            "short": "An AgentCanvas assistant",
            "full": f"{short}: an assistant built with AgentCanvas. Write to it, or mention it in a channel or a chat; "
            "its answers come from an AI.",
        },
        "icons": {"color": "color.png", "outline": "outline.png"},
        "accentColor": "#{:02X}{:02X}{:02X}".format(*ACCENT),
        "bots": [
            {
                "botId": app_id.lower(),
                "scopes": ["personal", "team", "groupChat"],
                "supportsFiles": False,
                "isNotificationOnly": False,
            }
        ],
        "permissions": ["identity", "messageTeamMembers"],
        "validDomains": [],
    }


def _png(size: int, pixel: Any) -> bytes:
    """A small RGBA PNG, drawn pixel by pixel (no image library)."""
    rows = b"".join(
        b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(size)) for y in range(size)
    )  # each row starts with filter type 0

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


def _bubble(size: int, x: int, y: int) -> bool:
    """A speech bubble: a round body and a tail at its lower left."""
    c, r = size / 2, size * 0.32
    body = (x + 0.5 - c) ** 2 + (y + 0.5 - c * 0.95) ** 2 <= r * r
    tail = (
        c - r * 0.9 <= x <= c - r * 0.2
        and c * 0.95 + r * 0.6 <= y <= c * 0.95 + r * 1.15
        and x - (c - r) <= (c * 0.95 + r * 1.15 - y)
    )
    return body or tail


def icons() -> tuple[bytes, bytes]:
    """The colour icon (192 px, a white bubble on the accent colour) and the outline icon (32 px, white on
    transparent), as Teams asks."""
    color = _png(192, lambda x, y: (255, 255, 255, 255) if _bubble(192, x, y) else (*ACCENT, 255))
    outline = _png(32, lambda x, y: (255, 255, 255, 255) if _bubble(32, x, y) else (0, 0, 0, 0))
    return color, outline


def package(app_manifest: dict[str, Any]) -> bytes:
    """The Teams app package to upload: the manifest and its two icons, in a zip."""
    color, outline = icons()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(app_manifest, indent=2))
        z.writestr("color.png", color)
        z.writestr("outline.png", outline)
    return out.getvalue()
