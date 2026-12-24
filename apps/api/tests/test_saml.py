"""SAML 2.0 sign-in (AGENTCANVAS_AUTH_MODE=saml, SEC-3): the API is the service provider; a good, signed assertion for
this service that answers the sign-in this browser started starts a server-side session, as an OIDC sign-in does.

The identity provider lives in this file: its key and self-signed certificate are made here, its metadata is a file,
and its answers are signed with signxml's XMLSigner. Nothing reaches a real provider."""

from __future__ import annotations

import base64
import dataclasses
import zlib
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from lxml import etree  # pyright: ignore[reportAttributeAccessIssue]
from signxml.signer import XMLSigner
from sqlalchemy import select, update
from test_auth import SIGNING_JWK, bearer, token

from agentcanvas.db.models import AppUser, AuditLog, AuthSession, Membership, Organization, SamlReplay
from agentcanvas.errors import Unauthorized, Unavailable
from agentcanvas.security import saml
from agentcanvas.security.auth import Authenticator, check_auth_settings
from agentcanvas.services import saml_replay, sessions
from agentcanvas.settings import Settings

WEB = "http://web.test"
ACS = f"{WEB}/api/v1/auth/saml/acs"
SLO = f"{WEB}/api/v1/auth/saml/slo"
SP = f"{WEB}/api/v1/auth/saml/metadata"  # our entity id by default
IDP = "https://idp.example.com/saml"
SSO_URL = "https://idp.example.com/sso"
SLO_URL = "https://idp.example.com/slo"
PERSISTENT = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
PASSWORD = "urn:oasis:names:tc:SAML:2.0:ac:classes:PasswordProtectedTransport"
MFA = "urn:oasis:names:tc:SAML:2.0:ac:classes:MobileTwoFactorContract"
EXC_C14N = "http://www.w3.org/2001/10/xml-exc-c14n#"
NSDECL = f'xmlns:samlp="{saml.SAMLP}" xmlns:saml="{saml.SAML}"'


def _keypair(days: tuple[int, int] = (-1, 365)) -> tuple[rsa.RSAPrivateKey, x509.Certificate]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test idp")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now + timedelta(days=days[0]))
        .not_valid_after(now + timedelta(days=days[1])).sign(key, hashes.SHA256())
    )  # fmt: skip
    return key, cert


IDP_KEY, IDP_CERT = _keypair()
OTHER_KEY, OTHER_CERT = _keypair()
SP_KEY, SP_CERT = _keypair()
EXPIRED_CERT = (
    x509.CertificateBuilder().subject_name(IDP_CERT.subject).issuer_name(IDP_CERT.subject)
    .public_key(IDP_KEY.public_key()).serial_number(x509.random_serial_number())
    .not_valid_before(datetime.now(UTC) - timedelta(days=30)).not_valid_after(datetime.now(UTC) - timedelta(days=1))
    .sign(IDP_KEY, hashes.SHA256())
)  # fmt: skip


def _pem(thing: Any) -> str:
    if isinstance(thing, rsa.RSAPrivateKey):
        return thing.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ).decode()
    return thing.public_bytes(serialization.Encoding.PEM).decode()


def metadata(cert: x509.Certificate = IDP_CERT, *, slo: bool = True, extra_cert: x509.Certificate | None = None) -> str:
    def key(c: x509.Certificate) -> str:
        der = base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode()
        return (
            f'<md:KeyDescriptor use="signing"><ds:KeyInfo xmlns:ds="{saml.DS}"><ds:X509Data>'
            f"<ds:X509Certificate>{der}</ds:X509Certificate></ds:X509Data></ds:KeyInfo></md:KeyDescriptor>"
        )

    logout = f'<md:SingleLogoutService Binding="{saml.BINDING_REDIRECT}" Location="{SLO_URL}"/>' if slo else ""
    return (
        f'<md:EntityDescriptor xmlns:md="{saml.MD}" entityID="{IDP}">'
        f'<md:IDPSSODescriptor protocolSupportEnumeration="{saml.PROTOCOL}">{key(cert)}'
        f"{key(extra_cert) if extra_cert else ''}{logout}"
        f'<md:SingleSignOnService Binding="{saml.BINDING_POST}" Location="{SSO_URL}/post"/>'
        f'<md:SingleSignOnService Binding="{saml.BINDING_REDIRECT}" Location="{SSO_URL}"/>'
        "</md:IDPSSODescriptor></md:EntityDescriptor>"
    )


def _t(seconds: float) -> str:
    return saml.instant(datetime.now(UTC) + timedelta(seconds=seconds))


def assertion_xml(
    *, aid: str | None = None, name_id: str = "alice-nameid", fmt: str = PERSISTENT, email: str = "alice@example.com",
    groups: tuple[str, ...] = (), audience: str = SP, recipient: str = ACS, irt: str | None = None, issuer: str = IDP,
    not_before: float = -60, not_after: float = 300, confirm_until: float = 300, acr: str = PASSWORD,
    session_index: str = "idx-1", name: str = "Alice Example", extra: str = "", session_ends: float | None = None,
) -> str:  # fmt: skip
    aid = aid or saml.new_id()
    irt_attr = f' InResponseTo="{irt}"' if irt else ""
    values = "".join(f"<saml:AttributeValue>{g}</saml:AttributeValue>" for g in groups)
    ends = f' SessionNotOnOrAfter="{_t(session_ends)}"' if session_ends is not None else ""
    return (
        f'<saml:Assertion {NSDECL} ID="{aid}" Version="2.0" IssueInstant="{_t(0)}">'
        f"<saml:Issuer>{issuer}</saml:Issuer>"
        f'<saml:Subject><saml:NameID Format="{fmt}">{name_id}</saml:NameID>'
        f'<saml:SubjectConfirmation Method="{saml.BEARER}"><saml:SubjectConfirmationData Recipient="{recipient}" '
        f'NotOnOrAfter="{_t(confirm_until)}"{irt_attr}/></saml:SubjectConfirmation></saml:Subject>'
        f'<saml:Conditions NotBefore="{_t(not_before)}" NotOnOrAfter="{_t(not_after)}">'
        f"<saml:AudienceRestriction><saml:Audience>{audience}</saml:Audience></saml:AudienceRestriction>"
        "</saml:Conditions>"
        f'<saml:AuthnStatement AuthnInstant="{_t(0)}" SessionIndex="{session_index}"{ends}><saml:AuthnContext>'
        f"<saml:AuthnContextClassRef>{acr}</saml:AuthnContextClassRef></saml:AuthnContext></saml:AuthnStatement>"
        "<saml:AttributeStatement>"
        f'<saml:Attribute Name="email"><saml:AttributeValue>{email}</saml:AttributeValue></saml:Attribute>'
        f'<saml:Attribute Name="displayName"><saml:AttributeValue>{name}</saml:AttributeValue></saml:Attribute>'
        f'<saml:Attribute Name="groups">{values}</saml:Attribute>{extra}'
        "</saml:AttributeStatement></saml:Assertion>"
    )


