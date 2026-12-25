"""SAML 2.0 sign-in to the web app, as a service provider (`AGENTCANVAS_AUTH_MODE=saml`, SEC-3).

`GET /v1/auth/saml/login` sends the browser to the identity provider with an AuthnRequest (HTTP-Redirect binding),
remembering its ID in a signed cookie; the provider posts its Response back to `POST /v1/auth/saml/acs`
(HTTP-POST binding), where it is checked here and, if good, a server-side session starts (`services/sessions.py`),
exactly as an OpenID Connect sign-in does (`api/v1/auth.complete_sign_in`).

What an answer must be to sign anyone in:

- **Signed** by one of the provider's certificates from its metadata (the Response, or the Assertion in it), with
  SHA-256 or stronger. Only what the signature covers is read: the element `signxml.XMLVerifier.verify` returns,
  never the document it came in, so a signed assertion wrapped in forged XML gives nothing (XML signature wrapping).
  A Response holds exactly one Assertion. DTDs and entities are refused before anything is parsed further.
- **For us**: the assertion's `Audience` is our entity id; the bearer `SubjectConfirmationData` names our ACS address
  as its `Recipient`; the Response's `Destination`, when there is one, is that address too; the issuer is the
  provider's entity id.
- **In time**: `NotBefore` / `NotOnOrAfter` (of the conditions and of the subject confirmation), with
  `saml_leeway_s` of clock skew.
- **Ours**: an answer to a sign-in started here carries that request's ID (`InResponseTo`), signed; one started at the
  provider (no `InResponseTo`) is accepted only with `saml_allow_idp_initiated`.
- **For as long as the provider says**: a session it ends at a time of its own (`SessionNotOnOrAfter`) ends then here
  too, if that is sooner than this server's limit.
- **New**: each assertion signs in once (`saml_replay`, kept until its time limits pass).

The provider's metadata holds the certificates everything above rests on. With `saml_idp_metadata_cert` its document
must be signed with that certificate and within its `validUntil`, and only what the signature covers is read.

Encrypted assertions are not supported (turn encryption off at the provider; the answer travels over https): signxml
and cryptography have no XML Encryption, and decrypting by hand what a stranger may post, in the CBC mode most
providers use, invites a padding oracle. A
transient NameID is refused: it changes at every sign-in, and people are keyed by it (`saml:<NameID>`).

The provider's metadata comes from `saml_idp_metadata_url` (fetched with a timeout, kept an hour, the last good copy
used while the address cannot be reached) or `saml_idp_metadata_file`. The provider is the operator's own choice, so
the address is not restricted to public ones, as for OIDC discovery (`security/oidc_code.py`).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import secrets
import time
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import httpx
from cryptography import x509
from cryptography.exceptions import InvalidSignature as CryptoInvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from lxml import etree  # pyright: ignore[reportAttributeAccessIssue]  # a compiled module, no stubs
from signxml.exceptions import InvalidCertificate, SignXMLException
from signxml.verifier import SignatureConfiguration, XMLVerifier

from agentcanvas.errors import Unauthorized, Unavailable
from agentcanvas.log import get_logger
from agentcanvas.security.auth import Identity
from agentcanvas.settings import Settings

log = get_logger(__name__)

SAMLP = "urn:oasis:names:tc:SAML:2.0:protocol"
SAML = "urn:oasis:names:tc:SAML:2.0:assertion"
MD = "urn:oasis:names:tc:SAML:2.0:metadata"
DS = "http://www.w3.org/2000/09/xmldsig#"
NS = {"samlp": SAMLP, "saml": SAML, "md": MD, "ds": DS}
BINDING_REDIRECT = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
BINDING_POST = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
PROTOCOL = "urn:oasis:names:tc:SAML:2.0:protocol"
SUCCESS = "urn:oasis:names:tc:SAML:2.0:status:Success"
BEARER = "urn:oasis:names:tc:SAML:2.0:cm:bearer"
TRANSIENT = "urn:oasis:names:tc:SAML:2.0:nameid-format:transient"
EMAIL_FORMAT = "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"
UNSPECIFIED = "urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified"
SIG_ALGS = {  # the redirect binding's signature algorithms (RSA): ours is the first
    "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256": hashes.SHA256,
    "http://www.w3.org/2001/04/xmldsig-more#rsa-sha384": hashes.SHA384,
    "http://www.w3.org/2001/04/xmldsig-more#rsa-sha512": hashes.SHA512,
}
RSA_SHA256 = next(iter(SIG_ALGS))

MAX_XML = 512 * 1024  # a decoded SAML message (an answer with a few hundred groups is well under 100 KiB)
MAX_ATTRIBUTES, MAX_VALUES, MAX_VALUE = 64, 500, 1024
METADATA_TTL_S = 3600
TIMEOUT_S = 10.0
LOGOUT_MAX_AGE = timedelta(minutes=10)  # a logout request older than this is refused (with the leeway)

# where the usual providers put a person's email and name (Okta and Keycloak let you name them; Entra ID and ADFS
# use the claim URIs; urn:oid: are the LDAP attribute names Shibboleth sends)
EMAIL_ATTRS = (
    "email", "mail", "Email", "emailAddress", "emailaddress",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress", "urn:oid:0.9.2342.19200300.100.1.3",
)  # fmt: skip
NAME_ATTRS = (
    "displayName", "displayname", "name", "http://schemas.microsoft.com/identity/claims/displayname",
    "urn:oid:2.16.840.1.113730.3.1.241",
)  # fmt: skip
GIVEN_ATTRS = ("givenName", "firstName", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/givenname",
               "urn:oid:2.5.4.42")  # fmt: skip
SURNAME_ATTRS = ("sn", "surname", "lastName", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/surname",
                 "urn:oid:2.5.4.4")  # fmt: skip
# Entra ID and ADFS say how the person signed in here; "multipleauthn" is their multi-factor
AMR_ATTR = "http://schemas.microsoft.com/claims/authnmethodsreferences"
# the claims a sign-in sets itself: an attribute of the same name never replaces one
RESERVED = frozenset({"sub", "iss", "email", "email_verified", "name", "groups", "acr", "amr", "sid", "name_id_format",
                      "saml", "iat", "exp"})  # fmt: skip


def _refuse(why: str) -> Unauthorized:
    return Unauthorized(f"the SAML sign-in was refused: {why}")


# --- XML in -----------------------------------------------------------------------------------------------------

_PARSER = etree.XMLParser(
    resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False, huge_tree=False, remove_pis=True
)


def parse_xml(data: bytes) -> etree._Element:
    """A SAML message's XML, parsed without DTDs, entities or network access (401 for anything else)."""
    if len(data) > MAX_XML:
        raise _refuse("the message is too large")
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise _refuse("the message has a DTD")
    try:
        root = etree.fromstring(data, parser=_PARSER)
    except (etree.XMLSyntaxError, ValueError):
        raise _refuse("the message is not well-formed XML") from None
    if root.getroottree().docinfo.doctype:  # another encoding hid it from the check above
        raise _refuse("the message has a DTD")
    return root


