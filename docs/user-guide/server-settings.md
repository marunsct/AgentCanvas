# Server settings

Every setting of the AgentCanvas server, set as an environment variable (or in `apps/api/.env` when running from
source). Generated from the server's code by `apps/api/scripts/export_settings_reference.py`; do not edit by hand.
Settings › **Server** shows the effective values of the most important ones on a running server.

Lists are JSON (`["a", "b"]`), booleans `true` or `false`. Settings whose names end in `_S` are seconds.

| Variable | Default | What it does |
|---|---|---|
| `AGENTCANVAS_ENV` | `"dev"` | staging and prod refuse development defaults |
| `AGENTCANVAS_PROFILE` | `""` | enterprise = the server refuses to start unless its security settings are strict, and lists every one that is not (production, sign-in with a second factor and cookie sessions that end, sensitive reads audited, an audit destination outside the database, run content encrypted under a master key, conversations kept 180 days at most (a high-risk system's 183), Postgres with a role held by row-level security, workspace code in a sandbox, public addresses only, https). Settings left unset take the strict value where one needs nothing from outside (docs/user-guide/security.md, "The enterprise profile"). Empty: no profile |
| `AGENTCANVAS_EDITION` | `"dev"` | hosted = a multi-tenant service: blocks that reach the server or private networks are refused |
| `AGENTCANVAS_LICENCE_CONTACT_URL` | `""` | where Settings > About's "Get a licence" link goes: the page of whoever sells this server's licences (editions, prices, support, evaluation help); empty: the user guide's Editions page |
| `DATABASE_URL` | `"sqlite+aiosqlite:///./agentcanvas.db"` | SQLAlchemy URL of the control DB. postgresql://… (production) or sqlite+aiosqlite:///… (local edition). |
| `AGENTCANVAS_DATABASE_READ_URL` | `""` | a read-only copy of the database (a streaming replica's Postgres URL) for reads that may lag a little behind: the run and conversation lists, the run search, the spending report and the operator's usage. "" (default) = the database itself. Writes and everything else always use DATABASE_URL. While it does not answer, those reads go to the database |
| `AGENTCANVAS_PERSISTENCE_URL` |  | LangGraph checkpointer/store location; defaults to the control DB ("memory" = ephemeral, tests only) |
| `AGENTCANVAS_AUTO_MIGRATE` | `True` | run Alembic `upgrade head` at startup; off: refuse a database not at head |
| `AGENTCANVAS_SEED_DEV_DATA` | `True` | create the default organisation/project/user when missing |
| `AGENTCANVAS_SECRET_KEY` | `"dev-only-change-me" (change it)` | signs sessions and links; staging and prod refuse the default |
| `AGENTCANVAS_KMS_KEY` | `""` | master key that wraps each organisation's data key (see agentcanvas/security/kms.py): "" derives it from secret_key (development), or file:<path>, aws:<key ARN>, gcp:<key name>; previous keys still unwrap |
| `AGENTCANVAS_KMS_PREVIOUS_KEYS` | `[]` | earlier master keys, still used to unwrap data keys after a rotation |
| `AGENTCANVAS_KMS_CACHE_S` | `300` | seconds an unwrapped organisation data key is kept in memory: a revoked key stops working within this time |
| `AGENTCANVAS_KMS_ORG_KEYS` | `['aws', 'gcp', 'azure', 'vault']` | the kinds of key an organisation admin may name as their own (BYOK, Settings > Organisation > Security): any of aws, gcp, azure, vault, reached with this server's credentials; [] turns it off |
| `AGENTCANVAS_ENCRYPT_RUN_CONTENT` | `False` | run content (inputs, answers, events, recordings, approvals' questions, conversation transcripts, checkpoints) encrypted with each organisation's data key before it is stored (SEC-8); an organisation may turn it on for itself when this is off. Existing rows stay readable; `python -m agentcanvas.security.run_content seal` encrypts them |
| `AGENTCANVAS_COMPLETE_HIGH_RISK_RECORDS` | `False` | a release of a system marked high risk is refused while its AI-system record is incomplete (no evaluation evidence, no approval step, no owner, whom it affects...); an organisation may turn it on when this is off |
| `AGENTCANVAS_SECRET_REFS` | `[]` | the secret-manager references a project secret may name instead of a value (vault://, azurekv://, awssm://, gcpsm://), read with this server's credentials: a JSON list of prefixes such as ["vault://secret/agentcanvas/{org}/"], where {org} is the organisation's id; empty = references are off |
| `AGENTCANVAS_SECRET_REF_TTL_S` | `300` | seconds a value read from a secret manager is kept in memory before it is read again (a rotated value is used from then on) |
| `AGENTCANVAS_AUTH_MODE` | `"dev"` | Authentication. dev = every request is the seeded development admin (refused in staging/prod); oidc = bearer JWTs from the identity provider, checked against its JWKS. matura = bearer JWTs from Matura (oidc_issuer = its realm, oidc_audience = this app's client id): the token names the organisation (`tid`) and its permissions (`perms`); members and roles are managed in Matura. saml = SAML 2.0 sign-in to the web app (the saml_* settings below; needs session_mode cookie); scripts and CI use API tokens, as no identity provider token reaches the API |
| `AGENTCANVAS_OIDC_ISSUER` |  | e.g. https://login.example.com/realms/acme (the token's `iss`) |
| `AGENTCANVAS_OIDC_AUDIENCE` |  | the token's `aud` the API accepts |
| `AGENTCANVAS_OIDC_CLIENT_ID` |  | public SPA client id, handed to the web app by /v1/auth/config |
| `AGENTCANVAS_OIDC_JWKS_URL` |  | None = from the issuer's discovery document |
| `AGENTCANVAS_OIDC_SCOPES` | `"openid profile email offline_access"` | offline_access: silent refresh (matura: left out) |
| `AGENTCANVAS_OIDC_EMAIL_CLAIM` | `"email"` | the token claim that holds the person's email |
| `AGENTCANVAS_OIDC_TRUST_EMAIL` | `False` | treat the email claim as verified when the provider sends no `email_verified` (e.g. a corporate IdP that owns the domain); leave off for providers where users choose their own email |
| `AGENTCANVAS_OIDC_JWKS_CACHE_S` | `3600` | how long the provider's signing keys are kept before they are fetched again |
| `AGENTCANVAS_OIDC_LEEWAY_S` | `30` | clock skew tolerated on exp/nbf/iat |
| `AGENTCANVAS_WORKLOAD_TOKENS_ONCE` | `True` | a workload's identity token (GitHub Actions, GitLab, Kubernetes) is traded for a service account's token once, so one found later in a log is worth nothing. false lets it be traded again until it ends, for jobs that send the same one several times (an older command line); the enterprise profile refuses that |
| `AGENTCANVAS_OIDC_REQUIRED_ACR` | `[]` | what every sign-in must show about how the person signed in: an `acr` (authentication level, as the identity provider names it, e.g. Keycloak's "2") on this list, or an `amr` (methods, e.g. "mfa", "hwk") on that one. Empty (default): no requirement. A sign-in without it is asked to sign in again at the provider, with these acr_values |
| `AGENTCANVAS_OIDC_REQUIRED_AMR` | `[]` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_IDENTITY_PROVIDER_MFA` | `False` | your own statement that the identity provider (OpenID Connect or SAML) asks for a second factor at every sign-in to this server, for one that enforces it without saying so in `acr` or `amr`. AgentCanvas cannot check it: the doctor and Settings > Server show it as your statement. Prefer the two lists above where the provider says it |
| `AGENTCANVAS_OIDC_MFA_ACR` | `[]` | what counts as multi-factor for an organisation that requires it (Settings > Organisation > Security): an `acr` on the first list or an `amr` on the second. Entra ID, Okta and Auth0 put "mfa" in `amr`; Keycloak needs an acr level configured (and listed here) |
| `AGENTCANVAS_OIDC_MFA_AMR` | `['mfa']` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_SESSION_MODE` | `"token"` | how the web app stays signed in (auth_mode oidc; saml needs cookie). token: the browser holds the identity provider's tokens and sends them as bearer tokens (as before). cookie: the API signs people in itself, as a confidential client (code flow with PKCE and oidc_client_secret), and keeps a server-side session behind an HttpOnly cookie: no token in the browser, sign-out everywhere and an admin's sign-out end it at once, and the timeouts below apply |
| `AGENTCANVAS_OIDC_CLIENT_SECRET` |  | session_mode cookie: the client secret of oidc_client_id at the provider |
| `AGENTCANVAS_SESSION_IDLE_MINUTES` | `480` | session_mode cookie: a session nobody used for this many minutes ends (0: never); an organisation may set less |
| `AGENTCANVAS_SESSION_MAX_HOURS` | `24` | session_mode cookie: every session ends this many hours after sign-in (0: never); an organisation may set less |
| `AGENTCANVAS_SAML_IDP_METADATA_URL` |  | SAML 2.0 (auth_mode = saml). The identity provider's metadata: an https address, fetched again after an hour (the copy fetched last stays in use while it cannot be reached), or a file. One of the two |
| `AGENTCANVAS_SAML_IDP_METADATA_FILE` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_SAML_IDP_METADATA_CERT` |  | optional: the certificate (PEM, or file:<path>; several during a rollover) the metadata document must be signed with. Set, an unsigned document, one signed otherwise or one past its validUntil is refused |
| `AGENTCANVAS_SAML_SP_ENTITY_ID` |  | this service's entity id at the identity provider; default <public URL>/api/v1/auth/saml/metadata |
| `AGENTCANVAS_SAML_EMAIL_ATTR` |  | the attribute that holds the person's email; default: email, mail or the Entra ID / ADFS claim, then a NameID in the emailAddress format. The provider is the directory you chose, so the email counts as verified |
| `AGENTCANVAS_SAML_GROUPS_ATTR` | `"groups"` | the attribute whose values are the person's groups: organisations map them to roles under the claim "groups" |
| `AGENTCANVAS_SAML_ALLOW_IDP_INITIATED` | `False` | accept sign-ins started at the identity provider (its app tile) as well as those started here. Off: such an answer cannot be tied to this browser, so a stranger could sign someone in to the stranger's own account |
| `AGENTCANVAS_SAML_SP_KEY` |  | optional: a private key (PEM, or file:<path>) that signs our sign-in and sign-out requests, and its certificate, published in our metadata. Some providers (Okta's single logout) need signed requests |
| `AGENTCANVAS_SAML_SP_CERT` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_SAML_LEEWAY_S` | `60` | clock skew tolerated on the assertion's time limits |
| `AGENTCANVAS_MATURA_URL` |  | Matura (auth_mode = matura). The API URL, app slug and client secret read the change feed; the webhook secret checks POST /v1/matura/events; the portal is where admins manage members and roles. e.g. https://matura.example.com |
| `AGENTCANVAS_MATURA_APP` | `"agentcanvas"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_MATURA_CLIENT_SECRET` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_MATURA_WEBHOOK_SECRET` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_MATURA_PORTAL_URL` |  | overrides the portal's address; default <matura_public_url>/portal/ |
| `AGENTCANVAS_MATURA_PUBLIC_URL` |  | where people reach Matura (its MATURA_PUBLIC_URL), for portal links |
| `AGENTCANVAS_MATURA_AUDIT_URL` |  | where security-relevant audit entries are POSTed, signed with the webhook secret (placeholder until Matura has an audit ingest API); unset = kept in AgentCanvas's own audit log only |
| `AGENTCANVAS_AUDIT_SINK_URL` |  | security-relevant audit entries, also POSTed here as signed CloudEvents (any sign-in mode); each one is also always logged as `audit.event`. The secret signs them (AgentCanvas-Signature) and is needed with the URL. |
| `AGENTCANVAS_AUDIT_SINK_SECRET` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_SPLUNK_HEC_URL` |  | security-relevant audit entries, also sent to Splunk's HTTP Event Collector: the full URL (e.g. https://splunk.example.com:8088/services/collector/event) and an HEC token, needed with the URL |
| `AGENTCANVAS_AUDIT_SPLUNK_HEC_TOKEN` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_SYSLOG_ADDRESS` |  | security-relevant audit entries, also sent to a syslog receiver (RFC 5424 over TCP, octet-counted): tls://host:port (e.g. tls://siem.example.com:6514) or tcp://host:port, which staging and prod accept only to this host itself (a local relay). The message is CEF (ArcSight, QRadar, most SIEMs) or the entry as JSON; a CA file for a receiver whose certificate a private CA signed; the syslog facility (13 = log audit) |
| `AGENTCANVAS_AUDIT_SYSLOG_FORMAT` | `"cef"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_SYSLOG_CA_FILE` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_SYSLOG_FACILITY` | `13` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_SENTINEL_ENDPOINT` |  | security-relevant audit entries, also sent to Microsoft Sentinel (Azure Monitor's Logs Ingestion API): the data collection endpoint (https://<name>.<region>.ingest.monitor.azure.com), the data collection rule's immutable id (dcr-...) and its stream. Signs in with AZURE_TENANT_ID, AZURE_CLIENT_ID and AZURE_CLIENT_SECRET (or AZURE_FEDERATED_TOKEN_FILE, or a managed identity), as Azure Key Vault keys do |
| `AGENTCANVAS_AUDIT_SENTINEL_DCR_ID` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_SENTINEL_STREAM` | `"Custom-AgentCanvasAudit_CL"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_DATADOG_API_KEY` |  | security-relevant audit entries, also sent to Datadog Logs: an API key, and the Datadog site (datadoghq.com, datadoghq.eu, us3.datadoghq.com, us5.datadoghq.com, ap1.datadoghq.com, ddog-gov.com) |
| `AGENTCANVAS_AUDIT_DATADOG_SITE` | `"datadoghq.com"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_S3_BUCKET` |  | security-relevant audit entries, also written to a bucket of Amazon's object storage or one that speaks its protocol (one JSON-lines file per organisation and batch), reached with the AGENTCANVAS_BLOB_S3_* address and credentials; a folder in it; days each file is locked (Object Lock, compliance mode: the bucket must have Object Lock on; 0 = not locked) |
| `AGENTCANVAS_AUDIT_S3_PREFIX` | `"audit"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_S3_RETENTION_DAYS` | `0` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET` |  | tamper-evident checkpoints of each organisation's audit hash chain: every hour, the chain's last entry and the number of entries, signed, written to such a bucket with Object Lock on (reached with the AGENTCANVAS_BLOB_S3_* address and credentials), where nobody can change or delete them until their retention ends. Unset = none. python -m agentcanvas.audit verify --checkpoints compares the database with them |
| `AGENTCANVAS_AUDIT_CHECKPOINT_S3_PREFIX` | `"audit-checkpoints"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_CHECKPOINT_S3_LOCK_MODE` | `"compliance"` | checkpoints: compliance (nobody can shorten the lock, the bucket's root account neither), governance (accounts allowed to bypass governance retention can), or bucket (send no lock: the bucket's default retention applies) |
| `AGENTCANVAS_AUDIT_CHECKPOINT_S3_RETENTION_DAYS` | `400` | how long each checkpoint is locked |
| `AGENTCANVAS_AUDIT_CHECKPOINT_INTERVAL_S` | `3600.0` | seconds between an organisation's checkpoints |
| `AGENTCANVAS_AUDIT_CHECKPOINT_HMAC_KEY` |  | checkpoints: the key their HMAC (SHA-256) is made with (32 characters or more; needed with the bucket), and optionally an Ed25519 private key (PEM, or the 32-byte seed in base64) that also signs them, so whoever holds only its public key (AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_PUBLIC_KEY, PEM or base64) can check them |
| `AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_KEY` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_PUBLIC_KEY` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_AUDIT_FORWARD_ALL` | `False` | forward every audit entry (every change anyone makes), not only the security-relevant ones |
| `AGENTCANVAS_AUDIT_FORWARD_MAX_ATTEMPTS` | `24` | a delivery that keeps failing is retried with a growing delay (up to an hour) this many times, about 15 hours in all with the default, then kept as undelivered (dead) for an operator to retry |
| `AGENTCANVAS_AUDIT_FORWARD_INTERVAL_S` | `2.0` | how often each server looks for entries to deliver |
| `AGENTCANVAS_AUDIT_READS` | `"off"` | which reads go to the audit log: off, sensitive (run details and traces, conversation state, file downloads, exports, the audit log, tokens, keys and secret names) or all; a person's repeats within a minute count once. The least for every organisation: an organisation may record more, not less |
| `AGENTCANVAS_DRAFT_TRIGGERS` | `"unless_rules"` | whether a trigger may run a workflow's draft rather than what an environment serves (services/draft_triggers.py): unless_rules (a new one may, unless the project has release rules), no_new, or never (those that do are stopped too). The least for every organisation: one may be stricter, not looser |
| `AGENTCANVAS_MATURA_SYNC_INTERVAL_S` | `3600` | how often the change feed is read (webhooks bring changes in between) |
| `AGENTCANVAS_BOOTSTRAP_ADMIN_EMAILS` | `[]` | emails that become admins of the default organisation on first sign-in (bootstraps an empty install) |
| `AGENTCANVAS_OPERATOR_EMAILS` | `[]` | the operators of this service (OPS-7a): people whose verified email is listed here may use /v1/operator (every organisation's usage, quotas, suspension, support access) when signed in, never with an API token. Empty: nobody |
| `AGENTCANVAS_ALLOW_LOCAL_MCP` | `False` | app connectors that start a local process (stdio MCP servers); local edition |
| `AGENTCANVAS_MCP_REGISTRY_URL` | `"https://registry.modelcontextprotocol.io"` | the public MCP registry builders browse for remote app connectors (Palette > Browse registry), or a private copy of it with the same API; empty switches the browser off. The server fetches it, never the browser |
| `AGENTCANVAS_MCP_REGISTRY` | `"open"` | who may use the registry browser: open = every remote server it lists (each says whether the organisation's approved connectors allow it), approved = only those the approved connectors allow, off = nobody. An organisation may narrow it for itself, never widen it |
| `AGENTCANVAS_GALLERY_INDEX_URL` | `""` | a public gallery of packs (a static agentcanvas.gallery index file, docs/developer/gallery-format.md) shown beside the organisation's own gallery in Workflows > New workflow > Gallery, in place of the packs that come with the server; empty: those. The server fetches the index and its packs (each checked against the index's SHA-256), never the browser |
| `AGENTCANVAS_WORKSPACES_DIR` | `"./workspaces"` | one git repository per project |
| `AGENTCANVAS_WORKSPACE_STORAGE` | `"volume"` | where workspaces live between servers (agentcanvas/workspace/remote.py): volume = the folder above, which every replica must share (a ReadWriteMany volume, as before); object = every change is also kept as a git bundle in the blob store (AGENTCANVAS_BLOB_STORE fs or s3) and each server's own folder is only a copy, brought up to date before it is read, so no shared volume is needed |
| `AGENTCANVAS_VERSION_CODE_DIR` | `""` | a version's runs load the workspace files it was made with, from read-only copies this server takes from the workspace's git history (agentcanvas/workspace/versions.py). Empty: a folder of its own in the temporary folder. Copies only: each replica may have its own, and none belongs in a backup |
| `AGENTCANVAS_VERSION_CODE_MAX_MB` | `512` | the most these copies take on this server's disk: past it, those used longest ago go, never one a run uses |
| `AGENTCANVAS_VERSION_CODE_VOLUME_MB` | `0` | the size limit of that folder's volume, where the disk does not show it (a Kubernetes emptyDir with a sizeLimit, whose pod is stopped when it is passed; the Helm chart sets it). A version that would pass it is refused. 0: what the disk has |
| `AGENTCANVAS_SCRIPT_EXECUTION` | `"inprocess"` | how workspace code runs: in the API process (dev), a child process, a Docker container or a LangSmith Sandbox (credentials from LANGSMITH_API_KEY) |
| `AGENTCANVAS_ALLOW_UNISOLATED_SCRIPTS` | `False` | staging and prod refuse to run workspace code as the API's own user (inprocess, subprocess) unless this says so: for a server only trusted people edit |
| `AGENTCANVAS_SANDBOX_URL` |  | "remote": the sandbox service (`agentcanvas.sandbox.service`), e.g. http://sandbox:8090 |
| `AGENTCANVAS_SANDBOX_TOKEN` |  | the bearer token the service expects |
| `AGENTCANVAS_SANDBOX_IMAGE` | `"python:3.12-slim"` | "docker": the image workspace code runs in |
| `AGENTCANVAS_SANDBOX_DOCKER_RUNTIME` | `""` | "docker": the container runtime each sandbox container runs with, e.g. runsc (gVisor) or kata, which the Docker daemon must know (its "runtimes"); empty: the daemon's default (runc) |
| `AGENTCANVAS_SANDBOX_DOCKER_SECCOMP` | `""` | "docker": the seccomp profile of each sandbox container: empty for Docker's default, "agentcanvas" for the one AgentCanvas ships (Docker's, less ptrace, other processes' memory, io_uring and new namespaces), or a file's path |
| `AGENTCANVAS_SANDBOX_MCP` | `False` | local (stdio) app connectors run in the sandbox instead of on the API server: a sandbox of their own for each run (or conversation), with the project's sandbox.json egress list and limits. Needs script execution docker or remote, and AGENTCANVAS_ALLOW_LOCAL_MCP; the hosted edition allows only the gallery's connectors marked to run in the sandbox |
| `AGENTCANVAS_SANDBOX_MCP_IMAGE` |  | "docker": the image connectors run in (unset: AGENTCANVAS_SANDBOX_IMAGE); it needs Python 3 and the programs the connectors start, such as the API image built with WITH_BROWSER=true |
| `AGENTCANVAS_SANDBOX_MCP_URL` |  | "remote": a sandbox service for connectors (unset: AGENTCANVAS_SANDBOX_URL) |
| `AGENTCANVAS_SANDBOX_MCP_SESSIONS` | `8` | connector sandboxes one API server runs at once |
| `AGENTCANVAS_SANDBOX_JS_IMAGE` |  | "docker": the image JavaScript code steps run in, which needs Node.js 22.13 or later (unset: AGENTCANVAS_SANDBOX_IMAGE), e.g. node:22-slim or the API image built with WITH_MASTRA=true |
| `AGENTCANVAS_SANDBOX_DEPENDENCIES` | `"off"` | Python packages a project lists in requirements.txt, installed into the sandbox (script execution docker or remote): off = not installed (requirements.txt only goes into exports), allowlist = only packages on the organisation's list (Settings > Policies), any = every package. Each line pins one version (name==1.2.3, optionally with --hash=sha256:...); only wheels from AGENTCANVAS_SANDBOX_PACKAGE_INDEX, no dependencies resolved: list every package the code needs |
| `AGENTCANVAS_SANDBOX_PACKAGE_INDEX` | `""` | where packages come from: a PEP 503 simple index or mirror over https (https://pypi.org/simple, or your own), or file:///path for a folder of wheels the sandbox can read. Installs reach it through the egress proxy, and no other host |
| `AGENTCANVAS_SANDBOX_PACKAGE_HOSTS` | `[]` | hosts the index sends downloads to besides its own, e.g. files.pythonhosted.org for PyPI |
| `AGENTCANVAS_SANDBOX_DEPS_MAX_MB` | `200` | the most one project's packages may take, installed |
| `AGENTCANVAS_SANDBOX_DEPS_REQUIRE_HASHES` | `False` | every line of requirements.txt must carry its --hash=sha256:... (uv pip compile --generate-hashes writes them) |
| `AGENTCANVAS_EGRESS_PROXY` |  | sandbox.json egress allow-lists (docker, remote): sandboxed code reaches the network only through this proxy (`agentcanvas.sandbox.egress`), which admits the hosts of the call's signed list. "remote": its address as the sandbox sees it (e.g. egress:3128); "docker": unset starts and uses the `agentcanvas-egress` container |
| `AGENTCANVAS_EGRESS_PROXY_RESOLVE` | `False` | "remote": hand the sandbox the proxy's IPv4 address instead of its name, so the sandbox needs no DNS (Kubernetes: a Service's ClusterIP is the same from every pod; not in compose, where the API sees the proxy on another network) |
| `AGENTCANVAS_EGRESS_SECRET` |  | signs each call's list; shared with the proxy (docker: derived when unset) |
| `AGENTCANVAS_EGRESS_ALLOW_PRIVATE` | `False` | the proxy reaches private addresses (10.x, 172.16.x, the database, 127.x) only when the operator says so: a project's sandbox.json cannot open them. Link-local and cloud metadata addresses are never reached. |
| `AGENTCANVAS_LANGSMITH_SNAPSHOT` |  | snapshot name/id to boot from; None = LangSmith's default snapshot |
| `AGENTCANVAS_LANGSMITH_SANDBOX_ENDPOINT` |  | None = the SDK default (LANGSMITH_ENDPOINT) |
| `AGENTCANVAS_LANGSMITH_IDLE_S` | `600` | idle sandboxes stop after this (a multiple of 60) |
| `AGENTCANVAS_RECURSION_LIMIT` | `10000` | the most steps a run may take on this server. The lower of this and the workflow's own recursion limit (50 unless changed) applies, in every framework, to drafts and published versions; a run this one stops says so. An exported workflow carries its own limit, not this one |
| `AGENTCANVAS_COPILOT_ENGINE` | `"loop"` | the Copilot's engine: our own tool loop, or LangChain's Deep Agents harness (the loop stays the default until Deep Agents has passed the same suite and the real-model evaluation) |
| `AGENTCANVAS_CORS_ORIGINS` | `['http://localhost:5173']` | browser origins allowed to call the API |
| `AGENTCANVAS_PUBLIC_URL` |  | where people reach the web app, e.g. https://canvas.example.com: OAuth sign-ins to app connectors return to <public_url>/oauth/callback and (https only) authorization servers fetch our client metadata document from <public_url>/api/v1/oauth/client-metadata.json. Unset: the first CORS origin (the development server). |
| `AGENTCANVAS_CONNECTORS_ENABLED` | `True` | business connectors (Slack, GitHub...: Settings > Connectors). False hides the catalogue and refuses every connector call on this server; each organisation's admin still switches on each connector it uses |
| `AGENTCANVAS_CONNECTOR_HTTP_TIMEOUT_S` | `20` | one request to a connector's provider |
| `AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE` | `True` | false: business connectors reach public addresses only: every request of one, its sign-in's token calls, and the OpenAPI document an organisation makes its own connector from. Set it on a server with several organisations: an organisation's admin chooses the address of its own connectors. Link-local and cloud metadata addresses never; the hosted edition is always public only |
| `AGENTCANVAS_APP_TRIGGER_INTERVAL_S` | `60` | app triggers (a new e-mail, row, issue or deal in a connected app): how often each is polled, in seconds (at least 30: one replica polls it each round); 0 = app triggers are not polled |
| `AGENTCANVAS_APP_TRIGGER_MAX_ITEMS` | `25` | the most new items one poll of an app trigger starts runs for; the rest are started in the polls after |
| `AGENTCANVAS_REFUSE_CLIENTS` | `[]` | networks whose requests get 403: the one the API shares with the sandbox service (compose: sandbox-control), so workspace code there cannot call the API from inside |
| `AGENTCANVAS_IGNORE_ORG_NETWORKS` | `False` | an emergency switch: true ignores every organisation's IP allow-list, for an admin locked out by their own (say, their address changed). Switch it off again once the list is fixed. |
| `AGENTCANVAS_LOG_JSON` | `False` | one JSON object per log line (for a log collector) instead of readable text |
| `AGENTCANVAS_LOG_LEVEL` | `"info"` | the API's own log lines below it are left out |
| `AGENTCANVAS_METRICS_ENABLED` | `True` | Prometheus at GET /metrics |
| `AGENTCANVAS_RETENTION_DAYS` | `90` | conversations (threads, their checkpoints and runs) are deleted this many days after their last activity unless the organisation sets its own; 0 keeps them forever |
| `AGENTCANVAS_RETENTION_SHORTEN_CONFIRMED` | `False` | enterprise profile: an organisation that chose, before the profile was switched on, to keep conversations longer than AGENTCANVAS_RETENTION_DAYS keeps its own number until you set this to true. From then on the server's number is the most, and that organisation's older conversations are deleted for good. python -m agentcanvas.doctor names the organisations. No effect without the profile |
| `AGENTCANVAS_AUDIT_RETENTION_DAYS` | `400` | audit-log rows older than this are deleted; 0 keeps them forever |
| `AGENTCANVAS_MEMORY_RETENTION_DAYS` | `0` | long-term memories not updated for this long are deleted; 0 (default): kept |
| `AGENTCANVAS_RUN_ARCHIVE_DAYS` | `0` | a finished run's events and recording (what the Run panel replays: every step, model reply and tool output) move from the database to the blob store (AGENTCANVAS_BLOB_STORE fs or s3) this many days after it ended, one gzipped file per run, encrypted as the run's content is (services/run_archive.py); opening the run reads them back. 0 (default) keeps them in the database |
| `AGENTCANVAS_CHECKPOINT_PRUNE_DAYS` | `0` | a conversation inactive for this many days, with no run going or waiting for a person, keeps only its latest checkpoint (LangGraph): it continues where it was, but its earlier states (the state history, replaying from a step) are gone. 0 (default) keeps every checkpoint |
| `AGENTCANVAS_EVENT_DEDUP_DAYS` | `30` | an event handler's dedup values (`@on(dedup_key=...)`) are kept this many days: the same value delivered again later runs the handler again. Never longer than the organisation's conversation retention; 0 = only that |
| `AGENTCANVAS_APPROVAL_EXPIRY_DAYS` | `90` | a decision nobody gave for this many days expires: its run is cancelled and the conversation then follows the conversation retention like any other, unless its step escalates it to a role (then it waits as long again). 0 = approvals wait forever (and keep their conversations forever) |
| `AGENTCANVAS_DEFAULT_LOCALE` | `"en"` | the language of the web app, public pages (share links, forms, run summaries, approval links) and the notifications sent (approval requests, results and failure alerts) when a person chose none: en, de, or auto = the reader's browser language when the app has it (else English). An organisation may choose its own |
| `AGENTCANVAS_ORG_DELETION_GRACE_DAYS` | `7` | an organisation an admin deletes is suspended at once and deleted for good this many days later; until then an admin can take the deletion back |
| `AGENTCANVAS_OFFBOARDING_INTERVAL_S` | `60` | how often each server looks for organisations due for deletion and exports to build (a server also starts an export it was asked for at once) |
| `AGENTCANVAS_ORG_EXPORT_KEEP_HOURS` | `24` | an organisation export is kept this many hours after it is built, then deleted; it can be downloaded once |
| `AGENTCANVAS_MEMORY_EMBEDDING` | `""` | long-term memory's semantic index: "builtin" or "<provider>:<model>"; empty (default): by words. One size of vector per server (the pgvector column), so one model for every project; a model other than the built-in or a well-known hosted one needs its size in `memory_embedding_dims` (0: measured at startup) |
| `AGENTCANVAS_MEMORY_EMBEDDING_DIMS` | `0` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_MEMORY_EMBEDDING_BASE_URL` | `""` | a local server's address (LM Studio, Ollama) for `memory_embedding` |
| `AGENTCANVAS_SSO_GROUPS_ADD_MEMBERS` |  | whether an organisation's groups-to-roles table may add people who are not its members; unset: only when the server has one organisation, so one tenant's admin cannot enrol every person of another |
| `AGENTCANVAS_OCR` | `"auto"` | OCR for scanned PDFs and pictures added to a knowledge base: "auto" (default) uses Tesseract when it is installed (the Docker image has it), "off" never runs it. Languages are Tesseract codes joined by "+", e.g. "eng+deu". |
| `AGENTCANVAS_OCR_LANGUAGES` | `"eng"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_OCR_MAX_PAGES` | `100` | pages OCR reads in one file; the rest are left out and the title says so |
| `AGENTCANVAS_OCR_PAGE_TIMEOUT_S` | `60` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_KNOWLEDGE_SYNC_INTERVAL_S` | `300` | knowledge sources (Google Drive folders, storage buckets): how often the server looks for sources due for a sync, and the largest file a sync fetches (a larger one is listed as failed; 20 MB is what a knowledge base reads) |
| `AGENTCANVAS_KNOWLEDGE_SYNC_MAX_MB` | `20` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_DB_POOL_SIZE` | `10` | control-database connections per API process (Postgres): pool_size kept open, up to max_overflow more |
| `AGENTCANVAS_DB_MAX_OVERFLOW` | `20` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_RATE_LIMIT_PER_DEPLOYMENT` | `120` | requests per minute to the public API, counted across instances; 0 = no limit. Per deployment (its API key) and per webhook trigger, and per project over all its deployments and webhooks together. `rate_limit_by_environment` overrides the per-deployment limit for a deployment environment, e.g. {"dev": 30}. |
| `AGENTCANVAS_RATE_LIMIT_PER_WEBHOOK` | `120` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_RATE_LIMIT_PER_PROJECT` | `600` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_RATE_LIMIT_BY_ENVIRONMENT` | `{}` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_RATE_LIMIT_PER_SHARE_CLIENT` | `30` | share links: requests per minute from one client address to one link, on top of the deployment's and project's limits, so one anonymous visitor cannot use up a deployment's whole budget. The other pages that need no sign-in (a run's summary, an approval link, how a sent form is going) take as many each; reads that start nothing (opening a chat page, a deployment's MCP and A2A cards) ten times as many |
| `AGENTCANVAS_RATE_LIMIT_PER_FORM_CLIENT` | `10` | form triggers: answers a minute from one client address to one form, on top of the form's own limit (the webhook one) and the project's, so one visitor cannot fill a form in a loop |
| `AGENTCANVAS_API_TOKEN_RATE_PER_MINUTE` | `0` | requests per minute one API token (a person's act_… or a service account's acs_…) may send to the signed-in API, counted across instances; past it 429 with Retry-After, and every answer carries RateLimit-* headers. 0 (the default) = no limit |
| `AGENTCANVAS_MAX_CONCURRENT_RUNS` | `50` | runs in flight at once in one organisation, across every server; past it a run waits in the organisation's queue (highest priority, then oldest, first). 50 by default, so one organisation cannot pile runs onto the API servers' event loops; raise it with more replicas. 0 = no limit. An organisation may set a lower one. |
| `AGENTCANVAS_MAX_COST_USD_DAY` | `0` | spending caps for each organisation, in USD per UTC day and per calendar month (UTC): what all its runs (drafts, debug runs, experiments, deployments, triggers), the Copilot and AI judges spent on models with a price. At a cap, new runs are refused (429) and runs in flight stop. 0 = no cap. An organisation may set a lower one, and one per project. |
| `AGENTCANVAS_MAX_COST_USD_MONTH` | `0` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_COST_WARN_PERCENT` | `80` | the share of a spending cap, in percent, at which a cost alert is raised (reaching the cap always raises one). An organisation may choose its own. |
| `AGENTCANVAS_MAX_TOKEN_DAYS` | `0` | the longest an API token may live, in days; 0 = no limit (a token may also never expire). An organisation may set a shorter one. |
| `AGENTCANVAS_ROTATION_REMINDER_DAYS` | `0` | a reminder to rotate a project secret, an API token or a deployment key this many days after it was set or made (Settings > Secrets, the weekly run digest, Settings > Organisation > Security); 0 = no reminders. A secret may have its own period. An organisation may choose its own. |
| `AGENTCANVAS_APPROVE_OWN_RUNS` | `True` | false: nobody may approve or answer an Inbox item raised by a run they started (four-eyes approvals). An organisation may switch it off for itself, never on when the server has it off. |
| `AGENTCANVAS_PUBLIC_RUN_SUMMARIES` | `True` | false: nobody makes a link to a run's summary page that opens without a sign-in, and those made before stop opening (links for the organisation's own members stay). An organisation may switch it off for itself, never on when the server has it off. |
| `AGENTCANVAS_APPROVAL_LINKS` | `"decide"` | what the Approve and Deny links in approval messages do, where an organisation switched them on: decide (one e-mailed to a person decides as them without a sign-in: whoever holds the message can press it), open (every link opens the item in the Inbox, where the person signs in) or off (messages carry none). Links already sent follow it too. The least for every organisation: one may be stricter, not looser. The enterprise profile refuses decide and takes open when this is unset |
| `AGENTCANVAS_SMTP_HOST` |  | the mail server approval notifications are sent through: its host (none: e-mail is not offered), port, how the connection is secured ("starttls", port 587; "tls", port 465; "none", only for a relay on a private network) and its sign-in. An organisation's admin switches e-mail on under Settings > Organisation > Notifications |
| `AGENTCANVAS_SMTP_PORT` | `587` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_SMTP_SECURITY` | `"starttls"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_SMTP_USERNAME` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_SMTP_PASSWORD` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_SMTP_FROM` |  | the sender, e.g. "AgentCanvas <approvals@example.com>"; required with a host |
| `AGENTCANVAS_NOTIFY_INTERVAL_S` | `15` | how often each server looks for approvals to announce and for notifications to send or retry (seconds) |
| `AGENTCANVAS_APPROVAL_REMINDER_HOURS` | `24` | an approval or question still waiting this many hours before it expires or escalates is announced once more, on the same channels; 0 = no reminders. An item that waits less than twice this in all gets none (its first message is recent) |
| `AGENTCANVAS_NOTIFY_ALLOW_PRIVATE` | `False` | notification webhooks (Slack, an organisation's own) may reach private addresses, e.g. an internal relay; link-local and cloud metadata addresses never |
| `AGENTCANVAS_MAX_ACTIONS_PER_RUN` | `50` | flow steps that act (Send email, HTTP request; docs/user-guide/actions.md): the most actions one run may make, so a loop that acts on every item stops there instead of sending thousands; 0 = no limit. An organisation may set a lower one |
| `AGENTCANVAS_ACTION_EMAIL_DOMAINS` | `[]` | the e-mail domains a Send email step may send to, a JSON list such as ["example.com"] (which takes its subdomains too); empty = any. An organisation may narrow it to some of these |
| `AGENTCANVAS_MAX_QUEUE_WAIT_S` | `3600` | how long a run may wait in that queue before it gives up with an error (seconds); 0 = as long as it takes |
| `AGENTCANVAS_MAX_RUN_SECONDS` | `21600` | the longest a run may take, in seconds from when it took its slot, when its workflow's budget sets no time limit of its own: past it the run stops with error code run_timeout, so a model server or tool that never answers cannot hold a run (and its slot) for ever. 0 = no limit. An organisation may set a lower one. |
| `AGENTCANVAS_RUN_CLOSE_TIMEOUT_S` | `30` | how long a stopped run's framework gets to wind down (its async generator closed) before the run is saved anyway, in seconds; the framework's work may then go on in the background until it gives up |
| `AGENTCANVAS_RETENTION_INTERVAL_S` | `3600` | how often the retention job looks for expired conversations |
| `AGENTCANVAS_DIGEST_INTERVAL_S` | `3600` | how often each server looks for projects whose weekly run digest (last week's failures, spend and latency, on the Runs page) is due, in seconds; 0 = no digests are made |
| `AGENTCANVAS_CRON_CATCHUP_S` | `3600` | a cron occurrence no scheduler ticked in (a restart, an outage) fires once when ticking resumes, if it is no older than this; 0 = only the minute a scheduler ticks in |
| `AGENTCANVAS_GITHUB_APP_ID` | `""` | Git round trip with a GitHub App instead of a token (Export > Connect to Git, auth "app"): the App's id (or client id) and its private key (the PEM, with \n for line breaks, or file:<path>), and where the App is registered ("" = github.com, else the GitHub Enterprise Server's address, e.g. https://github.example.com). Every organisation on the server may use the App's installations unless github_app_orgs lists the organisation ids that may; the hosted edition never offers it |
| `AGENTCANVAS_GITHUB_APP_PRIVATE_KEY` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_GITHUB_APP_HOST` | `""` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_GITHUB_APP_ORGS` | `[]` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_MAIL_POLL_S` | `60` | e-mail triggers that read a mailbox (IMAP): how often each mailbox is read, in seconds (at least 60: one replica reads it each round); 0 = mailboxes are not read |
| `AGENTCANVAS_MAIL_MAX_MB` | `10` | the largest e-mail an e-mail trigger reads from a mailbox, in MB (at most 50); a larger one is skipped and the trigger says so |
| `AGENTCANVAS_MAIL_PER_POLL` | `20` | the most e-mails read from one mailbox each round; the rest are read in the rounds after |
| `AGENTCANVAS_MAX_UPLOAD_MB` | `10` | the largest file a person may attach to a run (Run tab, share links, inline in API calls), in MB; at most 20, the largest request body the web server accepts (infra/nginx.conf) |
| `AGENTCANVAS_MAX_PROJECT_FILES_MB` | `1024` | all of a project's attached files; 0 = no limit |
| `AGENTCANVAS_BLOB_STORE` | `"db"` | where attached files and organisation export archives are kept (agentcanvas/storage/blob.py): db = in the database (as before), fs = files under AGENTCANVAS_BLOB_FS_DIR, s3 = a bucket of Amazon's object storage or one that speaks its protocol (MinIO, Ceph, Google Cloud Storage with HMAC keys). Bytes kept before a change stay readable where they are; move them with python -m agentcanvas.storage.migrate |
| `AGENTCANVAS_BLOB_FS_DIR` | `"./blobs"` | fs: the folder (every replica must see the same one) |
| `AGENTCANVAS_BLOB_S3_ENDPOINT` |  | s3: the store's address (e.g. https://s3.eu-west-1.amazonaws.com, http://minio:9000), bucket, region, and a folder inside the bucket ("" = its root) |
| `AGENTCANVAS_BLOB_S3_BUCKET` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_BLOB_S3_REGION` | `"us-east-1"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_BLOB_S3_PREFIX` | `""` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_BLOB_S3_ACCESS_KEY_ID` |  | s3: an access key; unset = AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY, or a web identity (AWS_ROLE_ARN and AWS_WEB_IDENTITY_TOKEN_FILE, as EKS sets them for a service account) |
| `AGENTCANVAS_BLOB_S3_SECRET_ACCESS_KEY` |  | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_BLOB_S3_VIRTUAL_HOSTED` | `False` | s3: address the bucket as <bucket>.<endpoint host> instead of <endpoint>/<bucket> (AWS buckets with dots in their names need path style; MinIO and Ceph usually want path style too) |
| `AGENTCANVAS_BACKUP_TARGET` | `"fs"` | where python -m agentcanvas.ops.backup puts backups and python -m agentcanvas.ops.restore reads them (docs/user-guide/disaster-recovery.md): fs = files in AGENTCANVAS_BACKUP_DIR (a volume of its own), s3 = a bucket reached with the AGENTCANVAS_BLOB_S3_* address and credentials: AGENTCANVAS_BACKUP_S3_BUCKET ("" = the blob store's bucket) under AGENTCANVAS_BACKUP_S3_PREFIX. A bucket of its own, replicated to another region, is safer |
| `AGENTCANVAS_BACKUP_DIR` | `"./backups"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_BACKUP_S3_BUCKET` | `""` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_BACKUP_S3_PREFIX` | `"backups"` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_BACKUP_KEEP` | `7` | the newest backups kept of each label (the nightly ones have none); older ones are deleted after each backup |
| `AGENTCANVAS_DRAIN_GRACE_S` | `20.0` | safe redeploys: from SIGTERM, how long running runs get to finish before they are handed over (keep 5 + max(30, it) + 25 below the pod's terminationGracePeriodSeconds), and how often instances look for runs to continue |
| `AGENTCANVAS_HANDOVER_INTERVAL_S` | `10.0` | As the row above (one comment in settings.py covers these). |
| `AGENTCANVAS_ORPHAN_AFTER_S` | `60.0` | a running run whose instance has not refreshed it for this long lost its instance and is handed over |
| `AGENTCANVAS_ROLE` | `"all"` | what this server does with runs (docs/user-guide/operations.md, "A separate worker tier"): all = answers requests and runs runs (as before); api = answers requests, and the runs it starts are run by a worker (their start is checked here: policies, holds, guards, caps); worker = runs the runs API servers hand it, and the schedules, timers, experiments and hand-overs. With SQLite there is one server, so it is always all |
| `AGENTCANVAS_MAX_RUNS_PER_SERVER` | `0` | the most runs this server runs at once, across every organisation; past it a run waits for one of its runs to end, a worker takes no more runs, and a run that waits here longer than a few rounds of AGENTCANVAS_DISPATCH_POLL_S moves to a server with room. 0 = no limit |
| `AGENTCANVAS_DISPATCH_POLL_S` | `2.0` | how often a worker looks for runs to take when no notice reached it (Postgres LISTEN/NOTIFY wakes it at once; a connection pooler in transaction mode drops those notices), in seconds |
| `AGENTCANVAS_BATCH_MAX_ROWS` | `1000` | the most rows one bulk run of an app may have (a CSV file or Excel sheet uploaded on the app's page, HELP-7); a longer file is refused, so split it |
| `AGENTCANVAS_BATCH_CONCURRENCY` | `4` | the most rows of one bulk run that run at once; a person may choose fewer. The organisation's limit on runs at once still holds for all of them together |
| `AGENTCANVAS_BATCH_POLL_S` | `2.0` | how often a server looks for bulk runs' rows to start, in seconds, besides each time one of its rows ends |
| `AGENTCANVAS_RUN_EVENTS` | `"local"` | where a run's events are kept for streaming (docs/user-guide/operations.md, "Streaming a run from any server"): local = in the memory of the server that runs it, as before (a request for its events on another server gets a 404 that names its conversation); shared = also in the database for a moment, written in small batches as they happen, so any server streams any run live (several replicas behind a load balancer). Servers whose AGENTCANVAS_ROLE is api or worker always share |
| `AGENTCANVAS_RUN_EVENTS_KEEP_S` | `600.0` | how long a run's shared events are kept after it ended, in seconds (its own row keeps what lasts) |

## Read directly from the environment

These are read where they are used rather than through the server's settings:

| Variable | Read in |
|---|---|
| `AGENTCANVAS_ADAPTERS` | `agentcanvas/registry/adapters.py` |
| `AGENTCANVAS_CREWAI_PYTHON` | `agentcanvas/adapters/crewai/__init__.py` |
| `AGENTCANVAS_DOCS_DIR` | `agentcanvas/copilot/docs.py` |
| `AGENTCANVAS_GIT_SHA` | `agentcanvas/version.py` |
| `AGENTCANVAS_IN_DOCKER` | `agentcanvas/adapters/setup.py` |
| `AGENTCANVAS_KNOWLEDGE_DIR` | `agentcanvas/adapters/crewai/packager.py`, `agentcanvas/adapters/flowpackager.py`, `agentcanvas/adapters/google_adk/packager.py`, `agentcanvas/adapters/langchain/nodes.py`, `agentcanvas/adapters/mastra/packager.py`, `agentcanvas/adapters/openai_agents/packager.py` |
| `AGENTCANVAS_LOCAL_MODELS_HOST` | `agentcanvas/adapters/langchain/nodes.py`, `agentcanvas/copilot/evals.py`, `agentcanvas/registry/__init__.py` |
| `AGENTCANVAS_MASTRA_DIR` | `agentcanvas/adapters/mastra/__init__.py` |
| `AGENTCANVAS_MODEL_PRICES` | `agentcanvas/registry/__init__.py` |
| `AGENTCANVAS_NODE` | `agentcanvas/adapters/mastra/__init__.py`, `agentcanvas/sandbox/runners.py` |
| `AGENTCANVAS_PERSISTENCE_POOL_SIZE` | `agentcanvas/adapters/langchain/persistence.py` |
| `AGENTCANVAS_SANDBOX_CONCURRENCY` | `agentcanvas/sandbox/service.py` |
| `AGENTCANVAS_SANDBOX_METRICS_PORT` | `agentcanvas/sandbox/service.py` |
| `AGENTCANVAS_SANDBOX_SWEEP` | `agentcanvas/sandbox/service.py` |