def sign(xml: str | etree._Element, key: rsa.RSAPrivateKey = IDP_KEY, cert: x509.Certificate = IDP_CERT) -> Any:
    """Sign an element (enveloped, exclusive c14n, RSA-SHA256), its signature right after its Issuer, as IdPs do."""
    el = etree.fromstring(xml) if isinstance(xml, str) else xml
    el.find("saml:Issuer", saml.NS).addnext(etree.fromstring(f'<ds:Signature xmlns:ds="{saml.DS}" Id="placeholder"/>'))
    signer = XMLSigner(c14n_algorithm=EXC_C14N)
    return signer.sign(el, key=_pem(key), cert=[cert], reference_uri=el.get("ID"))


def response_xml(
    assertion: str | Any, *, sign_assertion: bool = True, sign_response: bool = False, destination: str | None = ACS,
    irt: str | None = None, status: str = saml.SUCCESS, key: rsa.RSAPrivateKey = IDP_KEY,
    cert: x509.Certificate = IDP_CERT,
) -> bytes:  # fmt: skip
    dest = f' Destination="{destination}"' if destination else ""
    irt_attr = f' InResponseTo="{irt}"' if irt else ""
    root = etree.fromstring(
        f'<samlp:Response {NSDECL} ID="{saml.new_id()}" Version="2.0" IssueInstant="{_t(0)}"{dest}{irt_attr}>'
        f'<saml:Issuer>{IDP}</saml:Issuer><samlp:Status><samlp:StatusCode Value="{status}"/></samlp:Status>'
        "</samlp:Response>"
    )
    el = assertion if not isinstance(assertion, str) else etree.fromstring(assertion)
    root.append(sign(el, key, cert) if sign_assertion else el)
    if sign_response:
        root = sign(root, key, cert)
    return etree.tostring(root)


def idp_meta(cert: x509.Certificate = IDP_CERT) -> saml.IdpMetadata:
    return saml.read_metadata(metadata(cert).encode())


def check(xml: bytes, request_id: str | None = None, allow_unsolicited: bool = True, **kw: Any) -> saml.Assertion:
    return saml.check_response(
        xml, kw.pop("idp", idp_meta()), sp_entity_id=SP, acs_url=ACS, request_id=request_id,
        allow_unsolicited=allow_unsolicited, leeway_s=60, **kw,
    )  # fmt: skip


# --- the checks of an answer ------------------------------------------------------------------------------------


def test_a_signed_assertion_is_read_from_what_was_signed():
    got = check(response_xml(assertion_xml(groups=("staff", "ac-builders"))))
    assert got.name_id == "alice-nameid" and got.issuer == IDP and got.session_index == "idx-1"
    assert got.acr == PASSWORD and got.attributes["groups"] == ["staff", "ac-builders"]
    assert got.expires_at > datetime.now(UTC) + timedelta(minutes=5)


def test_a_signed_response_covers_its_assertion():
    got = check(response_xml(assertion_xml(), sign_assertion=False, sign_response=True, irt="_req1"), "_req1")
    assert got.name_id == "alice-nameid" and got.in_response_to == "_req1"


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (lambda: response_xml(assertion_xml(), sign_assertion=False), "not signed by the identity provider"),
        (lambda: response_xml(assertion_xml(), key=OTHER_KEY, cert=OTHER_CERT), "not signed by the identity provider"),
        (lambda: response_xml(assertion_xml(audience="https://other.example.com")), "another service (Audience)"),
        (lambda: response_xml(assertion_xml(recipient="https://other.example.com/acs")), "(Recipient)"),
        (lambda: response_xml(assertion_xml(), destination="https://other.example.com/acs"), "(Destination)"),
        (lambda: response_xml(assertion_xml(not_after=-120)), "it has expired"),
        (lambda: response_xml(assertion_xml(confirm_until=-120)), "expired (subject confirmation)"),
        (lambda: response_xml(assertion_xml(not_before=600)), "not valid yet"),
        (lambda: response_xml(assertion_xml(session_ends=-120)), "(SessionNotOnOrAfter)"),
        (lambda: response_xml(assertion_xml(issuer="https://evil.example.com")), "another identity provider"),
        (lambda: response_xml(assertion_xml(fmt=saml.TRANSIENT)), "transient"),
        (lambda: response_xml(assertion_xml(), status="urn:oasis:names:tc:SAML:2.0:status:Responder"), "Responder"),
    ],
)
def test_an_answer_that_is_not_signed_for_us_now_is_refused(make, why):
    with pytest.raises(Unauthorized, match=why.replace("(", r"\(").replace(")", r"\)")):
        check(make())


