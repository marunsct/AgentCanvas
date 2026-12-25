"""How AgentCanvas keeps tokens that are credentials (SEC-10: the hashed-token convention).

A token someone presents to get in (an API token, the SCIM token, a web session cookie, a webhook's secret address,
an export's download link, a share link) is a random value with a short prefix naming what it is (`act_`, `sh_`,
`hk_`…). The database keeps only:

- `token_hash`: the SHA-256 of the token, hex. Requests are matched by looking the hash up (`WHERE token_hash = …`,
  a unique column), then compared in constant time (`matches`), so neither the database nor its backups hold a
  usable credential, and timing does not tell how much of a guess was right.
- When people must be able to copy the token again (a share link builders hand out), also `token_enc`: the token
  encrypted with the organisation's data key (`security/kms.py`). Everything else is shown once, when it is made.

Paths that carry such a token are masked in access logs, request logs, audit rows and traces (`log.redact_path`, and
the `$logged_request` map in infra/nginx.conf). New token kinds follow all of this.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets


def new_token(prefix: str, nbytes: int = 32) -> str:
    """A fresh token: `prefix` + `nbytes` random bytes, URL-safe."""
    return prefix + secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """What is stored and looked up: the token's SHA-256, hex. Any text hashes (a hostile value cannot raise)."""
    return hashlib.sha256(token.encode(errors="replace")).hexdigest()


def matches(stored_hash: str | None, token: str) -> bool:
    """`token` is the one whose hash is stored (constant-time; False for no stored hash or an empty token)."""
    return bool(stored_hash) and bool(token) and hmac.compare_digest(stored_hash or "", hash_token(token))
