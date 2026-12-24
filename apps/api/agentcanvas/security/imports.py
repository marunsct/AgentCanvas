"""Which Python modules user code may be imported from (validator rule E080, runtime safe_import).

Kept free of framework imports so the framework-neutral IR package can use it.
"""

from __future__ import annotations

import os
import re

# shared code at the workspace root, each workflow's own code under flows/<workflow>/ (S17), and the organisation
# library's version the project pins, copied under org/ (DEV-9b)
WORKSPACE_IMPORT_PREFIXES = ("scripts.", "tools.", "nodes.", "events.", "flows.", "org.")
DEV_ONLY_IMPORT_PREFIXES = ("examples.",)  # demo code: importable only in dev/test (review v0.6 V-10)


def allowed_import_prefixes(env: str | None = None) -> tuple[str, ...]:
    env = env or os.getenv("AGENTCANVAS_ENV", "dev")
    return WORKSPACE_IMPORT_PREFIXES + (DEV_ONLY_IMPORT_PREFIXES if env in ("dev", "test") else ())


def is_allowed_import_path(import_path: str, env: str | None = None) -> bool:
    module, sep, attr = import_path.partition(":")
    return bool(sep and attr and module.startswith(allowed_import_prefixes(env)))


SCRIPT_PATH = re.compile(r"^(scripts|flows\.[a-z][a-z0-9_]*\.scripts|org\.scripts)\.")


def is_script_path(import_path: str) -> bool:
    """A Script step's code (shared `scripts.`, a workflow's own `flows.<wf>.scripts.` or the organisation library's
    `org.scripts.`): sandboxed when the project has a sandbox."""
    return bool(SCRIPT_PATH.match(import_path))
