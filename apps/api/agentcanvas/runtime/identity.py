"""Who a run acts for (G-7): the organisation and, when a person started it, that person.

The runner sets it for the task that executes a run, and the API sets it for a request that browses a connector's tools.
An app connector that signs in with OAuth reads it when it makes a call, so one compiled graph and one list of
tools serve every person, each call carrying the caller's own connection rather than a token baked in when the
graph was built.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass(frozen=True)
class RunIdentity:
    org_id: str | None
    user_id: str | None  # None: no person started this run (a schedule, a webhook, a deployment, a share link)
    # the organisation's service connection may be used although a person started it: a run of a deployment (resumed
    # from the inbox, say) or an admin's own. A builder's draft run may not borrow the admin's connection.
    service_ok: bool = False
    # no person started what this run does, though one may have answered it since: a run of a deployment, or one a
    # trigger started. Steps set to choose by themselves (`identity: auto`) then act as the organisation, never as
    # whoever happened to approve
    unattended: bool = False
    # the project whose work it is and the environment it runs in: which of the organisation's service connections to a
    # business app it may use (connectors/named.py). None: no project (only connections every project may use), and
    # no environment (a draft: only connections that are every environment's)
    project_id: str | None = None
    environment: str | None = None
    # an admin tries this service connection (Settings > Connectors): it is used whatever a block would choose
    connection_id: str | None = None
    run_id: str | None = field(default=None, compare=False)  # the run itself (its calls to deployments name it)


CURRENT: ContextVar[RunIdentity | None] = ContextVar("agentcanvas_run_identity", default=None)

# the organisation guards that apply to the running run (services/org_guards.py `RunGuards`), set by the runner like
# CURRENT: an agent's tool results, a knowledge search's passages and what a step that acts sends are checked there
GUARDS: ContextVar[object | None] = ContextVar("agentcanvas_run_guards", default=None)
