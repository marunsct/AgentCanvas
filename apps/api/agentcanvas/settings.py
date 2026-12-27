"""Process configuration from environment variables / `.env` (build-guide/05 §2)."""

from __future__ import annotations

import difflib
import re
from collections.abc import Mapping
from functools import cache
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_prefix="AGENTCANVAS_")

    env: Literal["dev", "test", "staging", "prod"] = "dev"  # staging and prod refuse development defaults
    # enterprise = the server refuses to start unless its security settings are strict, and lists every one that is not
    # (production, sign-in with a second factor and cookie sessions that end, sensitive reads audited, an audit
    # destination outside the database, run content encrypted under a master key, conversations kept 180 days at most
    # (a high-risk system's 183), Postgres with a role held by row-level security, workspace code in a sandbox, public
    # addresses only, https). Settings left unset take the strict value where one needs nothing from outside
    # (docs/user-guide/security.md, "The enterprise profile"). Empty: no profile
    profile: Literal["", "enterprise"] = ""
    # hosted = a multi-tenant service: blocks that reach the server or private networks are refused
    edition: Literal["dev", "hosted"] = "dev"
    # where Settings > About's "Get a licence" link goes: the page of whoever sells this server's licences (editions,
    # prices, support, evaluation help); empty: the user guide's Editions page
    licence_contact_url: str = ""
    # SQLAlchemy URL of the control DB. postgresql://… (production) or sqlite+aiosqlite:///… (local edition).
    database_url: str = Field(default="sqlite+aiosqlite:///./agentcanvas.db", validation_alias="DATABASE_URL")
    # a read-only copy of the database (a streaming replica's Postgres URL) for reads that may lag a little behind:
    # the run and conversation lists, the run search, the spending report and the operator's usage. "" (default) =
    # the database itself. Writes and everything else always use DATABASE_URL. While it does not answer, those reads go
    # to the database
    database_read_url: str = ""
    # LangGraph checkpointer/store location; defaults to the control DB ("memory" = ephemeral, tests only)
    persistence_url: str | None = None
    auto_migrate: bool = True  # run Alembic `upgrade head` at startup; off: refuse a database not at head
    seed_dev_data: bool = True  # create the default organisation/project/user when missing
    secret_key: str = "dev-only-change-me"  # signs sessions and links; staging and prod refuse the default
    # master key that wraps each organisation's data key (see agentcanvas/security/kms.py): "" derives it from
    # secret_key (development), or file:<path>, aws:<key ARN>, gcp:<key name>; previous keys still unwrap
    kms_key: str = ""
    kms_previous_keys: list[str] = []  # earlier master keys, still used to unwrap data keys after a rotation
    # seconds an unwrapped organisation data key is kept in memory: a revoked key stops working within this time
    kms_cache_s: int = Field(default=300, ge=5, le=86400)
    # the kinds of key an organisation admin may name as their own (BYOK, Settings > Organisation > Security):
    # any of aws, gcp, azure, vault, reached with this server's credentials; [] turns it off
    kms_org_keys: list[Literal["aws", "gcp", "azure", "vault"]] = ["aws", "gcp", "azure", "vault"]
    # run content (inputs, answers, events, recordings, approvals' questions, conversation transcripts, checkpoints)
    # encrypted with each organisation's data key before it is stored (SEC-8); an organisation may turn it on for
    # itself when this is off. Existing rows stay readable; `python -m agentcanvas.security.run_content seal`
    # encrypts them
    encrypt_run_content: bool = False
    # a release of a system marked high risk is refused while its AI-system record is incomplete (no evaluation
    # evidence, no approval step, no owner, whom it affects...); an organisation may turn it on when this is off
    complete_high_risk_records: bool = False
    # the secret-manager references a project secret may name instead of a value (vault://, azurekv://, awssm://,
    # gcpsm://), read with this server's credentials: a JSON list of prefixes such as
    # ["vault://secret/agentcanvas/{org}/"], where {org} is the organisation's id; empty = references are off
    secret_refs: list[str] = []
    # seconds a value read from a secret manager is kept in memory before it is read again (a rotated value is used
    # from then on)
    secret_ref_ttl_s: int = Field(default=300, ge=10, le=86400)
    # Authentication. dev = every request is the seeded development admin (refused in staging/prod);
    # oidc = bearer JWTs from the identity provider, checked against its JWKS.
    # matura = bearer JWTs from Matura (oidc_issuer = its realm, oidc_audience = this app's client id): the token
    # names the organisation (`tid`) and its permissions (`perms`); members and roles are managed in Matura.
    # saml = SAML 2.0 sign-in to the web app (the saml_* settings below; needs session_mode cookie); scripts and CI use
    # API tokens, as no identity provider token reaches the API
    auth_mode: Literal["dev", "oidc", "matura", "saml"] = "dev"
    oidc_issuer: str | None = None  # e.g. https://login.example.com/realms/acme (the token's `iss`)
    oidc_audience: str | None = None  # the token's `aud` the API accepts
    oidc_client_id: str | None = None  # public SPA client id, handed to the web app by /v1/auth/config
    oidc_jwks_url: str | None = None  # None = from the issuer's discovery document
    oidc_scopes: str = "openid profile email offline_access"  # offline_access: silent refresh (matura: left out)
    oidc_email_claim: str = "email"  # the token claim that holds the person's email
    # treat the email claim as verified when the provider sends no `email_verified` (e.g. a corporate IdP that
    # owns the domain); leave off for providers where users choose their own email
    oidc_trust_email: bool = False
    oidc_jwks_cache_s: int = 3600  # how long the provider's signing keys are kept before they are fetched again
    oidc_leeway_s: int = 30  # clock skew tolerated on exp/nbf/iat
    # a workload's identity token (GitHub Actions, GitLab, Kubernetes) is traded for a service account's token once, so
    # one found later in a log is worth nothing. false lets it be traded again until it ends, for jobs that send the
    # same one several times (an older command line); the enterprise profile refuses that
    workload_tokens_once: bool = True
    # what every sign-in must show about how the person signed in: an `acr` (authentication level, as the identity
    # provider names it, e.g. Keycloak's "2") on this list, or an `amr` (methods, e.g. "mfa", "hwk") on that one. Empty
    # (default): no requirement. A sign-in without it is asked to sign in again at the provider, with these acr_values
    oidc_required_acr: list[str] = []
    oidc_required_amr: list[str] = []
    # your own statement that the identity provider (OpenID Connect or SAML) asks for a second factor at every sign-in
    # to this server, for one that enforces it without saying so in `acr` or `amr`. AgentCanvas cannot check it: the
    # doctor and Settings > Server show it as your statement. Prefer the two lists above where the provider says it
    identity_provider_mfa: bool = False
    # what counts as multi-factor for an organisation that requires it (Settings > Organisation > Security): an `acr`
    # on the first list or an `amr` on the second. Entra ID, Okta and Auth0 put "mfa" in `amr`; Keycloak needs an
    # acr level configured (and listed here)
    oidc_mfa_acr: list[str] = []
    oidc_mfa_amr: list[str] = ["mfa"]
    # how the web app stays signed in (auth_mode oidc; saml needs cookie). token: the browser holds the identity
    # provider's tokens and sends them as bearer tokens (as before). cookie: the API signs people in itself, as a
    # confidential client (code flow with PKCE and oidc_client_secret), and keeps a server-side session behind an
    # HttpOnly cookie: no token in the browser, sign-out everywhere and an admin's sign-out end it at once, and the
    # timeouts below apply
    session_mode: Literal["token", "cookie"] = "token"
    oidc_client_secret: str | None = None  # session_mode cookie: the client secret of oidc_client_id at the provider
    # session_mode cookie: a session nobody used for this many minutes ends (0: never); an organisation may set less
    session_idle_minutes: int = Field(default=480, ge=0, le=525_600)
    # session_mode cookie: every session ends this many hours after sign-in (0: never); an organisation may set less
    session_max_hours: int = Field(default=24, ge=0, le=8_760)
    # SAML 2.0 (auth_mode = saml). The identity provider's metadata: an https address, fetched again after an hour
    # (the copy fetched last stays in use while it cannot be reached), or a file. One of the two
    saml_idp_metadata_url: str | None = None
    saml_idp_metadata_file: str | None = None
    # optional: the certificate (PEM, or file:<path>; several during a rollover) the metadata document must be signed
    # with. Set, an unsigned document, one signed otherwise or one past its validUntil is refused
    saml_idp_metadata_cert: str | None = None
    # this service's entity id at the identity provider; default <public URL>/api/v1/auth/saml/metadata
    saml_sp_entity_id: str | None = None
    # the attribute that holds the person's email; default: email, mail or the Entra ID / ADFS claim, then a NameID
    # in the emailAddress format. The provider is the directory you chose, so the email counts as verified
    saml_email_attr: str | None = None
    # the attribute whose values are the person's groups: organisations map them to roles under the claim "groups"
    saml_groups_attr: str = "groups"
    # accept sign-ins started at the identity provider (its app tile) as well as those started here. Off: such an
    # answer cannot be tied to this browser, so a stranger could sign someone in to the stranger's own account
    saml_allow_idp_initiated: bool = False
    # optional: a private key (PEM, or file:<path>) that signs our sign-in and sign-out requests, and its certificate,
    # published in our metadata. Some providers (Okta's single logout) need signed requests
    saml_sp_key: str | None = None
    saml_sp_cert: str | None = None
    saml_leeway_s: int = Field(default=60, ge=0, le=600)  # clock skew tolerated on the assertion's time limits
    # Matura (auth_mode = matura). The API URL, app slug and client secret read the change feed; the webhook
    # secret checks POST /v1/matura/events; the portal is where admins manage members and roles.
    matura_url: str | None = None  # e.g. https://matura.example.com
    matura_app: str = "agentcanvas"
    matura_client_secret: str | None = None
    matura_webhook_secret: str | None = None
    matura_portal_url: str | None = None  # overrides the portal's address; default <matura_public_url>/portal/
    matura_public_url: str | None = None  # where people reach Matura (its MATURA_PUBLIC_URL), for portal links
    # where security-relevant audit entries are POSTed, signed with the webhook secret (placeholder until
    # Matura has an audit ingest API); unset = kept in AgentCanvas's own audit log only
    matura_audit_url: str | None = None
    # security-relevant audit entries, also POSTed here as signed CloudEvents (any sign-in mode); each one is also
    # always logged as `audit.event`. The secret signs them (AgentCanvas-Signature) and is needed with the URL.
    audit_sink_url: str | None = None
    audit_sink_secret: str | None = None
    # security-relevant audit entries, also sent to Splunk's HTTP Event Collector: the full URL (e.g.
    # https://splunk.example.com:8088/services/collector/event) and an HEC token, needed with the URL
    audit_splunk_hec_url: str | None = None
    audit_splunk_hec_token: str | None = None
    # security-relevant audit entries, also sent to a syslog receiver (RFC 5424 over TCP, octet-counted): tls://host:port
    # (e.g. tls://siem.example.com:6514) or tcp://host:port, which staging and prod accept only to this host itself
    # (a local relay). The message is CEF (ArcSight, QRadar, most SIEMs) or the entry as JSON; a CA file for a receiver
    # whose certificate a private CA signed; the syslog facility (13 = log audit)
    audit_syslog_address: str | None = None
    audit_syslog_format: Literal["cef", "json"] = "cef"
    audit_syslog_ca_file: str | None = None
    audit_syslog_facility: int = Field(default=13, ge=0, le=23)
    # security-relevant audit entries, also sent to Microsoft Sentinel (Azure Monitor's Logs Ingestion API): the data
    # collection endpoint (https://<name>.<region>.ingest.monitor.azure.com), the data collection rule's immutable id
    # (dcr-...) and its stream. Signs in with AZURE_TENANT_ID, AZURE_CLIENT_ID and AZURE_CLIENT_SECRET (or
    # AZURE_FEDERATED_TOKEN_FILE, or a managed identity), as Azure Key Vault keys do
    audit_sentinel_endpoint: str | None = None
    audit_sentinel_dcr_id: str | None = None
    audit_sentinel_stream: str = "Custom-AgentCanvasAudit_CL"
    # security-relevant audit entries, also sent to Datadog Logs: an API key, and the Datadog site (datadoghq.com,
    # datadoghq.eu, us3.datadoghq.com, us5.datadoghq.com, ap1.datadoghq.com, ddog-gov.com)
    audit_datadog_api_key: str | None = None
    audit_datadog_site: str = "datadoghq.com"
    # security-relevant audit entries, also written to a bucket of Amazon's object storage or one that speaks its
    # protocol (one JSON-lines file per organisation and batch), reached with the AGENTCANVAS_BLOB_S3_* address and
    # credentials; a folder in it; days each file is locked (Object Lock, compliance mode: the bucket must have
    # Object Lock on; 0 = not locked)
    audit_s3_bucket: str | None = None
    audit_s3_prefix: str = "audit"
    audit_s3_retention_days: int = Field(default=0, ge=0)
    # tamper-evident checkpoints of each organisation's audit hash chain: every hour, the chain's last entry and the
    # number of entries, signed, written to such a bucket with Object Lock on (reached with the
    # AGENTCANVAS_BLOB_S3_* address and credentials), where nobody can change or delete them until their retention
    # ends. Unset = none.
    # python -m agentcanvas.audit verify --checkpoints compares the database with them
    audit_checkpoint_s3_bucket: str | None = None
    audit_checkpoint_s3_prefix: str = "audit-checkpoints"
    # checkpoints: compliance (nobody can shorten the lock, the bucket's root account neither), governance (accounts
    # allowed to bypass governance retention can), or bucket (send no lock: the bucket's default retention applies)
    audit_checkpoint_s3_lock_mode: Literal["compliance", "governance", "bucket"] = "compliance"
    audit_checkpoint_s3_retention_days: int = Field(default=400, ge=1)  # how long each checkpoint is locked
    audit_checkpoint_interval_s: float = Field(default=3600.0, ge=60)  # seconds between an organisation's checkpoints
    # checkpoints: the key their HMAC (SHA-256) is made with (32 characters or more; needed with the bucket), and
    # optionally an Ed25519 private key (PEM, or the 32-byte seed in base64) that also signs them, so whoever holds
    # only its public key (AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_PUBLIC_KEY, PEM or base64) can check them
    audit_checkpoint_hmac_key: str | None = None
    audit_checkpoint_ed25519_key: str | None = None
    audit_checkpoint_ed25519_public_key: str | None = None
    # forward every audit entry (every change anyone makes), not only the security-relevant ones
    audit_forward_all: bool = False
    # a delivery that keeps failing is retried with a growing delay (up to an hour) this many times, about 15 hours
    # in all with the default, then kept as undelivered (dead) for an operator to retry
    audit_forward_max_attempts: int = Field(default=24, ge=1)
    audit_forward_interval_s: float = Field(default=2.0, gt=0)  # how often each server looks for entries to deliver
    # which reads go to the audit log: off, sensitive (run details and traces, conversation state, file downloads,
    # exports, the audit log, tokens, keys and secret names) or all; a person's repeats within a minute count once.
    # The least for every organisation: an organisation may record more, not less
    audit_reads: Literal["off", "sensitive", "all"] = "off"
    # whether a trigger may run a workflow's draft rather than what an environment serves (services/draft_triggers.py):
    # unless_rules (a new one may, unless the project has release rules), no_new, or never (those that do are stopped
    # too). The least for every organisation: one may be stricter, not looser
    draft_triggers: Literal["unless_rules", "no_new", "never"] = "unless_rules"
    matura_sync_interval_s: int = 3600  # how often the change feed is read (webhooks bring changes in between)
    # emails that become admins of the default organisation on first sign-in (bootstraps an empty install)
    bootstrap_admin_emails: list[str] = []
    # the operators of this service (OPS-7a): people whose verified email is listed here may use /v1/operator (every
    # organisation's usage, quotas, suspension, support access) when signed in, never with an API token. Empty: nobody
    operator_emails: list[str] = []
    allow_local_mcp: bool = False  # app connectors that start a local process (stdio MCP servers); local edition
    # the public MCP registry builders browse for remote app connectors (Palette > Browse registry), or a private
    # copy of it with the same API; empty switches the browser off. The server fetches it, never the browser
    mcp_registry_url: str = "https://registry.modelcontextprotocol.io"
    # who may use the registry browser: open = every remote server it lists (each says whether the organisation's
    # approved connectors allow it), approved = only those the approved connectors allow, off = nobody. An
    # organisation may narrow it for itself, never widen it
    mcp_registry: Literal["off", "approved", "open"] = "open"
    # a public gallery of packs (a static agentcanvas.gallery index file, docs/developer/gallery-format.md) shown
    # beside the organisation's own gallery in Workflows > New workflow > Gallery, in place of the packs that come with
    # the server; empty: those.
    # The server fetches the index and its packs (each checked against the index's SHA-256), never the browser
    gallery_index_url: str = ""
    workspaces_dir: str = "./workspaces"  # one git repository per project
    # where workspaces live between servers (agentcanvas/workspace/remote.py): volume = the folder above, which every
    # replica must share (a ReadWriteMany volume, as before); object = every change is also kept as a git bundle in
    # the blob store (AGENTCANVAS_BLOB_STORE fs or s3) and each server's own folder is only a copy, brought up to date
    # before it is read, so no shared volume is needed
    workspace_storage: Literal["volume", "object"] = "volume"
    # a version's runs load the workspace files it was made with, from read-only copies this server takes from the
    # workspace's git history (agentcanvas/workspace/versions.py). Empty: a folder of its own in the temporary folder.
    # Copies only: each replica may have its own, and none belongs in a backup
    version_code_dir: str = ""
    # the most these copies take on this server's disk: past it, those used longest ago go, never one a run uses
    version_code_max_mb: int = Field(default=512, ge=16, le=1_048_576)
    # the size limit of that folder's volume, where the disk does not show it (a Kubernetes emptyDir with a sizeLimit,
    # whose pod is stopped when it is passed; the Helm chart sets it). A version that would pass it is refused.
    # 0: what the disk has
    version_code_volume_mb: int = Field(default=0, ge=0, le=1_048_576)
    # how workspace code runs: in the API process (dev), a child process, a Docker container or a LangSmith
    # Sandbox (credentials from LANGSMITH_API_KEY)
    script_execution: Literal["inprocess", "subprocess", "docker", "langsmith", "remote"] = "inprocess"
    # staging and prod refuse to run workspace code as the API's own user (inprocess, subprocess) unless this says so:
    # for a server only trusted people edit
    allow_unisolated_scripts: bool = False
    sandbox_url: str | None = (
        None  # "remote": the sandbox service (`agentcanvas.sandbox.service`), e.g. http://sandbox:8090
    )
    sandbox_token: str | None = None  # the bearer token the service expects
    sandbox_image: str = "python:3.12-slim"  # "docker": the image workspace code runs in
    # "docker": the container runtime each sandbox container runs with, e.g. runsc (gVisor) or kata, which the Docker
    # daemon must know (its "runtimes"); empty: the daemon's default (runc)
    sandbox_docker_runtime: str = ""
    # "docker": the seccomp profile of each sandbox container: empty for Docker's default, "agentcanvas" for the one
    # AgentCanvas ships (Docker's, less ptrace, other processes' memory, io_uring and new namespaces), or a file's path
    sandbox_docker_seccomp: str = ""
    # local (stdio) app connectors run in the sandbox instead of on the API server: a sandbox of their own for each
    # run (or conversation), with the project's sandbox.json egress list and limits. Needs script execution docker
    # or remote, and AGENTCANVAS_ALLOW_LOCAL_MCP; the hosted edition allows only the gallery's connectors marked to
    # run in the sandbox
    sandbox_mcp: bool = False
    # "docker": the image connectors run in (unset: AGENTCANVAS_SANDBOX_IMAGE); it needs Python 3 and the programs
    # the connectors start, such as the API image built with WITH_BROWSER=true
    sandbox_mcp_image: str | None = None
    sandbox_mcp_url: str | None = None  # "remote": a sandbox service for connectors (unset: AGENTCANVAS_SANDBOX_URL)
    sandbox_mcp_sessions: int = Field(default=8, ge=1, le=1000)  # connector sandboxes one API server runs at once
    # "docker": the image JavaScript code steps run in, which needs Node.js 22.13 or later (unset:
    # AGENTCANVAS_SANDBOX_IMAGE), e.g. node:22-slim or the API image built with WITH_MASTRA=true
    sandbox_js_image: str | None = None
    # Python packages a project lists in requirements.txt, installed into the sandbox (script execution docker or
    # remote): off = not installed (requirements.txt only goes into exports), allowlist = only packages on the
    # organisation's list (Settings > Policies), any = every package. Each line pins one version (name==1.2.3,
    # optionally with --hash=sha256:...); only wheels from AGENTCANVAS_SANDBOX_PACKAGE_INDEX, no dependencies
    # resolved: list every package the code needs
    sandbox_dependencies: Literal["off", "allowlist", "any"] = "off"
    # where packages come from: a PEP 503 simple index or mirror over https (https://pypi.org/simple, or your own),
    # or file:///path for a folder of wheels the sandbox can read. Installs reach it through the egress proxy, and
    # no other host
    sandbox_package_index: str = ""
    # hosts the index sends downloads to besides its own, e.g. files.pythonhosted.org for PyPI
    sandbox_package_hosts: list[str] = []
    sandbox_deps_max_mb: int = Field(default=200, ge=1, le=4096)  # the most one project's packages may take, installed
    # every line of requirements.txt must carry its --hash=sha256:... (uv pip compile --generate-hashes writes them)
    sandbox_deps_require_hashes: bool = False
    # sandbox.json egress allow-lists (docker, remote): sandboxed code reaches the network only through this proxy
    # (`agentcanvas.sandbox.egress`), which admits the hosts of the call's signed list. "remote": its address as the
    # sandbox sees it (e.g. egress:3128); "docker": unset starts and uses the `agentcanvas-egress` container
    egress_proxy: str | None = None
    # "remote": hand the sandbox the proxy's IPv4 address instead of its name, so the sandbox needs no DNS (Kubernetes:
    # a Service's ClusterIP is the same from every pod; not in compose, where the API sees the proxy on another network)
    egress_proxy_resolve: bool = False
    egress_secret: str | None = None  # signs each call's list; shared with the proxy (docker: derived when unset)
    # the proxy reaches private addresses (10.x, 172.16.x, the database, 127.x) only when the operator says so: a
    # project's sandbox.json cannot open them. Link-local and cloud metadata addresses are never reached.
    egress_allow_private: bool = False
    langsmith_snapshot: str | None = None  # snapshot name/id to boot from; None = LangSmith's default snapshot
    langsmith_sandbox_endpoint: str | None = None  # None = the SDK default (LANGSMITH_ENDPOINT)
    langsmith_idle_s: int = 600  # idle sandboxes stop after this (a multiple of 60)
    # the most steps a run may take on this server. The lower of this and the workflow's own recursion limit (50 unless
    # changed) applies, in every framework, to drafts and published versions; a run this one stops says so. An exported
    # workflow carries its own limit, not this one
    recursion_limit: int = Field(default=10_000, ge=1)
    # the Copilot's engine: our own tool loop, or LangChain's Deep Agents harness (the loop stays the default until Deep
    # Agents has passed the same suite and the real-model evaluation)
    copilot_engine: Literal["loop", "deepagents"] = "loop"
    cors_origins: list[str] = ["http://localhost:5173"]  # browser origins allowed to call the API
    # where people reach the web app, e.g. https://canvas.example.com: OAuth sign-ins to app connectors return to
    # <public_url>/oauth/callback and (https only) authorization servers fetch our client metadata document from
    # <public_url>/api/v1/oauth/client-metadata.json. Unset: the first CORS origin (the development server).
    public_url: str | None = None
    # business connectors (Slack, GitHub...: Settings > Connectors). False hides the catalogue and refuses every
    # connector call on this server; each organisation's admin still switches on each connector it uses
    connectors_enabled: bool = True
    connector_http_timeout_s: float = Field(default=20, gt=0, le=300)  # one request to a connector's provider
    # false: business connectors reach public addresses only: every request of one, its sign-in's token calls, and the
    # OpenAPI document an organisation makes its own connector from. Set it on a server with several organisations: an
    # organisation's admin chooses the address of its own connectors. Link-local and cloud metadata addresses never;
    # the hosted edition is always public only
    connector_allow_private: bool = True
    # app triggers (a new e-mail, row, issue or deal in a connected app): how often each is polled, in seconds (at least
    # 30: one replica polls it each round); 0 = app triggers are not polled
    app_trigger_interval_s: float = Field(default=60, ge=0)
    # the most new items one poll of an app trigger starts runs for; the rest are started in the polls after
    app_trigger_max_items: int = Field(default=25, ge=1, le=500)
    # networks whose requests get 403: the one the API shares with the sandbox service (compose: sandbox-control), so
    # workspace code there cannot call the API from inside
    refuse_clients: list[str] = []
    # an emergency switch: true ignores every organisation's IP allow-list, for an admin locked out by their own (say,
    # their address changed). Switch it off again once the list is fixed.
    ignore_org_networks: bool = False
    log_json: bool = False  # one JSON object per log line (for a log collector) instead of readable text
    log_level: Literal["debug", "info", "warning", "error"] = "info"  # the API's own log lines below it are left out
    metrics_enabled: bool = True  # Prometheus at GET /metrics
    # conversations (threads, their checkpoints and runs) are deleted this many days after their last activity
    # unless the organisation sets its own; 0 keeps them forever
    retention_days: int = 90
    # enterprise profile: an organisation that chose, before the profile was switched on, to keep conversations longer
    # than AGENTCANVAS_RETENTION_DAYS keeps its own number until you set this to true. From then on the server's number
    # is the most, and that organisation's older conversations are deleted for good. python -m agentcanvas.doctor names
    # the organisations. No effect without the profile
    retention_shorten_confirmed: bool = False
    audit_retention_days: int = 400  # audit-log rows older than this are deleted; 0 keeps them forever
    memory_retention_days: int = 0  # long-term memories not updated for this long are deleted; 0 (default): kept
    # a finished run's events and recording (what the Run panel replays: every step, model reply and tool output) move
    # from the database to the blob store (AGENTCANVAS_BLOB_STORE fs or s3) this many days after it ended, one gzipped
    # file per run, encrypted as the run's content is (services/run_archive.py); opening the run reads them back. 0
    # (default) keeps them in the database
    run_archive_days: int = Field(default=0, ge=0)
    # a conversation inactive for this many days, with no run going or waiting for a person, keeps only its latest
    # checkpoint (LangGraph): it continues where it was, but its earlier states (the state history, replaying from a
    # step) are gone. 0 (default) keeps every checkpoint
    checkpoint_prune_days: int = Field(default=0, ge=0)
    # an event handler's dedup values (`@on(dedup_key=...)`) are kept this many days: the same value delivered again
    # later runs the handler again. Never longer than the organisation's conversation retention; 0 = only that
    event_dedup_days: int = Field(default=30, ge=0)
    # a decision nobody gave for this many days expires: its run is cancelled and the conversation then follows the
    # conversation retention like any other, unless its step escalates it to a role (then it waits as long again).
    # 0 = approvals wait forever (and keep their conversations forever)
    approval_expiry_days: int = Field(default=90, ge=0)
    # the language of the web app, public pages (share links, forms, run summaries, approval links) and the
    # notifications sent (approval requests, results and failure alerts) when a person chose none: en, de, or auto =
    # the reader's browser language when the app has it (else English). An organisation may choose its own
    default_locale: Literal["en", "de", "auto"] = "en"
    # an organisation an admin deletes is suspended at once and deleted for good this many days later; until then an
    # admin can take the deletion back
    org_deletion_grace_days: int = Field(default=7, ge=1, le=365)
    # how often each server looks for organisations due for deletion and exports to build (a server also starts an
    # export it was asked for at once)
    offboarding_interval_s: float = Field(default=60, gt=0)
    # an organisation export is kept this many hours after it is built, then deleted; it can be downloaded once
    org_export_keep_hours: int = Field(default=24, ge=1, le=720)
    # long-term memory's semantic index: "builtin" or "<provider>:<model>"; empty (default): by words.
    # One size of vector per server (the pgvector column), so one model for every project; a model other than the
    # built-in or a well-known hosted one needs its size in `memory_embedding_dims` (0: measured at startup)
    memory_embedding: str = ""
    memory_embedding_dims: int = 0
    memory_embedding_base_url: str = ""  # a local server's address (LM Studio, Ollama) for `memory_embedding`
    # whether an organisation's groups-to-roles table may add people who are not its members; unset: only
    # when the server has one organisation, so one tenant's admin cannot enrol every person of another
    sso_groups_add_members: bool | None = None
    # OCR for scanned PDFs and pictures added to a knowledge base: "auto" (default) uses Tesseract when it is installed
    # (the Docker image has it), "off" never runs it. Languages are Tesseract codes joined by "+", e.g. "eng+deu".
    ocr: str = "auto"
    ocr_languages: str = "eng"
    ocr_max_pages: int = 100  # pages OCR reads in one file; the rest are left out and the title says so
    ocr_page_timeout_s: int = 60
    # knowledge sources (Google Drive folders, storage buckets): how often the server looks for sources due for a sync,
    # and the largest file a sync fetches (a larger one is listed as failed; 20 MB is what a knowledge base reads)
    knowledge_sync_interval_s: float = Field(default=300, ge=10, le=86400)
    knowledge_sync_max_mb: float = Field(default=20, gt=0, le=20)
    # control-database connections per API process (Postgres): pool_size kept open, up to max_overflow more
    db_pool_size: int = 10
    db_max_overflow: int = 20
    # requests per minute to the public API, counted across instances; 0 = no limit. Per deployment
    # (its API key) and per webhook trigger, and per project over all its deployments and webhooks together.
    # `rate_limit_by_environment` overrides the per-deployment limit for a deployment environment, e.g. {"dev": 30}.
    rate_limit_per_deployment: int = 120
    rate_limit_per_webhook: int = 120
    rate_limit_per_project: int = 600
    rate_limit_by_environment: dict[str, int] = {}
    # share links: requests per minute from one client address to one link, on top of the deployment's and
    # project's limits, so one anonymous visitor cannot use up a deployment's whole budget. The other pages that need
    # no sign-in (a run's summary, an approval link, how a sent form is going) take as many each; reads that start
    # nothing (opening a chat page, a deployment's MCP and A2A cards) ten times as many
    rate_limit_per_share_client: int = 30
    # form triggers: answers a minute from one client address to one form, on top of the form's own limit (the
    # webhook one) and the project's, so one visitor cannot fill a form in a loop
    rate_limit_per_form_client: int = 10
    # requests per minute one API token (a person's act_… or a service account's acs_…) may send to the signed-in
    # API, counted across instances; past it 429 with Retry-After, and every answer carries RateLimit-* headers.
    # 0 (the default) = no limit
    api_token_rate_per_minute: int = Field(default=0, ge=0)
    # runs in flight at once in one organisation, across every server; past it a run waits in the organisation's
    # queue (highest priority, then oldest, first). 50 by default, so one organisation cannot pile runs onto the API
    # servers' event loops; raise it with more replicas. 0 = no limit. An organisation may set a lower one.
    max_concurrent_runs: int = Field(default=50, ge=0)
    # spending caps for each organisation, in USD per UTC day and per calendar month (UTC): what all its runs (drafts,
    # debug runs, experiments, deployments, triggers), the Copilot and AI judges spent on models with a price. At a
    # cap, new runs are refused (429) and runs in flight stop. 0 = no cap. An organisation may set a lower one, and
    # one per project.
    max_cost_usd_day: float = Field(default=0, ge=0)
    max_cost_usd_month: float = Field(default=0, ge=0)
    # the share of a spending cap, in percent, at which a cost alert is raised (reaching the cap always raises one).
    # An organisation may choose its own.
    cost_warn_percent: int = Field(default=80, ge=1, le=100)
    # the longest an API token may live, in days; 0 = no limit (a token may also never expire). An organisation may set
    # a shorter one.
    max_token_days: int = Field(default=0, ge=0, le=3650)
    # a reminder to rotate a project secret, an API token or a deployment key this many days after it was set or made
    # (Settings > Secrets, the weekly run digest, Settings > Organisation > Security); 0 = no reminders. A secret may
    # have its own period. An organisation may choose its own.
    rotation_reminder_days: int = Field(default=0, ge=0, le=3650)
    # false: nobody may approve or answer an Inbox item raised by a run they started (four-eyes approvals). An
    # organisation may switch it off for itself, never on when the server has it off.
    approve_own_runs: bool = True
    # false: nobody makes a link to a run's summary page that opens without a sign-in, and those made before stop
    # opening (links for the organisation's own members stay). An organisation may switch it off for itself, never on
    # when the server has it off.
    public_run_summaries: bool = True
    # what the Approve and Deny links in approval messages do, where an organisation switched them on: decide (one
    # e-mailed to a person decides as them without a sign-in: whoever holds the message can press it), open (every link
    # opens the item in the Inbox, where the person signs in) or off (messages carry none). Links already sent follow
    # it too. The least for every organisation: one may be stricter, not looser. The enterprise profile refuses decide
    # and takes open when this is unset
    approval_links: Literal["decide", "open", "off"] = "decide"
    # the mail server approval notifications are sent through: its host (none: e-mail is not offered), port, how the
    # connection is secured ("starttls", port 587; "tls", port 465; "none", only for a relay on a private network) and
    # its sign-in. An organisation's admin switches e-mail on under Settings > Organisation > Notifications
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None  # the sender, e.g. "AgentCanvas <approvals@example.com>"; required with a host
    # how often each server looks for approvals to announce and for notifications to send or retry (seconds)
    notify_interval_s: float = Field(default=15, gt=0)
    # an approval or question still waiting this many hours before it expires or escalates is announced once more,
    # on the same channels; 0 = no reminders. An item that waits less than twice this in all gets none (its first
    # message is recent)
    approval_reminder_hours: int = Field(default=24, ge=0, le=24 * 365)
    # notification webhooks (Slack, an organisation's own) may reach private addresses, e.g. an internal relay;
    # link-local and cloud metadata addresses never
    notify_allow_private: bool = False
    # flow steps that act (Send email, HTTP request; docs/user-guide/actions.md): the most actions one run may make, so
    # a loop that acts on every item stops there instead of sending thousands; 0 = no limit. An organisation may set a
    # lower one
    max_actions_per_run: int = Field(default=50, ge=0, le=1_000_000)
    # the e-mail domains a Send email step may send to, a JSON list such as ["example.com"] (which takes its
    # subdomains too); empty = any. An organisation may narrow it to some of these
    action_email_domains: list[str] = []
    # how long a run may wait in that queue before it gives up with an error (seconds); 0 = as long as it takes
    max_queue_wait_s: float = Field(default=3600, ge=0)
    # the longest a run may take, in seconds from when it took its slot, when its workflow's budget sets no time limit
    # of its own: past it the run stops with error code run_timeout, so a model server or tool that never answers
    # cannot hold a run (and its slot) for ever. 0 = no limit. An organisation may set a lower one.
    max_run_seconds: float = Field(default=21600, ge=0)
    # how long a stopped run's framework gets to wind down (its async generator closed) before the run is saved
    # anyway, in seconds; the framework's work may then go on in the background until it gives up
    run_close_timeout_s: float = Field(default=30, gt=0)
    retention_interval_s: int = 3600  # how often the retention job looks for expired conversations
    # how often each server looks for projects whose weekly run digest (last week's failures, spend and latency, on
    # the Runs page) is due, in seconds; 0 = no digests are made
    digest_interval_s: float = Field(default=3600, ge=0)
    # a cron occurrence no scheduler ticked in (a restart, an outage) fires once when ticking resumes, if it is no
    # older than this; 0 = only the minute a scheduler ticks in
    cron_catchup_s: int = Field(default=3600, ge=0)
    # Git round trip with a GitHub App instead of a token (Export > Connect to Git, auth "app"): the App's id (or client
    # id) and its private key (the PEM, with \n for line breaks, or file:<path>), and where the App is registered
    # ("" = github.com, else the GitHub Enterprise Server's address, e.g. https://github.example.com). Every
    # organisation on the server may use the App's installations unless github_app_orgs lists the organisation ids
    # that may; the hosted edition never offers it
    github_app_id: str = ""
    github_app_private_key: str | None = None
    github_app_host: str = ""
    github_app_orgs: list[str] = []
    # e-mail triggers that read a mailbox (IMAP): how often each mailbox is read, in seconds (at least 60: one replica
    # reads it each round); 0 = mailboxes are not read
    mail_poll_s: float = Field(default=60, ge=0)
    # the largest e-mail an e-mail trigger reads from a mailbox, in MB (at most 50); a larger one is skipped and the
    # trigger says so
    mail_max_mb: float = Field(default=10, gt=0, le=50)
    # the most e-mails read from one mailbox each round; the rest are read in the rounds after
    mail_per_poll: int = Field(default=20, ge=1, le=500)
    # the largest file a person may attach to a run (Run tab, share links, inline in API calls), in MB; at most 20,
    # the largest request body the web server accepts (infra/nginx.conf)
    max_upload_mb: float = Field(default=10, gt=0, le=20)
    max_project_files_mb: float = Field(default=1024, ge=0)  # all of a project's attached files; 0 = no limit
    # where attached files and organisation export archives are kept (agentcanvas/storage/blob.py): db = in the
    # database (as before), fs = files under AGENTCANVAS_BLOB_FS_DIR, s3 = a bucket of Amazon's object storage or
    # one that speaks its protocol (MinIO, Ceph, Google Cloud Storage with HMAC keys). Bytes kept before a change stay
    # readable where they are; move them with python -m agentcanvas.storage.migrate
    blob_store: Literal["db", "fs", "s3"] = "db"
    blob_fs_dir: str = "./blobs"  # fs: the folder (every replica must see the same one)
    # s3: the store's address (e.g. https://s3.eu-west-1.amazonaws.com, http://minio:9000), bucket, region, and a
    # folder inside the bucket ("" = its root)
    blob_s3_endpoint: str | None = None
    blob_s3_bucket: str | None = None
    blob_s3_region: str = "us-east-1"
    blob_s3_prefix: str = ""
    # s3: an access key; unset = AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY, or a web identity (AWS_ROLE_ARN and
    # AWS_WEB_IDENTITY_TOKEN_FILE, as EKS sets them for a service account)
    blob_s3_access_key_id: str | None = None
    blob_s3_secret_access_key: str | None = None
    # s3: address the bucket as <bucket>.<endpoint host> instead of <endpoint>/<bucket> (AWS buckets with dots in
    # their names need path style; MinIO and Ceph usually want path style too)
    blob_s3_virtual_hosted: bool = False
    # where python -m agentcanvas.ops.backup puts backups and python -m agentcanvas.ops.restore reads them
    # (docs/user-guide/disaster-recovery.md): fs = files in AGENTCANVAS_BACKUP_DIR (a volume of its own), s3 = a bucket
    # reached with the AGENTCANVAS_BLOB_S3_* address and credentials: AGENTCANVAS_BACKUP_S3_BUCKET ("" = the blob
    # store's bucket) under AGENTCANVAS_BACKUP_S3_PREFIX. A bucket of its own, replicated to another region, is safer
    backup_target: Literal["fs", "s3"] = "fs"
    backup_dir: str = "./backups"
    backup_s3_bucket: str = ""
    backup_s3_prefix: str = "backups"
    # the newest backups kept of each label (the nightly ones have none); older ones are deleted after each backup
    backup_keep: int = Field(default=7, ge=1)
    # safe redeploys: from SIGTERM, how long running runs get to finish before they are handed over (keep
    # 5 + max(30, it) + 25 below the pod's terminationGracePeriodSeconds), and how often instances look for runs
    # to continue
    drain_grace_s: float = 20.0
    handover_interval_s: float = 10.0
    # a running run whose instance has not refreshed it for this long lost its instance and is handed over
    orphan_after_s: float = 60.0
    # what this server does with runs (docs/user-guide/operations.md, "A separate worker tier"): all = answers requests
    # and runs runs (as before); api = answers requests, and the runs it starts are run by a worker (their start is
    # checked here: policies, holds, guards, caps); worker = runs the runs API servers hand it, and the schedules,
    # timers, experiments and hand-overs. With SQLite there is one server, so it is always all
    role: Literal["all", "api", "worker"] = "all"
    # the most runs this server runs at once, across every organisation; past it a run waits for one of its runs to
    # end, a worker takes no more runs, and a run that waits here longer than a few rounds of
    # AGENTCANVAS_DISPATCH_POLL_S moves to a server with room. 0 = no limit
    max_runs_per_server: int = Field(default=0, ge=0)
    # how often a worker looks for runs to take when no notice reached it (Postgres LISTEN/NOTIFY wakes it at once;
    # a connection pooler in transaction mode drops those notices), in seconds
    dispatch_poll_s: float = Field(default=2.0, gt=0)
    # the most rows one bulk run of an app may have (a CSV file or Excel sheet uploaded on the app's page,
    # HELP-7); a longer file is refused, so split it
    batch_max_rows: int = Field(default=1000, ge=1, le=100_000)
    # the most rows of one bulk run that run at once; a person may choose fewer. The organisation's limit on runs at
    # once still holds for all of them together
    batch_concurrency: int = Field(default=4, ge=1, le=50)
    # how often a server looks for bulk runs' rows to start, in seconds, besides each time one of its rows ends
    batch_poll_s: float = Field(default=2.0, gt=0)
    # where a run's events are kept for streaming (docs/user-guide/operations.md, "Streaming a run from any server"):
    # local = in the memory of the server that runs it, as before (a request for its events on another server gets a
    # 404 that names its conversation); shared = also in the database for a moment, written in small batches as they
    # happen, so any server streams any run live (several replicas behind a load balancer). Servers whose
    # AGENTCANVAS_ROLE is api or worker always share
    run_events: Literal["local", "shared"] = "local"
    # how long a run's shared events are kept after it ended, in seconds (its own row keeps what lasts)
    run_events_keep_s: float = Field(default=600.0, ge=0)

    @model_validator(mode="after")
    def _strict_defaults(self) -> Self:
        """In the enterprise profile, a setting nobody set takes its strict value. One that was set is left as it is:
        the server refuses to start with a weaker one (security/profile.py)."""
        if self.profile == "enterprise":
            from agentcanvas.security.profile import STRICT_DEFAULTS

            for name, value in STRICT_DEFAULTS.items():
                if name not in self.model_fields_set:
                    object.__setattr__(self, name, value)  # it stays "not set" for whoever asks `model_fields_set`
        return self

    @property
    def run_role(self) -> Literal["all", "api", "worker"]:
        """The role this server takes: `role`, except with SQLite (one server, nothing to hand runs to)."""
        return "all" if self.database_url.startswith("sqlite") else self.role

    @property
    def shares_run_events(self) -> bool:
        """This server writes its runs' events to the shared stream (runtime/event_stream.py)."""
        return self.run_events == "shared" or self.run_role != "all"

    @property
    def runs_javascript(self) -> bool:
        """JavaScript code steps run here: only in a sandbox container (docker, or the sandbox service)."""
        return self.script_execution in ("docker", "remote")

    @property
    def isolates_workspace_code(self) -> bool:
        """Workspace code runs outside the API process (a sandbox), so blocks that would import it into the API are
        refused (E041). Staging and prod count as isolating unless the operator trusts every builder (S-8)."""
        if self.script_execution != "inprocess":
            return True
        return self.env in ("staging", "prod") and not self.allow_unisolated_scripts

    @field_validator("sandbox_package_index")
    @classmethod
    def _index(cls, value: str) -> str:
        if value:
            from agentcanvas.sandbox.deps import check_index

            check_index(value)  # a typo stops the start, not every run
        return value

    @field_validator("refuse_clients")
    @classmethod
    def _networks(cls, value: list[str]) -> list[str]:
        import ipaddress

        for network in value:
            ipaddress.ip_network(network, strict=False)  # a typo stops the start, not a request
        return value


