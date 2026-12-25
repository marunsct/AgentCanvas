"""The escape hatch for what a manifest cannot say: `hooks/<connector id>.py` defines some of these functions, and the
manifest lists the ones it uses (`"hooks": ["build_body"]`). Most connectors need none.

- `async after_connect(ctx: HookContext) -> dict`: after a sign-in or a saved key, what the connection should keep
  for later requests (Salesforce's instance address, Atlassian's cloud id); templates read it as `connection`.
  `await ctx.call(method, url, params=..., json=...)` makes a request with the new connection (on the connector's
  hosts only) and returns its `executor.Answer` (status, headers, content, json).
- `build_body(action: str, args: dict, body: Any) -> Any`: the body of one of the connector's actions, built in code
  (Gmail's MIME message). It may return `executor.Raw(content, content_type)` to send bytes as they are (Google
  Drive's multipart upload) instead of JSON or a form. The module lists the actions it builds in `BUILT`; without
  that list an export assumes it builds them all.
- `sign(request: httpx.Request, credential: str) -> None`: change the finished request (S3's SigV4 signature).
- `shape(kind: str, name: str, body: Any) -> Any`: the provider's answer to an action or trigger (`kind` is `action`
  or `trigger`), reshaped before items, fields and cursors are picked from it (Gmail's message parts decoded, a
  sheet's rows numbered). It returns the body unchanged for what it does not know. The module lists the actions it
  reshapes in `SHAPED`, so an export can say which tools return the app's raw answer instead.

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


def _module(manifest: Manifest) -> Any:
    return registered.get(manifest.id) or importlib.import_module(f"{__name__}.{manifest.id}")


def built(manifest: Manifest) -> set[str]:
    """The actions whose requests AgentCanvas code builds or signs (an export cannot carry them): every action when the
    connector signs requests, or builds bodies without saying which (`BUILT`)."""
    every = {a.name for a in manifest.actions}
    if "sign" in manifest.hooks:
        return every
    if "build_body" not in manifest.hooks:
        return set()
    listed = getattr(_module(manifest), "BUILT", None)
    return every if listed is None else set(listed) & every


def shaped(manifest: Manifest) -> set[str]:
    """The actions whose answers the connector's `shape` hook changes (its module's `SHAPED`)."""
    if "shape" not in manifest.hooks:
        return set()
    return set(getattr(_module(manifest), "SHAPED", ()))
