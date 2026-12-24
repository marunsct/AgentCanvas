"""A fake business provider for the connector tests: the OAuth endpoints a manifest names, and its API answering a
script of expected exchanges (tests/connectors/<id>.json), checked strictly.

A scripted request names its `method`, `url`, `query` and either its whole `json` body, its whole `form` (a
form-encoded body), or `json_subset` (these keys at least: for bodies holding a time or a built MIME message) or
`content_has` (strings a raw body contains: a multipart upload), and optionally `headers` it must carry. A scripted
response gives `status`, `headers` and `json`, or `text` (an exported document) with its content type in `headers`.

The token endpoint verifies the code, PKCE (when the manifest uses it), client id and secret (in the form or as HTTP
Basic, as the manifest says), the redirect address, and that no RFC 8707 `resource` parameter is sent; refresh tokens
rotate and work once. An API request must carry a token (or key) the provider issued, or it gets 401 without using up
the script; otherwise it must be the next scripted request (method, address, query, body) and gets its answer.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit

import httpx

from agentcanvas.connectors.manifest import Manifest, OAuth2, render_plain

CLIENT_ID, CLIENT_SECRET = "client-123", "s3cret-client"


class FakeProvider:
    def __init__(self, manifest: Manifest, params: dict[str, str] | None = None):
        self.m, self.params = manifest, params or {}
        self.codes: dict[str, dict[str, Any]] = {}
        self.access: set[str] = set()
        self.refresh: set[str] = set()
        # a key, or for HTTP Basic `user:password` (a Twilio API key's SID and secret)
        user = "SK" + secrets.token_hex(4) + ":" if manifest.auth.type == "basic" else ""
        self.keys: set[str] = {user + "key-" + secrets.token_hex(6)}
        self.script: list[dict[str, Any]] = []
        self.token_forms: list[dict[str, str]] = []
        self.revoked: list[str] = []
        self.requests: list[httpx.Request] = []
        self.expires_in: int | None = 3600
        self.refresh_error: str | None = None  # the token endpoint refuses refreshes with this error
        self.n = 0

    @property
    def key(self) -> str:
        return next(iter(self.keys))

    def _url(self, template: str | None) -> str | None:
        return render_plain(template, params=self.params) if template else None

    # --- the browser's side --------------------------------------------------------------------------------------

    def authorize(self, url: str, who: str = "alice") -> dict[str, str]:
        auth = self.m.auth
        assert isinstance(auth, OAuth2)
        parts = urlsplit(url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == self._url(auth.authorize_url), url
        q = dict(parse_qsl(parts.query))
        assert "resource" not in q, "a business connector sends no resource parameter"
        assert q["response_type"] == "code" and q["client_id"] == CLIENT_ID, q
        assert q["redirect_uri"].endswith("/oauth/callback"), q
        if auth.pkce:
            assert q["code_challenge_method"] == "S256", q
        else:
            assert "code_challenge" not in q, q
        if self.m.scopes():
            assert q["scope"] == auth.scope_separator.join(self.m.scopes()), q
        for k, v in auth.authorize_params.items():
            assert q[k] == render_plain(v, params=self.params), q
        code = "code_" + secrets.token_hex(8)
        self.codes[code] = {"challenge": q.get("code_challenge"), "redirect_uri": q["redirect_uri"], "who": who}
        return {"code": code, "state": q["state"]}

    def expire(self, token: str | None = None) -> None:
        """The provider forgets an access token (all of them by default)."""
        if token is None:
            self.access.clear()
        else:
            self.access.discard(token)

    def _issue(self) -> dict[str, Any]:
        self.n += 1
        at, rt = f"at_{self.n}_{secrets.token_hex(4)}", f"rt_{self.n}_{secrets.token_hex(4)}"
        self.access.add(at)
        self.refresh.add(rt)
        auth = self.m.auth
        assert isinstance(auth, OAuth2)
        out: dict[str, Any] = {"access_token": at, "token_type": auth.token_types[0], "refresh_token": rt}
        if self.m.error_ok_path:
            out[self.m.error_ok_path] = True
        if self.expires_in is not None:
            out["expires_in"] = self.expires_in
        return out

    # --- the server ----------------------------------------------------------------------------------------------

    def client(self, *_: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle), timeout=5)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        base = f"{request.url.scheme}://{request.url.host}{request.url.path}"
        auth = self.m.auth
        if isinstance(auth, OAuth2) and base == self._url(auth.token_url) and request.method == "POST":
            return self.token(request)
        if isinstance(auth, OAuth2) and base == self._url(auth.revoke_url) and request.method == "POST":
            self.revoked.append(dict(parse_qsl(request.content.decode()))["token"])
            return httpx.Response(200, json={"ok": True})
        if not self._authorised(request):
            return httpx.Response(401, json={"message": "Bad credentials"})
        assert self.script, f"an API request nobody expected: {request.method} {request.url}"
        want = self.script.pop(0)
        self.check(request, want["request"])
        r = want.get("response", {})
        if "text" in r:
            return httpx.Response(r.get("status", 200), text=r["text"], headers=r.get("headers") or {})
        return httpx.Response(r.get("status", 200), json=r.get("json"), headers=r.get("headers") or {})

    def _authorised(self, request: httpx.Request) -> bool:
        auth = self.m.auth
        header = request.headers.get("authorization", "")
        if auth.type == "oauth2":
            return header.startswith("Bearer ") and header.removeprefix("Bearer ") in self.access
        if auth.type == "basic":
            try:
                return base64.b64decode(header.removeprefix("Basic ")).decode() in self.keys
            except ValueError:
                return False
        if auth.query:
            return request.url.params.get(auth.query) in self.keys
        return request.headers.get(auth.header, "").removeprefix(auth.prefix) in self.keys

    @staticmethod
    def check(request: httpx.Request, want: dict[str, Any]) -> None:
        raw = f"{request.url.scheme}://{request.url.host}{request.url.raw_path.decode().split('?')[0]}"
        assert request.method == want.get("method", "GET"), (request.method, want)
        # as written in the script: percent-encoded where it shows %, else as people read it ("Open tickets")
        assert want["url"] in (raw, unquote(raw)), (raw, want["url"])
        query = {k: v for k, v in request.url.params.multi_items()}
        if "query" in want:
            assert query == {k: str(v) for k, v in want["query"].items()}, (query, want["query"])
        if "json" in want:
            assert json.loads(request.content or b"null") == want["json"], (request.content, want["json"])
        if "form" in want:  # a form-encoded body (Stripe's, Twilio's)
            got = dict(parse_qsl(request.content.decode(), keep_blank_values=True))
            assert got == {k: str(v) for k, v in want["form"].items()}, (got, want["form"])
        if "json_subset" in want:
            got = json.loads(request.content or b"null")
            assert _subset(want["json_subset"], got), (got, want["json_subset"])
        for text in want.get("content_has", []):
            assert text.encode() in request.content, (text, request.content[:500])
        for name, value in (want.get("headers") or {}).items():
            assert request.headers.get(name, "").startswith(value), (name, request.headers.get(name), value)

    def token(self, request: httpx.Request) -> httpx.Response:
        auth = self.m.auth
        assert isinstance(auth, OAuth2)
        f = dict(parse_qsl(request.content.decode()))
        self.token_forms.append(f)
        assert "resource" not in f, "a business connector sends no resource parameter"
        if auth.token_auth == "basic":
            pair = base64.b64decode(request.headers["authorization"].removeprefix("Basic ")).decode()
            assert pair == f"{CLIENT_ID}:{CLIENT_SECRET}" and "client_secret" not in f, (pair, f)
        else:
            assert f.get("client_id") == CLIENT_ID and f.get("client_secret") == CLIENT_SECRET, f
        if f.get("grant_type") == "authorization_code":
            c = self.codes.pop(f.get("code", ""), None)
            if c is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            if auth.pkce:
                verifier = f.get("code_verifier", "")
                digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
                if digest != c["challenge"]:
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": "PKCE"})
            else:
                assert "code_verifier" not in f, f
            if f.get("redirect_uri") != c["redirect_uri"]:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "redirect"})
            return httpx.Response(200, json=self._issue())
        if f.get("grant_type") == "refresh_token":
            if self.refresh_error:
                return httpx.Response(400, json={"error": self.refresh_error})
            if f.get("refresh_token") not in self.refresh:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.refresh.discard(f["refresh_token"])  # rotation: each works once
            return httpx.Response(200, json=self._issue())
        return httpx.Response(400, json={"error": "unsupported_grant_type"})


def _subset(want: Any, got: Any) -> bool:
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and _subset(v, got[k]) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and len(want) == len(got) and all(map(_subset, want, got))
    return want == got
