# Cryptography and FIPS 140

Which algorithms AgentCanvas uses, for what, and where the code is. For a reviewer who asks "what encrypts this, with
which key, and is it FIPS 140 validated?".

**In short.** AgentCanvas uses FIPS-approved algorithms for what it encrypts, signs and hashes itself (AES-256-GCM,
HKDF-SHA256, HMAC-SHA256, SHA-256, RSA and ECDSA signature checks), through the Python `cryptography` package, which
calls OpenSSL. **The AgentCanvas images do not contain a FIPS 140-validated cryptographic module**, and AgentCanvas
holds no FIPS validation of its own. Two older formats it still reads, and one optional checkpoint format, use modes
outside the approved list (below). Where FIPS 140 validation is required, see
[Running where FIPS 140 is required](#running-where-fips-140-is-required).

Paths below are from the repository's root; `agentcanvas/` is `apps/api/agentcanvas/` and `tests/` is
`apps/api/tests/`.

## Keys and what they protect

| Key | Where it is | What it protects | Code |
|---|---|---|---|
| Master key | outside the database: AWS KMS, Google Cloud KMS, Azure Key Vault or Managed HSM, Vault Transit, or a key file (`AGENTCANVAS_KMS_KEY`); in development only, derived from `AGENTCANVAS_SECRET_KEY` | wraps each organisation's data key | `agentcanvas/security/kms.py`, `agentcanvas/security/kms_http.py` |
| An organisation's own key (BYOK) | the organisation's key in one of those services, reached with the server's credentials (`AGENTCANVAS_KMS_ORG_KEYS`) | wraps that organisation's data key instead of the master key | `agentcanvas/api/v1/org_encryption.py` |
| Organisation data key | in the database, only wrapped (`org_data_key`); unwrapped in memory for `AGENTCANVAS_KMS_CACHE_S` | every stored credential of the organisation; its run content when that is encrypted | `agentcanvas/security/kms.py` (`DataCipher`) |
| `LANGGRAPH_AES_KEY` | the server's environment | conversation checkpoints of organisations whose run content is not encrypted | `agentcanvas/adapters/langchain/persistence.py` |
| `AGENTCANVAS_SECRET_KEY` | the server's environment | signs approval links, the CSRF value and the sign-in state (HMAC-SHA256) | `agentcanvas/services/sessions.py`, `agentcanvas/api/v1/approval_links.py` |
| Audit checkpoint keys | the server's environment (`AGENTCANVAS_AUDIT_CHECKPOINT_HMAC_KEY`, `AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_KEY`) | sign each organisation's audit chain head | `agentcanvas/services/audit_checkpoint.py` |

Keys never enter a backup: a backup's manifest names the keys a restore needs by a check value, never the keys
themselves (`agentcanvas/ops/archive.py`; `tests/test_ops_backup.py`).

## Algorithms

| Use | Algorithm | FIPS-approved | Code and test |
|---|---|---|---|
| Stored credentials and sealed run content (values written now) | AES-256-GCM, a random 96-bit nonce per value, the format's prefix as associated data, under a key derived from the data key with HKDF-SHA256 | yes | `agentcanvas/security/kms.py`, `agentcanvas/db/sealed.py`; `tests/test_kms.py`, `tests/test_run_encryption.py` |
| Stored credentials written before AES-256-GCM | Fernet (AES-128-CBC with HMAC-SHA256): read, and rewritten as AES-256-GCM when next saved | the parts are; the construction is not a listed mode | `agentcanvas/security/kms.py`; `tests/test_kms.py::test_legacy_secrets_stay_readable_and_move_to_the_data_key` |
| Data key wrapped by AWS KMS or Google Cloud KMS | the service's symmetric encryption; an organisation's own key also binds the organisation's id (encryption context, additional data) | the service's own validation | `agentcanvas/security/kms.py` |
| Data key wrapped by Azure Key Vault or Managed HSM | RSA-OAEP-256, done by the vault | the service's own validation | `agentcanvas/security/kms_http.py`; `tests/test_kms_providers.py` |
| Data key wrapped by Vault Transit | the transit key's type (Vault's default is AES-256-GCM), done by Vault | as your Vault | `agentcanvas/security/kms_http.py`; `tests/test_kms_providers.py` |
| Data key wrapped by a key file | Fernet under a key derived with SHA-256 from the file | as Fernet above | `agentcanvas/security/kms.py` (`LocalKey`) |
| Conversation checkpoints under `LANGGRAPH_AES_KEY` | AES in EAX mode (LangGraph's `EncryptedSerializer`, pycryptodome) | **no**: EAX is not an approved mode. With run content encrypted, checkpoints use the organisation's AES-256-GCM key instead | `agentcanvas/adapters/langchain/persistence.py`; `tests/test_checkpoint_encryption.py` |
| Tokens people present (API tokens, the SCIM token, web sessions, share, form and export links, webhook addresses) | stored as SHA-256, compared in constant time | yes | `agentcanvas/security/token_hash.py`; `tests/test_share_tokens.py::test_no_table_keeps_a_credential_token_in_clear` |
| Webhooks AgentCanvas sends, and inbound webhooks it checks | HMAC-SHA256 over a timestamp and the body | yes | `agentcanvas/services/triggers.py`, `agentcanvas/services/outbound.py`; `tests/test_triggers.py` |
| Audit hash chain | SHA-256 over each entry and the one before | yes | `agentcanvas/services/audit_chain.py`; `tests/test_audit_chain.py` |
| Audit checkpoints | HMAC-SHA256, and optionally Ed25519 | yes (Ed25519 since FIPS 186-5) | `agentcanvas/services/audit_checkpoint.py`; `tests/test_audit_checkpoint.py` |
| Identity-provider tokens (OIDC, workload identity) | signatures checked: RS256, RS384, RS512, PS256, ES256, ES384 only; `none` and HMAC are refused | yes | `agentcanvas/security/auth.py`; `tests/test_auth.py` |
| SAML assertions | XML signatures checked with `signxml` (RSA with SHA-256, SHA-384 or SHA-512); only the signed element is read; the provider's metadata too, when `AGENTCANVAS_SAML_IDP_METADATA_CERT` is set | yes | `agentcanvas/security/saml.py`; `tests/test_saml.py` |
| Random values (keys, tokens, nonces) | the operating system's generator (`secrets`, `os.urandom`) | as the platform's | `agentcanvas/security/token_hash.py` |

## In transit

AgentCanvas's web container speaks plain HTTP inside your network; TLS is ended at your load balancer, ingress or
proxy, which chooses the protocol versions and ciphers. Behind HTTPS the web server sends HSTS
(`infra/nginx.conf`). Outgoing calls (identity providers, key services, secret managers, SIEMs, model providers)
use HTTPS with the system's certificate authorities; the syslog destination may name its own
(`AGENTCANVAS_AUDIT_SYSLOG_CA_FILE`). The database connection uses TLS as `DATABASE_URL` says (`sslmode`).

## Running where FIPS 140 is required

What AgentCanvas does not provide, and how installations that need it get there:

1. **Keep the master key in a validated module.** AWS KMS, Google Cloud KMS, Azure Key Vault Premium or Managed HSM,
   or Vault Enterprise with a validated seal (`AGENTCANVAS_KMS_KEY`). Then the key that protects every organisation's
   data key never leaves a validated module.
2. **Encrypt run content** (`AGENTCANVAS_ENCRYPT_RUN_CONTENT=true`), so checkpoints use AES-256-GCM under the
   organisation's key rather than AES-EAX under `LANGGRAPH_AES_KEY`, and **re-save** credentials written before
   AES-256-GCM (`python -m agentcanvas.security.kms rewrap` re-wraps data keys; a secret is re-encrypted when it is
   next saved).
3. **Build the API image on a base whose OpenSSL runs in FIPS mode** with a validated provider, and check that
   Python's `cryptography` uses it. This is a build of your own: the published images are not built this way.
   A FIPS build of the images is not offered yet.
4. **TLS** at your load balancer and database with a validated module, as your platform offers.

What stays outside FIPS 140 even then: algorithms used by agent frameworks, model clients and connectors inside a
run (their own libraries), and whatever workspace code does in the sandbox.