# AGENTCANVAS_* variables read where they are used, not through Settings (docs/user-guide/server-settings.md lists
# where; tests/test_settings_checks.py keeps this in step with the code), and a framework's own Python
DIRECT_ENV = frozenset({
    "AGENTCANVAS_ADAPTERS", "AGENTCANVAS_DOCS_DIR", "AGENTCANVAS_GIT_SHA", "AGENTCANVAS_IN_DOCKER",
    "AGENTCANVAS_KNOWLEDGE_DIR", "AGENTCANVAS_LOCAL_MODELS_HOST", "AGENTCANVAS_MASTRA_DIR", "AGENTCANVAS_MODEL_PRICES",
    "AGENTCANVAS_NODE", "AGENTCANVAS_PERSISTENCE_POOL_SIZE", "AGENTCANVAS_SANDBOX_CONCURRENCY",
    "AGENTCANVAS_SANDBOX_METRICS_PORT", "AGENTCANVAS_SANDBOX_SWEEP",
})  # fmt: skip
_FRAMEWORK_PYTHON = re.compile(r"AGENTCANVAS_[A-Z0-9_]+_PYTHON")  # designs.framework_python: AGENTCANVAS_<ID>_PYTHON


def known_env() -> set[str]:
    """Every AGENTCANVAS_* variable something reads (the settings' own names, upper case)."""
    return {f"AGENTCANVAS_{name.upper()}" for name in Settings.model_fields} | DIRECT_ENV