def test_the_leeway_admits_a_little_clock_skew():
    check(response_xml(assertion_xml(not_before=30, not_after=-30, confirm_until=-30)))


def test_a_changed_assertion_no_longer_verifies():
    signed = etree.tostring(sign(assertion_xml(name_id="alice-nameid"))).replace(b"alice-nameid", b"mallory")
    with pytest.raises(Unauthorized, match="not signed by the identity provider"):
        check(response_xml(signed.decode(), sign_assertion=False))


def test_signature_wrapping_reads_only_what_was_signed():
    """XML signature wrapping: a forged assertion carries the signature, the genuine signed one is hidden inside it.
    The signature still verifies (it covers the genuine one), so what is read must be the genuine one."""
    genuine = sign(assertion_xml(name_id="alice-nameid"))
    forged = etree.fromstring(assertion_xml(name_id="mallory", email="mallory@example.com"))
    signature = genuine.find("ds:Signature", saml.NS)
    forged.find("saml:Issuer", saml.NS).addnext(signature)  # the signature moves to the forged assertion...
    obj = etree.SubElement(signature, f"{{{saml.DS}}}Object")
    obj.append(genuine)  # ...and the genuine assertion hides in it
    got = check(response_xml(forged, sign_assertion=False))
    assert got.name_id == "alice-nameid" and got.attributes["email"] == ["alice@example.com"]


def test_a_second_assertion_beside_the_signed_one_is_refused():
    root = etree.fromstring(response_xml(assertion_xml()))
    root.insert(2, etree.fromstring(assertion_xml(name_id="mallory")))
    with pytest.raises(Unauthorized, match="2 assertions"):
        check(etree.tostring(root))


def test_a_comment_cannot_cut_the_name_short():
    """The signature does not cover comments: a NameID split by one is read whole, as signed."""
    signed = etree.tostring(sign(assertion_xml(name_id="alice@example.com.evil.test")))
    cut = signed.replace(b"alice@example.com.evil.test", b"alice@example.com<!---->.evil.test")
    assert check(response_xml(cut.decode(), sign_assertion=False)).name_id == "alice@example.com.evil.test"


def test_dtds_and_encrypted_assertions_are_refused():
    evil = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "y">]>' + response_xml(assertion_xml())
    with pytest.raises(Unauthorized, match="DTD"):
        check(evil)
    enc = etree.fromstring(response_xml(assertion_xml()))
    enc.remove(enc.find("saml:Assertion", saml.NS))
    etree.SubElement(enc, f"{{{saml.SAML}}}EncryptedAssertion")
    with pytest.raises(Unauthorized, match="encrypted assertions are not supported"):
        check(etree.tostring(enc))


def test_an_answer_must_be_to_the_sign_in_this_browser_started():
    answer = response_xml(assertion_xml(irt="_mine"), irt="_mine")
    assert check(answer, "_mine").in_response_to == "_mine"
    with pytest.raises(Unauthorized, match="answers another sign-in"):
        check(response_xml(assertion_xml(irt="_other"), irt="_other"), "_mine")
    with pytest.raises(Unauthorized, match="not started in this browser"):
        check(answer, None)  # another browser's sign-in, posted here
    unsolicited = response_xml(assertion_xml())
    with pytest.raises(Unauthorized, match="started at the identity provider are off"):
        check(unsolicited, None, allow_unsolicited=False)
    with pytest.raises(Unauthorized, match="started at the identity provider are off"):
        check(unsolicited, "_mine", allow_unsolicited=False)
    assert check(unsolicited, None, allow_unsolicited=True).in_response_to is None


def test_an_expired_signing_certificate_is_named():
    xml = response_xml(assertion_xml(), cert=EXPIRED_CERT)
    with pytest.raises(Unauthorized, match="validity dates"):
        check(xml, idp=idp_meta(EXPIRED_CERT))


def test_a_rollover_certificate_is_tried_too():
    idp = saml.read_metadata(metadata(OTHER_CERT, extra_cert=IDP_CERT).encode())
    assert len(idp.certs) == 2
    assert check(response_xml(assertion_xml()), idp=idp).name_id == "alice-nameid"


def test_metadata_must_name_one_identity_provider_with_a_redirect_endpoint():
    idp = idp_meta()
    assert (idp.entity_id, idp.sso_url, idp.slo_url) == (IDP, SSO_URL, SLO_URL)
    no_redirect = metadata().replace(f'Binding="{saml.BINDING_REDIRECT}" Location="{SSO_URL}"', 'Binding="x"')
    with pytest.raises(Unavailable, match="HTTP-Redirect"):
        saml.read_metadata(no_redirect.encode())
    with pytest.raises(Unavailable, match=r"2 SAML 2\.0 identity providers"):
        saml.read_metadata(
            f'<md:EntitiesDescriptor xmlns:md="{saml.MD}">{metadata()}{metadata()}</md:EntitiesDescriptor>'.encode()
        )
    no_key = metadata().split("<md:KeyDescriptor")[0] + metadata().split("</md:KeyDescriptor>")[1]
    with pytest.raises(Unavailable, match="no signing certificate"):
        saml.read_metadata(no_key.encode())
    with pytest.raises(Unavailable, match="not a web address"):
        saml.read_metadata(metadata().replace(f'Location="{SSO_URL}"', 'Location="javascript:alert(1)"').encode())


