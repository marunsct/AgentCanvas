"""The escape hatch for what a manifest cannot say: `hooks/<connector id>.py` defines some of these functions, and the
manifest lists the ones it uses (`"hooks": ["build_body"]`). Most connectors need none.

- `async after_connect(ctx: HookContext) -> dict`: after a sign-in or a saved key, what the connection should keep
  for later requests (Salesforce's instance address, Atlassian's cloud id); templates read it as `connection`.
  `await ctx.call(method, url, params=..., json=...)` makes a request with the new connection (on the connector's
  hosts only) and returns its `executor.Answer` (status, headers, content, json).
- `build_body(action: str, args: dict, body: Any) -> Any`: the body of one of the connector's actions, built in code
  (Gmail's MIME message).
- `sign(request: httpx.Request, credential: str) -> None`: change the finished request (S3's SigV4 signature).

Hooks are part of AgentCanvas's own code, reviewed like it: an organisation's own manifest cannot name one.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agentcanvas.connectors.manifest import HOOKS, Manifest


@dataclass
class HookContext:
    connector_id: str
    params: dict[str, Any]
    call: Callable[..., Any]  # async (method, url, **httpx kwargs) -> httpx.Response, on the connector's hosts only


# tests register their own modules here instead of files (by connector id)
registered: dict[str, Any] = {}


def get(manifest: Manifest, name: str) -> Callable[..., Any] | None:
    """The hook `name` of `manifest`'s connector, if its manifest lists it."""
    if name not in HOOKS or name not in manifest.hooks:
        return None
    module = registered.get(manifest.id) or importlib.import_module(f"{__name__}.{manifest.id}")
    fn = getattr(module, name, None)
    if not callable(fn):
        raise RuntimeError(f"connector {manifest.id} lists the hook {name}, which hooks/{manifest.id}.py lacks")
    return fn
