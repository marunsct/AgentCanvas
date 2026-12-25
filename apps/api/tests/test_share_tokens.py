"""SEC-10: share links follow the hashed-token convention (security/token_hash.py): the database keeps the token's
SHA-256 and its encrypted form, never the token; links kept in clear before keep working and move on first use;
access logs, audit rows and traces never show a link's token."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path

from sqlalchemy import Text, select
from test_share import publish, say, share_on

from agentcanvas.db.models import Base, DeploymentShare
from agentcanvas.log import RedactPaths, redact_path
from agentcanvas.security.token_hash import hash_token, matches, new_token

ROOT = Path(__file__).resolve().parents[3]


async def test_the_database_keeps_a_links_hash_and_its_encrypted_form_never_the_token(app, api_client):
    _, dep, _ = await publish(api_client)
    share = await share_on(api_client, dep)
    token = share["token"]
    async with app.state.db.sessionmaker() as s:
        row = await s.get(DeploymentShare, dep)
    assert row is not None and row.legacy_token is None
    assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert row.token_enc is not None and row.token_enc.startswith(b"g1:") and token.encode() not in row.token_enc
    # builders can still copy it again, the same each time
    again = (await api_client.get(f"/v1/deployments/{dep}/share")).json()
    assert again["token"] == token and again["path"] == f"/s/{token}"
    live = (await api_client.get("/v1/projects/prj_default/live")).json()
    assert [d["share_path"] for w in live for d in w["deployments"] if d["id"] == dep] == [f"/s/{token}"]
    assert (await say(api_client, token, "Ada")).status_code == 200
    assert (await api_client.get(f"/v1/share/{token}x")).status_code == 404


async def test_a_link_kept_in_clear_before_keeps_working_and_moves_on_first_use(app, api_client):
    """What the migration leaves: the token in clear (`token`) and its hash filled in."""
    from agentcanvas.security.kms import Keyring
    from agentcanvas.services.share import migrate_tokens

    _, dep, _ = await publish(api_client)
    await share_on(api_client, dep)
    old = "sh_" + "o" * 32
    async with app.state.db.sessionmaker() as s:
        row = await s.get(DeploymentShare, dep)
        assert row is not None
        row.legacy_token, row.token_hash, row.token_enc = old, hash_token(old), None
        await s.commit()
    assert (await api_client.get(f"/v1/share/{old}")).status_code == 200  # works at once
    assert (await say(api_client, old, "Ada")).status_code == 200
    live = (await api_client.get("/v1/projects/prj_default/live")).json()
    assert f"/s/{old}" in [d["share_path"] for w in live for d in w["deployments"]]

    async with app.state.db.sessionmaker() as s:
        assert await migrate_tokens(s, Keyring.from_settings(app.state.settings)) == 1  # the rewrap command
        assert await migrate_tokens(s, app.state.keyring) == 0
        row = await s.get(DeploymentShare, dep)
        assert row is not None and row.legacy_token is None and row.token_enc is not None
    assert (await api_client.get(f"/v1/deployments/{dep}/share")).json()["token"] == old  # the same link
    assert (await api_client.get(f"/v1/share/{old}")).status_code == 200


async def test_opening_the_settings_moves_a_link_kept_in_clear(app, api_client):
    _, dep, _ = await publish(api_client)
    await share_on(api_client, dep)
    old = "sh_" + "p" * 32
    async with app.state.db.sessionmaker() as s:
        row = await s.get(DeploymentShare, dep)
        assert row is not None
        row.legacy_token, row.token_hash, row.token_enc = old, hash_token(old), None
        await s.commit()
    assert (await api_client.get(f"/v1/deployments/{dep}/share")).json()["token"] == old
    async with app.state.db.sessionmaker() as s:
        row = await s.get(DeploymentShare, dep, populate_existing=True)
        assert row is not None and row.legacy_token is None and row.token_enc is not None


async def test_unpublishing_drops_the_link_and_the_next_save_makes_a_new_one(app, api_client):
    _, dep, _ = await publish(api_client)
    token = (await share_on(api_client, dep))["token"]
    assert (await api_client.delete(f"/v1/deployments/{dep}")).status_code == 204
    async with app.state.db.sessionmaker() as s:
        row = await s.get(DeploymentShare, dep)
        assert row is not None and row.token_hash is None and row.token_enc is None and not row.enabled
    assert (await api_client.get(f"/v1/deployments/{dep}/share")).json()["token"] is None
    assert (await api_client.get(f"/v1/share/{token}")).status_code == 404


def test_the_hashed_token_convention():
    token = new_token("sh_", 24)
    assert token.startswith("sh_") and len(token) > 30 and new_token("sh_") != token
    assert hash_token(token) == hashlib.sha256(token.encode()).hexdigest()
    assert matches(hash_token(token), token) and not matches(hash_token(token), token + "x")
    assert not matches(None, token) and not matches(hash_token(""), "")
    hash_token("\udcff")  # a hostile value hashes, it does not raise


def test_no_table_keeps_a_credential_token_in_clear():
    """Every column that holds a token someone presents to get in is a hash (or encrypted bytes): new tables follow
    the convention. `deployment_share.token` is the clear column from before, emptied as links are used."""
    allowed = {
        ("deployment_share", "token"),  # emptied on use and by `kms rewrap`; dropped in a later release
        ("github_sync", "token_secret"),  # the *name* of the project secret holding the token
        ("oauth_client", "token_endpoint"), ("oauth_connection", "token_endpoint"),  # addresses
    }  # fmt: skip
    clear = []
    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            name = col.name
            if not isinstance(col.type, Text) or (table.name, name) in allowed:
                continue
            if re.search(r"(^|_)(token|api_key|password|link)$", name) or name.endswith("_token"):
                clear.append(f"{table.name}.{name}")
    assert clear == []


def test_logs_audit_rows_and_traces_hide_share_and_export_links():
    assert redact_path("/v1/share/sh_secret/runs/stream") == "/v1/share/***/runs/stream"
    assert redact_path("GET /s/sh_secret HTTP/1.1") == "GET /s/*** HTTP/1.1"
    assert redact_path("https://app.example/s/sh_secret?x") == "https://app.example/s/***?x"
    assert redact_path("/v1/exports/acx_secret") == "/v1/exports/***"
    assert redact_path("/v1/deployments/dep_1/share/regenerate") == "/v1/deployments/dep_1/share/regenerate"
    assert redact_path("/v1/projects/s/x") == "/v1/projects/s/x"
    assert redact_path("/v1/run-summaries/rsum_secret") == "/v1/run-summaries/***"  # HELP-7: a run's summary
    assert redact_path("/v1/me/run-summaries/rsum_secret") == "/v1/me/run-summaries/***"
    assert redact_path("https://app.example/r/rsum_secret") == "https://app.example/r/***"
    args = ("1.2.3.4", "GET", "/v1/share/sh_x/frame")
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s"', args, None)
    RedactPaths().filter(record)
    assert "sh_x" not in record.getMessage()


async def test_the_audit_row_of_a_share_call_has_no_token(app, api_client):
    from agentcanvas.db.models import AuditLog

    _, dep, _ = await publish(api_client)
    token = (await share_on(api_client, dep))["token"]
    await say(api_client, token, "Ada")
    async with app.state.db.sessionmaker() as s:
        rows = list(await s.scalars(select(AuditLog)))
    assert rows and not any(token in str(r.detail) or token in (r.target or "") for r in rows)


def test_the_web_images_access_lines_hide_share_and_export_links():
    template = (ROOT / "infra" / "nginx.conf").read_text()
    block = re.search(r"map \$request \$logged_request \{(.*?)\n\}", template, re.S)
    assert block is not None
    patterns = [re.compile(m.replace("?<", "?P<")) for m in re.findall(r"^\s*~(\S+)\s", block.group(1), re.M)]

    def logged(line: str) -> str:
        for p in patterns:
            if (m := p.match(line)) is not None:
                head, tail = [g for g in m.groupdict().values()]
                return head + "***" + tail
        return line

    assert logged("GET /s/sh_secret HTTP/1.1") == "GET /s/*** HTTP/1.1"
    assert logged("POST /api/v1/share/sh_secret/runs/stream HTTP/1.1") == "POST /api/v1/share/***/runs/stream HTTP/1.1"
    assert logged("GET /api/v1/exports/acx_secret HTTP/1.1") == "GET /api/v1/exports/*** HTTP/1.1"
    assert logged("GET /api/v1/deployments/d/share HTTP/1.1") == "GET /api/v1/deployments/d/share HTTP/1.1"
    assert logged("GET /f/fm_secret HTTP/1.1") == "GET /f/*** HTTP/1.1"  # HELP-4: a form's link
    assert logged("POST /api/v1/forms/fm_secret HTTP/1.1") == "POST /api/v1/forms/*** HTTP/1.1"
    assert logged("GET /r/rsum_secret HTTP/1.1") == "GET /r/*** HTTP/1.1"  # HELP-7: a run's summary
    assert logged("GET /api/v1/run-summaries/rsum_secret HTTP/1.1") == "GET /api/v1/run-summaries/*** HTTP/1.1"
    assert logged("GET /api/v1/me/run-summaries/rsum_secret HTTP/1.1") == "GET /api/v1/me/run-summaries/*** HTTP/1.1"
    assert logged("GET /api/v1/runs/run_1/summary-links HTTP/1.1") == "GET /api/v1/runs/run_1/summary-links HTTP/1.1"
    ref = re.search(r"map \$http_referer \$logged_referer \{\s*~(\S+)\s", template)
    assert ref is not None and '"$logged_referer"' in template and '"$http_referer"' not in template
    m = re.compile(ref.group(1).replace("?<", "?P<")).match("https://app.example/s/sh_secret?embed=1")
    assert m and m["ref_head"] + "***" + m["ref_tail"] == "https://app.example/s/***?embed=1"
    m = re.compile(ref.group(1).replace("?<", "?P<")).match("https://app.example/f/fm_secret")
    assert m and m["ref_head"] + "***" + m["ref_tail"] == "https://app.example/f/***"
    m = re.compile(ref.group(1).replace("?<", "?P<")).match("https://app.example/r/rsum_secret")
    assert m and m["ref_head"] + "***" + m["ref_tail"] == "https://app.example/r/***"