def test_claims_follow_the_usual_attribute_names():
    s = Settings(saml_groups_attr="http://schemas.microsoft.com/ws/2008/06/identity/claims/groups")
    entra = (
        '<saml:Attribute Name="http://schemas.microsoft.com/ws/2008/06/identity/claims/groups">'
        "<saml:AttributeValue>g-1</saml:AttributeValue></saml:Attribute>"
        f'<saml:Attribute Name="{saml.AMR_ATTR}"><saml:AttributeValue>'
        "http://schemas.microsoft.com/claims/multipleauthn</saml:AttributeValue></saml:Attribute>"
        '<saml:Attribute Name="sub"><saml:AttributeValue>someone-else</saml:AttributeValue></saml:Attribute>'
    )
    a = check(response_xml(assertion_xml(email="not an email", extra=entra)))
    claims = saml.claims_of(s, a)
    assert claims["sub"] == "alice-nameid" and claims["groups"] == ["g-1"] and "mfa" in claims["amr"]
    assert claims["email"] == "" and claims["email_verified"] is False and claims["name"] == "Alice Example"
    who = saml.identity(saml.claims_of(Settings(), check(response_xml(assertion_xml()))))
    assert (who.subject, who.email, who.email_verified, who.kind) == ("alice-nameid", "alice@example.com", True, "saml")


# --- settings -----------------------------------------------------------------------------------------------------


def test_saml_mode_needs_metadata_cookie_sessions_and_a_key_with_its_certificate(tmp_path):
    base = {"env": "dev", "secret_key": "k" * 64, "auth_mode": "saml", "public_url": WEB}
    with pytest.raises(RuntimeError, match="METADATA_URL"):
        check_auth_settings(Settings(session_mode="cookie", **base))
    meta = {"saml_idp_metadata_url": "https://idp.example.com/metadata"}
    with pytest.raises(RuntimeError, match="SESSION_MODE=cookie"):
        check_auth_settings(Settings(**base, **meta))
    check_auth_settings(Settings(session_mode="cookie", **base, **meta))
    with pytest.raises(RuntimeError, match="must be https"):
        check_auth_settings(Settings(session_mode="cookie", **{**base, "env": "prod", "allow_unisolated_scripts": True},
                                     saml_idp_metadata_url="http://idp.example.com/metadata"))  # fmt: skip
    with pytest.raises(RuntimeError, match="go together"):
        check_auth_settings(Settings(session_mode="cookie", saml_sp_key=_pem(SP_KEY), **base, **meta))
    with pytest.raises(RuntimeError, match="not the certificate"):
        check_auth_settings(Settings(session_mode="cookie", saml_sp_key=_pem(SP_KEY), saml_sp_cert=_pem(IDP_CERT),
                                     **base, **meta))  # fmt: skip
    (tmp_path / "sp.key").write_text(_pem(SP_KEY))
    check_auth_settings(Settings(session_mode="cookie", saml_sp_key=f"file:{tmp_path / 'sp.key'}",
                                 saml_sp_cert=_pem(SP_CERT), **base, **meta))  # fmt: skip


# --- through the API ----------------------------------------------------------------------------------------------


@pytest.fixture
def settings(settings: Settings, tmp_path) -> Settings:
    (tmp_path / "idp.xml").write_text(metadata())
    return settings.model_copy(
        update={
            "auth_mode": "saml", "session_mode": "cookie", "public_url": WEB,
            "saml_idp_metadata_file": str(tmp_path / "idp.xml"), "bootstrap_admin_emails": ["alice@example.com"],
        }
    )  # fmt: skip