def unknown_env(environ: Mapping[str, str]) -> list[tuple[str, str | None]]:
    """AGENTCANVAS_* variables nothing reads, each with the known name it is closest to (a misspelling), if any.
    Settings ignores names it does not know, so a typo would otherwise leave the default in place without a word."""
    known = known_env()
    out = []
    for name in sorted(environ):
        upper = name.upper()  # pydantic-settings reads names in any case
        if not upper.startswith("AGENTCANVAS_") or upper in known or _FRAMEWORK_PYTHON.fullmatch(upper):
            continue
        close = difflib.get_close_matches(upper, known, n=1, cutoff=0.75)
        out.append((name, close[0] if close else None))
    return out


def setting_warnings(settings: Settings, environ: Mapping[str, str]) -> list[tuple[str, str]]:
    """(log event, what to do) for settings that are accepted but cannot work as meant. The API logs them when it
    starts; `python -m agentcanvas.doctor` shows them too."""
    out = []
    for name, close in unknown_env(environ):
        hint = f"did you mean {close}?" if close else "no setting has this name"
        out.append(("settings.unknown", f"{name} is not read by anything: {hint}"))
    if bool(settings.github_app_id) != bool(settings.github_app_private_key):
        hint = ("AGENTCANVAS_GITHUB_APP_ID and AGENTCANVAS_GITHUB_APP_PRIVATE_KEY go together: the GitHub App is not "
                "offered until both are set")  # fmt: skip
        out.append(("settings.github_app_incomplete", hint))
    if settings.smtp_host and not settings.smtp_from:
        hint = "AGENTCANVAS_SMTP_HOST is set but AGENTCANVAS_SMTP_FROM is not: e-mail is not offered until it is"
        out.append(("settings.smtp_without_sender", hint))
    if settings.sandbox_dependencies != "off":
        if settings.script_execution not in ("docker", "remote"):
            hint = (f"AGENTCANVAS_SANDBOX_DEPENDENCIES={settings.sandbox_dependencies} installs packages only with "
                    f"script execution docker or remote, not '{settings.script_execution}': code of projects that "
                    "list packages is refused")  # fmt: skip
            out.append(("settings.dependencies_not_installed", hint))
        elif not settings.sandbox_package_index:
            hint = (
                "AGENTCANVAS_SANDBOX_DEPENDENCIES is on but AGENTCANVAS_SANDBOX_PACKAGE_INDEX is not set: code of "
                "projects that list packages is refused until it names the index or mirror to install from"
            )
            out.append(("settings.dependencies_without_index", hint))
    if settings.run_archive_days and settings.blob_store == "db":
        hint = ("AGENTCANVAS_RUN_ARCHIVE_DAYS is set but AGENTCANVAS_BLOB_STORE is db: runs stay in the database until "
                "a blob store (fs or s3) is set")  # fmt: skip
        out.append(("settings.run_archive_without_store", hint))
    if settings.checkpoint_prune_days and not settings.database_url.startswith("postgres"):
        hint = ("AGENTCANVAS_CHECKPOINT_PRUNE_DAYS is set but the database is not Postgres: SQLite's checkpoint saver "
                "cannot prune, so every checkpoint stays")  # fmt: skip
        out.append(("settings.checkpoint_prune_needs_postgres", hint))
    return out


@cache
def get_settings() -> Settings:
    return Settings()