def decode_post(value: str) -> bytes:
    """A message of the HTTP-POST binding: base64, perhaps wrapped across lines."""
    try:
        data = base64.b64decode("".join(value.split()), validate=True)
    except (binascii.Error, ValueError):
        raise _refuse("the message is not base64") from None
    if len(data) > MAX_XML:
        raise _refuse("the message is too large")
    return data


def decode_redirect(value: str) -> bytes:
    """A message of the HTTP-Redirect binding: raw DEFLATE, then base64 (already URL-decoded)."""
    data = decode_post(value)
    inflater = zlib.decompressobj(-15)
    try:
        out = inflater.decompress(data, MAX_XML + 1)
    except zlib.error:
        raise _refuse("the message is not DEFLATE-compressed") from None
    if len(out) > MAX_XML or inflater.unconsumed_tail:
        raise _refuse("the message is too large")
    return out


def _time(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        when = datetime.fromisoformat(value.strip())
    except ValueError:
        raise _refuse(f"'{value[:40]}' is not a time") from None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _text(el: etree._Element | None) -> str:
    return "" if el is None or el.text is None else el.text.strip()


def _only(el: etree._Element, path: str, what: str, required: bool = True) -> etree._Element | None:
    found = el.findall(path, NS)
    if len(found) > 1:
        raise _refuse(f"the message has {len(found)} {what}")
    if not found and required:
        raise _refuse(f"the message has no {what}")
    return found[0] if found else None


# --- the identity provider's metadata ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IdpMetadata:
    entity_id: str
    sso_url: str  # SingleSignOnService, HTTP-Redirect binding
    slo_url: str | None  # SingleLogoutService, HTTP-Redirect binding
    slo_response_url: str | None  # where a LogoutResponse goes on that binding (ResponseLocation, else Location)
    slo_post_url: str | None  # SingleLogoutService, HTTP-POST binding (when it has no redirect one)
    certs: tuple[x509.Certificate, ...]  # signing certificates (two during a rollover)
    valid_until: datetime | None = None  # a signed document's own end (`validUntil`); None: unsigned, or it names none


def _web_url(value: str | None, what: str) -> str | None:
    if value is None:
        return None
    url = value.strip()
    if urlsplit(url).scheme not in ("https", "http") or not urlsplit(url).netloc:
        raise Unavailable(f"the identity provider's metadata has a {what} that is not a web address")
    return url


def _signed_metadata(root: etree._Element, certs: tuple[x509.Certificate, ...]) -> etree._Element:
    """What one of `certs` signed in a metadata document (the signature is the document element's own), and only
    that: an unsigned copy around or beside it is never read."""
    kinds = (f"{{{MD}}}EntityDescriptor", f"{{{MD}}}EntitiesDescriptor")
    if not _has_signature(root):
        raise Unavailable(
            "the identity provider's metadata is not signed, and AGENTCANVAS_SAML_IDP_METADATA_CERT is set"
        )
    try:
        signed = _verified(root, certs, "./")
    except Unauthorized:
        raise Unavailable(
            "the identity provider's metadata is not signed with AGENTCANVAS_SAML_IDP_METADATA_CERT (or that "
            "certificate is out of its validity dates)"
        ) from None
    if signed.tag not in kinds:
        raise Unavailable("the signature of the identity provider's metadata covers something else")
    return signed


def _ends(entity: etree._Element) -> datetime | None:
    """The earliest `validUntil` that holds for an entity: its own, and those of the documents around it."""
    ends = [_time(el.get("validUntil")) for el in (entity, *entity.iterancestors())]
    return min((t for t in ends if t is not None), default=None)


def read_metadata(
    data: bytes, signed_by: tuple[x509.Certificate, ...] = (), now: datetime | None = None
) -> IdpMetadata:
    """The identity provider in a metadata document (an EntityDescriptor, or an EntitiesDescriptor naming one IdP).
    With `signed_by` the document must be signed with one of these certificates and not past its `validUntil`."""
    try:
        root = parse_xml(data)
    except Unauthorized as exc:
        raise Unavailable(f"the identity provider's metadata cannot be read: {exc.detail}") from None
    if signed_by:
        root = _signed_metadata(root, signed_by)
    entities = [root] if root.tag == f"{{{MD}}}EntityDescriptor" else root.findall(f".//{{{MD}}}EntityDescriptor")
    idps = [(e, d) for e in entities for d in e.findall("md:IDPSSODescriptor", NS)
            if PROTOCOL in (d.get("protocolSupportEnumeration") or "").split()]  # fmt: skip
    if len(idps) != 1:
        raise Unavailable(f"the identity provider's metadata names {len(idps)} SAML 2.0 identity providers, not one")
    entity, idp = idps[0]
    entity_id = (entity.get("entityID") or "").strip()
    if not entity_id:
        raise Unavailable("the identity provider's metadata has no entityID")
    until = None
    if signed_by:
        try:
            until = _ends(entity)
        except Unauthorized:
            raise Unavailable("the identity provider's metadata has a validUntil that is not a time") from None
        if until is not None and until <= (now or datetime.now(UTC)):
            raise Unavailable(f"the identity provider's signed metadata ended on {until:%Y-%m-%d} (validUntil)")

    def service(tag: str, binding: str) -> etree._Element | None:
        return next((s for s in idp.findall(f"md:{tag}", NS) if s.get("Binding") == binding), None)

    sso = service("SingleSignOnService", BINDING_REDIRECT)
    if sso is None:
        raise Unavailable("the identity provider's metadata has no SingleSignOnService with the HTTP-Redirect binding")
    slo, slo_post = service("SingleLogoutService", BINDING_REDIRECT), service("SingleLogoutService", BINDING_POST)
    certs: list[x509.Certificate] = []
    for key in idp.findall("md:KeyDescriptor", NS):
        if key.get("use") not in (None, "signing"):
            continue
        for found in key.findall("ds:KeyInfo/ds:X509Data/ds:X509Certificate", NS):
            try:
                certs.append(x509.load_der_x509_certificate(base64.b64decode("".join(_text(found).split()))))
            except ValueError:
                raise Unavailable("the identity provider's metadata has a certificate that cannot be read") from None
    if not certs:
        raise Unavailable("the identity provider's metadata has no signing certificate")
    return IdpMetadata(
        entity_id=entity_id,
        sso_url=_web_url(sso.get("Location"), "SingleSignOnService") or "",
        slo_url=_web_url(slo.get("Location"), "SingleLogoutService") if slo is not None else None,
        slo_response_url=_web_url(slo.get("ResponseLocation") or slo.get("Location"), "SingleLogoutService")
        if slo is not None
        else None,
        slo_post_url=_web_url(slo_post.get("Location"), "SingleLogoutService") if slo_post is not None else None,
        certs=tuple(certs),
        valid_until=until,
    )


class SamlClient:
    """The identity provider's metadata, kept for an hour. Tests pass `transport` (an `httpx.MockTransport`)."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport
        self._idp: IdpMetadata | None = None
        self._fetched = 0.0
        self._lock = asyncio.Lock()

    async def idp(self) -> IdpMetadata:
        async with self._lock:
            if self._idp is not None and self._idp.valid_until and self._idp.valid_until <= datetime.now(UTC):
                self._idp = None  # its signer's word has ended: not even while a newer one cannot be fetched
            if self._idp is not None and time.monotonic() - self._fetched < METADATA_TTL_S:
                return self._idp
            try:
                found = read_metadata(await self._load(), metadata_certs(self.settings))
            except Unavailable as exc:
                if self._idp is None:
                    raise
                log.warning("saml.metadata_stale", reason=exc.detail)  # keep the copy that worked; try again later
                self._fetched = time.monotonic() - METADATA_TTL_S + 60
                return self._idp
            self._idp, self._fetched = found, time.monotonic()
            return found

    async def _load(self) -> bytes:
        s = self.settings
        if s.saml_idp_metadata_file:
            try:
                return await asyncio.to_thread(Path(s.saml_idp_metadata_file).read_bytes)
            except OSError as exc:
                raise Unavailable(f"cannot read the identity provider's metadata file: {exc.strerror}") from None
        url = s.saml_idp_metadata_url or ""
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=self.transport, follow_redirects=False) as c:
                r = await c.get(url, headers={"Accept": "application/samlmetadata+xml, application/xml"})
                r.raise_for_status()
                return r.content
        except httpx.HTTPError as exc:
            raise Unavailable(f"cannot reach the identity provider's metadata: {type(exc).__name__}") from None


# --- this service provider --------------------------------------------------------------------------------------


def _base(settings: Settings) -> str:
    return (settings.public_url or next(iter(settings.cors_origins), "")).rstrip("/") + "/api/v1/auth/saml"


def metadata_url(settings: Settings) -> str:
    return _base(settings) + "/metadata"


def sp_entity_id(settings: Settings) -> str:
    return settings.saml_sp_entity_id or metadata_url(settings)


def acs_url(settings: Settings) -> str:
    return _base(settings) + "/acs"


def slo_url(settings: Settings) -> str:
    return _base(settings) + "/slo"


def _pem(value: str) -> bytes:
    if value.startswith("file:"):
        return Path(value.removeprefix("file:")).read_bytes()
    return value.replace("\\n", "\n").encode()


def sp_key(settings: Settings) -> rsa.RSAPrivateKey | None:
    """Our signing key (`saml_sp_key`), or None. Only RSA: the redirect binding signs with RSA-SHA256."""
    if not settings.saml_sp_key:
        return None
    key = serialization.load_pem_private_key(_pem(settings.saml_sp_key), password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("AGENTCANVAS_SAML_SP_KEY must be an RSA private key")
    return key


def sp_cert(settings: Settings) -> x509.Certificate | None:
    if not settings.saml_sp_cert:
        return None
    return x509.load_pem_x509_certificate(_pem(settings.saml_sp_cert))


def metadata_certs(settings: Settings) -> tuple[x509.Certificate, ...]:
    """The certificates one of which must sign the provider's metadata (`saml_idp_metadata_cert`); () = none asked."""
    if not settings.saml_idp_metadata_cert:
        return ()
    return tuple(x509.load_pem_x509_certificates(_pem(settings.saml_idp_metadata_cert)))


def check_settings(settings: Settings) -> None:
    """What `security/auth.check_auth_settings` refuses to start with in SAML mode (RuntimeError)."""
    s = settings
    if bool(s.saml_idp_metadata_url) == bool(s.saml_idp_metadata_file):
        raise RuntimeError(
            "AGENTCANVAS_AUTH_MODE=saml needs the identity provider's metadata: set AGENTCANVAS_SAML_IDP_METADATA_URL "
            "or AGENTCANVAS_SAML_IDP_METADATA_FILE (one of the two)"
        )
    if s.saml_idp_metadata_url and urlsplit(s.saml_idp_metadata_url).scheme != "https" and s.env not in ("dev", "test"):
        raise RuntimeError(
            "AGENTCANVAS_SAML_IDP_METADATA_URL must be https: the metadata holds the certificates that sign every "
            "sign-in"
        )
    try:
        metadata_certs(s)
    except (ValueError, OSError) as exc:
        raise RuntimeError(f"AGENTCANVAS_SAML_IDP_METADATA_CERT cannot be read: {exc}") from None
    if s.session_mode != "cookie":
        raise RuntimeError(
            "AGENTCANVAS_AUTH_MODE=saml keeps web sessions on the server: set AGENTCANVAS_SESSION_MODE=cookie"
        )
    if not (s.public_url or s.cors_origins):
        raise RuntimeError("AGENTCANVAS_AUTH_MODE=saml needs AGENTCANVAS_PUBLIC_URL: the provider posts back to it")
    if bool(s.saml_sp_key) != bool(s.saml_sp_cert):
        raise RuntimeError("AGENTCANVAS_SAML_SP_KEY and AGENTCANVAS_SAML_SP_CERT go together: set both or neither")
    try:
        key, cert = sp_key(s), sp_cert(s)
    except (ValueError, TypeError, OSError) as exc:
        raise RuntimeError(f"AGENTCANVAS_SAML_SP_KEY or AGENTCANVAS_SAML_SP_CERT cannot be read: {exc}") from None
    der = serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    if key and cert and cert.public_key().public_bytes(*der) != key.public_key().public_bytes(*der):
        raise RuntimeError("AGENTCANVAS_SAML_SP_CERT is not the certificate of AGENTCANVAS_SAML_SP_KEY")


def new_id() -> str:
    """A message ID (an XML NCName: it may not start with a digit)."""
    return "_" + secrets.token_hex(20)


def instant(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _el(parent: etree._Element | None, ns: str, tag: str, text: str | None = None, **attrs: str) -> etree._Element:
    nsmap = {"samlp": SAMLP, "saml": SAML} if ns in (SAMLP, SAML) else {"md": MD, "ds": DS}
    el = etree.Element(f"{{{ns}}}{tag}", nsmap=nsmap) if parent is None else etree.SubElement(parent, f"{{{ns}}}{tag}")
    for k, v in attrs.items():
        el.set(k, v)
    if text is not None:
        el.text = text
    return el


def _xml(el: etree._Element) -> bytes:
    return etree.tostring(el, xml_declaration=False, encoding="utf-8")


def authn_request(settings: Settings, idp: IdpMetadata, request_id: str, *, force: bool, acr: list[str]) -> bytes:
    """Our AuthnRequest: answer by HTTP-POST at our ACS address. `force` asks the person to sign in again there
    (ForceAuthn), `acr` for one of these authentication contexts (a stronger sign-in)."""
    req = _el(
        None, SAMLP, "AuthnRequest", ID=request_id, Version="2.0", IssueInstant=instant(), Destination=idp.sso_url,
        AssertionConsumerServiceURL=acs_url(settings), ProtocolBinding=BINDING_POST,
    )  # fmt: skip
    if force:
        req.set("ForceAuthn", "true")
    _el(req, SAML, "Issuer", sp_entity_id(settings))
    _el(req, SAMLP, "NameIDPolicy", AllowCreate="true")
    if acr:
        context = _el(req, SAMLP, "RequestedAuthnContext", Comparison="exact")
        for ref in acr:
            _el(context, SAML, "AuthnContextClassRef", ref)
    return _xml(req)


def logout_request(
    settings: Settings, idp: IdpMetadata, request_id: str, *, name_id: str, name_id_format: str | None,
    session_index: str | None,
) -> bytes:  # fmt: skip
    req = _el(None, SAMLP, "LogoutRequest", ID=request_id, Version="2.0", IssueInstant=instant(),
              Destination=idp.slo_url or "")  # fmt: skip
    _el(req, SAML, "Issuer", sp_entity_id(settings))
    nid = _el(req, SAML, "NameID", name_id)
    if name_id_format:
        nid.set("Format", name_id_format)
    if session_index:
        _el(req, SAMLP, "SessionIndex", session_index)
    return _xml(req)


def logout_response(settings: Settings, in_response_to: str, destination: str) -> bytes:
    res = _el(None, SAMLP, "LogoutResponse", ID=new_id(), Version="2.0", IssueInstant=instant(),
              Destination=destination, InResponseTo=in_response_to)  # fmt: skip
    _el(res, SAML, "Issuer", sp_entity_id(settings))
    status = _el(res, SAMLP, "Status")
    _el(status, SAMLP, "StatusCode", Value=SUCCESS)
    return _xml(res)


def redirect_url(settings: Settings, endpoint: str, param: str, xml: bytes, relay_state: str | None = None) -> str:
    """`endpoint` with a message on the HTTP-Redirect binding (DEFLATE, base64), signed when we have a key."""
    deflater = zlib.compressobj(9, zlib.DEFLATED, -15)
    value = base64.b64encode(deflater.compress(xml) + deflater.flush()).decode()
    query = f"{param}={quote(value, safe='')}"
    if relay_state:
        query += f"&RelayState={quote(relay_state, safe='')}"
    key = sp_key(settings)
    if key is not None:
        query += f"&SigAlg={quote(RSA_SHA256, safe='')}"
        signature = key.sign(query.encode(), padding.PKCS1v15(), hashes.SHA256())
        query += f"&Signature={quote(base64.b64encode(signature).decode(), safe='')}"
    return endpoint + ("&" if "?" in endpoint else "?") + query


def sp_metadata(settings: Settings) -> bytes:
    """Our metadata, for the identity provider: entity id, ACS (HTTP-POST), single logout, signing certificate."""
    cert = sp_cert(settings)
    entity = _el(None, MD, "EntityDescriptor", entityID=sp_entity_id(settings))
    sp = _el(entity, MD, "SPSSODescriptor", protocolSupportEnumeration=PROTOCOL, WantAssertionsSigned="true",
             AuthnRequestsSigned="true" if cert is not None else "false")  # fmt: skip
    if cert is not None:
        key = _el(sp, MD, "KeyDescriptor", use="signing")
        data = _el(_el(key, DS, "KeyInfo"), DS, "X509Data")
        _el(data, DS, "X509Certificate", base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode())
    for binding in (BINDING_REDIRECT, BINDING_POST):
        _el(sp, MD, "SingleLogoutService", Binding=binding, Location=slo_url(settings))
    for fmt in ("urn:oasis:names:tc:SAML:2.0:nameid-format:persistent", EMAIL_FORMAT):
        _el(sp, MD, "NameIDFormat", fmt)
    _el(sp, MD, "AssertionConsumerService", Binding=BINDING_POST, Location=acs_url(settings), index="0",
        isDefault="true")  # fmt: skip
    return etree.tostring(entity, xml_declaration=True, encoding="utf-8")


# --- signatures -------------------------------------------------------------------------------------------------


def _verified(root: etree._Element, certs: tuple[x509.Certificate, ...], location: str) -> etree._Element:
    """The element the signature at `location` covers, by one of `certs` (401 when none)."""
    config = SignatureConfiguration(location=location, expect_references=1)
    expired = False
    for cert in certs:
        try:
            signed = XMLVerifier().verify(root, x509_cert=cert, expect_config=config).signed_xml  # type: ignore[union-attr]
        except InvalidCertificate:  # given the certificate, signxml checks only its validity dates
            expired = True
            continue
        except (SignXMLException, ValueError, TypeError, KeyError, AttributeError, etree.LxmlError):
            continue  # whatever a hostile document makes the verifier trip over, it is not a good signature
        if signed is not None:
            return signed
    if expired:
        raise _refuse("the identity provider's signing certificate is out of its validity dates")
    raise _refuse("it is not signed by the identity provider (or the signature does not verify)")


def _has_signature(el: etree._Element) -> bool:
    return el.find("ds:Signature", NS) is not None


# --- the answer to a sign-in ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Assertion:
    """What a verified assertion says (only signed content)."""

    id: str
    issuer: str
    name_id: str
    name_id_format: str | None
    session_index: str | None
    acr: str | None
    attributes: dict[str, list[str]]
    in_response_to: str | None
    expires_at: datetime  # its latest time limit: the replay cache keeps it until then
    session_ends: datetime | None = None  # when the provider ends the session (SessionNotOnOrAfter, and the leeway)


def check_response(
    xml: bytes, idp: IdpMetadata, *, sp_entity_id: str, acs_url: str, request_id: str | None, allow_unsolicited: bool,
    leeway_s: int, now: datetime | None = None,
) -> Assertion:  # fmt: skip
    """The assertion of a Response posted to our ACS, after every check in this module's docstring (401 otherwise).
    `request_id`: the AuthnRequest this browser started (from its signed cookie), None when it started none."""
    now = now or datetime.now(UTC)
    skew = timedelta(seconds=leeway_s)
    root = parse_xml(xml)
    if root.tag != f"{{{SAMLP}}}Response":
        raise _refuse("the message is not a SAML Response")
    code = root.find("samlp:Status/samlp:StatusCode", NS)
    if code is None or code.get("Value") != SUCCESS:
        inner = root.find("samlp:Status/samlp:StatusCode/samlp:StatusCode", NS)
        said = next((c.get("Value") for c in (inner, code) if c is not None and c.get("Value")), "no status")
        raise _refuse(f"the identity provider did not sign you in ({said.rsplit(':', 1)[-1][:60]})")
    if root.findall("saml:EncryptedAssertion", NS):
        raise _refuse("encrypted assertions are not supported: turn assertion encryption off at the identity provider")

    # only what a signature covers is read from here on
    response_signed = _has_signature(root)
    if response_signed:
        response = _verified(root, idp.certs, "./")
        if response.tag != f"{{{SAMLP}}}Response":
            raise _refuse("the Response's signature covers something else")
        assertion = _only(response, "saml:Assertion", "assertions")
        assert assertion is not None
    else:
        response = root  # not signed: only its status (above), Destination and Issuer (checked, never trusted)
        if len(root.findall("saml:Assertion", NS)) != 1:
            raise _refuse(f"the message has {len(root.findall('saml:Assertion', NS))} assertions, not one")
        assertion = _verified(root, idp.certs, f"./{{{SAML}}}Assertion/")
        if assertion.tag != f"{{{SAML}}}Assertion":
            raise _refuse("the assertion's signature covers something else")

    destination = response.get("Destination")
    if destination is not None and destination != acs_url:
        raise _refuse("the Response is addressed to another service (Destination)")
    issuer = _text(response.find("saml:Issuer", NS))
    if issuer and issuer != idp.entity_id:
        raise _refuse("the Response was issued by another identity provider")
    if _text(_only(assertion, "saml:Issuer", "assertion issuers")) != idp.entity_id:
        raise _refuse("the assertion was issued by another identity provider")
    assertion_id = assertion.get("ID") or ""
    if not assertion_id or assertion.get("Version") != "2.0":
        raise _refuse("the assertion has no ID or is not SAML 2.0")

    subject = _only(assertion, "saml:Subject", "subjects")
    assert subject is not None
    if subject.find("saml:EncryptedID", NS) is not None:
        raise _refuse("encrypted NameIDs are not supported: turn NameID encryption off at the identity provider")
    name = _only(subject, "saml:NameID", "NameIDs")
    name_id, name_format = _text(name), (name.get("Format") if name is not None else None)
    if not name_id or len(name_id) > 512:
        raise _refuse("the NameID is empty or too long")
    if name_format == TRANSIENT:
        raise _refuse("the NameID is transient (new at every sign-in): use a persistent or email NameID")

    # the answer is to a sign-in this browser started, or (when allowed) one started at the provider
    signed_irt = response.get("InResponseTo") if response_signed else None
    confirmed: datetime | None = None
    why = "it has no bearer subject confirmation"
    for sc in subject.findall("saml:SubjectConfirmation", NS):
        data = sc.find("saml:SubjectConfirmationData", NS)
        if sc.get("Method") != BEARER or data is None:
            continue
        until, since = _time(data.get("NotOnOrAfter")), _time(data.get("NotBefore"))
        irt = data.get("InResponseTo") or signed_irt
        if data.get("Recipient") != acs_url:
            why = "it is addressed to another service (Recipient)"
        elif until is None or now >= until + skew:
            why = "it has expired (subject confirmation)"
        elif since is not None and now + skew < since:
            why = "it is not valid yet (subject confirmation)"
        elif request_id is not None and irt is not None and irt != request_id:
            why = "it answers another sign-in (InResponseTo)"
        elif request_id is None and irt is not None:
            why = "it answers a sign-in that was not started in this browser (start again)"
        elif irt is None and not allow_unsolicited:
            why = "sign-ins started at the identity provider are off here: start at the web app"
        else:
            confirmed, signed_irt = until, irt
            break
    if confirmed is None:
        raise _refuse(why)

    conditions = _only(assertion, "saml:Conditions", "conditions")
    assert conditions is not None
    since, until = _time(conditions.get("NotBefore")), _time(conditions.get("NotOnOrAfter"))
    if since is not None and now + skew < since:
        raise _refuse("it is not valid yet")
    if until is not None and now >= until + skew:
        raise _refuse("it has expired")
    restrictions = conditions.findall("saml:AudienceRestriction", NS)
    if not restrictions:
        raise _refuse("it names no audience")
    for restriction in restrictions:  # every restriction must admit us
        if sp_entity_id not in {_text(a) for a in restriction.findall("saml:Audience", NS)}:
            raise _refuse("it is meant for another service (Audience)")

    statements = assertion.findall("saml:AuthnStatement", NS)
    if not statements:
        raise _refuse("it has no authentication statement")
    authn = statements[0]
    ends = min((t for t in (_time(a.get("SessionNotOnOrAfter")) for a in statements) if t is not None), default=None)
    if ends is not None and now >= ends + skew:
        raise _refuse("the session at the identity provider has ended (SessionNotOnOrAfter)")
    acr = _text(authn.find("saml:AuthnContext/saml:AuthnContextClassRef", NS)) or None
    return Assertion(
        id=assertion_id, issuer=idp.entity_id, name_id=name_id, name_id_format=name_format,
        session_index=(authn.get("SessionIndex") or None), acr=acr, attributes=_attributes(assertion),
        in_response_to=signed_irt, expires_at=max(t for t in (confirmed, until) if t is not None) + skew,
        session_ends=ends + skew if ends is not None else None,
    )  # fmt: skip


def _attributes(assertion: etree._Element) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for attr in assertion.findall("saml:AttributeStatement/saml:Attribute", NS):
        name = (attr.get("Name") or "").strip()
        if not name or len(name) > 256 or (name not in out and len(out) >= MAX_ATTRIBUTES):
            continue
        values = out.setdefault(name, [])
        for v in attr.findall("saml:AttributeValue", NS):
            text = "".join(v.itertext()).strip()
            if text and len(text) <= MAX_VALUE and len(values) < MAX_VALUES:
                values.append(text)
    return out


def _first(attrs: dict[str, list[str]], names: tuple[str, ...]) -> str | None:
    return next((attrs[n][0] for n in names if attrs.get(n)), None)


def claims_of(settings: Settings, a: Assertion) -> dict[str, Any]:
    """The sign-in's claims, as an OIDC sign-in's would be (they are kept with the session): `sub` the NameID,
    `email`, `name`, `groups` (from `saml_groups_attr`), `acr` the AuthnContextClassRef, `amr` (Entra ID and ADFS),
    `sid` the SessionIndex, and every attribute under its own name (for an organisation's group claim)."""
    attrs = a.attributes
    if settings.saml_email_attr:
        email = (attrs.get(settings.saml_email_attr) or [None])[0]
    else:
        email = _first(attrs, EMAIL_ATTRS)
    if not email and a.name_id_format == EMAIL_FORMAT:
        email = a.name_id
    if email and ("@" not in email or len(email) > 320 or any(c.isspace() for c in email)):
        email = None
    name = _first(attrs, NAME_ATTRS)
    if not name:
        parts = [p for p in (_first(attrs, GIVEN_ATTRS), _first(attrs, SURNAME_ATTRS)) if p]
        name = " ".join(parts) or None
    methods = attrs.get(AMR_ATTR, [])
    amr = [m.rsplit("/", 1)[-1] for m in methods]
    if any(m.endswith("multipleauthn") for m in methods):
        amr.append("mfa")
    claims: dict[str, Any] = {k: v for k, v in attrs.items() if k not in RESERVED}
    claims.update({
        "saml": True, "sub": a.name_id, "iss": a.issuer, "name_id_format": a.name_id_format, "email": email or "",
        "email_verified": bool(email), "name": name, "groups": attrs.get(settings.saml_groups_attr, []),
        "acr": a.acr, "amr": amr, "sid": a.session_index,
    })  # fmt: skip
    return claims


def identity(claims: dict[str, Any]) -> Identity:
    """Who a SAML sign-in's claims (`claims_of`) say the person is: keyed by their NameID (`saml:<NameID>`)."""
    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise Unauthorized("the SAML sign-in has no NameID")
    email = str(claims.get("email") or "")
    verified = bool(email) and claims.get("email_verified") is True
    return Identity(sub, email, claims.get("name") or None, verified, claims=claims, kind="saml")


def replay_key(issuer: str, assertion_id: str) -> str:
    return hashlib.sha256(f"{issuer}\0{assertion_id}".encode()).hexdigest()


# --- single logout ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LogoutRequest:
    id: str
    name_id: str
    session_indexes: tuple[str, ...]


def _logout_fields(
    root: etree._Element, idp: IdpMetadata, *, destination: str, leeway_s: int, now: datetime
) -> LogoutRequest:
    if root.tag != f"{{{SAMLP}}}LogoutRequest":
        raise _refuse("the message is not a LogoutRequest")
    if _text(root.find("saml:Issuer", NS)) != idp.entity_id:
        raise _refuse("the logout request was issued by another identity provider")
    if root.get("Destination") not in (None, destination):
        raise _refuse("the logout request is addressed to another service")
    skew = timedelta(seconds=leeway_s)
    issued, until = _time(root.get("IssueInstant")), _time(root.get("NotOnOrAfter"))
    if issued is None or issued > now + skew or issued + LOGOUT_MAX_AGE + skew < now:
        raise _refuse("the logout request is too old, or from the future")
    if until is not None and now >= until + skew:
        raise _refuse("the logout request has expired")
    if root.find("saml:EncryptedID", NS) is not None:
        raise _refuse("encrypted NameIDs are not supported")
    name_id = _text(_only(root, "saml:NameID", "NameIDs"))
    if not name_id or not root.get("ID"):
        raise _refuse("the logout request has no NameID or ID")
    indexes = tuple(_text(i) for i in root.findall("samlp:SessionIndex", NS) if _text(i))
    return LogoutRequest(id=root.get("ID") or "", name_id=name_id, session_indexes=indexes)


def check_logout_post(
    xml: bytes, idp: IdpMetadata, *, destination: str, leeway_s: int, now: datetime | None = None
) -> LogoutRequest:
    """A LogoutRequest on the HTTP-POST binding: signed as a whole (enveloped signature), read from the signed copy."""
    root = parse_xml(xml)
    if not _has_signature(root):
        raise _refuse("the logout request is not signed")
    signed = _verified(root, idp.certs, "./")
    return _logout_fields(signed, idp, destination=destination, leeway_s=leeway_s, now=now or datetime.now(UTC))


def _raw_query(query: str) -> dict[str, str]:
    """The query's parameters still URL-encoded: the redirect binding signs them as sent."""
    out: dict[str, str] = {}
    for part in query.split("&"):
        name, _, value = part.partition("=")
        if name in out:
            raise _refuse(f"the message repeats {name}")
        out[name] = value
    return out


def check_logout_redirect(
    query: str, idp: IdpMetadata, *, destination: str, leeway_s: int, now: datetime | None = None
) -> LogoutRequest:
    """A LogoutRequest on the HTTP-Redirect binding: its query string signed with one of the provider's RSA keys."""
    raw = _raw_query(query)
    if "SAMLRequest" not in raw or "Signature" not in raw or "SigAlg" not in raw:
        raise _refuse("the logout request is not signed")
    alg = unquote(raw["SigAlg"])
    if alg not in SIG_ALGS:
        raise _refuse("the logout request is signed with an algorithm this server does not accept")
    signed = "&".join(f"{k}={raw[k]}" for k in ("SAMLRequest", "RelayState", "SigAlg") if k in raw).encode()
    try:
        signature = base64.b64decode(unquote(raw["Signature"]), validate=True)
    except (binascii.Error, ValueError):
        raise _refuse("the logout request's signature is not base64") from None
    for cert in idp.certs:
        key = cert.public_key()
        if not isinstance(key, rsa.RSAPublicKey):
            continue
        try:
            key.verify(signature, signed, padding.PKCS1v15(), SIG_ALGS[alg]())
        except CryptoInvalidSignature:
            continue
        root = parse_xml(decode_redirect(unquote(raw["SAMLRequest"])))
        return _logout_fields(root, idp, destination=destination, leeway_s=leeway_s, now=now or datetime.now(UTC))
    raise _refuse("the logout request is not signed by the identity provider")