def browser(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _local(url: str) -> str:
    """An address of the web app as the API sees it behind nginx."""
    assert url.startswith(WEB + "/api"), url
    return url.removeprefix(WEB + "/api")


def authn_request(location: str) -> tuple[Any, dict[str, str]]:
    parts = urlsplit(location)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == SSO_URL, location
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    return etree.fromstring(zlib.decompress(base64.b64decode(q["SAMLRequest"]), -15)), q


async def start(b: httpx.AsyncClient, path: str = "/v1/auth/saml/login", **params: str) -> tuple[str, str]:
    r = await b.get(path, params=params)
    assert r.status_code == 302, r.text
    req, q = authn_request(r.headers["location"])
    return req.get("ID"), q["RelayState"]


async def sign_in(b: httpx.AsyncClient, return_to: str = "/projects", **who: Any) -> httpx.Response:
    request_id, relay = await start(b, return_to=return_to)
    answer = response_xml(assertion_xml(irt=request_id, **who), irt=request_id)
    return await b.post("/v1/auth/saml/acs", data={"SAMLResponse": base64.b64encode(answer).decode(),
                                                   "RelayState": relay})  # fmt: skip


async def test_config_and_metadata(app, api_client, settings):
    assert (await api_client.get("/v1/auth/config")).json() == {
        "mode": "saml", "session": "cookie", "issuer": None, "client_id": None, "scopes": None, "audience": None,
        "portal_url": None, "tenant_param": None,
    }  # fmt: skip
    r = await api_client.get("/v1/auth/saml/metadata")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/samlmetadata+xml")
    md = etree.fromstring(r.content)
    assert md.get("entityID") == SP
    acs = md.find("md:SPSSODescriptor/md:AssertionConsumerService", saml.NS)
    assert acs.get("Location") == ACS and acs.get("Binding") == saml.BINDING_POST
    assert md.find("md:SPSSODescriptor", saml.NS).get("WantAssertionsSigned") == "true"
    assert md.find("md:SPSSODescriptor/md:KeyDescriptor", saml.NS) is None  # no key of ours: nothing to publish
    app.state.settings = settings.model_copy(update={"auth_mode": "oidc"})
    assert (await api_client.get("/v1/auth/saml/metadata")).status_code == 404
    assert (await api_client.post("/v1/auth/saml/acs", data={"SAMLResponse": "x"})).status_code == 404


async def test_sign_in_starts_a_session_for_the_named_person(app):
    async with browser(app) as b:
        r = await b.get("/v1/auth/login", params={"return_to": "/projects"})  # the web app's sign-in comes here too
        req, q = authn_request(r.headers["location"])
        assert req.get("AssertionConsumerServiceURL") == ACS and req.get("Destination") == SSO_URL
        assert req.find("saml:Issuer", saml.NS).text == SP and req.get("ForceAuthn") is None
        assert "Signature" not in q  # no key of ours: unsigned
        login = next(c for c in r.headers.get_list("set-cookie") if c.startswith("ac_login="))
        assert "HttpOnly" in login
        r = await sign_in(b)
        assert r.status_code == 302 and r.headers["location"] == f"{WEB}/projects", r.text
        me = await b.get("/v1/me")
        assert me.status_code == 200 and me.json()["email"] == "alice@example.com" and me.json()["role"] == "admin"
    async with app.state.db.sessionmaker() as s:
        row = await s.scalar(select(AuthSession))
        user = await s.get(AppUser, row.user_id)
        audit = await s.scalar(select(AuditLog).where(AuditLog.action == "sign_in"))
    assert row.method == "saml" and row.idp_sid == "idx-1" and row.claims["sub"] == "alice-nameid"
    assert user.oidc_subject == "saml:alice-nameid" and user.display_name == "Alice Example"
    assert audit is not None and audit.detail["method"] == "saml" and audit.detail["acr"] == PASSWORD


async def test_over_https_the_sign_in_cookie_survives_the_providers_cross_site_post(app, settings):
    app.state.settings = settings.model_copy(update={"public_url": "https://canvas.example.com"})
    async with browser(app) as b:
        r = await b.get("/v1/auth/saml/login")
    login = next(c for c in r.headers.get_list("set-cookie") if c.startswith("__Host-ac_login="))
    assert "SameSite=none" in login and "Secure" in login and "HttpOnly" in login


async def test_the_same_assertion_signs_in_once(app):
    async with browser(app) as b:
        request_id, relay = await start(b)
        answer = base64.b64encode(response_xml(assertion_xml(irt=request_id), irt=request_id)).decode()
        r = await b.post("/v1/auth/saml/acs", data={"SAMLResponse": answer, "RelayState": relay})
        assert r.status_code == 302
    async with browser(app) as again:  # replayed from elsewhere, with a fresh sign-in of its own
        _, relay = await start(again)
        r = await again.post("/v1/auth/saml/acs", data={"SAMLResponse": answer, "RelayState": relay})
    assert r.status_code == 401 and "Sign-in failed" in r.text
    assert "default-src 'none'" in r.headers["content-security-policy"]


async def test_a_refused_answer_starts_no_session(app):
    async with browser(app) as b:
        request_id, relay = await start(b)
        forged = response_xml(assertion_xml(irt=request_id), irt=request_id, key=OTHER_KEY, cert=OTHER_CERT)
        r = await b.post("/v1/auth/saml/acs", data={"SAMLResponse": base64.b64encode(forged).decode(),
                                                    "RelayState": relay})  # fmt: skip
        assert r.status_code == 401 and "not signed by the identity provider" in r.text
        assert "ac_session" not in b.cookies and (await b.get("/v1/me")).status_code == 401
        r = await b.post("/v1/auth/saml/acs", data={"SAMLResponse": "not base64!"})
        assert r.status_code == 401


async def test_sign_ins_started_at_the_provider_need_the_setting(app, settings):
    unsolicited = base64.b64encode(response_xml(assertion_xml())).decode()
    async with browser(app) as b:
        r = await b.post("/v1/auth/saml/acs", data={"SAMLResponse": unsolicited, "RelayState": "/projects"})
        assert r.status_code == 401 and "started at the identity provider are off" in r.text
    app.state.settings = settings.model_copy(update={"saml_allow_idp_initiated": True})
    async with browser(app) as b:
        r = await b.post("/v1/auth/saml/acs", data={"SAMLResponse": unsolicited, "RelayState": "/projects"})
        assert r.status_code == 302 and r.headers["location"] == f"{WEB}/projects"
        assert (await b.get("/v1/me")).status_code == 200
        r = await b.post("/v1/auth/saml/acs", data={
            "SAMLResponse": base64.b64encode(response_xml(assertion_xml())).decode(),
            "RelayState": "https://evil.example.com/"})  # fmt: skip
        assert r.headers["location"] == f"{WEB}/"  # never another site


async def test_groups_give_roles(app):
    async with browser(app) as b:
        assert (await sign_in(b)).status_code == 302  # alice: the bootstrap admin
    async with app.state.db.sessionmaker() as s:
        org = await s.scalar(select(Organization))
        org.sso_groups = {"claim": "groups", "roles": {"ac-builders": "builder"}, "unmatched": "keep"}
        await s.commit()
        org_id = org.id
    async with browser(app) as b:
        r = await sign_in(b, name_id="bob-nameid", email="bob@example.com", groups=("staff", "ac-builders"))
        assert r.status_code == 302, r.text
        me = (await b.get("/v1/me")).json()
    assert me["role"] == "builder" and me["org_id"] == org_id
    async with app.state.db.sessionmaker() as s:
        bob = await s.scalar(select(AppUser).where(AppUser.oidc_subject == "saml:bob-nameid"))
        assert (await s.get(Membership, (org_id, bob.id))).role == "builder"


async def test_a_saml_name_cannot_be_an_oidc_subject(app):
    async with app.state.db.sessionmaker() as s:
        s.add(AppUser(id="usr_oidc", oidc_subject="oidc:alice-nameid", email="", display_name="OIDC Alice"))
        await s.commit()
    async with browser(app) as b:
        assert (await sign_in(b)).status_code == 302
        assert (await b.get("/v1/me")).json()["id"] != "usr_oidc"
    async with app.state.db.sessionmaker() as s:
        ended = await sessions.end_for_provider(s, "oidc", None, "alice-nameid")  # an OIDC provider's logout
    assert ended == []


async def test_a_stronger_sign_in_is_asked_for_once(app, settings):
    app.state.settings = settings.model_copy(update={"oidc_required_acr": [MFA]})
    async with browser(app) as b:
        r = await sign_in(b)
        assert r.status_code == 302 and r.headers["location"].startswith(f"{WEB}/api/v1/auth/login?"), r.text
        assert "ac_session" not in b.cookies
        again = await b.get(_local(r.headers["location"]))
        req, q = authn_request(again.headers["location"])
        assert req.get("ForceAuthn") == "true"
        refs = req.findall("samlp:RequestedAuthnContext/saml:AuthnContextClassRef", saml.NS)
        assert [x.text for x in refs] == [MFA]
        answer = response_xml(assertion_xml(irt=req.get("ID")), irt=req.get("ID"))  # still not strong enough
        r = await b.post("/v1/auth/saml/acs", data={"SAMLResponse": base64.b64encode(answer).decode(),
                                                    "RelayState": q["RelayState"]})  # fmt: skip
        assert r.status_code == 401 and "stronger sign-in" in r.text  # said, not asked a third time
        request_id, relay = await start(b, prompt="login", acr_values=MFA, step="true")
        answer = response_xml(assertion_xml(irt=request_id, acr=MFA), irt=request_id)
        r = await b.post("/v1/auth/saml/acs", data={"SAMLResponse": base64.b64encode(answer).decode(),
                                                    "RelayState": relay})  # fmt: skip
        assert r.status_code == 302 and (await b.get("/v1/me")).status_code == 200


async def test_the_providers_bearer_tokens_are_refused_but_cookie_routes_of_oidc_are_off(app, api_client):
    app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    r = await api_client.get("/v1/me", headers=bearer(token()))
    assert r.status_code == 401 and "SAML" in r.json()["detail"]
    assert (await api_client.get("/v1/auth/callback", params={"code": "c", "state": "s"})).status_code == 404
    assert (await api_client.post("/v1/auth/backchannel-logout", data={"logout_token": "x"})).status_code == 404


async def test_signing_out_here_signs_out_at_the_provider(app):
    async with browser(app) as b:
        await sign_in(b)
        r = await b.post("/v1/auth/logout", headers={"X-CSRF-Token": b.cookies["ac_csrf"]})
        assert r.status_code == 200
        url = urlsplit(r.json()["redirect"])
        assert f"{url.scheme}://{url.netloc}{url.path}" == SLO_URL
        q = parse_qs(url.query)
        req = etree.fromstring(zlib.decompress(base64.b64decode(q["SAMLRequest"][0]), -15))
        assert req.tag == f"{{{saml.SAMLP}}}LogoutRequest" and req.get("Destination") == SLO_URL
        assert req.find("saml:NameID", saml.NS).text == "alice-nameid"
        assert req.find("saml:NameID", saml.NS).get("Format") == PERSISTENT
        assert req.find("samlp:SessionIndex", saml.NS).text == "idx-1"
        assert (await b.get("/v1/me")).status_code == 401
        back = await b.get("/v1/auth/saml/slo", params={"SAMLResponse": "anything"})  # the provider's answer
        assert back.status_code == 303 and back.headers["location"] == f"{WEB}/"


def logout_request_xml(*, name_id: str = "alice-nameid", session_index: str | None = "idx-1", age: float = 0) -> str:
    index = f"<samlp:SessionIndex>{session_index}</samlp:SessionIndex>" if session_index else ""
    return (
        f'<samlp:LogoutRequest {NSDECL} ID="{saml.new_id()}" Version="2.0" IssueInstant="{_t(-age)}" '
        f'Destination="{SLO}"><saml:Issuer>{IDP}</saml:Issuer>'
        f'<saml:NameID Format="{PERSISTENT}">{name_id}</saml:NameID>{index}</samlp:LogoutRequest>'
    )


async def _live(app) -> list[AuthSession]:
    async with app.state.db.sessionmaker() as s:
        return list(await s.scalars(select(AuthSession).where(AuthSession.revoked_at.is_(None))))


async def test_the_providers_signed_logout_ends_that_session(app):
    async with browser(app) as b:
        await sign_in(b)
    async with browser(app) as other:
        await sign_in(other, session_index="idx-2")
    assert len(await _live(app)) == 2
    async with browser(app) as idp:
        unsigned = base64.b64encode(logout_request_xml().encode()).decode()
        assert (await idp.post("/v1/auth/saml/slo", data={"SAMLRequest": unsigned})).status_code == 400
        forged = base64.b64encode(etree.tostring(sign(logout_request_xml(), OTHER_KEY, OTHER_CERT))).decode()
        assert (await idp.post("/v1/auth/saml/slo", data={"SAMLRequest": forged})).status_code == 400
        stale = base64.b64encode(etree.tostring(sign(logout_request_xml(age=3600)))).decode()
        assert (await idp.post("/v1/auth/saml/slo", data={"SAMLRequest": stale})).status_code == 400
        assert len(await _live(app)) == 2
        good = base64.b64encode(etree.tostring(sign(logout_request_xml()))).decode()
        r = await idp.post("/v1/auth/saml/slo", data={"SAMLRequest": good, "RelayState": "rs"})
    assert r.status_code == 303
    url = urlsplit(r.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == SLO_URL and parse_qs(url.query)["RelayState"] == ["rs"]
    answer = etree.fromstring(zlib.decompress(base64.b64decode(parse_qs(url.query)["SAMLResponse"][0]), -15))
    assert answer.find("samlp:Status/samlp:StatusCode", saml.NS).get("Value") == saml.SUCCESS
    [left] = await _live(app)
    assert left.idp_sid == "idx-2"  # only the provider session it named
    async with app.state.db.sessionmaker() as s:
        assert await s.scalar(select(AuditLog).where(AuditLog.action == "backchannel_logout")) is not None


async def test_a_logout_on_the_redirect_binding_is_signed_over_its_query(app):
    async with browser(app) as b:
        await sign_in(b)
    deflater = zlib.compressobj(9, zlib.DEFLATED, -15)
    value = base64.b64encode(deflater.compress(logout_request_xml(session_index=None).encode()) + deflater.flush())
    query = f"SAMLRequest={quote(value.decode(), safe='')}&SigAlg={quote(saml.RSA_SHA256, safe='')}"
    signature = base64.b64encode(IDP_KEY.sign(query.encode(), padding.PKCS1v15(), hashes.SHA256())).decode()
    async with browser(app) as idp:
        forged = base64.b64encode(OTHER_KEY.sign(query.encode(), padding.PKCS1v15(), hashes.SHA256())).decode()
        assert (await idp.get(f"/v1/auth/saml/slo?{query}&Signature={quote(forged, safe='')}")).status_code == 400
        assert len(await _live(app)) == 1
        r = await idp.get(f"/v1/auth/saml/slo?{query}&Signature={quote(signature, safe='')}")
    assert r.status_code == 303 and r.headers["location"].startswith(SLO_URL)
    assert await _live(app) == []  # no SessionIndex: every SAML session of that person


async def test_with_a_key_our_requests_are_signed_and_the_metadata_names_it(app, settings):
    app.state.settings = settings.model_copy(update={"saml_sp_key": _pem(SP_KEY), "saml_sp_cert": _pem(SP_CERT)})
    async with browser(app) as b:
        md = etree.fromstring((await b.get("/v1/auth/saml/metadata")).content)
        der = md.find("md:SPSSODescriptor/md:KeyDescriptor/ds:KeyInfo/ds:X509Data/ds:X509Certificate", saml.NS).text
        assert x509.load_der_x509_certificate(base64.b64decode(der)) == SP_CERT
        r = await b.get("/v1/auth/saml/login")
    query = urlsplit(r.headers["location"]).query
    signed, _, signature = query.rpartition("&Signature=")
    from urllib.parse import unquote

    SP_CERT.public_key().verify(
        base64.b64decode(unquote(signature)), signed.encode(), padding.PKCS1v15(), hashes.SHA256()
    )  # fmt: skip  (raises when it does not verify)


async def test_metadata_from_an_address_is_kept_and_its_last_copy_used_while_it_is_down(settings):
    calls = {"n": 0, "down": False}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["down"]:
            return httpx.Response(503)
        assert str(request.url) == "https://idp.example.com/metadata"
        return httpx.Response(200, content=metadata().encode())

    s = settings.model_copy(update={"saml_idp_metadata_file": None,
                                    "saml_idp_metadata_url": "https://idp.example.com/metadata"})  # fmt: skip
    client = saml.SamlClient(s, transport=httpx.MockTransport(handler))
    assert (await client.idp()).entity_id == IDP and (await client.idp()).entity_id == IDP and calls["n"] == 1
    client._fetched -= saml.METADATA_TTL_S + 1  # an hour later, the provider is down
    calls["down"] = True
    assert (await client.idp()).entity_id == IDP and calls["n"] == 2
    with pytest.raises(Unavailable, match="cannot reach"):
        await saml.SamlClient(s, transport=httpx.MockTransport(handler)).idp()


FEDERATION_KEY, FEDERATION_CERT = _keypair()  # signs the metadata: not the key that signs answers


def signed_metadata(
    xml: str | None = None, key: rsa.RSAPrivateKey = FEDERATION_KEY, cert: x509.Certificate = FEDERATION_CERT,
    until: float | None = None,
) -> Any:  # fmt: skip
    """A metadata document signed as a whole, its signature first in it."""
    root = etree.fromstring(xml or metadata())
    root.set("ID", saml.new_id())
    if until is not None:
        root.set("validUntil", _t(until))
    root.insert(0, etree.fromstring(f'<ds:Signature xmlns:ds="{saml.DS}" Id="placeholder"/>'))
    return XMLSigner(c14n_algorithm=EXC_C14N).sign(root, key=_pem(key), cert=[cert], reference_uri=root.get("ID"))


def test_metadata_signed_with_the_configured_certificate_is_read():
    by = (OTHER_CERT, FEDERATION_CERT)  # two during a rollover
    idp = saml.read_metadata(etree.tostring(signed_metadata(until=600)), by)
    assert idp.entity_id == IDP and idp.certs == (IDP_CERT,) and idp.valid_until is not None
    group = f'<md:EntitiesDescriptor xmlns:md="{saml.MD}">{metadata()}</md:EntitiesDescriptor>'
    assert saml.read_metadata(etree.tostring(signed_metadata(group)), by).certs == (IDP_CERT,)
    # without a configured certificate a signature is not looked at, as before
    assert saml.read_metadata(etree.tostring(signed_metadata(key=OTHER_KEY, cert=OTHER_CERT))).entity_id == IDP


def _changed() -> bytes:
    return etree.tostring(signed_metadata()).replace(SSO_URL.encode(), b"https://evil.example.com/sso")


def _wrapped_deeper() -> bytes:
    """The genuine signed document inside a forged one that carries no signature of its own."""
    outer = etree.fromstring(
        f'<md:EntitiesDescriptor xmlns:md="{saml.MD}">{metadata(OTHER_CERT)}</md:EntitiesDescriptor>'
    )
    outer.append(signed_metadata())
    return etree.tostring(outer)


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (lambda: metadata().encode(), "is not signed, and"),
        (lambda: etree.tostring(signed_metadata(key=OTHER_KEY, cert=OTHER_CERT)), "is not signed with"),
        (_changed, "is not signed with"),
        (_wrapped_deeper, "is not signed, and"),
        (lambda: etree.tostring(signed_metadata(until=-60)), "ended on"),
        (lambda: etree.tostring(sign(assertion_xml(), FEDERATION_KEY, FEDERATION_CERT)), "covers something else"),
    ],
)
def test_metadata_that_is_not_what_the_signer_says_now_is_refused(make, why):
    with pytest.raises(Unavailable, match=why):
        saml.read_metadata(make(), (FEDERATION_CERT,))


