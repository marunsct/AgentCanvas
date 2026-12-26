"""HELP-3: inbound webhooks anyone can call — vendor signature presets (checked against each vendor's published
vectors where one exists), secret addresses, form bodies, listening for a sample delivery, click-to-map."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import pytest
from sqlalchemy import select
from test_publish import make_greeter
from test_ratelimit import limits  # noqa: F401 - fixture

from agentcanvas.db.models import EventDedup
from agentcanvas.services import webhook_auth as wa
from agentcanvas.services.triggers import map_input, sample_of

NOW = 1_700_000_000.0
SLACK_BODY = (
    "token=xyzz0WbapA4vBCDEFasx0q6G&team_id=T1DC2JH3J&team_domain=testteamnow&channel_id=G8PSS9T3V&channel_name=foobar"
    "&user_id=U2CERLKJA&user_name=roadrunner&command=%2Fwebhook-collect&text=&response_url=https%3A%2F%2Fhooks.slack.com"
    "%2Fcommands%2FT1DC2JH3J%2F397700885554%2F96rGlfmibIGlgcZRskXaIFfN&trigger_id=398738663015.47445629121."
    "803a0bc887a14d10d2c447fce8b6703c"
)
FORM = {"content-type": "application/x-www-form-urlencoded"}


def check(preset: str, secret: str, body: bytes, headers: dict[str, str], url: str = "", now: float = NOW):
    return wa.check(wa.preset(preset), secret, wa.Delivery(body, headers, url), now)


def refused(*args, **kw) -> bool:
    try:
        check(*args, **kw)
    except wa.Refused:
        return True
    return False


def b64mac(secret: str, msg: bytes, algo=hashlib.sha256) -> str:
    return base64.b64encode(hmac.new(secret.encode(), msg, algo).digest()).decode()


# ------------------------------------------------------------------------------------------- vectors ----
def test_github_matches_its_published_vector():
    """docs.github.com, "Validating webhook deliveries": secret, payload and the expected X-Hub-Signature-256."""
    sig = "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"
    check("github", "It's a Secret to Everybody", b"Hello, World!", {"X-Hub-Signature-256": sig})
    assert refused("github", "It's a Secret to Everybody", b"Hello, World?", {"X-Hub-Signature-256": sig})
    assert refused("github", "another secret", b"Hello, World!", {"X-Hub-Signature-256": sig})
    assert refused("github", "It's a Secret to Everybody", b"Hello, World!", {})


def test_slack_matches_its_published_vector_and_refuses_old_requests():
    """docs.slack.dev, "Verifying requests from Slack": the worked example, with its five-minute window."""
    headers = {
        "X-Slack-Signature": "v0=a2114d57b48eac39b9ad189dd8316235a7b4a8d21a10bd27519666489c69b503",
        "X-Slack-Request-Timestamp": "1531420618",
    }
    body = SLACK_BODY.encode()
    check("slack", "8f742231b10e8888abcd99yyyzzz85a5", body, headers, now=1531420618 + 299)
    assert refused("slack", "8f742231b10e8888abcd99yyyzzz85a5", body, headers, now=1531420618 + 301)
    moved = {**headers, "X-Slack-Request-Timestamp": "1531420619"}  # the timestamp is signed
    assert refused("slack", "8f742231b10e8888abcd99yyyzzz85a5", body, moved, now=1531420619)


def test_twilio_matches_its_published_vector():
    """Twilio's request-validation example (auth token 12345, the URL with its query, five form fields): the URL and
    the fields sorted by name, HMAC-SHA1, base64. The default port may or may not be part of the signed URL."""
    params = {"CallSid": "CA1234567890ABCDE", "Caller": "+12349013030", "Digits": "1234", "From": "+12349013030",
              "To": "+18005551212"}  # fmt: skip
    url = "https://mycompany.com/myapp.php?foo=1&bar=2"
    assert wa.twilio_signature("12345", url, list(params.items())) == "0/KCTR6DLpKmkAf8muzZqo1nDgQ="
    body = urlencode(params).encode()
    check("twilio", "12345", body, {**FORM, "X-Twilio-Signature": "0/KCTR6DLpKmkAf8muzZqo1nDgQ="}, url)
    ported = "https://mycompany.com:443/myapp.php?foo=1&bar=2"  # as a proxy may hand it on
    check("twilio", "12345", body, {**FORM, "X-Twilio-Signature": "0/KCTR6DLpKmkAf8muzZqo1nDgQ="}, ported)
    assert refused("twilio", "12345", body, {**FORM, "X-Twilio-Signature": "0/KCTR6DLpKmkAf8muzZqo1nDgQ="},
                   "https://mycompany.com/myapp.php?foo=1&bar=3")  # fmt: skip
    # a JSON body: the URL's bodySHA256 must be the body's hash, and the signature covers the URL
    jbody = b'{"CallSid":"CA1234567890ABCDE","Caller":"+12349013030"}'
    jurl = "https://example.com/myapp?bodySHA256=" + hashlib.sha256(jbody).hexdigest()
    assert jurl.endswith("5ccde7145dfb8f56479710896586cb9d5911809d83afbe34627818790db0aec9")  # Twilio's example
    jsig = wa.twilio_signature("12345", jurl, [])
    check("twilio", "12345", jbody, {"content-type": "application/json", "X-Twilio-Signature": jsig}, jurl)
    assert refused("twilio", "12345", jbody + b" ", {"content-type": "application/json", "X-Twilio-Signature": jsig},
                   jurl)  # fmt: skip
    for other in ("text/plain", "multipart/form-data; boundary=x", ""):  # a body the signature says nothing about
        assert refused("twilio", "12345", b'{"Caller":"me"}', {"content-type": other, "X-Twilio-Signature": jsig}, jurl)


def test_stripe_signs_timestamp_dot_body_and_accepts_any_v1():
    secret, body, t = "whsec_test_secret", b'{"id":"evt_1","object":"event"}', 1_700_000_000
    v1 = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    check("stripe", secret, body, {"Stripe-Signature": f"t={t},v1={v1}"}, now=t + 10)
    # a secret being rolled: two v1 entries, the second one ours; v0 and debug entries are ignored
    check("stripe", secret, body, {"Stripe-Signature": f"t={t},v1={'0' * 64},v1={v1},v0=abc,payload=a25aefc6"},
          now=t)  # fmt: skip
    assert refused("stripe", secret, body, {"Stripe-Signature": f"t={t},v1={v1}"}, now=t + 301)  # stale
    assert refused("stripe", secret, body, {"Stripe-Signature": f"t={t + 1},v1={v1}"}, now=t)  # timestamp is signed
    assert refused("stripe", secret, body, {"Stripe-Signature": f"v1={v1}"}, now=t)
    assert refused("stripe", secret, body, {"Stripe-Signature": f"t={t},v0={v1}"}, now=t)  # only v1 counts


def test_shopify_typeform_zendesk_sign_in_base64():
    body = b'{"id": 1}'
    check("shopify", "shpss_secret", body, {"X-Shopify-Hmac-Sha256": b64mac("shpss_secret", body)})
    check("shopify", "shpss_secret", body, {"Shopify-Hmac-Sha256": b64mac("shpss_secret", body)})  # Events
    assert refused("shopify", "shpss_secret", body, {"X-Shopify-Hmac-Sha256": hmac.new(
        b"shpss_secret", body, hashlib.sha256).hexdigest()})  # fmt: skip  # hex is not what Shopify sends
    check("typeform", "tf_secret", body, {"Typeform-Signature": "sha256=" + b64mac("tf_secret", body)})
    assert refused("typeform", "tf_secret", body, {"Typeform-Signature": b64mac("tf_secret", body)})  # no prefix
    ts = "2023-11-14T22:13:20Z"  # Zendesk's timestamps are ISO 8601; the payload is timestamp + body, no separator
    zd = {"X-Zendesk-Webhook-Signature": b64mac("zd_secret", ts.encode() + body),
          "X-Zendesk-Webhook-Signature-Timestamp": ts}  # fmt: skip
    check("zendesk", "zd_secret", body, zd, now=NOW + 60)
    assert refused("zendesk", "zd_secret", body, zd, now=NOW + 3600)


def test_mailgun_event_webhooks_and_routes():
    key, ts, token = "key-mailgun", str(int(NOW)), "a" * 50
    sig = hmac.new(key.encode(), (ts + token).encode(), hashlib.sha256).hexdigest()
    event = json.dumps({"signature": {"timestamp": ts, "token": token, "signature": sig}, "event-data": {}}).encode()
    assert check("mailgun", key, event, {"content-type": "application/json"}) == token  # its own delivery id
    route = urlencode({"timestamp": ts, "token": token, "signature": sig, "sender": "a@example.com"}).encode()
    assert check("mailgun", key, route, FORM) == token
    assert refused("mailgun", "another key", route, FORM)
    assert refused("mailgun", key, route, FORM, now=NOW + 2 * 86400)


def test_sendgrid_signed_event_webhook_is_an_ecdsa_signature_over_timestamp_and_body():
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    private = ec.generate_private_key(ec.SECP256R1())
    der = private.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    shown = base64.b64encode(der).decode()  # as SendGrid shows the verification key
    body, ts = b'[{"email":"a@example.com","event":"delivered"}]', "1700000000"
    sig = base64.b64encode(private.sign(ts.encode() + body, ec.ECDSA(hashes.SHA256()))).decode()
    headers = {"X-Twilio-Email-Event-Webhook-Signature": sig, "X-Twilio-Email-Event-Webhook-Timestamp": ts}
    check("sendgrid", shown, body, headers)
    pem = private.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    check("sendgrid", pem.decode(), body, headers)
    assert refused("sendgrid", shown, body + b" ", headers)
    assert refused("sendgrid", shown, body, {**headers, "X-Twilio-Email-Event-Webhook-Timestamp": "1700000001"})
    assert refused("sendgrid", shown, body, headers, now=NOW + 2 * 86400)  # a copy somebody kept
    with pytest.raises(ValueError):
        wa.load_public_key("not a key")


def test_postmark_basic_credentials_and_generic_hmac():
    good = {"Authorization": "Basic " + base64.b64encode(b"agentcanvas:pw-123").decode()}
    check("postmark", wa.hash_token("pw-123"), b"{}", good)
    bad = {"Authorization": "Basic " + base64.b64encode(b"agentcanvas:pw-124").decode()}
    assert refused("postmark", wa.hash_token("pw-123"), b"{}", bad)
    for value in ("", "a", "/w==", "é", "agentcanvas:pw-123"):  # not base64, or not of text
        assert refused("postmark", wa.hash_token(""), b"{}", {"Authorization": f"Basic {value}"}) is (value != "")
    spec = {"signature_header": ["X-Acme-Sig"], "algorithm": "sha512", "encoding": "base64", "prefix": "v1,",
            "payload": "{timestamp}:{body}", "timestamp_header": "X-Acme-Time", "tolerance_s": 60}  # fmt: skip
    body = b'{"a":1}'
    sig = "v1," + b64mac("g", b"1700000000:" + body, hashlib.sha512)
    p = wa.preset("generic")
    wa.check(p, "g", wa.Delivery(body, {"X-Acme-Sig": sig, "X-Acme-Time": "1700000000"}), NOW, spec)
    with pytest.raises(wa.Refused):
        wa.check(p, "g", wa.Delivery(body, {"X-Acme-Sig": sig, "X-Acme-Time": "1700000000"}), NOW + 61, spec)
    with pytest.raises(ValueError):
        wa.HmacSpec(payload="{timestamp}")  # the body must be signed
    with pytest.raises(ValueError):
        wa.HmacSpec(payload="{body}{secret}")
    with pytest.raises(ValueError):
        wa.HmacSpec(payload="{body}}")
    assert wa.timestamp_of("2023-11-15T00:13:20+02:00") == wa.timestamp_of("1700000000000") == NOW
    assert wa.timestamp_of("2023-11-14T22:13:20") == NOW  # without a zone: UTC


def test_what_is_not_signed_in_full_is_refused_whatever_is_missing():
    """Each part of a signature a caller may leave out, or fill with nothing."""
    key, ts, token = "key-mailgun", str(int(NOW)), "a" * 50
    sig = hmac.new(key.encode(), (ts + token).encode(), hashlib.sha256).hexdigest()
    whole = {"timestamp": ts, "token": token, "signature": sig}
    js = {"content-type": "application/json"}
    for part in whole:
        for value in (None, ""):
            assert refused("mailgun", key, json.dumps({"signature": {**whole, part: value}}).encode(), js)
            assert refused("mailgun", key, urlencode({**whole, part: value or ""}).encode(), FORM)
    unsigned = {**whole, "token": "", "signature": hmac.new(key.encode(), ts.encode(), hashlib.sha256).hexdigest()}
    assert refused("mailgun", key, urlencode(unsigned).encode(), FORM)  # no token: nothing tells deliveries apart
    for body in (b"[]", b'{"signature": "x"}', b"{", b"", b"[" * 200_000):
        assert refused("mailgun", key, body, js)
    for headers in ({}, {"X-Twilio-Email-Event-Webhook-Signature": "AA=="},
                    {"X-Twilio-Email-Event-Webhook-Timestamp": ts}):  # fmt: skip
        assert refused("sendgrid", "unused", b"[]", headers)
    for header in ("", "t", "t=1700000000", f"v1={'0' * 64}", "t=1,t=2,v1=x"):
        assert refused("stripe", "whsec_x", b"{}", {"Stripe-Signature": header})


@pytest.mark.parametrize("sent", ["nan", "inf", "-inf", "NaN", "soon", "", "9" * 400, "1e999"])
def test_a_time_that_is_none_is_never_fresh(sent):
    """`nan` compares false with everything, so it is neither too old nor too new."""
    spec = {"payload": "{timestamp}.{body}", "timestamp_header": "X-Time", "tolerance_s": 60}
    sig = hmac.new(b"g", sent.encode() + b".{}", hashlib.sha256).hexdigest()
    with pytest.raises(wa.Refused):
        wa.check(wa.preset("generic"), "g", wa.Delivery(b"{}", {"X-Signature": sig, "X-Time": sent}), NOW, spec)


@pytest.mark.parametrize("name", ["", "X Sig", "X-Sig:", "X-Sig\r\nHost", "x" * 101])
def test_a_signature_header_is_a_header_name(name):
    with pytest.raises(ValueError, match="not a header name"):
        wa.HmacSpec(signature_header=[name])


def test_every_preset_reads():
    presets = wa.presets()
    assert {"github", "stripe", "slack", "shopify", "zendesk", "typeform", "twilio", "mailgun", "sendgrid",
            "postmark", "generic"} <= set(presets)  # fmt: skip
    for p in presets.values():  # a sender that signs the time has it checked: a kept copy is refused one day
        assert p.tolerance_s or "{timestamp}" not in p.payload, p.label
        assert p.setup and (p.scheme == "basic" or p.scheme in ("mailgun",) or p.signature_header)


# ------------------------------------------------------------------------------------- bodies and maps ----
def test_form_bodies_and_typed_mappings():
    d = wa.Delivery(b"name=Ada&tag=a&tag=b&payload=%7B%22x%22%3A1%7D", FORM)
    assert wa.parse_body(d, "payload") == {"name": "Ada", "tag": ["a", "b"], "payload": {"x": 1}}
    assert wa.parse_body(wa.Delivery(b'{"a": 1}', {})) == {"a": 1}
    with pytest.raises(ValueError):
        wa.parse_body(wa.Delivery(b"--x\r\n", {"content-type": "multipart/form-data; boundary=x"}))
    body = {"n": 42, "ok": True, "lines": [{"unit-price": 2.5}], "user": {"login": "octocat"}}
    mapping = {"n": "{{ body.n }}", "price": '{{ body.lines[0]["unit-price"] }}', "who": "{{ body.user.login }}",
               "text": "n is {{ body.n }}", "obj": "{{ body.user }}"}  # fmt: skip
    typed = map_input(mapping, body, keep_types=True)
    assert typed == {"n": 42, "price": 2.5, "who": "octocat", "text": "n is 42", "obj": {"login": "octocat"}}
    from agentcanvas.expr import ExpressionError

    with pytest.raises(ExpressionError):  # a field the delivery lacks is an error, as before (422), never a guess
        map_input({"x": "{{ body.nope }}"}, body, keep_types=True)
    assert map_input(mapping, body)["n"] == "42"  # a trigger made before keeps its text values
    headers = {"x-github-event": "push"}
    assert map_input({"ev": "{{ headers['x-github-event'] }}"}, {}, headers=headers) == {"ev": "push"}


def test_a_body_that_cannot_be_read_is_refused_each_time_it_is_asked_for():
    """The form was marked as read before it was: asked again (for its delivery id, then for its input) a broken one
    was an empty form, and the run started with nothing."""
    many = b"&".join(b"a=1" for _ in range(wa.MAX_FIELDS + 1))
    multipart = {"content-type": "multipart/form-data; boundary=x"}
    for body, headers in [(b"a=\xff", FORM), (many, FORM), (b"--x\r\n", multipart), (b"a=1", {
                          "content-type": "multipart/form-data"})]:  # fmt: skip
        d = wa.Delivery(body, headers)
        for _ in range(2):
            with pytest.raises(ValueError):
                wa.parse_body(d)
    for body in (b"[" * 200_000, b"\xff{}", b"{'a': 1}"):
        with pytest.raises(ValueError):
            wa.parse_body(wa.Delivery(body, {}))
    with pytest.raises(ValueError, match="multipart"):
        wa.parse_body(wa.Delivery(b"{}", {"content-type": "multipart/mixed; boundary=x"}))
    assert wa.parse_body(wa.Delivery(b" \n", {})) == {}


def test_a_path_into_a_body_steps_over_what_is_not_there():
    body = {"a": [{"b": 1}, {"b": None}], "7": "x"}
    assert wa.at_path(body, "a.0.b") == 1 and wa.at_path(body, "7") == "x"
    for path in ("a.2.b", "a.-1.b", "a.\u00b2.b", "a.x", "a.0.b.c", "a.1.b", "", "nope"):
        assert wa.at_path(body, path) is None


def test_a_sample_is_trimmed_and_keeps_no_credentials():
    from datetime import UTC, datetime

    huge = {"text": "x" * 100_000, "items": list(range(1000)), "deep": {"a": {"b": {"c": "d"}}}}
    s = sample_of(huge, b"", "application/json", {"Authorization": "Bearer t", "X-Hub-Signature-256": "s",
                                                  "X-GitHub-Event": "push"}, datetime.now(UTC))  # fmt: skip
    assert len(json.dumps(s)) <= 64 * 1024 and s["body"]["deep"] == {"a": {"b": {"c": "d"}}}
    assert len(s["body"]["items"]) == 50 and s["body"]["text"].endswith("…")
    assert s["headers"] == {"x-github-event": "push"}


def test_access_lines_never_show_a_secret_address():
    from agentcanvas.log import RedactPaths, redact_path

    assert redact_path("/v1/hooks/trg_1/hk_secret?x=1") == "/v1/hooks/trg_1/***?x=1"
    assert redact_path("/v1/hooks/trg_1") == "/v1/hooks/trg_1"
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                               ("1.2.3.4", "POST", "/v1/hooks/trg_1/hk_secret", "1.1", 202), None)  # fmt: skip
    RedactPaths().filter(record)
    assert "hk_secret" not in record.getMessage() and "/v1/hooks/trg_1/***" in record.getMessage()
    logging.getLogger("agentcanvas")  # configure_logging puts the filter on uvicorn's access logger
    from agentcanvas.log import configure_logging

    configure_logging()
    assert any(isinstance(f, RedactPaths) for f in logging.getLogger("uvicorn.access").filters)


def test_spans_leave_without_a_secret_address():
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from agentcanvas.runtime.masking import MaskingExporter

    inner = InMemorySpanExporter()
    MaskingExporter(inner).export([ReadableSpan(name="POST /v1/hooks/{trigger_id}/{token}",
                                                attributes={"http.target": "/v1/hooks/trg_1/hk_secret"})])  # fmt: skip
    assert (inner.get_finished_spans()[0].attributes or {})["http.target"] == "/v1/hooks/trg_1/***"


# ------------------------------------------------------------------------------------------------ API ----
async def _hook(api, wf: str, config: dict, **extra) -> dict:
    r = await api.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook", "config": config, **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def _done(app, r) -> dict:
    assert r.status_code == 202, r.text
    await asyncio.wait_for(app.state.runner.handles[r.json()["run_id"]].done.wait(), 10)
    return r.json()


async def test_a_secret_address_runs_without_a_signature(app, api_client, limits):  # noqa: F811
    wf = await make_greeter(api_client)
    trig = await _hook(api_client, wf, {"auth": "token", "input_mapping": {"who": "{{ body.name }}"}})
    assert trig["url"] is None and trig["secret_url"] == f"/v1/hooks/{trig['id']}/{trig['secret']}"
    assert trig["secret"].startswith("hk_") and trig["secret_set"]
    listed = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()[0]
    assert trig["secret"] not in json.dumps(listed) and "token_hash" not in listed["config"]
    assert listed["url"] is None
    live = (await api_client.get(f"/v1/workflows/{wf}/contract")).json()
    assert trig["secret"] not in json.dumps(live)

    body = urlencode({"name": "Ada"}).encode()  # a form, as no-code tools send
    wrong = await api_client.post(f"/v1/hooks/{trig['id']}/hk_wrong", content=body, headers=FORM)
    unknown = await api_client.post("/v1/hooks/trg_nope/hk_wrong", content=body, headers=FORM)
    bare = await api_client.post(f"/v1/hooks/{trig['id']}", content=body, headers=FORM)  # no token: refused too
    assert wrong.status_code == unknown.status_code == bare.status_code == 401
    assert wrong.json() == unknown.json() == bare.json()  # nothing tells a wrong token from an unknown trigger
    ok = await _done(app, await api_client.post(trig["secret_url"], content=body, headers=FORM))
    thread = (await api_client.get(f"/v1/threads/{ok['thread_id']}")).json()
    assert thread["values"]["out"] == "Hello Ada"
    replay = await api_client.post(trig["secret_url"], content=body, headers=FORM)
    assert replay.status_code == 409  # the same body again within ten minutes is the sender's retry
    other = await api_client.post(trig["secret_url"], content=body, headers={**FORM, "Idempotency-Key": "k2"})
    await _done(app, other)  # unless the sender says it is another delivery

    limits.rate_limit_per_webhook = 1  # rate-limited like every webhook
    limited = await api_client.post(trig["secret_url"], content=urlencode({"name": "Bo"}).encode(), headers=FORM)
    assert limited.status_code == 429

    new = (await api_client.patch(f"/v1/triggers/{trig['id']}", json={"rotate_secret": True})).json()
    assert new["secret_url"] and new["secret"] != trig["secret"]
    gone = await api_client.post(trig["secret_url"], content=b"{}", headers={"Idempotency-Key": "k3"})
    assert gone.status_code == 401  # the old address stops working


async def test_a_github_preset_delivery_runs_once_per_delivery_id(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _hook(api_client, wf, {"auth": "preset", "preset": "github",
                                        "input_mapping": {"who": "{{ body.sender.login }}"}})  # fmt: skip
    secret = trig["secret"]
    assert secret.startswith("whsec_") and trig["url"] == f"/v1/hooks/{trig['id']}"
    body = json.dumps({"sender": {"login": "octocat"}}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    headers = {"content-type": "application/json", "X-Hub-Signature-256": sig, "X-GitHub-Delivery": "d-1"}
    ours = {"X-AgentCanvas-Signature": "sha256=x", "X-AgentCanvas-Timestamp": str(int(time.time()))}
    assert (await api_client.post(trig["url"], content=body, headers=ours)).status_code == 401
    ok = await _done(app, await api_client.post(trig["url"], content=body, headers=headers))
    assert (await api_client.get(f"/v1/threads/{ok['thread_id']}")).json()["values"]["out"] == "Hello octocat"
    again = await api_client.post(trig["url"], content=body, headers=headers)  # GitHub's redelivery: same id
    assert again.status_code == 200 and again.json() == {"run_id": None, "thread_id": None, "duplicate": True}


async def test_an_app_that_gives_its_own_secret_is_refused_until_it_is_set(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _hook(api_client, wf, {"auth": "preset", "preset": "stripe"})
    assert trig["secret"] is None and not trig["secret_set"]
    body, t = json.dumps({"id": "evt_1", "who": "Stripe"}).encode(), int(time.time())
    v1 = hmac.new(b"whsec_from_stripe", f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    headers = {"content-type": "application/json", "Stripe-Signature": f"t={t},v1={v1}"}
    assert (await api_client.post(trig["url"], content=body, headers=headers)).status_code == 401
    rotated = await api_client.patch(f"/v1/triggers/{trig['id']}", json={"rotate_secret": True})
    assert rotated.status_code == 422  # Stripe makes this secret, not AgentCanvas
    set_ = (await api_client.patch(f"/v1/triggers/{trig['id']}", json={"secret": "whsec_from_stripe"})).json()
    assert set_["secret_set"] and set_["secret"] is None and "whsec_from_stripe" not in json.dumps(set_)
    await _done(app, await api_client.post(trig["url"], content=body, headers=headers))
    v1b = hmac.new(b"whsec_from_stripe", f"{t + 1}.".encode() + body, hashlib.sha256).hexdigest()
    retry = {**headers, "Stripe-Signature": f"t={t + 1},v1={v1b}"}  # Stripe's retry: signed again, same event id
    again = await api_client.post(trig["url"], content=body, headers=retry)
    assert again.status_code == 200 and again.json() == {
        "run_id": None,
        "thread_id": None,
        "duplicate": True,
    }  # a refusal would be sent again


async def test_a_copy_of_a_signed_delivery_is_the_same_delivery_whatever_header_it_adds(app, api_client):
    """No signature covers an `Idempotency-Key` header: someone who holds a signed delivery could send it again and
    again within its five minutes, a new key each time, and start a run with each."""
    wf = await make_greeter(api_client)
    trig = await _hook(api_client, wf, {"auth": "preset", "preset": "stripe"}, secret="whsec_from_stripe")
    body, t = json.dumps({"id": "evt_9", "who": "Stripe"}).encode(), int(time.time())
    v1 = hmac.new(b"whsec_from_stripe", f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    headers = {"content-type": "application/json", "Stripe-Signature": f"t={t},v1={v1}"}
    await _done(app, await api_client.post(trig["url"], content=body, headers=headers))
    copy = await api_client.post(trig["url"], content=body, headers={**headers, "Idempotency-Key": "another"})
    assert copy.status_code == 200 and copy.json() == {"run_id": None, "thread_id": None, "duplicate": True}


def test_presets_remember_a_delivery_longer_than_any_app_sends_it_again():
    presets = wa.presets()
    assert {p.id for p in presets.values() if p.dedup_window_s < 4 * 86400} == {"generic"}  # Stripe: three days
    assert {p.id for p in presets.values() if p.repeats == "conflict"} == {"generic"}
    assert {p.id for p in presets.values() if p.received_status == 200} == {"mailgun", "postmark"}


async def test_a_delivery_sent_again_days_later_is_still_the_same(app, api_client):
    """Stripe tries for three days; one remembered by a server from before (for a day, under another name) counts."""
    wf = await make_greeter(api_client)
    trig = await _hook(api_client, wf, {"auth": "preset", "preset": "stripe"}, secret="whsec_from_stripe")

    async def deliver(event: str):
        body, t = json.dumps({"id": event, "who": "Stripe"}).encode(), int(time.time())
        v1 = hmac.new(b"whsec_from_stripe", f"{t}.".encode() + body, hashlib.sha256).hexdigest()
        headers = {"content-type": "application/json", "Stripe-Signature": f"t={t},v1={v1}"}
        return await api_client.post(trig["url"], content=body, headers=headers)

    await _done(app, await deliver("evt_old"))
    async with app.state.db.sessionmaker() as s:
        [claim] = (await s.scalars(select(EventDedup))).all()
        claim.created_at = datetime.now(UTC) - timedelta(days=3)
        old = EventDedup(id="dd_old", project_id=claim.project_id, handler=f"webhook:{trig['id']}:86400s",
                         value="id:evt_before", event_id="", created_at=datetime.now(UTC))  # fmt: skip
        s.add(old)
        await s.commit()
    assert (await deliver("evt_old")).json()["duplicate"] and (await deliver("evt_before")).json()["duplicate"]
    await _done(app, await deliver("evt_new"))


async def test_postmark_takes_only_200_for_received(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _hook(api_client, wf, {"auth": "preset", "preset": "postmark",
                                        "input_mapping": {"who": "{{ body.Name }}"}})  # fmt: skip
    creds = base64.b64encode(f"agentcanvas:{trig['secret']}".encode()).decode()
    headers = {"content-type": "application/json", "authorization": f"Basic {creds}"}
    first = await api_client.post(trig["url"], content=b'{"Name": "Ada"}', headers=headers)
    again = await api_client.post(trig["url"], content=b'{"Name": "Ada"}', headers=headers)
    assert first.status_code == again.status_code == 200, first.text
    assert first.json()["run_id"] and again.json() == {"run_id": None, "thread_id": None, "duplicate": True}


async def test_a_delivery_that_is_not_ours_is_refused_alike_whatever_it_holds(api_client):
    """A timestamp of hundreds of digits (no float holds it) and a body nested thousands deep were a 500 before the
    signature was checked: an answer only an existing trigger gave."""
    wf = await make_greeter(api_client)
    ours = await _hook(api_client, wf, {"auth": "agentcanvas"})
    mailgun = await _hook(api_client, wf, {"auth": "preset", "preset": "mailgun"}, secret="key-from-mailgun")
    signed = {"X-AgentCanvas-Signature": "sha256=x", "X-AgentCanvas-Timestamp": "9" * 400}
    js = {"content-type": "application/json"}
    answers = [
        await api_client.post(ours["url"], content=b"{}", headers=signed),
        await api_client.post("/v1/hooks/trg_nope", content=b"{}", headers=signed),
        await api_client.post(mailgun["url"], content=b"[" * 200_000, headers=js),
    ]
    assert [r.status_code for r in answers] == [401, 401, 401]
    assert answers[0].json() == answers[1].json() == answers[2].json()


async def test_bad_presets_and_secrets_are_refused(api_client):
    wf = await make_greeter(api_client)
    for config, extra in [
        ({"auth": "preset", "preset": "nope"}, {}),
        ({"auth": "preset", "preset": "github", "hmac": {"algorithm": "sha1"}}, {}),
        ({"auth": "token"}, {"secret": "mine-and-long"}),
        ({"auth": "agentcanvas"}, {"secret": "mine-and-long"}),
        ({"auth": "preset", "preset": "sendgrid"}, {"secret": "not a public key"}),
        ({"auth": "preset", "preset": "generic", "hmac": {"payload": "{timestamp}"}}, {}),
    ]:
        r = await api_client.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook", "config": config, **extra})
        assert r.status_code == 422, (config, r.text)
    email = await api_client.post(f"/v1/workflows/{wf}/triggers", json={"kind": "email", "config": {}})
    assert email.status_code == 422  # the table has room for it; the API does not make one yet


async def test_slack_url_check_is_answered_and_a_slash_command_form_runs(app, api_client):
    wf = await make_greeter(api_client)
    config = {"auth": "preset", "preset": "slack", "input_mapping": {"who": "{{ body.user_name }}"}}
    trig = await _hook(api_client, wf, config, secret="slack-signing-secret")
    assert trig["secret"] is None  # Slack's own secret is never shown back

    def signed(body: bytes, ct: str) -> dict[str, str]:
        ts = str(int(time.time()))
        mac = hmac.new(b"slack-signing-secret", f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
        return {"content-type": ct, "X-Slack-Request-Timestamp": ts, "X-Slack-Signature": "v0=" + mac}

    check_ = json.dumps({"type": "url_verification", "challenge": "3eZbrw1aB"}).encode()
    unsigned = await api_client.post(trig["url"], content=check_, headers={"content-type": "application/json"})
    assert unsigned.status_code == 401
    r = await api_client.post(trig["url"], content=check_, headers=signed(check_, "application/json"))
    assert r.status_code == 200 and r.json() == {"challenge": "3eZbrw1aB"}
    form = urlencode({"user_name": "roadrunner", "command": "/ask"}).encode()
    ok = await _done(app, await api_client.post(trig["url"], content=form, headers=signed(form, FORM["content-type"])))
    assert (await api_client.get(f"/v1/threads/{ok['thread_id']}")).json()["values"]["out"] == "Hello roadrunner"


async def test_listening_keeps_the_next_delivery_instead_of_running_it(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _hook(api_client, wf, {"auth": "token"})
    assert (await api_client.get(f"/v1/triggers/{trig['id']}/sample")).json()["body"] is None
    on = (await api_client.post(f"/v1/triggers/{trig['id']}/listen", json={"on": True})).json()
    assert on["listening_until"]
    body = json.dumps({"customer": {"name": "Ada", "orders": 3}}).encode()
    r = await api_client.post(trig["secret_url"], content=body, headers={"content-type": "application/json"})
    assert r.status_code == 202 and r.json()["sample"] is True and r.json()["run_id"] is None
    assert (await api_client.get("/v1/threads")).json()["items"] == []  # nothing ran
    sample = (await api_client.get(f"/v1/triggers/{trig['id']}/sample")).json()
    assert sample["listening_until"] is None and sample["body"] == {"customer": {"name": "Ada", "orders": 3}}
    listed = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()[0]
    assert listed["sample_at"] and listed["listening_until"] is None
    from sqlalchemy import select

    from agentcanvas.db.models import Trigger

    async with app.state.db.sessionmaker() as s:  # kept encrypted, not as readable JSON
        stored = await s.scalar(select(Trigger.sample_enc).where(Trigger.id == trig["id"]))
    assert stored and "Ada" not in stored
    # the mapper's choice: click a value, bind it to an input field
    mapped = await api_client.patch(f"/v1/triggers/{trig['id']}",
                                    json={"input_mapping": {"who": "{{ body.customer.name }}"}})  # fmt: skip
    assert mapped.status_code == 200 and mapped.json()["config"]["keep_types"] is True
    ok = await _done(app, await api_client.post(trig["secret_url"], content=body,
                                                headers={"content-type": "application/json"}))  # fmt: skip
    assert (await api_client.get(f"/v1/threads/{ok['thread_id']}")).json()["values"]["out"] == "Hello Ada"
    cron = (await api_client.post(f"/v1/workflows/{wf}/triggers",
                                  json={"kind": "cron", "config": {"schedule": "0 9 * * *"}})).json()  # fmt: skip
    assert (await api_client.post(f"/v1/triggers/{cron['id']}/listen", json={"on": True})).status_code == 422


async def test_an_old_sample_is_not_shown(app, api_client):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from agentcanvas.db.models import Trigger

    wf = await make_greeter(api_client)
    trig = await _hook(api_client, wf, {"auth": "token"})
    await api_client.post(f"/v1/triggers/{trig['id']}/listen", json={"on": True})
    await api_client.post(trig["secret_url"], content=b'{"a": 1}', headers={"content-type": "application/json"})
    async with app.state.db.sessionmaker() as s:
        old = datetime.now(UTC) - timedelta(hours=25)
        await s.execute(update(Trigger).where(Trigger.id == trig["id"]).values(sample_at=old))
        await s.commit()
    assert (await api_client.get(f"/v1/triggers/{trig['id']}/sample")).json()["body"] is None
    assert await app.state.retention.expire_trigger_samples(datetime.now(UTC)) == 1
    async with app.state.db.sessionmaker() as s:
        assert (await s.get(Trigger, trig["id"])).sample_enc is None


def test_multipart_forms_are_read_and_their_files_described():
    """HELP-4: a multipart form (a Mailgun route with attachments, a form tool's upload) is read: its text fields as a
    form's, its files described (their bytes are for the triggers that take files), and Mailgun signs its fields."""
    key, ts, token = "key-mailgun", str(int(NOW)), "b" * 50
    sig = hmac.new(key.encode(), (ts + token).encode(), hashlib.sha256).hexdigest()
    png = b"\x89PNG\r\n\x1a\n\r\n--x\r\n" + bytes(range(256))
    parts = [("timestamp", ts), ("token", token), ("signature", sig), ("subject", "Grüße"), ("tag", "a"), ("tag", "b")]
    body = b"".join(f'--zz\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in parts)
    body += b'--zz\r\nContent-Disposition: form-data; name="attachment-1"; filename="a.png"\r\n'
    body += b"Content-Type: image/png\r\n\r\n" + png + b"\r\n--zz--\r\n"
    headers = {"content-type": "multipart/form-data; boundary=zz"}
    d = wa.Delivery(body, headers)
    assert wa.parse_body(d)["subject"] == "Grüße" and wa.parse_body(d)["tag"] == ["a", "b"]
    assert wa.parse_body(d)["attachment-1"] == {"filename": "a.png", "content_type": "image/png", "size": len(png)}
    assert d.files()[0].data == png  # the bytes as sent, line breaks and all
    assert check("mailgun", key, body, headers) == token
    assert refused("mailgun", "another key", body, headers)
    with pytest.raises(ValueError):
        wa.parse_body(wa.Delivery(b"--zz--\r\n", {"content-type": "multipart/mixed; boundary=zz"}))