def test_forged_metadata_around_the_signed_one_is_never_read():
    """Signature wrapping: the forged document carries the genuine signature and hides the genuine document in it. The
    signature verifies, so what is read must be the genuine document, not the forger's certificate."""
    genuine = signed_metadata()
    forged = etree.fromstring(metadata(OTHER_CERT))
    signature = genuine.find("ds:Signature", saml.NS)
    forged.insert(0, signature)
    etree.SubElement(signature, f"{{{saml.DS}}}Object").append(genuine)
    idp = saml.read_metadata(etree.tostring(forged), (FEDERATION_CERT,))
    assert idp.certs == (IDP_CERT,)


async def test_signed_metadata_is_not_used_past_its_end_even_while_the_provider_is_down(settings, tmp_path):
    served = {"xml": etree.tostring(signed_metadata(until=600)), "status": 200}
    s = settings.model_copy(update={
        "saml_idp_metadata_file": None, "saml_idp_metadata_url": "https://idp.example.com/metadata",
        "saml_idp_metadata_cert": _pem(FEDERATION_CERT),
    })  # fmt: skip
    transport = httpx.MockTransport(lambda r: httpx.Response(served["status"], content=served["xml"]))
    client = saml.SamlClient(s, transport=transport)
    first = await client.idp()
    client._fetched -= saml.METADATA_TTL_S + 1
    served["xml"] = metadata(OTHER_CERT).encode()  # someone else answers at the address: the signed copy stays
    assert (await client.idp()).certs == (IDP_CERT,)
    assert first.valid_until is not None
    client._idp = dataclasses.replace(first, valid_until=datetime.now(UTC) - timedelta(seconds=1))
    served["status"] = 503
    with pytest.raises(Unavailable, match="cannot reach"):
        await client.idp()
    pem = tmp_path / "federation.pem"
    pem.write_text(_pem(OTHER_CERT) + _pem(FEDERATION_CERT))
    assert saml.metadata_certs(s.model_copy(update={"saml_idp_metadata_cert": f"file:{pem}"}))[1] == FEDERATION_CERT
    with pytest.raises(RuntimeError, match="AGENTCANVAS_SAML_IDP_METADATA_CERT cannot be read"):
        saml.check_settings(s.model_copy(update={"saml_idp_metadata_cert": "not a certificate"}))


async def test_the_session_ends_when_the_provider_says(app):
    """SessionNotOnOrAfter: the session here ends then too, never later than the server's own limit."""

    async def expiry(**kw: Any) -> datetime:
        async with browser(app) as b:
            assert (await sign_in(b, **kw)).status_code == 302
            assert (await b.get("/v1/me")).status_code == 200
        async with app.state.db.sessionmaker() as s:
            row = (await s.scalars(select(AuthSession).order_by(AuthSession.created_at.desc()).limit(1))).one()
        return row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)

    now, minute = datetime.now(UTC), timedelta(minutes=1)
    assert abs(await expiry(session_ends=3600) - now - timedelta(hours=1)) < 2 * minute  # and the leeway
    assert abs(await expiry(session_ends=30 * 86400) - now - timedelta(hours=24)) < minute  # the server's limit
    assert abs(await expiry() - now - timedelta(hours=24)) < minute
    async with browser(app) as b:
        await sign_in(b, session_ends=3600)
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(AuthSession).values(expires_at=datetime.now(UTC) - minute))
            await s.commit()
        assert (await b.get("/v1/me")).status_code == 401


async def test_used_assertions_are_forgotten_once_they_expire(app):
    now = datetime.now(UTC)
    async with app.state.db.sessionmaker() as s:
        await saml_replay.use(s, IDP, "_a", now - timedelta(minutes=1))
        await saml_replay.use(s, IDP, "_b", now + timedelta(minutes=5))
        with pytest.raises(Unauthorized, match="used already"):
            await saml_replay.use(s, IDP, "_b", now + timedelta(minutes=5))
        assert await saml_replay.purge(s, now) == 1
        assert [r.id for r in await s.scalars(select(SamlReplay))] == [saml.replay_key(IDP, "_b")]


async def test_a_session_ended_by_the_provider_stays_ended(app):
    async with browser(app) as b:
        await sign_in(b)
        async with app.state.db.sessionmaker() as s:
            assert await sessions.end_for_provider(s, "saml", "idx-1", "alice-nameid")
        assert (await b.get("/v1/me")).status_code == 401
        async with app.state.db.sessionmaker() as s:  # the same person signing in again gets a new session
            await s.execute(update(AuthSession).values(revoked_reason="provider"))
            await s.commit()
        assert (await sign_in(b)).status_code == 302 and (await b.get("/v1/me")).status_code == 200


async def test_doctor_reads_the_metadata_and_its_certificates_dates(tmp_path):
    from agentcanvas import doctor

    meta = tmp_path / "idp.xml"
    meta.write_text(metadata())
    s = Settings(auth_mode="saml", saml_idp_metadata_file=str(meta))
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))) as c:
        ok = await doctor.check_sign_in(s, c)
        meta.write_text(metadata(EXPIRED_CERT))
        expired = await doctor.check_sign_in(s, c)
        meta.write_text("<nope/>")
        unreadable = await doctor.check_sign_in(s, c)
    assert ok.status == "ok" and ok.detail.startswith(f"{IDP}: 1 signing certificate(s), valid until ")
    assert expired.status == "error" and "validity dates" in expired.detail
    assert unreadable.status == "error" and "0 SAML 2.0 identity providers" in unreadable.detail
